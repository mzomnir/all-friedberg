"""Stage 1: acquire audio and metadata with yt-dlp, cached by video ID."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from .cache import EpisodeCache

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> str:
    """Parse the 11-char video ID from common YouTube URL shapes.

    Handled without the network so cache lookups work offline; falls back to
    yt-dlp during download for anything exotic.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith(("/live/", "/shorts/", "/embed/")):
            candidate = parsed.path.split("/")[2]
        else:
            candidate = ""
    else:
        candidate = ""
    if not _VIDEO_ID_RE.match(candidate or ""):
        raise ValueError(f"Could not extract a YouTube video ID from: {url}")
    return candidate


def acquire(url: str, use_cache: bool = True) -> EpisodeCache:
    """Download bestaudio as m4a and capture metadata; both cached by video ID."""
    video_id = extract_video_id(url)
    cache = EpisodeCache(video_id)

    if use_cache and cache.audio_path.exists() and cache.load_meta():
        return cache

    import yt_dlp  # imported lazily; only this stage needs it

    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio",
        "outtmpl": str(cache.dir / "audio.%(ext)s"),
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"},
        ],
        "quiet": True,
        "noprogress": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    cache.save_meta(
        {
            "video_id": info.get("id", video_id),
            "title": info.get("title", ""),
            "upload_date": info.get("upload_date", ""),
            "duration_s": info.get("duration"),
            "channel": info.get("channel", ""),
            "url": url,
        }
    )
    if not cache.audio_path.exists():
        # yt-dlp may emit a different extension if m4a extraction was skipped
        candidates = sorted(cache.dir.glob("audio.*"))
        audio_files = [p for p in candidates if p.suffix != ".json"]
        if not audio_files:
            raise RuntimeError("yt-dlp finished but no audio file was produced")
        audio_files[0].rename(cache.audio_path)
    return cache
