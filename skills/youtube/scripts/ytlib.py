#!/usr/bin/env python3
"""Shared helpers for the youtube skill scripts.

Standard library only. yt-dlp is invoked as a subprocess so every script
degrades to a clear error message when it is not installed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
PLAYLIST_ID_RE = re.compile(r"^(PL|LL|FL|RD|UU|PU|TL)[A-Za-z0-9_-]{10,}$")
HANDLE_RE = re.compile(r"^@[\w.-]{3,30}$")

VIDEO_HOSTS = {
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "music.youtube.com",
}

API_BASE = "https://www.googleapis.com/youtube/v3"

VIDEO_URL = "https://www.youtube.com/watch?v={}"
SHORT_URL = "https://youtu.be/{}"


def die(msg: str, code: int = 1) -> None:
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def info(msg: str) -> None:
    print(f"· {msg}", file=sys.stderr)


def warn(msg: str) -> None:
    print(f"warning: {msg}", file=sys.stderr)


def parse_input(raw: str) -> dict:
    """Classify any user-supplied YouTube reference.

    Returns a dict with keys: kind, id, list_id, handle, legacy, raw.
    kind is one of: video, channel, playlist, unknown.
    """
    raw = (raw or "").strip()
    if not raw:
        die("empty input")

    if VIDEO_ID_RE.match(raw):
        return {"kind": "video", "id": raw, "list_id": None,
                "handle": None, "legacy": None, "raw": raw}

    if HANDLE_RE.match(raw):
        return {"kind": "channel", "id": None, "list_id": None,
                "handle": raw, "legacy": None, "raw": raw}

    if not re.match(r"^https?://", raw, re.I):
        return {"kind": "unknown", "id": None, "list_id": None,
                "handle": None, "legacy": None, "raw": raw}

    u = urllib.parse.urlparse(raw)
    host = (u.netloc or "").lower()
    for prefix in ("www.", "m.", "music."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    if host not in VIDEO_HOSTS:
        return {"kind": "unknown", "id": None, "list_id": None,
                "handle": None, "legacy": None, "raw": raw}

    q = urllib.parse.parse_qs(u.query)
    path = [p for p in u.path.split("/") if p]

    list_id = q.get("list", [None])[0]
    vid = q.get("v", [None])[0]
    if not vid and path:
        if host == "youtu.be":
            vid = path[0]
        elif path[0] in {"shorts", "embed", "live", "v", "video"} and len(path) > 1:
            vid = path[1]

    if vid and VIDEO_ID_RE.match(vid):
        return {"kind": "video", "id": vid, "list_id": list_id,
                "handle": None, "legacy": None, "raw": raw}

    if list_id and PLAYLIST_ID_RE.match(list_id):
        return {"kind": "playlist", "id": None, "list_id": list_id,
                "handle": None, "legacy": None, "raw": raw}

    if path:
        if path[0] == "channel" and len(path) > 1:
            return {"kind": "channel", "id": path[1], "list_id": None,
                    "handle": None, "legacy": None, "raw": raw}
        if path[0] in {"c", "user"} and len(path) > 1:
            return {"kind": "channel", "id": None, "list_id": None,
                    "handle": None, "legacy": path[1], "raw": raw}
        if path[0].startswith("@"):
            return {"kind": "channel", "id": None, "list_id": None,
                    "handle": path[0], "legacy": None, "raw": raw}

    return {"kind": "unknown", "id": None, "list_id": None,
            "handle": None, "legacy": None, "raw": raw}


def video_url(video_id: str) -> str:
    return VIDEO_URL.format(video_id)


def api_key() -> str | None:
    key = os.environ.get("YOUTUBE_API_KEY")
    if key:
        return key.strip()
    for p in (Path.home() / ".config" / "youtube-skill" / "api_key",
              Path.home() / ".youtube-skill-key"):
        try:
            if p.is_file():
                val = p.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            pass
    return None


def api_get(endpoint: str, params: dict, quiet: bool = False) -> dict | None:
    """Call the YouTube Data API v3 and return the parsed JSON body.

    With quiet=True a failed call returns None instead of raising, for
    optional enrichments (caption language lists) that are nice to have
    but not worth aborting for.
    """
    import urllib.request
    import urllib.error

    key = api_key()
    if not key:
        if quiet:
            return None
        die("no API key. Set YOUTUBE_API_KEY or write ~/.config/youtube-skill/api_key")

    payload = dict(params)
    payload["key"] = key
    url = f"{API_BASE}/{endpoint}?{urllib.parse.urlencode(payload)}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        if quiet:
            return None
        body = exc.read().decode("utf-8", "replace")[:500]
        die(f"API {exc.code}: {body}")
    except urllib.error.URLError as exc:
        if quiet:
            return None
        die(f"API request failed: {exc.reason}")


def has_api() -> bool:
    return api_key() is not None


def ytdlp(args: list[str], timeout: int = 300, check: bool = False):
    exe = shutil.which("yt-dlp")
    if not exe:
        die("yt-dlp is required for this operation. Install it with: pip install yt-dlp")
    cmd = [exe, "--no-warnings", "--no-color", "--no-progress"] + list(args)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        die(f"yt-dlp failed ({proc.returncode}): {proc.stderr.strip()[:500]}")
    return proc


def fmt_ts(seconds) -> str:
    """Format seconds as mm:ss or h:mm:ss."""
    try:
        sec = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "00:00"
    h, rem = divmod(max(sec, 0), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def human_count(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "unknown"
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(n) >= div:
            return f"{n / div:.1f}{unit}".replace(".0", "")
    return str(n)


def write_out(text: str, out: str | None) -> None:
    if out and out != "-":
        p = Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        info(f"wrote {p}")
    else:
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")


def load_json(path: str) -> dict | list:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        die(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        die(f"invalid JSON in {path}: {exc}")
