from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.application.export import build_multilanguage_json, export_job
from subforge.application.jobs import run_job
from subforge.config.schema import SubforgeConfig
from subforge.domain.enums import JobStatus, StageName, StageStatus
from subforge.domain.errors import JobError
from subforge.domain.transcript import Transcript, TranscriptMedia, TranscriptSegment
from subforge.engines.translation.models import TranslationResult
from subforge.media.ffmpeg import AudioExtractionResult
from subforge.media.probe import AudioStreamInfo, MediaInfo, SubtitleStreamInfo
from subforge.persistence.sqlite import SQLiteStore


class FakeASR:
    def __init__(self) -> None:
        self.calls = 0
        self.requested_language: str | None = None

    def transcribe(self, audio_path: Path, *, language=None, is_cancelled=None) -> Transcript:
        self.calls += 1
        self.requested_language = language
        return Transcript(
            source_language="en",
            media=TranscriptMedia(duration_ms=1200, source_path=audio_path.name),
            model_name="fake-asr",
            segments=[
                TranscriptSegment(
                    id="seg-000001", start_ms=100, end_ms=800,
                    source_text="Hello world.", translated_text="Halo dunia.",
                )
            ],
        )


class FakeVAD:
    def detect(self, audio_path: Path) -> list[tuple[int, int]]:
        return [(50, 900)]


def _patch_media(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import subforge.application.jobs as jobs

    monkeypatch.setattr(
        jobs,
        "probe_media",
        lambda path, **kwargs: MediaInfo(
            path=path,
            size_bytes=path.stat().st_size,
            duration_ms=1200,
            format_name="wav",
            audio_streams=[AudioStreamInfo(0, "pcm_s16le", 16000, 1, 1200)],
        ),
    )

    def extract(path, output_dir, **kwargs):
        output_dir.mkdir(parents=True, exist_ok=True)
        audio = output_dir / "extracted.wav"
        audio.write_bytes(b"wav bytes")
        return AudioExtractionResult(path, audio, 16000, 1, 1200, ["ffmpeg"])

    monkeypatch.setattr(jobs, "extract_audio", extract)


def _config(tmp_path: Path) -> SubforgeConfig:
    return SubforgeConfig.model_validate(
        {
            "app": {"data_dir": str(tmp_path / "data")},
            "vad": {"enabled": True},
            "alignment": {"enabled": False},
            "translation": {"enabled": False},
            "subtitle": {
                "formats": ["srt", "vtt", "ass", "json"],
                "max_chars_per_line": 42,
                "max_lines": 2,
            },
        }
    )


def test_job_runs_pipeline_persists_artifacts_and_reuses_valid_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "sample.wav"
    input_path.write_bytes(b"media")
    config = _config(tmp_path)
    store = SQLiteStore(tmp_path / "state.sqlite3")
    asr = FakeASR()

    result = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=asr,
        vad_engine=FakeVAD(),
    )
    assert result.status == JobStatus.COMPLETED
    stages = store.list_stages(result.id)
    assert all(stage.status in {StageStatus.COMPLETED, StageStatus.SKIPPED} for stage in stages)
    assert [stage.stage for stage in stages if stage.status == StageStatus.SKIPPED] == [
        StageName.IMPORT_SUBTITLES,
        StageName.ALIGN,
        StageName.TRANSLATE,
    ]
    artifacts = store.list_artifacts(result.id)
    assert {artifact.stage for artifact in artifacts} == {
        StageName.PROBE, StageName.EXTRACT, StageName.VAD,
        StageName.ASR, StageName.EXPORT,
    }
    output = tmp_path / "out" / "sample.srt"
    assert "Halo dunia." in output.read_text(encoding="utf-8")
    assert asr.calls == 1
    assert asr.requested_language == "auto"
    asr_artifact = next(
        artifact
        for artifact in artifacts
        if artifact.kind == "asr-transcript-json"
    )
    raw_asr = json.loads(Path(asr_artifact.path).read_text(encoding="utf-8"))
    assert raw_asr["requested_language"] == "auto"
    assert raw_asr["detected_language"] == "en"
    assert raw_asr["source_language"] == "en"
    assert raw_asr["transcription_status"] == "completed"

    second = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=asr,
        vad_engine=FakeVAD(),
    )
    assert second.id == result.id
    assert asr.calls == 1


