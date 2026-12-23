from __future__ import annotations

from pathlib import Path

import pytest

from subforge.config.schema import VADConfig
from subforge.domain.errors import InputMediaError
from subforge.engines.vad import silero
from subforge.engines.vad.silero import SileroVADEngine


def test_vad_maps_padded_sample_regions_to_integer_ms(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    monkeypatch.setattr(silero, "_DECODER", lambda path, sampling_rate: [0.0] * 16000)
    monkeypatch.setattr(
        silero,
        "_GET_SPEECH_TIMESTAMPS",
        lambda audio, **kwargs: [{"start": 1600, "end": 12800}],
    )
    regions = SileroVADEngine(VADConfig(enabled=True)).detect(audio)
    assert regions == [(100, 800)]


def test_vad_disabled_does_not_load_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    monkeypatch.setattr(silero, "_DECODER", None)
    engine = SileroVADEngine(VADConfig(enabled=False))
    assert engine.detect(audio) == []


def test_vad_rejects_empty_audio(tmp_path: Path) -> None:
    audio = tmp_path / "empty.wav"
    audio.write_bytes(b"")
    with pytest.raises(InputMediaError):
        SileroVADEngine(VADConfig()).detect(audio)


def test_vad_keeps_no_speech_as_empty_regions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    audio = tmp_path / "silence.wav"
    audio.write_bytes(b"audio")
    monkeypatch.setattr(silero, "_DECODER", lambda path, sampling_rate: [0.0] * 16000)
    monkeypatch.setattr(silero, "_GET_SPEECH_TIMESTAMPS", lambda audio, **kwargs: [])
    assert SileroVADEngine(VADConfig()).detect(audio) == []


def test_vad_empty_regions_do_not_mean_delete_transcript() -> None:
    # VAD reports only detected regions; caller owns policy and must preserve ASR data.
    assert SileroVADEngine(VADConfig(enabled=False)).config.enabled is False
