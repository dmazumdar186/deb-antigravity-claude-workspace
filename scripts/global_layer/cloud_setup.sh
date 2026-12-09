#!/bin/bash
# Cloud bootstrap of the global hook layer (directives/infrastructure/global_layer.md), as root before Claude starts: writes
# dispatcher + boot.py + pushback Stop gate (pushback_gate.py, stripped of --check; test_pushback_gate.py keeps it in sync),
# merges hooks/env into ~/.claude/settings.json. A checkout WITH the layer gets install.sh; older: upgrade; none: attach.
set +e; H="${HOME:-/root}"; C="$H/.claude"; G="$C/global_layer"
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
[ -f "$G/VERSION" ] || python3 -c "import sys,zlib,base64;sys.stdout.buffer.write(zlib.decompress(base64.b64decode(sys.stdin.read())))" >"$G/pushback_gate.py" <<'B'
eNqFVm1v2zYQ/p5fceBghGptLdunTlgKFGm7BegL0KR7c1yBEs8xa4kUSKqJV3S/fXeUrMRt0QpIoJfjc3fPPXdn03bOR7huXDWH98HZObgwB49zCDu6iabFozM4pbc52g/GO5tfY5Ti7MWTt0+flWevXz0//618ev5GZOA8m3UqbvL3zli5f8DbTlndB/RS/Cey
OYi8blSvUWRHz8//InQpnmgNKkKDKkRwFqHrw6ZS9RaiN12D9A5MDOBuLDTGYijg+KxRpi3g17hBMBrVj12j7I8eu2YHvdXoCTESBKVBFq5Dr6LzxwTixREMl4Cd6314fDyH49fVe6yjcZYwKWYkYtz+FdyYuAEFtm8r9AW8vXg6h9bYPiLzZcIWZuTHbdEyPlnW
rrcx4b7B4Jp+BKZQ7jmvMEaK80btHh/ncElhTkGkNOHl24tLgrJRGUug2lybyIYmgOq6xmAgp4Af0O8gZU6Fiyr2IT3xZ2PrhrjWObGtcQ1uK2NWpBBeEPVLj3noK+nFu+VVePyg/OFqcaXzbPVAUKHo7zaDNSV0S0AQ80CgMRVAZqsEsiGQRrWVVkBM69PnqglY
gLI7SdCtivVGbuEheHH154NlcbVYMShrLD/PyEyDtC6CZtY4FlSeTpC1Ts7veX+RJYceY+8tbKSoWQBiAKHHqVh08NL3OH3wUwFGDhpSWZnokt3IhesjszHkxC69umGnnrkNqCXpx8qOOPGVyHKPSsss11g7jVL0cb14xIQxqKpJ2QdMjT74in5XAJIr7ra8cUoH
Sa6yyQBva+wi/KGaHp9570hsXH+SGk42LZ3HoRFbDEFd49B+Hz+BWYMJxpIIbI2S+libOmaAVBT6PCHUhNAOCIyONhLC4dn24OwrasrpNBmO7uOuY9+npyC4wcVdoqPdPcB6TpoOcShLnf6rppH3LKq9S/5WfeEhOtdQ2ULfRJFqVHGF6uwrDPFVUZG2345ZhWDY
d/wscFLDsjhZsSLq1ZdphOhHWpb7KPE2pobJ7gXGJVl+fvx7OTLQ6r7QxZUV40Dt46DflqaBHEWVBKUPBUWzOw9RG5tX/XqN/vty5VDFx09i0OFXNMgeRv3wrf4sK/01oaXQYpoPU7/pMWOvbKhptMeSd8QYwKF7+foiOaduJn7G27uYsgFbDOOUwqHpxMtCDtQO
c25P4skU0FRnWk+t2qI2PsiDvXVGxPBGVE3ZqB2JmlYW3pJOSrc9TYNlwgiGyZhG6PLdk8U/avHvyeKXMs05HqAU1D7rQM1KU6g0eko4WxY//fxolZ56u7W04MRdiDxzvh0bPe9XZXmtIpICrtOOVTSDbryJVO5ZgFkgFcEMJG905mnNN/Tp78WsXcz05ez3Yvay
mF3wWcoqO6jEWIgCOmqY9OFms2Pu36RlWzWuJiKh2qVNO61ujqegLfeQFrx1wCJUFe3yYUXzPiHrOyWAXCvTQN04mrdZTgepqLwb7gqb1MVN9hDol0OKpPPGRpnEr/u2C/KjIJkb5lmQ8xTbIHUV0isK/VN2sEpOjshRWVrVYlmmLixLbrGyJHPuJap+lEPTZUf/
A5SR1kA=
B
if [ -f "$G/VERSION" ] && [ -f "$G/dispatch.sh" ]; then
  rm -f "$G/.dispatch.sh.tmp"; echo "global_layer: full layer already installed, kept"; exit 0
fi
chmod +x "$G/.dispatch.sh.tmp" && mv -f "$G/.dispatch.sh.tmp" "$G/dispatch.sh"
GL_DISPATCH="$G/dispatch.sh" GL_SETTINGS="$C/settings.json" python3 - <<'PY' || echo "global_layer: WARNING settings merge failed"
import json, os, re, shutil; d, p = os.environ["GL_DISPATCH"], os.environ["GL_SETTINGS"]
# keep in sync with scripts/global_layer/settings.user.json (tests/infrastructure/test_global_layer.py checks)
ev = {"PreToolUse": ("Bash|mcp__.*|mcp__claude-code-remote__send_later|ScheduleWakeup", 110), "SessionStart": (None, 45), "Stop": (None, 70),
      "PostToolUse": ("Edit|Write|mcp__.*[Gg]mail.*__(create_draft|update_draft)", 610),
      "SubagentStop": (None, 610), "UserPromptSubmit": (None, 610), "PreCompact": (None, 15)}
try: cur = json.load(open(p, encoding="utf-8-sig")) if os.path.exists(p) and os.path.getsize(p) else {}
except ValueError: raise SystemExit("global_layer: %s is not valid JSON; left untouched" % p)
new = dict(cur, env={**(cur.get("env") or {}), "HANDOFF_TOKENS": "170000", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"})
hooks = {}
for e, gs in (cur.get("hooks") or {}).items():
    hooks[e] = [dict(g, hooks=[h for h in g.get("hooks", []) if not re.search(r"global_layer/(dispatch\.sh|pushback_gate\.py)", str(h.get("command", "")))])
                for g in gs]
    hooks[e] = [g for g, o in zip(hooks[e], gs) if g["hooks"] or not o.get("hooks")]
for e, (m, t) in ev.items():
    g = {"hooks": [{"type": "command", "command": 'bash "%s" %s' % (d, e), "timeout": t}]}
    hooks[e] = hooks.get(e, []) + [dict({"matcher": m}, **g) if m else g]
hooks["Stop"].append({"hooks": [{"type": "command", "command": 'python3 "%s/pushback_gate.py"' % os.path.dirname(d), "timeout": 10}]})
new["hooks"] = {e: gs for e, gs in hooks.items() if gs}
if new != cur:
    if os.path.exists(p): shutil.copy2(p, p + ".bak")  # one backup, overwritten
    json.dump(new, open(p + ".tmp", "w", encoding="utf-8"), indent=2); os.replace(p + ".tmp", p)
print("global_layer: user settings ready (%s)" % ("updated" if new != cur else "unchanged"))
PY
exit 0
