"""Core data types shared across pipeline stages."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass(frozen=True)
class Utterance:
    """One diarized utterance from the transcript."""

    speaker: str
    start_ms: int
    end_ms: int
    text: str

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass
class SegmentRules:
    """Tunable parameters for the chain-building segment extractor."""

    max_gap_s: float = 9.0        # longest bridgeable non-target span between target utterances
    min_share: float = 0.87       # target speaking ms / total segment span ms
    min_talk_s: float = 30.0      # target CUMULATIVE speaking time (not wall-clock span)
    backchannel_s: float = 1.8    # non-target utterances shorter than this are ignored entirely
    pre_roll_s: float = 2.0       # subtract from segment start for the emitted timestamp (clamp at 0)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Segment:
    """A qualifying target-speaker segment."""

    start_ms: int            # emitted start (pre-roll applied, clamped at 0)
    end_ms: int              # end of the last target utterance in the chain
    talk_ms: int             # cumulative target speaking time within the chain
    share: float             # talk_ms relative to the raw chain span
    label: str = ""          # topic label (filled in by the labeling stage)
    is_science_corner: bool = False
    texts: list[str] = field(default_factory=list)  # target utterance texts, for labeling

    @property
    def span_ms(self) -> int:
        return self.end_ms - self.start_ms

    def to_dict(self) -> dict:
        return {
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "friedberg_talk_ms": self.talk_ms,
            "share": round(self.share, 4),
            "label": self.label,
            "is_science_corner": self.is_science_corner,
        }


class SpeakerResolutionError(Exception):
    """Speaker mapping is ambiguous and needs manual review (exit code 2)."""


class SpeakerAbsentError(Exception):
    """The target speaker does not appear in this episode (exit code 3)."""
