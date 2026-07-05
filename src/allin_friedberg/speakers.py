"""Stage 3: resolve diarized speaker labels to real names.

Primary signal is AssemblyAI's prompted speaker identification (already applied
at transcription time — identified speakers arrive with real names instead of
A/B/C). A Claude pass over the first ~10 minutes of diarized utterances maps
any remaining letter labels and cross-checks the identified ones: the hosts
constantly address each other by name. Friedberg is frequently transcribed as
"Freeberg", so matching is deliberately loose.

Validation gates (per spec): zero clusters mapping to the target → the target
is absent (exit 3); two or more clusters mapping to the target → ambiguous,
needs manual review (exit 2). Emitting timestamps on a bad mapping is worse
than emitting nothing.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from .cache import EpisodeCache
from .config import claude_model
from .models import SpeakerAbsentError, SpeakerResolutionError, Utterance

RESOLUTION_WINDOW_MS = 10 * 60 * 1000  # first ~10 minutes
MAX_PROMPT_CHARS = 60_000

# Common mis-transcriptions, normalized before matching.
_ALIASES = {
    "freeberg": "friedberg",
    "friedburg": "friedberg",
    "freeburg": "friedberg",
}

_LETTER_LABEL_RE = re.compile(r"^(speaker )?[A-Z]{1,2}$", re.IGNORECASE)


class SpeakerAssignment(BaseModel):
    label: str
    name: str
    confidence: Literal["high", "medium", "low"]
    evidence: str


class SpeakerMap(BaseModel):
    assignments: list[SpeakerAssignment]


def _normalize(name: str) -> str:
    tokens = re.findall(r"[a-z]+", name.lower())
    return " ".join(_ALIASES.get(t, t) for t in tokens)


def names_match(a: str, b: str) -> bool:
    """Loose match: exact after normalization, or shared distinctive surname."""
    na, nb = _normalize(a), _normalize(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = set(na.split()), set(nb.split())
    # Match on surname (last token) so "Friedberg" matches "David Friedberg"
    return na.split()[-1] in tb or nb.split()[-1] in ta


def is_letter_label(speaker: str) -> bool:
    return bool(_LETTER_LABEL_RE.match(speaker.strip()))


def _resolve_with_claude(utterances: list[Utterance], labels: list[str]) -> SpeakerMap:
    import anthropic

    lines = []
    total = 0
    for u in utterances:
        if u.start_ms > RESOLUTION_WINDOW_MS:
            break
        line = f"[{u.start_ms // 1000}s] {u.speaker}: {u.text}"
        total += len(line)
        if total > MAX_PROMPT_CHARS:
            break
        lines.append(line)

    prompt = (
        "Below is the diarized opening (~10 minutes) of an All-In Podcast episode. "
        "The regular hosts are David Friedberg, Chamath Palihapitiya, Jason Calacanis, "
        "and David Sacks; some may be absent and guests may be present. The hosts "
        "constantly address each other by name — use that. Note that speech-to-text "
        "often renders Friedberg as 'Freeberg'; treat those as the same person.\n\n"
        f"Map EVERY speaker label to a real name. The labels are: {', '.join(sorted(labels))}. "
        "Some labels may already be real names — for those, confirm the name or correct it "
        "if the dialogue contradicts it. If you cannot determine who a speaker is, use the "
        "name 'Unknown' with low confidence. Cite brief evidence for each assignment.\n\n"
        "TRANSCRIPT:\n" + "\n".join(lines)
    )

    client = anthropic.Anthropic()
    response = client.messages.parse(
        model=claude_model(),
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        output_format=SpeakerMap,
    )
    if response.parsed_output is None:
        raise RuntimeError("Claude speaker resolution returned no parseable output")
    return response.parsed_output


def resolve_speakers(
    cache: EpisodeCache,
    utterances: list[Utterance],
    target: str,
    use_cache: bool = True,
) -> dict[str, str]:
    """Return {raw speaker label -> resolved name} covering every label."""
    if use_cache:
        cached = cache.load_speaker_mapping()
        if cached and cached.get("target") == target:
            return cached["mapping"]

    labels = sorted({u.speaker for u in utterances})

    # Names AssemblyAI already attributed (non-letter labels) are the primary
    # signal; Claude maps the rest and cross-checks these.
    mapping = {lbl: lbl for lbl in labels if not is_letter_label(lbl)}

    claude_map = _resolve_with_claude(utterances, labels)
    conflicts: list[str] = []
    for a in claude_map.assignments:
        if a.label not in labels:
            continue
        if a.label in mapping:
            if not names_match(mapping[a.label], a.name) and a.confidence == "high":
                conflicts.append(
                    f"{a.label}: AssemblyAI says '{mapping[a.label]}', "
                    f"Claude says '{a.name}' ({a.evidence})"
                )
        else:
            mapping[a.label] = a.name
    for lbl in labels:
        mapping.setdefault(lbl, "Unknown")

    target_labels = [lbl for lbl, name in mapping.items() if names_match(name, target)]
    target_conflicts = [c for c in conflicts if any(c.startswith(f"{t}:") for t in target_labels)]

    if target_conflicts:
        raise SpeakerResolutionError(
            "Speaker mapping needs manual review — the two resolvers disagree about "
            f"the target speaker:\n  " + "\n  ".join(target_conflicts)
        )
    if len(target_labels) == 0:
        raise SpeakerAbsentError(
            f"'{target}' does not appear in this episode (no speaker cluster maps to them). "
            "Nothing to emit."
        )
    if len(target_labels) > 1:
        raise SpeakerResolutionError(
            f"Speaker mapping needs manual review — {len(target_labels)} clusters map to "
            f"'{target}': {', '.join(target_labels)}. The diarizer may have split one voice."
        )

    cache.save_speaker_mapping({"target": target, "mapping": mapping})
    return mapping


def target_label(mapping: dict[str, str], target: str) -> str:
    """The single raw label that maps to the target (gates ran in resolve_speakers)."""
    matches = [lbl for lbl, name in mapping.items() if names_match(name, target)]
    if len(matches) == 0:
        raise SpeakerAbsentError(f"'{target}' not present in the speaker mapping")
    if len(matches) > 1:
        raise SpeakerResolutionError(
            f"{len(matches)} labels map to '{target}': {', '.join(matches)}"
        )
    return matches[0]
