#!/usr/bin/env bash
# UserPromptSubmit: inject the GreenJobs standing orders whenever the prompt is about GreenJobs.
# Deterministic, offline, fails open (exit 0 always).
DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
F="$DIR/.claude/greenjobs/STANDING.md"
[ -f "$F" ] || exit 0
input="$(cat)"
if printf '%s' "$input" | grep -qiE 'green ?jobs|keith|diana|rashieda|gaia|strategies|greenjobs\.(ie|co\.uk)'; then
  cat "$F"
fi
exit 0
