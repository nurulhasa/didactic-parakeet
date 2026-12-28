#!/usr/bin/env python3
"""Download audio or video from YouTube.

Usage:
  download.py <url-or-id> [--audio] [--video] [--quality 360|720|1080|best]
                         [--format m4a|mp3|opus|wav|mp4|webm]
                         [--subs] [--sub-lang en] [-o DIR] [--formats]

Defaults to the best progressive mp4. Audio-only avoids the video track when
you only need to listen; use --format to pick a container. Conversion between
audio formats requires ffmpeg and is skipped automatically when it is absent.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import ytlib


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def list_formats(video_id: str) -> int:
    proc = ytlib.ytdlp(["-F", ytlib.video_url(video_id)])
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        ytlib.warn(proc.stderr.strip()[:400])
        return proc.returncode
    return 0


def build_args(args, ffmpeg: bool) -> list[str]:
    out = ["--no-playlist", "--no-overwrites", "--continue",
           f"--output={args.out}/%(title)s.%(ext)s"]

    if args.audio:
        if args.format and ffmpeg:
            out += ["-x", f"--audio-format={args.format}"]
        else:
            ext = args.format or "m4a"
            out.append(f"-f=bestaudio[ext={ext}]/bestaudio")
    else:
        q = args.quality
        if q == "best":
            target = "bestvideo+bestaudio/best"
        else:
            target = f"bestvideo[height<={q}]+bestaudio/best[height<={q}]/best"
        out.append(f"-f={target}")
        if args.format in {"mp4", "webm", "mkv"}:
            out.append(f"--merge-output-format={args.format}")

    if args.subs:
        out += ["--write-subs", f"--sub-langs={args.sub_lang}", "--sub-format=vtt"]

    out.append(ytlib.video_url(args.video_id))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Download audio or video from YouTube.")
    ap.add_argument("input", help="URL or video id")
    ap.add_argument("--audio", action="store_true", help="audio only")
    ap.add_argument("--video", action="store_true", help="video (default)")
    ap.add_argument("--quality", default="best",
                    help="360, 720, 1080, 2160, or best")
    ap.add_argument("--format", choices=["m4a", "mp3", "opus", "wav", "flac",
                                         "mp4", "webm", "mkv"])
    ap.add_argument("--subs", action="store_true", help="also save captions as vtt")
    ap.add_argument("--sub-lang", default="en", help="caption language for --subs")
    ap.add_argument("-o", "--out", default=".", help="output directory")
    ap.add_argument("--formats", action="store_true", help="list available formats and exit")
    args = ap.parse_args()

    if args.audio and args.video:
        ap.error("pick either --audio or --video, not both")
    if args.audio:
        if args.format in {"mp4", "webm", "mkv"}:
            ap.error("--audio needs an audio container: m4a, mp3, opus, wav, flac")
    else:
        if args.format in {"m4a", "mp3", "opus", "wav", "flac"}:
            ap.error("--video needs a video container: mp4, webm, mkv")

    parsed = ytlib.parse_input(args.input)
    if parsed["kind"] != "video":
        ytlib.die(f"expected a video, got {parsed['kind']}: {parsed['raw']!r}")
    args.video_id = parsed["id"]

    if args.formats:
        return list_formats(args.video_id)

    outdir = Path(args.out).expanduser()
    outdir.mkdir(parents=True, exist_ok=True)

    ffmpeg = has_ffmpeg()
    if args.audio and args.format and not ffmpeg:
        ytlib.warn("ffmpeg not found; downloading the original audio track instead of converting")

    ytlib.info(f"downloading {args.video_id} to {outdir}")
    proc = ytlib.ytdlp(build_args(args, ffmpeg), timeout=1800)
    if proc.returncode != 0:
        ytlib.die(f"download failed: {proc.stderr.strip()[:600]}")
    sys.stdout.write(proc.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
