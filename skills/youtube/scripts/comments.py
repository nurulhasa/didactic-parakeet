#!/usr/bin/env python3
"""Pull comment threads for a video.

Usage:
  comments.py <url-or-id> [--max 20] [--replies] [--json]

Note: comments are frequently disabled, deleted, or held for review. An empty
result means exactly that, not that nobody watched.
"""
from __future__ import annotations

import argparse
import json
import sys

import ytlib

PAGE = 100


def via_api(video_id: str, limit: int, want_replies: bool) -> list[dict]:
    out: list[dict] = []
    token = None
    while len(out) < limit:
        params = {
            "part": "snippet,replies" if want_replies else "snippet",
            "videoId": video_id,
            "maxResults": str(min(PAGE, limit - len(out))),
            "order": "relevance",
            "textFormat": "plainText",
        }
        if token:
            params["pageToken"] = token
        data = ytlib.api_get("commentThreads", params)
        for item in data.get("items", []):
            top = (item.get("snippet") or {}).get("topLevelComment") or {}
            s = top.get("snippet") or {}
            out.append({
                "author": s.get("authorDisplayName"),
                "author_channel": s.get("authorChannelId", {}).get("value"),
                "text": (s.get("textDisplay") or "").strip(),
                "likes": int(s.get("likeCount", 0) or 0),
                "published": s.get("publishedAt"),
                "replies": int((item.get("snippet") or {}).get("totalReplyCount", 0) or 0),
            })
        token = data.get("nextPageToken")
        if not token:
            break
    return out[:limit]


def via_ytdlp(video_id: str, limit: int) -> list[dict]:
    proc = ytlib.ytdlp([
        "-J", "--skip-download", "--write-comments", "--no-playlist",
        ytlib.video_url(video_id),
    ], timeout=600)
    if proc.returncode != 0:
        ytlib.die(f"comment fetch failed: {proc.stderr.strip()[:400]}")
    try:
        d = json.loads(proc.stdout)
    except json.JSONDecodeError:
        ytlib.die("yt-dlp returned unparseable output")

    out = []
    for c in d.get("comments") or []:
        if len(out) >= limit:
            break
        text = (c.get("text") or "").strip()
        if not text:
            continue
        out.append({
            "author": c.get("author") or c.get("uploader"),
            "author_channel": c.get("author_id"),
            "text": text,
            "likes": c.get("like_count") or 0,
            "published": c.get("timestamp"),
            "replies": c.get("reply_count") or 0,
            "time_text": c.get("time_text"),
            "is_pinned": bool(c.get("is_pinned")),
            "is_creator": bool(c.get("is_creator") or c.get("author_is_uploader")),
        })
    return out


def render(comments: list[dict], video_id: str) -> str:
    if not comments:
        return f"no comments retrieved for {video_id} (comments may be disabled)"
    lines = [f"# {len(comments)} comments on {video_id}", ""]
    for c in comments:
        tag = ""
        if c.get("is_pinned"):
            tag += " [pinned]"
        if c.get("is_creator"):
            tag += " [creator]"
        stamp = c.get("time_text") or c.get("published") or ""
        likes = f"  ↑{ytlib.human_count(c['likes'])}" if c.get("likes") else ""
        head = f"{c.get('author')}{tag}  ·  {stamp}{likes}"
        body = " ".join((c.get("text") or "").split())
        lines.append(head)
        lines.append(f"  {body}")
        if c.get("replies"):
            lines.append(f"  ↳ {c['replies']} replies")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Pull YouTube comments.")
    ap.add_argument("input", help="URL or video id")
    ap.add_argument("--max", type=int, default=20, help="comments to retrieve")
    ap.add_argument("--replies", action="store_true", help="include reply text (slower)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--force-ytdlp", action="store_true")
    args = ap.parse_args()

    parsed = ytlib.parse_input(args.input)
    if parsed["kind"] != "video":
        ytlib.die(f"expected a video, got {parsed['kind']}: {parsed['raw']!r}")
    video_id = parsed["id"]

    if ytlib.has_api() and not args.force_ytdlp:
        try:
            comments = via_api(video_id, args.max, args.replies)
        except SystemExit as exc:
            if exc.code == 0:
                raise
            ytlib.warn("API comment path failed, falling back to yt-dlp")
            comments = via_ytdlp(video_id, args.max)
    else:
        comments = via_ytdlp(video_id, args.max)

    if args.json:
        print(json.dumps(comments, indent=2, ensure_ascii=False))
    else:
        print(render(comments, video_id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
