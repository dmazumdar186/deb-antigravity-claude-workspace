#!/usr/bin/env python3
"""Run main's journey tests on a release sha locally, before a staging run is dispatched.

Why: the journey tests live on main only and are laid over the release inside the staging run, so neither the release's
own CI nor release_preflight.py runs them. Release 3 passed both, then failed in staging run 52459121029 (29 Dec 2026)
because its new sign-up bot check turned away the tests' instant form submits.

It makes two clean detached worktrees (tooling, release) in a temporary folder, lays the harness over the release with
trusted_ci.overlay (the function the staging run uses), runs every journey, then removes the worktrees.

Inputs:  --sha (release, 40 hex), --tooling-ref (default origin/main), --repo (full-history checkout).
         Needs node and Playwright with Chromium. No network, no secret, nothing is sent or deployed.
Outputs: the failing tests and one JOURNEYS line. Exit 0 = all passed and none skipped, 1 = otherwise, 2 = not run.

    python3 journeys_on_release.py --sha <40 hex>
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import trusted_ci  # noqa: E402

JOURNEYS = "tests/greenjobs_redesign/journeys"
IMPACT = "execution/gtm_client_workflows/greenjobs_redesign/deploy/release_impact.json"
COUNT_RE = re.compile(r"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)$", re.M)


def run(args: list[str], cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, check=False
    )


def verdict(tap: str, exit_code: int) -> tuple[bool, dict]:
    """Passed only if node exited 0, at least one test ran, and every test passed (a skip is not a pass)."""
    n = {k: int(v) for k, v in COUNT_RE.findall(tap)}
    ok = exit_code == 0 and n.get("tests", 0) > 0 and n.get("pass") == n.get("tests")
    return ok, n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--repo", type=Path, default=HERE.parents[3])
    ap.add_argument("--sha", required=True)
    ap.add_argument("--tooling-ref", default="origin/main")
    a = ap.parse_args(argv)
    shas = []
    for ref in (a.tooling_ref, a.sha):
        p = run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], a.repo)
        if p.returncode:
            print(f"::error::{ref} is not a commit in {a.repo}")
            return 2
        shas.append(p.stdout.strip())
    with tempfile.TemporaryDirectory(prefix="gj-journeys-") as tmp:
        tool, payload = Path(tmp) / "tooling", Path(tmp) / "payload"
        try:
            for path, sha in zip((tool, payload), shas):
                p = run(["git", "worktree", "add", "--detach", str(path), sha], a.repo, 600)
                if p.returncode:
                    print(f"::error::cannot check out {sha[:12]}: {p.stderr.strip()[-200:]}")
                    return 2
            policy = json.loads((tool / IMPACT).read_text(encoding="utf-8"))
            trusted_ci.overlay(tool, payload, shas[0], policy)
            files = sorted(str(f.relative_to(payload)) for f in (payload / JOURNEYS).glob("journey_*.test.mjs"))
            if not files:
                print("::error::no journey test after the overlay")
                return 2
            p = run(
                ["node", "--no-warnings", "--test", "--test-timeout=60000", "--test-reporter=tap", *files], payload, 900
            )
        finally:
            for path in (tool, payload):
                if path.exists():
                    run(["git", "worktree", "remove", "--force", str(path)], a.repo, 300)
    ok, n = verdict(p.stdout, p.returncode)
    for line in p.stdout.splitlines():
        if re.match(r"\s*(not ok|error:)", line):
            print(line.strip()[:220])
    if not ok and not n.get("fail"):
        print(p.stderr.strip()[-400:])
    print(f"JOURNEYS {'PASS' if ok else 'FAIL'}: release {shas[1][:12]}, tests from {shas[0][:12]}, {n}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
