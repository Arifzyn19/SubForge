from __future__ import annotations

import pytest

from subforge.context.builder import ContextBuilder, build_batches
from subforge.domain.transcript import Transcript, TranscriptMedia, TranscriptSegment


def _transcript() -> Transcript:
    return Transcript(
        source_language="ja",
        media=TranscriptMedia(duration_ms=3000, source_path="scene.wav"),
        model_name="fake",
        segments=[
            TranscriptSegment(id="s1", start_ms=0, end_ms=500, source_text="先輩、こんにちは"),
            TranscriptSegment(id="s2", start_ms=700, end_ms=1200, source_text="今日は楽しかったね"),
            TranscriptSegment(id="s3", start_ms=1400, end_ms=2000, source_text="また明日"),
        ],
    )


def test_context_builder_preserves_ids_and_adds_neighbors_glossary() -> None:
    units, context = ContextBuilder(
        context_before=1,
        context_after=1,
        glossary={"先輩": "senpai"},
        profile={"tone": "natural"},
        target_language="id",
    ).build(_transcript())
    assert [unit.unit_id for unit in units] == ["u-000001", "u-000002", "u-000003"]
    assert units[0].context_after == ["今日は楽しかったね"]
    assert units[1].context_before == ["先輩、こんにちは"]
    assert units[0].glossary_matches == {"先輩": "senpai"}
    assert context.target_language == "id"
    assert context.profile == {"tone": "natural"}


def test_build_batches_respects_limit() -> None:
    units, _ = ContextBuilder().build(_transcript())
    batches = build_batches(units, 2)
    assert [len(batch) for batch in batches] == [2, 1]


def test_build_batches_rejects_nonpositive_limit() -> None:
    with pytest.raises(ValueError):
        build_batches([], 0)
