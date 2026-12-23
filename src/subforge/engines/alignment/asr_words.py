from __future__ import annotations

from subforge.domain.errors import JobError
from subforge.domain.protocols import AlignmentEngine
from subforge.domain.transcript import Transcript


class ASRWordAlignmentEngine(AlignmentEngine):
    """Tighten segment boundaries to their ASR word timestamps when present."""

    def align(self, transcript: Transcript) -> Transcript:
        aligned = []
        for segment in transcript.segments:
            if not segment.words:
                raise JobError(f"Segment {segment.id} has no word timestamps for alignment")
            start_ms = min(word.start_ms for word in segment.words)
            end_ms = max(word.end_ms for word in segment.words)
            if end_ms <= start_ms:
                raise JobError(f"Invalid word alignment for segment {segment.id}")
            aligned.append(
                segment.model_copy(update={"start_ms": start_ms, "end_ms": end_ms})
            )
        try:
            data = transcript.model_dump(mode="python")
            data["segments"] = aligned
            return Transcript.model_validate(data)
        except ValueError as e:
            raise JobError(f"Aligned transcript validation failed: {e}") from e


class SegmentFallbackAlignmentEngine(AlignmentEngine):
    """Explicit no-op fallback retaining segment-level ASR timestamps."""

    def align(self, transcript: Transcript) -> Transcript:
        return transcript
