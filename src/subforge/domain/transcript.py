from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TranscriptMedia(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    duration_ms: int = Field(ge=0)
    source_path: str


class SpeechRegion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def valid_interval(self) -> SpeechRegion:
        if self.end_ms <= self.start_ms:
            raise ValueError("speech region end_ms must be greater than start_ms")
        return self


class TranscriptSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    source_text: str
    translated_text: str | None = None
    translations: dict[str, str] = Field(default_factory=dict)
    translation_statuses: dict[str, Literal["completed", "failed"]] = Field(
        default_factory=dict
    )
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    translation_status: str = "pending"
    words: list[TranscriptWord] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    speech_regions: list[SpeechRegion] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_interval(self) -> TranscriptSegment:
        if self.end_ms <= self.start_ms:
            raise ValueError("segment end_ms must be greater than start_ms")
        for word in self.words:
            if word.start_ms < self.start_ms or word.end_ms > self.end_ms:
                raise ValueError("word timestamps must fit within parent segment")
        return self


class TranscriptWord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def valid_interval(self) -> TranscriptWord:
        if self.end_ms <= self.start_ms:
            raise ValueError("word end_ms must be greater than start_ms")
        return self


class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = "1.1"
    requested_language: str | None = None
    detected_language: str | None = None
    detection_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    transcription_status: Literal["completed"] = "completed"
    segment_language_detection: Literal["supported", "unsupported", "unknown"] = "unknown"
    translation_statuses: dict[str, Literal["completed", "failed"]] = Field(
        default_factory=dict
    )
    translation_errors: dict[str, str] = Field(default_factory=dict)
    source_language: str | None = None
    language_probability: float | None = Field(default=None, ge=0.0, le=1.0)
    media: TranscriptMedia
    model_name: str
    segments: list[TranscriptSegment] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_segments(self) -> Transcript:
        previous_start = -1
        for segment in self.segments:
            if segment.start_ms < previous_start:
                raise ValueError("segments must be ordered by start_ms")
            if segment.end_ms > self.media.duration_ms and self.media.duration_ms > 0:
                raise ValueError("segment exceeds transcript duration")
            previous_start = segment.start_ms
        return self


# Resolve forward type reference after both classes exist.
TranscriptSegment.model_rebuild()
