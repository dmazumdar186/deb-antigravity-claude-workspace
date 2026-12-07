"""Global (user-level) hook layer: scripts/global_layer/ (directives/infrastructure/global_layer.md).

Every test runs with a temp HOME and temp workspaces; nothing touches the real ~/.claude.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GL = ROOT / "scripts" / "global_layer"
sys.path.insert(0, str(GL))
import build_user_settings as bus  # noqa: E402
import dispatch_run as dr  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash required")


def _settings() -> dict:
    return {
        "env": {"HANDOFF_TOKENS": "123456", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000", "OTHER": "x"},
        "hooks": {
            "SessionStart": [
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/plain.sh" A'}]},
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/topctx.sh"'}]},
            ],
            "UserPromptSubmit": [
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/env.sh"'}]},
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/slow.sh"',
                            "timeout": 1}]},
            ],
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command",
                                               "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/exit2.sh"'}]},
                {"matcher": "Edit|mcp__.*", "hooks": [{"type": "command",
                                                       "command": 'bash "$CLAUDE_PROJECT_DIR/.claude/hooks/deny.sh"'}]},
            ],
            "PostToolUse": [
                {"matcher": "Edit|Write", "hooks": [{"type": "command", "async": True,
                                                     "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/async.sh"'}]},
            ],
            "Stop": [
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/block.sh"'}]},
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/plain.sh" S'}]},
            ],
        },
    }


HOOKS = {
    "brain.sh": "exit 0\n",
    "plain.sh": 'cat >/dev/null; echo "plain-$1"\n',
    "topctx.sh": 'cat >/dev/null; echo \'{"additionalContext": "top-ctx"}\'\n',
    "env.sh": 'cat >/dev/null; echo "HT=$HANDOFF_TOKENS PD=$CLAUDE_PROJECT_DIR GL=$GJ_GLOBAL_LAYER"\n',
    "slow.sh": "sleep 5; echo never\n",
    "exit2.sh": 'cat >/dev/null; echo "nope from exit2" >&2; exit 2\n',
    "deny.sh": ('cat >/dev/null; echo \'{"hookSpecificOutput": {"hookEventName": "PreToolUse", '
                '"permissionDecision": "deny", "permissionDecisionReason": "denied by test"}}\'\n'),
    "async.sh": 'cat > "$CLAUDE_PROJECT_DIR/async_ran.json"\n',
    "block.sh": 'cat >/dev/null; echo \'{"decision": "block", "reason": "r1"}\'\n',
}


@pytest.fixture
def env(tmp_path):
    """Temp HOME, empty search root, synthetic workspace, unrelated project dir."""
    home = tmp_path / "home"
    home.mkdir()
    ws = tmp_path / "ws"
    (ws / ".claude" / "hooks").mkdir(parents=True)
    (ws / "directives" / "infrastructure").mkdir(parents=True)
    (ws / "directives" / "infrastructure" / "brain.md").write_text("x")
    (ws / "scripts" / "global_layer").mkdir(parents=True)
    shutil.copy(GL / "dispatch_run.py", ws / "scripts" / "global_layer" / "dispatch_run.py")
    for name, body in HOOKS.items():
        (ws / ".claude" / "hooks" / name).write_text(body)
    (ws / ".claude" / "settings.json").write_text(json.dumps(_settings()))
    proj = tmp_path / "elsewhere"
    proj.mkdir()
    search = tmp_path / "search"
    search.mkdir()
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GJ_", "CLAUDE_", "HANDOFF_"))}
    e.update(HOME=str(home), GJ_SEARCH_ROOT=str(search), CLAUDE_PROJECT_DIR=str(proj), GJ_WORKSPACE=str(ws))
    return {"home": home, "ws": ws, "proj": proj, "search": search, "env": e, "tmp": tmp_path}


def run(script: Path, event: str, payload: dict, env: dict, timeout: float = 30):
    t0 = time.monotonic()
    p = subprocess.run(["bash", str(script), event], input=json.dumps(payload), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, timeout=timeout)
    return p.returncode, p.stdout, p.stderr, time.monotonic() - t0


D = GL / "dispatch.sh"


# ---------- dispatcher: workspace found ----------

def test_session_start_runs_repo_hooks_and_merges_context(env):
    rc, out, _, _ = run(D, "SessionStart", {"session_id": "s", "source": "startup"}, env["env"])
    assert rc == 0
    o = json.loads(out)
    ctx = o["hookSpecificOutput"]["additionalContext"]
    assert o["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert "plain-A" in ctx and "top-ctx" in ctx  # plain text folded in, top-level context normalised


def test_env_and_project_dir_propagate_and_timeout_is_non_blocking(env):
    rc, out, err, secs = run(D, "UserPromptSubmit", {"session_id": "s", "prompt": "hi"}, env["env"])
    assert rc == 0, err
    assert f"HT=123456 PD={env['ws']} GL=1" in out  # repo env (not user env) + CLAUDE_PROJECT_DIR = workspace
    assert "never" not in out and "timed out" in err and secs < 4  # slow hook killed at its 1 s timeout


def test_exit2_blocks_and_matcher_filters(env):
    rc, out, err, _ = run(D, "PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, env["env"])
    assert rc == 2 and "nope from exit2" in err and out == ""
    rc, out, _, _ = run(D, "PreToolUse", {"tool_name": "mcp__x__send"}, env["env"])
    o = json.loads(out)["hookSpecificOutput"]
    assert rc == 0 and o["permissionDecision"] == "deny" and o["permissionDecisionReason"] == "denied by test"
    rc, out, err, _ = run(D, "PreToolUse", {"tool_name": "Read"}, env["env"])
    assert (rc, out) == (0, "")
    rc, out, _, _ = run(D, "PreToolUse", {"tool_name": "BashOutput"}, env["env"])  # exact-name matcher
    assert (rc, out) == (0, "")


def test_stop_json_block_propagates(env):
    rc, out, _, _ = run(D, "Stop", {"session_id": "s"}, env["env"])
    o = json.loads(out)
    assert rc == 0 and o["decision"] == "block" and o["reason"] == "r1"


def test_async_hook_not_awaited_but_runs(env):
    rc, out, _, _ = run(D, "PostToolUse", {"tool_name": "Write", "tool_input": {"file_path": "x"}}, env["env"])
    assert (rc, out) == (0, "")
    f = env["ws"] / "async_ran.json"
    for _ in range(50):
        if f.exists() and f.read_text():
            break
        time.sleep(0.1)
    assert json.loads(f.read_text())["tool_name"] == "Write"


def test_noop_inside_workspace(env):
    e = dict(env["env"], CLAUDE_PROJECT_DIR=str(env["ws"]))
    for ev in ("SessionStart", "UserPromptSubmit", "Stop", "PreToolUse"):
        rc, out, err, secs = run(D, ev, {"tool_name": "Bash", "session_id": "s"}, e)
        assert (rc, out, err) == (0, "", "") and secs < 0.3


def test_kill_switch(env):
    e = dict(env["env"], GJ_GLOBAL_LAYER_OFF="1")
    e.pop("GJ_WORKSPACE")
    for ev in ("SessionStart", "UserPromptSubmit", "Stop"):
        assert run(D, ev, {"session_id": "s"}, e)[:2] == (0, "")


def test_recorded_path_is_last_resort(env):
    e = dict(env["env"])
    e.pop("GJ_WORKSPACE")
    gl = env["home"] / ".claude" / "global_layer"
    gl.mkdir(parents=True)
    (gl / "workspace_path").write_text(str(env["ws"]) + "\r\n")
    rc, out, _, _ = run(D, "Stop", {"session_id": "s"}, e)
    assert json.loads(out)["reason"] == "r1"


def test_search_root_children_found(env):
    e = dict(env["env"])
    e.pop("GJ_WORKSPACE")
    shutil.copytree(env["ws"], env["search"] / "some-worktree")
    rc, out, _, _ = run(D, "Stop", {"session_id": "s"}, e)
    assert json.loads(out)["decision"] == "block"


# ---------- dispatcher: no workspace ----------

def _no_ws(env):
    e = dict(env["env"])
    e.pop("GJ_WORKSPACE")
    return e


@pytest.mark.parametrize("script", [D, "bootstrap"])
def test_no_workspace_attach_then_block(env, script):
    if script == "bootstrap":
        assert run_cloud_setup(env["home"])[0] == 0
        script = env["home"] / ".claude" / "global_layer" / "dispatch.sh"
    e = _no_ws(env)
    rc, out, _, secs = run(script, "SessionStart", {"session_id": "s1"}, e)
    o = json.loads(out)
    assert rc == 0 and "WORKSPACE NOT ATTACHED" in o["hookSpecificOutput"]["additionalContext"]
    assert "add_repo" in o["systemMessage"] and "register_repo_root" in o["systemMessage"] and secs < 0.3
    rc, out, _, _ = run(script, "UserPromptSubmit", {"session_id": "s1", "prompt": "do the task"}, e)
    assert "WORKSPACE NOT ATTACHED" in json.loads(out)["hookSpecificOutput"]["additionalContext"]  # first: context
    rc, out, _, _ = run(script, "UserPromptSubmit", {"session_id": "s1", "prompt": "do the task"}, e)
    assert json.loads(out)["decision"] == "block"  # later prompts held
    rc, out, _, _ = run(script, "UserPromptSubmit", {"session_id": "s1", "prompt": "attach the workspace"}, e)
    assert "hookSpecificOutput" in json.loads(out)  # escape hatch, never a deadlock
    rc, out, _, _ = run(script, "Stop", {"session_id": "s1", "stop_hook_active": False}, e)
    assert json.loads(out)["decision"] == "block"
    assert run(script, "Stop", {"session_id": "s1", "stop_hook_active": True}, e)[:2] == (0, "")
    assert run(script, "PreToolUse", {"tool_name": "Bash"}, e)[:2] == (0, "")
    assert run(script, "UserPromptSubmit", {"session_id": "s2", "prompt": "x"}, dict(e, GJ_GLOBAL_LAYER_OFF="1"))[:2] \
        == (0, "")


# ---------- merge unit ----------

def test_merge_rules():
    assert dr.merge("Stop", [(0, "a", ""), (0, "b", "")]) == (0, "a\n\nb\n", "")
    assert dr.merge("Stop", [(1, "x", "boom")])[0] == 1
    assert dr.merge("Stop", [(1, "", "boom"), (0, "ok", "")])[:2] == (0, "ok\n")
    code, out, _ = dr.merge("PreToolUse", [
        (0, json.dumps({"hookSpecificOutput": {"permissionDecision": "allow"}}), ""),
        (0, json.dumps({"hookSpecificOutput": {"permissionDecision": "ask", "permissionDecisionReason": "q"}}), ""),
    ])
    assert json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "ask"
    code, out, _ = dr.merge("UserPromptSubmit", [(0, json.dumps({"decision": "block", "reason": "r"}), ""),
                                                 (0, "ctx", ""), (0, json.dumps({"continue": False}), "")])
    o = json.loads(out)
    assert o["decision"] == "block" and o["continue"] is False and o["hookSpecificOutput"]["additionalContext"] == "ctx"
    assert dr.merge("Stop", [(0, "{}", ""), (2, "", "stop!")]) == (2, "", "stop!")


def test_matcher_semantics():
    assert dr.matcher_ok("Edit|Write", "Write") and not dr.matcher_ok("Edit|Write", "WriteX")
    assert dr.matcher_ok("mcp__.*", "mcp__a__b") and dr.matcher_ok(None, "x") and dr.matcher_ok("*", "x")
    assert dr.matcher_ok("mcp__.*[Gg]mail.*__(create_draft|update_draft)", "mcp__Gmail__create_draft")


# ---------- generator ----------

def test_generator_covers_every_repo_event_and_matcher():
    repo = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    gen = bus.generate(repo)
    assert set(gen["hooks"]) == set(repo["hooks"])
    assert gen["env"] == {k: repo["env"][k] for k in ("HANDOFF_TOKENS", "CLAUDE_CODE_AUTO_COMPACT_WINDOW")}
    assert gen["env"]["HANDOFF_TOKENS"] == "160000"
    for ev, groups in repo["hooks"].items():
        user_m = gen["hooks"][ev][0].get("matcher")
        for g in groups:  # every tool name the repo matches must also reach the dispatcher
            m = g.get("matcher")
            assert m is None or user_m is None or m in user_m or all(p in user_m.split("|") for p in m.split("|"))
        slowest = max(int(h.get("timeout") or 60) for g in groups for h in g["hooks"] if not h.get("async"))
        assert gen["hooks"][ev][0]["hooks"][0]["timeout"] > slowest


def test_committed_user_settings_in_sync():
    p = subprocess.run([sys.executable, str(GL / "build_user_settings.py"), "--check", str(GL / "settings.user.json")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout


# ---------- installer ----------

def _install(env, extra=None):
    e = dict(env["env"], GJ_WORKSPACE=str(ROOT), **(extra or {}))
    return subprocess.run(["bash", str(GL / "install.sh")], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=e, timeout=60)


def test_install_merges_and_is_idempotent(env):
    cfg = env["home"] / ".claude"
    cfg.mkdir()
    user = {"theme": "dark", "env": {"FOO": "1", "HANDOFF_TOKENS": "999"},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}],
                      "Notification": [{"hooks": [{"type": "command", "command": "echo n"}]}]}}
    (cfg / "settings.json").write_text(json.dumps(user))
    p = _install(env)
    assert p.returncode == 0, p.stderr
    s = json.loads((cfg / "settings.json").read_text())
    assert s["theme"] == "dark" and s["env"]["FOO"] == "1" and s["env"]["HANDOFF_TOKENS"] == "160000"
    assert s["hooks"]["Stop"][0]["hooks"][0]["command"] == "echo mine" and "Notification" in s["hooks"]
    ours = [h for gs in s["hooks"].values() for g in gs for h in g["hooks"] if "global_layer/dispatch.sh" in h["command"]]
    assert len(ours) == len(json.loads((ROOT / ".claude" / "settings.json").read_text())["hooks"])
    gl = cfg / "global_layer"
    assert (gl / "dispatch.sh").read_bytes() == (GL / "dispatch.sh").read_bytes()
    assert (gl / "workspace_path").read_text().strip() == str(ROOT)
    want = subprocess.run(["bash", str(GL / "version.sh"), str(ROOT)], capture_output=True, text=True).stdout.strip()
    assert (gl / "VERSION").read_text().strip() == want and want
    before = (cfg / "settings.json").read_text()
    p2 = _install(env)
    assert "unchanged" in p2.stdout and (cfg / "settings.json").read_text() == before
    assert len(list(cfg.glob("settings.json.bak-*"))) == 1  # one backup, from the first (changing) run


def test_install_refuses_to_clobber_invalid_json(env):
    cfg = env["home"] / ".claude"
    cfg.mkdir()
    (cfg / "settings.json").write_text("{not json")
    p = _install(env)
    assert p.returncode != 0 and (cfg / "settings.json").read_text() == "{not json"


def test_session_start_self_heals_global_layer(env):
    """The repo's own SessionStart hook installs the layer into a fresh HOME; then the dispatcher runs it from outside."""
    e = dict(env["env"], CLAUDE_PROJECT_DIR=str(ROOT))
    p = subprocess.run(["bash", str(ROOT / ".claude" / "hooks" / "session-start.sh")], input="{}", capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=e, timeout=60)
    assert p.returncode == 0
    gl = env["home"] / ".claude" / "global_layer"
    assert (gl / "VERSION").exists() and (gl / "dispatch.sh").exists()
    e2 = dict(env["env"], GJ_WORKSPACE=str(ROOT))
    rc, out, _, _ = run(gl / "dispatch.sh", "SessionStart", {"session_id": "s", "source": "startup"}, e2, timeout=90)
    assert rc == 0 and "Workspace status" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


