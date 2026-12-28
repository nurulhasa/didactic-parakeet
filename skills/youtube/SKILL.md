---
name: youtube
description: Research, fact-check, download, analyze, and repurpose YouTube videos and Shorts. Use for any video URL or topic where the user asks about a video's content, wants to learn from it, turn it into text/notes/summary, grab a clip, check who said what, or compare a creator's claims with sources. Works with links, channels, search queries, subtitles, chapters, comments, and transcripts.
version: 1.0.0
author: didactic-parakeet
license: MIT
platforms: [claude, chatgpt, gemini, cursor, windsurf]
---

# YouTube Skill

A YouTube video is a document. Treat it that way: find it, read it, verify it, then reuse it. The job is never "watch the video" — it is extract the signal and hand the user a decision-ready artifact.

## When to use

- A YouTube/Shorts URL is pasted, or the user says "this video", "this channel", "a creator I saw".
- "Summarize / transcribe / take notes on / explain this video."
- "Is this true?", "check what they claimed", "who said that".
- "Pull the audio / subtitles / clip / thumbnail."
- "Find videos about X" or "what is the consensus on X right now."
- Turning video content into a script, thread, article, or study set.
- Batch work: many links from a playlist, a channel, or a list.

## Non-goals

- Re-uploading copyrighted video/audio as your own.
- Circumventing access controls on paid or private content.
- Automated commenting, liking, subscribing, or bulk channel operations.
- Autonomous publishing, financial actions, self-replication, or uncontrolled agent clones.

## Operating rules

1. **URL first.** Resolve the link to a video id, channel, or playlist before doing anything else. If the user gave a search query instead, say so and confirm scope (recent only? specific creator? any language?).
2. **Prefer the official API.** It is the stable, authorized path for metadata, captions, search, and comments. Fall back to `yt-dlp` when the API cannot do the job (some metadata fields, formats, subtitles on age-restricted uploads).
3. **Transcript is the spine.** Get captions before analysis. Auto-generated captions are labeled as such and carry lower confidence. If the video has no captions, say so plainly rather than paraphrasing from titles.
4. **Cite the video.** Every claim in your output that came from the video gets a `mm:ss` timestamp. This is what makes the output checkable, and it is the main reason the user asked you instead of reading comments.
5. **Separate observation from inference.** What was said, then what you think it means. Never merge the two into one paragraph.
6. **Do not over-download.** Metadata and captions come first. Download media only when the user asked for a file or a clip, and prefer the smallest format that satisfies the request.
7. **Rights check before reuse.** A summary with timestamps is fine. Republishing the transcript verbatim, or redistributing audio/video, is not. Say the difference out loud when it matters.
8. **Approval before side effects.** Draft research is allowed, but publishing, public export, media download, financial actions, or other external effects require explicit user approval. Never self-replicate or autonomously monetize.

## Workflow

### 1. Resolve

Normalize the input. Accept `watch`, `youtu.be`, `shorts`, `embed`, and `music.youtube` forms.

```bash
python skills/youtube/scripts/resolve.py "https://youtu.be/dQw4w9WgXcQ"   # -> id, title, channel, duration
```

Ask only if the input is ambiguous or if the user's intent changes what you fetch (e.g. "summarize" vs "fact-check" vs "download").

### 2. Fetch metadata

```bash
python skills/youtube/scripts/video_meta.py <VIDEO_ID>
```

Returns title, channel, published date, duration, view count, like count, comment count, tags, description, and availability flags. Read the description before analysis: sponsors, links, and corrections live there.

Use the API-backed path when a key is configured:

```bash
export YOUTUBE_API_KEY=...        # Google Cloud Console, YouTube Data API v3
python skills/youtube/scripts/video_meta.py <VIDEO_ID>
```

### 3. Pull the transcript

```bash
python skills/youtube/scripts/transcript.py <VIDEO_ID> --lang en -o out.json
python skills/youtube/scripts/transcript.py <VIDEO_ID> --json -o out.json
```

Inspect the result: language, whether it is `auto` (machine-generated) or manual, segment count, and whether the text is real dialogue or `[Music]` noise. If the transcript is thin, say the video appears to be music/visual-only and stop rather than inventing content.

### 4. Decide the artifact

Match the output to the ask, not to the tool:

| User wants | Artifact |
|---|---|
| What is this about | 5-bullet brief with timestamps |
| Learn it | Structured notes: claims, evidence, open questions |
| Verify it | Claim-by-claim table with verdicts and counter-sources |
| Quote it | Timestamped quotes + speaker, cleaned of filler |
| Reuse it | Outline, script, thread, or article draft (transformative) |
| Just the audio | `.m4a` / `.mp3` via `download.py` |
| A specific moment | `.mp4` clip via `clip.py` |

