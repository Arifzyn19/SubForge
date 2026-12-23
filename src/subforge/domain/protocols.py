from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from subforge.domain.transcript import Transcript
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationResult,
    TranslationUnit,
)
from subforge.subtitles.models import SubtitleDocument

ProgressCallback = Callable[[int, int], None]
CancellationCheck = Callable[[], bool]


class ASREngine(Protocol):
    def transcribe(
        self,
        audio_path: Path,
        *,
        language: str | None = None,
        progress: ProgressCallback | None = None,
        is_cancelled: CancellationCheck | None = None,
    ) -> Transcript: ...


class AlignmentEngine(Protocol):
    def align(self, transcript: Transcript) -> Transcript: ...


class VADEngine(Protocol):
    def detect(self, audio_path: Path) -> list[tuple[int, int]]: ...


class TranslationEngine(Protocol):
    def translate(
        self,
        units: list[TranslationUnit],
        context: TranslationContext,
        options: TranslationOptions,
    ) -> list[TranslationResult]: ...


class SubtitleFormatter(Protocol):
    def format(
        self, transcript: Transcript, *, format: str, language: str
    ) -> SubtitleDocument: ...