def test_job_source_language_override_is_snapshotted_and_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "sample.wav"
    input_path.write_bytes(b"media")
    store = SQLiteStore(tmp_path / "state.sqlite3")
    asr = FakeASR()
    result = run_job(
        input_path,
        _config(tmp_path),
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=asr,
        vad_engine=FakeVAD(),
        source_language="ja",
    )
    assert json.loads(result.config_json)["asr"]["language"] == "ja"
    assert asr.requested_language == "ja"
    artifact = next(
        artifact
        for artifact in store.list_artifacts(result.id)
        if artifact.kind == "asr-transcript-json"
    )
    transcript = json.loads(Path(artifact.path).read_text(encoding="utf-8"))
    assert transcript["requested_language"] == "ja"
    assert transcript["detected_language"] is None
    assert transcript["detection_confidence"] is None


def test_job_imports_embedded_subtitles_without_running_asr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import subforge.application.jobs as jobs

    input_path = tmp_path / "episode.mkv"
    input_path.write_bytes(b"video")
    monkeypatch.setattr(
        jobs,
        "probe_media",
        lambda path, **kwargs: MediaInfo(
            path=path,
            size_bytes=path.stat().st_size,
            duration_ms=5000,
            format_name="matroska",
            audio_streams=[AudioStreamInfo(1, "aac", 48000, 2, 5000)],
            subtitle_streams=[SubtitleStreamInfo(5, "ass", "eng", "English")],
        ),
    )

    def extract_subtitle(path, stream_index, output_path, **kwargs):
        assert stream_index == 5
        assert output_path.suffix == ".ass"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            """[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,Hello there.
""",
            encoding="utf-8",
        )
        return output_path

    def unexpected_audio_or_asr(*args, **kwargs):
        raise AssertionError("Embedded subtitle path must skip audio extraction and ASR")

    monkeypatch.setattr(jobs, "extract_subtitle_srt", extract_subtitle)
    monkeypatch.setattr(jobs, "extract_audio", unexpected_audio_or_asr)

    class Translation:
        def translate(self, units, context, options):
            assert context.source_language == "eng"
            return [TranslationResult(unit_id=unit.unit_id, translated_text="Halo.") for unit in units]

    config = _config(tmp_path).model_copy(
        update={
            "translation": _config(tmp_path).translation.model_copy(update={"enabled": True})
        }
    )
    store = SQLiteStore(tmp_path / "state.sqlite3")
    result = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        translation_engine=Translation(),
        translate=True,
        embedded_subtitle_stream=5,
    )

    assert result.status == JobStatus.COMPLETED
    assert "Halo." in (tmp_path / "out" / "episode.srt").read_text(encoding="utf-8")
    stages = {stage.stage: stage.status for stage in store.list_stages(result.id)}
    assert stages[StageName.IMPORT_SUBTITLES] == StageStatus.COMPLETED
    assert stages[StageName.EXTRACT] == StageStatus.SKIPPED
    assert stages[StageName.ASR] == StageStatus.SKIPPED
    assert any(
        artifact.kind == "imported-transcript-json"
        for artifact in store.list_artifacts(result.id)
    )


