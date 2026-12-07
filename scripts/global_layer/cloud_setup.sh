#!/bin/bash
# Global hook layer bootstrap for the cloud environment setup script (directives/infrastructure/global_layer.md).
# Runs as root before Claude starts; the private repo is not reachable here. Writes a minimal dispatcher + boot.py and
# merges their hooks/env into ~/.claude/settings.json, so hooks fire before the repo is attached. Every candidate git
# checkout is tried: the first WITH the layer gets install.sh + the full dispatcher; if only older checkouts exist,
# boot.py orders an upgrade; none: attach orders. Never silent, never fails the build.
set +e
H="${HOME:-/root}"; C="$H/.claude"; G="$C/global_layer"
command -v python3 >/dev/null 2>&1 || { echo "global_layer: WARNING python3 missing: workspace hooks NOT installed"; exit 0; }
mkdir -p "$G" || { echo "global_layer: WARNING cannot create $G: workspace hooks NOT installed"; exit 0; }
cat > "$G/boot.py" <<'PY'
# boot.py <Event> [<old checkout>]: bootstrap messages (cloud_setup.sh). No checkout: attach orders. Only a checkout
# older than the layer (no scripts/global_layer): upgrade orders. Its hooks are NOT run (no runner fits 100 lines).
import json, os, re, sys
E, P = sys.argv[1], (sys.argv[2:] or [""])[0]; G = os.path.dirname(os.path.abspath(__file__))
try: d = json.loads(sys.stdin.buffer.read() or b"{}"); d = d if isinstance(d, dict) else {}
except ValueError: d = {}
def emit(o): print(json.dumps(o)); sys.exit(0)
N = "deb-antigravity-claude-workspace"; T = (os.environ.get("GJ_SEARCH_ROOT") or "/home/user").rstrip("/") + "/" + N
A = ("WORKSPACE NOT ATTACHED: the workspace hooks (brain lessons, 170k context-handoff cap, red-team gate, GreenJobs context)"
     " are NOT running. BEFORE ANYTHING ELSE attach it: 1) mcp__claude-code-remote__add_repo(owner=dmazumdar186, repo=%s);"
     " 2) clone it to %s as the add_repo result says; 3) mcp__claude-code-remote__register_repo_root(owner=dmazumdar186,"
     " repo=%s, directory=%s). No task may proceed until it is attached." % (N, T, N, T))
if P: A = ("WORKSPACE CHECKOUT TOO OLD: %s has no scripts/global_layer, so the workspace hooks (brain, 170k cap, red-team"
           " gate) are NOT running. BEFORE ANYTHING ELSE upgrade it: git -C %s pull origin main (or clone main to %s)." % (P, P, T))
A += " (Off: GJ_GLOBAL_LAYER_OFF=1 or touch %s/OFF.)" % G
sid = re.sub(r"[^A-Za-z0-9_-]", "", str(d.get("session_id") or ""))[:128] or "unknown"
def first(k):
    p = os.path.join(G, "state", "%s_%s" % (k, sid))
    if os.path.exists(p): return False
    try: os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").close()
    except OSError: pass
    return True
X = {"hookSpecificOutput": {"hookEventName": E, "additionalContext": A}}
if E == "SessionStart": emit(dict(X, systemMessage=A))
if E == "UserPromptSubmit":
    if first("prompted") or re.search(r"attach|add_repo|register_repo_root|clone|upgrade|pull|GJ_GLOBAL_LAYER_OFF",
                                      str(d.get("prompt") or ""), re.I): emit(X)
    emit({"decision": "block", "reason": "Prompt held: the workspace hooks are not running (%s). Send a message containing"
          " the word attach (or upgrade) and Claude will fix it first, or touch %s/OFF to switch this layer off."
          % ("old checkout " + P if P else "repo not attached", G)})
