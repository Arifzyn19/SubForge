from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from subforge.config.schema import LLMProviderConfig, SubforgeConfig
from subforge.domain.errors import ModelError
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationUnit,
)
from subforge.engines.translation.openai_compatible import OpenAICompatibleTranslationEngine


def _provider(**overrides) -> LLMProviderConfig:
    return LLMProviderConfig.model_validate(
        {
            "name": "Local test server",
            "base_url": "http://localhost:8000/v1",
            "model": "translator",
            **overrides,
        }
    )


def _unit():
    return TranslationUnit(
        unit_id="u-1",
        segment_ids=["s-1"],
        start_ms=0,
        end_ms=1000,
        source_text="Good morning.",
    )


def test_config_defaults_to_offline_local_translation() -> None:
    config = SubforgeConfig()
    assert config.translation.engine == "llama-cpp"
    assert config.translation.enabled is False
    assert config.llm.providers == {}


def test_external_http_requires_tls() -> None:
    with pytest.raises(ValueError, match="localhost"):
        _provider(base_url="http://api.example.com/v1")


def test_provider_config_rejects_credentials_in_url() -> None:
    with pytest.raises(ValueError, match="without credentials"):
        _provider(base_url="https://user:secret@example.com/v1")


def test_remote_engine_sends_context_and_parses_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = {}

    class Completions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(
                                {"translations": [{"unit_id": "u-1", "translated_text": "Selamat pagi."}]}
                            )
                        )
                    )
                ]
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    engine = OpenAICompatibleTranslationEngine(_provider())
    monkeypatch.setattr(engine, "_get_client", lambda: client)

    result = engine.translate(
        [_unit()],
        TranslationContext(source_language="en", target_language="id"),
        TranslationOptions(max_tokens=96),
    )

    assert result[0].translated_text == "Selamat pagi."
    assert captured["model"] == "translator"
    assert captured["max_tokens"] == 96
    assert "Indonesian (Bahasa Indonesia)" in captured["messages"][0]["content"]
    assert "Good morning." in captured["messages"][1]["content"]


def test_api_key_env_required_without_leaking_secret_name(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _provider(api_key_env="CUSTOM_LLM_KEY")
    monkeypatch.delenv("CUSTOM_LLM_KEY", raising=False)
    engine = OpenAICompatibleTranslationEngine(provider)

    with pytest.raises(ModelError, match="CUSTOM_LLM_KEY"):
        engine.translate(
            [_unit()],
            TranslationContext(source_language="en", target_language="id"),
            TranslationOptions(),
        )
