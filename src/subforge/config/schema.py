from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_default=True)


class AppConfig(StrictModel):
    language: str = "id"
    timezone: str = "UTC"
    data_dir: str = "~/.local/share/subforge"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    keep_intermediates: bool = True


class MediaConfig(StrictModel):
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    audio_sample_rate: int = Field(default=16000, gt=0)
    audio_channels: int = Field(default=1, ge=1, le=2)
    audio_format: Literal["wav"] = "wav"
    normalize_audio: bool = False


class ASRConfig(StrictModel):
    engine: Literal["faster-whisper"] = "faster-whisper"
    model: str = "runtime/models/asr/faster-whisper-tiny"
    device: Literal["auto", "cpu", "cuda"] = "auto"
    compute_type: str = "int8"
    language: str = "auto"
    beam_size: int = Field(default=5, ge=1)
    vad_filter: bool = True
    cpu_threads: int = Field(default=2, ge=1)
    word_timestamps: bool = False
    local_files_only: bool = True


class AlignmentConfig(StrictModel):
    enabled: bool = False
    engine: Literal["segment", "asr-word"] = "segment"
    fallback_to_asr_timestamps: bool = True


class VADConfig(StrictModel):
    enabled: bool = True
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    min_speech_duration_ms: int = Field(default=0, ge=0)
    min_silence_duration_ms: int = Field(default=500, ge=0)
    speech_pad_ms: int = Field(default=300, ge=0)


class TranslationProfileConfig(StrictModel):
    name: str = "natural-indonesian"
    tone: str = "natural"
    formality: Literal["adaptive", "formal", "informal"] = "adaptive"
    subtitle_concise: bool = True
    preserve_honorifics: bool = True


class LLMProviderConfig(StrictModel):
    name: str = Field(min_length=1)
    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    api_key_env: str = ""
    enabled: bool = True
    timeout: float = Field(default=120.0, gt=0, le=3600)
    max_retries: int = Field(default=2, ge=0, le=10)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    max_tokens: int = Field(default=2048, ge=1)
    omit_parameters: list[Literal["temperature", "top_p", "max_tokens", "response_format"]] = (
        Field(default_factory=list)
    )

    @field_validator("base_url")
    @classmethod
    def _valid_base_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "base_url must be an http(s) URL without credentials, query, or fragment"
            )
        if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("plain HTTP is allowed only for localhost endpoints")
        return value.rstrip("/")

    @field_validator("api_key_env")
    @classmethod
    def _valid_api_key_env(cls, value: str) -> str:
        if value and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            raise ValueError("api_key_env must be an environment variable name")
        return value

class LLMConfig(StrictModel):
    default_provider: str | None = None
    providers: dict[str, LLMProviderConfig] = Field(default_factory=dict)

    @field_validator("providers")
    @classmethod
    def _provider_ids(cls, value: dict[str, LLMProviderConfig]) -> dict[str, LLMProviderConfig]:
        for provider_id in value:
            if not provider_id or not all(c.isalnum() or c in "-_" for c in provider_id):
                raise ValueError("provider IDs may contain only letters, digits, '-' and '_'")
        return value


class TranslationConfig(StrictModel):
    engine: Literal["llama-cpp", "openai-compatible"] = "llama-cpp"
    provider: str | None = None
    model_path: str = "~/.local/share/subforge/models/translation.gguf"
    target_language: str = "id"
    target_languages: list[str] = Field(default_factory=list)
    glossary_path: str | None = None
    context_before: int = Field(default=8, ge=0)
    context_after: int = Field(default=4, ge=0)
    max_batch_units: int = Field(default=24, ge=1)
    max_retries: int = Field(default=2, ge=0, le=10)
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=1)
    context_size: int = Field(default=1024, ge=256)
    cpu_threads: int = Field(default=2, ge=1)
    enabled: bool = False
    preserve_names: bool = True
    local_files_only: bool = True
    profile: TranslationProfileConfig = Field(default_factory=TranslationProfileConfig)

    @field_validator("target_languages")
    @classmethod
    def _dedupe_targets(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class SubtitleConfig(StrictModel):
    formats: list[Literal["srt", "ass", "vtt", "json"]] = Field(
        default_factory=lambda: ["srt", "ass", "vtt", "json"]
    )
    max_chars_per_line: int = Field(default=42, ge=1)
    max_lines: int = Field(default=2, ge=1, le=4)
    min_duration_ms: int = Field(default=700, ge=1)
    max_duration_ms: int = Field(default=7000, ge=1)
    reading_speed_cps: int = Field(default=20, ge=1)
    bilingual: bool = False
    bilingual_order: Literal["source-first", "translation-first"] = "source-first"
    include_source_when_untranslated: bool = True

    @field_validator("formats")
    @classmethod
    def _dedupe_formats(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("at least one subtitle format is required")
        seen: set[str] = set()
        out: list[str] = []
        for item in value:
            if item not in seen:
                out.append(item)
                seen.add(item)
        return out

    @field_validator("max_duration_ms")
    @classmethod
    def _duration_order(cls, value: int, info):  # type: ignore[no-untyped-def]
        min_duration = info.data.get("min_duration_ms")
        if isinstance(min_duration, int) and value < min_duration:
            raise ValueError("max_duration_ms must be >= min_duration_ms")
        return value


class JobsConfig(StrictModel):
    max_parallel_jobs: int = Field(default=1, ge=1)
    retry_failed_stage: bool = True
    retain_days: int = Field(default=14, ge=0)
    lock_timeout_seconds: int = Field(default=30, ge=1)


class ResourcesConfig(StrictModel):
    cpu_threads: int = Field(default=4, ge=1)
    max_audio_minutes_per_chunk: int = Field(default=20, ge=1)
    max_input_size_mb: int = Field(default=4096, ge=1)


class SubforgeConfig(StrictModel):
    app: AppConfig = Field(default_factory=AppConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    asr: ASRConfig = Field(default_factory=ASRConfig)
    alignment: AlignmentConfig = Field(default_factory=AlignmentConfig)
    vad: VADConfig = Field(default_factory=VADConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    subtitle: SubtitleConfig = Field(default_factory=SubtitleConfig)
    jobs: JobsConfig = Field(default_factory=JobsConfig)
    resources: ResourcesConfig = Field(default_factory=ResourcesConfig)

    @model_validator(mode="after")
    def _valid_provider_references(self) -> SubforgeConfig:
        provider_ids = self.llm.providers
        for selected in (self.llm.default_provider, self.translation.provider):
            if selected is not None and selected not in provider_ids:
                raise ValueError(f"unknown LLM provider: {selected}")
        if self.translation.engine == "openai-compatible":
            selected = self.translation.provider or self.llm.default_provider
            if selected is None:
                raise ValueError("an LLM provider is required for openai-compatible engine")
            if not provider_ids[selected].enabled:
                raise ValueError(f"selected LLM provider is disabled: {selected}")
        return self

    def resolved_data_dir(self) -> Path:
        return Path(self.app.data_dir).expanduser().resolve()

    def resolved_state_db(self) -> Path:
        return self.resolved_data_dir() / "subforge.sqlite3"
