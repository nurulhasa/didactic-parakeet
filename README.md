# didactic-parakeet

A YouTube skill for agentic AI assistants: find a video, read it, verify it, reuse it.

## What it does

`skills/youtube/` is a self-contained skill with a `SKILL.md` playbook and a set of
standard-library Python scripts. Point an agent at any YouTube link and it can:

- normalize URLs and resolve videos, channels, and playlists
- pull metadata, captions, comments, and recent uploads
- summarize, take notes, fact-check, and extract timestamped quotes
- download audio/video and cut clips
- compare several videos on the same topic

## Install

```bash
bash .claude/skills/install.sh            # this repo
bash .claude/skills/install.sh --global   # ~/.claude/skills + ~/.codex/skills
```

## Requirements

| Need | Required by |
|---|---|
| Python 3.10+ | everything |
| `yt-dlp` (`pip install yt-dlp`) | metadata fallback, captions, search, downloads |
| `ffmpeg` | audio conversion and `clip.py` |
| `YOUTUBE_API_KEY` (optional) | search, comments, stable counters, caption language lists |

Without an API key the skill still works; it routes through `yt-dlp` and says so.

## Usage

```bash
python3 skills/youtube/scripts/resolve.py "https://youtu.be/dQw4w9WgXcQ"
python3 skills/youtube/scripts/video_meta.py dQw4w9WgXcQ
python3 skills/youtube/scripts/transcript.py dQw4w9WgXcQ -o notes.txt
python3 skills/youtube/scripts/summarize_factcheck.py dQw4w9WgXcQ --json
python3 skills/youtube/scripts/search.py "vocal learning parrots" --order date
python3 skills/youtube/scripts/compare.py <ID1> <ID2> --topic "parrot cognition"
```

Every script supports `--help` and `--json`.

`summarize_factcheck.py` creates an extractive summary and a claim register. It
marks claims `Unverified` until an agent checks independent sources; see
`AGENT_PROMPT.md` and `workflows/approval_based.md` for the safety and approval
workflow.

Offline smoke test (no network, no API key):

```bash
python3 skills/youtube/scripts/selftest.py
python3 skills/youtube/scripts/transcript.py --demo
python3 skills/youtube/scripts/summarize_factcheck.py --demo
python3 skills/youtube/scripts/compare.py --demo --topic "parrot vocal learning"
```

## Layout

```
skills/youtube/
  SKILL.md          playbook, workflow, failure handling
  AGENT_PROMPT.md   system prompt, safety rules, and JSON output contract
  workflows/        approval-based n8n/Make architecture
  scripts/          ytlib.py + one script per operation
  examples/         sample transcripts for offline testing
.claude/skills/     installer
```

## Rights

Summarizing, quoting briefly with attribution, and analyzing are normal research.
Republishing a full transcript or re-uploading media is not. The skill says so when
a request crosses the line and offers the legitimate version instead.
