from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from subforge.config.schema import VADConfig
from subforge.engines.vad.silero import SileroVADEngine


@pytest.mark.skipif(shutil.which("espeak-ng") is None, reason="espeak-ng unavailable")
def test_local_vad_finds_speech_keeps_padding_and_ignores_silence(tmp_path: Path) -> None:
    speech = tmp_path / "speech.wav"
    combined = tmp_path / "silence-speech-silence.wav"
    subprocess.run(
        ["espeak-ng", "-v", "en", "-s", "125", "-w", str(speech), "This is a VAD test."],
        check=True,
        shell=False,
        capture_output=True,
        timeout=20,
    )
    with wave.open(str(speech), "rb") as source:
        params = source.getparams()
        speech_frames = source.readframes(source.getnframes())
    silence = b"\x00\x00" * params.framerate
    with wave.open(str(combined), "wb") as target:
        target.setparams(params)
        target.writeframes(silence)
        target.writeframes(speech_frames)
        target.writeframes(silence)

    engine = SileroVADEngine(
        VADConfig(
            enabled=True,
            threshold=0.5,
            min_speech_duration_ms=100,
            min_silence_duration_ms=300,
            speech_pad_ms=200,
        )
    )
    regions = engine.detect(combined)
    assert len(regions) == 1
    start_ms, end_ms = regions[0]
    assert 400 <= start_ms < 1200  # initial silence is not reported
    assert end_ms < 6000  # trailing silence is not reported

    silence_only = tmp_path / "silence.wav"
    with wave.open(str(silence_only), "wb") as target:
        target.setparams(params)
        target.writeframes(silence * 2)
    assert engine.detect(silence_only) == []
