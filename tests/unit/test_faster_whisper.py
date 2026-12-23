from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from subforge.config.schema import ASRConfig
from subforge.domain.errors import CancelledError, ModelError
from subforge.engines.asr import faster_whisper as adapter
from subforge.engines.asr.faster_whisper import FasterWhisperEngine, save_transcript


class FakeModel:
    def __init__(self) -> None:
        self.kwargs = None

    def transcribe(self, audio_path: str, **kwargs):
        self.kwargs = kwargs
        return iter(
            [
                SimpleNamespace(
                    start=0.1,
                    end=0.8,
                    text=" hello",
                    avg_logprob=-0.2,
                    words=[SimpleNamespace(start=0.1, end=0.4, word=" hello", probability=0.95)],
                ),
                SimpleNamespace(
                    start=0.9,
                    end=1.5,
                    text=" world",
                    avg_logprob=-0.1,
                    words=[],
                ),
            ]
        ), SimpleNamespace(duration=2.0, language="en", language_probability=0.91)


def test_adapter_lazy_loads_and_normalizes_timestamps(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    fake = FakeModel()

    def fake_whisper_model(*args, **kwargs):
        assert kwargs["local_files_only"] is True
        assert kwargs["cpu_threads"] == 2
        return fake

    monkeypatch.setattr(adapter, "_FASTER_WHISPER_CLASS", fake_whisper_model, raising=False)
    engine = FasterWhisperEngine(
        ASRConfig(model=str(model_dir), language="auto", cpu_threads=2, word_timestamps=True)
    )
    assert engine._model is None  # construction/help path must not load weights
    progress: list[tuple[int, int]] = []
    transcript = engine.transcribe(audio, progress=lambda done, total: progress.append((done, total)))
    assert transcript.source_language == "en"
    assert transcript.language_probability == 0.91
    assert transcript.requested_language == "auto"
    assert transcript.detected_language == "en"
    assert transcript.detection_confidence == 0.91
    assert transcript.transcription_status == "completed"
    assert transcript.segment_language_detection == "unsupported"
    assert transcript.segments[0].start_ms == 100
    assert transcript.segments[0].end_ms == 800
    assert transcript.segments[0].words[0].start_ms == 100
    assert fake.kwargs["language"] is None
    assert fake.kwargs["vad_filter"] is False
    assert fake.kwargs["word_timestamps"] is True
    assert progress[-1] == (1500, 2000)


def test_adapter_manual_language_preserves_tag_and_passes_backend_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    fake = FakeModel()
    monkeypatch.setattr(adapter, "_FASTER_WHISPER_CLASS", lambda *a, **k: fake)
    transcript = FasterWhisperEngine(
        ASRConfig(model=str(model_dir), language="zh-Hans")
    ).transcribe(audio)
    assert fake.kwargs["language"] == "zh"
    assert transcript.requested_language == "zh-Hans"
    assert transcript.detected_language is None
    assert transcript.detection_confidence is None


def test_adapter_honors_cancel_checkpoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    monkeypatch.setattr(adapter, "_FASTER_WHISPER_CLASS", lambda *a, **k: FakeModel(), raising=False)
    engine = FasterWhisperEngine(ASRConfig(model=str(model_dir)))
    with pytest.raises(CancelledError):
        engine.transcribe(audio, is_cancelled=lambda: True)


def test_adapter_refuses_named_model_to_prevent_implicit_download(tmp_path: Path) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    engine = FasterWhisperEngine(ASRConfig(model="tiny"))
    with pytest.raises(ModelError, match="local path"):
        engine.transcribe(audio)


def test_adapter_handles_fake_runtime_without_optional_dependency(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    fake = FakeModel()
    monkeypatch.setattr(adapter, "_FASTER_WHISPER_CLASS", lambda *a, **k: fake, raising=False)
    engine = FasterWhisperEngine(ASRConfig(model=str(model_dir)))
    result = engine.transcribe(audio)
    assert len(result.segments) == 2


def test_save_transcript_writes_json_atomically(tmp_path: Path) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"wav")
    # Avoid loading real weights; use the adapter seam.
    engine = FasterWhisperEngine(ASRConfig(model=str(model_dir)))
    engine._model = FakeModel()
    result = engine.transcribe(audio)
    path = save_transcript(result, tmp_path / "transcript.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.1"
    assert data["segments"][0]["start_ms"] == 100
    assert not list(tmp_path.glob(".*.tmp"))
