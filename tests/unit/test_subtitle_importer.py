from __future__ import annotations

import pytest

from subforge.domain.errors import InputMediaError
from subforge.subtitles.importer import parse_ass_transcript, parse_srt_transcript


def test_parse_srt_preserves_timestamps_and_multiline_text() -> None:
    transcript = parse_srt_transcript(
        """1
00:00:01,250 --> 00:00:02,500
Hello <i>there</i>,
friend.

2
0:00:03.10 --> 0:00:04.25
Next cue.
""",
        duration_ms=5000,
        source_path="episode.mkv",
        source_language="en",
        model_name="embedded-subtitle:stream-5",
    )

    assert transcript.source_language == "en"
    assert [(segment.start_ms, segment.end_ms) for segment in transcript.segments] == [
        (1250, 2500),
        (3100, 4250),
    ]
    assert [segment.source_text for segment in transcript.segments] == [
        "Hello there,\nfriend.",
        "Next cue.",
    ]


def test_parse_srt_rejects_out_of_order_cues() -> None:
    with pytest.raises(InputMediaError, match="could not be imported"):
        parse_srt_transcript(
            """1
00:00:03,000 --> 00:00:04,000
Later.

2
00:00:01,000 --> 00:00:02,000
Earlier.
""",
            duration_ms=5000,
            source_path="episode.mkv",
            source_language="en",
            model_name="embedded-subtitle:stream-5",
        )


def test_parse_srt_rejects_cue_past_media_duration() -> None:
    with pytest.raises(InputMediaError, match="out-of-range"):
        parse_srt_transcript(
            "1\n00:00:04,500 --> 00:00:06,000\nToo late.\n",
            duration_ms=5000,
            source_path="episode.mkv",
            source_language="en",
            model_name="embedded-subtitle:stream-5",
        )


def test_parse_ass_ignores_drawing_commands_and_reads_events_section() -> None:
    transcript = parse_ass_transcript(
        """[V4+ Styles]
Format: Name, Fontname, Fontsize
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,{\\p1}m 0 0 l 10 10{\\p0}Hello\\Nworld!
Dialogue: 0,0:00:02.10,0:00:03.00,Default,,0,0,0,,{\\i1}Next line{\\i0}
""",
        duration_ms=4000,
        source_path="episode.mkv",
        source_language="en",
        model_name="embedded-subtitle:stream-5",
    )
    assert [segment.source_text for segment in transcript.segments] == [
        "Hello\nworld!",
        "Next line",
    ]
