from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SubtitleCue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int = Field(ge=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1)
    source_text: str | None = None
    target_text: str | None = None
    segment_ids: list[str] = Field(default_factory=list)
    quality_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_interval(self) -> SubtitleCue:
        if self.end_ms <= self.start_ms:
            raise ValueError("cue end_ms must be greater than start_ms")
        return self


class SubtitleDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal["srt", "vtt", "ass", "json"]
    language: str
    cues: list[SubtitleCue] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_cues(self) -> SubtitleDocument:
        previous_start = -1
        indexes: set[int] = set()
        for cue in self.cues:
            if cue.start_ms < previous_start:
                raise ValueError("subtitle cues must be ordered by start_ms")
            if cue.index in indexes:
                raise ValueError("subtitle cue indexes must be unique")
            previous_start = cue.start_ms
            indexes.add(cue.index)
        return self
