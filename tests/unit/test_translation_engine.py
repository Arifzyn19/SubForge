from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.application.translation import translate_transcript
from subforge.config.schema import TranslationConfig
from subforge.domain.errors import CancelledError, ModelError, TranslationOutputError
from subforge.domain.transcript import Transcript, TranscriptMedia, TranscriptSegment
from subforge.engines.translation import llama_cpp as adapter
from subforge.engines.translation.llama_cpp import LlamaCppTranslationEngine
from subforge.engines.translation.models import (
    TranslationContext,
    TranslationOptions,
    TranslationResult,
    TranslationUnit,
)


class FakeLlama:
    def __init__(self, *, output: str = "", **kwargs) -> None:
        self.output = output
        self.init_kwargs = kwargs
        self.calls = []

    def create_chat_completion(self, **kwargs):
        self.calls.append(kwargs)
        return {"choices": [{"message": {"content": self.output}}]}


def _units() -> tuple[list[TranslationUnit], TranslationContext]:
    return (
        [
            TranslationUnit(
                unit_id="u-1",
                segment_ids=["s-1"],
                start_ms=100,
                end_ms=800,
                source_text="おはよう。",
                context_after=["今日は楽しかったね。"],
                glossary_matches={"先輩": "senpai"},
            )
        ],
        TranslationContext(source_language="ja", target_language="id", glossary={"先輩": "senpai"}),
    )


def test_llama_engine_loads_local_model_and_parses_schema(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"not a real GGUF, fake adapter only")
    fake = FakeLlama(output=json.dumps({"translations": [{"unit_id": "u-1", "translated_text": "Selamat pagi."}]}))

    def fake_factory(**kwargs):
        fake.init_kwargs = kwargs
        return fake

    monkeypatch.setattr(adapter, "_LLAMA_CLASS", fake_factory)
    config = TranslationConfig(
        model_path=str(model_path), enabled=True, context_size=512, cpu_threads=2
    )
    engine = LlamaCppTranslationEngine(config)
    units, context = _units()
    results = engine.translate(
        units,
        context,
        TranslationOptions(enabled=True, context_size=512, cpu_threads=2),
    )
    assert results == [TranslationResult(unit_id="u-1", translated_text="Selamat pagi.")]
    assert fake.init_kwargs["n_ctx"] == 512
    assert fake.init_kwargs["n_threads"] == 2
    assert fake.init_kwargs["chat_format_kwargs"] == {"enable_thinking": False}
    assert fake.calls[0]["response_format"]["schema"]["required"] == ["translations"]
    assert "おはよう。" in fake.calls[0]["messages"][1]["content"]
    assert "Indonesian (Bahasa Indonesia)" in fake.calls[0]["messages"][0]["content"]
    assert "not in the source language" in fake.calls[0]["messages"][0]["content"]
    assert fake.calls[0]["max_tokens"] <= 512


def test_llama_engine_includes_profile_in_system_prompt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"fake")
    fake = FakeLlama(output='{"translations":[]}')
    monkeypatch.setattr(adapter, "_LLAMA_CLASS", lambda **kwargs: fake)
    engine = LlamaCppTranslationEngine(TranslationConfig(model_path=str(model_path), enabled=True))
    units, base_context = _units()
    context = base_context.model_copy(
        update={
            "profile": {
                "name": "anime dialogue",
                "tone": "playful",
                "formality": "informal",
                "subtitle_concise": True,
                "preserve_honorifics": True,
            }
        }
    )
    engine.translate(units, context, TranslationOptions(enabled=True))
    prompt = fake.calls[0]["messages"][0]["content"]
    assert "anime dialogue" in prompt
    assert "playful" in prompt
    assert "Preserve honorifics: True" in prompt


def test_engine_disabled_by_default_does_not_load_model(tmp_path: Path) -> None:
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"fake")
    engine = LlamaCppTranslationEngine(TranslationConfig(model_path=str(model_path)))
    units, context = _units()
    with pytest.raises(ModelError, match="disabled by default"):
        engine.translate(units, context, TranslationOptions())
    assert engine._model is None


