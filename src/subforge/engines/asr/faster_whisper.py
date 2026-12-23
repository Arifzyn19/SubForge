from __future__ import annotations

import importlib.metadata
import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from subforge.config.schema import ASRConfig
from subforge.domain.errors import CancelledError, DependencyError, InputMediaError, ModelError
from subforge.domain.protocols import ASREngine
from subforge.domain.transcript import (
    Transcript,
    TranscriptMedia,
    TranscriptSegment,
    TranscriptWord,
)
from subforge.models.registry import normalize_language_tag

_FASTER_WHISPER_CLASS: Any | None = None


class FasterWhisperEngine(ASREngine):
    """Lazy-loaded faster-whisper adapter. Model names must resolve locally."""

    def __init__(self, config: ASRConfig, *, model_name: str | None = None) -> None:
        self.config = config
        self.model_name = model_name or config.model
        self._model: Any | None = None

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        whisper_model = _FASTER_WHISPER_CLASS
        if whisper_model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as e:
                raise DependencyError(
                    "faster-whisper is not installed; install SubForge with the 'asr' extra"
                ) from e
            whisper_model = WhisperModel

        model_path = Path(self.model_name).expanduser()
        if not model_path.exists() and self.model_name in {
            "tiny", "tiny.en", "base", "base.en", "small", "small.en",
            "medium", "medium.en", "large-v2", "large-v3", "large-v3-turbo",
        }:
            # Local-only guarantee: avoid passing named Hub models which auto-download.
            raise ModelError(
                f"ASR model is not a local path: {self.model_name}. Use an installed model path."
            )
        if not model_path.exists() and not model_path.is_absolute():
            raise ModelError(
                f"ASR model path must be local and explicit: {self.model_name}"
            )
        if self.config.local_files_only and not model_path.is_dir():
            raise ModelError(
                f"Offline mode requires an existing local ASR model directory: {model_path}"
            )
        if not model_path.exists():
            raise ModelError(f"ASR model not found: {model_path}")
        if not model_path.is_dir():
            raise ModelError(f"ASR model path is not a directory: {model_path}")

        try:
            self._model = whisper_model(
                str(model_path),
                device=self.config.device,
                compute_type=self.config.compute_type,
                cpu_threads=self.config.cpu_threads,
                local_files_only=self.config.local_files_only,
            )
        except (OSError, ValueError, RuntimeError) as e:
            raise ModelError(f"Could not load ASR model at {model_path}: {e}") from e
        return self._model

    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str | None = None,
        progress: Callable[[int, int], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> Transcript:
        audio_path = audio_path.expanduser().resolve()
        if not audio_path.exists() or not audio_path.is_file():
            raise InputMediaError(f"Audio input not found: {audio_path}")
        if audio_path.stat().st_size <= 0:
            raise InputMediaError(f"Audio input is empty: {audio_path}")

        model = self._load_model()
        selected_language = language
        if selected_language is None:
            selected_language = None if self.config.language == "auto" else self.config.language
        if selected_language is not None and selected_language.strip().lower() == "auto":
            selected_language = None
        requested_language = "auto" if selected_language is None else selected_language
        if selected_language is not None:
            try:
                # faster-whisper consumes ISO language codes; retain the full requested tag.
                selected_language = normalize_language_tag(selected_language).split("-")[0]
            except ValueError as error:
                raise ModelError(str(error)) from error

        try:
            raw_segments, info = model.transcribe(
                str(audio_path),
                language=selected_language,
                beam_size=self.config.beam_size,
                # VAD is a separate, inspectable stage (Phase 04).
                vad_filter=False,
                word_timestamps=self.config.word_timestamps,
            )
            # faster-whisper yields lazily; cancellation and progress are checked as it is consumed.
            segments = []
            total_hint = max(1, int(round(float(info.duration or 0) * 1000)))
            for index, raw in enumerate(raw_segments, start=1):
                if is_cancelled is not None and is_cancelled():
                    raise CancelledError()
                start_ms = max(0, int(round(float(raw.start) * 1000)))
                end_ms = max(start_ms + 1, int(round(float(raw.end) * 1000)))
                words = []
                for word in getattr(raw, "words", None) or []:
                    word_start = max(start_ms, int(round(float(word.start) * 1000)))
                    word_end = min(end_ms, max(word_start + 1, int(round(float(word.end) * 1000))))
                    if word_end > end_ms:
                        continue
                    words.append(
                        TranscriptWord(
                            start_ms=word_start,
                            end_ms=word_end,
                            text=str(word.word),
                            confidence=_probability(getattr(word, "probability", None)),
                        )
                    )
                segments.append(
                    TranscriptSegment(
                        id=f"seg-{index:06d}",
                        start_ms=start_ms,
                        end_ms=end_ms,
                        source_text=str(raw.text).strip(),
                        confidence=_probability(getattr(raw, "avg_logprob", None), logprob=True),
                        words=words,
                        flags=["vad-filter-requested-but-not-applied"]
                        if self.config.vad_filter
                        else [],
                    )
                )
                if progress is not None:
                    progress(min(end_ms, total_hint), total_hint)
        except CancelledError:
            raise
        except (OSError, ValueError, RuntimeError) as e:
            raise ModelError(f"ASR transcription failed for '{audio_path.name}': {e}") from e

        duration_ms = max(
            int(round(float(getattr(info, "duration", 0) or 0) * 1000)),
            max((segment.end_ms for segment in segments), default=0),
        )
        try:
            return Transcript(
                requested_language=requested_language,
                detected_language=(
                    getattr(info, "language", None) if requested_language == "auto" else None
                ),
                detection_confidence=(
                    _probability(getattr(info, "language_probability", None))
                    if requested_language == "auto"
                    else None
                ),
                transcription_status="completed",
                segment_language_detection="unsupported",
                source_language=getattr(info, "language", None),
                language_probability=_probability(getattr(info, "language_probability", None)),
                media=TranscriptMedia(duration_ms=duration_ms, source_path=audio_path.name),
                model_name=self.model_name,
                segments=segments,
            )
        except ValidationError as e:
            raise ModelError(f"ASR returned invalid transcript: {e}") from e

    @staticmethod
    def version() -> str | None:
        try:
            return importlib.metadata.version("faster-whisper")
        except importlib.metadata.PackageNotFoundError:
            return None


def save_transcript(transcript: Transcript, path: Path) -> Path:
    """Write transcript JSON atomically; avoid leaving partial artifacts."""
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = transcript.model_dump(mode="json")
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary = file.name
            file.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
    return path


def load_transcript(path: Path) -> Transcript:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise InputMediaError(f"Transcript artifact not found: {path}")
    try:
        return Transcript.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as e:
        raise ModelError(f"Transcript artifact is invalid: {path.name}: {e}") from e


def _probability(value: object, *, logprob: bool = False) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if logprob:
        # avg_logprob is not a probability; do not mislabel it as confidence.
        return None
    return max(0.0, min(1.0, number))
