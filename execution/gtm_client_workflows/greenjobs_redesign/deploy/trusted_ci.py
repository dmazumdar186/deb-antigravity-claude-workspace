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

  hash-tree / source-id / audit-overlay
           source integrity: sha256 of every payload file before the overlay, after it and after the suites, plus the
           payload's git HEAD, tree and status. Only allowlisted harness paths may differ; after the suites the only
           other tolerated change is ADDED files under trusted_ci.scratch_allowlist (git-ignored, absent at checkout).
  verify   the verdict on one evidence dir, fail closed: gate (clean jobs, declared skips only, shas, overlay) + raw
           recount of every digested report + source integrity + GitHub binding (run, job conclusion, job log counts,
           artifact digest). --in-job = everything but the GitHub binding; it ends the trusted-ci job, exit 1 on any
           problem. Only the GitHub-bound PASS is authoritative.
  controls negative controls: copies of a real evidence dir, each broken one way (a really-failed suite, a payload
           file changed after checkout, missing report, tampered manifest, wrong sha, missing job, undeclared skip);
           each must fail verify with a NEW problem matching its reason. Exit 0 only when every control does.

verify is the authority; release_count_gate.verify_trusted_ci is its gate half. No secrets, no Cloudflare; only the
GitHub-bound verify reads the network (gh api, read-only).

inputs: overlay --tooling-dir --payload-dir --tooling-sha --out | record --job --command --exit-code (--tap | --vitest-json
        | --junit | --log | --steps) [--files ...] --root --out | merge --app-sha --tooling-sha --run-id --manifest
        --jobs-dir [--reports-dir] --out | hash-tree --root --out | source-id --payload-dir --out | audit-overlay --pre
        --post [--scratch] --out | verify --dir --app-sha --tooling-sha [--repo | --in-job] --out | controls --dir
        --canary-dir --work --app-sha --tooling-sha --out
outputs: overlay manifest, job record, trusted-CI evidence, hash manifests, verdict JSON, controls JSON
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET  # ParseError and the fallback parser; see _junit_root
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
    n["skip"] += len(soft_skips(text))
    return n


_TAP_SKIP = re.compile(r"^\s*(?:not )?ok \d+ - (.*?) # (?:SKIP|TODO)\b", re.I)
# a script that prints "SKIP  <what>" and exits 0 (dashboard_dom.test.mjs without Chromium, test_build.py): node shows
# it as a "# SKIP  ..." comment and counts the file as a PASS, so the summary alone hides it
_SOFT_SKIP = re.compile(r"^(?:# )?SKIP\b[ :]+(.*)$")
_PYTEST_SKIP = re.compile(r"^SKIPPED \[\d+\] (.*)$")


def soft_skips(text: str) -> list[str]:
    return [m.group(1).strip() for m in (_SOFT_SKIP.match(ln.strip()) for ln in text.splitlines()) if m]


def tap_skip_names(text: str) -> list[str]:
    """Names of the node --test points marked # SKIP / # TODO (any nesting depth), then the soft skips."""
    out = [m.group(1).strip() for m in (_TAP_SKIP.match(ln) for ln in text.splitlines()) if m]
    return out + [f"soft-skip: {x}" for x in soft_skips(text)]


_TAP_POINT = re.compile(r"^(\s*)(not ok|ok) \d+(?: - (.*))?$")
_TAP_DIRECTIVE = re.compile(r" # (?:SKIP|TODO)\b", re.I)


def tap_failed_names(text: str) -> list[str]:
    """Names of the failing node --test leaf points ('not ok' with no SKIP/TODO directive and no deeper-indented
    point just before it, so a parent failing only through its subtests is not counted twice). TAP escapes
    (backslash + char) are undone. Used only to match failures against trusted_ci.known_gaps."""
    out: list[str] = []
    prev_indent = -1
    for ln in text.splitlines():
        m = _TAP_POINT.match(ln)
        if not m:
            continue
        indent, kind, desc = len(m.group(1)), m.group(2), m.group(3) or ""
        leaf = prev_indent <= indent
        prev_indent = indent
        if kind != "not ok" or not leaf or _TAP_DIRECTIVE.search(desc):
            continue
        out.append(re.sub(r"\\(.)", r"\1", desc.strip()))
    return out


