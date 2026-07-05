"""Segment extraction: a pure rules engine over diarized utterances.

Chain-building approach: segments are chains of target-speaker utterances, so
every segment starts AND ends on the target speaking. No API calls here — this
module must stay re-runnable against cached transcripts.
"""

from __future__ import annotations

from .models import Segment, SegmentRules, Utterance


def extract_segments(
    utterances: list[Utterance],
    target: str,
    rules: SegmentRules | None = None,
) -> list[Segment]:
    """Return qualifying target-speaker segments in chronological order.

    Raises nothing; an empty list means no qualifying segments. Callers decide
    whether the target being entirely absent is an error (see cli.py).
    """
    rules = rules or SegmentRules()
    backchannel_ms = rules.backchannel_s * 1000
    max_gap_ms = rules.max_gap_s * 1000

    # 1. Backchannel filter FIRST: drop short non-target fragments ("right",
    # "yeah") so they neither split chains nor pollute share computation.
    filtered = [
        u for u in utterances
        if u.speaker == target or u.duration_ms >= backchannel_ms
    ]

    ordered = sorted(filtered, key=lambda u: u.start_ms)

    # 2. Chain: extend through consecutive target utterances while the gap
    # between them is <= max_gap; close on a larger gap.
    chains: list[list[Utterance]] = []
    current: list[Utterance] = []
    for u in ordered:
        if u.speaker != target:
            continue
        if current and (u.start_ms - current[-1].end_ms) > max_gap_ms:
            chains.append(current)
            current = []
        current.append(u)
    if current:
        chains.append(current)

    # 3-5. Score, filter, apply pre-roll. Chains are NOT merged across long
    # other-speaker spans even if topically continuous — clicking a timestamp
    # must reach the target promptly.
    segments: list[Segment] = []
    pre_roll_ms = int(rules.pre_roll_s * 1000)
    for chain in chains:
        chain_start = chain[0].start_ms
        chain_end = chain[-1].end_ms
        span = chain_end - chain_start
        talk = sum(u.duration_ms for u in chain)
        share = talk / span if span > 0 else 1.0
        if share < rules.min_share:
            continue
        if talk < rules.min_talk_s * 1000:
            continue
        segments.append(
            Segment(
                start_ms=max(0, chain_start - pre_roll_ms),
                end_ms=chain_end,
                talk_ms=talk,
                share=share,
                texts=[u.text for u in chain],
            )
        )
    return segments