def test_engine_rejects_malformed_structured_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"fake")
    fake = FakeLlama(output="not-json")
    monkeypatch.setattr(adapter, "_LLAMA_CLASS", lambda **kwargs: fake)
    engine = LlamaCppTranslationEngine(TranslationConfig(model_path=str(model_path), enabled=True))
    units, context = _units()
    with pytest.raises(TranslationOutputError):
        engine.translate(units, context, TranslationOptions(enabled=True))


def test_engine_rejects_prompt_over_context_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model_path = tmp_path / "model.gguf"
    model_path.write_bytes(b"fake")
    fake = FakeLlama(output='{"translations":[]}')
    monkeypatch.setattr(adapter, "_LLAMA_CLASS", lambda **kwargs: fake)
    engine = LlamaCppTranslationEngine(TranslationConfig(model_path=str(model_path), enabled=True))
    units, _ = _units()
    context = TranslationContext(source_language="ja", max_context_chars=1)
    with pytest.raises(ModelError, match="max_context_chars"):
        engine.translate(units, context, TranslationOptions(enabled=True))


class FakeTranslationEngine:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def translate(self, units, context, options):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _domain_transcript() -> Transcript:
    return Transcript(
        source_language="ja",
        media=TranscriptMedia(duration_ms=2000, source_path="media.wav"),
        model_name="fake-asr",
        segments=[
            TranscriptSegment(id="s1", start_ms=100, end_ms=700, source_text="おはよう。"),
            TranscriptSegment(id="s2", start_ms=900, end_ms=1500, source_text="ありがとう。"),
        ],
    )


def test_application_maps_results_to_segments_and_preserves_timestamps() -> None:
    fake = FakeTranslationEngine(
        [
            [
                TranslationResult(unit_id="u-000001", translated_text="Selamat pagi."),
                TranslationResult(unit_id="u-000002", translated_text="Terima kasih."),
            ]
        ]
    )
    before = _domain_transcript()
    after = translate_transcript(
        before,
        fake,
        target_language="id",
        context_before=1,
        context_after=1,
        max_batch_units=24,
        max_context_chars=4000,
        options=TranslationOptions(),
    )
    assert [s.translated_text for s in after.segments] == ["Selamat pagi.", "Terima kasih."]
    assert after.segments[0].translations == {"id": "Selamat pagi."}
    assert after.translation_statuses == {}
    assert [(s.start_ms, s.end_ms) for s in after.segments] == [(100, 700), (900, 1500)]
    assert [s.translated_text for s in before.segments] == [None, None]


def test_application_retries_only_malformed_output_bounded() -> None:
    fake = FakeTranslationEngine(
        [
            TranslationOutputError("bad JSON"),
            [
                TranslationResult(unit_id="u-000001", translated_text="Selamat pagi."),
                TranslationResult(unit_id="u-000002", translated_text="Terima kasih."),
            ],
        ]
    )
    result = translate_transcript(
        _domain_transcript(), fake,
        target_language="id", context_before=0, context_after=0,
        max_batch_units=24, max_context_chars=4000,
        options=TranslationOptions(max_retries=1),
    )
    assert fake.calls == 2
    assert result.segments[0].translated_text == "Selamat pagi."


def test_application_rejects_duplicate_or_missing_unit_ids() -> None:
    fake = FakeTranslationEngine(
        [[TranslationResult(unit_id="u-000001", translated_text="one")] * 2]
    )
    with pytest.raises(ModelError, match="missing, duplicate"):
        translate_transcript(
            _domain_transcript(), fake,
            target_language="id", context_before=0, context_after=0,
            max_batch_units=24, max_context_chars=4000,
        )


def test_application_cancellation_before_batch() -> None:
    fake = FakeTranslationEngine([])
    with pytest.raises(CancelledError):
        translate_transcript(
            _domain_transcript(), fake,
            target_language="id", context_before=0, context_after=0,
            max_batch_units=24, max_context_chars=4000,
            is_cancelled=lambda: True,
        )
    assert fake.calls == 0
