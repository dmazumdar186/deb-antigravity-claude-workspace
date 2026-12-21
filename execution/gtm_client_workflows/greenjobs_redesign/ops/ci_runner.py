"""GreenJobs CI runner: test origin/main without GitHub Actions.

description: GitHub Actions refuses every job on this repo (account payments /
  spending limit, 2026-11-30), so CI runs the way prod ops already do: a Claude
  cloud scheduled task runs this script. It fetches origin/main, and if that sha
  has no row in the ledger it checks the sha out into a throwaway
  `git worktree add` under .tmp/greenjobs_ci/wt-<sha12>, runs the full offline
  suite (deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh) with a
  timeout, always removes the worktree (`git worktree remove --force`, never
  rm -rf), appends a ledger row, optionally posts a GitHub commit status
  (context greenjobs-ci/cloud) and, with --alert, sends the first failing
  tier/test to the operator's Telegram through go_live_monitor.telegram
  (telegram_alert.py). Idempotent: a sha already tested (exit 0 or 1) is a no-op;
  an infrastructure error (exit 2) is not recorded as tested, so the next run
  retries. A suite timeout counts as a failure (recorded, not retried hourly).
inputs: [--remote origin] [--branch main] [--timeout-min 20] [--force]
  [--status | --no-status] [--alert] [--state-dir .tmp/greenjobs_ci] [--python python3];
  env GH_TOKEN (for --status via `gh api`), TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID (for --alert)
outputs: one stdout line (pass / FAIL with first failing tier+test / no-op);
  ledger <state-dir>/ledger.jsonl {sha, started, finished, exit, duration_s, log, summary, status};
  last ~200 suite output lines in <state-dir>/logs/<sha12>-<stamp>.log;
  exit 0 pass or no-op, 1 tests failed (or timed out), 2 infrastructure error
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SUITE = "deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh"
REPO_SLUG = "dmazumdar186/deb-antigravity-claude-workspace"
CONTEXT = "greenjobs-ci/cloud"
TAIL_LINES = 200
# 2026-11-30 real run (c74e1d5): the cloud proxy refused the status POST: "Write access to this
# GitHub API path is not permitted through this proxy. (HTTP 403)". So the status step is opt-in
# (--status) and a refusal is a warning plus a ledger note; it never changes the exit code.
STATUS_DEFAULT = False

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # cloud has env vars only; .env is optional
    pass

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


@dataclass
class Deps:
    """Side effects, injectable for tests."""

    run: Callable[..., subprocess.CompletedProcess] = subprocess.run
    suite: Callable[[Path, str, int], tuple[int | None, list[str]]] = None  # type: ignore[assignment]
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
    for r in reversed(rows):
        if r.get("sha") == sha and r.get("exit") in (0, 1):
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


def real_suite(wt: Path, python: str, timeout_s: int) -> tuple[int | None, list[str]]:
    """Run the suite in its own process group; returns (exit or None on timeout, all output lines)."""
    # Private TMPDIR: the export bot's run lock lives in the temp dir, so a concurrent suite
    # elsewhere on the machine would otherwise fail 2 DPA tests (seen 30 Nov). It must sit OUTSIDE
    # the repo: the import's PII guard refuses exports under a git checkout (8 tests failed with a
    # TMPDIR inside the worktree), and short: Chromium in dashboard_dom.test.mjs aborts on a long
    # TMPDIR (socket path limit). One stable dir, reused per run; pytest rotates its own folders.
    tmp = Path(tempfile.gettempdir()) / "greenjobs_ci_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHON=python, TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp))
    p = subprocess.Popen(  # nosemgrep: python.lang.compatibility.python36.python36-compatibility-Popen1, python.lang.compatibility.python36.python36-compatibility-Popen2 -- workspace requires Python 3.11+, encoding/errors exist since 3.6
        ["bash", SUITE],
        cwd=str(wt),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    )
    try:
        out, _ = p.communicate(timeout=timeout_s)
        return p.returncode, out.splitlines()
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            p.kill()
        out, _ = p.communicate()
        return None, (out or "").splitlines()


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
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False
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
    git(deps, "fetch", "--quiet", a.remote, a.branch)
    sha = git(deps, "rev-parse", f"{a.remote}/{a.branch}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise InfraError(f"unexpected sha {sha!r}")
    sha12 = sha[:12]

    prior = tested(read_ledger(ledger), sha)
    if prior and not a.force:
        print(
            f"no-op: {sha12} already tested (exit {prior.get('exit')}, {prior.get('finished')})"
        )
        return 0

    wt = state / f"wt-{sha12}"
    state.mkdir(parents=True, exist_ok=True)
    started = deps.now()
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
    code: int | None
    try:
        git(deps, "worktree", "add", "--detach", "--force", str(wt), sha)
        code, lines = deps.suite(wt, a.python, int(a.timeout_min * 60))
    finally:
        try:
            git(deps, "worktree", "remove", "--force", str(wt))
        except InfraError as exc:
            print(f"warning: worktree cleanup: {exc}", file=sys.stderr)
    finished = deps.now()
    dur = round(finished - started, 1)

    logs = state / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"{sha12}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(started))}.log"
    log.write_text("\n".join(deque(lines, maxlen=TAIL_LINES)) + "\n", encoding="utf-8")

    if code == 0 and any(ln.strip() == "ALL GREEN" for ln in lines):
        rc, summary = 0, "ALL GREEN"
    elif code is None:
        rc, summary = 1, f"timeout after {a.timeout_min:g} min; {first_failure(lines)}"
    else:
        rc, summary = 1, (
            first_failure(lines) if code != 0 else "exit 0 without ALL GREEN"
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
            "started": iso(started),
            "finished": iso(finished),
            "exit": rc,
            "duration_s": dur,
            "log": str(log),
            "summary": summary,
            "status": status,
        },
    )
    if rc == 0:
        print(f"pass: {sha12} ALL GREEN in {dur:.0f}s")
        return 0
    line = f"GreenJobs CI FAIL {sha12}: {summary}"
    print(line)
    if a.alert and not deps.alert(line, state):
        print("warning: telegram alert not sent", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None, deps: Deps | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--timeout-min", type=float, default=20.0)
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
    d = deps or Deps()
    d.suite = d.suite or real_suite
    d.post_status = d.post_status or real_post_status
    d.alert = d.alert or real_alert
    try:
        return ci(a, d)
    except InfraError as exc:
        print(f"infra error: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
