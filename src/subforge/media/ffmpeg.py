from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from shutil import which

from subforge.config.schema import MediaConfig
from subforge.domain.errors import DependencyError, InputMediaError
from subforge.utils.paths import ensure_dir, safe_stem


@dataclass(frozen=True)
class AudioExtractionResult:
    input_path: Path
    output_path: Path
    sample_rate: int
    channels: int
    duration_ms: int | None
    command: list[str]


def _require_binary(binary: str, tool_name: str) -> None:
    if which(binary) is None:
        raise DependencyError(
            f"{tool_name} not found: '{binary}'. Install FFmpeg or set media.{tool_name}_binary."
        )


def build_extract_command(
    *,
    ffmpeg_binary: str,
    input_path: Path,
    output_path: Path,
    sample_rate: int,
    channels: int,
    normalize_audio: bool,
) -> list[str]:
    cmd = [
        ffmpeg_binary,
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-sn",
        "-dn",
        "-ac",
        str(channels),
        "-ar",
        str(sample_rate),
    ]
    if normalize_audio:
        # Conservative loudness normalization; optional and off by default.
        cmd += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
    cmd += ["-c:a", "pcm_s16le", str(output_path)]
    return cmd


def ensure_disk_space(target_dir: Path, required_bytes: int) -> None:
    ensure_dir(target_dir)
    usage = shutil.disk_usage(target_dir)
    # keep a small safety margin
    margin = 64 * 1024 * 1024
    if usage.free < required_bytes + margin:
        raise InputMediaError(
            "Insufficient disk space in "
            f"{target_dir}: need ~{required_bytes + margin} bytes, have {usage.free} bytes"
        )