# ---------- cloud setup ----------

def run_cloud_setup(home: Path):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GJ_", "CLAUDE_"))}
    e["HOME"] = str(home)
    p = subprocess.run(["bash", str(GL / "cloud_setup.sh")], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=e, timeout=30)
    return p.returncode, p.stdout + p.stderr


def test_cloud_setup_limits():
    raw = (GL / "cloud_setup.sh").read_bytes()
    lines = raw.decode("utf-8").split("\n")
    assert len(lines) <= 100 and max(len(x.encode("utf-8")) for x in lines) <= 200
    assert b"\r" not in raw and b"\t" not in raw


def test_cloud_setup_matches_generator_and_converges(env):
    home = env["home"]
    (home / ".claude").mkdir()
    (home / ".claude" / "settings.json").write_text(json.dumps({"model": "m", "env": {"A": "1"}}))
    rc, out = run_cloud_setup(home)
    assert rc == 0 and "updated" in out
    s = json.loads((home / ".claude" / "settings.json").read_text())
    d = str(home / ".claude" / "global_layer" / "dispatch.sh")
    gen = bus.generate(json.loads((ROOT / ".claude" / "settings.json").read_text()), d)
    assert s["hooks"] == gen["hooks"] and s["env"] == {"A": "1", **gen["env"]} and s["model"] == "m"
    assert "unchanged" in run_cloud_setup(home)[1]


