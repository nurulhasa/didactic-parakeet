# Approval-based YouTube agent workflow

This is a workflow design for **n8n**, **Make**, or a similar no-code tool. It is
intentionally a draft/review system, not an autonomous publishing or monetization
system.

## Trust boundaries

- The workflow may read a public YouTube video and its captions.
- It may prepare a summary and a claim register.
- It may perform read-only independent web research for fact-checking.
- A person must approve the draft and must separately approve any publication,
  public export, media download, or other external side effect.
- It must never self-replicate, clone itself, make financial transactions, or
  autonomously publish/post content.

## Flow

```mermaid
flowchart LR
    A[Manual or authenticated webhook] --> B[Validate YouTube URL]
    B --> C[Resolve video and read transcript]
    C --> D[Generate extractive summary and claim register]
    D --> E{Gate 1: draft approved?}
    E -- No / edit / reject --> F[Return draft; no side effects]
    E -- Yes --> G[Fact-check with independent sources]
    G --> H{Sufficient sources?}
    H -- No --> I[Return Unverified claims and limitations]
    H -- Yes --> J[Final review]
    I --> J
    J --> K{Gate 2: release approved?}
    K -- No --> L[Store draft only]
    K -- Yes --> M[User-approved export]
```

Gate 1 lets the user approve, edit, or reject the draft. Gate 2 is required before
anything leaves the workspace or is published. If the user only wants a draft, the
workflow stops after Gate 1.

## Stages

1. **Trigger:** manual run or an authenticated webhook. The input is a YouTube URL
   or video ID, not an arbitrary URL for the workflow to fetch.
2. **Validate and resolve:** accept watch, youtu.be, Shorts, embed, and live forms;
   reject non-YouTube inputs. Do not use the URL as a general SSRF target.
3. **Read:** resolve the video and retrieve captions. Record manual versus
   auto-generated captions. If captions are unavailable, stop with a clear error
   instead of inventing a summary.
4. **Draft:** run the local summarizer/claim register. The default summary is
   extractive and every claim starts as `Unverified`.
5. **Draft approval:** send the summary, timestamps, claims, and limitations to a
   human reviewer. Approval can include edits or rejection.
6. **Independent fact-check:** an agent with web-search access checks important
   claims against primary or independent sources. Add source titles/URLs and use
   `Confirmed`, `Likely`, `Unverified`, or `Contradicted` exactly as defined in
   `AGENT_PROMPT.md`. If no source is available, leave the claim Unverified.
7. **Release approval:** show the final result and the proposed destination/action.
   Only an explicit approval permits an export or publication.

## n8n node map

| Stage | Suggested node |
|---|---|
| Trigger | Manual Trigger, or an authenticated Webhook node |
| Validation | Code node for URL/ID parsing; no arbitrary URL fetch |
| Transcript/draft | Execute Command or HTTP Request to a trusted Python runner |
| Optional language model | AI Agent node only after the draft contract is defined |
| Draft review | Form, Slack, or email approval node |
| Branching | Switch node: approved / edited / rejected |
| Fact-check | Web-search or allowlisted HTTP source node |
| Release review | Second approval node with the proposed action |
| Output | Store draft, return JSON/Markdown, or run a user-approved export |
| Errors | Error branch that returns a limitation, never a fabricated result |

A no-code tool may not be able to execute Python directly. In that case, put the
script behind a small authenticated HTTP adapter or use a trusted Execute Command
integration. Do not expose arbitrary shell execution through a public webhook.

The local command is:

```bash
python3 skills/youtube/scripts/summarize_factcheck.py "$VIDEO_URL" --json
```

Pass the URL as an argument, not as an unquoted shell string. Keep API keys on the
trusted runner; never place them in workflow prompts or logs.

## Make scenario map

Use the equivalent sequence: **trigger → URL validation → transcript/draft module
→ draft approval → branching → independent web research → release approval →
output**. Make's router branches should be `approved`, `edited`, and `rejected`.
A rejected run must terminate without a publishing module.

## Data contract

The Python script returns the JSON shape documented in `AGENT_PROMPT.md`. The
workflow can add an envelope for tracking and review:

```json
{
  "run_id": "unique-idempotency-key",
  "draft": {
    "video": {},
    "transcript": {},
    "summary": {},
    "claims": [],
    "fact_check": {},
    "limitations": [],
    "approval_required": true,
    "next_step": "human_review"
  },
  "approval": {
    "status": "pending",
    "proposed_action": "publish_summary"
  }
}
```

Use the run ID for idempotency so a retry cannot create duplicate runs, clones, or
exports. Approval status must be stored with the run, not inferred from a webhook
response alone.

## Security and failure handling

- Authenticate webhooks and allowlist source domains where practical.
- Keep credentials server-side; redact them from logs and error messages.
- Rate-limit runs and never loop to create more agents or copies.
- Do not auto-publish, auto-comment, auto-like, auto-subscribe, or auto-download.
- Do not publish a full transcript or media without rights and explicit approval.
- On missing captions, network failure, or insufficient evidence, return the gap
  and request more input; never fill the gap with a guess.
