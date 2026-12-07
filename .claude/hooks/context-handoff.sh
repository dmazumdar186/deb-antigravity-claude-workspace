#!/bin/bash
# context-handoff.sh — UserPromptSubmit: tell Claude to hand off to a fresh context
# $1 = check (UserPromptSubmit) | stop (Stop: blocks the turn end until the handoff is done)
# once context passes HANDOFF_TOKENS (default 160000; auto-compact window 200000).
# directives/infrastructure/context_handoff.md. Offline, fails open: always exit 0.
set +e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
for c in python3 python py; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "" >/dev/null 2>&1; then
    "$c" "$DIR/execution/infrastructure/context_handoff.py" "${1:-check}" 2>/dev/null
    exit 0
  fi
done
exit 0