def test_job_multi_target_partial_success_and_target_only_retry(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "multi.wav"
    input_path.write_bytes(b"media")
    config = _config(tmp_path).model_copy(
        update={
            "translation": _config(tmp_path).translation.model_copy(update={"enabled": True})
        }
    )
    store = SQLiteStore(tmp_path / "state.sqlite3")

    class TargetEngine:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.failed_fr = False

        def translate(self, units, context, options):
            self.calls.append(context.target_language)
            if context.target_language == "fr" and not self.failed_fr:
                self.failed_fr = True
                raise RuntimeError("temporary French failure")
            return [
                TranslationResult(
                    unit_id=unit.unit_id,
                    translated_text=f"{context.target_language}:{unit.source_text}",
                )
                for unit in units
            ]

    first_engine = TargetEngine()
    first = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=FakeASR(),
        vad_engine=FakeVAD(),
        translation_engine=first_engine,
        target_languages=["id", "fr"],
    )
    translated_artifact = next(
        artifact
        for artifact in store.list_artifacts(first.id)
        if artifact.kind == "translated-transcript-json"
    )
    first_data = json.loads(Path(translated_artifact.path).read_text(encoding="utf-8"))
    assert first_data["translation_statuses"] == {"id": "completed", "fr": "failed"}
    assert first_data["segments"][0]["translations"]["id"].startswith("id:")
    assert "fr" not in first_data["segments"][0]["translations"]
    assert first_engine.calls == ["id", "fr"]
    assert (tmp_path / "out" / "multi.srt").is_file()
    raw_asr = next(
        artifact
        for artifact in store.list_artifacts(first.id)
        if artifact.kind == "asr-transcript-json"
    )
    original = json.loads(Path(raw_asr.path).read_text(encoding="utf-8"))
    assert original["segments"][0]["source_text"] == "Hello world."
    assert original["segments"][0]["translated_text"] == "Halo dunia."

    retry_engine = TargetEngine()
    retry_engine.failed_fr = True
    second = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=FakeASR(),
        vad_engine=FakeVAD(),
        translation_engine=retry_engine,
        target_languages=["id", "fr"],
        retry_targets=["fr"],
    )
    retry_artifact = next(
        artifact
        for artifact in store.list_artifacts(second.id)
        if artifact.kind == "translated-transcript-json"
    )
    retried = json.loads(Path(retry_artifact.path).read_text(encoding="utf-8"))
    assert second.id != first.id
    assert retried["translation_statuses"] == {"id": "completed", "fr": "completed"}
    assert retry_engine.calls == ["fr"]
    assert retried["segments"][0]["translations"]["id"].startswith("id:")
    assert retried["segments"][0]["translations"]["fr"].startswith("fr:")


def test_translation_cache_invalidates_when_model_bytes_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "cache.wav"
    input_path.write_bytes(b"media")
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"model-version-1")
    config = _config(tmp_path).model_copy(
        update={
            "translation": _config(tmp_path).translation.model_copy(
                update={"enabled": True, "model_path": str(model_path)}
            )
        }
    )
    store = SQLiteStore(tmp_path / "cache.sqlite3")

    class CountingEngine:
        calls = 0

        def translate(self, units, context, options):
            self.calls += 1
            return [
                TranslationResult(
                    unit_id=unit.unit_id,
                    translated_text=f"{context.target_language}:{unit.source_text}",
                )
                for unit in units
            ]

    engine = CountingEngine()
    for model_bytes in (b"model-version-1", b"model-version-1", b"model-version-2"):
        model_path.write_bytes(model_bytes)
        run_job(
            input_path,
            config,
            output_dir=tmp_path / "out",
            store=store,
            asr_engine=FakeASR(),
            vad_engine=FakeVAD(),
            translation_engine=engine,
            target_languages=["id"],
            overwrite=True,
        )
    assert engine.calls == 2


