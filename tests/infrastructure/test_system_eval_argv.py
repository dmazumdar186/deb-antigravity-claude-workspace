"""system_eval.py runs every command as an argv list without a shell, and fails closed.

Regression for the SAST shell-handling fix: hostile characters in a path or argument must reach the
program as one literal argv element; registry commands that need shell syntax are refused (FAIL,
never n/a); a missing executable scores FAIL (rc 127), never n/a.
"""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "execution" / "infrastructure" / "system_eval.py"
HOSTILE = "dir with space/a; touch PWNED && echo $(id) `id`.py"


@pytest.fixture()
def se():
    spec = importlib.util.spec_from_file_location("system_eval_argv_under_test", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def calls(monkeypatch):
    seen = []

    def fake_run(args, **kwargs):
        seen.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="3 passed", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return seen


def _assert_no_shell(args, kwargs):
    assert isinstance(args, list), f"command passed as a string: {args!r}"
    assert not kwargs.get("shell"), "shell must be falsy"


def test_git_last_commit_passes_hostile_path_as_one_literal_arg(se, calls):
    se._git_last_commit(HOSTILE)
    args, kwargs = calls[-1]
    _assert_no_shell(args, kwargs)
    assert args[-1] == HOSTILE
    assert args[-2] == "--"
    assert [Path(args[0]).stem.lower(), *args[1:-1]] == ["git", "log", "-1", "--format=%cI", "--"]


def test_py_compile_passes_hostile_path_as_one_literal_arg(se, calls, monkeypatch):
    monkeypatch.setattr(se.shutil, "which", lambda name: None)  # force the py_compile branch (no ruff)
    se.lens_code_health([Path(HOSTILE)], 30)
    args, kwargs = calls[-1]
    _assert_no_shell(args, kwargs)
    assert args == ["python3", "-m", "py_compile", HOSTILE]


def test_registry_command_builds_expected_argv(se, calls):
    spec = {"algorithm": {"command": "python3 -m pytest tests/a.py tests/b.py -q -p no:cacheprovider"}}
    out = se.lens_algorithm(spec, 30)
    args, kwargs = calls[-1]
    _assert_no_shell(args, kwargs)
    assert [Path(args[0]).stem.lower(), *args[1:]] == [
        "python3", "-m", "pytest", "tests/a.py", "tests/b.py", "-q", "-p", "no:cacheprovider"]
    assert out["score"] == 5


@pytest.mark.parametrize("cmd", [
    "python3 -m pytest x.py; touch PWNED",
    "python3 -m pytest x.py && touch PWNED",
    "python3 -m pytest $(touch PWNED)",
    "python3 -m pytest `touch PWNED`",
    "python3 -m pytest x.py | tee out",
    "python3 -m pytest x.py > out",
])
def test_registry_command_with_shell_syntax_fails_closed(se, calls, cmd):
    out = se.lens_algorithm({"algorithm": {"command": cmd}}, 30)
    assert calls == [], "a command needing a shell must not be executed at all"
    assert out["score"] == 0, "refused command must score FAIL, never n/a"
    data = se.lens_data({"data": {"commands": {"c": cmd}}}, 30)
    assert calls == []
    assert data["metrics"]["checks"]["c"] is False


def test_missing_executable_scores_fail_not_na(se, monkeypatch):
    def boom(args, **kwargs):
        raise FileNotFoundError(2, "No such file", args[0])

    monkeypatch.setattr(subprocess, "run", boom)
    out = se.lens_algorithm({"algorithm": {"command": "no-such-tool-xyz --run"}}, 30)
    assert out["score"] == 0 and out["metrics"]["rc"] == 127
    data = se.lens_data({"data": {"commands": {"c": "no-such-tool-xyz"}}}, 30)
    assert data["metrics"]["checks"]["c"] is False


def test_every_tracked_registry_command_still_runs_unchanged(se, calls):
    reg = json.loads((ROOT / "config" / "system_eval.json").read_text(encoding="utf-8"))
    cmds = []
    for spec in reg["systems"].values():
        cmds += list(spec.get("data", {}).get("commands", {}).values())
        if spec.get("algorithm", {}).get("command"):
            cmds.append(spec["algorithm"]["command"])
    assert cmds
    for cmd in cmds:
        res = se._run_config_cmd(cmd, 30)
        assert res.get("note") != "refused", cmd
        args, kwargs = calls[-1]
        _assert_no_shell(args, kwargs)
        assert [Path(args[0]).stem.lower(), *args[1:]] == cmd.split()