def _junit_root(p: Path):
    """Root element of one junit report. The report is written while the CANDIDATE's tests run, so it is untrusted:
    any DTD (the only route to entity expansion or external entities) is refused, which the callers record as a
    failed job. defusedxml parses it when installed; the DTD refusal applies either way."""
    raw = p.read_bytes()
    low = raw.lower()
    if b"<!doctype" in low or b"<!entity" in low:
        raise ValueError(f"{p}: junit report carries a DTD; refused")
    try:
        from defusedxml.ElementTree import fromstring
    except ImportError:
        fromstring = ET.fromstring
    return fromstring(raw)


def junit_skip_names(paths: list[Path]) -> list[str]:
    out = []
    for p in paths:
        for tc in _junit_root(p).iter("testcase"):
            if tc.find("skipped") is not None:
                out.append(f"{tc.get('classname', '')}::{tc.get('name', '')}")
    return out


def vitest_skip_names(doc: dict) -> list[str]:
    return [str(a.get("fullName") or a.get("title") or "?") for r in doc.get("testResults") or []
            for a in r.get("assertionResults") or [] if a.get("status") in ("pending", "skipped", "todo", "disabled")]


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
        root = _junit_root(p)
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
_UNIT = re.compile(r"^Unit\+Integration: (\d+) passed, (\d+) failed, (\d+) skipped\s*$")  # test_build.py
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
            continue
        m = _UNIT.match(line)
        if m:
            seen = True
            n["pass"] += int(m.group(1))
            n["fail"] += int(m.group(2))
            n["skip"] += int(m.group(3))
    n["skip"] += len(soft_skips(text))  # a silent self-skip is a skip, never a pass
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
    names: list[str] = []
    try:
        if vitest is not None:
            vdoc = json.loads(vitest.read_text(encoding="utf-8"))
            n, tf = parse_vitest(vdoc, root)
            names = vitest_skip_names(vdoc)
        else:
            tf = expand_files(root, files)
            if junit:
                n = parse_junit(junit)
                names = junit_skip_names(junit)
            elif log is not None:
                text = Path(log).read_text(encoding="utf-8", errors="replace")
                n = parse_log(text)
                names = tap_skip_names(text)
            elif steps:
                n = parse_steps(steps)
            else:
                text = Path(tap).read_text(encoding="utf-8")
                n = parse_tap(text)
                names = tap_skip_names(text)
                failed = tap_failed_names(text)
                if failed:
                    rec["failed_tests"] = failed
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
    # every skip is named (the gate compares the names with trusted_ci.allowed_skips; an unnamed skip is undeclared)
    return {**rec, **n, "skipped": sorted(names), "test_files": tf}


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


