"""Command-line entry point.

    allin-friedberg <youtube-url> [options]

Exit codes:
    0  success
    1  error (network, API, bad input)
    2  speaker mapping ambiguous — needs manual review, no timestamps emitted
    3  target speaker absent from the episode — nothing to emit
"""

from __future__ import annotations

import argparse
import json
import sys

from .config import DEFAULT_TARGET_SPEAKER
from .models import SegmentRules, SpeakerAbsentError, SpeakerResolutionError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NEEDS_REVIEW = 2
EXIT_SPEAKER_ABSENT = 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="allin-friedberg",
        description=(
            "Find segments of an All-In Podcast episode where David Friedberg is the "
            "primary speaker and emit a YouTube chapters-style comment block."
        ),
    )
    p.add_argument("url", help="YouTube URL of the episode")
    p.add_argument(
        "--format",
        choices=["comment", "json", "links", "all"],
        default="all",
        help="output to print; 'links' emits clickable YouTube URLs per segment "
             "for manual inspection (default: all)",
    )
    p.add_argument("--max-gap", type=float, default=9.0, metavar="SECONDS",
                   help="longest bridgeable non-Friedberg span between his utterances (default: 9.0)")
    p.add_argument("--min-share", type=float, default=0.87, metavar="FLOAT",
                   help="minimum Friedberg speaking share of the segment span (default: 0.87)")
    p.add_argument("--min-duration", type=float, default=30.0, metavar="SECONDS",
                   help="minimum cumulative Friedberg talk time per segment (default: 30.0)")
    p.add_argument("--backchannel", type=float, default=1.8, metavar="SECONDS",
                   help="ignore non-Friedberg utterances shorter than this (default: 1.8)")
    p.add_argument("--pre-roll", type=float, default=2.0, metavar="SECONDS",
                   help="subtract from each emitted timestamp, clamped at 0 (default: 2.0)")
    p.add_argument("--max-comment-segments", type=int, default=10, metavar="N",
                   help="comment renderer cap: keep top-N segments by talk time (default: 10)")
    p.add_argument("--no-cache", action="store_true",
                   help="force re-download and re-transcription")
    p.add_argument("--no-speaker-id", action="store_true",
                   help="skip AssemblyAI speaker identification; rely on Claude name resolution only")
    p.add_argument("--speaker", default=DEFAULT_TARGET_SPEAKER, metavar="NAME",
                   help=f"target speaker (default: {DEFAULT_TARGET_SPEAKER!r})")
    return p


def run(args: argparse.Namespace) -> int:
    # Imports are deferred so `--help` and the pure stages stay dependency-light.
    from .acquire import acquire
    from .label import label_segments
    from .render import render_comment, render_json, render_links
    from .segments import extract_segments
    from .speakers import resolve_speakers, target_label
    from .transcribe import transcribe

    use_cache = not args.no_cache
    rules = SegmentRules(
        max_gap_s=args.max_gap,
        min_share=args.min_share,
        min_talk_s=args.min_duration,
        backchannel_s=args.backchannel,
        pre_roll_s=args.pre_roll,
    )

    print(f"[1/5] acquiring audio + metadata ...", file=sys.stderr)
    cache = acquire(args.url, use_cache=use_cache)
    meta = cache.load_meta() or {}

    print(f"[2/5] transcribing + diarizing (cached: {cache.transcript_path.exists() and use_cache}) ...",
          file=sys.stderr)
    utterances = transcribe(cache, use_cache=use_cache, speaker_id=not args.no_speaker_id)

    print(f"[3/5] resolving speaker names ...", file=sys.stderr)
    try:
        mapping = resolve_speakers(cache, utterances, args.speaker, use_cache=use_cache)
        label = target_label(mapping, args.speaker)
    except SpeakerAbsentError as e:
        print(str(e), file=sys.stderr)
        return EXIT_SPEAKER_ABSENT
    except SpeakerResolutionError as e:
        print(str(e), file=sys.stderr)
        return EXIT_NEEDS_REVIEW

    print(f"[4/5] extracting segments (target label: {label!r}) ...", file=sys.stderr)
    segments = extract_segments(utterances, label, rules)
    if not segments:
        print(f"'{args.speaker}' is present but no segment passed the rules — "
              "try loosening --min-share/--min-duration.", file=sys.stderr)

    print(f"[5/5] labeling {len(segments)} segment(s) ...", file=sys.stderr)
    segments = label_segments(segments)

    payload = render_json(cache.video_id, meta.get("title", ""), rules, segments, args.speaker)
    cache.save_segments(payload)

    if args.format in ("json", "all"):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    if args.format in ("comment", "all"):
        comment = render_comment(segments, max_segments=args.max_comment_segments)
        if comment:
            if args.format == "all":
                print()
            print(comment)
    if args.format in ("links", "all"):
        links = render_links(cache.video_id, segments)
        if links:
            if args.format == "all":
                print("\ninspection links:")
            print(links)
    print(f"\ncanonical JSON written to {cache.segments_path}", file=sys.stderr)
    return EXIT_OK


def main() -> None:
    args = build_parser().parse_args()
    try:
        sys.exit(run(args))
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:  # noqa: BLE001 — CLI boundary
        print(f"error: {e}", file=sys.stderr)
        sys.exit(EXIT_ERROR)


if __name__ == "__main__":
    main()
