from __future__ import annotations

import json
import os
from typing import Any

from pydantic import ValidationError

from subforge.config.schema import LLMProviderConfig
from subforge.domain.errors import (
    DependencyError,
    ModelError,
    TranslationOutputError,
)
from subforge.domain.protocols import TranslationEngine
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationResult,
    TranslationUnit,
)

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


class OpenAICompatibleTranslationEngine(TranslationEngine):
    """Custom OpenAI-compatible Chat Completions adapter."""

    def __init__(self, provider: LLMProviderConfig) -> None:
        self.provider = provider
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from openai import OpenAI
        except ImportError as error:
            raise DependencyError(
                "OpenAI SDK missing; install SubForge with the 'llm-api' extra"
            ) from error

        api_key = os.environ.get(self.provider.api_key_env, "") if self.provider.api_key_env else ""
        self._client = OpenAI(
            api_key=api_key or "local-no-auth",
            base_url=self.provider.base_url.rstrip("/") + "/",
            timeout=self.provider.timeout,
            max_retries=self.provider.max_retries,
        )
        return self._client

    def translate(
        self,
        units: list[TranslationUnit],
        context: TranslationContext,
        options: TranslationOptions,
    ) -> list[TranslationResult]:
        if not units:
            return []
        omitted = set(self.provider.omit_parameters)
        temperature = (
            self.provider.temperature
            if self.provider.temperature is not None
            else options.temperature
        )
        top_p = self.provider.top_p
        max_tokens = min(self.provider.max_tokens, options.max_tokens)
        target_language = (
            "Indonesian (Bahasa Indonesia)"
            if context.target_language.casefold() in {"id", "id-id", "id_id"}
            else context.target_language
        )
        params: dict[str, Any] = {
            "model": self.provider.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        f"Translate from {context.source_language or 'the source language'} to "
                        f"{target_language}. Write only in the target language, not the "
                        "source language. Preserve meaning, names, context, glossary and style. "
                        "Return valid JSON in exactly this shape: "
                        '{"translations":[{"unit_id":"<original unit_id>",'
                        '"translated_text":"<translation>"}]}. Return exactly one item per '
                        "input unit, preserving each unit_id exactly. Do not create timestamps "
                        "or extra segments. No markdown or text outside the JSON object."
                    ),
                },
                {"role": "user", "content": self._build_prompt(units, context)},
            ],
            "temperature": temperature,
            "top_p": top_p,
            "max_tokens": max_tokens,
        }
        for key in omitted:
            params.pop(key, None)
        if top_p is None:
            params.pop("top_p", None)
        if "response_format" not in omitted:
            params["response_format"] = {"type": "json_object"}

        if self.provider.api_key_env and not os.environ.get(self.provider.api_key_env):
            raise ModelError(
                f"API credential environment variable is not set: {self.provider.api_key_env}"
            )
        try:
            response = self._get_client().chat.completions.create(**params)
        except Exception as error:
            # Provider/SDK exception text may echo request headers or credentials.
            status = getattr(error, "status_code", None)
            if status in {401, 403}:
                message = "Provider authentication failed"
            elif status == 404:
                message = "Provider endpoint or model not found"
            elif status == 429:
                message = "Provider rate limit exceeded"
            elif status == 400:
                message = "Provider rejected request; check model parameters or context length"
            elif status:
                message = f"Provider request failed (HTTP {status})"
            else:
                message = f"Provider request failed ({type(error).__name__})"
            raise ModelError(message) from error

        message = response.choices[0].message
        content = message.content
        finish_reason = getattr(response.choices[0], "finish_reason", "unknown")
        if not isinstance(content, str) or not content.strip():
            raise TranslationOutputError(
                f"Provider returned no text content (finish_reason={finish_reason})"
            )
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as error:
            raise TranslationOutputError(
                f"Provider response was not valid JSON (finish_reason={finish_reason}); "
                "try omit_parameters = [\"response_format\"] for this provider"
            ) from error
        if not isinstance(payload, dict) or not isinstance(payload.get("translations"), list):
            raise TranslationOutputError(
                "Provider returned JSON without the required 'translations' array; "
                "try omit_parameters = [\"response_format\"] if this endpoint rejects JSON mode"
            )
        try:
            results = [TranslationResult.model_validate(item) for item in payload["translations"]]
        except ValidationError as error:
            raise TranslationOutputError(
                "Provider returned translations with missing or invalid fields"
            ) from error
        return results

    @staticmethod
    def _build_prompt(units: list[TranslationUnit], context: TranslationContext) -> str:
        prompt = json.dumps(
            {
                "scene_summary": context.scene_summary,
                "profile": context.profile,
                "glossary": context.glossary,
                "units": [
                    {
                        "unit_id": unit.unit_id,
                        "source_text": unit.source_text,
                        "context_before": unit.context_before,
                        "context_after": unit.context_after,
                        "speaker_id": unit.speaker_id,
                        "glossary_matches": unit.glossary_matches,
                    }
                    for unit in units
                ],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        if len(prompt) > context.max_context_chars:
            raise ModelError(
                "Translation prompt exceeds max_context_chars; reduce context or batch size"
            )
        return prompt
