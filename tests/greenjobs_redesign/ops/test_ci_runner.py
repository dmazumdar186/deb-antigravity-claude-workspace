"""ci_runner.py: offline fakes for git, every job's shell, wrangler dev, the status POST and Telegram.

No network, no real suite, no wrangler, never port 8787. The parity tests parse .github/workflows/greenjobs_ci.yml
so a job or run step added there without a runner counterpart fails here (drift guard).
"""

from __future__ import annotations

import hashlib
import json
import signal
import socket
import subprocess
from pathlib import Path

import ci_runner as CI
import pytest
import yaml

SHA = "a" * 40
BASE = "b" * 40
ROOTC = "c" * 40
PARENT = "d" * 40
BLOB = "9" * 40
WF_PATH = CI.ROOT / CI.WORKFLOW
MAIN_WF = WF_PATH.read_text(encoding="utf-8")
CMD_TO_JOB = {j.run: j.name for j in CI.JOBS} | {
    c: j.name for j in CI.JOBS for c in j.pre
}
GOOD_TAP = (
    "TAP version 13\nok 1 - a\n1..1\n# tests 1\n# pass 1\n# skipped 0\n# todo 0\n"
)
FILES = [
    "execution/gtm_client_workflows/greenjobs_redesign/ops/x.py",
    "tests/greenjobs_redesign/platform/y.test.mjs",
    ".github/workflows/greenjobs_ci.yml",
]


class FakeGit:
    """Records git calls. `fail` maps a subcommand (or 'sub arg') to a non-zero exit; `commits` are the shas
    that `cat-file -e` finds; `diff` is the name-only diff output."""

    def __init__(
        self,
        sha=SHA,
        fail=None,
        merge_base=BASE,
        commits=None,
        diff=None,
        workflow=MAIN_WF,
    ):
        self.sha, self.fail, self.calls = sha, fail or set(), []
        self.workflow = workflow  # the target sha's own greenjobs_ci.yml (None = absent at that sha)
        self.merge_base = merge_base
        self.commits = {SHA, BASE, ROOTC, PARENT} if commits is None else commits
        self.diff = (
            FILES + ["deliverables/other_client/z.py", ".github/workflows/other.yml"]
            if diff is None
            else diff
        )

    def __call__(self, cmd, **kw):
        args = cmd[3:]  # strip "git -C ROOT"
        self.calls.append(args)

        def res(rc=0, out=""):
            return subprocess.CompletedProcess(
                cmd, rc, out, "" if rc == 0 else f"fatal: {args[0]} broke"
            )

        if args[0] in self.fail or " ".join(args[:2]) in self.fail:
            return res(128)
        if args[0] == "worktree" and args[1] == "add":
            (Path(args[-2]) / CI.WORKER_DIR).mkdir(parents=True, exist_ok=True)
        if args[0] == "cat-file":
            c = args[-1].split("^{")[0]
            c = PARENT if c == f"{SHA}^1" else c
            return res(0 if c in self.commits else 1)
        if args[0] in ("rev-parse", "show") and args[-1].endswith(":" + CI.WORKFLOW):
            if self.workflow is None:
                return res(128)
            return res(0, BLOB + "\n" if args[0] == "rev-parse" else self.workflow)
        if args[0] == "rev-parse":
            target = args[-1].split("^{")[0]
            if target.startswith("refs/remotes/"):
                return res(0, self.sha + "\n")
            return res(0, (PARENT if target == f"{SHA}^1" else target) + "\n")
        if args[0] == "merge-base":
            return res(0 if self.merge_base else 1, (self.merge_base or "") + "\n")
        if args[0] == "rev-list":
            return res(0, ROOTC + "\n")
        if args[0] == "diff":
            return res(0, "\n".join(self.diff) + "\n")
        return res(0)

    def removed(self) -> bool:
        return any(c[:3] == ["worktree", "remove", "--force"] for c in self.calls)

    def added(self) -> bool:
        return any(c[:2] == ["worktree", "add"] for c in self.calls)

    def first(self, sub):
        return next(c for c in self.calls if c[0] == sub)


class FakeProc:
    def __init__(self, pid=4242, exits_early=False):
        self.pid, self.alive = pid, not exits_early
        self.waits = []

    def poll(self):
        return None if self.alive else 0

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.alive:
            raise subprocess.TimeoutExpired("wrangler", timeout)
        return 0


class Clock:
    def __init__(self):
        self.t = 1_700_000_000.0

    def __call__(self):
        self.t += 1
        return self.t


