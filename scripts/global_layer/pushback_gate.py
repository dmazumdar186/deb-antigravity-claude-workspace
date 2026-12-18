# pushback_gate.py: user-level Stop hook. Blocks every reply lacking a Claim/Objection(with a digit)/Resolution
# triple. No escape hatch, fail closed. --check: SessionStart probe that the gate is registered. Stdlib only.
# Directive: directives/infrastructure/pushback_protocol.md
import glob, json, os, re, sys, time
C = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
FIX = ("Add at least one pushback triple on its own lines: 'Claim: <the idea/plan/reply under attack, the operator's or"
       " yours>', 'Objection: <expert objection with a number: USD, minutes, risk %, tokens or a count>', 'Resolution: <the"
       " better way>'. The Objection line MUST contain a digit. This applies to every reply, status replies included.")
def ok(t):
    L = [re.sub(r"^[\s>*_#\-\d.)]*", "", x) for x in t.splitlines()]
    h = lambda k, d=False: any(re.match(k + r"\W*[:\-]", x, re.I) and (not d or re.search(r"\d", x)) for x in L)
    return h("claim") and h("objection", True) and h("resolution")
def last_reply(p):
    out = []
    for raw in reversed(open(p, "rb").read().decode("utf-8", "replace").splitlines()):
        try: e = json.loads(raw)
        except ValueError: continue
        m = e.get("message") or {} if isinstance(e, dict) else {}
        c = m.get("content") if isinstance(m, dict) else None
        if e.get("type") == "user":
            if isinstance(c, list) and c and all(isinstance(b, dict) and b.get("type") == "tool_result" for b in c): continue
            break
        if e.get("type") == "assistant":
            out[:0] = [c] if isinstance(c, str) else [b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(out)
# cloud-strip-start
def check():
    fs = [os.path.join(C, "settings.json")] + glob.glob(os.path.join(os.environ.get("CLAUDE_PROJECT_DIR", "."), ".claude", "settings*.json"))
    for f in fs:
        try: s = json.load(open(f, encoding="utf-8-sig"))
        except (OSError, ValueError): continue
        if "pushback_gate.py" in json.dumps((s.get("hooks") or {}).get("Stop") or []): return 0
    print("!!! PUSHBACK STOP GATE NOT REGISTERED in %s: replies are NOT being checked. Fix: bash scripts/global_layer/install.sh"
          " (or rerun scripts/global_layer/cloud_setup.sh). Directive: directives/infrastructure/pushback_protocol.md" % fs[0])
    return 0
# cloud-strip-end
def main():
    if sys.argv[1:] == ["--check"]: return check()  # cloud-strip
    try: d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError: d = {}
    d = d if isinstance(d, dict) else {}
    try: t = last_reply(d.get("transcript_path") or "")
    except (OSError, TypeError, ValueError): t = ""
    if t.strip() and ok(t): return 0
    try:
        os.makedirs(os.path.join(C, "global_layer"), exist_ok=True)
        sid = re.sub(r"[^A-Za-z0-9_-]", "", str(d.get("session_id") or ""))[:128] or "unknown"
        open(os.path.join(C, "global_layer", "pushback_gate.log"), "a").write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), sid))
    except OSError: pass
    why = "Reply blocked by the pushback gate: " + ("no readable reply in the transcript (fail closed). " if not t.strip() else "") + FIX
    print(json.dumps({"decision": "block", "reason": why}))
    return 0
if __name__ == "__main__": sys.exit(main())