if E == "Stop" and d.get("stop_hook_active") is not True and first("stopped"): emit({"decision": "block", "reason": A})
PY
cat > "$G/.dispatch.sh.tmp" <<'EOF'
#!/usr/bin/env bash
# bootstrap dispatcher (cloud_setup.sh); replaced by scripts/global_layer/install.sh once a checkout has the layer
set +e; E="${1:-}"; [ -n "$E" ] || exit 0; [ "${GJ_GLOBAL_LAYER_OFF:-}" = 1 ] && exit 0
G="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/global_layer"; [ -f "$G/OFF" ] && exit 0
m() { [ -e "$1/.git" ] && [ -f "$1/.claude/hooks/brain.sh" ] && [ -f "$1/directives/infrastructure/brain.md" ]; }
w() { case "$1" in ""|/|*/.claude/worktrees/*) return 1 ;; esac; m "$1"; }
d="${CLAUDE_PROJECT_DIR:-$PWD}"; d="${d%/}"; [ -n "$d" ] && m "$d" && exit 0  # root start only: subdirs get no project hooks
R="${GJ_SEARCH_ROOT:-/home/user}"; N=deb-antigravity-claude-workspace; P=""; L="scripts/global_layer"
for c in "${GJ_WORKSPACE:-}" "$R/$N" "$R"/*/ "$R"; do
  c="${c%/}"; w "$c" || continue
  if [ -f "$c/$L/dispatch.sh" ] && [ -f "$c/$L/install.sh" ]; then
    GJ_WORKSPACE="$c" bash "$c/$L/install.sh" --quiet </dev/null >/dev/null 2>&1
    GJ_WORKSPACE="$c" exec bash "$c/$L/dispatch.sh" "$@"
  fi; [ -n "$P" ] || P="$c"
done
command -v python3 >/dev/null 2>&1 && exec python3 "$G/boot.py" "$E" "$P"
[ "$E" = SessionStart ] && echo "WARNING: workspace hooks NOT running: python3 missing (checkout: ${P:-none})"; exit 0
EOF
if [ -f "$G/VERSION" ] && [ -f "$G/dispatch.sh" ]; then
  rm -f "$G/.dispatch.sh.tmp"; echo "global_layer: full layer already installed, kept"; exit 0
fi
chmod +x "$G/.dispatch.sh.tmp" && mv -f "$G/.dispatch.sh.tmp" "$G/dispatch.sh"
GL_DISPATCH="$G/dispatch.sh" GL_SETTINGS="$C/settings.json" python3 - <<'PY' || echo "global_layer: WARNING settings merge failed"
import json, os, shutil
d, p = os.environ["GL_DISPATCH"], os.environ["GL_SETTINGS"]
# keep in sync with scripts/global_layer/settings.user.json (tests/infrastructure/test_global_layer.py checks)
ev = {"PreToolUse": ("Bash|mcp__.*", 110), "SessionStart": (None, 45), "Stop": (None, 70),
      "PostToolUse": ("Edit|Write|mcp__.*[Gg]mail.*__(create_draft|update_draft)", 610),
      "SubagentStop": (None, 610), "UserPromptSubmit": (None, 610)}
try: cur = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) and os.path.getsize(p) else {}
except ValueError: raise SystemExit("global_layer: %s is not valid JSON; left untouched" % p)
new = dict(cur, env={**(cur.get("env") or {}), "HANDOFF_TOKENS": "170000", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"})
hooks = {}
for e, gs in (cur.get("hooks") or {}).items():
    hooks[e] = [dict(g, hooks=[h for h in g.get("hooks", []) if "global_layer/dispatch.sh" not in str(h.get("command", ""))])
                for g in gs]
    hooks[e] = [g for g, o in zip(hooks[e], gs) if g["hooks"] or not o.get("hooks")]
for e, (m, t) in ev.items():
    g = {"hooks": [{"type": "command", "command": 'bash "%s" %s' % (d, e), "timeout": t}]}
    hooks[e] = hooks.get(e, []) + [dict({"matcher": m}, **g) if m else g]
new["hooks"] = {e: gs for e, gs in hooks.items() if gs}
if new != cur:
    if os.path.exists(p): shutil.copy2(p, p + ".bak")  # one backup, overwritten
    json.dump(new, open(p + ".tmp", "w", encoding="utf-8"), indent=2); os.replace(p + ".tmp", p)
print("global_layer: user settings ready (%s)" % ("updated" if new != cur else "unchanged"))
PY
exit 0