def make(
    tmp_path,
    rcs=None,
    taps=None,
    logs=None,
    git=None,
    status=(True, "accepted"),
    alert_ok=True,
    port_busy=False,
    healthy=True,
    proc=None,
    shell_hook=None,
):
    """rcs/taps/logs map a job name to its fake rc / TAP text (None = no file) / extra log text."""
    rcs, taps, logs = rcs or {}, taps or {}, logs or {}
    rec = {
        "shell": [],
        "status": [],
        "alert": [],
        "killpg": [],
        "started": [],
        "health": 0,
    }
    g = git or FakeGit()
    p = proc or FakeProc()
    clock = Clock()

    def shell(cmd, cwd, env, timeout_s, log):
        name = CMD_TO_JOB[cmd]
        rec["shell"].append(
            {
                "job": name,
                "cmd": cmd,
                "cwd": cwd,
                "env": env,
                "timeout": timeout_s,
                "log": log,
            }
        )
        assert cwd.exists(), "jobs must run inside the added worktree"
        if shell_hook:
            shell_hook(name, cmd, clock)
        rt = Path(env["RUNNER_TEMP"])
        job = next(j for j in CI.JOBS if j.name == name)
        if job.tap and cmd == job.run:
            t = taps.get(name, GOOD_TAP)
            if t is not None:
                (rt / job.tap).write_text(t)
        with log.open("a") as f:
            f.write(logs.get(name, "ALL GREEN\n" if name == "run_tests" else "ok\n"))
        r = rcs.get(name, 0)
        if isinstance(r, BaseException):
            if cmd != job.run:
                return 0
            raise r
        return r

    def start_server(argv, cwd, env, log):
        rec["started"].append((argv, cwd))
        log.write_text("wrangler dev output\n")
        return p

    def health(url):
        rec["health"] += 1
        rec["health_url"] = url
        return healthy

    def killpg(pgid, sig):
        rec["killpg"].append((pgid, sig))
        p.alive = False

    def post(sha, state, desc):
        rec["status"].append((sha, state, desc))
        return status

    def alert(line, state_dir):
        rec["alert"].append(line)
        return alert_ok

    deps = CI.Deps(
        run=g,
        shell=shell,
        start_server=start_server,
        port_in_use=lambda port: port_busy,
        health=health,
        killpg=killpg,
        versions=lambda wt, env: {
            "python": "Python 3.13.1",
            "node": "v22.1.0",
            "npm": "10.0.0",
            "wrangler": "4.0.0",
            "playwright": "1.63.0",
        },
        hostname=lambda: "ci-host",
        sleep=lambda s: None,
        post_status=post,
        alert=alert,
        now=clock,
    )
    return deps, g, rec


def argv(tmp_path, *extra):
    return ["--state-dir", str(tmp_path / "ci"), *extra]


def ledger(tmp_path):
    return [
        json.loads(x)
        for x in (tmp_path / "ci" / "ledger.jsonl").read_text().splitlines()
    ]


def ran(rec):
    return [s["job"] for s in rec["shell"]]


# ---------------------------------------------------------------- pass path, ledger, logs


def test_pass_runs_every_job_and_writes_traceable_row(tmp_path, capsys):
    deps, g, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0
    (r,) = ledger(tmp_path)
    assert r["sha"] == SHA and r["exit"] == 0 and r["ref"] == "main"
    assert r["summary"] == f"ALL GREEN ({len(CI.JOBS)}/{len(CI.JOBS)} jobs)"
    assert set(r["jobs"]) == set(CI.JOB_NAMES)
    for name, j in r["jobs"].items():
        assert j["rc"] == 0 and j["ok"] is True and isinstance(j["secs"], float), name
    assert r["versions"] == {
        "python": "Python 3.13.1",
        "node": "v22.1.0",
        "npm": "10.0.0",
        "wrangler": "4.0.0",
        "playwright": "1.63.0",
    }
    assert r["hostname"] == "ci-host" and r["base"] == BASE and r["changed_files"] == 3
    assert r["workflow"] == {
        "path": CI.WORKFLOW,
        "blob": BLOB,
        "jobs": list(CI.JOB_NAMES),
        "unmirrored": [],
    }
    assert [
        "show",
        f"{SHA}:{CI.WORKFLOW}",
    ] in g.calls  # read from the target sha, not the checkout
    assert {"started", "finished", "duration_s", "status"} <= set(r)
    run_dir = Path(r["log"])
    assert run_dir.parent == tmp_path / "ci" / "logs" and run_dir.name.startswith(
        SHA[:12] + "-"
    )
    assert set(r["log_sha256"]) == set(CI.JOB_NAMES)
    for name, digest in r["log_sha256"].items():
        assert (
            hashlib.sha256((run_dir / f"{name}.log").read_bytes()).hexdigest() == digest
        )
    assert g.removed()
    assert capsys.readouterr().out.startswith("pass: aaaaaaaaaaaa ALL GREEN")
    # every job's commands ran (the security job's pre steps too), in the worktree
    assert set(ran(rec)) == set(CI.JOB_NAMES)
    assert all(
        str(s["cwd"]).startswith(str(tmp_path / "ci" / f"wt-{SHA[:12]}"))
        for s in rec["shell"]
    )


def test_job_env_python_shim_runner_temp_private_tmpdir(tmp_path):
    deps, _, rec = make(tmp_path)
    CI.main(argv(tmp_path, "--python", "python3"), deps)
    env = rec["shell"][0]["env"]
    shim = Path(env["PATH"].split(":")[0]) / "python"
    assert shim.is_symlink() and "python3" in str(shim.resolve().name)
    rt = Path(env["RUNNER_TEMP"])
    assert rt.parent.parent == tmp_path / "ci" / "logs"
    assert (
        rt / "gj.txt"
    ).read_text().splitlines() == FILES  # filtered like the workflow's grep
    tmp = Path(env["TMPDIR"])
    assert (
        tmp.name == "greenjobs_ci_tmp" and CI.ROOT not in tmp.parents
    )  # outside the repo (PII guard)
    assert env["WRANGLER_BIN"].endswith(CI.WRANGLER_REL)
    rt_env = next(s for s in rec["shell"] if s["job"] == "run_tests")["env"]
    assert rt_env["PYTHON"] == "python"  # workflow step env
    vt = next(s for s in rec["shell"] if s["job"] == "worker_vitest")
    assert vt["cwd"].as_posix().endswith(CI.WORKER_DIR)


