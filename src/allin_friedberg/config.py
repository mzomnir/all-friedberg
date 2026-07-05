"""Configuration: environment variables, cache location, constants."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DEFAULT_CLAUDE_MODEL = "claude-opus-4-8"
DEFAULT_TARGET_SPEAKER = "David Friedberg"

# Regular hosts, passed to AssemblyAI speaker identification as known names.
KNOWN_HOSTS = [
    "David Friedberg",
    "Chamath Palihapitiya",
    "Jason Calacanis",
    "David Sacks",
]

# Diarization speaker-count hint. Deliberately a range (besties are sometimes
# absent, guests are often present) — over-constraining to exactly 4 forces the
# diarizer to merge distinct voices, the worst failure mode.
MIN_SPEAKERS_EXPECTED = 3
MAX_SPEAKERS_EXPECTED = 7


def claude_model() -> str:
    return os.environ.get("ALLIN_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)


def assemblyai_api_key() -> str:
    key = os.environ.get("ASSEMBLYAI_API_KEY", "")
    if not key:
        raise RuntimeError(
            "ASSEMBLYAI_API_KEY is not set. Add it to your environment or a .env file."
        )
    return key


def cache_root() -> Path:
    root = os.environ.get("ALLIN_CACHE_DIR", "~/.cache/allin-friedberg")
    return Path(root).expanduser()
