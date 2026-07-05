"""End-to-end CLI wiring test against a synthetic cached episode.

Everything network-bound is served from a pre-populated cache or mocked, so
this runs offline with no API keys.
"""

import json
from unittest.mock import patch

import pytest

from allin_friedberg.cache import EpisodeCache
from allin_friedberg.cli import EXIT_OK, EXIT_SPEAKER_ABSENT, build_parser, run
from allin_friedberg.models import Utterance
from allin_friedberg.speakers import SpeakerAssignment, SpeakerMap

VIDEO_ID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


def u(speaker, start_s, end_s, text="..."):
    return Utterance(speaker=speaker, start_ms=int(start_s * 1000), end_ms=int(end_s * 1000), text=text)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLIN_CACHE_DIR", str(tmp_path))
    c = EpisodeCache(VIDEO_ID)
    c.audio_path.write_bytes(b"fake")
    c.save_meta({"video_id": VIDEO_ID, "title": "E999: Test Episode"})
    return c


def _fake_label(segments):
    for i, seg in enumerate(segments):
        seg.label = f"Topic {i}"
    return segments


def test_full_pipeline_from_cache(cache, capsys):
    cache.save_utterances([
        u("A", 10, 55, "Let me explain the science here."),
        u("B", 55, 58, "Interesting."),
        u("A", 60, 100, "And furthermore..."),
        u("B", 100, 200, "My turn to monologue for a while."),
    ])
    args = build_parser().parse_args([URL, "--format", "all"])
    with patch(
        "allin_friedberg.speakers._resolve_with_claude",
        return_value=SpeakerMap(assignments=[
            SpeakerAssignment(label="A", name="David Friedberg", confidence="high", evidence="e"),
            SpeakerAssignment(label="B", name="David Sacks", confidence="high", evidence="e"),
        ]),
    ), patch("allin_friedberg.label.label_segments", side_effect=_fake_label):
        code = run(args)

    assert code == EXIT_OK
    out = capsys.readouterr().out
    payload = json.loads(out[: out.index("\nFriedberg segments")])
    assert payload["video_id"] == VIDEO_ID
    assert len(payload["segments"]) == 1
    seg = payload["segments"][0]
    assert seg["start_ms"] == 8000  # 10s start minus 2s pre-roll
    assert seg["friedberg_talk_ms"] == 85000
    assert "0:08 – Topic 0 (2 min)" in out
    # canonical JSON persisted
    assert cache.segments_path.exists()


def test_absent_speaker_exit_code(cache):
    cache.save_utterances([
        u("A", 0, 50), u("B", 50, 100),
    ])
    args = build_parser().parse_args([URL])
    with patch(
        "allin_friedberg.speakers._resolve_with_claude",
        return_value=SpeakerMap(assignments=[
            SpeakerAssignment(label="A", name="David Sacks", confidence="high", evidence="e"),
            SpeakerAssignment(label="B", name="Jason Calacanis", confidence="high", evidence="e"),
        ]),
    ):
        code = run(args)
    assert code == EXIT_SPEAKER_ABSENT
