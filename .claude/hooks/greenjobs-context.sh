#!/usr/bin/env bash
# UserPromptSubmit: inject the GreenJobs standing orders whenever the prompt is about GreenJobs.
# Deterministic, offline, fails open (exit 0 always).
DIR="${CLAUDE_PROJECT_DIR:-$(pwd)}"
F="$DIR/.claude/greenjobs/STANDING.md"
[ -f "$F" ] || exit 0
input="$(cat)"
# Operator work hours (6 Dec 2026; start moved to 09:00 on 10 Dec 2026): work 09:00-21:00 Europe/Paris (CET/CEST) only, on every prompt.
H=$(TZ=Europe/Paris date +%H 2>/dev/null); H=${H#0}
if [ -n "$H" ] && { [ "$H" -ge 21 ] || [ "$H" -lt 9 ]; }; then
  echo "OFF HOURS ($(TZ=Europe/Paris date '+%a %H:%M %Z')): operator rule 6 Dec 2026 (start 09:00 since 10 Dec): stop work at 21:00 CET, resume 09:00 CET. Do NOT start or continue work, spawn sessions or schedule runs before 09:00 CET UNLESS (a) a showstopper bug (production down, data loss, security breach, client blocked) or (b) the operator's own message gives a specific instruction to work now. Otherwise: commit/push what is done, write the handoff, and stop."
fi
if printf '%s' "$input" | grep -qiE 'green ?jobs|keith|diana|rashieda|gaia|strategies|greenjobs\.(ie|co\.uk)'; then
  cat "$F"
fi
exit 0
