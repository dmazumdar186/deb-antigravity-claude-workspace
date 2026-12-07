#!/usr/bin/env python3
"""Global hook layer runner: run the workspace's own hooks for one event and merge their outputs.

description: Read the workspace .claude/settings.json at runtime, run every hook it registers for <event>
             (matcher-filtered), and print one combined result following the Claude Code hook protocol.
inputs: argv <event> <workspace>; hook JSON on stdin; env GJ_GLOBAL_LAYER_DEBUG=1 logs to stderr
outputs: stdout (plain text or one merged JSON object) and exit code 0 / 2 / 1, as one hook would return

Called by scripts/global_layer/dispatch.sh (copied to ~/.claude/global_layer/). Directive:
directives/infrastructure/global_layer.md.

Protocol rules applied (Claude Code hooks reference; Claude Code runs every hook and keeps each one's result):
  * one hook produced output: its stdout is passed through verbatim (unknown fields included).
  * exit 2 = blocking error. Alone: its stderr is returned with exit 2. With other hooks' output: the block is
    re-expressed as JSON (PreToolUse: permissionDecision deny; UserPromptSubmit/PostToolUse/Stop/SubagentStop:
    decision block; SessionStart/SessionEnd/Notification: systemMessage) so the other hooks' context is kept.
  * other non-zero exit / timeout = non-blocking error: stdout ignored, stderr passed through.
  * exit 0 + JSON: fields merged (decision "block" wins; PreToolUse deny > ask > defer > allow, a top-level
    decision block/approve counts as deny/allow; continue=false wins; texts concatenated in registration order;
    hookSpecificOutput.additionalContext kept for EVERY event; unknown fields carried over, first value wins).
  * exit 0 + plain stdout: context for UserPromptSubmit/SessionStart (folded into additionalContext beside JSON).
  * anything merging cannot keep is named on stderr; nothing is dropped silently.
  * each hook's timeout defaults to Claude Code's 600 s and is capped by this dispatcher's own registered timeout.
  * hooks run in parallel (as Claude Code runs them); "async": true hooks are started detached and not awaited;
    identical commands run once (Claude Code de-duplicates them).
  * --unattached <Event>: the no-checkout mode of dispatch.sh (attach instructions, JSON built here, not in bash).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CONTEXT_EVENTS = {"UserPromptSubmit", "SessionStart"}  # plain stdout becomes context
BLOCK_EVENTS = {"UserPromptSubmit", "PostToolUse", "Stop", "SubagentStop"}  # exit 2 == decision: block
EXIT2_SHOWN_TO_USER = {"SessionStart", "SessionEnd", "Notification"}  # exit 2 is not blocking there
PERM_RANK = {"allow": 1, "defer": 2, "ask": 3, "deny": 4}
DEFAULT_TIMEOUT = 600  # Claude Code's default for command hooks (CLI 2.1.337: 600000 ms)
BUDGET_SLACK = 3  # seconds kept back from the dispatcher's own registered timeout


def _debug(msg: str) -> None:
    if os.environ.get("GJ_GLOBAL_LAYER_DEBUG") == "1":
        print(f"[global_layer] {msg}", file=sys.stderr)


def matcher_ok(matcher: str | None, target: str | None) -> bool:
    """Claude Code matcher semantics: empty/'*' = all; [A-Za-z0-9_|] = exact names; otherwise a regex search."""
    if matcher in (None, "", "*") or target is None:
        return True
    if re.fullmatch(r"[A-Za-z0-9_|]+", matcher):
        return target in [m.strip() for m in matcher.split("|")]
    try:
        return re.search(matcher, target) is not None
    except re.error:
        return False


def match_target(event: str, data: dict) -> str | None:
    if "tool_name" in data:
        return str(data.get("tool_name") or "")
    if event == "SessionStart":
        return data.get("source")
    if event == "PreCompact":
        return data.get("trigger")
    return None


def load_settings(ws: Path) -> dict:
    try:
        return json.loads((ws / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"global_layer: cannot read {ws}/.claude/settings.json: {e}", file=sys.stderr)
        return {}


def hooks_for(settings: dict, event: str, target: str | None) -> list[dict]:
    out, seen = [], set()
    for grp in (settings.get("hooks") or {}).get(event) or []:
        if not isinstance(grp, dict) or not matcher_ok(grp.get("matcher"), target):
            continue
        for h in grp.get("hooks") or []:
            cmd = h.get("command") if isinstance(h, dict) else None
            if (h.get("type") or "command") != "command" or not cmd or cmd in seen:
                continue
            seen.add(cmd)
            out.append(h)
    return out


def child_env(settings: dict, ws: Path) -> dict:
    env = dict(os.environ)
    for k, v in (settings.get("env") or {}).items():
        if isinstance(v, (str, int, float)) and not isinstance(v, bool):
            env[str(k)] = str(v)  # project settings outrank user settings, as in Claude Code
    env["CLAUDE_PROJECT_DIR"] = str(ws)
    env["GJ_GLOBAL_LAYER"] = "1"
    return env


BASH = shutil.which("bash") or "bash"
POSIX = os.name == "posix"


def own_timeout(hook: dict) -> float:
    try:
        return float(hook.get("timeout") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        return float(DEFAULT_TIMEOUT)


def budget_for(event: str, hooks: list[dict]) -> float:
    """Seconds this dispatcher may spend: its own registered timeout in the user settings (minus slack), so a child
    can never outlive the dispatcher and be killed mid-write by Claude Code. Fallback: the generator's formula."""
    cfg = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    try:
        for grp in (json.loads(cfg.read_text(encoding="utf-8-sig")).get("hooks") or {}).get(event) or []:
            for h in grp.get("hooks") or []:
                if "global_layer/dispatch.sh" in str(h.get("command", "")):
                    return max(1.0, own_timeout(h) - BUDGET_SLACK)
    except (OSError, ValueError, AttributeError):
        pass
    return max([own_timeout(h) for h in hooks if not h.get("async")] or [DEFAULT_TIMEOUT]) + 10 - BUDGET_SLACK


