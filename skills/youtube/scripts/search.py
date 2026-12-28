#!/usr/bin/env python3
"""Search YouTube and return normalized results.

Usage:
  search.py "query" [--max 10] [--order date|relevance|viewCount] [--duration short|medium|long]
                    [--after 7d] [--channel @handle] [--json]

Uses the Data API when a key is configured, otherwise yt-dlp's ytsearch.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone

import ytlib

DURATIONS = {"short": "short", "medium": "medium", "long": "long"}
ORDERS = {"relevance", "date", "viewCount", "rating", "title"}


def parse_after(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    m = re.match(r"^(\d+)\s*([dwm])$", v)
    if m:
        n = int(m.group(1))
        unit = {"d": "days", "w": "weeks", "m": "weeks"}[m.group(2)]
        if m.group(2) == "m":
            n *= 4
        dt = datetime.now(timezone.utc) - timedelta(**{unit: n})
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v
    except ValueError:
        ytlib.die(f"--after must be an ISO date or like 7d / 2w / 1m, got {value!r}")


def via_api(args, channel_id: str | None) -> list[dict]:
    params = {
        "part": "snippet",
        "type": "video",
        "q": args.query,
        "maxResults": str(min(args.max, 50)),
        "order": args.order,
    }
    if args.duration in DURATIONS:
        params["videoDuration"] = args.duration
    if args.after:
        params["publishedAfter"] = parse_after(args.after)
    if channel_id:
        params["channelId"] = channel_id
    data = ytlib.api_get("search", params)
    out = []
    for item in data.get("items", []):
        snip = item.get("snippet", {})
        vid = (item.get("id") or {}).get("videoId")
        if not vid:
            continue
        out.append({
            "position": len(out) + 1,
            "id": vid,
            "url": ytlib.video_url(vid),
            "title": snip.get("title"),
            "channel": snip.get("channelTitle"),
            "channel_id": snip.get("channelId"),
            "published": snip.get("publishedAt"),
            "description": (snip.get("description") or "").strip(),
        })
    return out


def via_ytdlp(args) -> list[dict]:
    if args.duration:
        ytlib.warn("--duration filtering needs an API key; returning unfiltered results")
    if args.after:
        ytlib.warn("--after filtering needs an API key; returning unfiltered results")
    query = args.query
    n = max(args.max, 1)
    proc = ytlib.ytdlp([
        f"ytsearch{n}:{query}",
        "--flat-playlist",
        "--dump-json",
        "--no-playlist",
    ])
    if proc.returncode != 0:
        ytlib.die(f"search failed: {proc.stderr.strip()[:400]}")
    out = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        vid = d.get("id") or d.get("ie_key")
        if not vid or d.get("_type") == "playlist":
            continue
        out.append({
            "position": len(out) + 1,
            "id": vid,
            "url": ytlib.video_url(vid),
            "title": d.get("title"),
            "channel": d.get("channel") or d.get("uploader"),
            "channel_id": d.get("channel_id"),
            "published": d.get("upload_date"),
            "duration": d.get("duration"),
            "views": d.get("view_count"),
            "description": (d.get("description") or "").strip()[:300],
        })
    return out


def resolve_channel_id(handle: str | None) -> str | None:
    if not handle:
        return None
    if ytlib.CHANNEL_ID_RE.match(handle):
        return handle
    data = ytlib.api_get("search", {
        "part": "id",
        "type": "channel",
        "q": handle.lstrip("@"),
        "maxResults": "1",
    })
    items = data.get("items") or []
    if not items:
        ytlib.die(f"no channel found for {handle!r}")
    return (items[0].get("id") or {}).get("channelId")


def render(results: list[dict]) -> str:
    if not results:
        return "no results"
    lines = []
    for r in results:
        dur = r.get("duration")
        dur_s = f"  {ytlib.fmt_ts(dur)}" if dur else ""
        views = f"  {ytlib.human_count(r['views'])} views" if r.get("views") else ""
        lines.append(f"{r['position']:>2}. {r['title']}")
        lines.append(f"    {r['url']}  ·  {r.get('channel')}{dur_s}{views}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Search YouTube.")
    ap.add_argument("query", help="search terms")
    ap.add_argument("--max", type=int, default=10, help="results to return (max 50 via API)")
    ap.add_argument("--order", choices=sorted(ORDERS), default="relevance")
    ap.add_argument("--duration", choices=sorted(DURATIONS))
    ap.add_argument("--after", help="published after: ISO date or 7d / 2w / 1m")
    ap.add_argument("--channel", help="restrict to a channel (@handle or UC id)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--force-ytdlp", action="store_true")
    args = ap.parse_args()

    if args.max < 1:
        ap.error("--max must be >= 1")

    channel_id = None
    if args.channel:
        if not ytlib.has_api():
            ytlib.warn("--channel filtering needs an API key; ignoring")
        else:
            channel_id = resolve_channel_id(args.channel)

    if ytlib.has_api() and not args.force_ytdlp:
        try:
            results = via_api(args, channel_id)
        except SystemExit as exc:
            if exc.code == 0:
                raise
            ytlib.warn("API search failed, falling back to yt-dlp")
            results = via_ytdlp(args)
    else:
        results = via_ytdlp(args)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print(render(results), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
