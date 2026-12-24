from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from subforge.config.schema import SubforgeConfig
from subforge.context.glossary import Glossary
from subforge.domain.enums import StageName
from subforge.domain.errors import CancelledError, JobError
from subforge.domain.protocols import AlignmentEngine, ASREngine, TranslationEngine, VADEngine
from subforge.domain.transcript import Transcript
from subforge.engines.alignment.asr_words import (
    ASRWordAlignmentEngine,
    SegmentFallbackAlignmentEngine,
)
from subforge.engines.asr.faster_whisper import (
    FasterWhisperEngine,
    load_transcript,
    save_transcript,
)
from subforge.engines.translation.llama_cpp import LlamaCppTranslationEngine
from subforge.engines.translation.models import TranslationOptions
from subforge.engines.translation.openai_compatible import OpenAICompatibleTranslationEngine
from subforge.engines.vad.silero import SileroVADEngine
from subforge.media.ffmpeg import AudioExtractionResult, extract_audio, extract_subtitle_srt
from subforge.media.probe import (
    AudioStreamInfo,
    MediaInfo,
    SubtitleStreamInfo,
    probe_media,
    validate_input_file,
)
from subforge.media.workspace import create_job_workspace
from subforge.models.registry import normalize_language_tag
from subforge.persistence.models import JobRecord, StageRecord
from subforge.persistence.sqlite import SQLiteStore
from subforge.subtitles.formatter import build_subtitles
from subforge.subtitles.importer import parse_ass_transcript, parse_srt_transcript
from subforge.subtitles.serializers import SubtitleFormat, write_subtitles
from subforge.utils.paths import safe_stem

_PIPELINE = (
    StageName.PROBE,
    StageName.IMPORT_SUBTITLES,
    StageName.EXTRACT,
    StageName.VAD,
    StageName.ASR,
    StageName.ALIGN,
    StageName.TRANSLATE,
    StageName.EXPORT,
)


