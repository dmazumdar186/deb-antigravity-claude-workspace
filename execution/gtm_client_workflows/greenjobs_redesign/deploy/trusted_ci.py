"""Trusted CI for GreenJobs maintenance releases (operator Option A, 15 Dec).

The mandatory worker-vitest, journeys and security-tenant-isolation suites run from pinned main-branch tooling against
the exact candidate payload. This helper runs inside the cd-staging `trusted-ci` job, from the tooling checkout:

  overlay  copy ONLY release_impact.json trusted_ci.overlay_allowlist files from the tooling checkout (at tooling_sha)
           onto the candidate checkout; refuse any denylisted or non-allowlisted path (application, schema, migrations,
           Worker config, site); delete candidate files under trusted_ci.overlay_prune globs that tooling lacks, so
           greenjobs_ci.yml's glob commands run exactly the tooling suite. Writes the overlay manifest (path, sha256).
  record   turn one suite's TAP (node --test) or Vitest JSON report into a job record: command, pass / fail / skip
           counts, exit code, the test files that ran (repo-relative).
  merge    bind manifest + job records into the evidence JSON: kind greenjobs_trusted_ci, app_sha, tooling_sha,
           cases_sha256 (tooling registry), run_id, generated_at, overlay, jobs.

release_count_gate.verify_trusted_ci is the only consumer. Offline; no secrets, no network, no Cloudflare.

inputs: overlay --tooling-dir --payload-dir --tooling-sha --out | record --job --command --exit-code (--tap | --vitest-json)
        [--files ...] --root --out | merge --app-sha --tooling-sha --run-id --manifest --jobs-dir --out
outputs: overlay manifest JSON, job record JSON, trusted-CI evidence JSON
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_count_gate as gate  # noqa: E402


def _ls(repo: Path) -> list[str]:
    p = subprocess.run(
        ["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=False
    )
    if p.returncode:
        raise ValueError(f"git ls-files failed in {repo}")
    return sorted(f for f in p.stdout.decode("utf-8", "replace").split("\0") if f)


def _head(repo: Path) -> str:
    p = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    return p.stdout.strip()


def overlay(tooling: Path, payload: Path, tooling_sha: str, policy: dict) -> dict:
    """Overlay the allowlisted harness files; returns the manifest. Raises ValueError and changes nothing on refusal."""
    tpol = policy.get("trusted_ci") or {}
    if not gate.SHA40.match(tooling_sha or "") or _head(tooling) != tooling_sha:
        raise ValueError(
            f"tooling checkout HEAD {_head(tooling)[:12]!r} is not the pinned tooling sha {tooling_sha[:12]!r}"
        )
    allow = tpol.get("overlay_allowlist") or []
    files = [f for f in _ls(tooling) if gate.path_matches(f, allow)]
    if not files:
        raise ValueError("no allowlisted harness file in the tooling checkout")
    bad = [w for w in (gate.overlay_path_problem(f, tpol) for f in files) if w]
    for f in files:
        if (tooling / f).is_symlink() or not (tooling / f).is_file():
            bad.append(f"overlay path {f} is not a regular file")
    if bad:
        raise ValueError(f"overlay refused: {bad}")
    keep = set(files)
    pruned = [
        f
        for f in _ls(payload)
        if gate.path_matches(f, tpol.get("overlay_prune") or []) and f not in keep
    ]
    for f in pruned:
        if gate.overlay_path_problem(f, tpol):
            raise ValueError(f"prune refused: {f}")
    for f in pruned:
        (payload / f).unlink(missing_ok=True)
    out = []
    for f in files:
        dst = payload / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink():
            dst.unlink()
        shutil.copyfile(tooling / f, dst)
        out.append(
            {
                "path": f,
                "sha256": hashlib.sha256((tooling / f).read_bytes()).hexdigest(),
            }
        )
    return {"tooling_sha": tooling_sha, "overlay": out, "pruned": pruned}


_TAP = re.compile(r"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$", re.M)


def parse_tap(text: str) -> dict:
    n = {k: int(v) for k, v in _TAP.findall(text)}
    if "pass" not in n or "fail" not in n:
        raise ValueError("TAP summary (# pass / # fail) not found")
    return {
        "pass": n["pass"],
        "fail": n["fail"] + n.get("cancelled", 0),
        "skip": n.get("skipped", 0) + n.get("todo", 0),
    }


def parse_vitest(doc: dict, root: Path) -> tuple[dict, list[str]]:
    files = []
    for r in doc.get("testResults") or []:
        p = Path(str(r.get("name") or ""))
        try:
            files.append(p.resolve().relative_to(root.resolve()).as_posix())
        except ValueError:
            files.append(str(p))
    n = {
        "pass": int(doc.get("numPassedTests", 0)),
        "fail": int(doc.get("numFailedTests", 0))
        + int(doc.get("numFailedTestSuites", 0))
        + int(doc.get("numRuntimeErrorTestSuites", 0)),
        "skip": int(doc.get("numPendingTests", 0)) + int(doc.get("numTodoTests", 0)),
    }
    return n, sorted(set(files))


def record(
    job: str,
    command: str,
    exit_code: int,
    root: Path,
    tap: Path | None = None,
    vitest: Path | None = None,
    files: list[str] | None = None,
) -> dict:
    rec: dict = {"command": command, "exit_code": exit_code}
    try:
        if vitest is not None:
            n, tf = parse_vitest(json.loads(vitest.read_text(encoding="utf-8")), root)
        else:
            n, tf = parse_tap(Path(tap).read_text(encoding="utf-8")), sorted(
                set(files or [])
            )
    except (
        OSError,
        ValueError,
        TypeError,
    ) as e:  # no report = no pass: recorded as a failure, never a skip-over
        n, tf = {"pass": 0, "fail": 1, "skip": 0}, sorted(set(files or []))
        rec["error"] = str(e)
    return {**rec, **n, "test_files": tf}


def merge(
    app_sha: str,
    tooling_sha: str,
    run_id: str,
    manifest: dict,
    jobs: dict,
    now: dt.datetime | None = None,
) -> dict:
    if manifest.get("tooling_sha") != tooling_sha:
        raise ValueError("manifest tooling_sha differs from --tooling-sha")
    now = now or dt.datetime.now(dt.timezone.utc)
    return {
        "kind": gate.TRUSTED_CI_KIND,
        "schema": 1,
        "app_sha": app_sha,
        "tooling_sha": tooling_sha,
        "cases_sha256": gate._cases()[1],
        "run_id": run_id,
        "generated_at": now.isoformat(timespec="seconds"),
        "overlay": manifest.get("overlay") or [],
        "pruned": manifest.get("pruned") or [],
        "jobs": jobs,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GreenJobs trusted CI helper (offline)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("overlay")
    o.add_argument("--tooling-dir", type=Path, required=True)
    o.add_argument("--payload-dir", type=Path, required=True)
    o.add_argument("--tooling-sha", required=True)
    o.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("record")
    r.add_argument("--job", required=True)
    r.add_argument("--command", required=True)
    r.add_argument("--exit-code", type=int, required=True)
    r.add_argument(
        "--root",
        type=Path,
        required=True,
        help="candidate checkout (test paths are relative to it)",
    )
    r.add_argument("--tap", type=Path, default=None)
    r.add_argument("--vitest-json", type=Path, default=None)
    r.add_argument("--files", nargs="*", default=[])
    r.add_argument("--out", type=Path, required=True)
    m = sub.add_parser("merge")
    m.add_argument("--app-sha", required=True)
    m.add_argument("--tooling-sha", required=True)
    m.add_argument("--run-id", required=True)
    m.add_argument("--manifest", type=Path, required=True)
    m.add_argument("--jobs-dir", type=Path, required=True)
    m.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "overlay":
            doc = overlay(
                a.tooling_dir, a.payload_dir, a.tooling_sha, gate.load_policy()
            )
            msg = f"overlaid {len(doc['overlay'])} harness file(s), pruned {len(doc['pruned'])}"
        elif a.cmd == "record":
            if (a.tap is None) == (a.vitest_json is None):
                raise ValueError("give exactly one of --tap / --vitest-json")
            doc = record(
                a.job, a.command, a.exit_code, a.root, a.tap, a.vitest_json, a.files
            )
            msg = f"{a.job}: pass {doc['pass']} fail {doc['fail']} skip {doc['skip']} exit {doc['exit_code']}"
        else:
            man = json.loads(a.manifest.read_text(encoding="utf-8"))
            jobs = {
                p.stem: json.loads(p.read_text(encoding="utf-8"))
                for p in sorted(a.jobs_dir.glob("*.json"))
            }
            doc = merge(a.app_sha, a.tooling_sha, a.run_id, man, jobs)
            msg = f"trusted-ci evidence: jobs {sorted(jobs)}"
    except (OSError, ValueError) as e:
        print(f"trusted_ci {a.cmd}: {e}", file=sys.stderr)
        return 2
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
