from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from subforge.config.schema import VADConfig
from subforge.domain.errors import DependencyError, InputMediaError, ModelError
from subforge.domain.protocols import VADEngine

_DECODER: Callable[[str], Any] | None = None
_GET_SPEECH_TIMESTAMPS: Callable[..., list[dict[str, int]]] | None = None


class SileroVADEngine(VADEngine):
    """faster-whisper's bundled Silero VAD; returns media-time ms regions."""

    def __init__(self, config: VADConfig, *, sample_rate: int = 16000) -> None:
        self.config = config
        self.sample_rate = sample_rate

    def detect(self, audio_path: Path) -> list[tuple[int, int]]:
        path = audio_path.expanduser().resolve()
        if not path.is_file() or path.stat().st_size == 0:
            raise InputMediaError(f"Audio input not found or empty: {path}")
        if not self.config.enabled:
            return []

        decode_audio, get_speech_timestamps = _load_vad()
        try:
            audio = decode_audio(str(path), sampling_rate=self.sample_rate)
            regions = get_speech_timestamps(
                audio,
                sampling_rate=self.sample_rate,
                threshold=self.config.threshold,
                min_speech_duration_ms=self.config.min_speech_duration_ms,
                min_silence_duration_ms=self.config.min_silence_duration_ms,
                speech_pad_ms=self.config.speech_pad_ms,
            )
        except (OSError, ValueError, RuntimeError) as e:
            raise ModelError(f"VAD failed for '{path.name}': {e}") from e

        duration_ms = round(len(audio) * 1000 / self.sample_rate)
        result: list[tuple[int, int]] = []
        for region in regions:
            start = max(0, round(int(region["start"]) * 1000 / self.sample_rate))
            end = min(duration_ms, round(int(region["end"]) * 1000 / self.sample_rate))
            if end > start:
                result.append((start, end))
        return result


def _load_vad() -> tuple[Callable[[str], Any], Callable[..., list[dict[str, int]]]]:
    global _DECODER, _GET_SPEECH_TIMESTAMPS
    if _DECODER is not None and _GET_SPEECH_TIMESTAMPS is not None:
        return _DECODER, _GET_SPEECH_TIMESTAMPS
    try:
        from faster_whisper import decode_audio
        from faster_whisper.vad import get_speech_timestamps
    except ImportError as e:
        raise DependencyError(
            "faster-whisper is required for Silero VAD; install SubForge with the 'asr' extra"
        ) from e
    _DECODER = decode_audio
    _GET_SPEECH_TIMESTAMPS = get_speech_timestamps
    return _DECODER, _GET_SPEECH_TIMESTAMPS
