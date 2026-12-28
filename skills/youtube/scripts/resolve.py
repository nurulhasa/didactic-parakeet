#!/usr/bin/env python3
"""Resolve any YouTube URL or id into a canonical form.

Usage:
  resolve.py <url-or-id> [--json]

Handles watch, youtu.be, shorts, embed, live, music.youtube, playlist,
channel ids, legacy /c/ and /user/ paths, and @handles.
"""
from __future__ import annotations

import argparse
import json
import sys

import ytlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Resolve a YouTube reference to canonical form.")
    ap.add_argument("input", help="URL, video id, @handle, or channel id")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--title", action="store_true",
                    help="also fetch the video title (requires API key or network)")
    args = ap.parse_args()

    parsed = ytlib.parse_input(args.input)

    if parsed["kind"] == "unknown":
        ytlib.warn(f"unrecognized input: {parsed['raw']!r}")
        if args.json:
            print(json.dumps(parsed, indent=2))
        return 2

    result = dict(parsed)
    if parsed["kind"] == "video":
        result["canonical"] = ytlib.video_url(parsed["id"])
        result["short"] = ytlib.SHORT_URL.format(parsed["id"])

    if args.title and parsed["kind"] == "video" and ytlib.has_api():
        try:
            data = ytlib.api_get("videos", {
                "part": "snippet,contentDetails,statistics",
                "id": parsed["id"],
            })
            items = data.get("items") or []
            if items:
                snip = items[0].get("snippet", {})
                result["title"] = snip.get("title")
                result["channel"] = snip.get("channelTitle")
        except SystemExit:
            result["title_error"] = "lookup failed"

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        if parsed["kind"] == "video":
            print(f"video      {parsed['id']}")
            print(f"canonical  {result.get('canonical')}")
            print(f"short      {result.get('short')}")
            if result.get("list_id"):
                print(f"playlist   {result['list_id']}")
            if result.get("title"):
                print(f"title      {result['title']}")
            if result.get("channel"):
                print(f"channel    {result['channel']}")
        elif parsed["kind"] == "playlist":
            print(f"playlist   {parsed['list_id']}")
        elif parsed["kind"] == "channel":
            if parsed.get("id"):
                print(f"channel    {parsed['id']}")
            if parsed.get("handle"):
                print(f"handle     {parsed['handle']}")
            if parsed.get("legacy"):
                print(f"legacy     {parsed['legacy']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
