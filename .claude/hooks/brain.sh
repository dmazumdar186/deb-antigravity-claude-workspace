#!/bin/bash
# brain.sh — workspace brain hooks (directives/infrastructure/brain.md).
#   $1 = start  (SessionStart: core lessons + upkeep flag)
#   $1 = prompt (UserPromptSubmit: lessons matching this prompt; correction reminder)
#   $1 = stop   (Stop: block once if a miss was admitted but not recorded)
#   $1 = agent  (PreToolUse Agent: append Jev-picked lessons to the sub-agent brief via updatedInput)
#   $1 = report (PostToolUse Agent: lessons vs the returned report; hand-back turns go through `prompt`)
# One Jev call per prompt/brief/report at most (daily cap; keywords offline). Fails open: always exit 0.
set +e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "" >/dev/null 2>&1; then
    "$c" "$DIR/execution/infrastructure/brain.py" "hook-${1:-prompt}" 2>/dev/null
    exit 0
  fi
done
exit 0
