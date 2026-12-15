"""GreenJobs release gates: staging evidence (promote), post-deploy production_only check, legacy 97/97 report.

description: Operator-approved split (2026-12-15, a principle, not a waiver): every case of
    tests/greenjobs_matrix/cases.json carries `phase`. pre_deploy cases must PASS on production-equivalent staging
    before promote; production_only cases (live data / production infrastructure) are verified right after deploy,
    and any FAIL there triggers release.py rollback --execute. All 97 stay registered; a pre_deploy case without a
    runner FAILS the gate (never skipped); NOT-BUILT and EXPECTED-FAIL-ON-PROD keep their own status, never PASS.
    Subcommands (offline, no network):
      build-evidence  merge this staging run's matrix_run results into the evidence JSON (run_id, app_sha,
                      environment, artifact identity, generated_at, cases_sha256, per-case results).
      check-evidence  the promote gate: PASS only if every pre_deploy case is PASS. Rejection classes:
                      missing, failed, incomplete, stale, sha, env, artifact, unverifiable (a production_only case
                      the post-deploy step cannot run, so a deploy would be rolled back by construction).
      post-deploy     production_only cases from a matrix_run on live: exit 1 unless every one is PASS.
      phase-ids       comma list of case ids of one phase (for matrix_run --ids).
      find-staging-run  (network: GitHub API through `gh api`) the run id of the trusted cd-staging run that uploaded
                      artifact <name>-<sha>. Discovery is BY ARTIFACT NAME, never `gh run list --commit`: a manual
                      dispatch of cd-staging runs main's workflow, so its run head_sha is a main commit, not the
                      release sha (15 Dec). Provenance: run path .github/workflows/greenjobs_cd_staging.yml,
                      conclusion success, same repository, and either event workflow_run on a release/** head with
                      head_sha == sha, or event workflow_dispatch from main. None trusted -> [missing], exit 1.
    Tooling/payload separation (15 Dec): build-evidence / check-evidence take --payload-dir, the checkout of the
    release sha; the artifact identity hashes only the payload (ARTIFACT_INPUTS) read from there, while this file and
    cases.json are main's trusted copies.
    Legacy (no subcommand): the 10 Dec single-run 97/97 report below, kept for its evidence files; it is no longer
    the promote gate.

    Legacy 97/97 report (operator order 2026-12-10): a matrix_run results JSON + smoke JSON pass only if all 97 ids
    appear, every row is PASS, no duplicate (case, site), meta.run_id == --run-id, finished within --max-age-min,
    and the smoke passed with 0 SKIP; writes qa/evidence/release_gate_<run_id>.json.
inputs: build-evidence --sha --env --run-id --matrix PATH... --out PATH [--payload-dir DIR] | check-evidence
    --evidence PATH --sha --env [--max-age-h N] [--payload-dir DIR] | find-staging-run --sha --artifact NAME --repo O/R | post-deploy --matrix PATH [--sha] | phase-ids --phase P | legacy: --matrix --smoke --run-id
    [--max-age-min N] [--cases PATH] [--evidence-dir DIR]
outputs: evidence JSON (build-evidence); gate report JSON under qa/evidence/ (check-evidence, post-deploy, legacy);
    stdout verdict, problems on stderr. Exit 0 pass, 1 fail, 2 unreadable input / usage.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CASES = ROOT / "tests" / "greenjobs_matrix" / "cases.json"
EVIDENCE = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa" / "evidence"
EXPECTED_CASES = 97
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def _parse_ts(s: object) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def evaluate(
    matrix: dict,
    smoke: dict,
    cases_doc: dict,
    cases_sha: str,
    run_id: str,
    max_age_min: int = 120,
    now: dt.datetime | None = None,
) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    problems: list[str] = []
    want = [c["id"] for c in cases_doc["cases"]]
    if len(want) != EXPECTED_CASES or len(set(want)) != len(want):
        problems.append(
            f"cases.json has {len(want)} ids ({len(set(want))} unique), expected {EXPECTED_CASES}"
        )
    matrix = matrix if isinstance(matrix, dict) else {}
    smoke = smoke if isinstance(smoke, dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    meta = matrix.get("meta") if isinstance(matrix.get("meta"), dict) else {}
    if meta.get("run_id") != run_id:
        problems.append(
            f"matrix run_id {meta.get('run_id')!r} != release run id {run_id!r}"
        )
    fin = _parse_ts(meta.get("finished_at"))
    if fin is None:
        problems.append("matrix meta.finished_at missing or unparseable")
    elif (now - fin) > dt.timedelta(minutes=max_age_min):
        problems.append(
            f"matrix results are stale: finished {meta['finished_at']}, max age {max_age_min} min"
        )
    elif fin > now + dt.timedelta(minutes=5):
        problems.append(f"matrix finished_at {meta['finished_at']} is in the future")
    by_status: dict[str, list[str]] = {}
    seen: dict[tuple, int] = {}
    case_state: dict[str, set] = {}
    for r in rows:
        cid, site, st = str(r.get("case_id")), r.get("site"), str(r.get("status"))
        seen[(cid, site)] = seen.get((cid, site), 0) + 1
        by_status.setdefault(st, []).append(cid)
        case_state.setdefault(cid, set()).add(st)
    dups = sorted({f"{k[0]}@{k[1]}" for k, n in seen.items() if n > 1})
    got = {k[0] for k in seen}
    missing = sorted(set(want) - got)
    extra = sorted(got - set(want))
    if dups:
        problems.append(f"duplicate (case, site) rows: {dups}")
    if missing:
        problems.append(f"missing case ids ({len(missing)}): {missing}")
    if extra:
        problems.append(f"ids not in cases.json: {extra}")
    not_pass = {st: sorted(set(ids)) for st, ids in by_status.items() if st != "PASS"}
    for st, ids in sorted(not_pass.items()):
        problems.append(f"{st}: {len(ids)} case(s): {ids}")
    passed = sum(1 for i in want if case_state.get(i) == {"PASS"})
    if passed != EXPECTED_CASES:
        problems.append(f"{passed}/{EXPECTED_CASES} cases PASS")
    checks = smoke.get("checks") if isinstance(smoke.get("checks"), list) else []
    sm_skips = [c.get("name") for c in checks if str(c.get("status")).lower() == "skip"]
    sm_skips += [s for s in (smoke.get("skipped") or []) if s not in sm_skips]
    if not checks:
        problems.append("smoke has no checks")
    if sm_skips:
        problems.append(f"smoke SKIP(s): {sm_skips}")
    if smoke.get("status") != "pass":
        problems.append(f"smoke status {smoke.get('status')!r} is not pass")
    return {
        "run_id": run_id,
        "verdict": "FAIL" if problems else "PASS",
        "evaluated_at": now.isoformat(timespec="seconds"),
        "cases_json_sha256": cases_sha,
        "cases_expected": EXPECTED_CASES,
        "cases_pass": passed,
        "rows": len(rows),
        "rows_by_status": {k: len(v) for k, v in sorted(by_status.items())},
        "ids_by_status": not_pass,
        "missing": missing,
        "duplicates": dups,
        "smoke_skips": sm_skips,
        "matrix_finished_at": meta.get("finished_at"),
        "problems": problems,
    }


def run_gate(
    matrix_path: Path,
    smoke_path: Path,
    run_id: str,
    max_age_min: int = 120,
    cases_path: Path = CASES,
    evidence_dir: Path = EVIDENCE,
    expect_cases_sha: str | None = None,
) -> dict:
    """Evaluate, write the evidence report, return it. Raises ValueError for unreadable input."""
    if not SAFE_ID.match(run_id or ""):
        raise ValueError(f"run id {run_id!r} must match {SAFE_ID.pattern}")
    try:
        raw = Path(cases_path).read_bytes()
        cases_doc = json.loads(raw)
        matrix = json.loads(Path(matrix_path).read_text(encoding="utf-8"))
        smoke = json.loads(Path(smoke_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read gate inputs: {e}") from e
    sha = hashlib.sha256(raw).hexdigest()
    rep = evaluate(matrix, smoke, cases_doc, sha, run_id, max_age_min)
    # the matrix run records the sha of the cases.json it ran; a different file means a different 97
    ran_sha = (
        (matrix.get("meta") or {}).get("cases_sha256")
        if isinstance(matrix, dict)
        else None
    )
    want_sha = expect_cases_sha or ran_sha
    if want_sha and want_sha != sha:
        rep["problems"].append(
            f"cases.json sha {sha[:12]} != expected/run sha {str(want_sha)[:12]}"
        )
        rep["verdict"] = "FAIL"
    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / f"release_gate_{run_id}.json").write_text(
        json.dumps(rep, indent=1) + "\n", encoding="utf-8"
    )
    return rep


# ── staging evidence gate (operator-approved pre_deploy / production_only split, 2026-12-15) ─────────────────

PHASES = ("pre_deploy", "production_only")
# needs with an implemented runner: matrix_run.py (live_ro) and matrix_signin.py (live_signin, ci, live_write).
# tests/greenjobs_matrix/test_cases_registry.py pins this against both modules.
RUNNER_NEEDS = ("live_ro", "live_signin", "ci", "live_write")
# needs the post-deploy step can run against production: matrix_run --env live (live_ro); ci is offline.
# matrix_signin refuses every env but staging-gj for live_signin / live_write, so those cannot verify production.
POST_DEPLOY_RUNNER_NEEDS = ("live_ro", "ci")
# registry statuses that keep their own status and never count as PASS
HELD_STATUS = {"NOT-BUILT": "NOT-BUILT", "EXPECTED-FAIL-ON-PROD": "EXPECTED-FAIL"}
EVIDENCE_KIND = "greenjobs_staging_evidence"
REJECTION_CLASSES = ("missing", "failed", "incomplete", "stale", "sha", "env", "artifact", "unverifiable")
MAX_AGE_H_DEFAULT, MAX_AGE_H_FLOOR, MAX_AGE_H_CEIL = 24, 1, 168
ENVS = Path(__file__).resolve().parent / "environments.json"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
_G = "execution/gtm_client_workflows/greenjobs_redesign/"
# What gets deployed, by input: the Worker bundle (wrangler bundles platform_worker/src with the pinned lockfile) and
# the Pages output (build_site.py + its modules, page sources, proxy overlay, redirects). The built Pages tree is
# environment-specific by design (staging URLs, stats, analytics off), so identity is pinned at these inputs.
ARTIFACT_INPUTS = {
    "worker": (
        _G + "platform_worker/src",
        _G + "platform_worker/wrangler.toml",
        _G + "platform_worker/package.json",
        _G + "platform_worker/package-lock.json",
    ),
    "pages": (
        _G + "build_site.py",
        _G + "validate_site.py",
        _G + "ops/legacy_pages.py",
        _G + "ops/cms_pages.py",
        _G + "ops/generated",
        _G + "deploy/pages_proxy",
        "deliverables/greenjobs_redesign_2026-09-22/src",
    ),
}


def artifact_identity(repo: Path = ROOT) -> dict:
    """sha256 over (path, sha256(bytes)) of every tracked file under ARTIFACT_INPUTS, read from the working tree."""
    import subprocess  # noqa: PLC0415

    out: dict = {"definition": "sha256 of tracked Worker-bundle and Pages-build input files (path + content)"}
    total = hashlib.sha256()
    n = 0
    for part, paths in sorted(ARTIFACT_INPUTS.items()):
        p = subprocess.run(
            ["git", "ls-files", "-z", "--", *paths], cwd=repo, capture_output=True, check=False
        )
        files = sorted(f for f in p.stdout.decode("utf-8", "replace").split("\0") if f)
        if p.returncode or not files:
            raise ValueError(f"artifact inputs for {part} not found in {repo} (git ls-files rc {p.returncode})")
        h = hashlib.sha256()
        for f in files:
            fp = Path(repo) / f
            if not fp.is_file():  # tracked but deleted in the working tree: identity must differ
                h.update(f"{f}\0<absent>\n".encode())
                continue
            h.update(f"{f}\0{hashlib.sha256(fp.read_bytes()).hexdigest()}\n".encode())
        out[f"{part}_inputs_sha256"] = h.hexdigest()
        out[f"{part}_files"] = len(files)
        total.update(f"{part}\0{h.hexdigest()}\n".encode())
        n += len(files)
    out["identity"] = total.hexdigest()
    out["files"] = n
    return out


def _cases(cases_path: Path = CASES) -> tuple[list[dict], str]:
    raw = Path(cases_path).read_bytes()
    return json.loads(raw)["cases"], hashlib.sha256(raw).hexdigest()


def phase_ids(cases: list[dict], phase: str) -> list[str]:
    return [c["id"] for c in cases if c.get("phase") == phase]


def held_status(case: dict) -> str | None:
    return HELD_STATUS.get(str(case.get("matrix_status")))


def required_sites(case: dict) -> list[str]:
    """Sites a case must PASS on: its registry `sites` list ("-" = site-independent, one row with site "-"), the same
    rule matrix_run.case_sites applies. An empty list is a registry defect and leaves nothing to satisfy it."""
    return [str(s) for s in (case.get("sites") or [])]


def missing_sites(case: dict, sites: dict) -> list[str]:
    return [s for s in required_sites(case) if s not in sites]


def _row_status(statuses: list[str]) -> str:
    if not statuses:
        return "NOT_RUN"
    if all(s == "PASS" for s in statuses):
        return "PASS"
    for s in ("FAIL", "BLOCKED", "NOT_AUTOMATED", "SKIP"):
        if s in statuses:
            return s
    return next(s for s in statuses if s != "PASS")


def build_evidence(
    matrices: list[dict],
    sha: str,
    env: str,
    run_id: str,
    cases: list[dict],
    cases_sha: str,
    artifact: dict,
    now: dt.datetime | None = None,
) -> dict:
    """Merge this run's matrix_run results (one per --needs) into one evidence doc. For each (case, site) the row of
    the run whose meta.needs equals the case's needs wins; a case no run enumerated is left out (the gate then
    rejects the evidence as incomplete). Refuses runs of another run id, env or registry."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if not SHA40.match(sha or ""):
        raise ValueError("--sha must be a full 40-hex sha")
    if not SAFE_ID.match(run_id or ""):
        raise ValueError(f"run id {run_id!r} must match {SAFE_ID.pattern}")
    by_case = {c["id"]: c for c in cases}
    picked: dict[tuple, tuple[bool, str]] = {}
    runs = []
    for m in matrices:
        meta = m.get("meta") if isinstance(m, dict) and isinstance(m.get("meta"), dict) else {}
        for k, want in (("run_id", run_id), ("env", env), ("cases_sha256", cases_sha)):
            if meta.get(k) != want:
                raise ValueError(f"matrix run meta.{k} {meta.get(k)!r} != {want!r}")
        runs.append({"needs": meta.get("needs"), "finished_at": meta.get("finished_at"), "rows": len(m.get("rows") or [])})
        for r in m.get("rows") or []:
            cid, site = str(r.get("case_id")), str(r.get("site"))
            if cid not in by_case:
                raise ValueError(f"matrix row for unknown case {cid!r}")
            own = meta.get("needs") == by_case[cid]["needs"]
            key = (cid, site)
            if key not in picked or (own and not picked[key][0]):
                picked[key] = (own, str(r.get("status")))
    per: dict[str, dict] = {}
    for (cid, site), (_own, st) in sorted(picked.items()):
        per.setdefault(cid, {})[site] = st
    out_cases = {}
    for c in cases:
        if c["id"] not in per:
            continue
        sites = per[c["id"]]
        st = held_status(c) or _row_status(list(sites.values()))
        gap = missing_sites(c, sites)
        if st == "PASS" and (gap or not required_sites(c)):
            st = "INCOMPLETE"  # a PASS on some of the case's sites is not a PASS of the case
        out_cases[c["id"]] = {"phase": c.get("phase"), "status": st, "sites": sites, "matrix_status": c.get("matrix_status")}
        if gap:
            out_cases[c["id"]]["missing_sites"] = gap
    return {
        "kind": EVIDENCE_KIND,
        "schema": 1,
        "run_id": run_id,
        "app_sha": sha,
        "environment": env,
        "artifact": artifact,
        "generated_at": now.isoformat(timespec="seconds"),
        "cases_sha256": cases_sha,
        "matrix_runs": runs,
        "cases": out_cases,
    }


