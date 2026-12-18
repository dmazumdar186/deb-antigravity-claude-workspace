#!/usr/bin/env bash
# pushback.sh — user-level UserPromptSubmit hook: one-line quantified-pushback reminder on every prompt.
#   Registered directly in ~/.claude/settings.json (not via the dispatcher), so it fires in every session, repo or not.
#   Plain stdout on exit 0 = added context. Kept to one line: it is re-sent on every model call.
# Directive: directives/infrastructure/pushback_protocol.md
cat >/dev/null 2>&1
[ "${GJ_GLOBAL_LAYER_OFF:-}" = "1" ] && exit 0
echo "[pushback] Assume the current idea/plan/code is total bullshit; a top-field expert room attacks it, solution-first; every objection quantified (cost, time, risk %, tokens, counts), no adjectives. Protocol: directives/infrastructure/pushback_protocol.md"
exit 0
