"""Mint the staging-gj Access sessions for the CI sign-in matrix straight into GitHub environment secrets.

Directive: directives/gtm_client_workflows/mint_staging_sessions.md
description: The operator signs in (a real browser through Cloudflare Access, driven by staff_signin_proof.mjs); the
  only thing the operator types is the emailed sign-in code, at a hidden prompt. The session cookie value goes from
  the browser to a 0600 temp file to `gh secret set --env staging-gj` on stdin (never argv, never printed), then the
  temp dir is removed. Optionally dispatches greenjobs_cd_staging.yml at once (sessions live <= 2 h).
inputs: --role staff|nonstaff|both (default both), --repo OWNER/NAME, --execute (default: --check, prints the plan,
  signs nothing in, sets nothing), --dispatch SHA --baseline BASELINE_SHA (optional, needs --execute),
  --release-branch release/NAME (with --dispatch, for a sha that is not on main; sent as the workflow's
  release_branch input. A dispatch sha that is on neither origin/main nor the named branch is refused before sign-in),
  --code-file PATH (cloud sessions: poll PATH for the emailed code instead of the hidden prompt; read once, deleted),
  --sink gh|r2 (default gh; r2 = sealed single-use object in the staging bucket via ops/session_handoff_r2.py, for
  sessions whose proxy refuses the GitHub secrets API).
  Staff identity: debanjan@prodcraft.fyi via the GreenJobs email code (mode idp). Non-staff identity:
  debolshop@gmail.com via Access One-time PIN (mode pin); refused if it appears on any STAFF_EMAILS or staff list.
outputs: secrets GREENJOBS_STAGING_GJ_STAFF_SESSION / GREENJOBS_STAGING_GJ_NONSTAFF_SESSION in environment
  staging-gj; text evidence (no codes, no cookie values) in .tmp/gj_session_mint/<role>/. Spend 0.00.
Exit 0 ok, 1 a step failed (loud), 2 refused by a guard.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_handoff_r2 as H  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
PROOF = HERE / "staff_signin_proof.mjs"
WRANGLER = HERE.parent / "platform_worker" / "wrangler.toml"
ENVIRONMENT = "staging-gj"
WORKFLOW = "greenjobs_cd_staging.yml"
ROLES = {
    "staff": ("debanjan@prodcraft.fyi", "idp", "GREENJOBS_STAGING_GJ_STAFF_SESSION"),
    "nonstaff": ("debolshop@gmail.com", "pin", "GREENJOBS_STAGING_GJ_NONSTAFF_SESSION"),
}
SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{20,8192}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
BRANCH_RE = re.compile(r"^release/[a-z0-9][a-z0-9._-]*$")  # same pattern as the workflow's authorize job


def _on_ref(sha: str, ref: str) -> bool | None:
    """True/False when git can tell whether sha is on ref; None when it cannot (ref or object not fetched)."""
    try:
        rc = subprocess.run(
            ["git", "-C", str(REPO), "merge-base", "--is-ancestor", sha, ref],
            capture_output=True,
            timeout=30,
            check=False,
        ).returncode
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(rc)


def _on_fresh_ref(sha: str, ref: str) -> bool | None:
    """_on_ref, but a "not on ref" answer is re-tested once after fetching ref, so a stale local copy never refuses."""
    got = _on_ref(sha, ref)
    if got is not False:
        return got
    try:
        subprocess.run(
            ["git", "-C", str(REPO), "fetch", "--quiet", "origin", ref.removeprefix("origin/")],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _on_ref(sha, ref)


def guard_dispatch(sha: str, baseline: str, branch: str, on_ref=None) -> str | None:
    """Refuse a dispatch the workflow's authorize job would reject, before any sign-in code is spent."""
    on_ref = on_ref or _on_fresh_ref
    if not (SHA_RE.match(sha) and SHA_RE.match(baseline)):
        return "refused: --dispatch and --baseline must both be full 40-hex shas"
    if branch:
        if not BRANCH_RE.match(branch):
            return f"refused: --release-branch must match {BRANCH_RE.pattern}"
        if on_ref(sha, f"origin/{branch}") is False:
            return f"refused: {sha} is not on origin/{branch}"
    elif on_ref(sha, "origin/main") is False:
        return f"refused: {sha} is not on origin/main; a release-branch build needs --release-branch release/NAME"
    return None