def check_evidence(
    ev: object,
    sha: str,
    env: str,
    cases: list[dict],
    cases_sha: str,
    artifact: dict | None,
    max_age_h: float = MAX_AGE_H_DEFAULT,
    now: dt.datetime | None = None,
) -> dict:
    """The promote gate. PASS only if every pre_deploy case is PASS in fresh evidence of this sha, env and artifact.
    Every problem is tagged with its rejection class. `ev` None means the file was missing or unreadable."""
    now = now or dt.datetime.now(dt.timezone.utc)
    max_age_h = max(MAX_AGE_H_FLOOR, min(MAX_AGE_H_CEIL, float(max_age_h)))
    probs: list[tuple[str, str]] = []
    pre = phase_ids(cases, "pre_deploy")
    prod = phase_ids(cases, "production_only")
    unphased = [c["id"] for c in cases if c.get("phase") not in PHASES]
    if len(cases) != EXPECTED_CASES or unphased:
        probs.append(("incomplete", f"registry has {len(cases)} cases (expected {EXPECTED_CASES}); unphased: {unphased}"))
    no_runner = [c["id"] for c in cases if c.get("phase") == "pre_deploy" and c.get("needs") not in RUNNER_NEEDS]
    unverifiable = [
        c["id"] for c in cases
        if c.get("phase") == "production_only" and (c.get("needs") not in POST_DEPLOY_RUNNER_NEEDS or held_status(c))
    ]
    if unverifiable:
        probs.append((
            "unverifiable",
            f"{len(unverifiable)} production_only case(s) the post-deploy step cannot PASS (no production runner, or "
            f"NOT-BUILT / EXPECTED-FAIL): {unverifiable}; a deploy would be rolled back by construction",
        ))
    by_status: dict[str, list[str]] = {}
    if not isinstance(ev, dict):
        probs.append(("missing", "no staging evidence file (absent, unreadable or not a JSON object)"))
        ev = None
    elif ev.get("kind") != EVIDENCE_KIND or not isinstance(ev.get("cases"), dict) or not ev.get("run_id"):
        probs.append(("missing", f"evidence lacks kind {EVIDENCE_KIND!r}, run_id or a cases object"))
        ev = None
    if ev is not None:
        if ev.get("environment") != env:
            probs.append(("env", f"evidence environment {ev.get('environment')!r} != expected staging env {env!r}"))
        else:
            try:
                kind = json.loads(ENVS.read_text(encoding="utf-8"))["envs"].get(env, {}).get("kind")
            except (OSError, ValueError, KeyError) as e:
                kind = f"unreadable ({e})"
            if kind != "staging":
                probs.append(("env", f"environment {env!r} is kind {kind!r} in environments.json, not staging"))
        if not SHA40.match(str(ev.get("app_sha") or "")) or ev.get("app_sha") != sha:
            probs.append(("sha", f"evidence app_sha {ev.get('app_sha')!r} != promoted sha {sha!r}"))
        got_art = (ev.get("artifact") or {}).get("identity") if isinstance(ev.get("artifact"), dict) else None
        want_art = (artifact or {}).get("identity")
        if not want_art or got_art != want_art:
            probs.append(("artifact", f"evidence artifact identity {str(got_art)[:16]!r} != this checkout {str(want_art)[:16]!r}"))
        gen = _parse_ts(ev.get("generated_at"))
        if gen is None:
            probs.append(("stale", "evidence generated_at missing or unparseable"))
        elif now - gen > dt.timedelta(hours=max_age_h):
            probs.append(("stale", f"evidence generated {ev['generated_at']}, older than {max_age_h:g} h"))
        elif gen > now + dt.timedelta(minutes=5):
            probs.append(("stale", f"evidence generated_at {ev['generated_at']} is in the future"))
        if ev.get("cases_sha256") != cases_sha:
            probs.append(("incomplete", f"evidence ran registry {str(ev.get('cases_sha256'))[:12]}, this sha has {cases_sha[:12]}"))
        absent = [i for i in pre if i not in ev["cases"]]
        if absent:
            probs.append(("incomplete", f"{len(absent)} pre_deploy case(s) absent from evidence: {absent}"))
        reg = {c["id"]: c for c in cases}
        site_gaps: dict[str, list[str]] = {}
        for cid in pre:
            if cid not in ev["cases"]:
                continue
            r = ev["cases"][cid] if isinstance(ev["cases"][cid], dict) else {}
            sites = r.get("sites") if isinstance(r.get("sites"), dict) else {}
            st = held_status(reg[cid]) or str(r.get("status"))
            if st == "INCOMPLETE":  # build-evidence's mark for a partial-site PASS: judged from the site rows below
                st = "PASS"
            if st == "PASS" and (not sites or any(v != "PASS" for v in sites.values())):
                st = _row_status([str(v) for v in sites.values()]) if sites else "NOT_RUN"
            gap = missing_sites(reg[cid], sites)
            if st == "PASS" and (gap or not required_sites(reg[cid])):
                # every site the case lists needs its own PASS row; a partial PASS is incomplete, never a PASS
                site_gaps[cid] = gap or ["<registry lists no sites>"]
                continue
            by_status.setdefault(st, []).append(cid)
        if site_gaps:
            probs.append(("incomplete", f"{len(site_gaps)} pre_deploy case(s) lack a PASS on a listed site: "
                          + "; ".join(f"{k} missing {v}" for k, v in list(site_gaps.items())[:20])
                          + (" ..." if len(site_gaps) > 20 else "")))
        bad = {k: v for k, v in by_status.items() if k != "PASS"}
        for st, ids in sorted(bad.items()):
            probs.append(("failed", f"{st}: {len(ids)} pre_deploy case(s): {ids[:20]}{' ...' if len(ids) > 20 else ''}"))
    classes = sorted({c for c, _ in probs}, key=REJECTION_CLASSES.index)
    return {
        "gate": "staging_evidence",
        "verdict": "FAIL" if probs else "PASS",
        "classes": classes,
        "problems": [f"[{c}] {m}" for c, m in probs],
        "sha": sha,
        "env": env,
        "run_id": (ev or {}).get("run_id"),
        "evaluated_at": now.isoformat(timespec="seconds"),
        "max_age_h": max_age_h,
        "cases_json_sha256": cases_sha,
        "phase_counts": {"pre_deploy": len(pre), "production_only": len(prod)},
        "pre_deploy_pass": len(by_status.get("PASS", [])),
        "pre_deploy_by_status": {k: len(v) for k, v in sorted(by_status.items())},
        "pre_deploy_without_runner": no_runner,
        "production_only_unverifiable": unverifiable,
    }


