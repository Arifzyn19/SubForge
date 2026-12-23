from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TranslationUnit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unit_id: str = Field(min_length=1)
    segment_ids: list[str] = Field(min_length=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    source_text: str
    speaker_id: str | None = None
    context_before: list[str] = Field(default_factory=list)
    context_after: list[str] = Field(default_factory=list)
    glossary_matches: dict[str, str] = Field(default_factory=dict)
    translated_text: str | None = None
    translation_status: str = "pending"
    quality_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_interval(self) -> TranslationUnit:
        if self.end_ms <= self.start_ms:
            raise ValueError("unit end_ms must be greater than start_ms")
        return self


class TranslationContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source_language: str | None = None
    target_language: str = "id"
    scene_summary: str | None = None
    profile: dict[str, str | bool] = Field(default_factory=dict)
    glossary: dict[str, str] = Field(default_factory=dict)
    max_context_chars: int = Field(default=12000, ge=1)


class TranslationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1024, ge=1)
    max_retries: int = Field(default=2, ge=0, le=10)
    cpu_threads: int = Field(default=2, ge=1)
    context_size: int = Field(default=1024, ge=256)
    enabled: bool = False


class TranslationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    unit_id: str = Field(min_length=1)
    translated_text: str
    quality_flags: list[str] = Field(default_factory=list)
