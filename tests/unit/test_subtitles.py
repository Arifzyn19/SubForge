from __future__ import annotations

import json
from pathlib import Path

import pytest

from subforge.config.schema import SubtitleConfig
from subforge.domain.errors import JobError
from subforge.domain.transcript import Transcript, TranscriptMedia, TranscriptSegment
from subforge.subtitles.formatter import build_subtitles
from subforge.subtitles.models import SubtitleCue, SubtitleDocument
from subforge.subtitles.serializers import serialize_subtitles, write_subtitles


def _transcript() -> Transcript:
    return Transcript(
        source_language="ja",
        media=TranscriptMedia(duration_ms=5000, source_path="media.wav"),
        model_name="fake",
        segments=[
            TranscriptSegment(
                id="s1", start_ms=100, end_ms=500, source_text="おはようございます。",
                translated_text="Selamat pagi.", flags=["low-confidence"],
            ),
            TranscriptSegment(
                id="s2", start_ms=550, end_ms=900, source_text="元気ですか。",
                translated_text="Apa kabar?",
            ),
            TranscriptSegment(
                id="s3", start_ms=2500, end_ms=3000, source_text="また明日。",
            ),
        ],
    )


def test_formatter_groups_short_adjacent_segments_and_keeps_source_only() -> None:
    config = SubtitleConfig(
        formats=["srt", "vtt", "ass", "json"],
        max_chars_per_line=30,
        max_lines=2,
        min_duration_ms=700,
        max_duration_ms=3000,
        reading_speed_cps=100,
    )
    doc = build_subtitles(_transcript(), config, format="srt", language="id")
    assert len(doc.cues) == 2
    assert doc.cues[0].segment_ids == ["s1", "s2"]
    assert doc.cues[0].target_text == "Selamat pagi. Apa kabar?"
    assert doc.cues[0].quality_flags == ["low-confidence"]
    assert doc.cues[1].text == "また明日。"
    assert "source-only" in doc.cues[1].quality_flags
    assert doc.cues[0].end_ms >= doc.cues[0].start_ms + config.min_duration_ms


def test_bilingual_subtitle_keeps_source_and_translation() -> None:
    config = SubtitleConfig(
        formats=["srt"], bilingual=True, max_chars_per_line=40, max_lines=2
    )
    doc = build_subtitles(_transcript(), config, format="srt")
    assert doc.cues[0].text.startswith("おはようございます。\nSelamat pagi.")


def test_bilingual_order_can_be_translation_first_without_changing_timing() -> None:
    transcript = _transcript()
    config = SubtitleConfig(
        formats=["srt"],
        bilingual=True,
        bilingual_order="translation-first",
        max_chars_per_line=40,
        max_lines=2,
    )
    doc = build_subtitles(transcript, config, format="srt")
    assert doc.cues[0].text.startswith("Selamat pagi.\nおはようございます。")
    assert doc.cues[0].start_ms == 100


def test_wraps_without_dropping_long_text_and_flags_overflow() -> None:
    transcript = Transcript(
        media=TranscriptMedia(duration_ms=5000, source_path="x"),
        model_name="fake",
        segments=[TranscriptSegment(
            id="s1", start_ms=0, end_ms=3000, source_text="one two three four five six seven eight"
        )],
    )
    doc = build_subtitles(
        transcript,
        SubtitleConfig(formats=["srt"], max_chars_per_line=5, max_lines=2),
        format="srt",
    )
    cue = doc.cues[0]
    assert "one" in cue.text and "eight" in cue.text
    assert "line-count-overflow" in cue.quality_flags


@pytest.mark.parametrize("format", ["srt", "vtt", "ass", "json"])
def test_serializers_emit_format_correct_timestamps(format: str) -> None:
    config = SubtitleConfig(formats=["srt", "vtt", "ass", "json"], max_chars_per_line=100)
    doc = build_subtitles(_transcript(), config, format=format, language="id")
    text = serialize_subtitles(doc, format)  # type: ignore[arg-type]
    if format == "srt":
        assert "00:00:00,100 --> " in text
    elif format == "vtt":
        assert text.startswith("WEBVTT\n")
        assert "00:00:00.100 --> " in text
    elif format == "ass":
        assert "[Events]" in text
        assert "Dialogue: 0,0:00:00.10," in text
    else:
        payload = json.loads(text)
        assert payload["cues"][0]["start_ms"] == 100


def test_write_is_atomic_and_refuses_overwrite_by_default(tmp_path: Path) -> None:
    doc = SubtitleDocument(
        format="srt",
        language="id",
        cues=[SubtitleCue(index=1, start_ms=100, end_ms=800, text="Halo.")],
    )
    path = write_subtitles(doc, tmp_path / "caption.srt", format="srt")
    assert path.read_text(encoding="utf-8").startswith("1\n00:00:00,100 --> ")
    with pytest.raises(JobError, match="already exists"):
        write_subtitles(doc, path, format="srt")
    assert not list(tmp_path.glob(".*.tmp"))


def test_write_overwrite_replaces_existing_file(tmp_path: Path) -> None:
    doc = SubtitleDocument(
        format="vtt",
        language="id",
        cues=[SubtitleCue(index=1, start_ms=0, end_ms=1000, text="Updated")],
    )
    path = tmp_path / "caption.vtt"
    path.write_text("old", encoding="utf-8")
    write_subtitles(doc, path, format="vtt", overwrite=True)
    assert path.read_text(encoding="utf-8").startswith("WEBVTT\n")


def test_write_rejects_mismatched_suffix(tmp_path: Path) -> None:
    doc = SubtitleDocument(format="srt", language="id")
    with pytest.raises(ValueError, match="extension"):
        write_subtitles(doc, tmp_path / "captions.vtt", format="srt")
