from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from subforge.config.schema import SubtitleConfig
from subforge.domain.enums import JobStatus, StageName
from subforge.domain.errors import JobError
from subforge.domain.transcript import Transcript
from subforge.engines.asr.faster_whisper import load_transcript
from subforge.persistence.models import ArtifactRecord
from subforge.persistence.sqlite import SQLiteStore
from subforge.subtitles.formatter import build_subtitles
from subforge.subtitles.models import SubtitleDocument
from subforge.subtitles.serializers import write_subtitles
from subforge.utils.paths import safe_stem

ExportFormat = Literal["srt", "ass", "vtt", "json"]


def export_job(
    store: SQLiteStore,
    job_id: str,
    *,
    output_dir: Path | None = None,
    formats: list[ExportFormat] | None = None,
    bilingual: bool = False,
) -> list[Path]:
    job = store.get_job(job_id)
    if job is None:
        raise JobError(f"Unknown job ID: {job_id}")
    if job.status != JobStatus.COMPLETED:
        raise JobError(f"Cannot export job in {job.status.value} state")
    artifacts = store.list_artifacts(job_id)
    transcript_artifact = _transcript_artifact(artifacts)
    if transcript_artifact is None:
        raise JobError(f"Job {job_id} has no transcript artifact")
    artifact_path = Path(transcript_artifact.path)
    try:
        if (
            not artifact_path.is_file()
            or artifact_path.stat().st_size != transcript_artifact.size_bytes
            or store.fingerprint_file(artifact_path) != transcript_artifact.sha256
        ):
            raise JobError("Transcript artifact integrity check failed")
    except OSError as error:
        raise JobError(f"Transcript artifact is unavailable: {error}") from error
    try:
        transcript = load_transcript(artifact_path)
        snapshot = json.loads(job.config_json)
        subtitle_config = SubtitleConfig.model_validate(snapshot.get("subtitle", {}))
    except (OSError, ValueError, ValidationError, JobError) as error:
        raise JobError(f"Cannot read export inputs: {error}") from error

    selected_formats = list(dict.fromkeys(formats if formats is not None else ["srt"]))
    if not selected_formats:
        raise JobError("At least one export format is required")
    targets = _target_languages(transcript, snapshot)
    source_language = _language_tag(
        transcript.detected_language or transcript.source_language or "und"
    )
    source_stem = safe_stem(Path(job.input_path).name)
    destination = (output_dir or Path(job.output_dir)).expanduser().resolve()

    planned: list[tuple[Path, SubtitleDocument | dict[str, Any], ExportFormat]] = []
    for format in selected_formats:
        _check_format(format)
        if format == "json":
            path = destination / f"{source_stem}.subforge.json"
            planned.append((path, build_multilanguage_json(transcript, targets), format))
            continue
        source_document = build_subtitles(
            _source_transcript(transcript), subtitle_config, format=format, language=source_language
        )
        planned.append(
            (destination / f"{source_stem}.{source_language}.{format}", source_document, format)
        )
        for target in targets:
            target_document = build_subtitles(
                _target_transcript(transcript, target),
                subtitle_config,
                format=format,
                language=target,
            )
            target_suffix = f"{target}.translated" if target == source_language else target
            planned.append(
                (
                    destination / f"{source_stem}.{target_suffix}.{format}",
                    target_document,
                    format,
                )
            )
        if bilingual and targets:
            target = targets[0]
            bilingual_config = subtitle_config.model_copy(update={"bilingual": True})
            document = build_subtitles(
                _target_transcript(transcript, target),
                bilingual_config,
                format=format,
                language=f"{source_language}-{target}",
            )
            planned.append(
                (
                    destination / f"{source_stem}.bilingual-{source_language}-{target}.{format}",
                    document,
                    format,
                )
            )

    collisions = [path for path, _, _ in planned if path.exists()]
    if collisions:
        raise JobError(f"Export would overwrite existing output: {collisions[0]}")
    written: list[Path] = []
    for path, document, format in planned:
        if isinstance(document, SubtitleDocument):
            write_subtitles(document, path, format=format)
        else:
            _write_json_exclusive(path, document)
        store.register_artifact(job_id, StageName.EXPORT, path, kind=f"export-{path.suffix[1:]}")
        written.append(path)
    return written


