#!/usr/bin/env python3
"""Cut a time range out of a local media file.

Usage:
  clip.py FILE --start 1:12 --end 1:45 -o clip.mp4 [--copy] [--audio]

Times accept seconds (75), mm:ss (1:15), or h:mm:ss. Without --start/--end the
whole file is passed through. Re-encoding (default) is frame-accurate; --copy is
faster but snaps to the nearest keyframe.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import ytlib


def parse_time(value: str | None) -> float | None:
    if value is None:
        return None
    v = value.strip()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        pass
    parts = v.split(":")
    if not 1 <= len(parts) <= 3:
        ytlib.die(f"bad time {value!r}; use 75, 1:15, or 1:01:15")
    nums = [float(p) for p in parts]
    if any(p < 0 for p in nums):
        ytlib.die(f"negative time {value!r}")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def fmt(sec: float) -> str:
    if sec is None:
        return "0"
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Cut a time range from a media file.")
    ap.add_argument("file", help="input media file")
    ap.add_argument("--start", help="start time: 75, 1:15, or 1:01:15")
    ap.add_argument("--end", help="end time (exclusive of nothing; inclusive range)")
    ap.add_argument("-o", "--output", required=True, help="output file")
    ap.add_argument("--copy", action="store_true",
                    help="stream copy (fast, keyframe-aligned, not frame-accurate)")
    ap.add_argument("--audio", action="store_true", help="audio only output")
    args = ap.parse_args()

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        ytlib.die("ffmpeg is required for clip.py. Install it with: sudo apt install ffmpeg")

    src = Path(args.file).expanduser()
    if not src.is_file():
        ytlib.die(f"no such file: {src}")

    start = parse_time(args.start)
    end = parse_time(args.end)
    if start is not None and end is not None and end <= start:
        ytlib.die(f"--end ({end}) must be after --start ({start})")

    dst = Path(args.output).expanduser()
    dst.parent.mkdir(parents=True, exist_ok=True)

    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if start is not None:
        cmd += ["-ss", fmt(start)]
    cmd += ["-i", str(src)]
    if end is not None:
        cmd += ["-to", fmt(end)]

    if args.copy:
        cmd += ["-c", "copy"]
        ytlib.warn("--copy may include extra frames at the start (keyframe alignment)")
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    if args.audio:
        cmd += ["-vn"]

    cmd.append(str(dst))

    ytlib.info(f"cutting {src.name} [{fmt(start or 0)} -> {fmt(end)}] -> {dst}")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        ytlib.die(f"ffmpeg failed: {proc.stderr.strip()[:600]}")
    print(dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
