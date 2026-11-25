#!/usr/bin/env bash
# Stop hook: shadow evals on this turn's changes (directives/infrastructure/shadow_eval.md).
# Blocks the stop once per finding set on a confident NO; otherwise silent. Never fails the session.
set +e
PY="$(command -v python3 || command -v py || command -v python)"
[ -z "$PY" ] && exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
"$PY" execution/infrastructure/shadow_eval.py hook
exit 0
