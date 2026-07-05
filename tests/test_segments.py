"""Unit tests for the pure segment extraction engine (spec-mandated cases)."""

from allin_friedberg.models import SegmentRules, Utterance
from allin_friedberg.segments import extract_segments

F = "David Friedberg"
OTHER = "David Sacks"
RULES = SegmentRules()  # defaults: gap 9s, share 0.87, talk 30s, backchannel 1.8s, pre-roll 2s


def u(speaker: str, start_s: float, end_s: float, text: str = "...") -> Utterance:
    return Utterance(speaker=speaker, start_ms=int(start_s * 1000), end_ms=int(end_s * 1000), text=text)


def test_single_long_utterance_yields_one_segment():
    utterances = [u(F, 100, 140)]  # 40s >= 30s min talk
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 1
    seg = segments[0]
    assert seg.talk_ms == 40_000
    assert seg.share == 1.0
    assert seg.start_ms == 98_000  # 2s pre-roll applied


def test_long_interruption_splits_into_two_chains():
    # 12s gap between his utterances > max_gap 9s -> two chains, each evaluated independently
    utterances = [
        u(F, 0, 40),
        u(OTHER, 40, 52),   # 12s interruption
        u(F, 52, 90),
    ]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 2
    assert segments[0].talk_ms == 40_000
    assert segments[1].talk_ms == 38_000


def test_short_interruption_stays_one_segment_with_correct_share():
    # 6s gap <= max_gap 9s -> single chain
    utterances = [
        u(F, 0, 40),
        u(OTHER, 40, 46),   # 6s interruption (>= backchannel so it stays, but doesn't split)
        u(F, 46, 80),
    ]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 1
    seg = segments[0]
    assert seg.talk_ms == 74_000
    assert abs(seg.share - 74 / 80) < 1e-9


def test_backchannel_is_ignored_entirely():
    # A 1.2s "yeah" mid-chain: dropped by the filter — chain not split even
    # though the gap check would pass anyway; share must be unaffected.
    utterances = [
        u(F, 0, 40),
        u(OTHER, 41, 42.2, "yeah"),  # 1.2s < 1.8s backchannel threshold
        u(F, 43, 80),
    ]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 1
    seg = segments[0]
    assert seg.talk_ms == 77_000
    assert abs(seg.share - 77 / 80) < 1e-9


def test_backchannel_does_not_split_even_with_large_flanking_gaps():
    # Gap between HIS consecutive utterances is what matters; an 8s pause with
    # a backchannel inside still bridges (8s <= 9s).
    utterances = [
        u(F, 0, 40),
        u(OTHER, 43, 44.5, "totally"),  # dropped
        u(F, 48, 85),                   # 8s gap from his previous utterance
    ]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 1


def test_many_small_interruptions_drag_share_below_threshold():
    # Each gap passes max_gap, but cumulative other-speaker time sinks share.
    utterances = []
    t = 0.0
    for _ in range(8):
        utterances.append(u(F, t, t + 5))          # 5s Friedberg
        utterances.append(u(OTHER, t + 5, t + 8))  # 3s interruption (>= backchannel)
        t += 8
    segments = extract_segments(utterances, F, RULES)
    # talk = 40s (passes min_talk) but share = 40/61 ≈ 0.66 < 0.87 -> rejected
    assert segments == []


def test_min_talk_is_cumulative_not_span():
    # 35s span but only 28s of actual Friedberg talk -> rejected by min_talk.
    # min_share is loosened so the rejection is attributable to min_talk alone.
    rules = SegmentRules(min_share=0.5)
    utterances = [
        u(F, 0, 14),
        u(OTHER, 14, 16, "hmm ok sure"),  # 2s, survives backchannel filter
        u(F, 21, 35),
    ]
    segments = extract_segments(utterances, F, rules)
    assert segments == []
    # sanity: same shape with >= 30s of cumulative talk passes
    utterances2 = [
        u(F, 0, 16),
        u(OTHER, 16, 18, "hmm ok sure"),
        u(F, 21, 37),
    ]
    assert len(extract_segments(utterances2, F, rules)) == 1


def test_pre_roll_clamps_at_zero():
    utterances = [u(F, 0, 45)]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 1
    assert segments[0].start_ms == 0  # no negative timestamp


def test_target_absent_returns_empty_list():
    utterances = [u(OTHER, 0, 100), u("Jason Calacanis", 100, 200)]
    assert extract_segments(utterances, F, RULES) == []


def test_chains_not_merged_across_long_other_speaker_span():
    # Two qualifying chains separated by a 40s monologue stay separate.
    utterances = [
        u(F, 0, 45),
        u(OTHER, 45, 85),
        u(F, 85, 130),
    ]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 2


def test_unsorted_input_is_handled():
    utterances = [u(F, 52, 90), u(F, 0, 40), u(OTHER, 40, 52)]
    segments = extract_segments(utterances, F, RULES)
    assert len(segments) == 2
    assert segments[0].start_ms < segments[1].start_ms


def test_rules_are_configurable():
    # 12s gap bridges once max_gap is raised (share = 78/90 ≈ 0.867, so
    # min_share must also come down for the chain to qualify)
    loose = SegmentRules(max_gap_s=15.0, min_share=0.85)
    utterances = [u(F, 0, 40), u(OTHER, 40, 52), u(F, 52, 90)]
    assert len(extract_segments(utterances, F, loose)) == 1