def test_cloud_bootstrap_hands_over_to_repo_install(env):
    home = env["home"]
    assert run_cloud_setup(home)[0] == 0
    boot = home / ".claude" / "global_layer" / "dispatch.sh"
    e = dict(env["env"], GJ_WORKSPACE=str(ROOT))
    rc, out, err, _ = run(boot, "PreToolUse", {"tool_name": "Read"}, e, timeout=90)
    assert rc == 0, err
    gl = home / ".claude" / "global_layer"
    assert (gl / "VERSION").exists() and boot.read_bytes() == (GL / "dispatch.sh").read_bytes()
    s = json.loads((home / ".claude" / "settings.json").read_text())
    assert s["hooks"] == bus.generate(json.loads((ROOT / ".claude" / "settings.json").read_text()), str(boot))["hooks"]


# ---------- performance ----------

def test_performance_budget(env):
    """<300 ms when there is nothing to do: inside the repo, no matching hook, no workspace."""
    cases = [
        (dict(env["env"], CLAUDE_PROJECT_DIR=str(env["ws"])), "UserPromptSubmit", {}),
        (env["env"], "PreToolUse", {"tool_name": "Read"}),
        (_no_ws(env), "PreToolUse", {"tool_name": "Bash"}),
        (_no_ws(env), "SessionStart", {}),
    ]
    for e, ev, payload in cases:
        best = min(run(D, ev, payload, e)[3] for _ in range(3))
        assert best < 0.3, (ev, best)


# ---------- handoff opens the new session WITH the repo ----------

def test_handoff_creates_session_with_repo(monkeypatch):
    sys.path.insert(0, str(ROOT))
    from execution.infrastructure import context_handoff as ch
    a = ch.session_args("infra/x")
    assert a == {"source_url": "https://github.com/dmazumdar186/deb-antigravity-claude-workspace",
                 "source_revision": "infra/x"}
    text = ch.instructions(101.0)
    assert "source_url=" in text and "source_revision=" in text and "git push -u origin" in text