def test_export_existing_job_writes_language_specific_files_and_json_v2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "episode.mkv"
    input_path.write_bytes(b"video")
    config = _config(tmp_path).model_copy(
        update={
            "translation": _config(tmp_path).translation.model_copy(
                update={"enabled": True}
            )
        }
    )

    class MultiTargetEngine:
        def translate(self, units, context, options):
            return [
                TranslationResult(
                    unit_id=unit.unit_id,
                    translated_text=f"{context.target_language}:{unit.source_text}",
                )
                for unit in units
            ]

    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = run_job(
        input_path,
        config,
        output_dir=tmp_path / "initial",
        store=store,
        asr_engine=FakeASR(),
        vad_engine=FakeVAD(),
        translation_engine=MultiTargetEngine(),
        target_languages=["id", "en"],
    )
    output = export_job(
        store,
        job.id,
        output_dir=tmp_path / "export",
        formats=["srt", "ass", "vtt", "json"],
        bilingual=True,
    )
    names = {path.name for path in output}
    assert {
        "episode.en.srt",
        "episode.id.srt",
        "episode.en.ass",
        "episode.id.vtt",
        "episode.bilingual-en-id.srt",
        "episode.subforge.json",
    } <= names
    json_payload = json.loads((tmp_path / "export" / "episode.subforge.json").read_text())
    assert json_payload["schema_version"] == 2
    assert json_payload["targets"] == ["id", "en"]
    assert json_payload["segments"][0]["id"] == "seg-000001"
    assert json_payload["segments"][0]["start_ms"] == 100
    assert json_payload["segments"][0]["translations"]["en"].startswith("en:")
    fixtures = Path(__file__).parents[1] / "fixtures" / "phase14"
    assert (tmp_path / "export" / "episode.id.srt").read_text(encoding="utf-8") == (
        fixtures / "episode.id.srt"
    ).read_text(encoding="utf-8")
    assert (tmp_path / "export" / "episode.subforge.json").read_text(
        encoding="utf-8"
    ) == (fixtures / "episode.subforge.json").read_text(encoding="utf-8")
    assert len(store.list_artifacts(job.id, stage=StageName.EXPORT)) == len(output) + 3
    with pytest.raises(JobError, match="overwrite"):
        export_job(
            store,
            job.id,
            output_dir=tmp_path / "export",
            formats=["srt"],
        )


def test_multilanguage_json_preserves_legacy_source_transcript() -> None:
    transcript = Transcript(
        source_language="ja",
        media=TranscriptMedia(duration_ms=1000, source_path="media.wav"),
        model_name="fake",
        segments=[
            TranscriptSegment(
                id="seg-a",
                start_ms=100,
                end_ms=400,
                source_text="原文",
                translated_text="Terjemahan",
            )
        ],
    )
    payload = build_multilanguage_json(transcript, ["id"])
    assert payload["segments"][0]["translations"]["id"] == "Terjemahan"
    assert transcript.segments[0].source_text == "原文"


def test_large_cjk_multilanguage_export_preserves_all_segment_ids_and_times() -> None:
    segment_count = 10_000
    transcript = Transcript(
        source_language="ja",
        media=TranscriptMedia(duration_ms=segment_count * 100, source_path="long.wav"),
        model_name="fake",
        translation_statuses={"id": "completed"},
        segments=[
            TranscriptSegment(
                id=f"seg-{index:06d}",
                start_ms=index * 100,
                end_ms=index * 100 + 50,
                source_text="今日は晴れです。",
                translations={"id": "Hari ini cerah."},
            )
            for index in range(segment_count)
        ],
    )
    payload = build_multilanguage_json(transcript, ["id"])
    assert len(payload["segments"]) == segment_count
    assert payload["segments"][0]["id"] == "seg-000000"
    assert payload["segments"][-1]["id"] == f"seg-{segment_count - 1:06d}"
    assert payload["segments"][-1]["start_ms"] == (segment_count - 1) * 100
    assert payload["segments"][0]["source"]["text"] == "今日は晴れです。"


def test_job_translation_requires_explicit_config_enable(tmp_path: Path) -> None:
    input_path = tmp_path / "sample.wav"
    input_path.write_bytes(b"media")
    with pytest.raises(JobError, match="Translation is disabled"):
        run_job(
            input_path,
            _config(tmp_path),
            output_dir=tmp_path / "out",
            store=SQLiteStore(tmp_path / "state.sqlite3"),
            translate=True,
        )


def test_job_failure_is_persisted_at_active_stage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "sample.wav"
    input_path.write_bytes(b"media")
    store = SQLiteStore(tmp_path / "state.sqlite3")

    class BrokenASR:
        def transcribe(self, audio_path: Path, *, language=None, is_cancelled=None):
            raise RuntimeError("asr exploded")

    with pytest.raises(RuntimeError, match="asr exploded"):
        run_job(
            input_path,
            _config(tmp_path),
            output_dir=tmp_path / "out",
            store=store,
            asr_engine=BrokenASR(),
            vad_engine=FakeVAD(),
        )
    job = store.list_jobs()[0]
    assert job.status == JobStatus.FAILED
    asr_stage = next(stage for stage in store.list_stages(job.id) if stage.stage == StageName.ASR)
    assert asr_stage.status == StageStatus.FAILED
    assert asr_stage.error == "asr exploded"