def extract_audio(
    input_path: Path,
    output_dir: Path,
    *,
    media_config: MediaConfig,
    duration_ms: int | None = None,
    timeout_seconds: int = 600,
    overwrite: bool = False,
) -> AudioExtractionResult:
    if not input_path.exists() or not input_path.is_file():
        raise InputMediaError(f"Input file not found: {input_path}")
    _require_binary(media_config.ffmpeg_binary, "ffmpeg")

    ensure_dir(output_dir)
    stem = safe_stem(input_path.name)
    output_path = output_dir / f"{stem}.audio.{media_config.audio_format}"
    if output_path.exists() and not overwrite:
        raise InputMediaError(f"Output already exists: {output_path}")

    # Rough estimate: pcm_s16le bytes = sample_rate * channels * 2 * seconds.
    estimated_bytes = 0
    if duration_ms and duration_ms > 0:
        seconds = duration_ms / 1000
        estimated_bytes = int(
            seconds * media_config.audio_sample_rate * media_config.audio_channels * 2
        )
    # fall back to source size when duration unknown
    estimated_bytes = max(estimated_bytes, input_path.stat().st_size // 2, 1024 * 1024)
    ensure_disk_space(output_dir, estimated_bytes)

    cmd = build_extract_command(
        ffmpeg_binary=media_config.ffmpeg_binary,
        input_path=input_path,
        output_path=output_path,
        sample_rate=media_config.audio_sample_rate,
        channels=media_config.audio_channels,
        normalize_audio=media_config.normalize_audio,
    )

    # Keep the output suffix so FFmpeg can infer the muxer; unique temp avoids collisions.
    with tempfile.NamedTemporaryFile(
        dir=output_dir, prefix=f".{output_path.stem}.", suffix=output_path.suffix
    ) as temp_file:
        tmp_path = Path(temp_file.name)
    tmp_cmd = cmd[:-1] + [str(tmp_path)]
    try:
        proc = subprocess.run(
            tmp_cmd,
            shell=False,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except FileNotFoundError as e:
        _cleanup_temp(tmp_path)
        raise DependencyError(f"ffmpeg not found: '{media_config.ffmpeg_binary}'") from e
    except subprocess.TimeoutExpired as e:
        _cleanup_temp(tmp_path)
        raise InputMediaError(
            f"ffmpeg timed out after {timeout_seconds}s while extracting '{input_path.name}'"
        ) from e
    except OSError as e:
        _cleanup_temp(tmp_path)
        raise InputMediaError(f"Failed to run ffmpeg for '{input_path.name}': {e}") from e

    if proc.returncode != 0:
        _cleanup_temp(tmp_path)
        stderr = (proc.stderr or "").strip()
        detail = f": {stderr.splitlines()[-1]}" if stderr else ""
        raise InputMediaError(f"ffmpeg failed for '{input_path.name}'{detail}")

    if not tmp_path.exists() or tmp_path.stat().st_size == 0:
        _cleanup_temp(tmp_path)
        raise InputMediaError(f"ffmpeg produced no audio output for '{input_path.name}'")

    try:
        if overwrite:
            os.replace(tmp_path, output_path)
        else:
            os.link(tmp_path, output_path)
            tmp_path.unlink()
    except FileExistsError as e:
        _cleanup_temp(tmp_path)
        raise InputMediaError(f"Output already exists: {output_path}") from e
    return AudioExtractionResult(
        input_path=input_path,
        output_path=output_path,
        sample_rate=media_config.audio_sample_rate,
        channels=media_config.audio_channels,
        duration_ms=duration_ms,
        command=cmd,
    )


def extract_subtitle_srt(
    input_path: Path,
    stream_index: int,
    output_path: Path,
    *,
    ffmpeg_binary: str = "ffmpeg",
    timeout_seconds: int = 120,
    overwrite: bool = False,
    output_format: str = "srt",
) -> Path:
    if output_format not in {"srt", "ass"}:
        raise InputMediaError(f"Unsupported extracted subtitle format: {output_format}")
    if stream_index < 0:
        raise InputMediaError("Subtitle stream index must be non-negative")
    if not input_path.is_file():
        raise InputMediaError(f"Input file not found: {input_path}")
    _require_binary(ffmpeg_binary, "ffmpeg")
    if output_path.suffix.lower() != f".{output_format}":
        raise InputMediaError(f"Extracted subtitle output must use .{output_format}")
    ensure_dir(output_path.parent)
    if output_path.exists() and not overwrite:
        raise InputMediaError(f"Output already exists: {output_path}")
    with tempfile.NamedTemporaryFile(
        dir=output_path.parent,
        prefix=f".{output_path.name}.",
        suffix=f".{output_format}",
        delete=False,
    ) as temp_file:
        temporary = Path(temp_file.name)
    cmd = [
        ffmpeg_binary, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", str(input_path), "-map", f"0:{stream_index}",
        "-c:s", "copy" if output_format == "ass" else "srt", str(temporary),
    ]
    try:
        try:
            proc = subprocess.run(
                cmd, shell=False, check=False, capture_output=True, text=True,
                timeout=timeout_seconds,
            )
        except FileNotFoundError as error:
            raise DependencyError(f"ffmpeg not found: '{ffmpeg_binary}'") from error
        except subprocess.TimeoutExpired as error:
            raise InputMediaError(
                f"ffmpeg timed out after {timeout_seconds}s while extracting subtitles"
            ) from error
        if proc.returncode != 0:
            detail = (proc.stderr or "").strip().splitlines()
            raise InputMediaError(
                f"ffmpeg failed to extract subtitle stream {stream_index}"
                + (f": {detail[-1]}" if detail else "")
            )
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise InputMediaError("Embedded subtitle stream produced no text subtitles")
        if overwrite:
            os.replace(temporary, output_path)
        else:
            os.link(temporary, output_path)
        return output_path
    except FileExistsError as error:
        raise InputMediaError(f"Output already exists: {output_path}") from error
    except OSError as error:
        raise InputMediaError(f"Could not save extracted subtitles: {error}") from error
    finally:
        _cleanup_temp(temporary)


def _cleanup_temp(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        # best-effort cleanup; caller already has an error to report
        pass
