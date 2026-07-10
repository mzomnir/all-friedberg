# allin-friedberg

A Python CLI that takes the URL of an [All-In Podcast](https://www.youtube.com/@allin) episode on YouTube and produces a **chapters-style text block** suitable for posting as a YouTube comment. Each line is a plain timestamp (which YouTube auto-links, seeking the video to that point) plus a short, informative topic label, marking segments where **David Friedberg** is the primary speaker.

```
Friedberg segments in this episode:

12:04 – Nuclear power economics (7 min)
31:47 – GLP-1 drugs and food industry impact (5 min)
58:22 – Science corner: fusion breakthrough (9 min)
1:24:10 – AI in drug discovery (6 min)
```

The tool only emits **metadata** (timestamps + labels) pointing into the official video — it never creates derivative video or redistributes content. Timestamps use `MM:SS` under one hour and `H:MM:SS` past one hour so YouTube parses them as clickable seeks.

## How it works

A five-stage pipeline; every stage is independently cacheable, so each episode is paid for exactly once no matter how many tuning iterations follow:

1. **Acquire** — `yt-dlp` downloads audio-only (`bestaudio` → m4a) and captures video metadata. Cached by video ID.
2. **Transcribe + diarize** — AssemblyAI's pre-recorded (batch) API with `speaker_labels` and an expected-speaker-count hint of **3–7** (deliberately not exactly 4: besties are sometimes absent, guests are often present, and over-constraining forces the diarizer to merge distinct voices). The request also includes AssemblyAI's prompted **speaker identification** with the four hosts as known names — identified speakers come back with real names in place of `A`/`B`/`C`; guests keep letter labels. The full transcript JSON is **cached by video ID** so all downstream steps re-run with zero API calls.
3. **Speaker name resolution** — a Claude pass over the first ~10 minutes of diarized utterances maps every remaining letter label to a name and cross-checks the AssemblyAI-identified ones (the hosts constantly address each other by name; "Freeberg" mis-transcriptions are matched loosely). **Validation gates:** if zero clusters or two-plus clusters map to Friedberg, the tool exits with a "needs manual review" message rather than emitting timestamps; if Friedberg is absent from the episode it says so explicitly and emits nothing.
4. **Segment extraction** — a pure-Python rules engine (no API calls; see below).
5. **Topic labeling + rendering** — one Claude call over the qualifying segments produces short, consistent labels (and flags the official "Science Corner" when one exists). Canonical output is a JSON file per episode; the comment block is a small renderer over that JSON.

### Segment extraction rules

Segments are **chains of Friedberg utterances** — by construction every segment starts and ends on Friedberg speaking, which structurally prevents segments that trail off into another speaker.

| Rule | Default | Meaning |
|---|---|---|
| `--max-gap` | 9.0 s | longest bridgeable non-Friedberg span between his consecutive utterances |
| `--min-share` | 0.87 | Friedberg speaking ms / total segment span ms |
| `--min-duration` | 30.0 s | Friedberg **cumulative** speaking time (not wall-clock span) |
| `--backchannel` | 1.8 s | non-Friedberg utterances shorter than this are ignored entirely |
| `--pre-roll` | 2.0 s | subtracted from each emitted timestamp (clamped at 0) — avoids clipping his first syllable and usually captures the setup line |

The algorithm: drop backchannels first ("right"/"yeah"/"totally" fragments would otherwise pollute share computation and wrongly split chains), chain his utterances while gaps stay under `--max-gap`, score each chain (`share = talk / span`), keep chains passing both `--min-share` and `--min-duration`, apply pre-roll. Qualifying chains separated by a long other-speaker span are **not** merged even if topically continuous — clicking any timestamp must reach Friedberg promptly. Segments where Friedberg is interviewing a guest (short question bursts, guest dominates talk time) are correctly excluded by these rules; that is intended behavior.

## Install

Requires Python ≥ 3.10 and [ffmpeg](https://ffmpeg.org/) (for yt-dlp audio extraction).

With [uv](https://docs.astral.sh/uv/):

```sh
uv venv && uv pip install -e .
```

Or plain pip:

```sh
pip install -e .
```

## Configuration

API keys come from environment variables (a `.env` file in the working directory is honored via python-dotenv — see `.env.example`):

| Variable | Required | Purpose |
|---|---|---|
| `ASSEMBLYAI_API_KEY` | yes | batch transcription + diarization |
| `ANTHROPIC_API_KEY` | yes | name resolution + topic labeling |
| `ALLIN_CLAUDE_MODEL` | no | Claude model (default `claude-opus-4-8`) |
| `ALLIN_CACHE_DIR` | no | cache root (default `~/.cache/allin-friedberg`) |

The cache lives at `~/.cache/allin-friedberg/<video_id>/` containing `audio.m4a`, `meta.json`, `transcript.json`, `speakers.json`, and the per-run `segments.json`.

## Usage

```
allin-friedberg <youtube-url> [options]

  --format comment|json|links|all   output to print (default: all)
                               'links' emits a clickable YouTube URL per segment
                               (watch?v=ID&t=SECONDSs) for manual inspection
  --max-gap SECONDS            default 9.0
  --min-share FLOAT            default 0.87
  --min-duration SECONDS       default 30.0   (cumulative Friedberg talk time)
  --backchannel SECONDS        default 1.8
  --pre-roll SECONDS           default 2.0
  --max-comment-segments N     default 10     (comment renderer cap; top-N by talk time)
  --no-cache                   force re-download / re-transcription
  --no-speaker-id              skip AssemblyAI speaker identification (Claude-only naming)
  --speaker NAME               default "David Friedberg"
```

The `--max-comment-segments` cap applies to the **comment renderer only** (very long comments with many timestamps risk YouTube's spam filter); the JSON output always contains all qualifying segments. Selection is by Friedberg talk time; the surviving lines are re-ordered by timestamp.

**Exit codes:** `0` success · `1` error · `2` speaker mapping ambiguous, needs manual review · `3` Friedberg absent from the episode.

### Typical workflow

```sh
# First run: downloads, transcribes (~$0.25 for a 90-min episode), resolves, extracts, labels
allin-friedberg "https://www.youtube.com/watch?v=VIDEO_ID"

# Tuning iterations: instant and free — everything is served from cache
allin-friedberg "https://www.youtube.com/watch?v=VIDEO_ID" --min-share 0.8 --max-gap 12
```

## Cost

AssemblyAI batch transcription + diarization runs roughly $0.15–0.17/audio-hour (~$0.25 per typical 90-minute episode), plus pennies for the two small Claude calls. Caching means each episode is paid for exactly once.

## Development

```sh
uv pip install -e ".[dev]"
pytest
```

The segment extraction engine is pure (utterances in, segments out) and fully unit-tested offline — no API keys or network needed for the test suite. The Claude call in the speaker-resolution tests is mocked; the validation gates are exercised directly.
