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
import xml.etree.ElementTree as ET  # nosec B405: parses only junit reports this job just wrote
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


def parse_junit(paths: list[Path]) -> dict:
    """pytest --junitxml reports: pass = tests - failures - errors - skipped (summed over every testsuite)."""
    n = {"pass": 0, "fail": 0, "skip": 0}
    for p in paths:
        root = ET.parse(p).getroot()  # nosec B314: own pytest report
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        if not suites:
            raise ValueError(f"{p}: no testsuite")
        for su in suites:
            t, f, e, s = (int(su.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
            n["pass"] += t - f - e - s
            n["fail"] += f + e
            n["skip"] += s
    return n


# run_tests.sh mixes pytest summaries, node --test TAP/spec summaries and "N passed, M failed" lines
_PYTEST_SUMMARY = re.compile(r"^=*\s*(\d+ (?:passed|failed|skipped|error|errors|xfailed|xpassed)\b.*) in [\d.]+s")
_PYTEST_PART = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed)\b")
_NODE = re.compile(r"^(?:#|\u2139) (pass|fail|cancelled|skipped|todo) (\d+)\s*$")
_PLAIN = re.compile(r"^(\d+) passed, (\d+) failed\s*$")


def parse_log(text: str) -> dict:
    n = {"pass": 0, "fail": 0, "skip": 0}
    seen = False
    for line in text.splitlines():
        line = line.strip()
        m = _PYTEST_SUMMARY.match(line)
        if m:
            seen = True
            for c, k in _PYTEST_PART.findall(m.group(1)):
                key = {"passed": "pass", "xfailed": "pass", "skipped": "skip"}.get(k, "fail")
                n[key] += int(c)
            continue
        m = _NODE.match(line)
        if m:
            seen = True
            n[{"pass": "pass", "skipped": "skip", "todo": "skip"}.get(m.group(1), "fail")] += int(m.group(2))
            continue
        m = _PLAIN.match(line)
        if m:
            seen = True
            n["pass"] += int(m.group(1))
            n["fail"] += int(m.group(2))
    if not seen:
        raise ValueError("no test summary line found in the log")
    return n


def parse_steps(steps: list[str]) -> dict:
    """name=rc for a job made of checks (sast): pass = checks with rc 0, fail = the rest."""
    n = {"pass": 0, "fail": 0, "skip": 0}
    for st in steps:
        name, _, rc = st.rpartition("=")
        if not name or not rc.lstrip("-").isdigit():
            raise ValueError(f"step {st!r} is not name=rc")
        n["pass" if int(rc) == 0 else "fail"] += 1
    if not steps:
        raise ValueError("no steps")
    return n


def expand_files(root: Path, files: list[str] | None) -> list[str]:
    out: set[str] = set()
    for f in files or []:
        if any(c in f for c in "*?["):
            out.update(p.relative_to(root).as_posix() for p in root.glob(f) if p.is_file())
        else:
            out.add(f)
    return sorted(out)


def record(
    job: str,
    command: str,
    exit_code: int,
    root: Path,
    tap: Path | None = None,
    vitest: Path | None = None,
    files: list[str] | None = None,
    junit: list[Path] | None = None,
    log: Path | None = None,
    steps: list[str] | None = None,
) -> dict:
    rec: dict = {"command": command, "exit_code": exit_code}
    try:
        if vitest is not None:
            n, tf = parse_vitest(json.loads(vitest.read_text(encoding="utf-8")), root)
        else:
            tf = expand_files(root, files)
            if junit:
                n = parse_junit(junit)
            elif log is not None:
                n = parse_log(Path(log).read_text(encoding="utf-8", errors="replace"))
            elif steps:
                n = parse_steps(steps)
            else:
                n = parse_tap(Path(tap).read_text(encoding="utf-8"))
    except (
        OSError,
        ValueError,
        TypeError,
        ET.ParseError,
    ) as e:  # no report = no pass: recorded as a failure, never a skip-over
        n, tf = {"pass": 0, "fail": 1, "skip": 0}, sorted(set(files or []))
        rec["error"] = str(e)
    return {**rec, **n, "test_files": tf}


_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache"}
# app-path classes the overlay must never change (hash of each class is reported pre and post)
_APP_CLASSES = {
    "worker_src": "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/**",
    "migrations_sql": "**/*.sql",
    "wrangler_config": "**/wrangler*.toml",
    "site": "deliverables/greenjobs_redesign_2026-09-22/site/**",
    "deliverables": "deliverables/**",
    "release_tooling": "execution/gtm_client_workflows/greenjobs_redesign/deploy/**",
}


def hash_tree(root: Path) -> dict:
    """{repo-relative path: sha256} of every regular file under root (tracked or not), minus VCS/dependency dirs."""
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in _SKIP_DIRS for part in rel.parts) or p.is_symlink() or not p.is_file():
            continue
        out[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def audit_overlay(pre: dict, post: dict, policy: dict) -> dict:
    """Every path whose bytes differ between two hash manifests, split into harness (allowlisted / pruned) and
    application paths. ok is True only when no application path was added, removed or changed."""
    tpol = policy.get("trusted_ci") or {}
    harness = (tpol.get("overlay_allowlist") or []) + (tpol.get("overlay_prune") or [])
    diff = sorted(p for p in set(pre) | set(post) if pre.get(p) != post.get(p))
    app = [
        {"path": p, "pre": pre.get(p), "post": post.get(p)}
        for p in diff
        if not gate.path_matches(p, harness)
    ]

    def cls(m: dict) -> dict:
        res = {}
        for name, g in _APP_CLASSES.items():
            items = sorted((p, h) for p, h in m.items() if gate.path_matches(p, [g]))
            res[name] = {"files": len(items), "sha256": hashlib.sha256(json.dumps(items).encode()).hexdigest()}
        return res

    app_pre = {p: h for p, h in pre.items() if not gate.path_matches(p, harness)}
    app_post = {p: h for p, h in post.items() if not gate.path_matches(p, harness)}
    return {
        "ok": not app,
        "files_pre": len(pre),
        "files_post": len(post),
        "harness_changed": [p for p in diff if gate.path_matches(p, harness)],
        "app_changed": app,
        "app_files": len(app_pre),
        "app_tree_sha256_pre": hashlib.sha256(json.dumps(sorted(app_pre.items())).encode()).hexdigest(),
        "app_tree_sha256_post": hashlib.sha256(json.dumps(sorted(app_post.items())).encode()).hexdigest(),
        "classes_pre": cls(pre),
        "classes_post": cls(post),
    }


_REPORT_GLOBS = ("*.tap", "*.xml", "*.log", "vitest.json", "raw/*.log", "jobs/*.json", "manifest/*.json",
                 "overlay.json")


def report_digests(d: Path) -> dict[str, str]:
    """{path relative to the reports dir: sha256} of the raw reports and logs the job records were parsed from."""
    out: dict[str, str] = {}
    for g in _REPORT_GLOBS:
        for p in d.glob(g):
            if p.is_file():
                out[p.relative_to(d).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return dict(sorted(out.items()))


def merge(
    app_sha: str,
    tooling_sha: str,
    run_id: str,
    manifest: dict,
    jobs: dict,
    now: dt.datetime | None = None,
    reports: dict[str, str] | None = None,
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
        **({"reports": reports} if reports is not None else {}),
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
    r.add_argument("--junit", type=Path, nargs="+", default=None)
    r.add_argument("--log", type=Path, default=None, help="mixed pytest / node --test log (run_tests.sh)")
    r.add_argument("--steps", nargs="+", default=None, help="name=rc per check (sast)")
    r.add_argument("--files", nargs="*", default=[], help="test files; globs expand under --root")
    r.add_argument("--out", type=Path, required=True)
    m = sub.add_parser("merge")
    m.add_argument("--app-sha", required=True)
    m.add_argument("--tooling-sha", required=True)
    m.add_argument("--run-id", required=True)
    m.add_argument("--manifest", type=Path, required=True)
    m.add_argument("--jobs-dir", type=Path, required=True)
    m.add_argument("--reports-dir", type=Path, default=None, help="dir of raw reports/logs to digest into the evidence")
    m.add_argument("--out", type=Path, required=True)
    h = sub.add_parser("hash-tree")
    h.add_argument("--root", type=Path, required=True)
    h.add_argument("--out", type=Path, required=True)
    au = sub.add_parser("audit-overlay")
    au.add_argument("--pre", type=Path, required=True)
    au.add_argument("--post", type=Path, required=True)
    au.add_argument("--allow-generated", action="store_true", help="report application-path changes, exit 0")
    au.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "overlay":
            doc = overlay(
                a.tooling_dir, a.payload_dir, a.tooling_sha, gate.load_policy()
            )
            msg = f"overlaid {len(doc['overlay'])} harness file(s), pruned {len(doc['pruned'])}"
        elif a.cmd == "record":
            if sum(x is not None for x in (a.tap, a.vitest_json, a.junit, a.log, a.steps)) != 1:
                raise ValueError("give exactly one of --tap / --vitest-json / --junit / --log / --steps")
            doc = record(
                a.job, a.command, a.exit_code, a.root, a.tap, a.vitest_json, a.files,
                a.junit, a.log, a.steps,
            )
            msg = f"{a.job}: pass {doc['pass']} fail {doc['fail']} skip {doc['skip']} exit {doc['exit_code']}"
        elif a.cmd == "hash-tree":
            doc = hash_tree(a.root)
            msg = f"hashed {len(doc)} file(s) under {a.root}"
        elif a.cmd == "audit-overlay":
            doc = audit_overlay(
                json.loads(a.pre.read_text(encoding="utf-8")),
                json.loads(a.post.read_text(encoding="utf-8")),
                gate.load_policy(),
            )
            msg = (f"overlay audit: ok={doc['ok']} harness changed {len(doc['harness_changed'])} "
                   f"application changed {len(doc['app_changed'])} {[c['path'] for c in doc['app_changed']][:20]}")
            if not doc["ok"] and not a.allow_generated:
                a.out.parent.mkdir(parents=True, exist_ok=True)
                a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
                print(msg, file=sys.stderr)
                return 3
        else:
            man = json.loads(a.manifest.read_text(encoding="utf-8"))
            jobs = {
                p.stem: json.loads(p.read_text(encoding="utf-8"))
                for p in sorted(a.jobs_dir.glob("*.json"))
            }
            doc = merge(a.app_sha, a.tooling_sha, a.run_id, man, jobs,
                        reports=report_digests(a.reports_dir) if a.reports_dir else None)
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
