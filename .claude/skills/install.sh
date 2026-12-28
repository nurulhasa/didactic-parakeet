#!/usr/bin/env bash
# Install the youtube skill for Claude Code, Codex, and other agent CLIs.
#
#   bash .claude/skills/install.sh            # install into this repo's .claude/skills
#   bash .claude/skills/install.sh --global   # install into ~/.claude/skills and ~/.codex/skills
#   bash .claude/skills/install.sh --uninstall
#
# The skill is symlinked, not copied, so edits in skills/youtube apply everywhere.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SKILL_SRC="${REPO_ROOT}/skills/youtube"
NAME="youtube"

if [[ ! -f "${SKILL_SRC}/SKILL.md" ]]; then
  echo "error: cannot find ${SKILL_SRC}/SKILL.md" >&2
  exit 1
fi

GLOBAL=0
UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --global) GLOBAL=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "error: unknown option $arg" >&2; exit 1 ;;
  esac
done

if [[ "$GLOBAL" -eq 1 ]]; then
  TARGETS=("${HOME}/.claude/skills" "${HOME}/.codex/skills" "${HOME}/.agents/skills")
else
  TARGETS=("${REPO_ROOT}/.claude/skills")
fi

for base in "${TARGETS[@]}"; do
  link="${base}/${NAME}"
  if [[ "$UNINSTALL" -eq 1 ]]; then
    if [[ -L "$link" ]]; then
      rm -f "$link"
      echo "removed $link"
    fi
    continue
  fi
  mkdir -p "$base"
  if [[ -e "$link" && ! -L "$link" ]]; then
    echo "error: $link exists and is not a symlink; move it aside first" >&2
    exit 1
  fi
  ln -sfn "$SKILL_SRC" "$link"
  echo "linked $link -> $SKILL_SRC"
done

if [[ "$UNINSTALL" -eq 0 ]]; then
  cat <<'EOF'

Installed. Verify with:
  python3 skills/youtube/scripts/resolve.py "https://youtu.be/dQw4w9WgXcQ"
  python3 skills/youtube/scripts/transcript.py --demo

Optional, for the API-backed paths (search, comments, stable counters):
  export YOUTUBE_API_KEY=...        # Google Cloud Console -> YouTube Data API v3

Optional, for downloads and clips:
  pip install yt-dlp
  sudo apt install ffmpeg
EOF
fi