def test_no_environment_values_in_ledger_or_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("GJ_CI_SENTINEL_TOKEN", "s3cr3t-sentinel-value")
    deps, _, _ = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    blob = (tmp_path / "ci" / "ledger.jsonl").read_text()
    blob += "".join(
        p.read_text() for p in Path(ledger(tmp_path)[0]["log"]).glob("*.log")
    )
    assert "s3cr3t-sentinel-value" not in blob and "GJ_CI_SENTINEL_TOKEN" not in blob


# ---------------------------------------------------------------- idempotency


def test_tested_sha_is_noop_guard_fires(tmp_path, capsys):
    deps, _, _ = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0
    capsys.readouterr()
    deps2, g2, rec2 = make(tmp_path)
    assert CI.main(argv(tmp_path), deps2) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert out == [
        f"no-op: {SHA[:12]} already tested (exit 0, {ledger(tmp_path)[0]['finished']})"
    ]
    assert rec2["shell"] == [] and not g2.added()
    assert len(ledger(tmp_path)) == 1


def test_old_runner_row_without_jobs_is_retested(tmp_path):
    p = tmp_path / "ci" / "ledger.jsonl"
    p.parent.mkdir(parents=True)
    old = {
        "sha": SHA,
        "exit": 0,
        "summary": "ALL GREEN",
        "finished": "2026-12-01T00:00:00Z",
    }
    p.write_text(json.dumps(old) + "\n")
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0 and set(ran(rec)) == set(CI.JOB_NAMES)
    assert len(ledger(tmp_path)) == 2 and "jobs" in ledger(tmp_path)[1]


def test_row_missing_a_current_job_is_retested(tmp_path):
    p = tmp_path / "ci" / "ledger.jsonl"
    p.parent.mkdir(parents=True)
    partial = {n: {"rc": 0, "secs": 1.0, "ok": True} for n in CI.JOB_NAMES[:-1]}
    wf = {
        "path": CI.WORKFLOW,
        "blob": BLOB,
        "jobs": list(CI.JOB_NAMES),
        "unmirrored": [],
    }
    p.write_text(
        json.dumps({"sha": SHA, "exit": 0, "jobs": partial, "workflow": wf}) + "\n"
    )
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0 and rec["shell"]


def test_row_without_workflow_record_is_retested(tmp_path):
    p = tmp_path / "ci" / "ledger.jsonl"
    p.parent.mkdir(parents=True)
    full = {n: {"rc": 0, "secs": 1.0, "ok": True} for n in CI.JOB_NAMES}
    p.write_text(json.dumps({"sha": SHA, "exit": 0, "jobs": full}) + "\n")
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0 and rec["shell"]


def test_failed_sha_is_also_noop_but_force_retests(tmp_path):
    deps, _, _ = make(tmp_path, rcs={"smoke_pytest": 1})
    assert CI.main(argv(tmp_path), deps) == 1
    deps2, _, rec2 = make(tmp_path)
    assert CI.main(argv(tmp_path), deps2) == 0 and rec2["shell"] == []
    deps3, _, rec3 = make(tmp_path)
    assert CI.main(argv(tmp_path, "--force"), deps3) == 0 and rec3["shell"]
    assert [r["exit"] for r in ledger(tmp_path)] == [1, 0]


def test_corrupt_ledger_lines_and_exit2_rows_are_not_tested(tmp_path):
    p = tmp_path / "ci" / "ledger.jsonl"
    p.parent.mkdir(parents=True)
    p.write_text("not json\n" + json.dumps({"sha": SHA, "exit": 2, "jobs": {}}) + "\n")
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 0 and rec["shell"]


# ---------------------------------------------------------------- failures, skips, timeouts


def test_one_failing_job_fails_run_but_every_job_still_runs(tmp_path, capsys):
    deps, _, rec = make(
        tmp_path,
        rcs={"run_tests": 1},
        logs={
            "run_tests": "== 4/6 ops\nFAILED tests/greenjobs_redesign/ops/test_x.py::test_y - E\nRED\n"
        },
    )
    assert CI.main(argv(tmp_path), deps) == 1
    assert set(ran(rec)) == set(CI.JOB_NAMES)
    r = ledger(tmp_path)[0]
    assert r["jobs"]["run_tests"] == {
        "rc": 1,
        "secs": r["jobs"]["run_tests"]["secs"],
        "ok": False,
    }
    out = capsys.readouterr().out.strip()
    assert out.startswith("GreenJobs CI FAIL aaaaaaaaaaaa: 1/")
    assert (
        "first run_tests: rc 1; tier 4/6: tests/greenjobs_redesign/ops/test_x.py::test_y"
        in out
    )
    assert rec["alert"] == []  # alert is off by default


@pytest.mark.parametrize(
    "job,tap,why",
    [
        ("journeys", GOOD_TAP.replace("# skipped 0", "# skipped 1"), "skipped/todo"),
        ("journeys", "ok 1 - j # SKIP blocked\n1..1\n", "skipped/todo"),
        ("journeys", GOOD_TAP.replace("# todo 0", "# todo 2"), "skipped/todo"),
        (
            "security_tenant_isolation",
            "ok 1 - s # SKIP no server\n1..1\n",
            "skipped/todo",
        ),
        ("security_tenant_isolation", None, "no TAP output"),
        ("journeys", "", "empty TAP"),
    ],
)
def test_skip_or_missing_tap_fails_even_with_rc0(tmp_path, job, tap, why):
    deps, _, _ = make(tmp_path, taps={job: tap})
    assert CI.main(argv(tmp_path), deps) == 1
    j = ledger(tmp_path)[0]["jobs"][job]
    assert j["rc"] == 0 and j["ok"] is False and why in j["note"]


