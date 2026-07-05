"""Stage 2: transcribe + diarize with AssemblyAI's batch API, cached by video ID.

The full utterance list is cached so every downstream stage re-runs with zero
API calls. Speaker identification (mapping diarized clusters to known host
names) is requested up front when supported: AssemblyAI replaces the generic
A/B/C labels with real names in place, and unidentified speakers (guests) keep
letter labels for the Claude resolver to handle.
"""

from __future__ import annotations

import sys

from .cache import EpisodeCache
from .config import (
    KNOWN_HOSTS,
    MAX_SPEAKERS_EXPECTED,
    MIN_SPEAKERS_EXPECTED,
    assemblyai_api_key,
)
from .models import Utterance


def transcribe(cache: EpisodeCache, use_cache: bool = True, speaker_id: bool = True) -> list[Utterance]:
    if use_cache:
        cached = cache.load_utterances()
        if cached is not None:
            return cached

    import assemblyai as aai

    aai.settings.api_key = assemblyai_api_key()

    config_kwargs: dict = {
        "speaker_labels": True,
        "speaker_options": aai.SpeakerOptions(
            min_speakers_expected=MIN_SPEAKERS_EXPECTED,
            max_speakers_expected=MAX_SPEAKERS_EXPECTED,
        ),
    }
    if speaker_id:
        # Prompted speaker attribution (Speech Understanding). Experimental —
        # if this SDK version rejects the parameter, fall back to plain
        # diarization and let the Claude resolver map every label.
        config_kwargs["speech_understanding"] = {
            "request": {
                "speaker_identification": {
                    "speaker_type": "name",
                    "known_values": KNOWN_HOSTS,
                }
            }
        }

    try:
        config = aai.TranscriptionConfig(**config_kwargs)
    except TypeError:
        print(
            "note: this assemblyai SDK version does not support speech_understanding; "
            "falling back to plain diarization",
            file=sys.stderr,
        )
        config_kwargs.pop("speech_understanding", None)
        config = aai.TranscriptionConfig(**config_kwargs)

    transcriber = aai.Transcriber()
    transcript = transcriber.transcribe(str(cache.audio_path), config=config)

    if transcript.status == aai.TranscriptStatus.error:
        raise RuntimeError(f"AssemblyAI transcription failed: {transcript.error}")
    if not transcript.utterances:
        raise RuntimeError("AssemblyAI returned no utterances (diarization empty)")

    utterances = [
        Utterance(
            speaker=str(u.speaker),
            start_ms=int(u.start),
            end_ms=int(u.end),
            text=u.text or "",
        )
        for u in transcript.utterances
    ]
    cache.save_utterances(utterances, extra={"transcript_id": transcript.id})
    return utterances
