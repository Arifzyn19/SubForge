from __future__ import annotations

import pytest

from subforge.domain.errors import JobError
from subforge.domain.transcript import (
    Transcript,
    TranscriptMedia,
    TranscriptSegment,
    TranscriptWord,
)
from subforge.engines.alignment.asr_words import (
    ASRWordAlignmentEngine,
    SegmentFallbackAlignmentEngine,
)


def _transcript(with_words: bool = True) -> Transcript:
    words = [
        TranscriptWord(start_ms=120, end_ms=290, text=" hello"),
        TranscriptWord(start_ms=330, end_ms=640, text=" world"),
    ] if with_words else []
    return Transcript(
        source_language="en",
        media=TranscriptMedia(duration_ms=1000, source_path="clip.wav"),
        model_name="fake",
        segments=[TranscriptSegment(
            id="seg-000001", start_ms=100, end_ms=700, source_text="hello world", words=words
        )],
    )


def test_word_alignment_tightens_segment_boundaries() -> None:
    result = ASRWordAlignmentEngine().align(_transcript())
    assert result.segments[0].start_ms == 120
    assert result.segments[0].end_ms == 640
    assert result.segments[0].words == _transcript().segments[0].words


def test_word_alignment_requires_words() -> None:
    with pytest.raises(JobError, match="no word timestamps"):
        ASRWordAlignmentEngine().align(_transcript(with_words=False))


def test_segment_fallback_preserves_transcript() -> None:
    transcript = _transcript(with_words=False)
    assert SegmentFallbackAlignmentEngine().align(transcript) == transcript
