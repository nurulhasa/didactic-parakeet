#!/usr/bin/env python3
"""Fetch normalized metadata for a YouTube video.

Usage:
  video_meta.py <url-or-id> [--json] [--raw]

Uses the YouTube Data API when YOUTUBE_API_KEY is set, otherwise yt-dlp.
The API path is preferred: counters are stable and the schema is documented.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone

import ytlib

ISO_DURATION = re.compile(
    r"^P(?:(?P<d>\d+)D)?T?(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?$"
)


def parse_iso_duration(text: str) -> int:
    """Convert PT1H2M3S to seconds."""
    m = ISO_DURATION.match(text or "")
    if not m:
        return 0
    d = int(m.group("d") or 0)
    h = int(m.group("h") or 0)
    mi = int(m.group("m") or 0)
    s = int(m.group("s") or 0)
    return d * 86400 + h * 3600 + mi * 60 + s


def via_api(video_id: str) -> dict:
    data = ytlib.api_get("videos", {
        "part": "snippet,contentDetails,statistics,status",
        "id": video_id,
    })
    items = data.get("items") or []
    if not items:
        ytlib.die(f"API returned no video for {video_id} (private, deleted, or blocked)")
    v = items[0]
    snip = v.get("snippet", {})
    stats = v.get("statistics", {})
    details = v.get("contentDetails", {})
    status = v.get("status", {})

    # captions.list is unreliable for videos the caller does not own; treat a
    # failure as "unknown" rather than an error.
    cap = ytlib.api_get("captions", {"part": "snippet", "videoId": video_id}, quiet=True)
    captions = None
    if cap:
        captions = sorted({
            (c.get("snippet") or {}).get("language")
            for c in cap.get("items", [])
            if (c.get("snippet") or {}).get("language")
        }) or None

    published = snip.get("publishedAt")
    return {
        "id": video_id,
        "url": ytlib.video_url(video_id),
        "title": snip.get("title"),
        "channel": snip.get("channelTitle"),
        "channel_id": snip.get("channelId"),
        "published": published,
        "published_local": None,
        "duration": parse_iso_duration(details.get("duration")),
        "duration_human": ytlib.fmt_ts(parse_iso_duration(details.get("duration"))),
        "views": int(stats.get("viewCount", 0) or 0),
        "likes": int(stats.get("likeCount", 0) or 0),
        "comments": int(stats.get("commentCount", 0) or 0),
        "tags": snip.get("tags") or [],
        "description": snip.get("description"),
        "thumbnail": (snip.get("thumbnails", {}).get("maxres")
                      or snip.get("thumbnails", {}).get("high")
                      or snip.get("thumbnails", {}).get("medium")
                      or {}).get("url"),
        "caption_languages": captions,
        "is_live": snip.get("liveBroadcastContent", "none") != "none",
        "privacy": status.get("privacyStatus"),
        "license": status.get("license"),
        "source": "api",
    }


def via_ytdlp(video_id: str) -> dict:
    url = ytlib.video_url(video_id)
    proc = ytlib.ytdlp(["-J", "--no-playlist", "--skip-download", url])
    if proc.returncode != 0:
        ytlib.die(f"yt-dlp could not fetch {url}: {proc.stderr.strip()[:400]}")
    try:
        d = json.loads(proc.stdout)
    except json.JSONDecodeError:
        ytlib.die("yt-dlp returned unparseable output")

    subs = d.get("subtitles") or {}
    auto = d.get("automatic_captions") or {}
    langs = sorted(set(subs) | set(auto))
    manual = sorted(subs)
    machine = sorted(auto)

    published = d.get("upload_date")
    published_iso = None
    if published and len(published) == 8:
        published_iso = f"{published[:4]}-{published[4:6]}-{published[6:]}"

    duration = d.get("duration") or 0
    return {
        "id": d.get("id") or video_id,
        "url": d.get("webpage_url") or ytlib.video_url(video_id),
        "title": d.get("title"),
        "channel": d.get("channel") or d.get("uploader"),
        "channel_id": d.get("channel_id"),
        "published": published_iso or published,
        "published_local": None,
        "duration": duration,
        "duration_human": ytlib.fmt_ts(duration),
        "views": d.get("view_count") or 0,
        "likes": d.get("like_count") or 0,
        "comments": d.get("comment_count") or 0,
        "tags": d.get("tags") or [],
        "description": d.get("description"),
        "thumbnail": d.get("thumbnail"),
        "caption_languages": langs,
        "manual_captions": manual,
        "auto_captions": machine,
        "is_live": bool(d.get("is_live")) or d.get("live_status") == "is_live",
        "privacy": None,
        "license": None,
        "availability": d.get("availability"),
        "source": "yt-dlp",
    }


def local_time(iso: str | None) -> str | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def get_meta(video_id: str, force_ytdlp: bool = False) -> dict:
    """Fetch metadata via the API when possible, else yt-dlp."""
    if ytlib.has_api() and not force_ytdlp:
        try:
            return via_api(video_id)
        except SystemExit as exc:
            if exc.code == 0:
                raise
            ytlib.warn("API path failed, falling back to yt-dlp")
    return via_ytdlp(video_id)


def render(meta: dict) -> str:
    lines = [
        f"title       {meta.get('title')}",
        f"channel     {meta.get('channel')} ({meta.get('channel_id') or 'unknown id'})",
        f"published   {meta.get('published')}",
        f"duration    {meta.get('duration_human')} ({meta.get('duration')}s)",
        f"views       {ytlib.human_count(meta.get('views'))}",
        f"likes       {ytlib.human_count(meta.get('likes'))}",
        f"comments    {ytlib.human_count(meta.get('comments'))}",
        f"live        {meta.get('is_live')}",
        f"source      {meta.get('source')}",
    ]
    caps = meta.get("caption_languages")
    if caps:
        lines.append("captions    " + ", ".join(caps))
    else:
        lines.append("captions    none detected")
    tags = meta.get("tags") or []
    if tags:
        lines.append("tags        " + ", ".join(tags[:12]))
    desc = meta.get("description") or ""
    if desc.strip():
        lines.append("")
        lines.append("description")
        lines.append("\n".join("  " + ln for ln in desc.strip().splitlines()[:40]))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch normalized YouTube video metadata.")
    ap.add_argument("input", help="URL or video id")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    ap.add_argument("--raw", action="store_true", help="emit the upstream payload verbatim")
    ap.add_argument("--force-ytdlp", action="store_true",
                    help="skip the API even if a key is set")
    args = ap.parse_args()

    parsed = ytlib.parse_input(args.input)
    if parsed["kind"] != "video":
        ytlib.die(f"expected a video, got {parsed['kind']}: {parsed['raw']!r}")
    vid = parsed["id"]

    meta = get_meta(vid, force_ytdlp=args.force_ytdlp)

    meta["published_local"] = local_time(meta.get("published"))

    if args.raw:
        print(json.dumps(meta, indent=2, ensure_ascii=False))
        return 0
    if args.json:
        print(json.dumps(meta, indent=2, ensure_ascii=False))
        return 0
    print(render(meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