def test_skip_regex_matches_the_workflow_grep():
    assert not CI.SKIP_RE.search(GOOD_TAP)
    assert CI.SKIP_RE.search("# skipped 10\n") and not CI.SKIP_RE.search(
        "x # skipped 1\n"
    )


def test_run_tests_exit0_without_all_green_is_failure(tmp_path):
    deps, _, _ = make(tmp_path, logs={"run_tests": "== 1/6 schema\n"})
    assert CI.main(argv(tmp_path), deps) == 1
    assert (
        ledger(tmp_path)[0]["jobs"]["run_tests"]["note"] == "exit 0 without ALL GREEN"
    )


def test_per_job_timeout_is_workflow_timeout_minutes(tmp_path):
    deps, _, rec = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    by = {s["job"]: s["timeout"] for s in rec["shell"]}
    assert by["secret_scan"] == 10 * 60 and by["smoke_pytest"] == 20 * 60
    assert by["worker_vitest"] == 15 * 60 and by["journeys"] == 30 * 60
    assert by["security_tenant_isolation"] <= 25 * 60


def test_job_timeout_and_overall_budget(tmp_path, capsys):
    def hook(name, cmd, clock):
        if name == "run_tests":
            clock.t += 46 * 60  # blows the 45 min overall budget

    deps, _, rec = make(tmp_path, rcs={"run_tests": None}, shell_hook=hook)
    assert CI.main(argv(tmp_path), deps) == 1
    jobs = ledger(tmp_path)[0]["jobs"]
    assert jobs["run_tests"]["rc"] is None and jobs["run_tests"]["note"] == "timeout"
    after = CI.JOB_NAMES[CI.JOB_NAMES.index("run_tests") + 1 :]
    assert all(
        jobs[n]["note"] == "not run: overall timeout" and jobs[n]["rc"] is None
        for n in after
    )
    assert not set(after) & set(ran(rec))
    assert "first run_tests: timeout" in capsys.readouterr().out


def test_no_changed_files_skips_only_the_changed_scope_jobs(tmp_path):
    deps, _, rec = make(tmp_path, git=FakeGit(diff=["deliverables/other_client/z.py"]))
    assert CI.main(argv(tmp_path), deps) == 0
    assert not {"secret_scan", "sast", "js_syntax"} & set(ran(rec))
    assert "check_config" in ran(rec)
    assert "no changed GreenJobs files" in ledger(tmp_path)[0]["jobs"]["sast"]["note"]


# ---------------------------------------------------------------- security job: port, process group


def test_port_in_use_fails_and_never_starts_a_server(tmp_path):
    deps, _, rec = make(tmp_path, port_busy=True)
    assert CI.main(argv(tmp_path), deps) == 1
    j = ledger(tmp_path)[0]["jobs"]["security_tenant_isolation"]
    assert j["ok"] is False and j["note"] == "port 8787 in use"
    assert rec["started"] == [] and rec["killpg"] == []
    sec = [s["cmd"] for s in rec["shell"] if s["job"] == "security_tenant_isolation"]
    assert sec == list(CI.JOBS[-1].pre)  # setup ran, the tests did not


def test_server_started_in_own_group_and_only_that_group_killed(tmp_path):
    deps, _, rec = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    ((argv_, _cwd),) = rec["started"]
    assert argv_[0].endswith(CI.WRANGLER_REL) and argv_[1:] == list(CI.DEV_ARGS)
    assert rec["health_url"] == "http://localhost:8787/api/health"
    assert rec["killpg"] == [(4242, signal.SIGTERM)]
    assert all("pkill" not in s["cmd"] for s in rec["shell"])
    assert all("pkill" not in c for j in CI.JOBS for c in (*j.pre, j.run))
    log = Path(ledger(tmp_path)[0]["log"]) / "security_tenant_isolation.log"
    assert "wrangler dev output" in log.read_text()


def test_group_killed_even_when_the_tests_raise(tmp_path):
    deps, g, rec = make(
        tmp_path, rcs={"security_tenant_isolation": KeyboardInterrupt()}
    )
    with pytest.raises(KeyboardInterrupt):
        CI.main(argv(tmp_path), deps)
    assert rec["killpg"] == [(4242, signal.SIGTERM)] and g.removed()


def test_unhealthy_server_fails_and_is_killed(tmp_path):
    deps, _, rec = make(tmp_path, healthy=False)
    assert CI.main(argv(tmp_path), deps) == 1
    assert rec["health"] == CI.HEALTH_TRIES and rec["killpg"] == [
        (4242, signal.SIGTERM)
    ]
    assert (
        ledger(tmp_path)[0]["jobs"]["security_tenant_isolation"]["note"]
        == "wrangler dev not healthy"
    )


def test_server_exiting_early_fails(tmp_path):
    deps, _, rec = make(tmp_path, proc=FakeProc(exits_early=True))
    assert CI.main(argv(tmp_path), deps) == 1
    assert rec["health"] == 0


def test_setup_step_failure_skips_server(tmp_path):
    deps, _, rec = make(tmp_path)
    shell = deps.shell

    def failing(cmd, *a):
        r = shell(cmd, *a)
        return 1 if cmd == CI.JOBS[-1].pre[0] else r

    deps.shell = failing
    assert CI.main(argv(tmp_path), deps) == 1
    assert rec["started"] == []


