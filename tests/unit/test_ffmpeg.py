from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from subforge.config.schema import MediaConfig
from subforge.domain.errors import DependencyError, InputMediaError
from subforge.media import ffmpeg as ffmpeg_mod


def _cfg(**kwargs) -> MediaConfig:
    return MediaConfig(**kwargs)


def test_build_extract_command_has_safe_args(tmp_path: Path) -> None:
    inp = tmp_path / "in file.mp4"
    out = tmp_path / "out.wav"
    cmd = ffmpeg_mod.build_extract_command(
        ffmpeg_binary="ffmpeg",
        input_path=inp,
        output_path=out,
        sample_rate=16000,
        channels=1,
        normalize_audio=False,
    )
    assert cmd[0] == "ffmpeg"
    assert "-vn" in cmd
    assert "-ar" in cmd and "16000" in cmd
    assert str(inp) in cmd
    assert str(out) == cmd[-1]


def test_extract_subtitle_maps_exact_stream_and_publishes_atomically(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    inp = tmp_path / "in file.mkv"
    inp.write_bytes(b"video")
    output = tmp_path / "work" / "source.srt"
    monkeypatch.setattr(ffmpeg_mod, "which", lambda _: "/usr/bin/ffmpeg")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        assert shell is False
        assert cmd[cmd.index("-map") + 1] == "0:5"
        assert cmd[cmd.index("-c:s") + 1] == "srt"
        Path(cmd[-1]).write_text("subtitle", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(ffmpeg_mod.subprocess, "run", fake_run)
    result = ffmpeg_mod.extract_subtitle_srt(inp, 5, output)

    assert result == output
    assert output.read_text(encoding="utf-8") == "subtitle"
    with pytest.raises(InputMediaError, match="already exists"):
        ffmpeg_mod.extract_subtitle_srt(inp, 5, output)


def test_extract_ass_stream_keeps_ass_format(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inp = tmp_path / "in.mkv"
    inp.write_bytes(b"video")
    output = tmp_path / "source.ass"
    monkeypatch.setattr(ffmpeg_mod, "which", lambda _: "/usr/bin/ffmpeg")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        assert cmd[cmd.index("-c:s") + 1] == "copy"
        Path(cmd[-1]).write_text("[Events]", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(ffmpeg_mod.subprocess, "run", fake_run)
    ffmpeg_mod.extract_subtitle_srt(inp, 5, output, output_format="ass")
    assert output.read_text(encoding="utf-8") == "[Events]"


def test_extract_audio_missing_ffmpeg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inp = tmp_path / "in.mp4"
    inp.write_bytes(b"fake")
    monkeypatch.setattr(ffmpeg_mod, "which", lambda _: None)
    with pytest.raises(DependencyError):
        ffmpeg_mod.extract_audio(inp, tmp_path / "out", media_config=_cfg())


def test_extract_audio_cleans_temp_on_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inp = tmp_path / "in.mp4"
    inp.write_bytes(b"fake")
    outdir = tmp_path / "out"

    monkeypatch.setattr(ffmpeg_mod, "which", lambda _: "/usr/bin/ffmpeg")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        assert shell is False
        # create temp file to ensure cleanup path runs
        Path(cmd[-1]).write_bytes(b"partial")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")

    monkeypatch.setattr(ffmpeg_mod.subprocess, "run", fake_run)

    with pytest.raises(InputMediaError) as exc:
        ffmpeg_mod.extract_audio(inp, outdir, media_config=_cfg(), duration_ms=1000)
    assert "ffmpeg failed" in str(exc.value)
    assert not list(outdir.glob("*.tmp"))


def test_extract_audio_success_renames_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inp = tmp_path / "clip.mp4"
    inp.write_bytes(b"fake")
    outdir = tmp_path / "out"
    monkeypatch.setattr(ffmpeg_mod, "which", lambda _: "/usr/bin/ffmpeg")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        assert shell is False
        Path(cmd[-1]).write_bytes(b"RIFFfakewav")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(ffmpeg_mod.subprocess, "run", fake_run)
    res = ffmpeg_mod.extract_audio(inp, outdir, media_config=_cfg(), duration_ms=2000)
    assert res.output_path.exists()
    assert res.output_path.read_bytes() == b"RIFFfakewav"
    assert not list(outdir.glob("*.tmp"))
