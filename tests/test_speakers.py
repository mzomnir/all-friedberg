"""Unit tests for name matching and the speaker validation gates.

The Claude call itself is mocked — gates must be testable offline.
"""

from unittest.mock import patch

import pytest

from allin_friedberg.cache import EpisodeCache
from allin_friedberg.models import SpeakerAbsentError, SpeakerResolutionError, Utterance
from allin_friedberg.speakers import (
    SpeakerAssignment,
    SpeakerMap,
    is_letter_label,
    names_match,
    resolve_speakers,
    target_label,
)

TARGET = "David Friedberg"


def u(speaker: str, start_s: float = 0, end_s: float = 10) -> Utterance:
    return Utterance(speaker=speaker, start_ms=int(start_s * 1000), end_ms=int(end_s * 1000), text="hi")


# -- name matching --

def test_exact_and_case_insensitive_match():
    assert names_match("David Friedberg", "david friedberg")


def test_freeberg_mistranscription_matches():
    assert names_match("David Freeberg", TARGET)
    assert names_match("Freeberg", TARGET)


def test_surname_only_matches():
    assert names_match("Friedberg", TARGET)


def test_different_person_does_not_match():
    assert not names_match("David Sacks", TARGET)
    assert not names_match("Jason Calacanis", TARGET)


def test_letter_labels():
    assert is_letter_label("A")
    assert is_letter_label("Speaker B")
    assert not is_letter_label("David Friedberg")


# -- validation gates (Claude mocked) --

def _mock_claude(assignments):
    return patch(
        "allin_friedberg.speakers._resolve_with_claude",
        return_value=SpeakerMap(assignments=assignments),
    )


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLIN_CACHE_DIR", str(tmp_path))
    return EpisodeCache("testvid00000")


def test_single_target_cluster_resolves(cache):
    utterances = [u("A"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="A", name="David Friedberg", confidence="high", evidence="addressed as Freeberg"),
        SpeakerAssignment(label="B", name="Jason Calacanis", confidence="high", evidence="intro"),
    ]):
        mapping = resolve_speakers(cache, utterances, TARGET, use_cache=False)
    assert target_label(mapping, TARGET) == "A"


def test_zero_target_clusters_is_absent_exit(cache):
    utterances = [u("A"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="A", name="David Sacks", confidence="high", evidence="x"),
        SpeakerAssignment(label="B", name="Jason Calacanis", confidence="high", evidence="y"),
    ]):
        with pytest.raises(SpeakerAbsentError):
            resolve_speakers(cache, utterances, TARGET, use_cache=False)


def test_two_target_clusters_needs_manual_review(cache):
    utterances = [u("A"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="A", name="David Friedberg", confidence="high", evidence="x"),
        SpeakerAssignment(label="B", name="Freeberg", confidence="medium", evidence="y"),
    ]):
        with pytest.raises(SpeakerResolutionError):
            resolve_speakers(cache, utterances, TARGET, use_cache=False)


def test_assemblyai_names_kept_and_letters_filled_by_claude(cache):
    # AssemblyAI identified the hosts; the guest stayed a letter label.
    utterances = [u("David Friedberg"), u("Jason Calacanis", 10, 20), u("C", 20, 30)]
    with _mock_claude([
        SpeakerAssignment(label="David Friedberg", name="David Friedberg", confidence="high", evidence="confirmed"),
        SpeakerAssignment(label="Jason Calacanis", name="Jason Calacanis", confidence="high", evidence="confirmed"),
        SpeakerAssignment(label="C", name="Elon Musk", confidence="medium", evidence="guest intro"),
    ]):
        mapping = resolve_speakers(cache, utterances, TARGET, use_cache=False)
    assert mapping["C"] == "Elon Musk"
    assert target_label(mapping, TARGET) == "David Friedberg"


def test_high_confidence_conflict_on_target_needs_review(cache):
    # AssemblyAI says a cluster is Friedberg; Claude confidently disagrees.
    utterances = [u("David Friedberg"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="David Friedberg", name="David Sacks", confidence="high", evidence="voice addressed as Sacks"),
        SpeakerAssignment(label="B", name="Jason Calacanis", confidence="high", evidence="intro"),
    ]):
        with pytest.raises(SpeakerResolutionError):
            resolve_speakers(cache, utterances, TARGET, use_cache=False)


def test_unmapped_labels_default_to_unknown(cache):
    utterances = [u("A"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="A", name="David Friedberg", confidence="high", evidence="x"),
        # Claude forgot label B entirely
    ]):
        mapping = resolve_speakers(cache, utterances, TARGET, use_cache=False)
    assert mapping["B"] == "Unknown"


def test_mapping_is_cached(cache):
    utterances = [u("A"), u("B", 10, 20)]
    with _mock_claude([
        SpeakerAssignment(label="A", name="David Friedberg", confidence="high", evidence="x"),
        SpeakerAssignment(label="B", name="Jason Calacanis", confidence="high", evidence="y"),
    ]) as mocked:
        resolve_speakers(cache, utterances, TARGET, use_cache=True)
        assert mocked.call_count == 1
        # second call must be served from cache — zero API calls
        resolve_speakers(cache, utterances, TARGET, use_cache=True)
        assert mocked.call_count == 1
