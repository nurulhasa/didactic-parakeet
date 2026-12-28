#!/usr/bin/env python3
"""Offline self-test for the youtube skill. No network, no API key.

Usage:
  python3 skills/youtube/scripts/selftest.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))

import compare  # noqa: E402
import ytlib  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}{(' — ' + detail) if detail else ''}")


def expect(name: str, raw: str, kind: str, ident: str | None = None) -> None:
    got = ytlib.parse_input(raw)
    ok = got["kind"] == kind and (ident is None or got.get("id") == ident)
    check(name, ok, f"got {got['kind']} {got.get('id') or got.get('list_id') or got.get('handle')}")


def run(args: list[str]) -> str:
    proc = subprocess.run([sys.executable, str(HERE / args[0]), *args[1:]],
                          capture_output=True, text=True)
    return proc.stdout + proc.stderr


def main() -> int:
    print("URL resolution")
    expect("watch url", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("short url", "https://youtu.be/dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("shorts url", "https://www.youtube.com/shorts/abcdefghijk", "video", "abcdefghijk")
    expect("embed url", "https://www.youtube.com/embed/dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("live url", "https://www.youtube.com/live/dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("music url", "https://music.youtube.com/watch?v=dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("bare id", "dQw4w9WgXcQ", "video", "dQw4w9WgXcQ")
    expect("playlist url",
           "https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf",
           "playlist", )
    expect("handle url", "https://www.youtube.com/@TheVulkanHub", "channel")
    expect("channel id url", "https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw",
           "channel", "UC_x5XG1OV2P6uZZ5FSM9Ttw")
    expect("non-youtube", "https://vimeo.com/12345", "unknown")
    check("timestamps format", ytlib.fmt_ts(65) == "1:05" and ytlib.fmt_ts(3725) == "1:02:05",
          ytlib.fmt_ts(3725))

    print("\nTranscript rendering")
    txt = run(["transcript.py", "--demo"])
    check("txt has header", txt.startswith("# demo-parakeet"))
    check("txt has timestamps", "[0:00]" in txt and "[1:02]" in txt)
    srt = run(["transcript.py", "--demo", "--format", "srt"])
    check("srt is cued", srt.startswith("1\n00:00:00,000 --> "))
    vtt = run(["transcript.py", "--demo", "--format", "vtt"])
    check("vtt header", vtt.startswith("WEBVTT"))
    js = json.loads(run(["transcript.py", "--demo", "--format", "json"]))
    check("json segments", len(js["segments"]) == 10, str(len(js["segments"])))

    print("\nNumber extraction")
    vals = {(v, u) for v, u, _ in compare.extract_numbers("Alex scored ninety two percent.")}
    check("spelled-out with unit", (92.0, "percent") in vals, str(vals))
    vals = {(v, u) for v, u, _ in compare.extract_numbers("It splits into at least three separate capacities.")}
    check("ones with nearby unit", (3.0, "capacities") in vals, str(vals))
    vals = {(v, u) for v, u, _ in compare.extract_numbers("It splits into three directions.")}
    check("no unit means no claim", not vals, str(vals))
    vals = {(v, u) for v, u, _ in compare.extract_numbers("2019 meta analysis of 41 studies across 6 species")}
    check("digits with units", (41.0, "studies") in vals and (6.0, "species") in vals, str(vals))
    vals = {(v, u) for v, u, _ in compare.extract_numbers("effect sizes shrink by roughly a third")}
    check("fractions", any(abs(v - 1 / 3) < 1e-9 for v, _ in vals), str(vals))

    print("\nComparison")
    out = run(["compare.py", "--demo", "--topic", "parrot vocal learning"])
    check("titles rendered", "What a grey parrot actually does [demo]" in out)
    check("shared number shown", "| 2 | seconds | A, B |" in out)
    check("divergent capacity count",
          "| 3 | capacities | A |" in out and "| 4 | capacities | B |" in out)
    check("divergent percent",
          "| 80 | percent | A |" in out and "| 92 | percent | B |" in out)
    check("limits section", "Limits of this comparison" in out)

    print("\nSummary and claim register")
    payload = json.loads(run(["summarize_factcheck.py", "--demo", "--json"]))
    check("extractive summary", len(payload["summary"]["key_points"]) == 5)
    check("claim register", len(payload["claims"]) >= 3)
    check("unverified by default",
          all(claim["verdict"] == "Unverified" for claim in payload["claims"]))
    check("approval required", payload["approval_required"] is True)

    print("\nClip time parsing")
    import clip  # noqa: PLC0415
    check("seconds", clip.parse_time("75") == 75.0)
    check("mm:ss", clip.parse_time("1:15") == 75.0)
    check("h:mm:ss", clip.parse_time("1:01:15") == 3675.0)

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
