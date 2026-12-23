from __future__ import annotations

import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

from subforge.config.schema import ASRConfig
from subforge.engines.asr.faster_whisper import FasterWhisperEngine

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = REPO_ROOT / "runtime/models/asr/faster-whisper-tiny"


@pytest.mark.skipif(
    not MODEL_DIR.is_dir() or shutil.which("espeak-ng") is None,
    reason="local tiny model or espeak-ng fixture generator unavailable",
)
def test_local_asr_smoke_is_offline_and_returns_ms_timestamps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "fixture.wav"
    subprocess.run(
        [
            "espeak-ng",
            "-v",
            "en",
            "-s",
            "125",
            "-w",
            str(audio),
            "Hello, this is a short test sentence for SubForge speech recognition.",
        ],
        check=True,
        shell=False,
        capture_output=True,
        timeout=20,
    )

    config = ASRConfig(
        model=str(MODEL_DIR),
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        language="auto",
        beam_size=1,
        vad_filter=False,
        local_files_only=True,
    )
    old_hf_home = os.environ.get("HF_HOME")
    old_hf_offline = os.environ.get("HF_HUB_OFFLINE")
    old_transformers_offline = os.environ.get("TRANSFORMERS_OFFLINE")
    os.environ["HF_HOME"] = str(tmp_path / "empty-hf-cache")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"

    def reject_network(*args, **kwargs):
        raise AssertionError("local ASR attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", reject_network)
    try:
        transcript = FasterWhisperEngine(config).transcribe(audio)
    finally:
        if old_hf_home is None:
            os.environ.pop("HF_HOME", None)
        else:
            os.environ["HF_HOME"] = old_hf_home
        if old_hf_offline is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = old_hf_offline
        if old_transformers_offline is None:
            os.environ.pop("TRANSFORMERS_OFFLINE", None)
        else:
            os.environ["TRANSFORMERS_OFFLINE"] = old_transformers_offline

    assert transcript.source_language == "en"
    assert transcript.segments
    assert all(segment.start_ms < segment.end_ms for segment in transcript.segments)
    assert all(isinstance(segment.start_ms, int) for segment in transcript.segments)
