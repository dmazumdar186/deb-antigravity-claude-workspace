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
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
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


_NODE_HEAD = re.compile(r"^(#|\u2139) tests (\d+)\s*$")
_NODE_KEY = re.compile(r"^(#|\u2139) (suites|pass|fail|cancelled|skipped|todo|duration_ms) ([\d.]+)\s*$")


def _node_blocks(lines: list[str]) -> list[dict]:
    """Every node --test summary block (TAP '# tests N' or spec 'i tests N' followed by its suites / pass / fail /
    cancelled / skipped / todo / duration_ms lines). A lone '# pass N' line is NOT a summary: node prints a test's
    stdout as '# <line>' comments, so a test printing 'pass 999' would otherwise be counted. Raises when a block's
    tests != pass + fail + cancelled + skipped + todo (a truncated or edited summary)."""
    out = []
    i = 0
    while i < len(lines):
        m = _NODE_HEAD.match(lines[i])
        if not m:
            i += 1
            continue
        blk = {"tests": int(m.group(2))}
        j = i + 1
        while j < len(lines):
            k = _NODE_KEY.match(lines[j])
            if not k or k.group(1) != m.group(1) or k.group(2) in blk:
                break
            if k.group(2) != "duration_ms":
                blk[k.group(2)] = int(k.group(3))
            j += 1
        if "pass" not in blk or "fail" not in blk:
            raise ValueError(f"node summary block at line {i + 1} has no pass / fail line")
        total = sum(blk.get(x, 0) for x in ("pass", "fail", "cancelled", "skipped", "todo"))
        if total != blk["tests"]:
            raise ValueError(f"node summary block at line {i + 1}: tests {blk['tests']} != outcome sum {total}")
        out.append(blk)
        i = j
    return out


def _node_counts(blocks: list[dict]) -> dict:
    return {
        "pass": sum(b["pass"] for b in blocks),
        "fail": sum(b["fail"] + b.get("cancelled", 0) for b in blocks),
        "skip": sum(b.get("skipped", 0) + b.get("todo", 0) for b in blocks),
    }


def parse_tap(text: str) -> dict:
    """node --test TAP. Every summary block counts (concatenated streams sum); top-level 'not ok' points and
    'Bail out!' are a floor on fail, so a summary that under-reports cannot hide a failed file."""
    lines = text.splitlines()
    blocks = _node_blocks(lines)
    if not blocks:
        raise ValueError("TAP summary (# tests / # pass / # fail) not found")
    n = _node_counts(blocks)
    floor = sum(1 for ln in lines if ln.startswith(("not ok ", "Bail out!")))
    n["fail"] = max(n["fail"], floor)
    return n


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
    total = int(doc.get("numTotalTests", -1))
    counted = sum(int(doc.get(k, 0)) for k in ("numPassedTests", "numFailedTests", "numPendingTests", "numTodoTests"))
    if total != counted:
        raise ValueError(f"vitest numTotalTests {total} != passed + failed + pending + todo {counted}")
    if doc.get("success") is not True and n["fail"] == 0:
        n["fail"] = 1  # unhandled error / failed run with no failed test counted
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
            if min(t, f, e, s) < 0 or t - f - e - s < 0:
                raise ValueError(f"{p}: inconsistent testsuite counts tests {t} failures {f} errors {e} skipped {s}")
            n["pass"] += t - f - e - s
            n["fail"] += f + e
            n["skip"] += s
    return n


# run_tests.sh mixes pytest summaries, node --test TAP/spec summaries and "N passed, M failed" lines
_PYTEST_SUMMARY = re.compile(r"^=*\s*(\d+ (?:passed|failed|skipped|error|errors|xfailed|xpassed)\b.*) in [\d.]+s")
_PYTEST_PART = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed)\b")
_PLAIN = re.compile(r"^(\d+) passed, (\d+) failed\s*$")
# xfailed = an expected failure hidden behind a marker -> skip (the gate rejects skips); xpassed -> fail (a stale
# marker over a test whose expectation is unknown); errors (fixture / collection) -> fail
_PYTEST_KEY = {"passed": "pass", "skipped": "skip", "xfailed": "skip"}