def build_multilanguage_json(
    transcript: Transcript, targets: list[str]
) -> dict[str, Any]:
    source_language = _language_tag(
        transcript.detected_language or transcript.source_language or "und"
    )
    return {
        "schema_version": 2,
        "source": {"language": source_language},
        "targets": targets,
        "media": transcript.media.model_dump(mode="json"),
        "model_name": transcript.model_name,
        "segments": [
            {
                "id": segment.id,
                "start_ms": segment.start_ms,
                "end_ms": segment.end_ms,
                "source": {"language": source_language, "text": segment.source_text},
                "translations": {
                    target: text
                    for target in targets
                    if (text := _segment_translation(transcript, segment.id, target)) is not None
                },
            }
            for segment in transcript.segments
        ],
    }


def serialize_multilanguage_json(transcript: Transcript, targets: list[str]) -> str:
    return json.dumps(
        build_multilanguage_json(transcript, targets), ensure_ascii=False, indent=2
    ) + "\n"


def _target_languages(transcript: Transcript, snapshot: dict[str, Any]) -> list[str]:
    configured = snapshot.get("translation", {}).get("target_languages") or []
    if not configured:
        configured = [snapshot.get("translation", {}).get("target_language", "id")]
    ordered = list(dict.fromkeys(_language_tag(str(target)) for target in configured))
    if transcript.translation_statuses:
        ordered = [
            target
            for target in ordered
            if transcript.translation_statuses.get(target) == "completed"
        ]
    return [target for target in ordered if _has_target_text(transcript, target)]


def _has_target_text(transcript: Transcript, target: str) -> bool:
    if not transcript.segments:
        return False
    return all(
        _segment_translation(transcript, segment.id, target) is not None
        for segment in transcript.segments
    )


def _segment_translation(transcript: Transcript, segment_id: str, target: str) -> str | None:
    segment = next((item for item in transcript.segments if item.id == segment_id), None)
    if segment is None:
        return None
    text = segment.translations.get(target)
    if text is None and not transcript.translation_statuses:
        text = segment.translated_text
    return text if text and text.strip() else None


def _source_transcript(transcript: Transcript) -> Transcript:
    segments = [
        segment.model_copy(update={"translated_text": None, "translations": {}})
        for segment in transcript.segments
    ]
    return transcript.model_copy(update={"segments": segments})


def _target_transcript(transcript: Transcript, target: str) -> Transcript:
    segments = [
        segment.model_copy(
            update={"translated_text": _segment_translation(transcript, segment.id, target)}
        )
        for segment in transcript.segments
    ]
    return transcript.model_copy(
        update={
            "segments": segments,
            "translation_statuses": {},
            "translation_errors": {},
        }
    )


def _transcript_artifact(artifacts: list[ArtifactRecord]) -> ArtifactRecord | None:
    priorities = (
        "translated-transcript-json",
        "aligned-transcript-json",
        "asr-transcript-json",
    )
    return next(
        (
            artifact
            for kind in priorities
            for artifact in reversed(artifacts)
            if artifact.kind == kind
        ),
        None,
    )


def _language_tag(language: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", language).strip("-_") or "und"


def _check_format(format: str) -> None:
    if format not in {"srt", "ass", "vtt", "json"}:
        raise JobError(f"Unsupported export format: {format}")


def _write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary = file.name
            file.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.link(temporary, path)
    except FileExistsError as error:
        raise JobError(f"Output already exists: {path}") from error
    except OSError as error:
        raise JobError(f"Could not write export '{path.name}': {error}") from error
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
