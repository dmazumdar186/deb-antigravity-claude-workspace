#!/usr/bin/env python3
"""Release-branch gate: may this sha be deployed (staging) or promoted (production)?

Operator approval 2026-12-14: release/* branches are a permanent independent-release path with requirements
equivalent to main. The workflows always run THIS file from a checkout of main (never from the branch under test),
so a release branch cannot loosen its own gate.

Rules (fail closed, exit 1 with the reason on any doubt):
  1. sha is 40 lowercase hex.
  2. branch "" or "main": sha must be an ancestor of origin/main (the pre-existing main rule, unchanged).
  3. branch release/<name>: name matches ^release/[a-z0-9][a-z0-9._-]*$; release_branches.json ON MAIN lists the
     branch AND this exact sha (each authorized sha needs a reviewed commit on main); sha is an ancestor of
     origin/<branch>; every file in PROTECTED_PATHS at <sha> is byte-identical to a version committed on main (the
     current one or an earlier one), so a release branch never authors its own release tooling.
  Tooling/payload separation (15 Dec): greenjobs-cd-staging and greenjobs-promote run the TRUSTED tooling
     (release.py, release_count_gate.py, cases.json, smoke + matrix runners, environments.json) from the main
     checkout (_gate/) and read only the application payload (Worker + Pages build inputs) from <sha>
     (release.py --payload-dir). A release branch cut before a tooling change on main therefore still releases with
     main's current tooling; the branch's own (older, main-authored) copies are never executed.
     The exact-sha pin covers what the branch itself controls: its greenjobs_ci.yml, its tests and its
     package-lock.json are part of the sha that a main commit authorized (audit 2026-12-14, findings 1 and 2).
Read-only: git rev-parse / merge-base / cat-file only. No network beyond what the caller fetched.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWLIST = HERE / "release_branches.json"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
BRANCH_RE = re.compile(r"^release/[a-z0-9][a-z0-9._-]*$")
_D = "execution/gtm_client_workflows/greenjobs_redesign/deploy/"
PROTECTED_PATHS = (
    _D + "release.py",
    _D + "release_ledger_r2.py",
    _D + "cloud_release.sh",
    _D + "release_count_gate.py",
    _D + "environments.json",
    _D + "smoke.py",
    _D + "browser_smoke.mjs",
    _D + "promote.sh",
    _D + "rollback.sh",
    _D + "stage.sh",
    "tests/greenjobs_matrix/cases.json",
)


class GateError(Exception):
    pass


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _blob(repo: Path, rev: str, path: str) -> str | None:
    r = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}:{path}")
    return r.stdout.strip() if r.returncode == 0 else None


def load_allowlist(path: Path = ALLOWLIST) -> dict[str, list[str]]:
    """{branch: [authorized sha, ...]}; an empty list reserves the branch but authorizes nothing."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GateError(f"allowlist unreadable ({path.name}): {e}") from e
    rel = data.get("releases") if isinstance(data, dict) else None
    shape = f'allowlist {path.name} must be {{"releases": {{"release/<name>": ["<40-hex sha>", ...]}}}}'
    if not isinstance(rel, dict):
        raise GateError(shape)
    for b, shas in rel.items():
        if not BRANCH_RE.match(b):
            raise GateError(f"allowlist has an invalid branch name: {b!r}")
        if not isinstance(shas, list) or not all(
            isinstance(x, str) and SHA_RE.match(x) for x in shas
        ):
            raise GateError(f"{shape} (bad sha list for {b})")
    return rel


def check(
    repo: Path,
    sha: str,
    branch: str,
    allowlist: dict[str, list[str]],
    main_ref: str = "origin/main",
    remote: str = "origin",
) -> str:
    """Return a one-line PASS reason or raise GateError."""
    if not SHA_RE.match(sha or ""):
        raise GateError("sha must be 40 lowercase hex chars")
    if _git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        raise GateError(f"{sha} is not a commit in this checkout (fetch-depth 0?)")
    if branch in ("", "main"):
        if _git(repo, "merge-base", "--is-ancestor", sha, main_ref).returncode != 0:
            raise GateError(f"{sha} is not on main")
        return f"PASS main: {sha[:12]} is on main"
    if not BRANCH_RE.match(branch):
        raise GateError(
            f"branch {branch!r} is not main and not a valid release/<name> branch"
        )
    if branch not in allowlist:
        raise GateError(
            f"{branch} is not in release_branches.json on main (add it there by a reviewed commit)"
        )
    if sha not in allowlist[branch]:
        raise GateError(
            f"{sha[:12]} is not an authorized sha for {branch} in release_branches.json on main"
        )
    ref = f"{remote}/{branch}"
    if _git(repo, "rev-parse", "--verify", "--quiet", ref).returncode != 0:
        raise GateError(f"{ref} not found (fetch it first)")
    if _git(repo, "merge-base", "--is-ancestor", sha, ref).returncode != 0:
        raise GateError(f"{sha} is not on {branch}")
    drift = [p for p in PROTECTED_PATHS if not _blob_was_on_main(repo, sha, p, main_ref)]
    if drift:
        raise GateError(
            f"release tooling at {sha[:12]} differs from main (every protected file must be a copy committed on "
            f"main; the release branch never authors tooling): {drift}"
        )
    return (
        f"PASS {branch}: {sha[:12]} is authorized and on {branch}; {len(PROTECTED_PATHS)} release tooling files are "
        "main-authored copies (the workflows run main's current tooling, payload only from the sha)"
    )


def _main_blobs(repo: Path, path: str, main_ref: str) -> set[str]:
    """Every blob `path` has had on main's history (current tip included, merges included)."""
    r = _git(repo, "log", main_ref, "-m", "--format=", "--raw", "--no-abbrev", "--", path)
    blobs = {ln.split()[3] for ln in r.stdout.splitlines() if ln.startswith(":") and len(ln.split()) > 4}
    tip = _blob(repo, main_ref, path)
    if tip:
        blobs.add(tip)
    return blobs


def _blob_was_on_main(repo: Path, sha: str, path: str, main_ref: str) -> bool:
    b = _blob(repo, sha, path)
    return b is not None and b in _main_blobs(repo, path, main_ref)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sha", required=True)
    ap.add_argument(
        "--branch", default="", help="'' or 'main' for main, else release/<name>"
    )
    ap.add_argument(
        "--repo",
        default=".",
        help="git checkout holding the sha, origin/main and origin/<branch>",
    )
    ap.add_argument(
        "--allowlist",
        default=str(ALLOWLIST),
        help="tests only; the workflows always use the copy next to this file on main",
    )
    a = ap.parse_args(argv)
    try:
        allow = load_allowlist(Path(a.allowlist))
        print(check(Path(a.repo), a.sha.strip(), a.branch.strip(), allow))
        return 0
    except GateError as e:
        print(f"RELEASE GATE REFUSED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