def test_stop_group_escalates_and_tolerates_gone_group():
    sent = []

    class Stubborn:
        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("w", timeout)

    d = CI.Deps(killpg=lambda pg, sig: sent.append((pg, sig)))
    CI.stop_group(d, Stubborn(), 77)
    assert sent == [(77, signal.SIGTERM), (77, signal.SIGKILL)]

    def gone(pg, sig):
        raise ProcessLookupError

    CI.stop_group(CI.Deps(killpg=gone), Stubborn(), 77)  # no raise


def test_real_port_in_use_detects_a_listener():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        port = s.getsockname()[1]
        assert CI.real_port_in_use(port) is True


# ---------------------------------------------------------------- ref resolution and diff base


def test_branch_ref_fetches_branch_and_main_and_tests_remote_tip(tmp_path):
    deps, g, _ = make(tmp_path)
    assert CI.main(argv(tmp_path, "--ref", "claude/feature-x"), deps) == 0
    assert g.first("fetch") == [
        "fetch",
        "--quiet",
        "origin",
        "main",
        "claude/feature-x",
    ]
    rp = g.first("rev-parse")
    assert rp[-1] == "refs/remotes/origin/claude/feature-x^{commit}"
    assert ledger(tmp_path)[0]["ref"] == "claude/feature-x"


def test_branch_alias_still_works(tmp_path):
    deps, g, _ = make(tmp_path)
    assert CI.main(argv(tmp_path, "--branch", "dev"), deps) == 0
    assert g.first("fetch") == ["fetch", "--quiet", "origin", "main", "dev"]
    assert ledger(tmp_path)[0]["ref"] == "dev"


def test_main_ref_fetches_once(tmp_path):
    deps, g, _ = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    assert g.first("fetch") == ["fetch", "--quiet", "origin", "main"]


def test_sha_ref_must_exist_after_fetch(tmp_path, capsys):
    deps, g, _ = make(tmp_path)
    assert CI.main(argv(tmp_path, "--ref", BASE), deps) == 0
    assert g.first("fetch") == ["fetch", "--quiet", "origin"]
    assert ["cat-file", "-e", f"{BASE}^{{commit}}"] in g.calls
    assert ledger(tmp_path)[0]["sha"] == BASE
    missing = "e" * 40
    deps2, _, rec2 = make(tmp_path)
    assert CI.main(argv(tmp_path, "--ref", missing), deps2) == 2
    assert (
        "not found after fetching origin" in capsys.readouterr().out
        and rec2["shell"] == []
    )


@pytest.mark.parametrize(
    "bad",
    ["-x", "--upload-pack=evil", "a..b", "x.lock", "ab cd", "ABCDEF"[:0] or "x;y"],
)
def test_bad_ref_is_infra_error(tmp_path, bad):
    deps, g, _ = make(tmp_path)
    assert CI.main(argv(tmp_path, f"--ref={bad}"), deps) == 2
    assert not any(c[0] == "fetch" for c in g.calls)


def test_diff_uses_merge_base_and_workflow_paths(tmp_path):
    deps, g, _ = make(tmp_path)
    CI.main(argv(tmp_path, "--ref", "feat"), deps)
    assert ["merge-base", SHA, "refs/remotes/origin/main"] in g.calls
    d = g.first("diff")
    assert d == [
        "diff",
        "--name-only",
        "--diff-filter=ACMR",
        BASE,
        SHA,
        "--",
        *CI.CHANGED_PATHS,
    ]


def test_explicit_base_wins(tmp_path):
    deps, g, _ = make(tmp_path)
    CI.main(argv(tmp_path, "--base", ROOTC), deps)
    assert not any(c[0] == "merge-base" for c in g.calls)
    assert g.first("diff")[3] == ROOTC and ledger(tmp_path)[0]["base"] == ROOTC


def test_sha_on_main_diffs_against_first_parent(tmp_path):
    deps, g, _ = make(tmp_path, git=FakeGit(merge_base=SHA))
    CI.main(argv(tmp_path), deps)
    assert g.first("diff")[3] == PARENT


def test_unknown_base_falls_back_to_root_commit(tmp_path):
    deps, g, _ = make(tmp_path, git=FakeGit(merge_base=None))
    CI.main(argv(tmp_path, "--base", "f" * 40), deps)
    assert g.first("diff")[3] == ROOTC


# ---------------------------------------------------------------- infra errors, status, alert


def test_infra_error_exit2_not_recorded(tmp_path, capsys):
    deps, _, rec = make(tmp_path, git=FakeGit(fail={"fetch"}))
    assert CI.main(argv(tmp_path), deps) == 2
    assert "infra error: git fetch" in capsys.readouterr().out
    assert rec["shell"] == [] and not (tmp_path / "ci" / "ledger.jsonl").exists()


def test_diff_failure_is_infra_not_an_empty_scan(tmp_path):
    deps, _, rec = make(tmp_path, git=FakeGit(fail={"diff"}))
    assert CI.main(argv(tmp_path), deps) == 2 and rec["shell"] == []


def test_worktree_add_failure_is_infra_and_still_cleans_up(tmp_path):
    deps, g, rec = make(tmp_path, git=FakeGit(fail={"worktree add"}))
    assert CI.main(argv(tmp_path), deps) == 2
    assert rec["shell"] == [] and g.removed()


def test_worktree_path_and_detached_sha(tmp_path):
    deps, g, _ = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    add = next(c for c in g.calls if c[:2] == ["worktree", "add"])
    assert (
        add[-1] == SHA and Path(add[-2]).name == f"wt-{SHA[:12]}" and "--detach" in add
    )
    rm = next(c for c in g.calls if c[:3] == ["worktree", "remove", "--force"])
    assert rm[-1] == add[-2]