def run_job(
    input_path: Path,
    config: SubforgeConfig,
    *,
    output_dir: Path,
    subtitle_format: SubtitleFormat = "srt",
    translate: bool = False,
    glossary: Glossary | None = None,
    store: SQLiteStore | None = None,
    asr_engine: ASREngine | None = None,
    vad_engine: VADEngine | None = None,
    alignment_engine: AlignmentEngine | None = None,
    translation_engine: TranslationEngine | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    overwrite: bool = False,
    resume_job_id: str | None = None,
    source_language: str | None = None,
    embedded_subtitle_stream: int | None = None,
    target_languages: list[str] | None = None,
    retry_targets: list[str] | None = None,
    glossary_path: Path | None = None,
) -> JobRecord:
    if target_languages is not None or retry_targets is not None:
        translate = True
    store = store or SQLiteStore(config.resolved_state_db())
    input_path = validate_input_file(
        input_path, max_input_size_mb=config.resources.max_input_size_mb
    )
    if subtitle_format not in config.subtitle.formats:
        raise JobError(f"Subtitle format is not enabled: {subtitle_format}")
    if translate and not config.translation.enabled:
        raise JobError("Translation is disabled in config; set translation.enabled=true explicitly")
    if translate and translation_engine is None:
        if config.translation.engine == "openai-compatible":
            provider_id = config.translation.provider or config.llm.default_provider
            if provider_id is None or provider_id not in config.llm.providers:
                raise JobError("Translation requires a configured LLM provider")
            provider = config.llm.providers[provider_id]
            if not provider.enabled:
                raise JobError(f"LLM provider is disabled: {provider_id}")
            translation_engine = OpenAICompatibleTranslationEngine(provider)
        else:
            translation_engine = LlamaCppTranslationEngine(config.translation)

    selected_targets = (
        target_languages
        if target_languages is not None
        else config.translation.target_languages or [config.translation.target_language]
    )
    if not selected_targets or any(not language.strip() for language in selected_targets):
        raise JobError("At least one non-empty target language is required")
    normalized_targets: list[str] = []
    for language in selected_targets:
        try:
            normalized = normalize_language_tag(language)
        except ValueError as error:
            raise JobError(str(error)) from error
        if normalized not in normalized_targets:
            normalized_targets.append(normalized)
    if not normalized_targets:
        raise JobError("At least one target language is required")
    effective_glossary = glossary
    global_glossary = None
    configured_glossary_path = (
        Path(config.translation.glossary_path)
        if config.translation.glossary_path
        else None
    )
    if configured_glossary_path is not None or glossary_path is not None:
        from subforge.context.glossary import Glossary, load_glossary

        global_glossary = (
            load_glossary(configured_glossary_path) if configured_glossary_path else Glossary()
        )
        project_glossary = (
            load_glossary(glossary_path)
            if glossary_path
            else effective_glossary or Glossary()
        )
        effective_glossary = project_glossary
    normalized_retries: list[str] = []
    for language in retry_targets or []:
        try:
            normalized = normalize_language_tag(language)
        except ValueError as error:
            raise JobError(str(error)) from error
        if normalized not in normalized_targets:
            raise JobError(f"Retry target is not in the requested targets: {normalized}")
        if normalized not in normalized_retries:
            normalized_retries.append(normalized)

    fingerprint = store.fingerprint_file(input_path)
    config_snapshot = config.model_dump(mode="json")
    config_snapshot["llm"] = {
        "default_provider": config.llm.default_provider,
        "providers": {
            provider_id: {
                "name": provider.name,
                "base_url": provider.base_url,
                "model": provider.model,
                "enabled": provider.enabled,
                "timeout": provider.timeout,
                "max_retries": provider.max_retries,
                "temperature": provider.temperature,
                "top_p": provider.top_p,
                "max_tokens": provider.max_tokens,
                "omit_parameters": provider.omit_parameters,
            }
            for provider_id, provider in config.llm.providers.items()
        },
    }
    selected_source_language = (
        config.asr.language if source_language is None else source_language
    ).strip()
    if selected_source_language.lower() == "auto":
        selected_source_language = "auto"
    else:
        try:
            selected_source_language = normalize_language_tag(selected_source_language)
        except ValueError as error:
            raise JobError(str(error)) from error
    config_snapshot["asr"]["language"] = selected_source_language
    config_snapshot["embedded_subtitle_stream"] = embedded_subtitle_stream
    config_snapshot["translation"]["target_languages"] = normalized_targets
    if translate:
        if config.translation.engine == "openai-compatible":
            provider_id = config.translation.provider or config.llm.default_provider
            provider = config.llm.providers[provider_id]
            config_snapshot["translation_model_identity"] = {
                "provider": provider_id,
                "base_url": provider.base_url,
                "model": provider.model,
            }
        else:
            config_snapshot["translation_model_identity"] = _model_identity(
                Path(config.translation.model_path).expanduser()
            )
    config_snapshot["requested_translation"] = translate
    config_snapshot["subtitle_format"] = subtitle_format
    config_snapshot["input_path"] = str(input_path)
    config_snapshot["output_dir"] = str(output_dir.expanduser().resolve())
    config_snapshot["glossaries"] = {
        "global": global_glossary.model_dump(mode="json") if global_glossary else None,
        "project": effective_glossary.model_dump(mode="json") if effective_glossary else None,
    }
    config_json = json.dumps(config_snapshot, ensure_ascii=False, sort_keys=True)
    reusable = store.list_reusable_job(fingerprint, config_json)
    if resume_job_id is None and not normalized_retries and reusable is not None:
        export_artifacts = store.list_artifacts(reusable.id, stage=StageName.EXPORT)
        if export_artifacts and store.artifacts_are_valid(reusable.id):
            return reusable
    output_path = (
        output_dir.expanduser().resolve()
        / f"{safe_stem(input_path.name)}.{subtitle_format}"
    )
    if output_path.exists() and not (overwrite or normalized_retries) and resume_job_id is None:
        raise JobError(f"Output already exists: {output_path}")

    if resume_job_id:
        job = store.get_job(resume_job_id)
        if job is None:
            raise JobError(f"Unknown job ID: {resume_job_id}")
        if job.input_fingerprint != fingerprint or job.config_json != config_json:
            raise JobError("Resume refused: input fingerprint or config snapshot changed")
        if job.status.value not in {"failed", "interrupted"}:
            raise JobError(f"Job {resume_job_id} is not resumable")
        resume_stage_rows = store.list_stages(resume_job_id)
        failed_rows = [stage for stage in resume_stage_rows if stage.status.value == "failed"]
        if len(failed_rows) != 1:
            raise JobError("Resume requires exactly one failed stage")
        failed_index = next(
            index for index, stage in enumerate(resume_stage_rows) if stage == failed_rows[0]
        )
        for later_stage in resume_stage_rows[failed_index + 1 :]:
            if later_stage.status.value == "completed":
                raise JobError("Resume refused: downstream stages already completed")
        if not store.artifacts_are_valid(resume_job_id):
            raise JobError("Resume refused: a previously registered artifact is missing or changed")
        artifact_kinds = {artifact.kind for artifact in store.list_artifacts(resume_job_id)}
        required_by_stage = {
            StageName.PROBE: {"media-probe-json"},
            StageName.IMPORT_SUBTITLES: (
                {"imported-transcript-json"}
                if embedded_subtitle_stream is not None
                else set()
            ),
            StageName.EXTRACT: {"audio-wav"},
            StageName.VAD: {"vad-regions-json"} if config.vad.enabled else set(),
            StageName.ASR: {"asr-transcript-json"},
            StageName.ALIGN: {"aligned-transcript-json"} if config.alignment.enabled else set(),
            StageName.TRANSLATE: {"translated-transcript-json"} if translate else set(),
        }
        for stage in resume_stage_rows[:failed_index]:
            missing = required_by_stage[stage.stage] - artifact_kinds
            if stage.status.value == "completed" and missing:
                raise JobError(
                    f"Resume refused: completed stage {stage.stage.value} lacks artifacts "
                    f"{sorted(missing)}"
                )
        store.resume_job(resume_job_id)
    else:
        job = store.create_job(
            input_path,
            input_fingerprint=fingerprint,
            config=config_snapshot,
            output_dir=output_dir,
            stages=_PIPELINE,
        )
    workspace = create_job_workspace(config.resolved_data_dir(), input_path, job_id=job.id)
    active_stage: StageName | None = None
    stages_by_name = {stage.stage: stage for stage in store.list_stages(job.id)}
    artifact_records = store.list_artifacts(job.id)
    resume_failed_stage = resume_job_id is not None
    stage_order = list(stages_by_name)

    def artifact_path(kind: str) -> Path:
        for artifact in reversed(artifact_records):
            if artifact.kind == kind:
                path = Path(artifact.path)
                if path.is_file() and SQLiteStore.fingerprint_file(path) == artifact.sha256:
                    return path
        raise JobError(f"Missing or invalid persisted artifact: {kind}")

    def cancelled() -> bool:
        record = store.get_job(job.id)
        return (
            record is None
            or record.status.value == "cancelled"
            or (is_cancelled is not None and is_cancelled())
        )

    def begin(stage: StageName) -> bool:
        nonlocal active_stage, resume_failed_stage
        if cancelled():
            try:
                store.cancel_job(job.id)
            except JobError:
                pass
            raise CancelledError()
        prior = stages_by_name[stage]
        if prior.status.value in {"completed", "skipped"}:
            return False
        failed = prior.status.value == "failed"
        if any(
            stages_by_name[name].status.value not in {"completed", "skipped"}
            for name in stage_order[: stage_order.index(stage)]
        ):
            raise JobError(f"Earlier stage has not completed before {stage.value}")
        store.start_stage(job.id, stage, retry_failed=failed, resume=resume_failed_stage)
        resume_failed_stage = False
        stages_by_name[stage] = StageRecord.model_validate(
            stages_by_name[stage].model_dump(mode="python")
            | {"status": "running", "attempt": stages_by_name[stage].attempt + 1}
        )
        active_stage = stage
        return True

    def finish(stage: StageName) -> None:
        nonlocal active_stage
        store.complete_stage(job.id, stage)
        stages_by_name[stage] = StageRecord.model_validate(
            stages_by_name[stage].model_dump(mode="python") | {"status": "completed"}
        )
        active_stage = None

    def record_artifact(stage: StageName, path: Path, *, kind: str) -> None:
        nonlocal artifact_records
        store.register_artifact(job.id, stage, path, kind=kind)
        artifact_records = store.list_artifacts(job.id)

    def skip(stage: StageName) -> None:
        if stages_by_name[stage].status.value in {"completed", "skipped"}:
            return
        store.skip_stage(job.id, stage)
        stages_by_name[stage] = StageRecord.model_validate(
            stages_by_name[stage].model_dump(mode="python") | {"status": "skipped"}
        )

    try:
        if resume_job_id is None:
            store.claim_job(job.id)
        if begin(StageName.PROBE):
            media = probe_media(
                input_path,
                ffprobe_binary=config.media.ffprobe_binary,
                max_input_size_mb=config.resources.max_input_size_mb,
                require_audio=embedded_subtitle_stream is None,
            )
            if embedded_subtitle_stream is None and not media.has_audio:
                raise JobError(f"Input media contains no audio stream: {input_path.name}")
            probe_path = workspace.work_dir / "probe.json"
            _write_json(probe_path, asdict(media) | {"path": str(media.path)})
            record_artifact(StageName.PROBE, probe_path, kind="media-probe-json")
            finish(StageName.PROBE)
        else:
            raw = json.loads(artifact_path("media-probe-json").read_text(encoding="utf-8"))
            media = MediaInfo(
                path=Path(raw["path"]),
                size_bytes=raw["size_bytes"],
                duration_ms=raw["duration_ms"],
                format_name=raw["format_name"],
                audio_streams=[AudioStreamInfo(**stream) for stream in raw["audio_streams"]],
                subtitle_streams=[
                    SubtitleStreamInfo(**stream) for stream in raw.get("subtitle_streams", [])
                ],
            )

        imported_transcript: Transcript | None = None
        if embedded_subtitle_stream is not None:
            if begin(StageName.IMPORT_SUBTITLES):
                subtitle_stream = next(
                    (
                        stream
                        for stream in media.subtitle_streams
                        if stream.index == embedded_subtitle_stream
                    ),
                    None,
                )
                if subtitle_stream is None:
                    available = [stream.index for stream in media.subtitle_streams]
                    raise JobError(
                        f"Subtitle stream {embedded_subtitle_stream} not found; "
                        f"available stream indexes: {available}"
                    )
                image_codecs = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle"}
                if subtitle_stream.codec_name in image_codecs:
                    raise JobError(
                        "Selected subtitle stream is image-based; text subtitles are required"
                    )
                source_tag = (
                    selected_source_language
                    if source_language is not None and selected_source_language != "auto"
                    else subtitle_stream.language
                )
                if source_tag is not None:
                    source_tag = source_tag.strip()
                    if source_tag.casefold() in {"", "und", "unknown"}:
                        source_tag = None
                if translate and source_tag is None:
                    raise JobError(
                        "Embedded subtitle language is unknown; set --source-language explicitly"
                    )
                is_ass = subtitle_stream.codec_name in {"ass", "ssa"}
                source_extension = "ass" if is_ass else "srt"
                source_subtitle = workspace.work_dir / f"subtitle-source.{source_extension}"
                extract_subtitle_srt(
                    media.path,
                    embedded_subtitle_stream,
                    source_subtitle,
                    ffmpeg_binary=config.media.ffmpeg_binary,
                    overwrite=resume_job_id is not None,
                    output_format=source_extension,
                )
                record_artifact(
                    StageName.IMPORT_SUBTITLES,
                    source_subtitle,
                    kind=f"subtitle-source-{source_extension}",
                )
                importer = parse_ass_transcript if is_ass else parse_srt_transcript
                imported_transcript = importer(
                    source_subtitle.read_text(encoding="utf-8-sig"),
                    duration_ms=media.duration_ms or 0,
                    source_path=str(media.path),
                    source_language=source_tag,
                    model_name=f"embedded-subtitle:stream-{embedded_subtitle_stream}",
                )
                imported_path = workspace.work_dir / "transcript.imported.json"
                save_transcript(imported_transcript, imported_path)
                record_artifact(
                    StageName.IMPORT_SUBTITLES,
                    imported_path,
                    kind="imported-transcript-json",
                )
                finish(StageName.IMPORT_SUBTITLES)
            else:
                imported_transcript = load_transcript(artifact_path("imported-transcript-json"))
            skip(StageName.EXTRACT)
        else:
            skip(StageName.IMPORT_SUBTITLES)

        if embedded_subtitle_stream is None and begin(StageName.EXTRACT):
            extracted = extract_audio(
                media.path,
                workspace.audio_dir,
                media_config=config.media,
                duration_ms=media.duration_ms,
                overwrite=resume_job_id is not None,
            )
            record_artifact(StageName.EXTRACT, extracted.output_path, kind="audio-wav")
            finish(StageName.EXTRACT)
        elif embedded_subtitle_stream is None:
            extracted = AudioExtractionResult(
                media.path, artifact_path("audio-wav"),
                config.media.audio_sample_rate, config.media.audio_channels,
                media.duration_ms, [],
            )

        regions_ms: list[tuple[int, int]] = []
        if embedded_subtitle_stream is not None:
            skip(StageName.VAD)
        elif config.vad.enabled:
            if begin(StageName.VAD):
                vad_engine = vad_engine or SileroVADEngine(
                    config.vad, sample_rate=config.media.audio_sample_rate
                )
                regions_ms = vad_engine.detect(extracted.output_path)
                duration = media.duration_ms
                if duration is not None:
                    regions_ms = [
                        (max(0, start), min(duration, end))
                        for start, end in regions_ms
                        if start < duration and min(duration, end) > max(0, start)
                    ]
                vad_path = workspace.work_dir / "vad.json"
                _write_json(vad_path, {"regions_ms": regions_ms})
                record_artifact(StageName.VAD, vad_path, kind="vad-regions-json")
                finish(StageName.VAD)
            else:
                raw_regions = json.loads(
                    artifact_path("vad-regions-json").read_text(encoding="utf-8")
                )["regions_ms"]
                regions_ms = [(int(start), int(end)) for start, end in raw_regions]
        else:
            skip(StageName.VAD)

        if embedded_subtitle_stream is not None:
            skip(StageName.ASR)
            if imported_transcript is None:
                raise JobError("Imported subtitle transcript is unavailable")
            transcript = imported_transcript
        elif begin(StageName.ASR):
            asr_engine = asr_engine or FasterWhisperEngine(config.asr)
            transcript = asr_engine.transcribe(
                extracted.output_path,
                language=selected_source_language,
                is_cancelled=cancelled,
            )
            if transcript.requested_language is None:
                data = transcript.model_dump(mode="python")
                data["requested_language"] = selected_source_language
                data["detected_language"] = (
                    transcript.source_language if selected_source_language == "auto" else None
                )
                data["detection_confidence"] = (
                    transcript.language_probability
                    if selected_source_language == "auto"
                    else None
                )
                transcript = Transcript.model_validate(data)
        else:
            transcript = load_transcript(artifact_path("asr-transcript-json"))
            if regions_ms:
                data = transcript.model_dump(mode="python")
                for segment in data["segments"]:
                    segment_start = segment["start_ms"]
                    segment_end = segment["end_ms"]
                    intersections = [
                        {"start_ms": max(start, segment_start),
                         "end_ms": min(end, segment_end)}
                        for start, end in regions_ms
                        if start < segment_end and end > segment_start
                    ]
                    segment["speech_regions"] = intersections
            try:
                transcript = Transcript.model_validate(data)
            except ValidationError as e:
                raise JobError(f"Transcript could not retain VAD regions: {e}") from e
        if stages_by_name[StageName.ASR].status.value == "running":
            attempt = stages_by_name[StageName.ASR].attempt
            artifact_name = (
                "transcript.asr.json"
                if attempt <= 1
                else f"transcript.asr.attempt-{attempt}.json"
            )
            raw_transcript_path = workspace.work_dir / artifact_name
            save_transcript(transcript, raw_transcript_path)
            record_artifact(StageName.ASR, raw_transcript_path, kind="asr-transcript-json")
            finish(StageName.ASR)

        if config.alignment.enabled and embedded_subtitle_stream is None:
            align_stage_started = begin(StageName.ALIGN)
            if align_stage_started and alignment_engine is None:
                alignment_engine = (
                    ASRWordAlignmentEngine()
                    if config.alignment.engine == "asr-word"
                    else SegmentFallbackAlignmentEngine()
                )
            if align_stage_started:
                if alignment_engine is None:
                    raise JobError("Alignment engine was not initialized")
                pre_alignment = transcript
                try:
                    transcript = alignment_engine.align(transcript)
                except Exception as error:
                    if not config.alignment.fallback_to_asr_timestamps:
                        raise
                    transcript = pre_alignment
                    warning_path = workspace.work_dir / "alignment-warning.json"
                    _write_json(
                        warning_path,
                        {
                            "warning": "alignment failed; retained raw ASR timestamps",
                            "error": str(error),
                        },
                    )
                    record_artifact(
                        StageName.ALIGN, warning_path, kind="alignment-warning-json"
                    )
                aligned_path = workspace.work_dir / "transcript.aligned.json"
                save_transcript(transcript, aligned_path)
                record_artifact(
                    StageName.ALIGN, aligned_path, kind="aligned-transcript-json"
                )
                finish(StageName.ALIGN)
            else:
                transcript = load_transcript(artifact_path("aligned-transcript-json"))
        else:
            skip(StageName.ALIGN)

        if translate:
            translate_started = begin(StageName.TRANSLATE)
            if translate_started:
                if translation_engine is None:
                    raise JobError("Translation engine was not initialized")
                from subforge.application.translation import translate_transcript

                source_transcript = transcript
                if normalized_retries:
                    existing = _find_previous_translation(
                        store,
                        current_job_id=job.id,
                        input_fingerprint=fingerprint,
                        config_json=config_json,
                        source=transcript,
                    )
                    if existing is None:
                        raise JobError(
                            "Target retry requires a valid earlier translation "
                            "with matching source/config"
                        )
                    for target in normalized_retries:
                        if existing.translation_statuses.get(target) != "failed":
                            raise JobError(f"Target is not failed and cannot be retried: {target}")
                    transcript = existing
                translations: dict[str, str] = {}
                for target, status in transcript.translation_statuses.items():
                    if status == "completed" and target not in normalized_retries:
                        translations[target] = _target_texts(transcript, target)
                statuses: dict[str, str] = dict(transcript.translation_statuses)
                errors: dict[str, str] = dict(transcript.translation_errors)
                targets_to_run = normalized_retries or normalized_targets
                for target in targets_to_run:
                    source_tag = (
                        source_transcript.detected_language
                        or source_transcript.source_language
                        or selected_source_language
                    )
                    pair = f"{source_tag}-{target}".casefold()
                    target_glossary_terms = _terms_for_pair(global_glossary, pair)
                    target_glossary_terms.update(_terms_for_pair(effective_glossary, pair))
                    cache_key = _translation_cache_key(
                        source_transcript,
                        target=target,
                        model_path=_translation_model_path(config),
                        settings={
                            **_translation_settings(config, target_glossary_terms),
                        },
                    )
                    cached = _load_translation_cache(
                        config.resolved_data_dir() / "translation-cache" / f"{cache_key}.json",
                        cache_key=cache_key,
                        source_transcript=source_transcript,
                        target=target,
                    )
                    try:
                        translated = cached or translate_transcript(
                            source_transcript,
                            translation_engine,
                            target_language=target,
                            context_before=(
                                0
                                if embedded_subtitle_stream is not None
                                else config.translation.context_before
                            ),
                            context_after=(
                                0
                                if embedded_subtitle_stream is not None
                                else config.translation.context_after
                            ),
                            max_batch_units=(
                                min(config.translation.max_batch_units, 4)
                                if embedded_subtitle_stream is not None
                                else config.translation.max_batch_units
                            ),
                            max_context_chars=config.translation.context_size * 4,
                            glossary=target_glossary_terms,
                            profile=config.translation.profile.model_dump(mode="json"),
                            options=TranslationOptions(
                                temperature=config.translation.temperature,
                                max_tokens=config.translation.max_tokens,
                                max_retries=config.translation.max_retries,
                                cpu_threads=config.translation.cpu_threads,
                                context_size=config.translation.context_size,
                                enabled=True,
                            ),
                            is_cancelled=cancelled,
                        )
                        translations[target] = _target_texts(translated, target)
                        statuses[target] = "completed"
                        if cached is None:
                            _save_translation_cache(
                                config.resolved_data_dir()
                                / "translation-cache"
                                / f"{cache_key}.json",
                                cache_key=cache_key,
                                source_transcript=source_transcript,
                                target=target,
                                translated=translated,
                            )
                    except CancelledError:
                        raise
                    except Exception as error:
                        statuses[target] = "failed"
                        errors[target] = str(error)
                for target in normalized_targets:
                    if target in statuses:
                        continue
                    if normalized_retries:
                        statuses[target] = "failed"
                        errors[target] = (
                            "No valid cached result; include this language in --retry-targets"
                        )
                    else:
                        cache_key = _translation_cache_key(
                            source_transcript,
                            target=target,
                            model_path=_translation_model_path(config),
                            settings=_translation_settings(config, target_glossary_terms),
                        )
                        cached = _load_translation_cache(
                            config.resolved_data_dir()
                            / "translation-cache"
                            / f"{cache_key}.json",
                            cache_key=cache_key,
                            source_transcript=source_transcript,
                            target=target,
                        )
                        if cached is None:
                            statuses[target] = "failed"
                            errors[target] = "No valid cached result for target"
                        else:
                            translations[target] = _target_texts(cached, target)
                            statuses[target] = "completed"
                for target in normalized_targets:
                    if statuses[target] == "failed" and target not in errors:
                        errors[target] = "No valid cached result for target"
                    translation_attempt = stages_by_name[StageName.TRANSLATE].attempt
                    suffix = ".retry-" + str(job.id[:8]) if normalized_retries else (
                        f".attempt-{translation_attempt}" if translation_attempt > 1 else ""
                    )
                    target_path = workspace.work_dir / f"translation-{target}{suffix}.json"
                    _write_json(
                        target_path,
                        {
                            "target_language": target,
                            "status": statuses[target],
                            "error": errors.get(target),
                            "translations": translations.get(target, {}),
                        },
                    )
                    record_artifact(
                        StageName.TRANSLATE,
                        target_path,
                        kind=f"translation-{target}-json",
                    )
                primary_target = next(
                    (
                        target
                        for target in normalized_targets
                        if statuses[target] == "completed"
                    ),
                    normalized_targets[0],
                )
                segment_payload = []
                for segment in source_transcript.segments:
                    values = {
                        target: translations[target][segment.id]
                        for target in normalized_targets
                        if statuses[target] == "completed"
                    }
                    segment_payload.append(
                        segment.model_copy(
                            update={
                                "translations": values,
                                "translation_statuses": {
                                    target: statuses[target] for target in normalized_targets
                                },
                                "translated_text": values.get(primary_target),
                                "translation_status": statuses[primary_target],
                            }
                        )
                    )
                payload = source_transcript.model_dump(mode="python")
                payload["segments"] = segment_payload
                payload["translation_statuses"] = statuses
                payload["translation_errors"] = errors
                transcript = Transcript.model_validate(payload)
                translation_attempt = stages_by_name[StageName.TRANSLATE].attempt
                translated_name = (
                    "transcript.translated.json"
                    if translation_attempt <= 1
                    else f"transcript.translated.attempt-{translation_attempt}.json"
                )
                translated_path = workspace.work_dir / translated_name
                save_transcript(transcript, translated_path)
                record_artifact(
                    StageName.TRANSLATE,
                    translated_path,
                    kind="translated-transcript-json",
                )
                finish(StageName.TRANSLATE)
            else:
                transcript = load_transcript(artifact_path("translated-transcript-json"))
        else:
            skip(StageName.TRANSLATE)

        if begin(StageName.EXPORT):
            export_transcript_path = workspace.work_dir / "transcript.export.json"
            save_transcript(transcript, export_transcript_path)
            record_artifact(
                StageName.EXPORT, export_transcript_path, kind="export-transcript-json"
            )
            successful_targets = [
                target
                for target, status in transcript.translation_statuses.items()
                if status == "completed"
            ]
            if not successful_targets:
                successful_targets = [normalized_targets[0]]
            for target_index, target in enumerate(successful_targets):
                target_transcript = transcript
                if target in transcript.translation_statuses:
                    segments = [
                        segment.model_copy(
                            update={
                                "translated_text": segment.translations.get(target),
                                "translation_status": segment.translation_statuses.get(
                                    target, "pending"
                                ),
                            }
                        )
                        for segment in transcript.segments
                    ]
                    target_transcript = Transcript.model_validate(
                        transcript.model_dump(mode="python") | {"segments": segments}
                    )
                document = build_subtitles(
                    target_transcript,
                    config.subtitle,
                    format=subtitle_format,
                    language=target,
                    bilingual_order=config.subtitle.bilingual_order,
                )
                target_output = (
                    output_path
                    if target_index == 0
                    else output_path.with_name(
                        f"{output_path.stem}.{target}{output_path.suffix}"
                    )
                )
                write_subtitles(
                    document,
                    target_output,
                    format=subtitle_format,
                    overwrite=overwrite or resume_job_id is not None or bool(normalized_retries),
                )
                record_artifact(
                    StageName.EXPORT,
                    target_output,
                    kind=f"subtitle-{target}-{subtitle_format}",
                )
            finish(StageName.EXPORT)
    except CancelledError:
        if active_stage is not None:
            try:
                store.cancel_job(job.id)
            except JobError:
                pass
        raise
    except Exception as e:
        if active_stage is not None:
            try:
                store.fail_stage(job.id, active_stage, str(e))
            except JobError:
                pass
        raise

    result = store.get_job(job.id)
    if result is None:
        raise JobError(f"Job disappeared after completion: {job.id}")
    return result


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False
        ) as file:
            temporary = file.name
            file.write(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _translation_cache_key(
    transcript: Transcript,
    *,
    target: str,
    model_path: Path,
    settings: dict[str, Any],
) -> str:
    source = {
        "source_language": transcript.source_language,
        "media": transcript.media.model_dump(mode="json"),
        "model_name": transcript.model_name,
        "segments": [
            {
                "id": segment.id,
                "start_ms": segment.start_ms,
                "end_ms": segment.end_ms,
                "source_text": segment.source_text,
                "words": [word.model_dump(mode="json") for word in segment.words],
            }
            for segment in transcript.segments
        ],
    }
    payload = json.dumps(
        {
            "source": source,
            "target": target,
            "model": _model_identity(model_path),
            "settings": settings,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _model_identity(model_path: Path) -> dict[str, Any]:
    model_files = (
        [model_path]
        if model_path.is_file()
        else sorted(path for path in model_path.rglob("*") if path.is_file())
        if model_path.is_dir()
        else []
    )
    return {
        "path": str(model_path.resolve()),
        "files": [
            [
                str(path.relative_to(model_path)) if path != model_path else path.name,
                path.stat().st_size,
                SQLiteStore.fingerprint_file(path),
            ]
            for path in model_files
        ],
    }


def _translation_settings(config: SubforgeConfig, glossary: dict[str, str]) -> dict[str, Any]:
    translation = config.translation
    settings = {
        "engine": translation.engine,
        "temperature": translation.temperature,
        "max_tokens": translation.max_tokens,
        "context_size": translation.context_size,
        "context_before": translation.context_before,
        "context_after": translation.context_after,
        "max_batch_units": translation.max_batch_units,
        "max_retries": translation.max_retries,
        "glossary": glossary,
        "profile": translation.profile.model_dump(mode="json"),
    }
    if translation.engine == "openai-compatible":
        provider_id = translation.provider or config.llm.default_provider
        provider = config.llm.providers[provider_id]
        settings["provider"] = {
            "id": provider_id,
            "base_url": provider.base_url,
            "model": provider.model,
            "temperature": provider.temperature,
            "top_p": provider.top_p,
            "max_tokens": provider.max_tokens,
            "omit_parameters": provider.omit_parameters,
            "timeout": provider.timeout,
        }
    return settings


def _translation_model_path(config: SubforgeConfig) -> Path:
    if config.translation.engine == "llama-cpp":
        return Path(config.translation.model_path).expanduser()
    provider_id = config.translation.provider or config.llm.default_provider
    provider = config.llm.providers[provider_id]
    return Path(f"openai-compatible:{provider.base_url}:{provider.model}")


def _terms_for_pair(glossary: Glossary | None, pair: str) -> dict[str, str]:
    if glossary is None or glossary.language_pair not in {None, pair}:
        return {}
    return {term.source_term: term.target_term for term in glossary.terms}


def _target_texts(transcript: Transcript, target: str) -> dict[str, str]:
    values = {
        segment.id: segment.translations.get(target, segment.translated_text or "")
        for segment in transcript.segments
    }
    if any(not value.strip() for value in values.values()):
        raise JobError(f"Translation output is incomplete for target {target}")
    return values


def _load_translation_cache(
    path: Path,
    *,
    cache_key: str,
    source_transcript: Transcript,
    target: str,
) -> Transcript | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("cache_key") != cache_key or data.get("target_language") != target:
            return None
        cached = Transcript.model_validate(data["transcript"])
        if [segment.id for segment in cached.segments] != [
            segment.id for segment in source_transcript.segments
        ]:
            return None
        _target_texts(cached, target)
        return cached
    except (OSError, KeyError, TypeError, ValueError, ValidationError):
        return None


def _find_previous_translation(
    store: SQLiteStore,
    *,
    current_job_id: str,
    input_fingerprint: str,
    config_json: str,
    source: Transcript,
) -> Transcript | None:
    for candidate in store.list_jobs(limit=1000):
        if (
            candidate.id == current_job_id
            or candidate.input_fingerprint != input_fingerprint
            or candidate.config_json != config_json
            or not store.artifacts_are_valid(candidate.id)
        ):
            continue
        for artifact in reversed(store.list_artifacts(candidate.id)):
            if artifact.kind != "translated-transcript-json":
                continue
            try:
                previous = load_transcript(Path(artifact.path))
            except JobError:
                break
            if [segment.id for segment in previous.segments] == [
                segment.id for segment in source.segments
            ] and [segment.source_text for segment in previous.segments] == [
                segment.source_text for segment in source.segments
            ]:
                return previous
            break
    return None


def _save_translation_cache(
    path: Path,
    *,
    cache_key: str,
    source_transcript: Transcript,
    target: str,
    translated: Transcript,
) -> None:
    _write_json(
        path,
        {
            "cache_key": cache_key,
            "target_language": target,
            "source_digest": hashlib.sha256(
                json.dumps(
                    [segment.source_text for segment in source_transcript.segments],
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest(),
            "transcript": translated.model_dump(mode="json"),
        },
    )