def test_resume_reuses_valid_prior_artifacts_and_retries_failed_stage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patch_media(monkeypatch, tmp_path)
    input_path = tmp_path / "sample.wav"
    input_path.write_bytes(b"media")
    config = _config(tmp_path)
    store = SQLiteStore(tmp_path / "state.sqlite3")

    class FailOnceASR(FakeASR):
        def transcribe(
            self, audio_path: Path, *, language=None, is_cancelled=None
        ) -> Transcript:
            if self.calls == 0:
                self.calls += 1
                raise RuntimeError("temporary ASR failure")
            return super().transcribe(
                audio_path, language=language, is_cancelled=is_cancelled
            )

    asr = FailOnceASR()
    with pytest.raises(RuntimeError, match="temporary ASR failure"):
        run_job(
            input_path,
            config,
            output_dir=tmp_path / "out",
            store=store,
            asr_engine=asr,
            vad_engine=FakeVAD(),
        )
    failed_job = store.list_jobs()[0]
    assert failed_job.status == JobStatus.FAILED

    result = run_job(
        input_path,
        config,
        output_dir=tmp_path / "out",
        store=store,
        asr_engine=asr,
        resume_job_id=failed_job.id,
    )
    assert result.id == failed_job.id
    assert result.status == JobStatus.COMPLETED
    asr_stage = next(
        stage for stage in store.list_stages(result.id) if stage.stage == StageName.ASR
    )
    assert asr_stage.attempt == 2
    assert (tmp_path / "out" / "sample.srt").is_file()
    asr_artifacts = [
        artifact
        for artifact in store.list_artifacts(result.id)
        if artifact.kind == "asr-transcript-json"
    ]
    assert [Path(artifact.path).name for artifact in asr_artifacts] == [
        "transcript.asr.attempt-2.json"
    ]


def test_job_cli_lists_and_shows_empty_store(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from subforge.cli.app import app

    config_path = tmp_path / "cli.toml"
    config_path.write_text(
        f'[app]\ndata_dir = "{tmp_path / "data"}"\n', encoding="utf-8"
    )
    result = CliRunner().invoke(app, ["jobs", "list", "--config", str(config_path)])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == []


def test_export_cli_from_completed_job(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from subforge.cli.app import app

    data_dir = tmp_path / "data"
    config_path = tmp_path / "cli.toml"
    config_path.write_text(
        f'[app]\ndata_dir = "{data_dir}"\n', encoding="utf-8"
    )
    store = SQLiteStore(data_dir / "subforge.sqlite3")
    job = store.create_job(
        tmp_path / "episode.mkv",
        input_fingerprint="abc",
        config={
            "subtitle": {"formats": ["srt", "ass", "vtt", "json"]},
            "translation": {"target_language": "id", "target_languages": ["id"]},
        },
        output_dir=tmp_path / "output",
        stages=(StageName.PROBE, StageName.EXPORT),
    )
    transcript_path = tmp_path / "transcript.json"
    from subforge.engines.asr.faster_whisper import save_transcript

    save_transcript(
        Transcript(
            source_language="ja",
            media=TranscriptMedia(duration_ms=1000, source_path="media.wav"),
            model_name="fake",
            translation_statuses={"id": "completed"},
            segments=[
                TranscriptSegment(
                    id="s1", start_ms=100, end_ms=500, source_text="原文", translations={"id": "Teks"}
                )
            ],
        ),
        transcript_path,
    )
    store.start_stage(job.id, StageName.PROBE)
    store.complete_stage(job.id, StageName.PROBE)
    store.start_stage(job.id, StageName.EXPORT)
    store.register_artifact(
        job.id, StageName.EXPORT, transcript_path, kind="translated-transcript-json"
    )
    store.complete_stage(job.id, StageName.EXPORT)
    result = CliRunner().invoke(
        app,
        ["export", job.id, "--config", str(config_path), "--formats", "srt,json"],
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "output" / "episode.ja.srt").is_file()
    assert (tmp_path / "output" / "episode.id.srt").is_file()
    assert (tmp_path / "output" / "episode.subforge.json").is_file()
