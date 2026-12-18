#!/usr/bin/env bash
# install.sh — install / refresh the global (user-level) hook layer on Linux, macOS, cloud and Git Bash.
#   Copies dispatch.sh + dispatch_run.py to ~/.claude/global_layer/, merges the generated hooks/env into
#   ~/.claude/settings.json (never clobbers: other settings and hooks are kept, backup on change),
#   records the workspace path and writes the VERSION stamp. Re-runs converge (no change = no write).
# Usage: bash scripts/global_layer/install.sh [--quiet]     env: GJ_WORKSPACE, CLAUDE_CONFIG_DIR
# Called automatically by session-start.sh and dispatch.sh when the stamp is missing or stale.
# Directive: directives/infrastructure/global_layer.md
set -u
QUIET=0; [ "${1:-}" = "--quiet" ] && QUIET=1
say() { [ "$QUIET" = 1 ] || echo "[global_layer] $*"; }
die() { echo "[global_layer] ERROR: $*" >&2; exit 1; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS="${GJ_WORKSPACE:-$(cd "$SRC/../.." && pwd)}"
[ -f "$WS/.claude/settings.json" ] || die "no .claude/settings.json under $WS"
CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
GL="$CFG/global_layer"
PY=""
for p in python3 python py; do
  command -v "$p" >/dev/null 2>&1 && "$p" -c "" >/dev/null 2>&1 && { PY="$p"; break; }
done
[ -n "$PY" ] || die "python3 not found"
mkdir -p "$GL" || die "cannot create $GL"

# one installer at a time (stale lock after 120 s is taken over)
LOCK="$GL/.install.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  age=$(( $(date +%s) - $(stat -c %Y "$LOCK" 2>/dev/null || stat -f %m "$LOCK" 2>/dev/null || echo 0) ))
  [ "$age" -gt 120 ] || { say "another install is running; skipped"; exit 0; }
  rmdir "$LOCK" 2>/dev/null; mkdir "$LOCK" 2>/dev/null || exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# atomic copies: a running dispatcher keeps reading its old inode
for f in dispatch.sh dispatch_run.py pushback.sh cost_ledger.py pushback_gate.py; do
  cp "$SRC/$f" "$GL/.$f.tmp" && chmod +x "$GL/.$f.tmp" && mv -f "$GL/.$f.tmp" "$GL/$f" || die "copy $f failed"
done

RES="$("$PY" "$SRC/build_user_settings.py" --workspace "$WS" --dispatcher "$GL/dispatch.sh" \
  --merge-into "$CFG/settings.json")" || die "settings merge failed (see above); $CFG/settings.json untouched"
say "settings.json: $RES"

printf '%s\n' "$WS" > "$GL/workspace_path"
V="$(bash "$SRC/version.sh" "$WS")"
[ -n "$V" ] && printf '%s\n' "$V" > "$GL/VERSION"
say "installed version ${V:-?} for $WS into $GL"
exit 0
