from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from shutil import which

from subforge.domain.errors import DependencyError, InputMediaError


@dataclass(frozen=True)
class AudioStreamInfo:
    index: int
    codec_name: str | None
    sample_rate: int | None
    channels: int | None
    duration_ms: int | None


@dataclass(frozen=True)
class SubtitleStreamInfo:
    index: int
    codec_name: str | None
    language: str | None
    title: str | None


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    size_bytes: int
    duration_ms: int | None
    format_name: str | None
    audio_streams: list[AudioStreamInfo]
    subtitle_streams: list[SubtitleStreamInfo] = field(default_factory=list)

    @property
    def has_audio(self) -> bool:
        return bool(self.audio_streams)

    @property
    def primary_audio(self) -> AudioStreamInfo | None:
        return self.audio_streams[0] if self.audio_streams else None


def _parse_duration_ms(value: object) -> int | None:
    if value is None:
        return None
    try:
        seconds = float(str(value))
    except (TypeError, ValueError):
        return None
    if seconds < 0:
        return None
    return int(round(seconds * 1000))


def _parse_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _run_ffprobe(ffprobe_binary: str, input_path: Path, *, timeout_seconds: int) -> dict:
    if which(ffprobe_binary) is None:
        raise DependencyError(
            f"ffprobe not found: '{ffprobe_binary}'. "
            "Install FFmpeg/ffprobe or set media.ffprobe_binary."
        )

    cmd = [
        ffprobe_binary,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(input_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as e:
        raise DependencyError(f"ffprobe not found: '{ffprobe_binary}'") from e
    except subprocess.TimeoutExpired as e:
        raise InputMediaError(
            f"ffprobe timed out after {timeout_seconds}s: {input_path.name}"
        ) from e

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        detail = f": {stderr.splitlines()[-1]}" if stderr else ""
        raise InputMediaError(f"ffprobe failed for '{input_path.name}'{detail}")

    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as e:
        raise InputMediaError(f"ffprobe returned invalid JSON for '{input_path.name}'") from e
    if not isinstance(data, dict):
        raise InputMediaError(f"ffprobe returned unexpected output for '{input_path.name}'")
    return data


def validate_input_file(path: Path, *, max_input_size_mb: int) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        raise InputMediaError(f"Input file not found: {resolved}")
    if not resolved.is_file():
        raise InputMediaError(f"Input path is not a file: {resolved}")
    if not os_access_readable(resolved):
        raise InputMediaError(f"Input file is not readable: {resolved}")
    size = resolved.stat().st_size
    if size <= 0:
        raise InputMediaError(f"Input file is empty: {resolved}")
    max_bytes = max_input_size_mb * 1024 * 1024
    if size > max_bytes:
        raise InputMediaError(
            f"Input file is too large ({size} bytes > limit {max_bytes} bytes): {resolved.name}"
        )
    return resolved


def os_access_readable(path: Path) -> bool:
    try:
        with path.open("rb"):
            pass
        return True
    except OSError:
        return False


def probe_media(
    input_path: str | Path,
    *,
    ffprobe_binary: str = "ffprobe",
    max_input_size_mb: int = 4096,
    timeout_seconds: int = 30,
    require_audio: bool = True,
) -> MediaInfo:
    path = validate_input_file(Path(input_path), max_input_size_mb=max_input_size_mb)
    raw = _run_ffprobe(ffprobe_binary, path, timeout_seconds=timeout_seconds)

    streams_raw = raw.get("streams")
    if not isinstance(streams_raw, list):
        streams_raw = []
    format_raw = raw.get("format")
    if not isinstance(format_raw, dict):
        format_raw = {}

    audio_streams: list[AudioStreamInfo] = []
    subtitle_streams: list[SubtitleStreamInfo] = []
    for stream in streams_raw:
        if not isinstance(stream, dict):
            continue
        if stream.get("codec_type") == "audio":
            duration_ms = _parse_duration_ms(stream.get("duration"))
            if duration_ms is None:
                # some containers only expose format duration
                duration_ms = _parse_duration_ms(format_raw.get("duration"))
            audio_streams.append(
                AudioStreamInfo(
                    index=_parse_int(stream.get("index")) or 0,
                    codec_name=str(stream.get("codec_name")) if stream.get("codec_name") else None,
                    sample_rate=_parse_int(stream.get("sample_rate")),
                    channels=_parse_int(stream.get("channels")),
                    duration_ms=duration_ms,
                )
            )
        elif stream.get("codec_type") == "subtitle":
            tags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
            subtitle_streams.append(
                SubtitleStreamInfo(
                    index=_parse_int(stream.get("index")) or 0,
                    codec_name=str(stream.get("codec_name")) if stream.get("codec_name") else None,
                    language=str(tags["language"]) if tags.get("language") else None,
                    title=str(tags["title"]) if tags.get("title") else None,
                )
            )

    duration_ms = _parse_duration_ms(format_raw.get("duration"))
    if duration_ms is None and audio_streams:
        duration_ms = audio_streams[0].duration_ms

    info = MediaInfo(
        path=path,
        size_bytes=path.stat().st_size,
        duration_ms=duration_ms,
        format_name=str(format_raw.get("format_name")) if format_raw.get("format_name") else None,
        audio_streams=audio_streams,
        subtitle_streams=subtitle_streams,
    )

    if require_audio and not info.has_audio:
        raise InputMediaError(f"No audio stream found in input: {path.name}")
    return info