def run_one(hook: dict, payload: bytes, env: dict, cwd: str, budget: float | None = None) -> tuple[int | None, str, str]:
    timeout = own_timeout(hook) if budget is None else max(0.5, min(own_timeout(hook), budget))
    try:
        p = subprocess.Popen(
            [BASH, "-c", hook["command"]],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=cwd, start_new_session=POSIX,
        )
    except OSError as e:
        return None, "", f"global_layer: cannot start hook: {e}"
    try:
        out, err = p.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL) if POSIX else p.kill()
        except OSError:
            pass
        try:
            p.communicate(timeout=2)
        except (subprocess.TimeoutExpired, ValueError):
            pass
        return None, "", f"global_layer: hook timed out after {timeout:g}s: {hook['command']}"
    return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def start_async(hook: dict, payload: bytes, env: dict, cwd: str) -> None:
    """Fire and forget; stdin from a temp file so a hook that never reads cannot stall us."""
    try:
        fd, path = tempfile.mkstemp(prefix="gj_hook_")
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        with open(path, "rb") as stdin:
            subprocess.Popen([BASH, "-c", hook["command"]], stdin=stdin, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env=env, cwd=cwd, start_new_session=POSIX)
        try:
            os.unlink(path)  # POSIX: child keeps the open fd. Windows: may fail; temp dir is cleaned by the OS
        except OSError:
            pass
    except OSError as e:
        print(f"global_layer: async hook not started: {e}", file=sys.stderr)


def _parse(out: str):
    s = out.strip()
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    return None


def _has_output(out: str) -> bool:
    s = out.strip()
    return bool(s) and s != "{}"


def _needs_normalising(event: str, obj: dict) -> bool:
    """A lone hook's JSON is passed through verbatim unless it uses a form Claude Code would ignore or misread."""
    return "additionalContext" in obj or (event == "PreToolUse" and obj.get("decision") in ("block", "approve"))


