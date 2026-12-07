"""Global (user-level) hook layer: scripts/global_layer/ (directives/infrastructure/global_layer.md).

Every test runs with a temp HOME, temp workspaces and a temp cwd (pytest tmp_path); nothing touches the real ~/.claude
and nothing is written outside the temp dirs.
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
                {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/vctx.sh"'}]},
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
    "vctx.sh": ('cat >/dev/null; echo \'{"hookSpecificOutput": {"hookEventName": "Stop", '
                '"additionalContext": "verdict table owed"}}\'\n'),
}


@pytest.fixture
def env(tmp_path):
    """Temp HOME, empty search root, synthetic workspace, unrelated project dir."""
    home = tmp_path / "home"
    home.mkdir()
    ws = tmp_path / "ws"
    (ws / ".git").mkdir(parents=True)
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
                       encoding="utf-8", errors="replace", env=env, timeout=timeout, cwd=env["HOME"])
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
    assert gen["env"]["HANDOFF_TOKENS"] == "170000"
    for ev, groups in repo["hooks"].items():
        user_m = gen["hooks"][ev][0].get("matcher")
        for g in groups:  # every tool name the repo matches must also reach the dispatcher
            m = g.get("matcher")
            assert m is None or user_m is None or m in user_m or all(p in user_m.split("|") for p in m.split("|"))
        slowest = max(int(h.get("timeout") or 600) for g in groups for h in g["hooks"] if not h.get("async"))
        assert gen["hooks"][ev][0]["hooks"][0]["timeout"] > slowest


def test_committed_user_settings_in_sync():
    p = subprocess.run([sys.executable, str(GL / "build_user_settings.py"), "--check", str(GL / "settings.user.json")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout


# ---------- installer ----------

def _install(env, extra=None):
    e = dict(env["env"], GJ_WORKSPACE=str(ROOT), **(extra or {}))
    return subprocess.run(["bash", str(GL / "install.sh")], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env=e, timeout=60, cwd=str(env["home"]))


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
    assert s["theme"] == "dark" and s["env"]["FOO"] == "1" and s["env"]["HANDOFF_TOKENS"] == "170000"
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
    assert [b.name for b in cfg.glob("settings.json.bak*")] == ["settings.json.bak"]
    assert json.loads((cfg / "settings.json.bak").read_text()) == user  # the pre-install file
    (cfg / "settings.json").write_text(json.dumps(dict(user, theme="light")))
    assert _install(env).returncode == 0
    assert [b.name for b in cfg.glob("settings.json.bak*")] == ["settings.json.bak"]  # overwritten, never piled up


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
                       text=True, encoding="utf-8", errors="replace", env=e, timeout=60, cwd=str(env["home"]))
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
                       errors="replace", env=e, timeout=30, cwd=str(home))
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
    # the bootstrap registers the dispatcher only; pushback/cost_ledger arrive with install.sh once the repo attaches
    gen["hooks"] = {e: [g for g in gs if not any(o in g["hooks"][0]["command"] for o in bus.OURS[1:])]
                    for e, gs in gen["hooks"].items()}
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


# ================= round-1 audit findings (each test failed on b98164fc) =================

def _hso(ctx: str, event: str = "Stop") -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": ctx}})


def _mkws(path: Path, tag: str, branch: str | None = None, layer: bool = False) -> Path:
    """A checkout whose Stop hook blocks with reason=<tag>, so tests can see WHICH checkout ran."""
    (path / ".claude" / "hooks").mkdir(parents=True)
    (path / "directives" / "infrastructure").mkdir(parents=True)
    (path / "directives" / "infrastructure" / "brain.md").write_text("x")
    (path / ".claude" / "hooks" / "brain.sh").write_text("exit 0\n")
    (path / ".claude" / "hooks" / "tag.sh").write_text(
        "cat >/dev/null; echo '{\"decision\": \"block\", \"reason\": \"%s\"}'\n" % tag)
    (path / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/tag.sh"'}]}]}}))
    if layer:
        shutil.copytree(GL, path / "scripts" / "global_layer", ignore=shutil.ignore_patterns("__pycache__"))
    if branch:
        subprocess.run(["git", "init", "-q", "-b", branch, str(path)], check=True, capture_output=True)
    else:
        (path / ".git").mkdir()
    return path


def _reason(out: str) -> str:
    return json.loads(out)["reason"]


# ---- F1 (HIGH): additionalContext on Stop/SubagentStop kept; nothing dropped silently ----

def test_f1_stop_and_subagentstop_additional_context_kept(env):
    for ev in ("Stop", "SubagentStop"):
        code, out, _ = dr.merge(ev, [(0, _hso("v1", ev), ""), (0, json.dumps({"decision": "block", "reason": "r"}), "")])
        o = json.loads(out)
        assert o["hookSpecificOutput"]["additionalContext"] == "v1" and o["decision"] == "block"
        assert o["hookSpecificOutput"]["hookEventName"] == ev
        assert dr.merge(ev, [(0, _hso("solo", ev), ""), (0, "", "")])[1] == _hso("solo", ev) + "\n"
    rc, out, _, _ = run(D, "Stop", {"session_id": "s"}, env["env"])  # end to end: verdict-table-check style hook
    assert json.loads(out)["hookSpecificOutput"]["additionalContext"] == "verdict table owed"


def test_f1_unknown_fields_pass_through_and_drops_are_logged():
    odd = json.dumps({"futureField": {"x": 1}, "hookSpecificOutput": {"hookEventName": "Stop", "newThing": 2}})
    assert dr.merge("Stop", [(0, odd, ""), (1, "", "")])[1] == odd + "\n"  # lone producer: verbatim
    code, out, err = dr.merge("PostToolUse", [(0, json.dumps({"k": 1}), ""), (0, json.dumps({"k": 2}), "")])
    assert json.loads(out)["k"] == 1 and "dropped" in err and "k" in err
    code, out, err = dr.merge("Stop", [(0, json.dumps({"decision": "block", "reason": "r"}), ""), (0, "plain", "")])
    assert "dropped" in err and "plain stdout" in err


# ---- F2: one exit-2 child no longer erases the others' output ----

def test_f2_exit2_keeps_other_hooks_context():
    code, out, _ = dr.merge("UserPromptSubmit", [(2, "", "held by gate"), (0, _hso("brain lessons", "UserPromptSubmit"), "")])
    o = json.loads(out)
    assert code == 0 and o["decision"] == "block" and o["reason"] == "held by gate"
    assert o["hookSpecificOutput"]["additionalContext"] == "brain lessons"
    code, out, _ = dr.merge("PreToolUse", [(0, _hso("ctx", "PreToolUse"), ""), (2, "", "nope")])
    h = json.loads(out)["hookSpecificOutput"]
    assert (h["permissionDecision"], h["permissionDecisionReason"], h["additionalContext"]) == ("deny", "nope", "ctx")
    code, out, _ = dr.merge("SessionStart", [(2, "", "warn user"), (0, "status", "")])
    o = json.loads(out)
    assert code == 0 and o["systemMessage"] == "warn user" and o["hookSpecificOutput"]["additionalContext"] == "status"
    assert dr.merge("PreToolUse", [(2, "", "only"), (0, "", "")]) == (2, "", "only")  # alone: exactly one hook's exit 2


# ---- F3: bootstrap checkout detection and iteration ----

def test_f3_bootstrap_rejects_non_git_root_and_empty(env):
    assert run_cloud_setup(env["home"])[0] == 0
    boot = env["home"] / ".claude" / "global_layer" / "dispatch.sh"
    nogit = env["search"] / "deb-antigravity-claude-workspace"
    shutil.copytree(env["ws"], nogit)
    shutil.rmtree(nogit / ".git")
    for gw in ("", "/", str(nogit)):
        e = dict(_no_ws(env), GJ_WORKSPACE=gw)
        rc, out, _, _ = run(boot, "SessionStart", {"session_id": "s", "source": "startup"}, e)
        assert rc == 0 and "WORKSPACE NOT ATTACHED" in json.loads(out)["systemMessage"], gw


def test_f3_bootstrap_tries_every_candidate(env):
    assert run_cloud_setup(env["home"])[0] == 0
    gl = env["home"] / ".claude" / "global_layer"
    boot = gl / "dispatch.sh"
    _mkws(env["search"] / "a-old", "old")  # pre-layer checkout first in glob order
    e = _no_ws(env)
    rc, out, _, _ = run(boot, "SessionStart", {"session_id": "s", "source": "startup"}, e)
    o = json.loads(out)
    assert "TOO OLD" in o["systemMessage"] and "a-old" in o["hookSpecificOutput"]["additionalContext"]  # never silent
    _mkws(env["search"] / "b-new", "new", layer=True)
    rc, out, err, _ = run(boot, "Stop", {"session_id": "s"}, e, timeout=90)
    assert rc == 0 and _reason(out) == "new", err  # did not stop at a-old
    assert (gl / "VERSION").exists() and boot.read_bytes() == (GL / "dispatch.sh").read_bytes()


# ---- F4: checkout preference, worktrees excluded, never downgrade ----

def test_f4_checkout_preference(env):
    s = env["search"]
    canon = _mkws(s / "deb-antigravity-claude-workspace", "canon")
    rec = _mkws(env["tmp"] / "recorded", "recorded")
    cw = _mkws(env["tmp"] / "cwdws", "cwd")
    (cw / "sub").mkdir()
    gl = env["home"] / ".claude" / "global_layer"
    gl.mkdir(parents=True)
    (gl / "workspace_path").write_text(str(rec) + "\n")
    e = _no_ws(env)
    assert _reason(run(D, "Stop", {"session_id": "s", "cwd": str(cw / "sub")}, e)[1]) == "cwd"
    assert _reason(run(D, "Stop", {"session_id": "s", "cwd": str(env["tmp"])}, e)[1]) == "recorded"
    (gl / "workspace_path").write_text(str(canon / ".claude" / "worktrees" / "agent-x") + "\n")
    _mkws(canon / ".claude" / "worktrees" / "agent-x", "worktree")
    assert _reason(run(D, "Stop", {"session_id": "s"}, e)[1]) == "canon"  # worktrees never chosen
    assert _reason(run(D, "Stop", {"session_id": "s"}, dict(e, GJ_WORKSPACE=str(canon / ".claude" / "worktrees" /
                                                                                   "agent-x")))[1]) == "canon"


def test_f4_others_prefer_main(env):
    _mkws(env["search"] / "a-feature", "feature", branch="feature")
    _mkws(env["search"] / "b-main", "main", branch="main")
    assert _reason(run(D, "Stop", {"session_id": "s"}, _no_ws(env))[1]) == "main"


def _commit(ws: Path, epoch: int) -> None:
    g = ["git", "-C", str(ws), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    subprocess.run(g + ["add", "-A"], check=True, capture_output=True)
    e = dict(os.environ, GIT_COMMITTER_DATE=f"{epoch} +0000", GIT_AUTHOR_DATE=f"{epoch} +0000")
    subprocess.run(g + ["commit", "-q", "-m", "x"], check=True, capture_output=True, env=e)


def _newer(ws, have, frm=""):
    return subprocess.run(["bash", str(GL / "version.sh"), "--newer", str(ws), have, frm], capture_output=True,
                          cwd=str(ws)).returncode == 0


def test_f4_version_stamp_orders_and_never_downgrades(env):
    a = _mkws(env["tmp"] / "a", "a", branch="main", layer=True)
    b = _mkws(env["tmp"] / "b", "b", branch="main", layer=True)
    _commit(a, 1_800_000_000)
    _commit(b, 1_700_000_000)
    va = subprocess.run(["bash", str(GL / "version.sh"), str(a)], capture_output=True, text=True).stdout.strip()
    assert va.startswith("1800000000.")
    assert _newer(b, "") and _newer(b, "0123456789abcdef")  # nothing installed / old hash-only stamp
    assert not _newer(b, va, str(a)) and _newer(a, "1700000000.x", str(b))
    assert not _newer(a, va, str(a))  # same stamp: no reinstall
    (a / "scripts" / "global_layer" / "install.sh").write_text("# local edit\n", encoding="utf-8")
    assert _newer(a, va, str(a)) and not _newer(a, va, str(b))  # same epoch: only the installed checkout re-installs
    # dispatcher: an older checkout never reinstalls over a newer layer
    gl = env["home"] / ".claude" / "global_layer"
    gl.mkdir(parents=True)
    (gl / "VERSION").write_text("9999999999.ffff\n")
    rc, out, _, _ = run(D, "Stop", {"session_id": "s"}, dict(env["env"], GJ_WORKSPACE=str(b)))
    assert _reason(out) == "b"
    time.sleep(1.5)
    assert (gl / "VERSION").read_text() == "9999999999.ffff\n" and not (gl / "dispatch.sh").exists()


# ---- F5: unattached mode ----

@pytest.mark.parametrize("script", [D, "bootstrap"])
def test_f5_unattached_escape_stop_once_and_off_file(env, script):
    if script == "bootstrap":
        assert run_cloud_setup(env["home"])[0] == 0
        script = env["home"] / ".claude" / "global_layer" / "dispatch.sh"
    e = _no_ws(env)
    assert "hookSpecificOutput" in json.loads(run(script, "UserPromptSubmit", {"session_id": "q", "prompt": "hi"}, e)[1])
    sneaky = {"session_id": "q", "prompt": "do the task", "cwd": "/home/attach", "transcript_path": "/x/clone.jsonl"}
    assert json.loads(run(script, "UserPromptSubmit", sneaky, e)[1])["decision"] == "block"  # only the prompt counts
    assert json.loads(run(script, "Stop", {"session_id": "q", "stop_hook_active": False}, e)[1])["decision"] == "block"
    assert run(script, "Stop", {"session_id": "q", "stop_hook_active": False}, e)[:2] == (0, "")  # once per session
    assert json.loads(run(script, "Stop", {"session_id": "q2", "stop_hook_active": False}, e)[1])["decision"] == "block"
    (env["home"] / ".claude" / "global_layer").mkdir(parents=True, exist_ok=True)
    (env["home"] / ".claude" / "global_layer" / "OFF").write_text("")
    for ev in ("SessionStart", "UserPromptSubmit", "Stop"):
        assert run(script, ev, {"session_id": "q3", "prompt": "x"}, e)[:2] == (0, "")


# ---- F6: PreToolUse permission precedence ----

def test_f6_pretooluse_block_becomes_deny_and_precedence():
    def perm(*objs):
        return json.loads(dr.merge("PreToolUse", [(0, json.dumps(o), "") for o in objs])[1])["hookSpecificOutput"]
    allow = {"hookSpecificOutput": {"permissionDecision": "allow"}}
    h = perm({"decision": "block", "reason": "gate says no"}, allow)
    assert h["permissionDecision"] == "deny" and h["permissionDecisionReason"] == "gate says no"
    assert perm(allow, {"hookSpecificOutput": {"permissionDecision": "defer"}})["permissionDecision"] == "defer"
    assert perm({"hookSpecificOutput": {"permissionDecision": "defer"}},
                {"hookSpecificOutput": {"permissionDecision": "ask"}})["permissionDecision"] == "ask"
    lone = json.loads(dr.merge("PreToolUse", [(0, json.dumps({"decision": "block", "reason": "r"}), "")])[1])
    assert lone["hookSpecificOutput"]["permissionDecision"] == "deny" and "decision" not in lone


# ---- F7: context handoff on a detached HEAD ----

def test_f7_handoff_detached_head_branch_agrees(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    from execution.infrastructure import context_handoff as ch
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
    (repo / "f").write_text("x")
    _commit(repo, 1_750_000_000)
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True,
                         text=True).stdout.strip()
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "--detach"], check=True, capture_output=True)
    monkeypatch.setattr(ch, "ROOT", repo)
    monkeypatch.setattr(ch, "HANDOFF_DIR", repo / ".tmp" / "handoff")
    want = f"claude/handoff-{sha}"
    a = ch.session_args(create=True)
    assert a["source_revision"] == want
    text = ch.instructions(101.0)
    assert f'source_revision="{want}"' in text and f"git push -u origin {want}" in text
    assert subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", f"refs/heads/{want}"],
                          capture_output=True).returncode == 0


# ---- F8: timeouts, JSON escaping, no python ----

def test_f8_default_timeout_and_budget(env):
    assert dr.DEFAULT_TIMEOUT == 600 and bus.DEFAULT_TIMEOUT == 600  # Claude Code: 600 s for command hooks
    ws = env["ws"]
    (ws / ".claude" / "hooks" / "hang.sh").write_text("sleep 30; echo never\n")
    s = json.loads((ws / ".claude" / "settings.json").read_text())
    s["hooks"]["Notification"] = [{"hooks": [{"type": "command", "command": 'bash "$CLAUDE_PROJECT_DIR/.claude/hooks/hang.sh"',
                                              "timeout": 60}]}]
    (ws / ".claude" / "settings.json").write_text(json.dumps(s))
    cfg = env["home"] / ".claude"
    cfg.mkdir()
    (cfg / "settings.json").write_text(json.dumps({"hooks": {"Notification": [{"hooks": [
        {"type": "command", "command": 'bash "/x/global_layer/dispatch.sh" Notification', "timeout": 5}]}]}}))
    rc, out, err, secs = run(D, "Notification", {"session_id": "s"}, env["env"])
    assert secs < 4.5 and "never" not in out and "timed out" in err  # child capped by the dispatcher's 5 s budget


def test_f8_unattached_output_is_valid_json_for_odd_paths(env):
    odd = env["tmp"] / 'se"ar\\ch'
    odd.mkdir()
    e = dict(_no_ws(env), GJ_SEARCH_ROOT=str(odd))
    o = json.loads(run(D, "SessionStart", {"session_id": "s"}, e)[1])
    assert str(odd) in o["hookSpecificOutput"]["additionalContext"]


def test_f8_no_python_warns_in_plain_text(env):
    bindir = env["tmp"] / "bin"
    bindir.mkdir()
    for tool in ("bash", "cat", "sed", "head", "tr", "uname", "git", "dirname"):
        w = shutil.which(tool)
        if w:
            (bindir / tool).symlink_to(w)
    for e in (_no_ws(env), env["env"]):
        rc, out, err, _ = run(D, "SessionStart", {"session_id": "s"}, dict(e, PATH=str(bindir)))
        assert rc == 0 and "WARNING" in out and "python3" in out


# ---- subdirectory of the workspace: in-repo, no double firing ----

def test_root_is_noop_but_subdirectory_runs_hooks(env):
    # CLI 2.1.337 loads projectSettings from the start cwd only: a root start already has the project hooks,
    # a subdirectory start has none, so the dispatcher must run them there (round-2 audit finding).
    e = dict(env["env"], CLAUDE_PROJECT_DIR=str(env["ws"]))
    for ev in ("SessionStart", "Stop", "UserPromptSubmit"):
        assert run(D, ev, {"session_id": "s"}, e)[:3] == (0, "", "")
    (env["ws"] / "execution" / "deep").mkdir(parents=True)
    e = dict(env["env"], CLAUDE_PROJECT_DIR=str(env["ws"] / "execution" / "deep"))
    rc, out, err, _ = run(D, "SessionStart", {"session_id": "s"}, e)
    assert rc == 0 and out.strip() != ""
    e = dict(_no_ws(env), CLAUDE_PROJECT_DIR="/")  # '/' is never a workspace (stub /.claude, /directives may exist)
    assert "WORKSPACE NOT ATTACHED" in run(D, "SessionStart", {"session_id": "s"}, e)[1]
