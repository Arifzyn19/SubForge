from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from subforge.config.schema import TranslationConfig
from subforge.domain.errors import DependencyError, ModelError, TranslationOutputError
from subforge.domain.protocols import TranslationEngine
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationResult,
    TranslationUnit,
)

_LLAMA_CLASS: Any | None = None
_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "unit_id": {"type": "string"},
                    "translated_text": {"type": "string"},
                },
                "required": ["unit_id", "translated_text"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["translations"],
    "additionalProperties": False,
}


class LlamaCppTranslationEngine(TranslationEngine):
    """Local GGUF translation adapter. Disabled by default due to model quality risk."""

    def __init__(self, config: TranslationConfig) -> None:
        self.config = config
        self._model: Any | None = None

    def _load_model(self, options: TranslationOptions) -> Any:
        if self._model is not None:
            return self._model
        if not options.enabled or not self.config.enabled:
            raise ModelError(
                "Translation disabled by default; enable after validating quality"
            )
        model_path = Path(self.config.model_path).expanduser().resolve()
        if not model_path.is_file():
            raise ModelError(f"Translation model file not found: {model_path}")
        if self.config.local_files_only and model_path.suffix.lower() != ".gguf":
            raise ModelError("Offline local translation requires an explicit GGUF model file")
        llama_class = _LLAMA_CLASS
        if llama_class is None:
            try:
                from llama_cpp import Llama
            except ImportError as e:
                raise DependencyError(
                    "llama-cpp-python missing; install SubForge with the 'translation' extra"
                ) from e
            llama_class = Llama
        try:
            self._model = llama_class(
                model_path=str(model_path),
                n_ctx=min(options.context_size, self.config.context_size),
                n_batch=128,
                n_ubatch=128,
                n_threads=min(options.cpu_threads, self.config.cpu_threads),
                n_gpu_layers=0,
                chat_format_kwargs={"enable_thinking": False},
                verbose=False,
            )
        except (OSError, ValueError, RuntimeError) as e:
            raise ModelError(f"Could not load local translation model: {e}") from e
        return self._model

    def translate(
        self,
        units: list[TranslationUnit],
        context: TranslationContext,
        options: TranslationOptions,
    ) -> list[TranslationResult]:
        if not units:
            return []
        model = self._load_model(options)
        profile = context.profile
        style = (
            f"Follow the {profile.get('name', 'natural')} profile. "
            f"Tone: {profile.get('tone', 'natural')}; "
            f"formality: {profile.get('formality', 'adaptive')}. "
            f"Keep subtitles concise: {profile.get('subtitle_concise', True)}. "
            f"Preserve honorifics: {profile.get('preserve_honorifics', True)}. "
        )
        target_language = (
            "Indonesian (Bahasa Indonesia)"
            if context.target_language.casefold() in {"id", "id-id", "id_id"}
            else context.target_language
        )
        messages = [
            {
                "role": "system",
                "content": (
                    f"Translate dialogue from {context.source_language or 'the source language'} "
                    f"to {target_language}. The translation MUST be written in {target_language}, "
                    f"not in the source language. Preserve meaning, tone, names, glossary terms. "
                    f"{style}"
                    "Do not add facts. Return one result per unit with unchanged unit_id. "
                    "Use neutral wording if uncertain; no explanations or markdown."
                ),
            },
            {"role": "user", "content": self._build_prompt(units, context)},
        ]
        try:
            response = model.create_chat_completion(
                messages=messages,
                response_format={"type": "json_object", "schema": _RESPONSE_SCHEMA},
                temperature=min(options.temperature, self.config.temperature),
                max_tokens=min(options.max_tokens, self.config.max_tokens, 512),
            )
            content = response["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            results = [TranslationResult.model_validate(item) for item in parsed["translations"]]
        except ModelError:
            raise
        except (
            KeyError,
            IndexError,
            TypeError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
        ) as e:
            raise TranslationOutputError(
                f"Local translation returned malformed structured output: {e}"
            ) from e
        return results

    def _build_prompt(
        self, units: list[TranslationUnit], context: TranslationContext
    ) -> str:
        payload = {
            "scene_summary": context.scene_summary,
            "profile": context.profile,
            "glossary": context.glossary,
            "units": [
                {
                    "unit_id": unit.unit_id,
                    "source_text": unit.source_text,
                    "context_before": unit.context_before,
                    "context_after": unit.context_after,
                    "glossary_matches": unit.glossary_matches,
                }
                for unit in units
            ],
        }
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(text) > context.max_context_chars:
            raise ModelError(
                "Translation prompt exceeds max_context_chars; reduce context or batch size"
            )
        return text

    @staticmethod
    def version() -> str | None:
        try:
            return importlib.metadata.version("llama-cpp-python")
        except importlib.metadata.PackageNotFoundError:
            return None