def run_check_evidence(
    evidence_path: Path | None,
    sha: str,
    env: str,
    max_age_h: float = MAX_AGE_H_DEFAULT,
    cases_path: Path = CASES,
    evidence_dir: Path = EVIDENCE,
    repo: Path = ROOT,
) -> dict:
    """Read, evaluate, write qa/evidence/staging_evidence_gate_<sha12>.json, return the report."""
    cases, cases_sha = _cases(cases_path)
    ev = None
    if evidence_path is not None:
        try:
            ev = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ev = None
    try:
        art = artifact_identity(repo)
    except ValueError:
        art = None
    rep = check_evidence(ev, sha, env, cases, cases_sha, art, max_age_h)
    d = Path(evidence_dir)
    d.mkdir(parents=True, exist_ok=True)
    tag = sha[:12] if SHA40.match(sha or "") else "nosha"
    (d / f"staging_evidence_gate_{tag}.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    return rep


STAGING_WORKFLOW_PATH = ".github/workflows/greenjobs_cd_staging.yml"
STAGING_ARTIFACTS = ("greenjobs-staging-evidence", "greenjobs-staging-ledger")


def _gh_api(path: str) -> object:
    """GET one GitHub REST path through the gh CLI (its token; never printed). Raises RuntimeError on any failure."""
    import subprocess  # noqa: PLC0415

    try:
        p = subprocess.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(f"gh api {path.split('?')[0]} failed: {e}") from e
    if p.returncode:
        raise RuntimeError(f"gh api {path.split('?')[0]} rc {p.returncode}: {p.stderr.strip()[:200]}")
    try:
        return json.loads(p.stdout)
    except ValueError as e:
        raise RuntimeError(f"gh api {path.split('?')[0]} returned non-JSON") from e


def run_trust_problem(run: object, sha: str, repo: str) -> str | None:
    """None if this workflow run may vouch for a staging artifact of <sha>; else the reason (evidence quote)."""
    if not isinstance(run, dict):
        return "run unreadable"
    if run.get("path") != STAGING_WORKFLOW_PATH:
        return f"path {run.get('path')!r} is not {STAGING_WORKFLOW_PATH}"
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return f"status {run.get('status')!r} conclusion {run.get('conclusion')!r}"
    head_repo = (run.get("head_repository") or {}).get("full_name") if isinstance(run.get("head_repository"), dict) else None
    if head_repo != repo:
        return f"head repository {head_repo!r} != {repo!r}"
    ev, br = run.get("event"), str(run.get("head_branch") or "")
    if ev == "workflow_run":
        if not br.startswith("release/"):
            return f"workflow_run head_branch {br!r} is not release/**"
        if run.get("head_sha") != sha:
            return f"workflow_run head_sha {str(run.get('head_sha'))[:12]} != {sha[:12]}"
        return None
    if ev == "workflow_dispatch":
        return None if br == "main" else f"workflow_dispatch from {br!r}, not main"
    return f"event {ev!r} is neither workflow_run nor workflow_dispatch"


def find_staging_run(sha: str, artifact: str, repo: str, fetch=_gh_api, max_pages: int = 50) -> tuple[int | None, list[str]]:
    """(newest trusted run id, rejection notes). Lists artifacts by exact name <artifact>-<sha>, paginated
    (per_page=100&page=N until a short page), skips expired ones, then checks each run's provenance."""
    if not SHA40.match(sha or ""):
        return None, [f"[missing] sha {sha!r} is not a 40-hex commit"]
    if artifact not in STAGING_ARTIFACTS:
        return None, [f"[missing] artifact {artifact!r} not one of {STAGING_ARTIFACTS}"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        return None, [f"[missing] repo {repo!r} is not owner/name"]
    name = f"{artifact}-{sha}"
    arts: list[dict] = []
    for page in range(1, max_pages + 1):
        doc = fetch(f"repos/{repo}/actions/artifacts?name={name}&per_page=100&page={page}")
        batch = doc.get("artifacts") if isinstance(doc, dict) else None
        if not isinstance(batch, list):
            raise RuntimeError("artifacts listing has no 'artifacts' array")
        arts.extend(a for a in batch if isinstance(a, dict))
        if len(batch) < 100:
            break
    else:
        raise RuntimeError(f"artifacts listing exceeded {max_pages} pages")
    notes: list[str] = []
    trusted: list[tuple[str, int]] = []
    seen: set[int] = set()
    for a in arts:
        if a.get("name") != name:  # the API filter is exact today; re-check so a looser filter never widens trust
            continue
        if a.get("expired"):
            notes.append(f"artifact {a.get('id')} expired")
            continue
        run_id = (a.get("workflow_run") or {}).get("id") if isinstance(a.get("workflow_run"), dict) else None
        if not isinstance(run_id, int) or run_id in seen:
            continue
        seen.add(run_id)
        run = fetch(f"repos/{repo}/actions/runs/{run_id}")
        why = run_trust_problem(run, sha, repo)
        if why:
            notes.append(f"run {run_id} rejected: {why}")
            continue
        trusted.append((str(run.get("created_at") or ""), run_id))
    if not trusted:
        return None, [f"[missing] no trusted {STAGING_WORKFLOW_PATH} run uploaded {name}"] + notes
    return max(trusted)[1], notes


def post_deploy_check(matrix: object, cases: list[dict], cases_sha: str, sha: str | None = None) -> dict:
    """production_only cases from a matrix_run on live, right after deploy: every one must be PASS on every site
    (NOT_AUTOMATED, BLOCKED, FAIL, a missing case, NOT-BUILT / EXPECTED-FAIL all fail). FAIL -> the workflow rolls back."""
    probs: list[str] = []
    m = matrix if isinstance(matrix, dict) else {}
    meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
    if not m:
        probs.append("[missing] no post-deploy matrix results")
    if m and meta.get("env") != "live":
        probs.append(f"[env] post-deploy matrix env {meta.get('env')!r} != 'live'")
    if m and meta.get("cases_sha256") != cases_sha:
        probs.append("[incomplete] post-deploy matrix ran a different registry")
    rows: dict[str, list[str]] = {}
    for r in m.get("rows") or []:
        rows.setdefault(str(r.get("case_id")), []).append(str(r.get("status")))
    res = {}
    for c in cases:
        if c.get("phase") != "production_only":
            continue
        st = held_status(c) or _row_status(rows.get(c["id"], []))
        res[c["id"]] = st
        if st != "PASS":
            probs.append(f"[failed] {c['id']}: {st}")
    return {"gate": "post_deploy_production_only", "verdict": "FAIL" if probs else "PASS", "sha": sha,
            "results": res, "problems": probs}


def _cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="GreenJobs staging-evidence / post-deploy gates (offline)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-evidence")
    b.add_argument("--sha", required=True)
    b.add_argument("--env", required=True)
    b.add_argument("--run-id", required=True)
    b.add_argument("--matrix", type=Path, action="append", default=[], help="matrix_run JSON (repeat per --needs)")
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--payload-dir", type=Path, default=ROOT, help="checkout of the release sha (artifact identity source)")
    c = sub.add_parser("check-evidence")
    c.add_argument("--evidence", type=Path, default=None)
    c.add_argument("--sha", required=True)
    c.add_argument("--env", required=True)
    c.add_argument("--max-age-h", type=float, default=MAX_AGE_H_DEFAULT)
    c.add_argument("--evidence-dir", type=Path, default=EVIDENCE)
    c.add_argument("--payload-dir", type=Path, default=ROOT, help="checkout of the release sha (artifact identity source)")
    f = sub.add_parser("find-staging-run")
    f.add_argument("--sha", required=True)
    f.add_argument("--artifact", choices=STAGING_ARTIFACTS, required=True)
    f.add_argument("--repo", required=True)
    p = sub.add_parser("post-deploy")
    p.add_argument("--matrix", type=Path, required=True)
    p.add_argument("--sha", default=None)
    p.add_argument("--out", type=Path, default=None)
    i = sub.add_parser("phase-ids")
    i.add_argument("--phase", choices=PHASES, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "find-staging-run":
        try:
            run_id, notes = find_staging_run(a.sha, a.artifact, a.repo)
        except RuntimeError as e:
            print(f"find-staging-run [missing]: {e}", file=sys.stderr)
            return 1
        for x in notes:
            print(f"  - {x}", file=sys.stderr)
        if run_id is None:
            return 1
        print(run_id)
        return 0
    try:
        cases, cases_sha = _cases()
    except (OSError, ValueError, KeyError) as e:
        print(f"cases.json unreadable: {e}", file=sys.stderr)
        return 2
    if a.cmd == "phase-ids":
        print(",".join(phase_ids(cases, a.phase)))
        return 0
    if a.cmd == "build-evidence":
        try:
            ms = [json.loads(Path(x).read_text(encoding="utf-8")) for x in a.matrix]
            doc = build_evidence(ms, a.sha, a.env, a.run_id, cases, cases_sha, artifact_identity(a.payload_dir))
        except (OSError, ValueError) as e:
            print(f"build-evidence: {e}", file=sys.stderr)
            return 2
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        st: dict[str, int] = {}
        for v in doc["cases"].values():
            st[v["status"]] = st.get(v["status"], 0) + 1
        print(f"staging evidence {a.out}: {len(doc['cases'])} cases {dict(sorted(st.items()))}")
        return 0
    if a.cmd == "check-evidence":
        rep = run_check_evidence(a.evidence, a.sha, a.env, a.max_age_h, evidence_dir=a.evidence_dir, repo=a.payload_dir)
        print(f"staging evidence gate {rep['verdict']} {rep['classes']}: {rep['pre_deploy_pass']}/"
              f"{rep['phase_counts']['pre_deploy']} pre_deploy PASS")
        for x in rep["problems"]:
            print(f"  - {x}", file=sys.stderr)
        return 0 if rep["verdict"] == "PASS" else 1
    try:
        m = json.loads(Path(a.matrix).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        m = None
    rep = post_deploy_check(m, cases, cases_sha, a.sha)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(f"post-deploy production_only {rep['verdict']}: {rep['results']}")
    for x in rep["problems"]:
        print(f"  - {x}", file=sys.stderr)
    return 0 if rep["verdict"] == "PASS" else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("build-evidence", "check-evidence", "post-deploy", "phase-ids", "find-staging-run"):
        return _cli(argv)
    ap = argparse.ArgumentParser(
        description="GreenJobs 97/97 release count gate (offline)"
    )
    ap.add_argument("--matrix", type=Path, required=True)
    ap.add_argument("--smoke", type=Path, required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--max-age-min", type=int, default=120)
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--evidence-dir", type=Path, default=EVIDENCE)
    a = ap.parse_args(argv)
    try:
        rep = run_gate(
            a.matrix, a.smoke, a.run_id, a.max_age_min, a.cases, a.evidence_dir
        )
    except ValueError as e:
        print(f"release gate: {e}", file=sys.stderr)
        return 2
    print(
        f"release gate {rep['verdict']}: {rep['cases_pass']}/{rep['cases_expected']} cases PASS, run {rep['run_id']}"
    )
    for p in rep["problems"]:
        print(f"  - {p}", file=sys.stderr)
    return 0 if rep["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
