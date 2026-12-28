#!/usr/bin/env python3
"""Channel metadata and recent uploads.

Usage:
  channel.py <url-or-handle> [--recent 20] [--json] [--videos]

Accepts @handle, a channel URL, a UC id, or a /c/ and /user/ legacy path.
"""
from __future__ import annotations

import argparse
import json
import sys

import ytlib

RECENT_LIMIT = 50


def via_api(handle: str, legacy: str | None, channel_id: str | None,
            recent: int) -> dict:
    if channel_id:
        cid = channel_id
    else:
        data = ytlib.api_get("search", {
            "part": "id",
            "type": "channel",
            "q": legacy or handle.lstrip("@"),
            "maxResults": "1",
        })
        items = data.get("items") or []
        if not items:
            ytlib.die(f"no channel found for {handle or legacy!r}")
        cid = (items[0].get("id") or {}).get("channelId")

    info = ytlib.api_get("channels", {
        "part": "snippet,statistics,contentDetails,brandingSettings",
        "id": cid,
    })
    items = info.get("items") or []
    if not items:
        ytlib.die(f"channel {cid} not found")
    c = items[0]
    snip = c.get("snippet", {})
    stats = c.get("statistics", {})
    uploads = (c.get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads")

    result = {
        "id": cid,
        "title": snip.get("title"),
        "handle": (snip.get("customUrl") or snip.get("customUrl")),
        "url": f"https://www.youtube.com/channel/{cid}",
        "description": snip.get("description"),
        "country": snip.get("country"),
        "published": snip.get("publishedAt"),
        "subscribers": int(stats.get("subscriberCount", 0) or 0),
        "views": int(stats.get("viewCount", 0) or 0),
        "videos": int(stats.get("videoCount", 0) or 0),
        "uploads_playlist": uploads,
    }

    if recent > 0:
        pl = ytlib.api_get("playlistItems", {
            "part": "contentDetails,snippet",
            "playlistId": uploads,
            "maxResults": str(min(recent, 50)),
        })
        vids = []
        for item in pl.get("items", []):
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                vids.append(vid)
        if vids:
            vdata = ytlib.api_get("videos", {
                "part": "snippet,statistics,contentDetails",
                "id": ",".join(vids),
                "maxResults": "50",
            })
            by_id = {v["id"]: v for v in vdata.get("items", [])}
            ordered = []
            for vid in vids:
                v = by_id.get(vid)
                if not v:
                    continue
                sn = v.get("snippet", {})
                ordered.append({
                    "id": vid,
                    "url": ytlib.video_url(vid),
                    "title": sn.get("title"),
                    "published": sn.get("publishedAt"),
                    "duration": ytlib.fmt_ts(
                        _iso_to_sec((v.get("contentDetails") or {}).get("duration"))
                    ),
                    "views": int((v.get("statistics") or {}).get("viewCount", 0) or 0),
                })
            result["recent"] = ordered
    return result


def _iso_to_sec(text: str | None) -> int:
    import re
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", text or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def via_ytdlp(handle: str, legacy: str | None, channel_id: str | None,
             recent: int) -> dict:
    if channel_id:
        url = f"https://www.youtube.com/channel/{channel_id}"
    elif handle:
        url = f"https://www.youtube.com/{handle}"
    else:
        url = f"https://www.youtube.com/{legacy}"

    proc = ytlib.ytdlp(["-J", "--flat-playlist", f"--playlist-end={max(recent, 1)}", url])
    if proc.returncode != 0:
        ytlib.die(f"cannot read channel: {proc.stderr.strip()[:400]}")
    try:
        d = json.loads(proc.stdout)
    except json.JSONDecodeError:
        ytlib.die("yt-dlp returned unparseable output")

    entries = (d.get("entries") or []) if recent > 0 else []
    vids = []
    for e in entries:
        vid = e.get("id")
        if not vid:
            continue
        vids.append({
            "id": vid,
            "url": ytlib.video_url(vid),
            "title": e.get("title"),
            "published": e.get("upload_date"),
            "duration": ytlib.fmt_ts(e.get("duration")) if e.get("duration") else None,
            "views": e.get("view_count"),
        })
    return {
        "id": d.get("channel_id"),
        "title": d.get("channel") or d.get("title"),
        "url": d.get("webpage_url") or url,
        "handle": None,
        "description": None,
        "published": None,
        "subscribers": d.get("channel_follower_count"),
        "views": None,
        "videos": None,
        "recent": vids,
    }


def render(ch: dict) -> str:
    lines = [
        f"channel     {ch.get('title')} ({ch.get('id') or 'unknown id'})",
        f"url         {ch.get('url')}",
    ]
    if ch.get("subscribers") is not None:
        lines.append(f"subscribers {ytlib.human_count(ch['subscribers'])}")
    if ch.get("views") is not None:
        lines.append(f"views       {ytlib.human_count(ch['views'])}")
    if ch.get("videos") is not None:
        lines.append(f"videos      {ch['videos']}")
    if ch.get("country"):
        lines.append(f"country     {ch['country']}")
    if ch.get("published"):
        lines.append(f"joined      {ch['published']}")
    recent = ch.get("recent") or []
    if recent:
        lines.append("")
        lines.append(f"recent uploads ({len(recent)})")
        for v in recent:
            dur = f"  {v['duration']}" if v.get("duration") else ""
            views = f"  {ytlib.human_count(v['views'])} views" if v.get("views") else ""
            lines.append(f"  {v['url']}  {v.get('title')}{dur}{views}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Channel metadata and recent uploads.")
    ap.add_argument("input", help="@handle, channel URL, or UC id")
    ap.add_argument("--recent", type=int, default=10,
                    help="number of recent uploads to list (0 to skip, max 50)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--force-ytdlp", action="store_true")
    args = ap.parse_args()

    if args.recent < 0 or args.recent > RECENT_LIMIT:
        ap.error(f"--recent must be between 0 and {RECENT_LIMIT}")

    parsed = ytlib.parse_input(args.input)
    if parsed["kind"] == "video":
        ytlib.die("expected a channel; got a video URL. Use video_meta.py for videos.")
    if parsed["kind"] == "unknown":
        ytlib.die(f"unrecognized channel reference: {args.input!r}")

    if ytlib.has_api() and not args.force_ytdlp:
        try:
            ch = via_api(parsed["handle"], parsed["legacy"], parsed["id"], args.recent)
        except SystemExit as exc:
            if exc.code == 0:
                raise
            ytlib.warn("API path failed, falling back to yt-dlp")
            ch = via_ytdlp(parsed["handle"], parsed["legacy"], parsed["id"], args.recent)
    else:
        ch = via_ytdlp(parsed["handle"], parsed["legacy"], parsed["id"], args.recent)

    if args.json:
        print(json.dumps(ch, indent=2, ensure_ascii=False))
    else:
        print(render(ch), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
