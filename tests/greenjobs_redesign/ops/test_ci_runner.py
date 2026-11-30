"""ci_runner.py: offline fakes for git, the suite, the status POST and Telegram (no network, no real suite)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import ci_runner as CI

SHA = "a" * 40


class FakeGit:
    """Records git calls; `fail` maps a git subcommand to a non-zero exit."""

    def __init__(self, sha: str = SHA, fail: set[str] | None = None):
        self.sha, self.fail, self.calls = sha, fail or set(), []

    def __call__(self, cmd, **kw):
        args = cmd[3:]  # strip "git -C ROOT"
        self.calls.append(args)
        if args[0] in self.fail or " ".join(args[:2]) in self.fail:
            return subprocess.CompletedProcess(cmd, 128, "", f"fatal: {args[0]} broke")
        if args[0] == "worktree" and args[1] == "add":
            Path(args[-2]).mkdir(parents=True, exist_ok=True)
        out = self.sha + "\n" if args[0] == "rev-parse" else ""
        return subprocess.CompletedProcess(cmd, 0, out, "")

    def removed(self) -> bool:
        return any(c[:3] == ["worktree", "remove", "--force"] for c in self.calls)

    def added(self) -> bool:
        return any(c[:2] == ["worktree", "add"] for c in self.calls)


GREEN = ["== 1/6 schema", "ok", "== 4/6 ops", "12 passed", "ALL GREEN"]
RED = [
    "== 1/6 schema",
    "ok",
    "== 4/6 ops: redirects",
    "FAILED tests/greenjobs_redesign/ops/test_x.py::test_y - AssertionError",
    "1 failed, 10 passed",
    "== 5/6 static",
    "not ok 3 - later failure",
    "RED",
]


def make(
    tmp_path,
    suite_result=(0, GREEN),
    git=None,
    status=(True, "accepted"),
    alert_ok=True,
):
    rec = {"suite": 0, "status": [], "alert": []}
    g = git or FakeGit()

    def suite(wt, py, timeout_s):
        rec["suite"] += 1
        rec["wt"], rec["timeout_s"] = wt, timeout_s
        assert wt.exists(), "suite must run inside the added worktree"
        if isinstance(suite_result, Exception):
            raise suite_result
        return suite_result

    def post(sha, state, desc):
        rec["status"].append((sha, state, desc))
        return status

    def alert(line, state_dir):
        rec["alert"].append(line)
        return alert_ok

    deps = CI.Deps(run=g, suite=suite, post_status=post, alert=alert)
    return deps, g, rec


def argv(tmp_path, *extra):
    return ["--state-dir", str(tmp_path / "ci"), *extra]


def ledger(tmp_path):
    return [
        json.loads(x)
        for x in (tmp_path / "ci" / "ledger.jsonl").read_text().splitlines()
    ]


def test_pass_writes_ledger_row_and_log(tmp_path, capsys):
    deps, g, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0
    rows = ledger(tmp_path)
    assert len(rows) == 1
    r = rows[0]
    assert r["sha"] == SHA and r["exit"] == 0 and r["summary"] == "ALL GREEN"
    assert {"started", "finished", "duration_s", "log", "status"} <= set(r)
    assert Path(r["log"]).read_text().splitlines()[-1] == "ALL GREEN"
    assert g.removed()
    assert rec["timeout_s"] == 20 * 60
    assert capsys.readouterr().out.startswith("pass: aaaaaaaaaaaa")


def test_tested_sha_is_noop_guard_fires(tmp_path, capsys):
    deps, g, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0
    capsys.readouterr()
    deps2, g2, rec2 = make(tmp_path)
    assert CI.main(argv(tmp_path), deps2) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == [
        f"no-op: {SHA[:12]} already tested (exit 0, {ledger(tmp_path)[0]['finished']})"
    ]
    assert rec2["suite"] == 0 and not g2.added()
    assert len(ledger(tmp_path)) == 1


def test_failed_sha_is_also_noop_but_force_retests(tmp_path):
    deps, _, _ = make(tmp_path, suite_result=(1, RED))
    assert CI.main(argv(tmp_path), deps) == 1
    deps2, _, rec2 = make(tmp_path)
    assert CI.main(argv(tmp_path), deps2) == 0 and rec2["suite"] == 0
    deps3, _, rec3 = make(tmp_path)
    assert CI.main(argv(tmp_path, "--force"), deps3) == 0 and rec3["suite"] == 1
    assert [r["exit"] for r in ledger(tmp_path)] == [1, 0]


def test_failure_names_first_failing_tier_and_test(tmp_path, capsys):
    deps, _, rec = make(tmp_path, suite_result=(1, RED))
    assert CI.main(argv(tmp_path), deps) == 1
    out = capsys.readouterr().out.strip()
    assert out == (
        "GreenJobs CI FAIL aaaaaaaaaaaa: tier 4/6: tests/greenjobs_redesign/ops/test_x.py::test_y"
    )
    assert ledger(tmp_path)[0]["summary"].startswith("tier 4/6: ")
    assert rec["alert"] == []  # alert is off by default


def test_alert_flag_sends_the_failure_line(tmp_path):
    deps, _, rec = make(tmp_path, suite_result=(1, RED))
    assert CI.main(argv(tmp_path, "--alert"), deps) == 1
    assert len(rec["alert"]) == 1 and rec["alert"][0].startswith("GreenJobs CI FAIL ")


def test_alert_not_sent_on_pass(tmp_path):
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path, "--alert"), deps) == 0 and rec["alert"] == []


def test_timeout_is_a_recorded_failure(tmp_path, capsys):
    deps, g, _ = make(tmp_path, suite_result=(None, ["== 3/6 worker"]))
    assert CI.main(argv(tmp_path, "--timeout-min", "1"), deps) == 1
    assert "timeout after 1 min" in ledger(tmp_path)[0]["summary"]
    assert g.removed()


def test_exit0_without_all_green_is_failure(tmp_path):
    deps, _, _ = make(tmp_path, suite_result=(0, ["== 1/6 schema"]))
    assert CI.main(argv(tmp_path), deps) == 1


def test_infra_error_exit2_not_recorded(tmp_path, capsys):
    deps, _, rec = make(tmp_path, git=FakeGit(fail={"fetch"}))
    assert CI.main(argv(tmp_path), deps) == 2
    assert "infra error: git fetch" in capsys.readouterr().out
    assert rec["suite"] == 0
    assert not (tmp_path / "ci" / "ledger.jsonl").exists()


def test_worktree_add_failure_is_infra_and_still_cleans_up(tmp_path):
    deps, g, rec = make(tmp_path, git=FakeGit(fail={"worktree add"}))
    assert CI.main(argv(tmp_path), deps) == 2
    assert rec["suite"] == 0 and g.removed()


def test_worktree_removed_even_when_suite_raises(tmp_path):
    deps, g, _ = make(tmp_path, suite_result=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        CI.main(argv(tmp_path), deps)
    assert g.removed()
    assert not (tmp_path / "ci" / "ledger.jsonl").exists()


def test_worktree_path_and_detached_sha(tmp_path):
    deps, g, _ = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    add = next(c for c in g.calls if c[:2] == ["worktree", "add"])
    assert (
        add[-1] == SHA and Path(add[-2]).name == f"wt-{SHA[:12]}" and "--detach" in add
    )
    rm = next(c for c in g.calls if c[:3] == ["worktree", "remove", "--force"])
    assert rm[-1] == add[-2]


def test_status_off_by_default(tmp_path):
    deps, _, rec = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    assert rec["status"] == [] and ledger(tmp_path)[0]["status"] == "skipped"


def test_status_call_shape(tmp_path):
    deps, _, rec = make(tmp_path, suite_result=(1, RED))
    CI.main(argv(tmp_path, "--status"), deps)
    ((sha, state, desc),) = rec["status"]
    assert sha == SHA and state == "failure" and desc.startswith("tier 4/6")
    assert ledger(tmp_path)[0]["status"] == "accepted"


def test_status_refusal_does_not_fail_the_run(tmp_path, capsys):
    deps, _, _ = make(tmp_path, status=(False, "HTTP 403: Resource not accessible"))
    assert CI.main(argv(tmp_path, "--status"), deps) == 0
    assert ledger(tmp_path)[0]["status"] == "refused: HTTP 403: Resource not accessible"
    assert "commit status not posted" in capsys.readouterr().err


def test_real_post_status_command_shape(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    monkeypatch.setattr(CI.subprocess, "run", fake_run)
    assert CI.real_post_status(SHA, "success", "ALL GREEN") == (True, "accepted")
    assert seen["cmd"] == [
        "gh",
        "api",
        "-X",
        "POST",
        f"repos/dmazumdar186/deb-antigravity-claude-workspace/statuses/{SHA}",
        "-f",
        "state=success",
        "-f",
        "context=greenjobs-ci/cloud",
        "-f",
        "description=ALL GREEN",
    ]


def test_first_failure_parsers():
    assert (
        CI.first_failure(["== 3/6 w", "not ok 2 - renders board"])
        == "tier 3/6: renders board"
    )
    assert CI.first_failure(
        ["== 6/6 x", "FAIL: CSV under the migration deliverable"]
    ) == ("tier 6/6: FAIL: CSV under the migration deliverable")
    assert CI.first_failure(["== 1/6 s", "RED"]).startswith("tier 1/6: RED")


def test_corrupt_ledger_lines_are_skipped(tmp_path):
    p = tmp_path / "ci" / "ledger.jsonl"
    p.parent.mkdir(parents=True)
    p.write_text("not json\n" + json.dumps({"sha": SHA, "exit": 2}) + "\n")
    deps, _, rec = make(tmp_path)
    assert (
        CI.main(argv(tmp_path), deps) == 0 and rec["suite"] == 1
    )  # exit-2 row is not "tested"
