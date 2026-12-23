from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from subforge.config.schema import MediaConfig
from subforge.domain.errors import InputMediaError
from subforge.media.ffmpeg import extract_audio
from subforge.media.probe import probe_media


def _has_ffmpeg() -> bool:
    return subprocess.run(["bash", "-lc", "command -v ffmpeg && command -v ffprobe"], capture_output=True, text=True).returncode == 0


@pytest.mark.skipif(not _has_ffmpeg(), reason="ffmpeg/ffprobe not available")
def test_probe_and_extract_real_fixture(tmp_path: Path) -> None:
    inp = tmp_path / "tone input.mp4"
    # synthetic legal fixture
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1",
        "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        str(inp),
    ]
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-500:]

    info = probe_media(inp, ffprobe_binary="ffprobe")
    assert info.has_audio
    assert info.duration_ms is not None

    out_dir = tmp_path / "workspace" / "audio"
    result = extract_audio(inp, out_dir, media_config=MediaConfig(), duration_ms=info.duration_ms)
    assert result.output_path.exists()
    assert result.output_path.suffix == ".wav"

    probe_out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of", "default=nk=1:nw=1", str(result.output_path)],
        shell=False, capture_output=True, text=True,
    )
    assert probe_out.returncode == 0
    lines = [line.strip() for line in probe_out.stdout.splitlines() if line.strip()]
    assert "pcm_s16le" in lines
    assert "16000" in lines
    assert "1" in lines


@pytest.mark.skipif(not _has_ffmpeg(), reason="ffmpeg/ffprobe not available")
def test_extract_rejects_no_audio(tmp_path: Path) -> None:
    inp = tmp_path / "silent.mp4"
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(inp)]
    proc = subprocess.run(cmd, shell=False, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-500:]

    # probe should fail clearly (no audio)
    with pytest.raises(InputMediaError):
        probe_media(inp)
