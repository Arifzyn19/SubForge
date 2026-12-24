from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.domain.errors import DependencyError, InputMediaError
from subforge.media import probe as probe_mod
from subforge.media.probe import probe_media, validate_input_file


def test_validate_input_file_missing(tmp_path: Path) -> None:
    with pytest.raises(InputMediaError):
        validate_input_file(tmp_path / "missing.mp4", max_input_size_mb=10)


def test_validate_input_file_empty(tmp_path: Path) -> None:
    p = tmp_path / "empty.wav"
    p.write_bytes(b"")
    with pytest.raises(InputMediaError):
        validate_input_file(p, max_input_size_mb=10)


def test_validate_input_file_too_large(tmp_path: Path) -> None:
    p = tmp_path / "big.bin"
    p.write_bytes(b"12345")
    with pytest.raises(InputMediaError):
        validate_input_file(p, max_input_size_mb=0)


def test_probe_media_parses_audio_stream(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "in.mp4"
    media.write_bytes(b"fake")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        assert shell is False
        assert "-show_streams" in cmd
        payload = {
            "format": {"duration": "2.0", "format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
            "streams": [
                {"index": 0, "codec_type": "video", "codec_name": "h264"},
                {"index": 1, "codec_type": "audio", "codec_name": "aac", "sample_rate": "48000", "channels": 2},
            ],
        }
        return type("P", (), {"returncode": 0, "stdout": json.dumps(payload), "stderr": ""})()

    monkeypatch.setattr(probe_mod, "which", lambda _: "/usr/bin/ffprobe")
    monkeypatch.setattr(probe_mod.subprocess, "run", fake_run)

    info = probe_media(media, ffprobe_binary="ffprobe")
    assert info.has_audio is True
    assert info.duration_ms == 2000
    assert info.primary_audio is not None
    assert info.primary_audio.codec_name == "aac"
    assert info.primary_audio.sample_rate == 48000


def test_probe_media_no_audio(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "in.mp4"
    media.write_bytes(b"fake")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        payload = {"format": {"duration": "2.0"}, "streams": [{"codec_type": "video"}]}
        return type("P", (), {"returncode": 0, "stdout": json.dumps(payload), "stderr": ""})()

    monkeypatch.setattr(probe_mod, "which", lambda _: "/usr/bin/ffprobe")
    monkeypatch.setattr(probe_mod.subprocess, "run", fake_run)

    with pytest.raises(InputMediaError) as exc:
        probe_media(media)
    assert "No audio stream" in str(exc.value)


def test_probe_media_allows_no_audio_for_subtitle_import(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    media = tmp_path / "subtitles-only.mkv"
    media.write_bytes(b"fake")

    def fake_run(cmd, shell, check, capture_output, text, timeout):  # noqa: ANN001
        payload = {
            "format": {"duration": "2.0"},
            "streams": [{"index": 2, "codec_type": "subtitle", "codec_name": "ass"}],
        }
        return type("P", (), {"returncode": 0, "stdout": json.dumps(payload), "stderr": ""})()

    monkeypatch.setattr(probe_mod, "which", lambda _: "/usr/bin/ffprobe")
    monkeypatch.setattr(probe_mod.subprocess, "run", fake_run)

    info = probe_media(media, require_audio=False)
    assert not info.has_audio
    assert [stream.index for stream in info.subtitle_streams] == [2]


def test_probe_media_ffprobe_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    media = tmp_path / "in.mp4"
    media.write_bytes(b"fake")
    monkeypatch.setattr(probe_mod, "which", lambda _: None)
    with pytest.raises(DependencyError):
        probe_media(media, ffprobe_binary="ffprobe-missing")