def audit_overlay(pre: dict, post: dict, policy: dict, scratch: bool = False) -> dict:
    """Every path whose bytes differ between two hash manifests, split into harness (allowlisted / pruned) and
    application paths. ok is True only when no application path was added, removed or changed.

    scratch=True (post-run audit only) sets aside paths under trusted_ci.scratch_allowlist that the suites ADDED. A
    scratch path that already existed in the candidate checkout is not scratch: it fails the audit, as does any
    change to or removal of one. Nothing else is tolerated."""
    tpol = policy.get("trusted_ci") or {}
    harness = (tpol.get("overlay_allowlist") or []) + (tpol.get("overlay_prune") or [])
    sc = (tpol.get("scratch_allowlist") or []) if scratch else []
    diff = sorted(p for p in set(pre) | set(post) if pre.get(p) != post.get(p))
    added = [p for p in diff if sc and p not in pre and not gate.path_matches(p, harness) and gate.path_matches(p, sc)]
    held = set(added)
    app = [
        {"path": p, "pre": pre.get(p), "post": post.get(p)}
        for p in diff
        if not gate.path_matches(p, harness) and p not in held
    ]
    in_checkout = sorted(p for p in pre if sc and gate.path_matches(p, sc))

    def cls(m: dict) -> dict:
        res = {}
        for name, g in _APP_CLASSES.items():
            items = sorted((p, h) for p, h in m.items() if gate.path_matches(p, [g]))
            res[name] = {"files": len(items), "sha256": hashlib.sha256(json.dumps(items).encode()).hexdigest()}
        return res

    app_pre = {p: h for p, h in pre.items() if not gate.path_matches(p, harness)}
    app_post = {p: h for p, h in post.items() if not gate.path_matches(p, harness) and p not in held}
    return {
        "ok": not app and not in_checkout,
        "scratch_allowlist": sc,
        "scratch_added": len(added),
        "scratch_added_sha256": hashlib.sha256(json.dumps([(p, post[p]) for p in added]).encode()).hexdigest(),
        "scratch_in_checkout": in_checkout,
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


def source_id(payload: Path, policy: dict) -> dict:
    """What git itself says about the candidate checkout after the suites ran: HEAD, tree, every path git sees as
    changed or untracked (ignored paths excluded), and whether each scratch root is untracked and git-ignored."""
    def g(*a: str) -> str:
        r = subprocess.run(["git", *a], cwd=payload, capture_output=True, text=True, check=False)
        if r.returncode:
            raise ValueError(f"git {a[0]} failed in {payload}: {r.stderr.strip()[:200]}")
        return r.stdout
    sc = (policy.get("trusted_ci") or {}).get("scratch_allowlist") or []
    roots = sorted({x.split("/")[0] for x in sc})
    status = [ln for ln in g("status", "--porcelain=v1", "--untracked-files=all").splitlines() if ln.strip()]
    ign = subprocess.run(["git", "check-ignore", *[f"{r}/x" for r in roots]], cwd=payload, capture_output=True,
                         text=True, check=False).stdout.split() if roots else []
    return {
        "head": g("rev-parse", "HEAD").strip(),
        "tree": g("rev-parse", "HEAD^{tree}").strip(),
        "status": status,
        "scratch_tracked": [f for f in g("ls-files", "--", *roots).splitlines() if f] if roots else [],
        "scratch_not_ignored": [r for r in roots if f"{r}/x" not in ign],
    }


_INTEGRITY = ("manifest/pre_overlay.json", "manifest/post_overlay.json", "manifest/post_run.json",
              "manifest/source_id.json")


def verify_integrity(doc: dict, d: Path, policy: dict, app_sha: str) -> list[str]:
    """Source integrity, recomputed from the digested hash manifests (never from the job's own audit verdict): the
    overlay changed harness paths only; after the suites ran, nothing but declared scratch was added and no
    application path changed; every overlaid file still has its tooling bytes; git agrees."""
    tpol = policy.get("trusted_ci") or {}
    harness = (tpol.get("overlay_allowlist") or []) + (tpol.get("overlay_prune") or [])
    reps = doc.get("reports") if isinstance(doc.get("reports"), dict) else {}
    probs: list[str] = []
    m: dict[str, dict] = {}
    for rel in _INTEGRITY:
        if rel not in reps:
            probs.append(f"{rel} is not digested in the evidence")
            continue
        try:
            m[rel] = json.loads((d / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            probs.append(f"{rel} unreadable: {e}")
            continue
        if not isinstance(m[rel], dict) or not m[rel]:
            probs.append(f"{rel} is empty or not an object")
    if probs:
        return probs
    pre, po, pr, sid = (m[x] for x in _INTEGRITY)
    a1 = audit_overlay(pre, po, policy)
    if not a1["ok"]:
        probs.append(f"overlay: application path(s) changed by the overlay: {[c['path'] for c in a1['app_changed']][:10]}")
    a2 = audit_overlay(pre, pr, policy, scratch=True)
    if a2["app_changed"]:
        probs.append(f"post-run: application path(s) changed after checkout ({len(a2['app_changed'])}): "
                     f"{[c['path'] for c in a2['app_changed']][:10]}")
    if a2["scratch_in_checkout"]:
        probs.append(f"post-run: scratch path(s) exist in the candidate checkout: {a2['scratch_in_checkout'][:10]}")
    ov = {o.get("path"): o.get("sha256") for o in doc.get("overlay") or [] if isinstance(o, dict)}
    for p, h in ov.items():
        if po.get(p) != h or pr.get(p) != h:
            probs.append(f"overlay {p} sha256 != payload manifest (post-overlay {str(po.get(p))[:12]}, "
                         f"post-run {str(pr.get(p))[:12]})")
    pruned = set(doc.get("pruned") or [])
    for p in a2["harness_changed"]:
        if p not in ov and p not in pruned:
            probs.append(f"harness path {p} changed but is not in the overlay manifest")
    for p in sorted(pruned):
        if p in pr:
            probs.append(f"pruned path {p} is present after the run")
    if sid.get("head") != app_sha:
        probs.append(f"payload HEAD {str(sid.get('head'))[:12]!r} != candidate {app_sha[:12]!r}")
    st = sid.get("status")
    dirty = [ln for ln in (st if isinstance(st, list) else ["status missing"])
             if not gate.path_matches(str(ln)[3:].strip('"'), harness)
             and not any(part in _SKIP_DIRS for part in str(ln)[3:].strip('"').split("/"))]
    if dirty:
        probs.append(f"git status: non-harness path(s) changed or untracked in the payload: {dirty[:10]}")
    if sid.get("scratch_tracked") or sid.get("scratch_not_ignored"):
        probs.append(f"scratch is tracked or not git-ignored at the candidate: tracked "
                     f"{(sid.get('scratch_tracked') or [])[:5]} not ignored {sid.get('scratch_not_ignored')}")
    return probs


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
    exception: dict | None = None,
) -> dict:
    """exception: {reason, baseline_sha, lane} from the workflow's known_gap_exception input; bound only when the
    reason is non-empty, so a run without it writes exactly the document it always did."""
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
        **({"known_gap_exception": exception} if exception and str(exception.get("reason") or "").strip() else {}),
    }


def exception_from_env() -> dict | None:
    """{reason, baseline_sha, lane} from GJ_RELEASE_KNOWN_GAP_EXCEPTION / GJ_RELEASE_BASELINE_SHA / GJ_RELEASE_LANE;
    None when the reason is empty."""
    reason = os.environ.get(gate.KNOWN_GAP_ENV, "").strip()
    if not reason:
        return None
    return {"reason": reason, "baseline_sha": os.environ.get("GJ_RELEASE_BASELINE_SHA", "").strip(),
            "lane": os.environ.get("GJ_RELEASE_LANE", "").strip()}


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
        "tests": "tests.log", "sast": "sast_steps.log"}