def dispatch_cmd(repo: str, sha: str, baseline: str, branch: str) -> list[str]:
    cmd = ["gh", "workflow", "run", WORKFLOW, "--repo", repo, "--ref", "main"]
    cmd += ["-f", f"sha={sha}", "-f", f"baseline_sha={baseline}"]
    if branch:
        cmd += ["-f", f"release_branch={branch}"]
    return cmd
CODE_RE = re.compile(r"[A-Za-z0-9-]{4,16}")
CODE_WAIT_S = 10 * 60


def read_code_file(path: Path, timeout: float = CODE_WAIT_S, poll: float = 2.0) -> str:
    """Wait for path, read it once, delete it. Returns "" on timeout. The code is never printed."""
    end = time.monotonic() + timeout
    while True:
        if path.is_file() and path.stat().st_size > 0:
            try:
                code = path.read_text(encoding="utf-8").strip()
            finally:
                path.unlink(missing_ok=True)
            return code
        if time.monotonic() >= end:
            return ""
        time.sleep(poll)


def staff_lists() -> set[str]:
    """Every address on a STAFF_EMAILS line of wrangler.toml and on the STAFF list of staff_signin_proof.mjs."""
    out: set[str] = set()
    for line in WRANGLER.read_text(encoding="utf-8").splitlines():
        m = re.match(r'\s*STAFF_EMAILS\s*=\s*"([^"]*)"', line)
        if m:
            out |= {e.strip().lower() for e in m.group(1).split(",") if e.strip()}
    m = re.search(r"const STAFF = \[(.*?)\];", PROOF.read_text(encoding="utf-8"), re.S)
    if m:
        out |= {e.lower() for e in re.findall(r"'([^']+@[^']+)'", m.group(1))}
    return out


def guard_nonstaff(staff: set[str]) -> str | None:
    email = ROLES["nonstaff"][0]
    return (
        f"refused: non-staff identity {email} is on a staff list"
        if email in staff
        else None
    )


