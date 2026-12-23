from __future__ import annotations

import pytest
from pydantic import ValidationError

from subforge.domain.transcript import (
    Transcript,
    TranscriptMedia,
    TranscriptSegment,
    TranscriptWord,
)


def test_transcript_accepts_ordered_integer_ms_segments() -> None:
    transcript = Transcript(
        source_language="en",
        language_probability=0.9,
        media=TranscriptMedia(duration_ms=2000, source_path="clip.wav"),
        model_name="tiny",
        segments=[
            TranscriptSegment(
                id="seg-000001",
                start_ms=100,
                end_ms=800,
                source_text="hello",
                words=[TranscriptWord(start_ms=100, end_ms=400, text=" hello")],
            )
        ],
    )
    assert transcript.segments[0].end_ms == 800


def test_legacy_transcript_defaults_new_language_metadata() -> None:
    transcript = Transcript.model_validate(
        {
            "schema_version": "1.0",
            "source_language": "ja",
            "language_probability": 0.9,
            "media": {"duration_ms": 10, "source_path": "clip.wav"},
            "model_name": "tiny",
            "segments": [],
        }
    )
    assert transcript.requested_language is None
    assert transcript.detected_language is None
    assert transcript.detection_confidence is None
    assert transcript.source_language == "ja"


def test_transcript_rejects_bad_segment_interval() -> None:
    with pytest.raises(ValidationError):
        TranscriptSegment(id="s1", start_ms=100, end_ms=100, source_text="bad")


def test_transcript_rejects_unordered_segments() -> None:
    with pytest.raises(ValidationError, match="ordered"):
        Transcript(
            media=TranscriptMedia(duration_ms=2000, source_path="clip.wav"),
            model_name="tiny",
            segments=[
                TranscriptSegment(id="s1", start_ms=500, end_ms=900, source_text="a"),
                TranscriptSegment(id="s2", start_ms=300, end_ms=400, source_text="b"),
            ],
        )


def test_transcript_rejects_segment_past_duration() -> None:
    with pytest.raises(ValidationError, match="exceeds"):
        Transcript(
            media=TranscriptMedia(duration_ms=500, source_path="clip.wav"),
            model_name="tiny",
            segments=[TranscriptSegment(id="s1", start_ms=100, end_ms=600, source_text="a")],
        )
