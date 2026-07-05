"""Per-video cache: audio, metadata, transcript, and per-run segment output.

Layout: <cache_root>/<video_id>/{audio.m4a, meta.json, transcript.json,
speakers.json, segments.json}
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import cache_root
from .models import Utterance


class EpisodeCache:
    def __init__(self, video_id: str):
        self.video_id = video_id
        self.dir = cache_root() / video_id
        self.dir.mkdir(parents=True, exist_ok=True)

    @property
    def audio_path(self) -> Path:
        return self.dir / "audio.m4a"

    @property
    def meta_path(self) -> Path:
        return self.dir / "meta.json"

    @property
    def transcript_path(self) -> Path:
        return self.dir / "transcript.json"

    @property
    def speakers_path(self) -> Path:
        return self.dir / "speakers.json"

    @property
    def segments_path(self) -> Path:
        return self.dir / "segments.json"

    def _read_json(self, path: Path):
        if not path.exists():
            return None
        return json.loads(path.read_text())

    def _write_json(self, path: Path, data) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False))

    # -- metadata --
    def load_meta(self) -> dict | None:
        return self._read_json(self.meta_path)

    def save_meta(self, meta: dict) -> None:
        self._write_json(self.meta_path, meta)

    # -- transcript --
    def load_utterances(self) -> list[Utterance] | None:
        data = self._read_json(self.transcript_path)
        if data is None:
            return None
        return [Utterance(**u) for u in data["utterances"]]

    def save_utterances(self, utterances: list[Utterance], extra: dict | None = None) -> None:
        payload = {
            "video_id": self.video_id,
            "utterances": [
                {"speaker": u.speaker, "start_ms": u.start_ms, "end_ms": u.end_ms, "text": u.text}
                for u in utterances
            ],
        }
        if extra:
            payload.update(extra)
        self._write_json(self.transcript_path, payload)

    # -- speaker mapping --
    def load_speaker_mapping(self) -> dict | None:
        return self._read_json(self.speakers_path)

    def save_speaker_mapping(self, mapping: dict) -> None:
        self._write_json(self.speakers_path, mapping)

    # -- segments (per-run output) --
    def save_segments(self, payload: dict) -> None:
        self._write_json(self.segments_path, payload)
