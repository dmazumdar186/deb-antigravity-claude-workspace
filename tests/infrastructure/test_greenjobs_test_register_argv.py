"""GreenJobs test_register.py runs test files as argv lists without a shell.

Regression for the SAST shell-handling fix: `cmd` is display text for the register; `argv` is what
runs, with each test path one literal argument even if it holds spaces, `;`, `&&`, `$(...)` or
backticks.
"""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "ops" / "test_register.py"
HOSTILE = "dir with space/test_a; touch PWNED && echo $(id) `id`.py"


@pytest.fixture()
def tr():
    spec = importlib.util.spec_from_file_location("greenjobs_test_register_argv_under_test", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def calls(monkeypatch):
    seen = []

    def fake_run(args, **kwargs):
        seen.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, stdout="2 passed", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return seen


def _norm(args):
    return [Path(args[0]).stem.lower(), *args[1:]]


def test_run_passes_hostile_arg_as_one_literal_element(tr, calls):
    code, _ = tr.run(["python3", "-m", "pytest", "-q", HOSTILE], tr.ROOT)
    args, kwargs = calls[-1]
    assert isinstance(args, list) and not kwargs.get("shell")
    assert args[-1] == HOSTILE and code == 0


def test_result_of_runs_argv_not_display_cmd(tr, calls):
    item = dict(key="x/test_a.py", kind="py", covered=True,
                cmd=f"python3 -m pytest -q tests/greenjobs_redesign/{HOSTILE}",
                argv=["python3", "-m", "pytest", "-q", f"tests/greenjobs_redesign/{HOSTILE}"],
                names=[], path=Path(HOSTILE))
    assert tr.result_of(item).startswith("PASS")
    args, kwargs = calls[-1]
    assert isinstance(args, list) and not kwargs.get("shell")
    assert args[-1] == f"tests/greenjobs_redesign/{HOSTILE}"


def test_nodejs_item_runs_in_js_dir_with_literal_filename(tr, calls):
    item = dict(key="js:x", kind="nodejs", covered=True, cmd="display only", argv=["node", "--test", "x"],
                names=[], path=Path("/some dir/a;b && $(id).test.js"))
    tr.result_of(item)
    args, kwargs = calls[-1]
    assert isinstance(args, list) and not kwargs.get("shell")
    assert _norm(args) == ["node", "--test", "a;b && $(id).test.js"]
    assert kwargs["cwd"] == tr.JS_SRC


def test_collect_builds_expected_argv_and_keeps_display_cmd(tr):
    items = tr.collect()
    assert items
    for it in items:
        assert isinstance(it["argv"], list)
        if it["kind"] == "py" and it["key"] != "test_build.py":
            assert it["argv"] == ["python3", "-m", "pytest", "-q", f"tests/greenjobs_redesign/{it['key']}"]
            assert it["cmd"] == " ".join(it["argv"])
        elif it["kind"] == "node":
            assert it["argv"] == ["node", "--no-warnings", "--test", f"tests/greenjobs_redesign/{it['key']}"]
            assert it["cmd"] == " ".join(it["argv"])
        elif it["kind"] == "nodejs":
            assert it["argv"] == ["node", "--test", it["path"].name]
            assert it["cmd"].startswith("cd deliverables/greenjobs_redesign_2026-09-22/src/js && node --test ")


def test_missing_executable_returns_127_not_crash(tr, monkeypatch):
    def boom(args, **kwargs):
        raise FileNotFoundError(2, "No such file", args[0])

    monkeypatch.setattr(subprocess, "run", boom)
    code, out = tr.run(["no-such-tool-xyz"], tr.ROOT)
    assert code == 127 and "not found" in out
