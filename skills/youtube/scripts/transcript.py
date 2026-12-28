#!/usr/bin/env python3
"""Extract a YouTube transcript with per-line timestamps.

Usage:
  transcript.py <url-or-id> [--lang en] [--auto|--manual] [--list-langs]
                        [--format txt|json|srt|vtt] [-o OUT] [--dedupe]

Manual captions are preferred over automatic ones. The output always records
which track was used so the reader knows how much to trust the wording.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import ytlib

VTT_TS = re.compile(
    r"^(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
FILLER = {"[Music]", "[music]", "[Applause]", "[Laughter]", "[", "]"}


def ts_to_sec(parts) -> float:
    h = int(parts[0] or 0)
    m = int(parts[1])
    s = int(parts[2])
    ms = int(parts[3])
    return h * 3600 + m * 60 + s + ms / 1000.0


def parse_vtt(path: Path) -> list[dict]:
    segs: list[dict] = []
    start = end = None
    buf: list[str] = []

    def flush():
        if start is None:
            return
        text = " ".join(" ".join(buf).split())
        if text and text not in FILLER and not text.startswith("WEBVTT"):
            segs.append({"start": start, "end": end, "text": text})

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = VTT_TS.match(line.strip())
        if m:
            flush()
            start = ts_to_sec(m.group(1, 2, 3, 4))
            end = ts_to_sec(m.group(5, 6, 7, 8))
            buf = []
            continue
        if line.startswith("WEBVTT") or line.startswith("Kind:") or line.startswith("Language:"):
            continue
        if re.match(r"^\d+$", line.strip()):
            continue
        if "-->" in line:
            continue
        if line.strip():
            buf.append(re.sub(r"<[^>]+>", "", line.strip()))
    flush()
    return segs


def parse_json3(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError:
        return parse_vtt(path)
    segs: list[dict] = []
    for ev in data.get("events", []):
        text = "".join(s.get("utf8", "") for s in ev.get("segs", []))
        text = " ".join(text.split())
        if not text or text in FILLER:
            continue
        start = (ev.get("tStartMs") or 0) / 1000.0
        dur = ev.get("dDurationMs")
        segs.append({"start": start, "end": start + dur / 1000.0 if dur else None, "text": text})
    return segs


def load_segments(path: Path) -> list[dict]:
    if path.suffix == ".json3" or path.suffix == ".json":
        return parse_json3(path)
    return parse_vtt(path)


def dedupe(segs: list[dict]) -> list[dict]:
    """Collapse auto-caption repeats: [Hello] [Hello] [world] -> [Hello] [world]."""
    out: list[dict] = []
    for seg in segs:
        if out and out[-1]["text"].lower() == seg["text"].lower():
            out[-1]["end"] = seg["end"]
            continue
        out.append(dict(seg))
    return out


def render_txt(video_id: str, lang: str, track: str, segs: list[dict]) -> str:
    lines = [
        f"# {video_id}  lang={lang}  track={'auto-generated' if track == 'auto' else 'manual'}"
    ]
    lines += [f"[{ytlib.fmt_ts(s['start'])}] {s['text']}" for s in segs]
    return "\n".join(lines) + "\n"


def render_srt(segs: list[dict]) -> str:
    out = []
    for i, s in enumerate(segs, 1):
        start = s["start"]
        end = s["end"] if s["end"] else start + 2
        out.append(f"{i}\n{_srt_ts(start)} --> {_srt_ts(end)}\n{s['text']}\n")
    return "\n".join(out)


def _srt_ts(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def render_vtt(segs: list[dict]) -> str:
    out = ["WEBVTT", ""]
    for s in segs:
        start = s["start"]
        end = s["end"] if s["end"] else start + 2
        out.append(f"{_srt_ts(start).replace(',', '.')} --> {_srt_ts(end).replace(',', '.')}")
        out.append(s["text"])
        out.append("")
    return "\n".join(out)


def choose_track(info: dict, lang_pref: str | None, mode: str):
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}

    def pick(pool: dict):
        if not pool:
            return None
        if not lang_pref:
            return next(iter(pool))
        if lang_pref in pool:
            return lang_pref
        base = lang_pref.split("-")[0]
        for k in pool:
            if k.split("-")[0] == base:
                return k
        return None

    if mode == "manual":
        return "manual", pick(manual)
    if mode == "auto":
        return "auto", pick(auto)
    k = pick(manual)
    if k:
        return "manual", k
    k = pick(auto)
    if k:
        return "auto", k
    return mode, None


def list_languages(info: dict) -> str:
    manual = sorted((info.get("subtitles") or {}).keys())
    auto = sorted((info.get("automatic_captions") or {}).keys())
    lines = []
    lines.append("manual captions:     " + (", ".join(manual) if manual else "none"))
    lines.append("auto captions:       " + (", ".join(auto) if auto else "none"))
    return "\n".join(lines)


def fetch_info(video_id: str) -> dict:
    proc = ytlib.ytdlp(["-J", "--no-playlist", "--skip-download", ytlib.video_url(video_id)])
    if proc.returncode != 0:
        ytlib.die(f"cannot read video info: {proc.stderr.strip()[:400]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        ytlib.die("yt-dlp returned unparseable output")


def download_track(info: dict, video_id: str, lang: str, track: str,
                   workdir: Path) -> Path | None:
    args = [
        "--skip-download",
        f"--sub-langs={lang}",
        "--sub-format=json3",
        f"--output={workdir}/%(id)s.%(ext)s",
    ]
    if track == "auto":
        args.append("--write-auto-subs")
    else:
        args.append("--write-subs")
    args.append(ytlib.video_url(video_id))
    proc = ytlib.ytdlp(args)
    files = sorted(workdir.glob("*.json3")) + sorted(workdir.glob("*.vtt"))
    if files:
        return files[0]
    if proc.returncode != 0:
        ytlib.die(f"caption download failed: {proc.stderr.strip()[:400]}")
    return None


def get_transcript(video_id: str, lang: str | None = None, mode: str = "any",
                   collapse_repeats: bool = False) -> dict:
    """Fetch and parse captions for a video. Returns a dict with segments."""
    info = fetch_info(video_id)
    track, chosen = choose_track(info, lang, mode)
    if not chosen:
        return {
            "video_id": video_id,
            "url": ytlib.video_url(video_id),
            "language": None,
            "track": None,
            "segments": [],
            "error": "no caption track matched",
            "available": list_languages(info),
        }
    with tempfile.TemporaryDirectory(prefix="ytskill-") as tmp:
        path = download_track(info, video_id, chosen, track, Path(tmp))
        if not path:
            return {
                "video_id": video_id,
                "url": ytlib.video_url(video_id),
                "language": chosen,
                "track": track,
                "segments": [],
                "error": "caption file was not produced",
                "available": list_languages(info),
            }
        segs = load_segments(path)
    if collapse_repeats:
        segs = dedupe(segs)
    return {
        "video_id": video_id,
        "url": ytlib.video_url(video_id),
        "language": chosen,
        "track": track,
        "segments": segs,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract a YouTube transcript with timestamps.")
    ap.add_argument("input", nargs="?", help="URL or video id")
    ap.add_argument("--lang", help="caption language, e.g. en, en-US, es")
    ap.add_argument("--auto", action="store_true", help="require machine-generated captions")
    ap.add_argument("--manual", action="store_true", help="require human/official captions")
    ap.add_argument("--list-langs", action="store_true", help="list available caption tracks")
    ap.add_argument("--format", choices=["txt", "json", "srt", "vtt"], default="txt")
    ap.add_argument("-o", "--output", help="write to this file instead of stdout")
    ap.add_argument("--dedupe", action="store_true",
                    help="collapse repeated consecutive lines (auto captions)")
    ap.add_argument("--demo", action="store_true",
                    help="render the bundled sample transcript instead of fetching")
    args = ap.parse_args()

    if args.demo:
        fixture = Path(__file__).resolve().parent.parent / "examples" / "sample_transcript.json"
        data = ytlib.load_json(str(fixture))
        segs = data["segments"]
        lang = data["language"]
        track = data["track"]
        video_id = data.get("video_id", "demo")
        if args.dedupe:
            segs = dedupe(segs)
        text = _render(args, video_id, lang, track, segs)
        ytlib.write_out(text, args.output)
        return 0

    if not args.input:
        ap.error("a URL or video id is required (or use --demo)")

    parsed = ytlib.parse_input(args.input)
    if parsed["kind"] != "video":
        ytlib.die(f"expected a video, got {parsed['kind']}: {parsed['raw']!r}")
    video_id = parsed["id"]

    mode = "auto" if args.auto else "manual" if args.manual else "any"

    if args.list_langs:
        print(list_languages(fetch_info(video_id)))
        return 0

    data = get_transcript(video_id, args.lang, mode, collapse_repeats=args.dedupe)
    segs = data["segments"]
    lang = data["language"]
    track = data["track"]

    if data.get("error"):
        ytlib.info(data["error"])
        if data.get("available"):
            print(data["available"])
        return 3

    if not segs:
        ytlib.warn(f"track {lang} ({track}) contained no readable text")
        return 4

    ytlib.info(f"{len(segs)} lines from {lang} "
               f"({'auto-generated' if track == 'auto' else 'manual'})")
    text = _render(args, video_id, lang, track, segs)
    ytlib.write_out(text, args.output)
    return 0


def _render(args, video_id: str, lang: str, track: str, segs: list[dict]) -> str:
    if args.format == "json":
        return json.dumps({
            "video_id": video_id,
            "url": ytlib.video_url(video_id),
            "language": lang,
            "track": track,
            "segments": segs,
        }, indent=2, ensure_ascii=False) + "\n"
    if args.format == "srt":
        return render_srt(segs)
    if args.format == "vtt":
        return render_vtt(segs)
    return render_txt(video_id, lang, track, segs)


if __name__ == "__main__":
    sys.exit(main())