### 5. Verify before asserting

For anything factual — dates, numbers, names, quotes attributed to third parties — check a second source with `web_search` and cite it. Video creators are not sources; they are claims about sources. State confidence explicitly:

- **Confirmed** — primary or multiple independent sources agree.
- **Likely** — one credible source, not primary.
- **Unverified** — only the video asserts it.
- **Contradicted** — reliable source says otherwise.

If the user asked for facts and you cannot verify, deliver the gap, not a guess.

### 6. Deliver

Lead with the answer in the first two lines. Then the timestamped body. Then sources and limits. Skip the preamble about how you fetched things.

## Script reference

All scripts live in `skills/youtube/scripts/` and take `--help`.

| Script | Purpose |
|---|---|
| `resolve.py` | Normalize any YouTube URL or id into a canonical form. |
| `video_meta.py` | Metadata, description, tags, counters, availability. |
| `transcript.py` | Caption tracks with timestamps; txt/json/srt output. |
| `search.py` | Keyword search with filters (date, duration, quality, channel). |
| `channel.py` | Channel metadata and recent uploads. |
| `comments.py` | Comment threads for context and reception. |
| `download.py` | Audio or video download with format selection. |
| `clip.py` | Time-range clip from a downloaded file (needs ffmpeg). |
| `compare.py` | Side-by-side table of several videos on the same topic. |
| `summarize_factcheck.py` | Extractive timestamped summary plus an Unverified claim register. |
| `selftest.py` | Offline checks for parsing, rendering, and number extraction. |

Every script that touches the network accepts `--json` for machine-readable output and `--help` for options.

## Agent prompt and approval workflow

- `AGENT_PROMPT.md` is a ready-to-use system prompt with rules, safety boundaries,
  evidence labels, and the JSON output contract.
- `workflows/approval_based.md` describes the n8n/Make draft-review and release-
  approval workflow.
- `summarize_factcheck.py` is an offline-testable starting point. It extracts
  timestamped summary points and claims, but it does **not** independently verify
  them. An agent with web-search access must supply sources before changing a
  claim from `Unverified`.

## Quick recipes

**Summarize a video and register claims**
```bash
python skills/youtube/scripts/summarize_factcheck.py <ID> --json
# Or test without network:
python skills/youtube/scripts/summarize_factcheck.py --demo
```
The script produces an extractive summary and an Unverified claim register. Use
independent sources and the approval workflow before treating claims as verified.

**Fact-check a claim**
```bash
python skills/youtube/scripts/transcript.py <ID> -o /tmp/t.json
python skills/youtube/scripts/video_meta.py <ID>
```
Find the timestamped claim, then `web_search` the underlying fact. Report verdict + sources.

**Download audio only**
```bash
python skills/youtube/scripts/download.py <ID> --audio -o ./out
```

**Build a study guide**
Transcript -> claims and definitions -> flashcard-style Q/A -> a short list of things the video did not cover.

**Compare coverage**
```bash
python skills/youtube/scripts/compare.py <ID1> <ID2> <ID3> --topic "topic"
```

**Check the skill itself**
```bash
python skills/youtube/scripts/selftest.py
```
Runs offline checks, with no network and no key. Run it after any edit to the scripts.

## Failure handling

- **"Video unavailable"** — region block, age gate, private, or removed. Try the API metadata path; if that also fails, report it and move on. Do not try to bypass.
- **No captions** — state it. Offer audio download plus an external transcription option, not a fabricated summary.
- **Livestream /Premiere** — metadata only; transcript may exist only after it ends.
- **Rate limits** — back off and batch. Cache results in `out/` rather than refetching.
- **`yt-dlp` signature errors** — update it (`pip install -U yt-dlp`) before concluding anything about the video.
- **Ambiguous search results** — ask the user which video, or show the top 3 titles with channel and date and let them pick.

## Output style

- Timestamps as `mm:ss` (or `h:mm:ss`) linked to the video when the chat supports it.
- No filler sentences. No "I hope this helps."
- Tables for comparisons and claim checks. Bullets for notes. Prose only when the user asked for prose.
- Always close with what you could not determine.

## Rights note

Summarizing, quoting briefly with attribution, and analyzing are normal. Distributing full transcripts, re-uploading media, or downloading content you have no rights to is not. When the user's request crosses that line, do the legitimate version and say why.
