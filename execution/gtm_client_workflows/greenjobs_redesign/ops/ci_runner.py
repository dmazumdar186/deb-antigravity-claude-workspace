"""GreenJobs CI runner: every greenjobs-ci.yml job, off GitHub Actions.

description: GitHub Actions refuses every job on this repo (account payments /
  spending limit, 2026-11-30), so CI runs the way prod ops already do: a Claude
  cloud scheduled task runs this script. It fetches --ref (a branch, default
  main, or a 40-hex sha), and if that sha has no full-parity row in the ledger it
  checks the sha out into a throwaway `git worktree add` under
  .tmp/greenjobs_ci/wt-<sha12> and runs EVERY job that THE TARGET SHA'S OWN
  .github/workflows/greenjobs_ci.yml defines (read with `git show <sha>:<path>`,
  never main's copy: a hotfix tree with only sast + tests gets only those), with
  the workflow's own run commands. A runner job (JOBS below, each with its main
  source line) is selected when each of its commands appears verbatim in one of
  the target's run steps; it takes that workflow job's timeout-minutes. A target
  run step that no selected job mirrors fails the run (job "workflow_parity"),
  so the runner is never silently weaker than the workflow. On main: secret_scan, sast, js_syntax, check_config
  (job sast), install, playwright, smoke_pytest, dpa_guards (python-pytest),
  run_tests, uptime_cron (tests), worker_vitest (worker-vitest), journeys
  (journeys) and security_tenant_isolation (security-tenant-isolation, against a
  local `wrangler dev` on port 8787 in its own process group). Each command runs
  as `bash -e -c` (GitHub's default shell) in the worktree with a `python` shim
  pointing at --python, RUNNER_TEMP set to a per-run folder and a private TMPDIR
  (every path handed to jobs is absolute: --state-dir is resolved at parse time).
  secret_scan, sast and js_syntax see only the changed GreenJobs files: the
  workflow's path list + filter applied to `git diff <base> <sha>`, where base is
  --base, else `git merge-base <sha> <remote>/main`, else (the sha is already on
  main) its first parent, else the root commit (the workflow's "scan everything").
  The run passes only if every job exits 0, run_tests prints ALL GREEN, no
  journey or security test is skipped/todo in its TAP, each TAP counts at least
  one test, and no test job's log shows zero tests (`1..0`, `# tests 0`,
  "collected 0 items", "no tests ran", "No test files found"). A job that reads
  $RUNNER_TEMP/gj.txt fails without running if that list is missing (or empty while
  files changed), and any job whose log says "No such file or directory" for a
  RUNNER_TEMP path fails even at rc 0 (sast's "no changed Python" exit 0 on a missing
  list was a false green). It always removes the
  worktree (`git worktree remove --force`, never rm -rf), appends a ledger row,
  optionally posts a GitHub commit status (context greenjobs-ci/cloud) and, with
  --alert, sends the first failing job to the operator's Telegram through
  go_live_monitor.telegram (telegram_alert.py). Idempotent on the sha: a sha with
  a full-parity row (exit 0 or 1, a "workflow" record and a "jobs" dict covering
  every job it lists) is a no-op; a row from the older run_tests-only runner (no
  "jobs") is re-tested;
  an infrastructure error (exit 2) is not recorded, so the next run retries. A
  timeout (per job: the workflow job's timeout-minutes; overall: --timeout-min)
  counts as a failure (recorded, not retried hourly).
  NOT A RELEASE GATE: a pass here does not satisfy release.py verify_ci_green,
  which still needs GitHub's own greenjobs-ci check for the exact sha; changing
  that gate is the operator's decision.
inputs: [--remote origin] [--ref main | <40-hex sha>] (alias --branch)
  [--base <sha>] [--timeout-min 45] [--force] [--status | --no-status] [--alert]
  [--state-dir .tmp/greenjobs_ci] [--python python3];
  env GH_TOKEN (for --status via `gh api`), TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID (for --alert)
outputs: one stdout line (pass / FAIL with first failing job / no-op);
  ledger <state-dir>/ledger.jsonl {sha, ref, base, changed_files, started,
  finished, exit, duration_s, log, log_sha256, jobs {name: {rc, secs, ok}},
  workflow {path, blob (the target's greenjobs_ci.yml blob sha), jobs,
  unmirrored}, versions, hostname, summary, status}; per-job logs in
  <state-dir>/logs/<sha12>-<stamp>/<job>.log (commands and output only, never
  the environment); exit 0 pass or no-op, 1 a job failed (or timed out),
  2 infrastructure error
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORKFLOW = ".github/workflows/greenjobs_ci.yml"
SUITE = "deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh"
WORKER_DIR = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WRANGLER_REL = f"{WORKER_DIR}/node_modules/.bin/wrangler"
REPO_SLUG = "dmazumdar186/deb-antigravity-claude-workspace"
CONTEXT = "greenjobs-ci/cloud"
TAIL_LINES = 200
# 2026-11-30 real run (c74e1d5): the cloud proxy refused the status POST: "Write access to this
# GitHub API path is not permitted through this proxy. (HTTP 403)". So the status step is opt-in
# (--status) and a refusal is a warning plus a ledger note; it never changes the exit code.
STATUS_DEFAULT = False
OVERALL_TIMEOUT_MIN = 45.0

# Changed-files scope: greenjobs_ci.yml step "Changed GreenJobs files" (lines 57-72), verbatim path list + filter.
CHANGED_PATHS = (
    "execution/gtm_client_workflows/greenjobs_redesign",
    "deliverables/greenjobs_migration_2026-11-06",
    "tests/greenjobs_redesign",
    ".github/workflows",
)
CHANGED_RE = re.compile(r"(greenjobs|^\.github/workflows/greenjobs_)")
# Same pattern as the workflow's `grep -Eq '^# (skipped|todo) [1-9]|# SKIP'` (journeys, security).
SKIP_RE = re.compile(r"^# (skipped|todo) [1-9]|# SKIP", re.MULTILINE)
# A test job that ran zero tests is a false green: node TAP/spec summary, TAP plan, pytest, vitest.
ZERO_RE = re.compile(
    r"^\s*(?:# |\u2139 )tests 0\b|^1\.\.0\b|\bcollected 0 items\b|\bno tests ran\b|No test files found",
    re.MULTILINE,
)
TAP_COUNT_RE = re.compile(r"^# tests (\d+)\s*$", re.MULTILINE)
TAP_PLAN_RE = re.compile(r"^1\.\.(\d+)\b", re.MULTILINE)
# The changed-file list every changed-scope job reads. A job that cannot read it can still exit 0
# (sast: `[ ! -s py.txt ] && exit 0`), a false green with zero files scanned (seen 14 Dec, relative
# RUNNER_TEMP), so the runner checks it before the job and scans the log for a missing RUNNER_TEMP file.
CHANGED_LIST = "gj.txt"
MISSING_RE = re.compile(r"No such file or directory")

# security-tenant-isolation: the workflow's "Start wrangler dev" step (lines 257-265), done natively so the
# server runs in its own process group and only that group is killed (the workflow's `pkill -f` is too broad).
DEV_PORT = 8787
HEALTH_URL = f"http://localhost:{DEV_PORT}/api/health"
HEALTH_TRIES = 60
DEV_ARGS = (
    "dev",
    "--local",
    "--config",
    ".tmp/security_qa/wrangler.toml",
    "--persist-to",
    ".tmp/security_qa/state",
    "--port",
    str(DEV_PORT),
)

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # cloud has env vars only; .env is optional
    pass


@dataclass(frozen=True)
class Job:
    """One runner job = one or more workflow run steps, verbatim. `line` is the step's line in WORKFLOW."""

    name: str
    workflow_job: str
    line: int
    run: str
    timeout_min: int  # the workflow job's timeout-minutes
    cwd: str = ""  # relative to the worktree (workflow defaults.run.working-directory)
    env: tuple[
        tuple[str, str], ...
    ] = ()  # step env from the workflow (values are workflow literals)
    changed_only: bool = False  # workflow `if: steps.changed.outputs.count != '0'`
    tap: str = ""  # TAP file under RUNNER_TEMP that must exist and carry no skip/todo
    pre: tuple[str, ...] = ()  # steps before the local server (security job only)
    server: bool = False  # start wrangler dev between `pre` and `run`
    tests: bool = False  # a test job: a log that shows zero tests ran is a failure


