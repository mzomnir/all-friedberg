"""Renderers: canonical JSON output and the YouTube comment block.

Kept separate from segmentation logic on purpose — the JSON file is canonical,
the comment is a small view over it.
"""

from __future__ import annotations

from .models import Segment, SegmentRules


def format_timestamp(ms: int) -> str:
    """MM:SS under one hour, H:MM:SS from one hour up (YouTube-clickable)."""
    total_s = ms // 1000
    hours, rem = divmod(total_s, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_duration_min(ms: int) -> str:
    """Segment length rounded to whole minutes, floor of 1."""
    minutes = max(1, round(ms / 60000))
    return f"{minutes} min"


def render_json(
    video_id: str,
    title: str,
    rules: SegmentRules,
    segments: list[Segment],
    target: str,
) -> dict:
    """Canonical per-episode output. Always contains ALL qualifying segments."""
    return {
        "video_id": video_id,
        "title": title,
        "target_speaker": target,
        "rules": rules.to_dict(),
        "segments": [s.to_dict() for s in segments],
    }


def render_links(video_id: str, segments: list[Segment]) -> str:
    """Clickable YouTube URLs for manually inspecting every qualifying segment.

    Unlike the comment renderer this is never capped — inspection wants all
    segments, in timestamp order.
    """
    lines = []
    for seg in sorted(segments, key=lambda s: s.start_ms):
        label = seg.label or "Friedberg segment"
        url = f"https://www.youtube.com/watch?v={video_id}&t={seg.start_ms // 1000}s"
        lines.append(
            f"{format_timestamp(seg.start_ms)} – {label} ({format_duration_min(seg.span_ms)})\n    {url}"
        )
    return "\n".join(lines)


def render_comment(segments: list[Segment], max_segments: int = 10) -> str:
    """Chapters-style text block for a YouTube comment.

    The top-N cap lives here only (long comments with many timestamps risk the
    spam filter); selection is by target talk time, but the surviving lines are
    re-ordered by original timestamp.
    """
    if not segments:
        return ""
    selected = sorted(segments, key=lambda s: s.talk_ms, reverse=True)[:max_segments]
    selected.sort(key=lambda s: s.start_ms)
    lines = ["Friedberg segments in this episode:", ""]
    for seg in selected:
        label = seg.label or "Friedberg segment"
        lines.append(
            f"{format_timestamp(seg.start_ms)} – {label} ({format_duration_min(seg.span_ms)})"
        )
    return "\n".join(lines)
