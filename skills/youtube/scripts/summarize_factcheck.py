#!/usr/bin/env python3
"""Make an extractive YouTube summary and a claim-verification register.

Usage:
  summarize_factcheck.py <url-or-id> [--points 5] [--claims 12] [--json]
  summarize_factcheck.py --transcript path/to/transcript.json [--json]
  summarize_factcheck.py --demo [--json]

The local script deliberately does not claim to be an independent fact-checker.
It extracts timestamped claims and marks them Unverified. An agent or workflow
must check them against independent sources before using a stronger verdict.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import compare
import transcript
import ytlib

FACTUAL_MARKER = re.compile(
    r"(?:\b(?:according\s+to|research|study|studies|experiment|experiments|"
    r"trial|trials|found|showed|shows|proved|proves|demonstrated|demonstrates|"
    r"reported|says|said|claims?|evidence|scientists?|experts?)\b|%|\b\d{4}\b)",
    re.I,
)


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def load_demo() -> dict:
    fixture = Path(__file__).resolve().parent.parent / "examples" / "sample_transcript.json"
    return ytlib.load_json(str(fixture))


def validate_transcript(data, source: str) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("segments"), list):
        ytlib.die(f"{source} must contain a JSON object with a segments list")
    for index, segment in enumerate(data["segments"]):
        if not isinstance(segment, dict) or "start" not in segment or "text" not in segment:
            ytlib.die(f"{source}: segment {index + 1} needs start and text fields")
        if not isinstance(segment["text"], str):
            ytlib.die(f"{source}: segment {index + 1} text must be a string")
        try:
            float(segment["start"])
        except (TypeError, ValueError):
            ytlib.die(f"{source}: segment {index + 1} start must be numeric")
    return data


def load_local(path: str) -> dict:
    return validate_transcript(ytlib.load_json(path), path)


def fetch_real(ref: str, lang: str | None, mode: str, dedupe: bool) -> dict:
    parsed = ytlib.parse_input(ref)
    if parsed["kind"] != "video":
        ytlib.die(f"expected a video, got {parsed['kind']}: {ref!r}")
    data = transcript.get_transcript(
        parsed["id"], lang=lang, mode=mode, collapse_repeats=dedupe
    )
    if data.get("error"):
        message = data["error"]
        if data.get("available"):
            message += "\n" + data["available"]
        ytlib.die(message, code=3)
    if not data.get("segments"):
        ytlib.die("the caption track contained no readable text", code=4)
    return validate_transcript(data, parsed["id"])


def claim_rows(segs: list[dict], limit: int) -> list[dict]:
    """Extract sentences containing numbers or explicit factual markers."""
    claims: list[dict] = []
    seen: set[tuple[float, str]] = set()
    for segment in segs:
        start = float(segment.get("start") or 0)
        for sentence in compare.sentences(segment.get("text", "")):
            numbers = compare.extract_numbers(sentence)
            if not numbers and not FACTUAL_MARKER.search(sentence):
                continue
            key = (round(start, 3), sentence)
            if key in seen:
                continue
            seen.add(key)
            claims.append({
                "id": f"claim-{len(claims) + 1}",
                "at": ytlib.fmt_ts(start),
                "claim": sentence,
                "verdict": "Unverified",
                "confidence": "Unverified",
                "sources": [],
            })
            if len(claims) >= limit:
                return claims
    return claims


def build_payload(data: dict, points: int, claim_limit: int) -> dict:
    segs = data.get("segments") or []
    video_id = data.get("video_id") or data.get("id") or "unknown"
    key_points = [
        {"at": ytlib.fmt_ts(point.get("at")), "text": point.get("text", "")}
        for point in compare.key_points(segs, points)
    ]
    limitations = [
        "This is an extractive summary; it does not replace watching the video.",
        "Captions omit visual context, tone, and on-screen text, and may contain errors.",
        "No independent sources were fetched; every claim remains Unverified.",
    ]
    if data.get("track") == "auto":
        limitations.insert(0, "Auto-generated captions may contain transcription errors.")
    return {
        "video": {
            "id": video_id,
            "url": data.get("url") or "",
            "title": data.get("title") or video_id,
            "channel": data.get("channel") or "unknown",
        },
        "transcript": {
            "language": data.get("language") or "unknown",
            "track": data.get("track") or "unknown",
            "segments": len(segs),
        },
        "summary": {
            "method": "extractive",
            "key_points": key_points,
        },
        "claims": claim_rows(segs, claim_limit),
        "fact_check": {
            "status": "Unverified",
            "note": "No independent sources were fetched by the local script.",
        },
        "limitations": limitations,
        "approval_required": True,
        "next_step": "human_review",
    }


def markdown_cell(value) -> str:
    return str(value or "").replace("|", "\\|").replace("\n", " ")


def render_markdown(payload: dict) -> str:
    video = payload["video"]
    track = payload["transcript"]
    lines = [
        f"# YouTube summary & fact-check — {video['title']}",
        "",
        f"- **URL:** {video['url'] or 'not supplied'}",
        f"- **Channel:** {video['channel']}",
        f"- **Transcript:** {track['track']} ({track['language']}), "
        f"{track['segments']} segments",
        "",
        "## Extractive summary",
        "",
    ]
    if payload["summary"]["key_points"]:
        for point in payload["summary"]["key_points"]:
            lines.append(f"- **{point['at']}** {point['text']}")
    else:
        lines.append("No readable transcript segments were available.")

    lines += ["", "## Claims requiring verification", ""]
    if payload["claims"]:
        lines += ["| Time | Claim | Verdict |", "|---|---|---|"]
        for claim in payload["claims"]:
            lines.append(
                f"| {claim['at']} | {markdown_cell(claim['claim'])} | "
                f"{claim['verdict']} |"
            )
        lines += [
            "",
            "These are claims to check, not confirmed facts. Independent sources "
            "are required before changing a verdict.",
        ]
    else:
        lines.append("No candidate factual claims were detected; this is not a fact-check.")

    lines += ["", "## Limitations", ""]
    lines += [f"- {item}" for item in payload["limitations"]]
    lines += [
        "",
        "**Approval:** required before publication, export to a public destination, "
        "or any other external side effect.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Summarize a YouTube transcript and register claims for verification."
    )
    ap.add_argument("input", nargs="?", help="YouTube URL or video ID")
    ap.add_argument("--transcript", help="use a local transcript JSON instead of fetching")
    ap.add_argument("--demo", action="store_true", help="use the bundled offline transcript")
    ap.add_argument("--points", type=positive_int, default=5,
                    help="number of extractive summary points (default: 5)")
    ap.add_argument("--claims", type=positive_int, default=12,
                    help="maximum claims to register (default: 12)")
    ap.add_argument("--lang", help="caption language, e.g. en or en-US")
    track = ap.add_mutually_exclusive_group()
    track.add_argument("--auto", action="store_true", help="require auto-generated captions")
    track.add_argument("--manual", action="store_true", help="require manual captions")
    ap.add_argument("--dedupe", action="store_true",
                    help="collapse repeated consecutive caption lines")
    ap.add_argument("--json", action="store_true", help="emit the structured JSON contract")
    ap.add_argument("-o", "--output", help="write output to this file instead of stdout")
    args = ap.parse_args()

    if args.demo and (args.input or args.transcript):
        ap.error("--demo cannot be combined with a URL or --transcript")
    if args.transcript and args.input:
        ap.error("use either a URL or --transcript, not both")
    if not args.demo and not args.transcript and not args.input:
        ap.error("a YouTube URL, --transcript, or --demo is required")

    if args.demo:
        data = validate_transcript(load_demo(), "demo transcript")
    elif args.transcript:
        data = load_local(args.transcript)
    else:
        mode = "auto" if args.auto else "manual" if args.manual else "any"
        data = fetch_real(args.input, args.lang, mode, args.dedupe)

    if not data.get("segments"):
        ytlib.die("the transcript contained no readable segments", code=4)
    payload = build_payload(data, args.points, args.claims)
    if args.json:
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    else:
        text = render_markdown(payload)
    ytlib.write_out(text, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
