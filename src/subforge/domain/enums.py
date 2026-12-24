from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class StageName(StrEnum):
    PROBE = "probe"
    IMPORT_SUBTITLES = "import_subtitles"
    EXTRACT = "extract"
    VAD = "vad"
    ASR = "asr"
    ALIGN = "align"
    TRANSLATE = "translate"
    EXPORT = "export"


class StageStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
