#!/usr/bin/env bash
# dispatch.sh — user-level (global) hook dispatcher for the operator's workspace.
#   Installed at ~/.claude/global_layer/dispatch.sh and registered in ~/.claude/settings.json for every
#   event the workspace's .claude/settings.json uses, so the workspace hooks run in EVERY session,
#   including cloud sessions that start in /home/user and attach the repo later.
# Usage: dispatch.sh <Event> [args]   (hook JSON on stdin)
# Directive: directives/infrastructure/global_layer.md
#
#   1. GJ_GLOBAL_LAYER_OFF=1           -> exit 0 (kill switch).
#   2. CLAUDE_PROJECT_DIR is a checkout -> exit 0 (project hooks already run: no double firing).
#   3. Locate a checkout (marker .claude/hooks/brain.sh + directives/infrastructure/brain.md):
#      $GJ_WORKSPACE, $GJ_SEARCH_ROOT (default /home/user)/deb-antigravity-claude-workspace,
#      $GJ_SEARCH_ROOT/*/, $GJ_SEARCH_ROOT, then the path recorded at install time.
#   4. Found  -> refresh the install in the background if the repo version changed, then run the
#               repo's hooks for <Event> via dispatch_run.py (outputs merged per the hook protocol).
#      Absent -> SessionStart / first UserPromptSubmit: loud "attach the workspace first" context;
#               later prompts are blocked unless they ask to attach; Stop blocks once per turn.
# Bash + python3 only, no network. Never fails closed on its own errors.
set +e
EVENT="${1:-}"
[ -n "$EVENT" ] || exit 0
[ "${GJ_GLOBAL_LAYER_OFF:-}" = "1" ] && exit 0

GL_HOME="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/global_layer"
ROOT="${GJ_SEARCH_ROOT:-/home/user}"
REPO_NAME="deb-antigravity-claude-workspace"

is_ws() { [ -n "$1" ] && [ -f "$1/.claude/hooks/brain.sh" ] && [ -f "$1/directives/infrastructure/brain.md" ]; }

# 2. inside the workspace already: Claude Code runs the project hooks itself
is_ws "${CLAUDE_PROJECT_DIR:-}" && exit 0

# 3. locate
WS=""
for c in "${GJ_WORKSPACE:-}" "$ROOT/$REPO_NAME"; do
  if is_ws "$c"; then WS="$c"; break; fi
done
if [ -z "$WS" ]; then
  for c in "$ROOT"/*/ "$ROOT"; do
    c="${c%/}"
    if is_ws "$c"; then WS="$c"; break; fi
  done
fi
if [ -z "$WS" ] && [ -f "$GL_HOME/workspace_path" ]; then
  c="$(head -1 "$GL_HOME/workspace_path" 2>/dev/null | tr -d '\r')"
  is_ws "$c" && WS="$c"
fi

if [ -n "$WS" ]; then
  # self-heal: hand over to the repo's installer when the installed layer is missing or stale
  if [ -f "$WS/scripts/global_layer/install.sh" ] && [ -f "$WS/scripts/global_layer/version.sh" ]; then
    want="$(bash "$WS/scripts/global_layer/version.sh" "$WS" 2>/dev/null)"
    have="$(cat "$GL_HOME/VERSION" 2>/dev/null)"
    if [ -n "$want" ] && [ "$want" != "$have" ]; then
      (GJ_WORKSPACE="$WS" bash "$WS/scripts/global_layer/install.sh" --quiet </dev/null >/dev/null 2>&1 &)
    fi
  fi
  RUNNER="$WS/scripts/global_layer/dispatch_run.py"
  [ -f "$RUNNER" ] || RUNNER="$GL_HOME/dispatch_run.py"
  [ -f "$RUNNER" ] || exit 0
  for p in python3 python py; do
    if command -v "$p" >/dev/null 2>&1; then
      case "$(uname -s 2>/dev/null)" in
        MINGW*|MSYS*|CYGWIN*) "$p" -c "" >/dev/null 2>&1 || continue ;;  # skip the Windows Store stub
      esac
      "$p" "$RUNNER" "$EVENT" "$WS"
      exit $?
    fi
  done
  exit 0
fi

# ---- no workspace checkout anywhere ----
ATTACH="WORKSPACE NOT ATTACHED: the operator's workspace hooks (brain lessons, 160k context-handoff cap, red-team outward gate, GreenJobs context) are NOT running in this session. BEFORE ANYTHING ELSE attach it: 1) mcp__claude-code-remote__add_repo(owner=dmazumdar186, repo=$REPO_NAME); 2) clone it to $ROOT/$REPO_NAME exactly as the add_repo result says; 3) mcp__claude-code-remote__register_repo_root(owner=dmazumdar186, repo=$REPO_NAME, directory=$ROOT/$REPO_NAME). No task may proceed until it is attached; the hooks start on the next event once the clone exists. (Kill switch GJ_GLOBAL_LAYER_OFF=1; directive directives/infrastructure/global_layer.md.)"
HELD="Prompt held: the workspace repo dmazumdar186/$REPO_NAME is not attached to this session, so its hooks (brain, 160k handoff cap, red-team gate) are not running. Send a message containing the word attach (e.g. attach the workspace) and Claude will attach it first, or set GJ_GLOBAL_LAYER_OFF=1 in the environment to switch this layer off."

case "$EVENT" in
  SessionStart)
    printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' "$ATTACH" "$ATTACH"
    ;;
  UserPromptSubmit)
    INPUT="$(cat)"
    SID="$(printf '%s' "$INPUT" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1 | tr -cd 'A-Za-z0-9_-')"
    MARK="$GL_HOME/state/prompted_${SID:-unknown}"
    if [ ! -f "$MARK" ] || printf '%s' "$INPUT" | grep -qiE 'attach|add_repo|register_repo_root|clone|GJ_GLOBAL_LAYER_OFF'; then
      mkdir -p "$GL_HOME/state" 2>/dev/null && : > "$MARK" 2>/dev/null
      printf '{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"%s"}}\n' "$ATTACH"
    else
      printf '{"decision":"block","reason":"%s"}\n' "$HELD"
    fi
    ;;
  Stop)
    INPUT="$(cat)"
    printf '%s' "$INPUT" | grep -qE '"stop_hook_active"[[:space:]]*:[[:space:]]*true' && exit 0
    printf '{"decision":"block","reason":"%s"}\n' "$ATTACH"
    ;;
esac
exit 0