def _block_json(event: str, reason: str) -> dict | None:
    """What an exit-2 hook means for <event>, expressed as JSON so the other hooks' output can ride along."""
    if event == "PreToolUse":
        return {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": reason}}
    if event in BLOCK_EVENTS:
        return {"decision": "block", "reason": reason}
    if event in EXIT2_SHOWN_TO_USER:
        return {"systemMessage": reason}
    return None


def merge(event: str, results: list[tuple[int | None, str, str]]) -> tuple[int, str, str]:
    """Combine several hook results into what one hook would return (Claude Code multi-hook semantics).

    Nothing is dropped silently: a lone producer passes through verbatim, unknown fields are carried over, and
    anything merging cannot keep is named on stderr.
    """
    errs = [e.strip() for c, _, e in results if c != 2 and e.strip()]
    blocking = [r for r in results if r[0] == 2]
    producers = [out for code, out, _ in results if code == 0 and _has_output(out)]
    failed = any(code not in (0, 2) for code, _, _ in results)
    dropped: list[str] = []

    if blocking:
        reason = "\n".join(e.strip() for _, _, e in blocking if e.strip()) or "blocked by a workspace hook"
        if not producers:
            return 2, "", reason
        synth = _block_json(event, reason)
        if synth is None:  # no JSON form for this event: the block wins, say what was lost
            note = f"[global_layer] dropped the output of {len(producers)} other hook(s): exit 2 on {event}"
            return 2, "", reason + "\n" + note
        producers = [json.dumps(synth)] + producers
    elif len(producers) == 1:
        obj = _parse(producers[0])
        if obj is None or not _needs_normalising(event, obj):
            return 0, producers[0].rstrip("\n") + "\n", "\n".join(errs)
    elif not producers:
        if failed:
            return 1, "", "\n".join(errs) or "global_layer: a workspace hook failed"
        return 0, "", "\n".join(errs)

    jsons, texts = [], []
    for out in producers:
        obj = _parse(out)
        if obj is not None:
            jsons.append(obj)
        else:
            texts.append(out.strip())
    if not jsons:  # plain text only: concatenated, as Claude Code shows each hook's stdout
        return 0, "\n\n".join(texts) + "\n", "\n".join(errs)

    merged: dict = {}
    hso: dict = {}
    ctx: list[str] = []
    reasons, stop_reasons, sys_msgs, perm_reasons = [], [], [], []
    decision = None
    perm = None

    def take(target: dict, key: str, value, where: str) -> None:
        if key not in target:
            target[key] = value
        elif target[key] != value:
            dropped.append(f"{where}{key}")

    def vote(p: str, why) -> None:
        nonlocal perm
        if perm is None or PERM_RANK[p] > PERM_RANK[perm]:
            perm = p
        if why:
            perm_reasons.append(str(why))

    for j in jsons:
        d = j.get("decision")
        if event == "PreToolUse" and d in ("block", "approve"):  # deprecated form -> permissionDecision
            vote("deny" if d == "block" else "allow", j.get("reason"))
        else:
            if d == "block" or (d and decision is None):
                decision = d
            if j.get("reason"):
                reasons.append(str(j["reason"]))
        for k, v in j.items():
            if k in ("decision", "reason", "hookSpecificOutput"):
                continue
            if k == "continue":
                if v is False:
                    merged["continue"] = False
            elif k == "stopReason":
                if v:
                    stop_reasons.append(str(v))
            elif k == "systemMessage":
                if v:
                    sys_msgs.append(str(v))
            elif k == "suppressOutput":
                if v:
                    merged["suppressOutput"] = True
            elif k == "additionalContext":  # non-standard top level: moved where Claude Code reads it
                if v:
                    ctx.append(str(v))
            else:
                take(merged, k, v, "")
        h = j.get("hookSpecificOutput")
        if isinstance(h, dict):
            if h.get("additionalContext"):
                ctx.append(str(h["additionalContext"]))
            p = h.get("permissionDecision")
            if p in PERM_RANK:
                vote(p, h.get("permissionDecisionReason"))
            elif h.get("permissionDecisionReason"):
                perm_reasons.append(str(h["permissionDecisionReason"]))
            for k, v in h.items():
                if k not in ("additionalContext", "permissionDecision", "permissionDecisionReason", "hookEventName"):
                    take(hso, k, v, "hookSpecificOutput.")  # e.g. updatedInput: first hook wins
    if event in CONTEXT_EVENTS:
        ctx.extend(texts)
    elif texts:
        dropped.append(f"plain stdout of {len(texts)} hook(s)")
    if decision:
        merged["decision"] = decision
    if reasons:
        merged["reason"] = "\n\n".join(reasons)
    if stop_reasons:
        merged["stopReason"] = "\n".join(stop_reasons)
    if sys_msgs:
        merged["systemMessage"] = "\n".join(sys_msgs)
    if perm:
        hso["permissionDecision"] = perm
    if perm_reasons:
        hso["permissionDecisionReason"] = "\n".join(perm_reasons)
    if ctx:
        hso["additionalContext"] = "\n\n".join(ctx)
    if hso:
        hso["hookEventName"] = event
        merged["hookSpecificOutput"] = hso
    if dropped:
        errs.append(f"[global_layer] {event}: merging kept the first value and dropped: {', '.join(dropped)}")
    return 0, json.dumps(merged) + "\n", "\n".join(errs)


REPO = "deb-antigravity-claude-workspace"
ESCAPE = re.compile(r"attach|add_repo|register_repo_root|clone|GJ_GLOBAL_LAYER_OFF", re.I)


def unattached(event: str, data: dict, gl_home: Path, root: str) -> dict | None:
    """No checkout anywhere: tell Claude to attach the repo. SessionStart and the first prompt of a session get
    context; later prompts are held unless the PROMPT TEXT asks to attach; Stop blocks once per session."""
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id") or ""))[:128] or "unknown"
    target = f"{root.rstrip('/')}/{REPO}"
    attach = (
        "WORKSPACE NOT ATTACHED: the operator's workspace hooks (brain lessons, 160k context-handoff cap, red-team "
        "outward gate, GreenJobs context) are NOT running in this session. BEFORE ANYTHING ELSE attach it: "
        f"1) mcp__claude-code-remote__add_repo(owner=dmazumdar186, repo={REPO}); 2) clone it to {target} exactly as "
        "the add_repo result says; 3) mcp__claude-code-remote__register_repo_root(owner=dmazumdar186, "
        f"repo={REPO}, directory={target}). No task may proceed until it is attached; the hooks start on the next "
        f"event once the clone exists. (Off switch: GJ_GLOBAL_LAYER_OFF=1 or the file {gl_home}/OFF; directive "
        "directives/infrastructure/global_layer.md.)"
    )
    held = (
        f"Prompt held: the workspace repo dmazumdar186/{REPO} is not attached to this session, so its hooks (brain, "
        "160k handoff cap, red-team gate) are not running. Send a message containing the word attach (e.g. attach "
        f"the workspace) and Claude will attach it first, or switch this layer off (GJ_GLOBAL_LAYER_OFF=1 or touch "
        f"{gl_home}/OFF)."
    )

    def first(kind: str) -> bool:
        mark = gl_home / "state" / f"{kind}_{sid}"
        if mark.exists():
            return False
        try:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.touch()
        except OSError:
            pass
        return True

    ctx = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": attach}}
    if event == "SessionStart":
        return {"systemMessage": attach, **ctx}
    if event == "UserPromptSubmit":
        if first("prompted") or ESCAPE.search(str(data.get("prompt") or "")):
            return ctx
        return {"decision": "block", "reason": held}
    if event == "Stop" and data.get("stop_hook_active") is not True and first("stopped"):
        return {"decision": "block", "reason": attach}
    return None


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "--unattached":  # dispatch_run.py --unattached <Event> [<search root>]
        try:
            data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
            data = data if isinstance(data, dict) else {}
        except ValueError:
            data = {}
        gl_home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "global_layer"
        out = unattached(argv[2], data, gl_home, argv[3] if len(argv) > 3 else "/home/user")
        if out:
            print(json.dumps(out))
        return 0
    if len(argv) < 3:
        print("usage: dispatch_run.py <Event> <workspace> | --unattached <Event> [<root>]", file=sys.stderr)
        return 0
    event, ws = argv[1], Path(argv[2])
    payload = sys.stdin.buffer.read()
    try:
        data = json.loads(payload.decode("utf-8", "replace") or "{}")
        data = data if isinstance(data, dict) else {}
    except ValueError:
        data = {}
    settings = load_settings(ws)
    hooks = hooks_for(settings, event, match_target(event, data))
    _debug(f"{event}: {len(hooks)} hook(s) from {ws}")
    if not hooks:
        return 0
    env = child_env(settings, ws)
    cwd = str(ws)
    sync = [h for h in hooks if not h.get("async")]
    for h in hooks:
        if h.get("async"):
            start_async(h, payload, env, cwd)
    if not sync:
        return 0
    budget = budget_for(event, hooks)  # children run in parallel: each gets min(own timeout, total budget)
    with ThreadPoolExecutor(max_workers=len(sync)) as pool:
        results = list(pool.map(lambda h: run_one(h, payload, env, cwd, budget), sync))
    for h, r in zip(sync, results):
        _debug(f"  rc={r[0]} {h['command']}")
    code, out, err = merge(event, results)
    if out:
        sys.stdout.write(out)
    if err:
        sys.stderr.write(err + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
