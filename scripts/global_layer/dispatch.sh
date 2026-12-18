#!/usr/bin/env bash
# dispatch.sh — user-level (global) hook dispatcher for the operator's workspace.
#   Installed at ~/.claude/global_layer/dispatch.sh and registered in ~/.claude/settings.json for every
#   event the workspace's .claude/settings.json uses, so the workspace hooks run in EVERY session,
#   including cloud sessions that start in /home/user and attach the repo later.
# Usage: dispatch.sh <Event> [args]   (hook JSON on stdin)
# Directive: directives/infrastructure/global_layer.md
#
#   1. Off: GJ_GLOBAL_LAYER_OFF=1 or the file ~/.claude/global_layer/OFF -> exit 0.
#   2. CLAUDE_PROJECT_DIR (or, unset, $PWD) is a checkout OR inside one -> exit 0 (project hooks already run).
#   3. A checkout = git checkout (.git) + .claude/hooks/brain.sh + directives/infrastructure/brain.md, never '/',
#      never under .claude/worktrees/. Preference: $GJ_WORKSPACE; the checkout containing the session cwd (hook
#      JSON "cwd"); the recorded install path; $GJ_SEARCH_ROOT/deb-antigravity-claude-workspace; other
#      $GJ_SEARCH_ROOT/*/ checkouts (the one on main first); $GJ_SEARCH_ROOT itself.
#   4. Found  -> reinstall in the background only when that checkout's stamp is NEWER (version.sh --newer; never a
#               downgrade), then run its hooks via dispatch_run.py (outputs merged per the hook protocol).
#      Absent -> dispatch_run.py --unattached: attach instructions (SessionStart, first prompt), later prompts held
#               unless the prompt text asks to attach, Stop blocks once per session.
# Bash + python3 only, no network. Never fails closed on its own errors; without python3 it warns in plain text.
set +e
EVENT="${1:-}"
[ -n "$EVENT" ] || exit 0
[ "${GJ_GLOBAL_LAYER_OFF:-}" = "1" ] && exit 0
GL_HOME="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/global_layer"
[ -f "$GL_HOME/OFF" ] && exit 0

ROOT="${GJ_SEARCH_ROOT:-/home/user}"
REPO_NAME="deb-antigravity-claude-workspace"
SELF_DIR="${BASH_SOURCE[0]%/*}"

marked() { [ -e "$1/.git" ] && [ -f "$1/.claude/hooks/brain.sh" ] && [ -f "$1/directives/infrastructure/brain.md" ]; }
is_ws() {
  case "$1" in ""|/|*/.claude/worktrees/*) return 1 ;; esac
  marked "$1"
}
# prints the checkout that is $1 or one of its ancestors (worktrees included: they have their own project hooks)
containing() {
  local d="${1%/}"
  while [ -n "$d" ]; do
    marked "$d" && { printf '%s' "$d"; return 0; }
    d="${d%/*}"
  done
  return 1
}

# 2. session started AT the workspace root: Claude Code loads the project hooks itself (projectSettings come from the
#    session's start cwd only, CLI 2.1.337). A subdirectory start loads NO project hooks, so the dispatcher runs them.
_pd="${CLAUDE_PROJECT_DIR:-$PWD}"; _pd="${_pd%/}"
[ -n "$_pd" ] && [ "$(containing "$_pd")" = "$_pd" ] && exit 0

PY=""
for p in python3 python py; do
  if command -v "$p" >/dev/null 2>&1; then
    case "$(uname -s 2>/dev/null)" in
      MINGW*|MSYS*|CYGWIN*) "$p" -c "" >/dev/null 2>&1 || continue ;;  # skip the Windows Store stub
    esac
    PY="$p"; break
  fi
done
no_python() {
  echo "global_layer: python3 not found; workspace hooks NOT running ($1)" >&2
  case "$EVENT" in
    SessionStart|UserPromptSubmit) echo "WARNING: the workspace hook layer cannot run here: python3 is missing ($1). Brain lessons, the 170k handoff cap and the red-team gate are OFF in this session." ;;
  esac
  exit 0
}

INPUT="$(cat)"

# 3. locate
WS=""
pick() { [ -z "$WS" ] && is_ws "$1" && WS="$1"; }
pick "${GJ_WORKSPACE:-}"
if [ -z "$WS" ]; then
  SCWD="$(printf '%s' "$INPUT" | sed -n 's/.*"cwd"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)"
  [ -n "$SCWD" ] && pick "$(containing "$SCWD")"
fi
RECORDED=""
[ -f "$GL_HOME/workspace_path" ] && RECORDED="$(head -1 "$GL_HOME/workspace_path" 2>/dev/null | tr -d '\r')"
pick "$RECORDED"
pick "$ROOT/$REPO_NAME"
if [ -z "$WS" ]; then
  FIRST=""
  for c in "$ROOT"/*/; do
    c="${c%/}"
    is_ws "$c" || continue
    [ -n "$FIRST" ] || FIRST="$c"
    if [ "$(git -C "$c" symbolic-ref -q --short HEAD 2>/dev/null)" = "main" ]; then WS="$c"; break; fi
  done
  [ -n "$WS" ] || WS="$FIRST"
fi
pick "$ROOT"

if [ -n "$WS" ]; then
  # self-heal: hand over to the repo's installer only when this checkout's layer is NEWER than the installed one
  if [ -f "$WS/scripts/global_layer/install.sh" ] && [ -f "$WS/scripts/global_layer/version.sh" ]; then
    have="$(cat "$GL_HOME/VERSION" 2>/dev/null)"
    if bash "$WS/scripts/global_layer/version.sh" --newer "$WS" "$have" "$RECORDED"; then
      (GJ_WORKSPACE="$WS" bash "$WS/scripts/global_layer/install.sh" --quiet </dev/null >/dev/null 2>&1 &)
    fi
  fi
  RUNNER="$WS/scripts/global_layer/dispatch_run.py"
  [ -f "$RUNNER" ] || RUNNER="$SELF_DIR/dispatch_run.py"  # pre-layer checkout: the installed runner
  [ -f "$RUNNER" ] || RUNNER="$GL_HOME/dispatch_run.py"
  [ -f "$RUNNER" ] || { echo "global_layer: no dispatch_run.py for $WS" >&2; exit 0; }
  [ -n "$PY" ] || no_python "checkout $WS"
  printf '%s' "$INPUT" | "$PY" "$RUNNER" "$EVENT" "$WS"
  exit $?
fi

# ---- no workspace checkout anywhere ----
RUNNER="$SELF_DIR/dispatch_run.py"
[ -f "$RUNNER" ] || RUNNER="$GL_HOME/dispatch_run.py"
[ -n "$PY" ] && [ -f "$RUNNER" ] || no_python "workspace not attached either: add_repo dmazumdar186/$REPO_NAME"
printf '%s' "$INPUT" | "$PY" "$RUNNER" --unattached "$EVENT" "$ROOT"
exit 0