def parse_log(text: str) -> dict:
    n = {"pass": 0, "fail": 0, "skip": 0}
    seen = False
    lines = [ln.strip() for ln in text.splitlines()]
    blocks = _node_blocks(lines)
    if blocks:
        seen = True
        for k, v in _node_counts(blocks).items():
            n[k] += v
    for line in lines:
        m = _PYTEST_SUMMARY.match(line)
        if m:
            seen = True
            for c, k in _PYTEST_PART.findall(m.group(1)):
                n[_PYTEST_KEY.get(k, "fail")] += int(c)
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
    if exit_code != 0 and n["fail"] == 0:
        # a crash, a tier with no summary line, or a runner that died after an earlier summary: never a clean count
        n["fail"] = 1
        rec.setdefault("error", f"exit {exit_code} with no counted failure")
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


# ── verify: bind self-reported evidence to raw reports and to the GitHub run that produced it ─────────────────────
# The evidence JSON is written by the job itself, so on its own it proves nothing. verify() anchors it three ways:
#   1. GitHub: the run exists, its head_sha is the tooling sha, it ran an allowed workflow; the trusted-ci job of that
#      run attempt completed and its GitHub-hosted log prints, per suite, the same pass / fail / skip / exit counts.
#   2. Artifact: the run's greenjobs-trusted-ci-<app_sha> artifact zip hashes to the digest GitHub reports, and its
#      trusted_ci.json is byte-identical to the evidence under review.
#   3. Raw reports: every digest in evidence.reports matches the file, and every suite's counts re-derive from its raw
#      TAP / Vitest JSON / junit / log; jobs/<job>.json equals the merged record.
TRUSTED_WORKFLOWS = (".github/workflows/greenjobs_cd_staging.yml", ".github/workflows/greenjobs_trusted_ci_run.yml")
_RUN_ID = re.compile(r"^[a-z-]+-(\d+)-(\d+)$")
_REC_LINE = re.compile(r"\b([a-z-]+): pass (\d+) fail (\d+) skip (\d+) exit (-?\d+)\s*$")
_RAW = {"journeys": "journeys.tap", "security-tenant-isolation": "security.tap", "worker-vitest": "vitest.json",
        "tests": "tests.log"}