INSTALL = (
    "python -m pip install --quiet -r execution/gtm_client_workflows/greenjobs_redesign/requirements-greenjobs.txt\n"
    "npm ci --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker\n"
)
PLAYWRIGHT = (
    "npm install --no-save --no-package-lock --prefix . playwright@1.63.0\n"
    "npx --prefix . playwright install --with-deps chromium\n"
)

JOBS: tuple[Job, ...] = (
    Job(
        "secret_scan",
        "sast",
        74,
        'mapfile -t files < "$RUNNER_TEMP/gj.txt"\n'
        'python execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py scan-secrets "${files[@]}"\n',
        10,
        changed_only=True,
    ),
    Job(
        "sast",
        "sast",
        80,
        'grep -E \'\\.py$\' "$RUNNER_TEMP/gj.txt" > "$RUNNER_TEMP/py.txt" || true\n'
        'if [ ! -s "$RUNNER_TEMP/py.txt" ]; then echo "no changed Python"; exit 0; fi\n'
        "python -m pip install --quiet ruff semgrep\n"
        'mapfile -t files < "$RUNNER_TEMP/py.txt"\n'
        'python execution/infrastructure/workspace_sast.py --files "${files[@]}"\n',
        10,
        changed_only=True,
    ),
    Job(
        "js_syntax",
        "sast",
        89,
        'grep -E \'\\.(m?js)$\' "$RUNNER_TEMP/gj.txt" | while read -r f; do node --check "$f"; done\n',
        10,
        changed_only=True,
    ),
    Job(
        "check_config",
        "sast",
        94,
        "python execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py check-config",
        10,
    ),
    # One install for the whole worktree: the tests-job block (line 153) is a superset of python-pytest 118,
    # journeys 210, security 245 and worker-vitest 190 (`npm ci` with working-directory = the --prefix dir).
    Job("install", "tests", 153, INSTALL, 30),
    Job("playwright", "tests", 158, PLAYWRIGHT, 30),  # same text at 121 and 213
    Job(
        "smoke_pytest",
        "python-pytest",
        126,
        "python -m pytest tests/greenjobs_redesign/smoke -q",
        20,
        tests=True,
    ),
    Job(
        "dpa_guards",
        "python-pytest",
        129,
        "python -m pytest -q tests/greenjobs_redesign/test_dpa_guards.py tests/greenjobs_redesign/test_strategies_cv_fetch.py tests/greenjobs_redesign/test_repo_member_data.py",
        20,
        tests=True,
    ),
    Job(
        "run_tests",
        "tests",
        163,
        f"bash {SUITE}",
        30,
        env=(("PYTHON", "python"),),
        tests=True,
    ),
    Job(
        "uptime_cron",
        "tests",
        168,
        "node --no-warnings --test tests/greenjobs_redesign/platform/uptime_cron.test.mjs",
        30,
        tests=True,
    ),
    Job(
        "worker_vitest",
        "worker-vitest",
        193,
        "npm test",
        15,
        cwd=WORKER_DIR,
        tests=True,
    ),
    Job(
        "journeys",
        "journeys",
        218,
        "set -o pipefail\n"
        "node --no-warnings --test --test-concurrency=1 --test-reporter=tap \\\n"
        '  tests/greenjobs_redesign/journeys/journey_*.test.mjs | tee "$RUNNER_TEMP/journeys.tap"\n'
        "if grep -Eq '^# (skipped|todo) [1-9]|# SKIP' \"$RUNNER_TEMP/journeys.tap\"; then\n"
        '  echo "::error::journey skipped or blocked (see TAP output)"; exit 1\n'
        "fi\n",
        30,
        tap="journeys.tap",
        tests=True,
    ),
    Job(
        "security_tenant_isolation",
        "security-tenant-isolation",
        267,
        "set -o pipefail\n"
        "node --no-warnings --test --test-reporter=tap \\\n"
        '  tests/greenjobs_redesign/security/security_routes*.test.mjs | tee "$RUNNER_TEMP/security.tap"\n'
        "if grep -Eq '^# (skipped|todo) [1-9]|# SKIP' \"$RUNNER_TEMP/security.tap\"; then\n"
        '  echo "::error::security test skipped"; exit 1\n'
        "fi\n",
        25,
        tap="security.tap",
        tests=True,
        pre=(
            "node tests/greenjobs_redesign/security/local_worker_setup.mjs",  # line 248
            (  # line 251
                "CFG=(--local --config .tmp/security_qa/wrangler.toml --persist-to .tmp/security_qa/state)\n"
                '"$WRANGLER_BIN" d1 execute DB "${CFG[@]}" --file deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql </dev/null\n'
                '"$WRANGLER_BIN" d1 migrations apply DB "${CFG[@]}" </dev/null\n'
            ),
        ),
        server=True,
    ),
)
JOB_NAMES = tuple(j.name for j in JOBS)
# Workflow steps done natively here instead of verbatim (the parity test checks their key text instead).
NATIVE_STEPS = {
    "Changed GreenJobs files": "diff_base + changed_files (CHANGED_PATHS, CHANGED_RE; base per --ref/--base)",
    "Start wrangler dev on localhost:8787 and wait for /api/health": "run_server_job (port check, own process group)",
    "Stop the wrangler dev process this job started": "stop_group (kills only that process group, never pkill)",
}
# Workflow steps covered by an equivalent runner command: (workflow job, run text) -> runner job.
EQUIVALENT_STEPS = {
    ("worker-vitest", "npm ci"): "install"
}  # npm ci in WORKER_DIR == npm ci --prefix WORKER_DIR