def test_alert_flag_sends_the_failure_line(tmp_path):
    deps, _, rec = make(tmp_path, rcs={"journeys": 1})
    assert CI.main(argv(tmp_path, "--alert"), deps) == 1
    assert len(rec["alert"]) == 1 and rec["alert"][0].startswith("GreenJobs CI FAIL ")


def test_alert_not_sent_on_pass(tmp_path):
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path, "--alert"), deps) == 0 and rec["alert"] == []


def test_status_off_by_default(tmp_path):
    deps, _, rec = make(tmp_path)
    CI.main(argv(tmp_path), deps)
    assert rec["status"] == [] and ledger(tmp_path)[0]["status"] == "skipped"


def test_status_call_shape(tmp_path):
    deps, _, rec = make(tmp_path, rcs={"sast": 1})
    CI.main(argv(tmp_path, "--status"), deps)
    ((sha, state, desc),) = rec["status"]
    assert sha == SHA and state == "failure" and "first sast" in desc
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


def test_real_versions_reads_node_modules_and_never_env(tmp_path, monkeypatch):
    (tmp_path / CI.WORKER_DIR / "node_modules" / "wrangler").mkdir(parents=True)
    (
        tmp_path / CI.WORKER_DIR / "node_modules" / "wrangler" / "package.json"
    ).write_text('{"version": "4.9.1"}')

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(
            cmd,
            0,
            {"python": "Python 3.13.1", "node": "v22.3.0"}.get(cmd[0], "10.9.0"),
            "",
        )

    monkeypatch.setattr(CI.subprocess, "run", fake_run)
    v = CI.real_versions(tmp_path, {})
    assert v == {
        "python": "Python 3.13.1",
        "node": "v22.3.0",
        "npm": "10.9.0",
        "wrangler": "4.9.1",
        "playwright": None,
    }


def test_first_failure_parsers():
    assert (
        CI.first_failure(["== 3/6 w", "not ok 2 - renders board"])
        == "tier 3/6: renders board"
    )
    assert CI.first_failure(
        ["== 6/6 x", "FAIL: CSV under the migration deliverable"]
    ) == ("tier 6/6: FAIL: CSV under the migration deliverable")
    assert CI.first_failure(["== 1/6 s", "RED"]).startswith("tier 1/6: RED")


# ---------------------------------------------------------------- parity with greenjobs_ci.yml (drift guard)


def _wf():
    return yaml.safe_load(WF_PATH.read_text(encoding="utf-8"))


def _lines(s: str) -> list[str]:
    return [ln.strip() for ln in s.strip().splitlines() if ln.strip()]


def _covered(block: str, cmds: list[str]) -> bool:
    want = _lines(block)
    for c in cmds:
        have = _lines(c)
        for i in range(len(have) - len(want) + 1):
            if have[i : i + len(want)] == want:
                return True
    return False


def _runner_cmds(job_names=None) -> list[str]:
    return [
        c
        for j in CI.JOBS
        if job_names is None or j.name in job_names
        for c in (*j.pre, j.run)
    ]


def test_every_workflow_run_step_is_in_the_runner():
    """Fails when greenjobs_ci.yml gains or changes a run step the runner does not carry verbatim."""
    missing = []
    for jname, job in _wf()["jobs"].items():
        for step in job["steps"]:
            if "run" not in step or step["name"] in CI.NATIVE_STEPS:
                continue
            if (jname, step["run"].strip()) in CI.EQUIVALENT_STEPS:
                continue
            if not _covered(step["run"], _runner_cmds()):
                missing.append(f"{jname}: {step['name']}")
    assert missing == []


def test_every_workflow_job_has_runner_jobs_with_its_timeout():
    wf = _wf()["jobs"]
    assert set(wf) == {j.workflow_job for j in CI.JOBS}
    assert set(wf) == {
        "sast",
        "python-pytest",
        "tests",
        "worker-vitest",
        "journeys",
        "security-tenant-isolation",
    }
    for j in CI.JOBS:
        assert j.timeout_min == wf[j.workflow_job]["timeout-minutes"], j.name


def test_runner_job_lines_point_at_their_workflow_step():
    text = WF_PATH.read_text(encoding="utf-8").splitlines()
    steps = {s["name"]: s for job in _wf()["jobs"].values() for s in job["steps"]}
    for j in CI.JOBS:
        ln = text[j.line - 1].strip()
        assert ln.startswith("- name: "), (j.name, ln)
        step = steps[ln[len("- name: ") :]]
        assert _covered(step["run"], [j.run, *j.pre]), j.name


def test_step_env_working_directory_and_conditions_match():
    wf = _wf()["jobs"]
    rt = next(s for s in wf["tests"]["steps"] if s.get("run", "").startswith("bash "))
    assert dict(next(j for j in CI.JOBS if j.name == "run_tests").env) == rt["env"]
    wd = wf["worker-vitest"]["defaults"]["run"]["working-directory"]
    assert (
        next(j for j in CI.JOBS if j.name == "worker_vitest").cwd == wd == CI.WORKER_DIR
    )
    assert wf["security-tenant-isolation"]["env"]["WRANGLER_BIN"].endswith(
        CI.WRANGLER_REL
    )
    gated = {
        s["run"].strip()
        for s in wf["sast"]["steps"]
        if s.get("if") == "steps.changed.outputs.count != '0'"
    }
    assert gated == {j.run.strip() for j in CI.JOBS if j.changed_only}