def _gh_api(path: str) -> bytes:
    p = subprocess.run(["gh", "api", path], capture_output=True, timeout=120, check=False)
    if p.returncode:
        raise ValueError(f"gh api {path.split('?')[0]} failed: {p.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return p.stdout


def _recount(job: str, d: Path) -> dict | None:
    if job == "python-pytest":
        xs = sorted(d.glob("pytest_*.xml"))
        return parse_junit(xs) if xs else None
    f = d / _RAW.get(job, "")
    if job not in _RAW or not f.is_file():
        return None
    if job == "worker-vitest":
        return parse_vitest(json.loads(f.read_text(encoding="utf-8")), d)[0]
    if job == "tests":
        return parse_log(f.read_text(encoding="utf-8", errors="replace"))
    return parse_tap(f.read_text(encoding="utf-8", errors="replace"))


def verify_raw(doc: dict, d: Path, policy: dict) -> list[str]:
    probs: list[str] = []
    reps = doc.get("reports")
    if not isinstance(reps, dict) or not reps:
        return ["evidence has no report digests: counts are not bound to raw reports"]
    for rel, h in reps.items():
        f = d / rel
        if not f.is_file():
            probs.append(f"report {rel} missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != h:
            probs.append(f"report {rel} sha256 differs from the evidence digest")
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    for j in (policy.get("trusted_ci") or {}).get("jobs") or []:
        r = jobs.get(j)
        if not isinstance(r, dict):
            probs.append(f"job {j} missing from the evidence")
            continue
        jf = d / "jobs" / f"{j}.json"
        if f"jobs/{j}.json" not in reps or not jf.is_file():
            probs.append(f"job {j}: jobs/{j}.json not digested")
        elif json.loads(jf.read_text(encoding="utf-8")) != r:
            probs.append(f"job {j}: merged record differs from jobs/{j}.json")
        if j == "sast" or r.get("error"):
            continue  # sast counts are scanner step exit codes (bound by the GitHub job log below)
        try:
            n = _recount(j, d)
        except (OSError, ValueError, TypeError, ET.ParseError) as e:
            probs.append(f"job {j}: raw report unparseable: {e}")
            continue
        if n is None:
            probs.append(f"job {j}: raw report missing")
            continue
        got = {k: r.get(k) for k in ("pass", "fail", "skip")}
        if r.get("exit_code") != 0 and n["fail"] == 0:
            n["fail"] = 1
        if got != n:
            probs.append(f"job {j}: counts {got} != raw report {n}")
    return probs


def verify_github(doc: dict, raw_doc: bytes, repo: str, app_sha: str, tooling_sha: str, api=_gh_api) -> tuple[dict, list[str]]:
    """GitHub-side binding; returns (facts, problems). api(path) -> bytes is injectable for tests."""
    facts: dict = {}
    m = _RUN_ID.match(str(doc.get("run_id") or ""))
    if not m:
        return facts, [f"run_id {doc.get('run_id')!r} does not name a GitHub run (<prefix>-<run id>-<attempt>)"]
    run_id, attempt = m.group(1), m.group(2)
    try:
        run = json.loads(api(f"repos/{repo}/actions/runs/{run_id}"))
    except (ValueError, OSError) as e:
        return facts, [f"run {run_id} not found on {repo}: {e}"]
    facts.update(run_id=run.get("id"), head_sha=run.get("head_sha"), path=run.get("path"))
    probs = []
    if str(run.get("id")) != run_id:
        probs.append(f"run {run_id}: API returned run {run.get('id')}")
    if run.get("head_sha") != tooling_sha:
        probs.append(f"run {run_id} head_sha {str(run.get('head_sha'))[:12]} != tooling sha {tooling_sha[:12]}")
    if run.get("path") not in TRUSTED_WORKFLOWS:
        probs.append(f"run {run_id} ran {run.get('path')!r}, not a trusted-CI workflow")
    if int(run.get("run_attempt") or 0) < int(attempt):
        probs.append(f"run {run_id} has no attempt {attempt}")
    try:
        jobs = json.loads(api(f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")).get("jobs") or []
    except (ValueError, OSError) as e:
        return facts, probs + [f"run {run_id} jobs unreadable: {e}"]
    tj = [j for j in jobs if j.get("name") in ("trusted-ci", f"trusted-ci ({app_sha})")]
    if len(tj) != 1:
        return facts, probs + [f"run {run_id} attempt {attempt}: {len(tj)} trusted-ci job(s) for {app_sha[:12]}"]
    job = tj[0]
    facts.update(job_id=job.get("id"), job_conclusion=job.get("conclusion"))
    if job.get("status") != "completed" or job.get("head_sha") not in (None, tooling_sha):
        probs.append(f"job {job.get('id')} status {job.get('status')} head_sha {str(job.get('head_sha'))[:12]}")
    try:
        log = api(f"repos/{repo}/actions/jobs/{job.get('id')}/logs").decode("utf-8", "replace")
    except (ValueError, OSError) as e:
        probs.append(f"job {job.get('id')} log unreadable: {e}")
        log = ""
    seen: dict[str, tuple] = {}
    for ln in log.splitlines():
        lm = _REC_LINE.search(ln)
        if lm:
            seen[lm.group(1)] = tuple(int(x) for x in lm.groups()[1:])
    for j, r in (doc.get("jobs") or {}).items():
        want = tuple(r.get(k) for k in ("pass", "fail", "skip", "exit_code"))
        if seen.get(j) != want:
            probs.append(f"job {j}: evidence counts {want} != GitHub job log {seen.get(j)}")
    try:
        arts = json.loads(api(f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100")).get("artifacts") or []
    except (ValueError, OSError) as e:
        return facts, probs + [f"run {run_id} artifacts unreadable: {e}"]
    named = [a for a in arts if a.get("name") == f"greenjobs-trusted-ci-{app_sha}" and not a.get("expired")]
    if len(named) != 1:
        return facts, probs + [f"run {run_id}: {len(named)} live artifact(s) greenjobs-trusted-ci-{app_sha[:12]}"]
    art = named[0]
    facts.update(artifact_id=art.get("id"), artifact_digest=art.get("digest"))
    try:
        z = api(f"repos/{repo}/actions/artifacts/{art.get('id')}/zip")
    except (ValueError, OSError) as e:
        return facts, probs + [f"artifact {art.get('id')} download failed: {e}"]
    if str(art.get("digest") or "") != "sha256:" + hashlib.sha256(z).hexdigest():
        probs.append(f"artifact {art.get('id')} zip sha256 != GitHub digest {art.get('digest')}")
    try:
        inner = zipfile.ZipFile(io.BytesIO(z)).read("trusted_ci.json")
    except (KeyError, zipfile.BadZipFile) as e:
        return facts, probs + [f"artifact {art.get('id')} has no trusted_ci.json: {e}"]
    if inner != raw_doc:
        probs.append(f"evidence is not byte-identical to trusted_ci.json in artifact {art.get('id')}")
    return facts, probs


def verify(d: Path, repo: str | None, app_sha: str, tooling_sha: str, tooling_repo: Path, max_age_h: float = 24.0,
           now: dt.datetime | None = None, api=_gh_api, offline: bool = False) -> dict:
    """Full verdict for one downloaded trusted-CI artifact dir: gate semantics + raw-report binding + GitHub binding."""
    policy = gate.load_policy()
    raw = (d / "trusted_ci.json").read_bytes()
    doc = json.loads(raw)
    now = now or dt.datetime.now(dt.timezone.utc)
    ok, probs = gate.verify_trusted_ci(doc, app_sha, tooling_sha, gate._cases()[1], policy, max_age_h, now,
                                       tooling_repo)
    probs = [f"gate: {x}" for x in probs] + [f"raw: {x}" for x in verify_raw(doc, d, policy)]
    facts: dict = {}
    if offline:
        probs.append("github: not checked (offline)")
    else:
        facts, gp = verify_github(doc, raw, repo or "", app_sha, tooling_sha, api)
        probs += [f"github: {x}" for x in gp]
    counts = {j: {k: r.get(k) for k in ("pass", "fail", "skip", "exit_code")} for j, r in (doc.get("jobs") or {}).items()}
    return {"pass": not probs and set(ok) == set((policy.get("trusted_ci") or {}).get("jobs") or []),
            "clean_jobs": sorted(ok), "counts": counts, "github": facts, "problems": probs}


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
    v = sub.add_parser("verify")
    v.add_argument("--dir", type=Path, required=True, help="downloaded trusted-CI artifact dir")
    v.add_argument("--repo", default=None)
    v.add_argument("--app-sha", required=True)
    v.add_argument("--tooling-sha", required=True)
    v.add_argument("--tooling-repo", type=Path, default=Path("."))
    v.add_argument("--max-age-h", type=float, default=24.0)
    v.add_argument("--offline", action="store_true")
    v.add_argument("--out", type=Path, required=True)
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
        elif a.cmd == "verify":
            doc = verify(a.dir, a.repo, a.app_sha, a.tooling_sha, a.tooling_repo, a.max_age_h, offline=a.offline)
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
            print(f"trusted-ci verify: {'PASS' if doc['pass'] else 'FAIL'} ({len(doc['problems'])} problem(s))")
            for x in doc["problems"]:
                print(f"  - {x}")
            return 0 if doc["pass"] else 1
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
