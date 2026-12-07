#!/usr/bin/env python3
"""Global hook layer runner: run the workspace's own hooks for one event and merge their outputs.

description: Read the workspace .claude/settings.json at runtime, run every hook it registers for <event>
             (matcher-filtered), and print one combined result following the Claude Code hook protocol.
inputs: argv <event> <workspace>; hook JSON on stdin; env GJ_GLOBAL_LAYER_DEBUG=1 logs to stderr
outputs: stdout (plain text or one merged JSON object) and exit code 0 / 2 / 1, as one hook would return

Called by scripts/global_layer/dispatch.sh (copied to ~/.claude/global_layer/). Directive:
directives/infrastructure/global_layer.md.

Protocol rules applied (Claude Code hooks reference):
  * exit 2 from any hook = blocking error: its stderr is returned with exit 2 and other stdout is dropped
    (Claude Code ignores stdout on exit 2).
  * other non-zero exit / timeout = non-blocking error: stdout ignored, stderr passed through.
  * exit 0 + JSON object stdout: fields merged ("block" beats "approve", deny > ask > allow, continue=false wins,
    texts concatenated in registration order).
  * exit 0 + plain stdout: added as context for UserPromptSubmit/SessionStart; when another hook returned JSON
    the text is folded into hookSpecificOutput.additionalContext so it is not lost.
  * a hook's non-standard top-level "additionalContext" is moved into hookSpecificOutput for events that take it.
  * hooks run in parallel (as Claude Code runs them); "async": true hooks are started detached and not awaited;
    identical commands run once (Claude Code de-duplicates them).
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
HSO_CONTEXT_EVENTS = {"UserPromptSubmit", "SessionStart", "PreToolUse", "PostToolUse"}
PERM_RANK = {"allow": 1, "ask": 2, "deny": 3}
DEFAULT_TIMEOUT = 60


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


def run_one(hook: dict, payload: bytes, env: dict, cwd: str) -> tuple[int | None, str, str]:
    timeout = float(hook.get("timeout") or DEFAULT_TIMEOUT)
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


def merge(event: str, results: list[tuple[int | None, str, str]]) -> tuple[int, str, str]:
    """Combine several hook results into what one hook would return."""
    errs = [e.strip() for _, _, e in results if e.strip()]
    blocking = [r for r in results if r[0] == 2]
    if blocking:
        reason = "\n".join(e.strip() for _, _, e in blocking if e.strip()) or "blocked by a workspace hook"
        return 2, "", reason
    jsons, texts, failed = [], [], False
    for code, out, _ in results:
        if code != 0:
            failed = True
            continue
        obj = _parse(out)
        if obj is not None:
            jsons.append(obj)
        elif out.strip():
            texts.append(out.strip())
    stderr = "\n".join(errs)
    if not jsons:
        text = "\n\n".join(texts)
        if failed and not text:
            return 1, "", stderr or "global_layer: a workspace hook failed"
        return 0, (text + "\n") if text else "", stderr

    merged: dict = {}
    hso: dict = {}
    ctx: list[str] = []
    top_ctx: list[str] = []
    reasons, stop_reasons, sys_msgs, perm_reasons = [], [], [], []
    decision = None
    perm = None
    for j in jsons:
        if j.get("continue") is False:
            merged["continue"] = False
        if j.get("stopReason"):
            stop_reasons.append(str(j["stopReason"]))
        if j.get("systemMessage"):
            sys_msgs.append(str(j["systemMessage"]))
        if j.get("suppressOutput"):
            merged["suppressOutput"] = True
        d = j.get("decision")
        if d == "block" or (d and decision is None):
            decision = "block" if d == "block" else (decision or d)
        if j.get("reason"):
            reasons.append(str(j["reason"]))
        if j.get("additionalContext"):
            (ctx if event in HSO_CONTEXT_EVENTS else top_ctx).append(str(j["additionalContext"]))
        h = j.get("hookSpecificOutput")
        if isinstance(h, dict):
            if h.get("additionalContext"):
                ctx.append(str(h["additionalContext"]))
            p = h.get("permissionDecision")
            if p in PERM_RANK and (perm is None or PERM_RANK[p] > PERM_RANK[perm]):
                perm = p
            if h.get("permissionDecisionReason"):
                perm_reasons.append(str(h["permissionDecisionReason"]))
            for k, v in h.items():
                if k not in ("additionalContext", "permissionDecision", "permissionDecisionReason", "hookEventName"):
                    hso.setdefault(k, v)  # e.g. updatedInput: first hook wins
    if event in CONTEXT_EVENTS:
        ctx.extend(texts)
    if decision:
        merged["decision"] = decision
    if reasons:
        merged["reason"] = "\n\n".join(reasons)
    if stop_reasons:
        merged["stopReason"] = "\n".join(stop_reasons)
    if sys_msgs:
        merged["systemMessage"] = "\n".join(sys_msgs)
    if top_ctx:
        merged["additionalContext"] = "\n\n".join(top_ctx)
    if perm:
        hso["permissionDecision"] = perm
        if perm_reasons:
            hso["permissionDecisionReason"] = "\n".join(perm_reasons)
    if ctx and event in HSO_CONTEXT_EVENTS:
        hso["additionalContext"] = "\n\n".join(ctx)
    if hso:
        hso["hookEventName"] = event
        merged["hookSpecificOutput"] = hso
    return 0, json.dumps(merged) + "\n", stderr


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: dispatch_run.py <Event> <workspace>", file=sys.stderr)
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
    with ThreadPoolExecutor(max_workers=len(sync)) as pool:
        results = list(pool.map(lambda h: run_one(h, payload, env, cwd), sync))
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