def test_native_steps_still_match_the_workflow_text():
    steps = {
        s["name"]: s["run"]
        for job in _wf()["jobs"].values()
        for s in job["steps"]
        if "run" in s
    }
    assert set(CI.NATIVE_STEPS) <= set(steps)
    changed = " ".join(steps["Changed GreenJobs files"].replace("\\\n", " ").split())
    assert "git diff --name-only --diff-filter=ACMR" in changed
    assert " ".join(CI.CHANGED_PATHS) in changed
    assert f"grep -E '{CI.CHANGED_RE.pattern}'" in changed
    start = " ".join(
        steps["Start wrangler dev on localhost:8787 and wait for /api/health"]
        .replace("\\\n", " ")
        .split()
    )
    assert '"$WRANGLER_BIN" ' + " ".join(CI.DEV_ARGS) in start
    assert CI.HEALTH_URL in start and f"seq 1 {CI.HEALTH_TRIES}" in start
    for jn in ("journeys", "security_tenant_isolation"):
        assert (
            f"grep -Eq '{CI.SKIP_RE.pattern}'"
            in next(j for j in CI.JOBS if j.name == jn).run
        )


# ---------------------------------------------------------------- job list from the TARGET ref's workflow


def _hotfix_wf(extra_step=None) -> str:
    """The 78e6043 shape: only sast + tests; smoke and DPA guards live in tests (30 min), no vitest/journeys/security."""
    wf = yaml.safe_load(MAIN_WF)
    tests = wf["jobs"]["tests"]
    tests["steps"] += [
        s for s in wf["jobs"]["python-pytest"]["steps"] if "pytest" in s.get("run", "")
    ]
    if extra_step:
        tests["steps"].append(extra_step)
    wf["jobs"] = {"sast": wf["jobs"]["sast"], "tests": tests}
    return yaml.safe_dump(wf, sort_keys=False, width=1000)


def test_hotfix_tree_runs_only_the_jobs_its_own_workflow_defines(tmp_path):
    deps, _, rec = make(tmp_path, git=FakeGit(workflow=_hotfix_wf()))
    assert CI.main(argv(tmp_path), deps) == 0
    absent = {"worker_vitest", "journeys", "security_tenant_isolation"}
    assert set(ran(rec)) == set(CI.JOB_NAMES) - absent
    assert rec["started"] == []  # no wrangler dev for a tree without the security job
    r = ledger(tmp_path)[0]
    assert set(r["jobs"]) == set(r["workflow"]["jobs"]) == set(CI.JOB_NAMES) - absent
    assert r["workflow"]["unmirrored"] == [] and r["workflow"]["blob"] == BLOB
    assert (
        r["summary"]
        == f"ALL GREEN ({len(CI.JOB_NAMES) - 3}/{len(CI.JOB_NAMES) - 3} jobs)"
    )
    smoke = next(s for s in rec["shell"] if s["job"] == "smoke_pytest")
    assert (
        smoke["timeout"] == 30 * 60
    )  # the target's tests job timeout, not main's python-pytest 20


def test_hotfix_row_is_full_parity_for_its_own_jobs(tmp_path):
    deps, _, _ = make(tmp_path, git=FakeGit(workflow=_hotfix_wf()))
    CI.main(argv(tmp_path), deps)
    deps2, _, rec2 = make(tmp_path, git=FakeGit(workflow=_hotfix_wf()))
    assert CI.main(argv(tmp_path), deps2) == 0 and rec2["shell"] == []


def test_target_step_the_runner_does_not_mirror_fails_loud(tmp_path, capsys):
    step = {"name": "Brand-new gate", "run": "python execution/new_gate.py"}
    deps, _, rec = make(tmp_path, git=FakeGit(workflow=_hotfix_wf(step)))
    assert CI.main(argv(tmp_path), deps) == 1
    r = ledger(tmp_path)[0]
    assert r["jobs"]["workflow_parity"]["ok"] is False
    assert "tests: Brand-new gate" in r["jobs"]["workflow_parity"]["note"]
    assert r["workflow"]["unmirrored"] == ["tests: Brand-new gate"]
    assert "smoke_pytest" in ran(rec)  # the mirrored jobs still ran
    assert "first workflow_parity" in capsys.readouterr().out


def test_missing_or_broken_target_workflow_is_infra(tmp_path):
    deps, _, rec = make(tmp_path, git=FakeGit(workflow=None))
    assert CI.main(argv(tmp_path), deps) == 2 and rec["shell"] == []
    deps2, _, rec2 = make(tmp_path, git=FakeGit(workflow="jobs: [unclosed"))
    assert CI.main(argv(tmp_path), deps2) == 2 and rec2["shell"] == []


def test_plan_on_main_workflow_selects_every_job_with_its_timeout_and_line():
    plan, unmirrored = CI.plan_jobs(MAIN_WF)
    assert unmirrored == []
    assert [(j.name, j.workflow_job, j.timeout_min, j.line) for j in plan] == [
        (j.name, j.workflow_job, j.timeout_min, j.line) for j in CI.JOBS
    ]


# ---------------------------------------------------------------- zero tests is a failure


@pytest.mark.parametrize(
    "job,tap",
    [
        (
            "journeys",
            "TAP version 13\n1..0\n# tests 0\n# pass 0\n# skipped 0\n# todo 0\n",
        ),
        ("journeys", "TAP version 13\n1..0\n"),
        ("security_tenant_isolation", "TAP version 13\n# tests 0\n"),
    ],
)
def test_tap_with_zero_tests_fails_even_with_rc0(tmp_path, job, tap):
    deps, _, _ = make(tmp_path, taps={job: tap})
    assert CI.main(argv(tmp_path), deps) == 1
    j = ledger(tmp_path)[0]["jobs"][job]
    assert j["rc"] == 0 and j["ok"] is False and "zero tests" in j["note"]


