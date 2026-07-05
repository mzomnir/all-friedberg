"""Stage 5: topic labeling — one Claude call over all qualifying segments."""

from __future__ import annotations

from pydantic import BaseModel

from .config import claude_model
from .models import Segment

MAX_SEGMENT_CHARS = 4000


class SegmentLabel(BaseModel):
    index: int
    label: str
    is_science_corner: bool


class SegmentLabels(BaseModel):
    labels: list[SegmentLabel]


def label_segments(segments: list[Segment]) -> list[Segment]:
    """Fill in short topic labels in place; returns the same list."""
    if not segments:
        return segments

    import anthropic

    parts = []
    for i, seg in enumerate(segments):
        text = " ".join(seg.texts)[:MAX_SEGMENT_CHARS]
        parts.append(f"--- SEGMENT {i} ---\n{text}")

    prompt = (
        "Below are transcript excerpts of segments from an All-In Podcast episode where "
        "David Friedberg is the primary speaker. Write one short topic label per segment "
        "for a YouTube chapters-style comment.\n\n"
        "Label style rules:\n"
        "- Short, specific, noun-phrase style: 'Nuclear power economics', "
        "'GLP-1 drugs and food industry impact'. NEVER 'Friedberg talks about energy'.\n"
        "- Consistent capitalization: sentence case.\n"
        "- The show has an official recurring 'Science Corner' segment. If a segment is "
        "clearly the Science Corner (often introduced as such), set is_science_corner to "
        "true and format the label as 'Science corner: <topic>' — that's the Friedberg "
        "moment viewers most often hunt for.\n\n"
        f"Return exactly one label for each of the {len(segments)} segments, "
        "using the segment's index.\n\n" + "\n\n".join(parts)
    )

    client = anthropic.Anthropic()
    response = client.messages.parse(
        model=claude_model(),
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        output_format=SegmentLabels,
    )
    if response.parsed_output is None:
        raise RuntimeError("Claude topic labeling returned no parseable output")

    by_index = {l.index: l for l in response.parsed_output.labels}
    for i, seg in enumerate(segments):
        if i in by_index:
            seg.label = by_index[i].label
            seg.is_science_corner = by_index[i].is_science_corner
    return segments