TIER_RE = re.compile(r"^== (\S+) ")
FAIL_RES = (
    re.compile(r"^FAILED (\S+)"),  # pytest short summary
    re.compile(r"^ERROR (\S+)"),  # pytest collection/setup error
    re.compile(r"^not ok \d+ - (.+)$"),  # node --test (TAP)
    re.compile(r"^[✖x] (.+?)(?: \(\d|$)"),  # node --test spec reporter
    re.compile(r"^(FAIL: .+)$"),  # run_tests.sh own checks
    re.compile(r"^(AssertionError.*|Traceback .*)$"),  # inline python tiers
)


class InfraError(Exception):
    """git / filesystem failure: not a test result."""


def real_shell(
    cmd: str, cwd: Path, env: dict[str, str], timeout_s: float, log: Path
) -> int | None:
    """`bash -e -c cmd` (GitHub's default shell) in its own process group; output appended to log.
    Returns the exit code, or None on timeout (the whole group is killed)."""
    try:
        with log.open("ab") as out:
            p = subprocess.Popen(
                ["bash", "-e", "-c", cmd],
                cwd=str(cwd),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError as exc:
        with log.open("a", encoding="utf-8") as f:
            f.write(f"runner: could not start bash: {type(exc).__name__}\n")
        return 127
    try:
        return p.wait(timeout=max(1.0, timeout_s))
    except subprocess.TimeoutExpired:
        return None
    finally:
        if p.poll() is None:  # timeout, or the runner itself is being stopped
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                p.kill()
            p.wait()


def real_start_server(
    argv: list[str], cwd: Path, env: dict[str, str], log: Path
) -> subprocess.Popen:
    """Start the server as the leader of a NEW process group (pgid == pid), so cleanup can kill exactly it."""
    with log.open("ab") as out:
        return subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def real_port_in_use(port: int) -> bool:
    """True if anything answers on localhost:port or the port cannot be bound."""
    for host in ("127.0.0.1", "::1"):
        fam = socket.AF_INET6 if ":" in host else socket.AF_INET
        try:
            with socket.socket(fam, socket.SOCK_STREAM) as s:
                s.settimeout(1.0)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", port))
    except OSError:
        return True
    return False


def real_health(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return 200 <= r.status < 300
    except Exception:  # noqa: BLE001 - any failure means "not healthy yet"
        return False


def _pkg_version(p: Path) -> str | None:
    try:
        v = json.loads(p.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return v if isinstance(v, str) else None


def real_versions(wt: Path, env: dict[str, str]) -> dict[str, str | None]:
    """Tool versions only (no paths, no environment values)."""

    def out(cmd: list[str]) -> str | None:
        try:
            r = subprocess.run(
                cmd,
                cwd=str(wt),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        s = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
        return s[0][:80] if r.returncode == 0 and s else None

    return {
        "python": out(["python", "--version"]),
        "node": out(["node", "--version"]),
        "npm": out(["npm", "--version"]),
        "wrangler": _pkg_version(
            wt / WORKER_DIR / "node_modules" / "wrangler" / "package.json"
        ),
        "playwright": _pkg_version(wt / "node_modules" / "playwright" / "package.json"),
    }


@dataclass
class Deps:
    """Side effects, injectable for tests."""

    run: Callable[..., subprocess.CompletedProcess] = subprocess.run  # git
    shell: Callable[[str, Path, dict[str, str], float, Path], int | None] = real_shell
    start_server: Callable[[list[str], Path, dict[str, str], Path], Any] = (
        real_start_server
    )
    port_in_use: Callable[[int], bool] = real_port_in_use
    health: Callable[[str], bool] = real_health
    killpg: Callable[[int, int], None] = os.killpg
    versions: Callable[[Path, dict[str, str]], dict[str, str | None]] = real_versions
    hostname: Callable[[], str] = socket.gethostname
    sleep: Callable[[float], None] = time.sleep
    post_status: Callable[[str, str, str], tuple[bool, str]] = None  # type: ignore[assignment]
    alert: Callable[[str, Path], bool] = None  # type: ignore[assignment]
    now: Callable[[], float] = time.time


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_ledger(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict):
            rows.append(r)
    return rows


def tested(rows: list[dict[str, Any]], sha: str) -> dict[str, Any] | None:
    """The latest full-parity row for sha. A row from the run_tests-only runner (no "jobs"), one without
    the "workflow" record of which jobs the sha's own greenjobs_ci.yml defined, or one missing any of those
    jobs is not a full-parity result, so that sha is re-tested."""
    for r in reversed(rows):
        jobs, wf = r.get("jobs"), r.get("workflow")
        names = wf.get("jobs") if isinstance(wf, dict) else None
        if (
            r.get("sha") == sha
            and r.get("exit") in (0, 1)
            and isinstance(jobs, dict)
            and isinstance(names, list)
            and names
            and set(names) <= set(jobs)
        ):
            return r
    return None


def append_row(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


def first_failure(lines: list[str]) -> str:
    """'tier 4/6: FAILED tests/...::test_x' for the first failing test, else the first tier gone red."""
    tier = "?"
    for ln in lines:
        s = ln.rstrip()
        m = TIER_RE.match(s)
        if m:
            tier = m.group(1)
            continue
        for rx in FAIL_RES:
            f = rx.match(s.strip())
            if f:
                return f"tier {tier}: {f.group(1)[:200]}"
    if any(ln.strip() == "RED" for ln in lines):
        return f"tier {tier}: RED (no failing test name in output)"
    return "no failing test found in output"


def git(deps: Deps, *args: str, timeout: int = 300) -> str:
    try:
        r = deps.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InfraError(f"git {args[0]}: {type(exc).__name__}") from exc
    if r.returncode != 0:
        raise InfraError(
            f"git {args[0]} exit {r.returncode}: {(r.stderr or '').strip()[:200]}"
        )
    return (r.stdout or "").strip()


def git_ok(deps: Deps, *args: str) -> bool:
    try:
        git(deps, *args)
    except InfraError:
        return False
    return True


SHA_RE = re.compile(r"[0-9a-f]{40}")
BRANCH_RE = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*")


def resolve_ref(deps: Deps, remote: str, ref: str) -> str:
    """Fetch and return the 40-hex sha to test. A branch: fetch it (and main, for the merge-base) and take
    its remote tip. A sha: fetch the remote, then the sha must exist as a commit."""
    if SHA_RE.fullmatch(ref):
        git(deps, "fetch", "--quiet", remote)
        if not git_ok(deps, "cat-file", "-e", f"{ref}^{{commit}}"):
            raise InfraError(f"sha {ref[:12]} not found after fetching {remote}")
        return ref
    if not BRANCH_RE.fullmatch(ref) or ".." in ref or ref.endswith((".lock", "/")):
        raise InfraError(f"refusing ref {ref!r}: not a branch name or a 40-hex sha")
    git(deps, "fetch", "--quiet", remote, *dict.fromkeys(("main", ref)))
    sha = git(deps, "rev-parse", "--verify", f"refs/remotes/{remote}/{ref}^{{commit}}")
    if not SHA_RE.fullmatch(sha):
        raise InfraError(f"unexpected sha {sha!r}")
    return sha


def diff_base(deps: Deps, remote: str, sha: str, base: str | None) -> str:
    """--base, else merge-base(sha, <remote>/main), else the first parent when sha is already on main
    (the push-to-main case: the workflow diffs against github.event.before), else the root commit.
    """
    cand = base
    if not cand:
        try:
            cand = git(deps, "merge-base", sha, f"refs/remotes/{remote}/main")
        except InfraError:
            cand = ""
        if cand == sha:
            cand = f"{sha}^1"
    if cand and git_ok(deps, "cat-file", "-e", f"{cand}^{{commit}}"):
        return git(deps, "rev-parse", "--verify", f"{cand}^{{commit}}")
    return git(deps, "rev-list", "--max-parents=0", sha).splitlines()[
        -1
    ]  # workflow: scan everything


def changed_files(deps: Deps, base: str, sha: str) -> list[str]:
    out = git(
        deps,
        "diff",
        "--name-only",
        "--diff-filter=ACMR",
        base,
        sha,
        "--",
        *CHANGED_PATHS,
    )
    return [f for f in out.splitlines() if f.strip() and CHANGED_RE.search(f)]


def tap_problem(tap: Path) -> str | None:
    """None if the TAP ran at least one test and has no skip/todo; else the reason."""
    try:
        txt = tap.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "no TAP output"
    if not txt.strip():
        return "empty TAP output"
    if SKIP_RE.search(txt):
        return "skipped/todo test in TAP"
    counts = TAP_COUNT_RE.findall(txt) or TAP_PLAN_RE.findall(txt)
    if not counts:
        return "no test count in TAP"
    if int(counts[-1]) == 0:
        return "zero tests in TAP (1..0 / # tests 0)"
    return None


def zero_tests(log: Path) -> str | None:
    """The first line of a test job's log showing that zero tests ran, else None."""
    try:
        txt = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = ZERO_RE.search(txt)
    return f"zero tests ran ({m.group(0).strip()})" if m else None


def write_changed_list(rt: Path, files: list[str]) -> None:
    """$RUNNER_TEMP/gj.txt: one changed GreenJobs file per line (the workflow's `changed` step output)."""
    (rt / CHANGED_LIST).write_text("".join(f + "\n" for f in files), encoding="utf-8")


def changed_list_problem(job: Job, rt: Path, files: list[str]) -> str | None:
    """None unless the job reads $RUNNER_TEMP/gj.txt and that list is absent, or empty while files changed."""
    if not any(f"$RUNNER_TEMP/{CHANGED_LIST}" in c for c in (*job.pre, job.run)):
        return None
    p = rt / CHANGED_LIST
    if not p.is_file():
        return f"changed-file list missing ({p})"
    if files and not p.read_text(encoding="utf-8", errors="replace").strip():
        return f"changed-file list empty but {len(files)} files changed ({p})"
    return None


def missing_runner_temp_file(log: Path, rt: Path) -> str | None:
    """The first log line saying a RUNNER_TEMP file was not found (a false green even at rc 0), else None."""
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for ln in lines:
        if MISSING_RE.search(ln) and (
            str(rt) in ln or "runner_temp" in ln or "RUNNER_TEMP" in ln
        ):
            return f"RUNNER_TEMP file missing ({ln.strip()[:200]})"
    return None


def workflow_at(deps: Deps, sha: str) -> tuple[str, str]:
    """The target sha's own greenjobs_ci.yml (text, blob sha): the job list comes from it, never from main."""
    try:
        blob = git(deps, "rev-parse", "--verify", f"{sha}:{WORKFLOW}")
    except InfraError as exc:
        raise InfraError(f"{WORKFLOW} not found at {sha[:12]}: {exc}") from exc
    return git(deps, "show", f"{sha}:{WORKFLOW}"), blob


def _step_lines(s: str) -> list[str]:
    return [ln.strip() for ln in s.strip().splitlines() if ln.strip()]


def _covers(step_run: str, cmd: str) -> bool:
    """True if every line of cmd appears as one contiguous block in the step's run text."""
    want, have = _step_lines(cmd), _step_lines(step_run)
    return bool(want) and any(
        have[i : i + len(want)] == want for i in range(len(have) - len(want) + 1)
    )


def plan_jobs(text: str) -> tuple[list[Job], list[str]]:
    """Runner jobs the target workflow defines (each command found verbatim in one of its run steps, with that
    workflow job's timeout and step line), plus the target's run steps no selected job mirrors."""
    try:
        import yaml
    except ImportError as exc:
        raise InfraError("PyYAML missing (requirements-greenjobs.txt)") from exc
    try:
        wf = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise InfraError(f"{WORKFLOW} does not parse: {type(exc).__name__}") from exc
    if not isinstance(wf, dict) or not isinstance(wf.get("jobs"), dict):
        raise InfraError(f"{WORKFLOW} has no jobs")
    lines = text.splitlines()
    steps = []  # (workflow job, step name, run, timeout-minutes, line)
    for jname, job in wf["jobs"].items():
        for st in (job or {}).get("steps") or []:
            if isinstance(st, dict) and isinstance(st.get("run"), str):
                name = str(st.get("name", ""))
                line = next(
                    (
                        i + 1
                        for i, ln in enumerate(lines)
                        if ln.strip() == f"- name: {name}"
                    ),
                    0,
                )
                steps.append(
                    (jname, name, st["run"], int(job.get("timeout-minutes", 360)), line)
                )
    plan: list[Job] = []
    for j in JOBS:
        cmds = (*j.pre, j.run)
        if not all(any(_covers(st[2], c) for st in steps) for c in cmds):
            continue
        homes = [st for st in steps if _covers(st[2], j.run)]
        # prefer the workflow job the runner job was written for (playwright: tests, not python-pytest)
        home = next((st for st in homes if st[0] == j.workflow_job), homes[0])
        plan.append(replace(j, workflow_job=home[0], timeout_min=home[3], line=home[4]))
    mine = [c for j in plan for c in (*j.pre, j.run)]
    names = {j.name for j in plan}
    unmirrored = [
        f"{jn}: {name}"
        for jn, name, run, _t, _l in steps
        if name not in NATIVE_STEPS
        and EQUIVALENT_STEPS.get((jn, run.strip())) not in names
        and not any(_covers(c, run) for c in mine)
    ]
    return plan, unmirrored


def make_env(python: str, runner_temp: Path, shim: Path, wt: Path) -> dict[str, str]:
    """Child environment: the caller's, plus a `python` shim, RUNNER_TEMP, a private TMPDIR, WRANGLER_BIN."""
    # Private TMPDIR: the export bot's run lock lives in the temp dir, so a concurrent suite
    # elsewhere on the machine would otherwise fail 2 DPA tests (seen 30 Nov). It must sit OUTSIDE
    # the repo: the import's PII guard refuses exports under a git checkout (8 tests failed with a
    # TMPDIR inside the worktree), and short: Chromium in dashboard_dom.test.mjs aborts on a long
    # TMPDIR (socket path limit). One stable dir, reused per run; pytest rotates its own folders.
    tmp = (Path(tempfile.gettempdir()) / "greenjobs_ci_tmp").resolve()
    tmp.mkdir(parents=True, exist_ok=True)
    shim.mkdir(parents=True, exist_ok=True)
    target = shutil.which(python) or python
    link = shim / "python"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(target)
    return dict(
        os.environ,
        PATH=f"{shim}{os.pathsep}{os.environ.get('PATH', '')}",
        PYTHON=python,
        RUNNER_TEMP=str(runner_temp.resolve()),
        TMPDIR=str(tmp),
        TEMP=str(tmp),
        TMP=str(tmp),
        WRANGLER_BIN=str(wt / WRANGLER_REL),
        CI="true",
    )


def run_server_job(
    job: Job,
    deps: Deps,
    wt: Path,
    env: dict[str, str],
    log: Path,
    deadline: float,
    rt: Path,
) -> tuple[int | None, str]:
    """security-tenant-isolation: pre steps, port check, wrangler dev in its own group, tests, kill that group."""

    def left() -> float:
        return deadline - deps.now()

    def note(msg: str) -> None:
        with log.open("a", encoding="utf-8") as f:
            f.write(f"runner: {msg}\n")

    for cmd in job.pre:
        rc = deps.shell(cmd, wt, env, left(), log)
        if rc != 0:
            return rc, "setup step failed" if rc is not None else "timeout"
    if deps.port_in_use(DEV_PORT):
        note(
            f"port {DEV_PORT} already in use; refusing to test a server this run did not start"
        )
        return 1, f"port {DEV_PORT} in use"
    dev_log = rt / "wrangler-dev.log"
    proc = deps.start_server([env["WRANGLER_BIN"], *DEV_ARGS], wt, env, dev_log)
    pgid = proc.pid
    try:
        healthy = False
        for i in range(1, HEALTH_TRIES + 1):
            if proc.poll() is not None:
                note(f"wrangler dev exited early (rc {proc.poll()})")
                break
            if deps.health(HEALTH_URL):
                note(f"healthy after {i}s")
                healthy = True
                break
            if left() <= 0:
                break
            deps.sleep(1)
        if not healthy:
            note("wrangler dev did not answer /api/health")
            return 1, "wrangler dev not healthy"
        rc = deps.shell(job.run, wt, env, left(), log)
        return rc, ("" if rc == 0 else "tests failed" if rc is not None else "timeout")
    finally:
        stop_group(deps, proc, pgid)
        try:
            with log.open("ab") as f:
                f.write(b"runner: wrangler dev log follows\n")
                f.write(dev_log.read_bytes()[-20000:])
        except OSError:
            pass


def stop_group(deps: Deps, proc: Any, pgid: int) -> None:
    """Kill only the process group this run started: SIGTERM, up to 10 s grace, then SIGKILL."""
    for sig, grace in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        try:
            deps.killpg(pgid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=grace)
            return
        except subprocess.TimeoutExpired:
            continue


def run_jobs(
    a: argparse.Namespace,
    deps: Deps,
    wt: Path,
    run_dir: Path,
    files: list[str],
    started: float,
    plan: list[Job],
) -> tuple[dict[str, dict[str, Any]], dict[str, str | None]]:
    rt = (run_dir / "runner_temp").resolve()
    rt.mkdir(parents=True, exist_ok=True)
    write_changed_list(rt, files)
    env = make_env(a.python, rt, (run_dir / "bin").resolve(), wt.resolve())
    deadline = started + a.timeout_min * 60
    results: dict[str, dict[str, Any]] = {}
    for job in plan:
        log = run_dir / f"{job.name}.log"
        log.write_text(
            f"# job {job.name} (workflow job {job.workflow_job}, {WORKFLOW}:{job.line})\n"
            + "".join(f"$ {c}\n" for c in (*job.pre, job.run)),
            encoding="utf-8",
        )
        t0 = deps.now()
        res: dict[str, Any] = {}
        budget = min(job.timeout_min * 60, deadline - t0)
        missing = changed_list_problem(job, rt, files)
        if missing:
            # never run a changed-scope job blind: it would scan nothing and exit 0
            rc, why = 1, missing
            with log.open("a", encoding="utf-8") as f:
                f.write(f"runner: {missing}\n")
        elif budget <= 0:
            rc, why = None, "not run: overall timeout"
        elif job.changed_only and not files:
            rc, why = 0, ""
            res["note"] = "no changed GreenJobs files (workflow if: count != '0')"
        elif job.server:
            rc, why = run_server_job(job, deps, wt, env, log, t0 + budget, rt)
        else:
            jenv = dict(env, **dict(job.env))
            rc = deps.shell(job.run, wt / job.cwd if job.cwd else wt, jenv, budget, log)
            why = "timeout" if rc is None else ""
        ok = rc == 0
        if ok:
            gone = missing_runner_temp_file(log, rt)
            if gone:
                ok, why = False, gone
        if ok and job.tap:
            skip = tap_problem(rt / job.tap)
            if skip:
                ok, why = False, skip
        if ok and job.tests:
            zero = zero_tests(log)
            if zero:
                ok, why = False, zero
        if ok and job.name == "run_tests" and "ALL GREEN" not in _tail(log):
            ok, why = False, "exit 0 without ALL GREEN"
        res.update(rc=rc, secs=round(deps.now() - t0, 1), ok=ok)
        if why:
            res["note"] = why
        results[job.name] = res
        with log.open("a", encoding="utf-8") as f:
            f.write(f"# result rc={rc} ok={ok} {why}\n")
    try:
        versions = deps.versions(wt, env)
    except Exception as exc:  # noqa: BLE001 - versions are advice, never fail the run
        versions = {"error": type(exc).__name__}
    return results, versions


def _tail(log: Path) -> list[str]:
    try:
        return [
            ln.strip()
            for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()[
                -TAIL_LINES:
            ]
        ]
    except OSError:
        return []


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def real_post_status(sha: str, state: str, description: str) -> tuple[bool, str]:
    cmd = [
        "gh",
        "api",
        "-X",
        "POST",
        f"repos/{REPO_SLUG}/statuses/{sha}",
        "-f",
        f"state={state}",
        "-f",
        f"context={CONTEXT}",
        "-f",
        f"description={description[:140]}",
    ]
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}"
    if r.returncode == 0:
        return True, "accepted"
    return False, " ".join(((r.stderr or "") + " " + (r.stdout or "")).split())[:300]


def real_alert(line: str, state_dir: Path) -> bool:
    sys.path.insert(0, str(HERE))
    from go_live_monitor import telegram  # the monitor's own sender; no new one

    return telegram(line, state_dir)


def ci(a: argparse.Namespace, deps: Deps) -> int:
    state = Path(a.state_dir)
    ledger = state / "ledger.jsonl"
    sha = resolve_ref(deps, a.remote, a.ref)
    sha12 = sha[:12]

    prior = tested(read_ledger(ledger), sha)
    if prior and not a.force:
        print(
            f"no-op: {sha12} already tested (exit {prior.get('exit')}, {prior.get('finished')})"
        )
        return 0

    wf_text, wf_blob = workflow_at(deps, sha)
    plan, unmirrored = plan_jobs(wf_text)
    base = diff_base(deps, a.remote, sha, a.base)
    files = changed_files(deps, base, sha)

    wt = state / f"wt-{sha12}"
    state.mkdir(parents=True, exist_ok=True)
    started = deps.now()
    run_dir = (
        state
        / "logs"
        / f"{sha12}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(started))}"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    # a crashed earlier run may have left this worktree registered
    if wt.exists():
        deps.run(
            ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(wt)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    git(deps, "worktree", "prune")
    try:
        git(deps, "worktree", "add", "--detach", "--force", str(wt), sha)
        jobs: dict[str, dict[str, Any]] = {}
        if unmirrored or not plan:
            # the target's workflow has a run step this runner does not carry: running less would be a false green
            jobs["workflow_parity"] = {
                "rc": 1,
                "secs": 0.0,
                "ok": False,
                "note": "not mirrored: " + "; ".join(unmirrored or ["no runnable job"]),
            }
        ran, versions = run_jobs(a, deps, wt, run_dir, files, started, plan)
        jobs.update(ran)
    finally:
        try:
            git(deps, "worktree", "remove", "--force", str(wt))
        except InfraError as exc:
            print(f"warning: worktree cleanup: {exc}", file=sys.stderr)
    finished = deps.now()
    dur = round(finished - started, 1)

    failed = [n for n, j in jobs.items() if not j["ok"]]
    if not failed:
        rc, summary = 0, f"ALL GREEN ({len(jobs)}/{len(jobs)} jobs)"
    else:
        rc = 1
        j = jobs[failed[0]]
        why = j.get("note") or f"rc {j['rc']}"
        if j["rc"] is None and "timeout" in why:
            why = f"timeout ({why})"
        detail = first_failure(_tail(run_dir / f"{failed[0]}.log"))
        summary = (
            f"{len(failed)}/{len(jobs)} jobs failed; first {failed[0]}: {why}; {detail}"
        )

    status = "skipped"
    if a.status:
        ok, detail = deps.post_status(
            sha, "success" if rc == 0 else "failure", f"{summary} ({dur:.0f}s)"
        )
        status = "accepted" if ok else f"refused: {detail}"
        if not ok:
            print(f"warning: commit status not posted: {detail}", file=sys.stderr)

    append_row(
        ledger,
        {
            "sha": sha,
            "ref": a.ref,
            "base": base,
            "changed_files": len(files),
            "started": iso(started),
            "finished": iso(finished),
            "exit": rc,
            "duration_s": dur,
            "log": str(run_dir),
            "log_sha256": {
                p.stem: sha256_file(p) for p in sorted(run_dir.glob("*.log"))
            },
            "jobs": jobs,
            "workflow": {
                "path": WORKFLOW,
                "blob": wf_blob,
                "jobs": list(jobs),
                "unmirrored": unmirrored,
            },
            "versions": versions,
            "hostname": deps.hostname(),
            "summary": summary,
            "status": status,
        },
    )
    if rc == 0:
        print(f"pass: {sha12} {summary} in {dur:.0f}s")
        return 0
    line = f"GreenJobs CI FAIL {sha12}: {summary}"
    print(line)
    if a.alert and not deps.alert(line, state):
        print("warning: telegram alert not sent", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None, deps: Deps | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--remote", default="origin")
    ap.add_argument(
        "--ref",
        dest="ref",
        default="main",
        help="branch name or 40-hex sha (default main)",
    )
    ap.add_argument("--branch", dest="ref", help="alias of --ref (back-compat)")
    ap.add_argument(
        "--base",
        default=None,
        help="diff base for the changed-files jobs (default merge-base with main)",
    )
    ap.add_argument(
        "--timeout-min",
        type=float,
        default=OVERALL_TIMEOUT_MIN,
        help="overall budget, minutes",
    )
    ap.add_argument(
        "--force", action="store_true", help="re-test a sha already in the ledger"
    )
    ap.add_argument(
        "--status",
        action=argparse.BooleanOptionalAction,
        default=STATUS_DEFAULT,
        help="post a GitHub commit status (context greenjobs-ci/cloud); a refusal is a warning",
    )
    ap.add_argument(
        "--alert",
        action="store_true",
        help="send a failure line to Telegram (default off)",
    )
    ap.add_argument("--state-dir", default=str(ROOT / ".tmp" / "greenjobs_ci"))
    ap.add_argument("--python", default=os.environ.get("PYTHON", "python3"))
    a = ap.parse_args(argv)
    # Every path handed to jobs must be absolute: jobs run with cwd = the worktree, so a relative
    # --state-dir made RUNNER_TEMP (and the log dir, shim dir, TMPDIR parents) point nowhere (14 Dec:
    # secret_scan rc 1, sast a false green on a missing py.txt). A path-like --python is made absolute
    # with abspath, not resolve(): resolving a venv's python symlink would drop the venv.
    a.state_dir = str(Path(a.state_dir).resolve())
    if os.sep in a.python or "/" in a.python:
        a.python = os.path.abspath(a.python)
    if (
        deps is None
    ):  # real run: a scheduler's SIGTERM still runs every finally (worktree, wrangler group)
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    d = deps or Deps()
    d.post_status = d.post_status or real_post_status
    d.alert = d.alert or real_alert
    try:
        return ci(a, d)
    except InfraError as exc:
        print(f"infra error: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