def _gh_api(path: str) -> bytes:
    p = subprocess.run(["gh", "api", path], capture_output=True, timeout=120, check=False)
    if p.returncode and b"--allow-escape-sequences" in p.stderr:  # newer gh refuses job logs (ANSI colours) without it
        p = subprocess.run(["gh", "api", "--allow-escape-sequences", path], capture_output=True, timeout=120, check=False)
    if p.returncode:
        raise ValueError(f"gh api {path.split('?')[0]} failed: {p.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return p.stdout


_SAST_STEP = re.compile(r"^sast-step ([A-Za-z0-9_.-]+) rc=(-?\d+)\s*$")


def _recount(job: str, d: Path) -> tuple[dict, list[str]] | None:
    """(counts, skip names) re-derived from the job's digested raw report; None when the report is absent."""
    if job == "python-pytest":
        xs = sorted(d.glob("pytest_*.xml"))
        return (parse_junit(xs), junit_skip_names(xs)) if xs else None
    f = d / _RAW.get(job, "")
    if job not in _RAW or not f.is_file():
        return None
    text = f.read_text(encoding="utf-8", errors="replace")
    if job == "sast":  # one line per scanner step, written by the step itself: sast-step <name> rc=<n>
        steps = [f"{m.group(1)}={m.group(2)}" for m in map(_SAST_STEP.match, text.splitlines()) if m]
        return (parse_steps(steps), []) if steps else None
    if job == "worker-vitest":
        vdoc = json.loads(text)
        return parse_vitest(vdoc, d)[0], vitest_skip_names(vdoc)
    if job == "tests":
        return parse_log(text), tap_skip_names(text)
    return parse_tap(text), tap_skip_names(text)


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
        if r.get("error"):
            continue  # already recorded as a failure (no report = no pass); the gate rejects the job
        try:
            rc = _recount(j, d)
        except (OSError, ValueError, TypeError, ET.ParseError) as e:
            probs.append(f"job {j}: raw report unparseable: {e}")
            continue
        if rc is None:
            probs.append(f"job {j}: raw report missing")
            continue
        n, names = rc
        got = {k: r.get(k) for k in ("pass", "fail", "skip")}
        if r.get("exit_code") != 0 and n["fail"] == 0:
            n["fail"] = 1
        if got != n:
            probs.append(f"job {j}: counts {got} != raw report {n}")
        if r.get("skipped") != sorted(names):
            probs.append(f"job {j}: skipped names {r.get('skipped')} != raw report {sorted(names)}")
        if gate.known_gap_exception(doc) is not None and j in ("journeys", "security-tenant-isolation"):
            raw_failed = tap_failed_names((d / _RAW[j]).read_text(encoding="utf-8", errors="replace"))
            if (r.get("failed_tests") or []) != raw_failed:
                probs.append(f"job {j}: failing test names {r.get('failed_tests')} != raw report {raw_failed}")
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
    # cd-staging always executes main's workflow file and pins its tooling to a sha on main; GitHub reports the
    # release head (workflow_run) or main's tip (dispatch) as head_sha, so its run is bound by the staging gate's own
    # provenance rule. The run's conclusion is not asked here: the trusted-ci job's conclusion is, below.
    staging = run.get("path") == gate.STAGING_WORKFLOW_PATH
    job_head = run.get("head_sha") if staging else tooling_sha
    if staging:
        why = gate.run_trust_problem(run, app_sha, repo, concluded=False)
        if why:
            probs.append(f"run {run_id}: {why}")
    elif run.get("head_sha") != tooling_sha:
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
    if job.get("status") != "completed" or job.get("head_sha") not in (None, job_head):
        probs.append(f"job {job.get('id')} status {job.get('status')} head_sha {str(job.get('head_sha'))[:12]}")
    elif job.get("conclusion") != "success":
        probs.append(f"job {job.get('id')} concluded {job.get('conclusion')!r}, not success")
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
           now: dt.datetime | None = None, api=_gh_api, offline: bool = False, in_job: bool = False,
           payload_repo: Path | None = None) -> dict:
    """Full verdict for one trusted-CI artifact dir: gate semantics + raw-report binding + source integrity + GitHub
    binding. in_job=True is the gate the trusted-ci job runs on its own evidence before the job can conclude: every
    check except the GitHub binding (the job's log and artifact digest do not exist until it ends), so its PASS is
    marked not authoritative; the workflow's verify job repeats it with the binding."""
    policy = gate.load_policy()
    need = set((policy.get("trusted_ci") or {}).get("jobs") or [])
    scope = "in-job" if in_job else "offline" if offline else "github-bound"
    try:
        raw = (d / "trusted_ci.json").read_bytes()
        doc = json.loads(raw)
        if not isinstance(doc, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as e:
        return {"pass": False, "authoritative": False, "scope": scope, "clean_jobs": [], "counts": {}, "github": {},
                "problems": [f"evidence: trusted_ci.json missing or unreadable: {e}"]}
    now = now or dt.datetime.now(dt.timezone.utc)
    excepted: dict = {}
    ok, probs = gate.verify_trusted_ci(doc, app_sha, tooling_sha, gate._cases()[1], policy, max_age_h, now,
                                       tooling_repo, payload_repo, excepted)
    probs = [f"gate: {x}" for x in probs] + [f"raw: {x}" for x in verify_raw(doc, d, policy)]
    probs += [f"integrity: {x}" for x in verify_integrity(doc, d, policy, app_sha)]
    for j in sorted(need - set(ok)):
        if not any(f"job {j}" in x for x in probs):
            probs.append(f"gate: job {j}: no clean record in the evidence")
    facts: dict = {}
    if in_job:
        pass
    elif offline:
        probs.append("github: not checked (offline)")
    else:
        facts, gp = verify_github(doc, raw, repo or "", app_sha, tooling_sha, api)
        probs += [f"github: {x}" for x in gp]
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    counts = {j: {k: r.get(k) for k in ("pass", "fail", "skip", "exit_code")} for j, r in jobs.items()
              if isinstance(r, dict)}
    passed = not probs and set(ok) == need and bool(need)
    res = {"pass": passed, "authoritative": passed and scope == "github-bound", "scope": scope,
           "clean_jobs": sorted(ok), "counts": counts, "github": facts, "problems": probs}
    if excepted:  # accepted only under the operator's known-gap exception: never reported as PASS
        reason = next(iter(excepted.values()))["reason"]
        res["clean_jobs"] = sorted(set(ok) - set(excepted))
        res["excepted"] = {j: {"fail": v["fail"], "names": v["names"]} for j, v in sorted(excepted.items())}
        res["verdict"] = (f"EXCEPTED ({sum(v['fail'] for v in excepted.values())} known gaps: operator: {reason})"
                          if passed else "FAIL")
    return res


# ── controls: every way the evidence can be wrong must fail verify, for the stated reason ─────────────────────────
def _remerge(d: Path) -> None:
    """Rewrite trusted_ci.json from the dir's own records and re-digest every report, as a forger would."""
    doc = json.loads((d / "trusted_ci.json").read_text(encoding="utf-8"))
    doc["jobs"] = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "jobs").glob("*.json"))}
    doc["reports"] = report_digests(d)
    (d / "trusted_ci.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def _edit(f: Path, fn) -> None:
    doc = json.loads(f.read_text(encoding="utf-8"))
    fn(doc)
    f.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def _c_failing(d: Path, canary: Path | None) -> None:
    if canary is None:
        raise ValueError("no canary dir")
    shutil.copyfile(canary / "vitest.json", d / "vitest.json")
    shutil.copyfile(canary / "jobs" / "worker-vitest.json", d / "jobs" / "worker-vitest.json")
    _remerge(d)


def _c_modified(d: Path, canary: Path | None) -> None:
    if canary is None:
        raise ValueError("no canary dir")
    for f in ("post_run.json", "source_id.json"):
        shutil.copyfile(canary / "manifest" / f, d / "manifest" / f)
    _remerge(d)


def _c_missing(d: Path, _c) -> None:
    (d / "journeys.tap").unlink()


def _c_manifest(d: Path, _c) -> None:
    def fn(m: dict) -> None:
        k = sorted(m)[0]
        m[k] = hashlib.sha256(b"tampered").hexdigest()
    _edit(d / "manifest" / "post_run.json", fn)


def _c_overlay(d: Path, _c) -> None:
    _edit(d / "trusted_ci.json", lambda m: m["overlay"][0].update(sha256=hashlib.sha256(b"tampered").hexdigest()))


def _c_skipped_job(d: Path, _c) -> None:
    (d / "jobs" / "security-tenant-isolation.json").unlink()
    _remerge(d)


def _c_undeclared_skip(d: Path, _c) -> None:
    def fn(r: dict) -> None:
        r.update({"pass": r["pass"] - 1, "skip": r["skip"] + 1,
                  "skipped": sorted([*(r.get("skipped") or []), "control: a skip nobody declared"])})
    _edit(d / "jobs" / "journeys.json", fn)
    _remerge(d)


def _c_suppressed(d: Path, _c) -> None:
    _edit(d / "jobs" / "python-pytest.json", lambda r: r.update({"pass": r["pass"] - 1, "fail": 1, "exit_code": 1}))
    _remerge(d)


def _c_no_evidence(d: Path, _c) -> None:
    (d / "trusted_ci.json").unlink()


def _c_kg_failure(d: Path, reason: str) -> None:
    def fn(r: dict) -> None:
        r.update({"pass": r["pass"] - 1, "fail": 1, "exit_code": 1, "failed_tests": ["control: a failure nobody listed"]})
    _edit(d / "jobs" / "security-tenant-isolation.json", fn)
    _remerge(d)
    if reason:
        _edit(d / "trusted_ci.json", lambda m: m.update(known_gap_exception={
            "reason": reason, "baseline_sha": m["app_sha"], "lane": "presentation"}))


def _c_kg_unlisted(d: Path, _c) -> None:
    _c_kg_failure(d, "control: operator known-gap exception for an unlisted failure")


def _c_kg_no_reason(d: Path, _c) -> None:
    _c_kg_failure(d, "")


# (control, mutation, verify() overrides, regex one NEW problem must match)
CONTROLS = (
    ("failing-mandatory-test", _c_failing, {}, r"^gate: job worker-vitest: .*not clean: pass \d+ fail [1-9]"),
    ("payload-file-modified-after-checkout", _c_modified, {},
     r"^integrity: post-run: application path\(s\) changed after checkout .*platform_worker/src/"),
    ("missing-evidence-file", _c_missing, {}, r"^raw: report journeys\.tap missing"),
    ("tampered-manifest", _c_manifest, {}, r"^raw: report manifest/post_run\.json sha256 differs"),
    ("tampered-overlay-manifest", _c_overlay, {}, r"^gate: overlay \S+ sha256 differs from tooling"),
    ("mismatched-app-sha", None, {"app_sha": "1" * 40}, r"^gate: app_sha '[0-9a-f]{12}' != candidate '111111111111'"),
    ("mismatched-tooling-sha", None, {"tooling_sha": "2" * 40},
     r"^gate: tooling_sha '[0-9a-f]{12}' != pinned tooling '222222222222'"),
    ("skipped-mandatory-job", _c_skipped_job, {}, r"^raw: job security-tenant-isolation missing from the evidence"),
    ("undeclared-skip", _c_undeclared_skip, {}, r"^gate: job journeys: .*undeclared skip\(s\)"),
    ("recorded-failure-kept-green", _c_suppressed, {}, r"^gate: job python-pytest: .*not clean: pass \d+ fail 1 "),
    ("evidence-file-absent", _c_no_evidence, {}, r"^evidence: trusted_ci\.json missing or unreadable"),
    ("known-gap-unlisted-failure", _c_kg_unlisted, {},
     r"^gate: job security-tenant-isolation: .*known-gap exception refused: .*not in known_gaps"),
    ("known-gap-no-reason", _c_kg_no_reason, {},
     r"^gate: job security-tenant-isolation: \['not clean: pass \d+ fail 1 skip \d+ exit 1'"),
)


def controls(baseline: Path, canary: Path | None, work: Path, app_sha: str, tooling_sha: str, tooling_repo: Path,
             now: dt.datetime | None = None) -> dict:
    """Negative controls over one real evidence dir. Each control copies it, breaks one thing, runs the in-job verify
    and must (1) not pass and (2) raise a problem the untouched evidence does not have, matching the control's
    reason. ok only when every control does both."""
    kw = {"repo": None, "app_sha": app_sha, "tooling_sha": tooling_sha, "tooling_repo": tooling_repo, "now": now,
          "in_job": True}
    base = verify(baseline, **kw)
    rows = []
    for name, mutate, over, want in CONTROLS:
        d = work / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(baseline, d)
        try:
            if mutate:
                mutate(d, canary)
            res = verify(d, **{**kw, **over})
            new = [x for x in res["problems"] if x not in base["problems"]]
            hit = [x for x in new if re.search(want, x)]
            row = {"control": name, "expected": want, "verify_pass": res["pass"], "matched": hit[:3],
                   "new_problems": len(new), "ok": res["pass"] is False and bool(hit)}
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            row = {"control": name, "expected": want, "verify_pass": None, "matched": [], "new_problems": 0,
                   "ok": False, "error": f"control could not be applied: {e}"}
        rows.append(row)
    return {"ok": all(r["ok"] for r in rows), "app_sha": app_sha, "tooling_sha": tooling_sha,
            "baseline": {"pass": base["pass"], "problems": base["problems"]}, "controls": rows}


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
    au.add_argument("--scratch", action="store_true",
                    help="post-run audit: set aside paths ADDED under trusted_ci.scratch_allowlist; all else fails")
    au.add_argument("--out", type=Path, required=True)
    v = sub.add_parser("verify")
    v.add_argument("--dir", type=Path, required=True, help="downloaded trusted-CI artifact dir")
    v.add_argument("--repo", default=None)
    v.add_argument("--app-sha", required=True)
    v.add_argument("--tooling-sha", required=True)
    v.add_argument("--tooling-repo", type=Path, default=Path("."))
    v.add_argument("--max-age-h", type=float, default=24.0)
    v.add_argument("--offline", action="store_true")
    v.add_argument("--in-job", action="store_true",
                   help="gate inside the trusted-ci job: all checks but the GitHub binding; PASS is not authoritative")
    v.add_argument("--payload-repo", type=Path, default=None,
                   help="git checkout of the candidate (known-gap exception: guarded paths vs the baseline)")
    v.add_argument("--out", type=Path, required=True)
    si = sub.add_parser("source-id")
    si.add_argument("--payload-dir", type=Path, required=True)
    si.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("controls")
    c.add_argument("--dir", type=Path, required=True, help="real trusted-CI evidence dir (baseline)")
    c.add_argument("--canary-dir", type=Path, default=None, help="really-executed failing run: vitest.json, jobs/, manifest/")
    c.add_argument("--work", type=Path, required=True)
    c.add_argument("--app-sha", required=True)
    c.add_argument("--tooling-sha", required=True)
    c.add_argument("--tooling-repo", type=Path, default=Path("."))
    c.add_argument("--out", type=Path, required=True)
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
            doc = verify(a.dir, a.repo, a.app_sha, a.tooling_sha, a.tooling_repo, a.max_age_h, offline=a.offline,
                         in_job=a.in_job, payload_repo=a.payload_repo)
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
            word = doc.get("verdict") or ("PASS" if doc["pass"] else "FAIL")
            print(f"trusted-ci verify [{doc['scope']}{'' if doc['authoritative'] or not doc['pass'] else ', not authoritative'}]: "
                  f"{word} ({len(doc['problems'])} problem(s))")
            for j, n in sorted(doc["counts"].items()):
                print(f"  {j}: pass {n['pass']} fail {n['fail']} skip {n['skip']} exit {n['exit_code']}")
            for j, x in sorted((doc.get("excepted") or {}).items()):
                print(f"  {j}: EXCEPTED fail {x['fail']}: {x['names']}")
            for x in doc["problems"]:
                print(f"  - {x}")
            return 0 if doc["pass"] else 1
        elif a.cmd == "controls":
            doc = controls(a.dir, a.canary_dir, a.work, a.app_sha, a.tooling_sha, a.tooling_repo)
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
            print(f"trusted-ci controls: {'OK' if doc['ok'] else 'NOT OK'} (baseline pass={doc['baseline']['pass']})")
            for r in doc["controls"]:
                print(f"  {'ok  ' if r['ok'] else 'FAIL'} {r['control']}: verify pass={r['verify_pass']} "
                      f"reason={(r['matched'] or [r.get('error', 'no matching problem')])[0][:220]}")
            return 0 if doc["ok"] else 1
        elif a.cmd == "source-id":
            doc = source_id(a.payload_dir, gate.load_policy())
            msg = f"source id: head {doc['head'][:12]} tree {doc['tree'][:12]} status lines {len(doc['status'])}"
        elif a.cmd == "hash-tree":
            doc = hash_tree(a.root)
            msg = f"hashed {len(doc)} file(s) under {a.root}"
        elif a.cmd == "audit-overlay":
            doc = audit_overlay(
                json.loads(a.pre.read_text(encoding="utf-8")),
                json.loads(a.post.read_text(encoding="utf-8")),
                gate.load_policy(),
                scratch=a.scratch,
            )
            msg = (f"overlay audit: ok={doc['ok']} harness changed {len(doc['harness_changed'])} "
                   f"scratch added {doc['scratch_added']} scratch in checkout {len(doc['scratch_in_checkout'])} "
                   f"application changed {len(doc['app_changed'])} {[c['path'] for c in doc['app_changed']][:20]}")
            if not doc["ok"]:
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
                        reports=report_digests(a.reports_dir) if a.reports_dir else None,
                        exception=exception_from_env())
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
