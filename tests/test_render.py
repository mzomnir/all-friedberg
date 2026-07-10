"""Unit tests for timestamp formatting and the comment renderer."""

from allin_friedberg.models import Segment
from allin_friedberg.render import (
    format_duration_min,
    format_timestamp,
    render_comment,
    render_links,
)


def seg(start_s: int, talk_s: int, label: str, span_s: int | None = None) -> Segment:
    span = span_s if span_s is not None else talk_s
    return Segment(
        start_ms=start_s * 1000,
        end_ms=(start_s + span) * 1000,
        talk_ms=talk_s * 1000,
        share=0.95,
        label=label,
    )


# -- timestamp formatting (spec cases) --

def test_under_one_hour_is_mm_ss():
    assert format_timestamp(3_599_000) == "59:59"


def test_one_hour_is_h_mm_ss():
    assert format_timestamp(3_600_000) == "1:00:00"


def test_typical_timestamps():
    assert format_timestamp(724_000) == "12:04"
    assert format_timestamp(0) == "0:00"
    assert format_timestamp(5_050_000) == "1:24:10"


def test_seconds_and_minutes_zero_padded_after_hour():
    assert format_timestamp(3_661_000) == "1:01:01"


# -- duration rounding --

def test_duration_rounds_to_whole_minutes():
    assert format_duration_min(7 * 60 * 1000) == "7 min"
    assert format_duration_min(int(6.6 * 60 * 1000)) == "7 min"
    assert format_duration_min(int(6.4 * 60 * 1000)) == "6 min"


def test_duration_floors_at_one_minute():
    assert format_duration_min(20_000) == "1 min"


# -- comment renderer --

def test_comment_shape():
    segments = [seg(724, 420, "Nuclear power economics")]
    comment = render_comment(segments)
    lines = comment.splitlines()
    assert lines[0] == "Friedberg segments in this episode:"
    assert lines[1] == ""
    assert lines[2] == "12:04 – Nuclear power economics (7 min)"


def test_top_n_selected_by_talk_time_then_ordered_by_timestamp():
    segments = [
        seg(100, 60, "First (short)"),
        seg(500, 300, "Second (long)"),
        seg(900, 200, "Third (medium)"),
    ]
    comment = render_comment(segments, max_segments=2)
    lines = [l for l in comment.splitlines() if "–" in l]
    # shortest (talk 60s) is dropped; survivors appear in timestamp order
    assert len(lines) == 2
    assert lines[0].startswith("8:20")   # 500s
    assert lines[1].startswith("15:00")  # 900s


def test_empty_segments_render_empty_comment():
    assert render_comment([]) == ""


# -- inspection links renderer --

def test_links_include_seek_url_and_are_uncapped():
    segments = [
        seg(900, 200, "Third"),
        seg(100, 60, "First"),
        seg(500, 300, "Second"),
    ]
    links = render_links("wgdxSCsmS-Q", segments)
    lines = links.splitlines()
    # all segments present (no cap), ordered by timestamp
    assert "https://www.youtube.com/watch?v=wgdxSCsmS-Q&t=100s" in lines[1]
    assert "https://www.youtube.com/watch?v=wgdxSCsmS-Q&t=500s" in lines[3]
    assert "https://www.youtube.com/watch?v=wgdxSCsmS-Q&t=900s" in lines[5]
    assert lines[0].startswith("1:40 – First")


def test_links_empty_for_no_segments():
    assert render_links("abc", []) == ""
