#!/usr/bin/env python3
"""Compare several videos on the same topic.

Usage:
  compare.py <ref1> <ref2> [ref3 ...] [--topic TOPIC] [--points 5] [--json] [--demo]

Pulls metadata and transcripts for each video, then reports where the framing,
numbers, and emphasis agree or diverge. Every row is traceable to a timestamp.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import transcript
import video_meta
import ytlib

DIGIT_NUM_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*"
    r"(%|percent|seconds?|minutes?|hours?|days?|years?|decades?|"
    r"studies|species|capacities|trials?|experiments?|subjects?|birds?|tests?|times?)?",
    re.I,
)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
STOP = {
    "about", "there", "which", "would", "could", "should", "their", "these",
    "those", "where", "while", "their", "because", "really", "actually",
    "something", "everything", "anything", "nothing", "people", "thing",
    "things", "that", "this", "with", "from", "have", "been", "were",
}

TENS_WORDS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
              "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
ONES_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
              "six": 6, "seven": 7, "eight": 8, "nine": 9}
FRACTIONS = {"third": 1 / 3, "half": 0.5, "quarter": 0.25}
NUM_WORD = "|".join(list(TENS_WORDS) + list(ONES_WORDS))
WORD_NUM_RE = re.compile(rf"\b({NUM_WORD})(?:[\s-]+({NUM_WORD}))?\b", re.I)
FRACTION_RE = re.compile(r"\b(?:a|one)\s+(third|half|quarter)\b", re.I)

UNIT_MAP = {
    "percent": "percent", "%": "percent",
    "second": "seconds", "seconds": "seconds",
    "minute": "minutes", "minutes": "minutes",
    "hour": "hours", "hours": "hours",
    "day": "days", "days": "days",
    "year": "years", "years": "years",
    "decade": "decades", "decades": "decades",
    "study": "studies", "studies": "studies",
    "species": "species",
    "capacity": "capacities", "capacities": "capacities",
    "trial": "trials", "trials": "trials",
    "experiment": "experiments", "experiments": "experiments",
    "subject": "subjects", "subjects": "subjects",
    "bird": "birds", "birds": "birds",
    "test": "tests", "tests": "tests",
    "time": "times", "times": "times",
}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(text or "") if s.strip()]


def norm_unit(unit: str) -> str:
    if not unit:
        return ""
    return UNIT_MAP.get(unit.lower(), "")


def _first_unit(tail: str) -> str:
    for tok in re.findall(r"[A-Za-z%]+", tail)[:3]:
        if norm_unit(tok):
            return norm_unit(tok)
    return ""


def extract_numbers(text: str) -> list[tuple[float, str, str]]:
    """Return (value, canonical_unit, raw_match) for every number in a sentence.

    Handles digits ("41 studies", "92%") and spelled-out quantities
    ("forty one studies", "ninety two percent", "a third").
    """
    found: list[tuple[float, str, str]] = []
    for m in DIGIT_NUM_RE.finditer(text):
        try:
            value = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        found.append((value, norm_unit(m.group(2) or ""), m.group(0).strip()))

    for m in WORD_NUM_RE.finditer(text):
        w1 = m.group(1).lower()
        w2 = (m.group(2) or "").lower()
        if w1 in TENS_WORDS:
            value = TENS_WORDS[w1] + (ONES_WORDS.get(w2, 0) if w2 else 0)
            unit = _first_unit(text[m.end():])
        elif w1 in ONES_WORDS:
            value = TENS_WORDS[w2] + ONES_WORDS[w1] if w2 in TENS_WORDS else ONES_WORDS[w1]
            unit = _first_unit(text[m.end():])
            if not unit:
                continue  # "one skill", "two visitors" are not quantities
        else:
            continue
        found.append((float(value), unit, m.group(0)))

    for m in FRACTION_RE.finditer(text):
        found.append((FRACTIONS[m.group(1).lower()], "", m.group(0)))
    return found


def claim_key(value: float, unit: str) -> str:
    return f"{value:g}|{unit}"


def numeric_claims(segs: list[dict], limit: int = 12) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for seg in segs:
        for sent in sentences(seg.get("text", "")):
            for value, unit, raw in extract_numbers(sent):
                key = claim_key(value, unit)
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    "value": value,
                    "unit": unit,
                    "raw": raw,
                    "sentence": sent,
                    "at": seg.get("start"),
                })
                if len(out) >= limit:
                    return out
    return out


def key_points(segs: list[dict], n: int) -> list[dict]:
    if not segs:
        return []
    if len(segs) <= n:
        idxs = list(range(len(segs)))
    else:
        step = len(segs) / n
        idxs = sorted({int(i * step) for i in range(n)})
    return [{"at": segs[i].get("start"), "text": segs[i].get("text")} for i in idxs]


def top_terms(segs: list[dict], n: int = 12) -> list[str]:
    counts: Counter = Counter()
    for seg in segs:
        for w in re.findall(r"[a-z]{4,}", (seg.get("text") or "").lower()):
            if w in STOP:
                continue
            counts[w] += 1
    return [w for w, _ in counts.most_common(n)]


def load_demo() -> list[dict]:
    examples = Path(__file__).resolve().parent.parent / "examples"
    out = []
    for name, vid, title in (
        ("sample_transcript.json", "demo-parakeet",
         "What a grey parrot actually does [demo]"),
        ("sample_transcript_b.json", "demo-parakeet-b",
         "Does the ninety-two percent claim hold up [demo]"),
    ):
        data = ytlib.load_json(str(examples / name))
        out.append({
            "id": vid,
            "url": data["url"],
            "title": title,
            "channel": "Demo Channel",
            "published": "2024-01-01",
            "duration": data["segments"][-1]["end"],
            "views": 0,
            "track": data["track"],
            "language": data["language"],
            "segments": data["segments"],
        })
    return out


def load_real(refs: list[str]) -> list[dict]:
    out = []
    for ref in refs:
        parsed = ytlib.parse_input(ref)
        if parsed["kind"] != "video":
            ytlib.die(f"expected a video, got {parsed['kind']}: {ref!r}")
        vid = parsed["id"]
        meta = video_meta.get_meta(vid)
        tr = transcript.get_transcript(vid)
        meta["track"] = tr.get("track")
        meta["segments"] = tr.get("segments") or []
        if tr.get("error"):
            ytlib.warn(f"{vid}: {tr['error']}")
        out.append(meta)
    return out


def render(videos: list[dict], topic: str, points: int) -> str:
    labels = [chr(ord("A") + i) for i in range(len(videos))]
    lines: list[str] = []
    lines.append(f"# Video comparison — {topic or ' / '.join(v['id'] for v in videos)}")
    lines.append("")

    lines.append("## At a glance")
    lines.append("| | " + " | ".join(labels) + " |")
    lines.append("|---|" + "---|" * len(videos))
    rows = [
        ("title", lambda v: v.get("title")),
        ("channel", lambda v: v.get("channel")),
        ("published", lambda v: v.get("published")),
        ("duration", lambda v: v.get("duration_human") or ytlib.fmt_ts(v.get("duration"))),
        ("views", lambda v: ytlib.human_count(v.get("views")) if v.get("views") else "n/a"),
        ("captions", lambda v: f"{v.get('track') or 'none'}"
                              f"{' (' + v.get('language') + ')' if v.get('language') else ''}"),
        ("lines", lambda v: len(v.get("segments") or [])),
    ]
    for label, fn in rows:
        lines.append(f"| {label} | " + " | ".join(str(fn(v) or "") for v in videos) + " |")
    lines.append("")

    lines.append("## Opening claim")
    for lab, v in zip(labels, videos):
        segs = v.get("segments") or []
        first = segs[0]["text"] if segs else "(no transcript)"
        at = f" `@{ytlib.fmt_ts(segs[0]['start'])}`" if segs else ""
        lines.append(f"- **{lab}**{at} {first}")
    lines.append("")

    lines.append(f"## Key points ({points} sampled each)")
    for lab, v in zip(labels, videos):
        segs = v.get("segments") or []
        if not segs:
            lines.append(f"- **{lab}** — no transcript")
            continue
        for kp in key_points(segs, points):
            lines.append(f"- **{lab}** `@{ytlib.fmt_ts(kp['at'])}` {kp['text']}")
    lines.append("")

    claims = {lab: numeric_claims(v.get("segments") or []) for lab, v in zip(labels, videos)}
    all_nums: dict[str, set] = {}
    for lab, cl in claims.items():
        for c in cl:
            all_nums.setdefault(claim_key(c["value"], c["unit"]), set()).add(lab)
    lines.append("## Numbers cited")
    if all_nums:
        lines.append("| number | unit | cited by |")
        lines.append("|---|---|---|")
        for key in sorted(all_nums, key=lambda k: float(k.split("|")[0])):
            val, unit = key.split("|", 1)
            lines.append(f"| {float(val):.4g} | {unit or '—'} | "
                         f"{', '.join(sorted(all_nums[key]))} |")
    else:
        lines.append("No numeric claims found in either transcript.")
    lines.append("")

    lines.append("### Number context")
    for lab in labels:
        if not claims[lab]:
            lines.append(f"- **{lab}** — none")
            continue
        shown: set = set()
        for c in claims[lab]:
            k = (c["at"], c["sentence"])
            if k in shown:
                continue
            shown.add(k)
            lines.append(f"- **{lab}** `@{ytlib.fmt_ts(c['at'])}` {c['sentence']}")
    lines.append("")

    terms = {lab: set(top_terms(v.get("segments") or [])) for lab, v in zip(labels, videos)}
    if len(videos) == 2:
        a, b = labels
        shared = terms[a] & terms[b]
        only_a = terms[a] - terms[b]
        only_b = terms[b] - terms[a]
        lines.append("## Vocabulary")
        lines.append(f"- shared: {', '.join(sorted(shared)) or '—'}")
        lines.append(f"- only **{a}**: {', '.join(sorted(only_a)) or '—'}")
        lines.append(f"- only **{b}**: {', '.join(sorted(only_b)) or '—'}")
        lines.append("")

    lines.append("## Limits of this comparison")
    lines.append("- Captions are not the whole video: on-screen text, tone, and B-roll are absent.")
    lines.append("- A shared number is not shared agreement; check the sentence it appears in.")
    lines.append("- Auto-generated captions carry transcription errors. Treat exact figures cautiously.")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Compare YouTube videos on the same topic.")
    ap.add_argument("refs", nargs="*", help="two or more video URLs or ids")
    ap.add_argument("--topic", help="what the videos are being compared on")
    ap.add_argument("--points", type=int, default=5, help="key points sampled per video")
    ap.add_argument("--json", action="store_true", help="emit structured comparison as JSON")
    ap.add_argument("--demo", action="store_true", help="compare the bundled sample transcripts")
    args = ap.parse_args()

    if args.demo:
        videos = load_demo()
    else:
        if len(args.refs) < 2:
            ap.error("need at least two videos (or use --demo)")
        videos = load_real(args.refs)

    if args.json:
        payload = []
        for v in videos:
            payload.append({
                "id": v.get("id"),
                "url": v.get("url"),
                "title": v.get("title"),
                "channel": v.get("channel"),
                "published": v.get("published"),
                "duration": v.get("duration"),
                "views": v.get("views"),
                "track": v.get("track"),
                "language": v.get("language"),
                "key_points": key_points(v.get("segments") or [], args.points),
                "numeric_claims": numeric_claims(v.get("segments") or []),
                "top_terms": top_terms(v.get("segments") or []),
            })
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print(render(videos, args.topic, args.points), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
