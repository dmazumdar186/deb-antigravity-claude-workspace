#!/bin/bash
# Global hook layer bootstrap for the cloud environment setup script (directives/infrastructure/global_layer.md).
# Runs as root before Claude starts; the private repo is not reachable here. Writes a minimal dispatcher and
# merges its hooks/env into ~/.claude/settings.json, so hooks fire even before the repo is attached; once a
# checkout exists the dispatcher runs the repo's install.sh and hands over. Idempotent; never fails the build.
set +e
command -v python3 >/dev/null 2>&1 || { echo "global_layer: python3 missing, skipped"; exit 0; }
H="${HOME:-/root}"; C="$H/.claude"; G="$C/global_layer"
mkdir -p "$G" || { echo "global_layer: cannot create $G, skipped"; exit 0; }
cat > "$G/.dispatch.sh.tmp" <<'EOF'
#!/usr/bin/env bash
# bootstrap dispatcher (cloud_setup.sh); replaced by scripts/global_layer/install.sh once the repo exists
set +e
E="${1:-}"; [ -n "$E" ] || exit 0; [ "${GJ_GLOBAL_LAYER_OFF:-}" = 1 ] && exit 0
w() { [ -f "$1/.claude/hooks/brain.sh" ] && [ -f "$1/directives/infrastructure/brain.md" ]; }
w "${CLAUDE_PROJECT_DIR:-}" && exit 0
R="${GJ_SEARCH_ROOT:-/home/user}"; N=deb-antigravity-claude-workspace
for c in "${GJ_WORKSPACE:-}" "$R/$N" "$R"/*/ "$R"; do
  c="${c%/}"; w "$c" || continue
  [ -f "$c/scripts/global_layer/dispatch.sh" ] || exit 0
  GJ_WORKSPACE="$c" bash "$c/scripts/global_layer/install.sh" --quiet </dev/null >/dev/null 2>&1
  GJ_WORKSPACE="$c" exec bash "$c/scripts/global_layer/dispatch.sh" "$@"
done
G="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/global_layer"
A="WORKSPACE NOT ATTACHED: the workspace hooks (brain lessons, 160k context-handoff cap, red-team gate,"
A="$A GreenJobs context) are NOT running. BEFORE ANYTHING ELSE attach it: 1) mcp__claude-code-remote__add_repo"
A="$A(owner=dmazumdar186, repo=$N); 2) clone it to $R/$N as the add_repo result says; 3)"
A="$A mcp__claude-code-remote__register_repo_root(owner=dmazumdar186, repo=$N, directory=$R/$N)."
A="$A No task may proceed until it is attached. (Kill switch GJ_GLOBAL_LAYER_OFF=1.)"
B="Prompt held: workspace repo dmazumdar186/$N is not attached, so its hooks are not running. Send a message"
B="$B containing the word attach and Claude will attach it first, or set GJ_GLOBAL_LAYER_OFF=1 to switch off."
case "$E" in
  SessionStart) printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' \
    "$A" "$E" "$A" ;;
  UserPromptSubmit)
    I="$(cat)"; S="$(printf '%s' "$I" | sed -n 's/.*"session_id" *: *"\([^"]*\)".*/\1/p' | tr -cd 'A-Za-z0-9_-')"
    M="$G/state/prompted_${S:-unknown}"
    if [ ! -f "$M" ] || printf '%s' "$I" | grep -qiE 'attach|add_repo|register_repo_root|clone|GJ_GLOBAL_LAYER_OFF'; then
      mkdir -p "$G/state" 2>/dev/null && : > "$M" 2>/dev/null
      printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$E" "$A"
    else printf '{"decision":"block","reason":"%s"}\n' "$B"; fi ;;
  Stop) I="$(cat)"; printf '%s' "$I" | grep -qE '"stop_hook_active" *: *true' && exit 0
    printf '{"decision":"block","reason":"%s"}\n' "$A" ;;
esac
exit 0
EOF
if [ -f "$G/VERSION" ] && [ -f "$G/dispatch.sh" ]; then
  rm -f "$G/.dispatch.sh.tmp"; echo "global_layer: full layer already installed, kept"; exit 0
fi
chmod +x "$G/.dispatch.sh.tmp" && mv -f "$G/.dispatch.sh.tmp" "$G/dispatch.sh"
GL_DISPATCH="$G/dispatch.sh" GL_SETTINGS="$C/settings.json" python3 - <<'PY' || echo "global_layer: settings merge failed, skipped"
import json, os, shutil, time
d, p = os.environ["GL_DISPATCH"], os.environ["GL_SETTINGS"]
# keep in sync with scripts/global_layer/settings.user.json (tests/infrastructure/test_global_layer.py checks)
ev = {"PreToolUse": ("Bash|mcp__.*", 110), "SessionStart": (None, 45), "Stop": (None, 70),
      "PostToolUse": ("Edit|Write|mcp__.*[Gg]mail.*__(create_draft|update_draft)", 100),
      "SubagentStop": (None, 70), "UserPromptSubmit": (None, 70)}
env = {"HANDOFF_TOKENS": "160000", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"}
try:
    cur = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) and os.path.getsize(p) else {}
except ValueError:
    raise SystemExit("global_layer: %s is not valid JSON; left untouched" % p)
new = dict(cur); new["env"] = {**(cur.get("env") or {}), **env}; hooks = {}
for e, gs in (cur.get("hooks") or {}).items():
    keep = []
    for g in gs:
        hs = [h for h in g.get("hooks", []) if "global_layer/dispatch.sh" not in str(h.get("command", ""))]
        if hs or not g.get("hooks"):
            keep.append(dict(g, hooks=hs))
    hooks[e] = keep
for e, (m, t) in ev.items():
    g = {"hooks": [{"type": "command", "command": 'bash "%s" %s' % (d, e), "timeout": t}]}
    hooks[e] = hooks.get(e, []) + [dict({"matcher": m}, **g) if m else g]
new["hooks"] = {e: gs for e, gs in hooks.items() if gs}
if new != cur:
    if os.path.exists(p):
        shutil.copy2(p, p + ".bak-" + time.strftime("%Y%m%dT%H%M%S"))
    json.dump(new, open(p + ".tmp", "w", encoding="utf-8"), indent=2); os.replace(p + ".tmp", p)
print("global_layer: user settings ready (%s)" % ("updated" if new != cur else "unchanged"))
PY
exit 0