def mint(role: str, repo: str, execute: bool, code_in: Path | None = None, sink: str = "gh") -> int:
    email, mode, secret = ROLES[role]
    print(
        f"[{role}] sign in as {email} (mode {mode}) -> "
        + (f"R2 {H.object_key(role)} (sealed, single use)" if sink == "r2" else f"secret {secret} in environment {ENVIRONMENT} of {repo}")
    )
    if not execute:
        print(f"[{role}] --check: nothing signed in, nothing set")
        return 0
    evidence = REPO / ".tmp" / "gj_session_mint" / role
    evidence.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="gj_mint_"))  # 0700
    code_file, session_file = tmp / "code", tmp / "session"
    proc = None
    try:
        proc = subprocess.Popen(
            [
                "node",
                str(PROOF),
                "--email",
                email,
                "--mode",
                mode,
                "--out",
                str(evidence),
                "--code-file",
                str(code_file),
                "--session-out",
                str(session_file),
            ],
            cwd=str(HERE),
        )
        print(f"[{role}] a browser is signing in; a code is being mailed to {email}.")
        if code_in is not None:
            print(f"[{role}] waiting for the emailed code in {code_in} (read once, then deleted)")
            code = read_code_file(code_in)
        else:
            code = getpass.getpass(
                f"[{role}] type the emailed sign-in code (hidden): "
            ).strip()
        if not CODE_RE.fullmatch(code):
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            print(
                f"[{role}] that does not look like a sign-in code; nothing set",
                file=sys.stderr,
            )
            return 1
        part = tmp / "code.part"  # atomic: the proof script never reads a half-written code
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(code + "\n")
        os.replace(part, code_file)
        del code
        rc = proc.wait(timeout=11 * 60)
        if rc != 0 or not session_file.exists():
            print(
                f"[{role}] sign-in did not finish (exit {rc}); see {evidence}; nothing set",
                file=sys.stderr,
            )
            return 1
        value = session_file.read_text(encoding="utf-8").strip()
        if not SESSION_RE.match(value):
            print(
                f"[{role}] the captured session has an unexpected shape; nothing set",
                file=sys.stderr,
            )
            return 1
        del value
        if sink == "r2":
            try:
                exp = H.upload(session_file, role)
            except H.HandoffError as e:
                print(f"[{role}] R2 handoff failed: {e}; nothing set", file=sys.stderr)
                return 1
            print(f"[{role}] sealed session in R2 until {time.strftime('%H:%M:%S', time.localtime(exp))} (dispatch the CD run now)")
            return 0
        with session_file.open(
            "rb"
        ) as fh:  # value on stdin only: never on argv, never printed
            r = subprocess.run(
                ["gh", "secret", "set", secret, "--env", ENVIRONMENT, "--repo", repo],
                stdin=fh,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        if r.returncode != 0:
            print(
                f"[{role}] gh secret set failed: {r.stderr.strip()[:300]}",
                file=sys.stderr,
            )
            return 1
        print(
            f"[{role}] {secret} set at {time.strftime('%H:%M:%S')} (valid up to 2 h; dispatch the CD run now)"
        )
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--role", choices=("staff", "nonstaff", "both"), default="both")
    ap.add_argument(
        "--repo",
        required=True,
        help="OWNER/NAME of the repository holding environment staging-gj",
    )
    ap.add_argument(
        "--execute",
        action="store_true",
        help="really sign in and set the secrets (default: --check)",
    )
    ap.add_argument(
        "--dispatch",
        default="",
        help="40-hex sha: dispatch greenjobs_cd_staging.yml for it afterwards",
    )
    ap.add_argument(
        "--baseline",
        default="",
        help="40-hex lkg sha for the dispatch (required with --dispatch)",
    )
    ap.add_argument(
        "--release-branch",
        default="",
        help="release/NAME holding the --dispatch sha when it is not on main (the workflow's release_branch input)",
    )
    ap.add_argument("--code-file", default="", help="poll this file for the emailed code (read once, deleted)")
    ap.add_argument("--sink", choices=("gh", "r2"), default="gh", help="gh secret (default) or sealed R2 object")
    a = ap.parse_args(argv)
    if a.release_branch and not a.dispatch:
        print("refused: --release-branch needs --dispatch", file=sys.stderr)
        return 2
    if a.dispatch:
        err = guard_dispatch(a.dispatch, a.baseline, a.release_branch)
        if err:
            print(err, file=sys.stderr)
            return 2
    err = guard_nonstaff(staff_lists())
    if err:
        print(err, file=sys.stderr)
        return 2
    if a.execute and a.sink == "r2":
        try:
            H.key_secret()
            H.require_wrangler(H.cf_env())
        except H.HandoffError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
    need = ("node",) if a.sink == "r2" and not a.dispatch else ("gh", "node")
    if a.execute and any(shutil.which(n) is None for n in need):
        print(
            "refused: gh and node are required (gh auth login first)", file=sys.stderr
        )
        return 2
    roles = ["staff", "nonstaff"] if a.role == "both" else [a.role]
    for role in roles:
        cf = Path(a.code_file).resolve() if a.code_file else None
        if mint(role, a.repo, a.execute, cf, a.sink):
            return 1
    if a.dispatch:
        cmd = dispatch_cmd(a.repo, a.dispatch, a.baseline, a.release_branch)
        if not a.execute:
            print("--check: would run: " + " ".join(cmd))
            return 0
        return 0 if subprocess.run(cmd).returncode == 0 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