def test_tap_without_any_count_fails(tmp_path):
    deps, _, _ = make(tmp_path, taps={"journeys": "TAP version 13\nok 1 - x\n"})
    assert CI.main(argv(tmp_path), deps) == 1
    assert ledger(tmp_path)[0]["jobs"]["journeys"]["note"] == "no test count in TAP"


@pytest.mark.parametrize(
    "job,out",
    [
        ("uptime_cron", "TAP version 13\n1..0\n# tests 0\n# pass 0\n"),
        ("uptime_cron", "\u2139 tests 0\n\u2139 pass 0\n"),
        ("smoke_pytest", "\nno tests ran in 0.01s\n"),
        ("dpa_guards", "collected 0 items\n"),
        ("worker_vitest", "No test files found, exiting with code 0\n"),
        ("run_tests", "== 3/6 worker\n# tests 0\nALL GREEN\n"),
    ],
)
def test_test_job_log_showing_zero_tests_fails_even_with_rc0(tmp_path, job, out):
    deps, _, _ = make(tmp_path, logs={job: out})
    assert CI.main(argv(tmp_path), deps) == 1
    j = ledger(tmp_path)[0]["jobs"][job]
    assert j["rc"] == 0 and j["ok"] is False and j["note"].startswith("zero tests ran")


def test_nonzero_counts_do_not_trip_the_zero_check(tmp_path):
    logs = {
        "uptime_cron": "1..10\n# tests 10\n",
        "smoke_pytest": "12 passed, 0 failed in 1s\n",
    }
    deps, _, _ = make(tmp_path, logs=logs)
    assert CI.main(argv(tmp_path), deps) == 0


# ---------------------------------------------------------------- absolute paths, changed-file list (14 Dec false green)


def test_relative_state_dir_hands_jobs_absolute_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    deps, _, rec = make(tmp_path)
    assert CI.main(["--state-dir", "ci", "--python", "./venv/bin/python"], deps) == 0
    env = rec["shell"][0]["env"]
    rt = Path(env["RUNNER_TEMP"])
    assert rt.is_absolute() and (tmp_path / "ci").resolve() in rt.parents
    assert (rt / "gj.txt").read_text().splitlines() == FILES
    assert Path(env["TMPDIR"]).is_absolute()
    assert Path(env["PATH"].split(":")[0]).is_absolute()  # python shim dir
    assert env["PYTHON"] == str(tmp_path / "venv" / "bin" / "python")
    assert Path(env["WRANGLER_BIN"]).is_absolute()
    assert all(Path(s["cwd"]).is_absolute() for s in rec["shell"])
    assert Path(ledger(tmp_path)[0]["log"]).is_absolute()


@pytest.mark.parametrize("content", [None, ""])
def test_missing_or_empty_changed_list_fails_changed_scope_jobs(
    tmp_path, monkeypatch, content
):
    def write(rt, files):
        if content is not None:
            (rt / "gj.txt").write_text(content)

    monkeypatch.setattr(CI, "write_changed_list", write)
    deps, _, rec = make(tmp_path)
    assert CI.main(argv(tmp_path), deps) == 1
    jobs = ledger(tmp_path)[0]["jobs"]
    for name in ("secret_scan", "sast", "js_syntax"):
        assert jobs[name]["ok"] is False and jobs[name]["rc"] == 1, name
        assert "changed-file list" in jobs[name]["note"], name
        assert name not in ran(rec), name  # never run blind
    # jobs that never read gj.txt are unaffected
    assert jobs["check_config"]["ok"] is True


def test_empty_changed_list_is_fine_when_nothing_changed(tmp_path):
    deps, _, rec = make(tmp_path, git=FakeGit(diff=["deliverables/other/z.py"]))
    assert CI.main(argv(tmp_path), deps) == 0
    assert ledger(tmp_path)[0]["jobs"]["sast"]["ok"] is True
    assert "sast" not in ran(rec)


@pytest.mark.parametrize(
    "line",
    [
        "bash: line 1: ../ci/logs/x/runner_temp/gj.txt: No such file or directory\n",
        "grep: {rt}/py.txt: No such file or directory\nno changed Python\n",
    ],
)
def test_rc0_with_missing_runner_temp_file_in_log_fails(tmp_path, line):
    deps, _, rec = make(tmp_path, logs={"sast": "PLACEHOLDER"})
    orig = deps.shell

    def shell(cmd, cwd, env, timeout_s, log):
        rc = orig(cmd, cwd, env, timeout_s, log)
        if rec["shell"][-1]["job"] == "sast":
            log.write_text(
                log.read_text().replace(
                    "PLACEHOLDER", line.format(rt=env["RUNNER_TEMP"])
                )
            )
        return rc

    deps.shell = shell
    assert CI.main(argv(tmp_path), deps) == 1
    j = ledger(tmp_path)[0]["jobs"]["sast"]
    assert j["rc"] == 0 and j["ok"] is False
    assert j["note"].startswith("RUNNER_TEMP file missing")


def test_unrelated_no_such_file_line_does_not_fail(tmp_path):
    deps, _, _ = make(
        tmp_path, logs={"check_config": "ls: /etc/foo: No such file or directory\n"}
    )
    assert CI.main(argv(tmp_path), deps) == 0
