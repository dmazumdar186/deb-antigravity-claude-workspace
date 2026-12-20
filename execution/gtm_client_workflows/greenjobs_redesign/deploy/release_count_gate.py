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
      impact          (git, offline) maintenance change impact of --base..--sha under deploy/release_impact.json:
                      changed paths (both sides of renames) -> capabilities, plus reverse static importers of changed
                      Worker src; unmapped files, migrations, capabilities deployed outside promote or marked
                      blocks_in_maintenance (the CI / test harness) and missing, skip-marked or assertion-free
                      capability tests block. Sorted JSON on stdout.
      check-evidence --mode maintenance  the maintenance promote gate: strict provenance, then baseline_sha == LKG,
                      the full staging smoke, the recomputed impact, the required CI jobs on the exact sha, the
                      baseline safety cases + impacted cases (PASS, or COVERED_BY_TEST for a non-baseline
                      BLOCKED/NOT_AUTOMATED/NOT_RUN case whose capability tests are unchanged since baseline and
                      passed CI), the production_only
                      protections; every other case is reported as trend with its real status. All 97 reported.
      post-deploy --mode maintenance --smoke  J6-SMOKE-001 must PASS; protected production_only cases need every
                      named production smoke check pass (reported PROTECTED_NOT_VERIFIED, never PASS).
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
import os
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


def judge_case(case: dict, row: object) -> tuple[str, list[str] | None]:
    """(status, site gap) of one pre_deploy case from its evidence row. A gap (not None) means a PASS on only some of
    the case's listed sites: incomplete, never a PASS. A NOT-BUILT / EXPECTED-FAIL registry hold always wins."""
    r = row if isinstance(row, dict) else {}
    sites = r.get("sites") if isinstance(r.get("sites"), dict) else {}
    st = held_status(case) or str(r.get("status"))
    if st == "INCOMPLETE":  # build-evidence's mark for a partial-site PASS: judged from the site rows below
        st = "PASS"
    if st == "PASS" and (not sites or any(v != "PASS" for v in sites.values())):
        st = _row_status([str(v) for v in sites.values()]) if sites else "NOT_RUN"
    gap = missing_sites(case, sites)
    if st == "PASS" and (gap or not required_sites(case)):
        # every site the case lists needs its own PASS row; a partial PASS is incomplete, never a PASS
        return "INCOMPLETE", gap or ["<registry lists no sites>"]
    return st, None


def build_evidence(
    matrices: list[dict],
    sha: str,
    env: str,
    run_id: str,
    cases: list[dict],
    cases_sha: str,
    artifact: dict,
    now: dt.datetime | None = None,
    baseline_sha: str | None = None,
    staging_smoke: dict | None = None,
    impact: dict | None = None,
    tooling_sha: str | None = None,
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
    doc = {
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
    # maintenance-mode fields (release_impact.json): the baseline the change set is measured from, this run's staging
    # smoke summary and the impact computed from the payload; absent unless given (strict evidence is unchanged)
    if baseline_sha is not None:
        doc["baseline_sha"] = baseline_sha
    if staging_smoke is not None:
        doc["staging_smoke"] = staging_smoke
    if impact is not None:
        doc["impact"] = impact
    if tooling_sha is not None:
        doc["tooling_sha"] = tooling_sha
    return doc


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
            st, gap = judge_case(reg[cid], ev["cases"][cid])
            if gap is not None:
                site_gaps[cid] = gap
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


def run_trust_problem(run: object, sha: str, repo: str, concluded: bool = True) -> str | None:
    """None if this workflow run may vouch for a staging artifact of <sha>; else the reason (evidence quote).
    concluded=False skips only the run-conclusion check: for a caller inside the run, which judges the job instead."""
    if not isinstance(run, dict):
        return "run unreadable"
    if run.get("path") != STAGING_WORKFLOW_PATH:
        return f"path {run.get('path')!r} is not {STAGING_WORKFLOW_PATH}"
    if concluded and (run.get("status") != "completed" or run.get("conclusion") != "success"):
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


# ── maintenance release gate (release_impact.json; strict mode above stays available) ──────────────────────────
# A maintenance release changes a known set of files on top of the live last-known-good (LKG) release. The required
# cases are the baseline safety cases plus the cases of every capability the change set touches; every one must PASS on
# staging on each listed site, except that a BLOCKED / NOT_AUTOMATED / not-run non-baseline case counts as
# COVERED_BY_TEST when every touched capability that lists it has its tests at the payload sha (no skip marker, at
# least one assertion), none of those tests or their imported helpers changed between baseline and sha, and its CI
# jobs succeeded on that exact sha. Every other case is reported as `trend` with its real status. The policy
# file is the only source of non-blocking rules; nothing is waived because it fails or lacks automation.

POLICY = Path(__file__).resolve().parent / "release_impact.json"
STAGING_RUN_ID = re.compile(r"^cd-staging-\d+-\d+$")
WORKER_SRC = _G + "platform_worker/src/"
COVERABLE = ("BLOCKED", "NOT_AUTOMATED", "NOT_RUN")
MAINT_CLASSES = REJECTION_CLASSES + ("provenance", "baseline", "smoke", "impact", "ci", "protection")
# Static import rule (documented in the directive): `import ... from '<rel>'`, `export ... from '<rel>'`,
# side-effect `import '<rel>'` and literal `import('<rel>')`, relative specifiers only ('./', '../'). A specifier
# resolves to the exact path, then '<path>.js', then '<path>/index.js'. Comments are not stripped: a commented-out
# import over-counts (safe direction), it never hides an edge.
_IMPORT_RE = re.compile(
    r"""\b(?:import|export)\s[^;'"`]*?\bfrom\s*(['"])(\.{1,2}/[^'"]+)\1"""
    r"""|\bimport\s*(['"])(\.{1,2}/[^'"]+)\3"""
    r"""|\bimport\s*\(\s*(['"])(\.{1,2}/[^'"]+)\5\s*\)"""
)


def load_policy(path: Path = POLICY) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("capabilities"), dict):
        raise ValueError(f"{path} has no capabilities object")
    return doc


def glob_re(pattern: str) -> re.Pattern:
    """'**' matches anything including '/', '*' anything but '/', '?' one non-'/' character; the rest is literal."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def path_matches(path: str, globs: list[str]) -> bool:
    return any(glob_re(g).match(path) for g in globs)


def _git(repo: Path, *args: str) -> tuple[int, bytes]:
    import subprocess  # noqa: PLC0415

    try:
        p = subprocess.run(["git", *args], cwd=repo, capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e).encode()
    return p.returncode, p.stdout


def _resolve_commit(repo: Path, ref: str) -> str | None:
    if not re.fullmatch(r"[0-9a-f]{7,40}", ref or ""):
        return None
    rc, out = _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    full = out.decode().strip()
    return full if rc == 0 and SHA40.match(full) else None


def changed_paths(repo: Path, base: str, sha: str) -> list[dict]:
    """git diff --name-status -M base..sha, both sides of a rename or copy kept. Raises ValueError if git fails."""
    rc, out = _git(repo, "diff", "--name-status", "-z", "-M", f"{base}..{sha}")
    if rc:
        raise ValueError(f"git diff {base[:12]}..{sha[:12]} failed")
    parts = out.decode("utf-8", "replace").split("\0")
    res, i = [], 0
    while i < len(parts) and parts[i]:
        st = parts[i]
        n = 2 if st[:1] in ("R", "C") else 1
        res.append({"status": st[:1], "paths": parts[i + 1:i + 1 + n]})
        i += 1 + n
    return res


def _tree_files(repo: Path, sha: str, prefix: str) -> list[str]:
    rc, out = _git(repo, "ls-tree", "-r", "-z", "--name-only", sha, "--", prefix)
    if rc:
        raise ValueError(f"git ls-tree {sha[:12]} {prefix} failed")
    return sorted(f for f in out.decode("utf-8", "replace").split("\0") if f)


def _show(repo: Path, sha: str, path: str) -> str | None:
    rc, out = _git(repo, "show", f"{sha}:{path}")
    return out.decode("utf-8", "replace") if rc == 0 else None


def worker_importers(repo: Path, sha: str) -> dict[str, set[str]]:
    """Reverse static import graph of platform_worker/src at <sha>: target file -> files that import it."""
    import posixpath  # noqa: PLC0415

    files = _tree_files(repo, sha, WORKER_SRC)
    have = set(files)
    rev: dict[str, set[str]] = {}
    for f in files:
        if not f.endswith((".js", ".mjs")):
            continue
        src = _show(repo, sha, f) or ""
        for m in _IMPORT_RE.finditer(src):
            spec = m.group(2) or m.group(4) or m.group(6)
            tgt = posixpath.normpath(posixpath.join(posixpath.dirname(f), spec))
            for cand in (tgt, tgt + ".js", tgt + "/index.js"):
                if cand in have:
                    rev.setdefault(cand, set()).add(f)
                    break
    return rev


def _closure(seeds: set[str], rev: dict[str, set[str]]) -> dict[str, str]:
    """importer -> the changed file it (transitively) depends on; seeds themselves excluded."""
    via: dict[str, str] = {}
    todo = sorted(seeds)
    origin = {s: s for s in seeds}
    while todo:
        cur = todo.pop(0)
        for imp in sorted(rev.get(cur, ())):
            if imp in origin:
                continue
            origin[imp] = origin[cur]
            via[imp] = origin[cur]
            todo.append(imp)
    return via


def skip_markers(policy: dict) -> list[re.Pattern]:
    return [re.compile(x) for x in policy.get("skip_markers_regex") or []]


def assertion_re(policy: dict) -> re.Pattern:
    return re.compile(policy.get("assertion_regex") or r"\bexpect\(|\bassert")


def test_problems(repo: Path, sha: str, tests: list[str], markers: list[re.Pattern],
                  assertion: re.Pattern | None = None) -> list[str]:
    """Why the listed tests cannot vouch at <sha>: absent, carrying a skip marker (the matching text quoted), or
    empty / assertion-free (no match of the policy's assertion_regex)."""
    out = []
    if not tests:
        return ["capability lists no tests"]
    assertion = assertion or assertion_re({})
    for t in tests:
        body = _show(repo, sha, t)
        if body is None:
            out.append(f"{t} absent at {sha[:12]}")
            continue
        for mk in markers:
            m = mk.search(body)
            if m:
                line = body[: m.start()].count("\n") + 1
                out.append(f"{t}:{line} skip marker {m.group(0)!r}")
                break
        if not assertion.search(body):
            out.append(f"{t} is empty or has no assertion at {sha[:12]}")
    return out


def test_dependencies(repo: Path, sha: str, test: str) -> set[str]:
    """The test file plus every file it reaches through relative imports at <sha> (same import rule as the Worker
    graph), stopping at platform_worker/src: those are the code under test, not part of the test."""
    import posixpath  # noqa: PLC0415

    seen, todo = {test}, [test]
    while todo:
        cur = todo.pop()
        if not cur.endswith((".js", ".mjs", ".cjs")):
            continue
        src = _show(repo, sha, cur)
        if src is None:
            continue
        for m in _IMPORT_RE.finditer(src):
            spec = m.group(2) or m.group(4) or m.group(6)
            tgt = posixpath.normpath(posixpath.join(posixpath.dirname(cur), spec))
            for cand in (tgt, tgt + ".js", tgt + ".mjs", tgt + "/index.js"):
                if _show(repo, sha, cand) is not None:
                    if not cand.startswith(WORKER_SRC) and cand not in seen:
                        seen.add(cand)
                        todo.append(cand)
                    break
    return seen


def capabilities_for(path: str, policy: dict) -> list[str]:
    return sorted(n for n, c in policy["capabilities"].items() if path_matches(path, c.get("paths") or []))


# Content-only data modules (policy `content_only_data_modules`). A listed generated module (one comment line, then
# `export const NAME = <json>;` lines, as tools/export_site_assets.py writes it) is parsed as data, never executed.
# Same rules as the Worker: render() placeholders (render/pages.js render) and the inline <script>s that
# security_headers.js hashes into the CSP (its SCRIPT_RE).
_DATA_EXPORT_RE = re.compile(r"^export const ([A-Z][A-Z0-9_]*) = (.*);$")
_PLACEHOLDER_RE = re.compile(r"\{\{([a-zA-Z0-9_:]+)\}\}")
_BRACES_RE = re.compile(r"\{\{|\}\}")
_SCRIPT_RE = re.compile(r"<script\b([^>]*)>([\s\S]*?)</script>", re.IGNORECASE)


# Markup a changed content template may not add (count per template may not rise between the commits).
_UNSAFE_MARKUP = {
    "<script": re.compile(r"<script", re.I),
    "on*= handler": re.compile(r"\son\w+\s*=", re.I),
    "javascript:": re.compile(r"javascript\s*:", re.I),
    "<iframe": re.compile(r"<iframe", re.I),
    "<form": re.compile(r"<form", re.I),
    "<meta": re.compile(r"<meta", re.I),
    "<base": re.compile(r"<base", re.I),
    "<object": re.compile(r"<object", re.I),
    "<embed": re.compile(r"<embed", re.I),
    "srcdoc": re.compile(r"srcdoc", re.I),
}


def _parse_data_module(src: str | None) -> dict | None:
    """{export name: JSON value} of a generated data module, or None if absent or not exactly that shape."""
    if src is None:
        return None
    lines = src.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines or not lines[0].startswith("// GENERATED "):
        return None
    out: dict = {}
    for ln in lines[1:]:
        m = _DATA_EXPORT_RE.match(ln)
        if not m or m.group(1) in out:
            return None
        try:
            out[m.group(1)] = json.loads(m.group(2))
        except ValueError:
            return None
    return out


def _strings(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for k in sorted(v) for s in _strings(v[k])]
    if isinstance(v, list):
        return [s for x in v for s in _strings(x)]
    return []


_HTTPS_URL_RE = re.compile(r"^https://[^\s\"'<>`]+$")


def _url_list_change(name: str, o, n, url_paths: list[str]) -> tuple[str, list[str]]:
    """(reason, changed keys) for a non-content export that differs. Exempt (reason "") only when every difference
    sits at a policy url_list_paths entry "<EXPORT>.*.<key>" (one wildcard level: the site), the value there is a list
    of https URL strings at both commits, and the export with those keys removed is exactly equal."""
    keys = sorted({p.split(".", 2)[2] for p in url_paths if p.count(".") == 2 and p.split(".")[0] == name
                   and p.split(".")[1] == "*"})
    if not keys or not isinstance(o, dict) or not isinstance(n, dict) or sorted(o) != sorted(n):
        return f"non-content export {name} changed", []
    changed = []
    for site in sorted(o):
        a, b = o[site], n[site]
        if not isinstance(a, dict) or not isinstance(b, dict):
            return f"non-content export {name} changed", []
        if {k: v for k, v in a.items() if k not in keys} != {k: v for k, v in b.items() if k not in keys}:
            return f"non-content export {name} changed outside {keys}", []
        for k in keys:
            if a.get(k) == b.get(k):
                continue
            for v in (a.get(k), b.get(k)):
                if not isinstance(v, list) or not all(isinstance(u, str) and _HTTPS_URL_RE.match(u) for u in v):
                    return f"{name}.{site}.{k} is not a list of https URLs at both commits", []
            changed.append(f"{site}.{k}")
    return "", changed


def content_only_change(repo: Path, b: str, s: str, path: str, spec: dict) -> dict:
    """Whether base..sha changed the listed data module <path> in content only, so its importers compute the same
    thing: identical export names; every export outside spec.content_exports deep-equal; each content export a
    {key: string} object with the same keys, per key the same {{placeholder}} multiset and brace count, and the
    same inline <script> tags (attributes and bodies, which security_headers.js hashes into the CSP). Any doubt
    (absent, unparseable, other shape) is exempt False: the caller propagates as for any module.
    """
    content = list((spec or {}).get("content_exports") or [])
    url_paths = list((spec or {}).get("url_list_paths") or [])
    old, new = _parse_data_module(_show(repo, b, path)), _parse_data_module(
        _show(repo, s, path)
    )
    if old is None or new is None:
        return {
            "exempt": False,
            "reason": "absent or unparseable as a generated data module at base or sha",
        }
    if sorted(old) != sorted(new):
        return {
            "exempt": False,
            "reason": f"export names differ: {sorted(old)} -> {sorted(new)}",
        }
    changed: dict[str, list[str]] = {}
    for name in sorted(old):
        if name not in content:
            if old[name] != new[name]:
                why, keys = _url_list_change(name, old[name], new[name], url_paths)
                if why:
                    return {"exempt": False, "reason": why}
                changed.setdefault(name, []).extend(keys)
            continue
        o, n = old[name], new[name]
        if not isinstance(o, dict) or not isinstance(n, dict):
            return {
                "exempt": False,
                "reason": f"content export {name} is not a key -> string object",
            }
        if sorted(o) != sorted(n):
            return {
                "exempt": False,
                "reason": f"{name} keys differ: -{sorted(set(o) - set(n))} +{sorted(set(n) - set(o))}",
            }
        for k in sorted(o):
            if not isinstance(o[k], str) or not isinstance(n[k], str):
                return {"exempt": False, "reason": f"{name}.{k} is not a string"}
            if o[k] == n[k]:
                continue
            if sorted(_PLACEHOLDER_RE.findall(o[k])) != sorted(
                _PLACEHOLDER_RE.findall(n[k])
            ) or len(_BRACES_RE.findall(o[k])) != len(_BRACES_RE.findall(n[k])):
                return {"exempt": False, "reason": f"{name}.{k} placeholders differ"}
            if _SCRIPT_RE.findall(o[k]) != _SCRIPT_RE.findall(n[k]) or o[
                k
            ].lower().count("<script") != n[k].lower().count("<script"):
                return {
                    "exempt": False,
                    "reason": f"{name}.{k} inline <script> tags differ",
                }
            for what, rx in _UNSAFE_MARKUP.items():
                if len(rx.findall(n[k])) > len(rx.findall(o[k])):
                    return {"exempt": False, "reason": f"{name}.{k} adds {what}"}
            changed.setdefault(name, []).append(k)
    # Belt and braces: the whole set of inline scripts across every content export is unchanged (CSP allow-list).
    if sorted(
        _SCRIPT_RE.findall(
            "\n".join(x for c in content if c in old for x in _strings(old[c]))
        )
    ) != sorted(
        _SCRIPT_RE.findall(
            "\n".join(x for c in content if c in new for x in _strings(new[c]))
        )
    ):
        return {"exempt": False, "reason": "inline <script> set differs"}
    return {
        "exempt": True,
        "changed_keys": changed,
        "evidence": "same exports, non-content exports equal, same keys, placeholders and inline <script>s",
    }


# JS tokenizer for text_constant_modules: comments are dropped (a
# newline inside or around them becomes one "nl" token, so line structure / ASI still counts), quoted strings and the
# static parts of template literals become "lit" tokens, ${} expressions are tokenized recursively, a regex literal
# is one exact token. Any doubt (unterminated literal, raw newline in a quoted string, unbalanced ${, stray char)
# raises _TokenizeError and the caller propagates.
class _TokenizeError(ValueError):
    pass


_JS_PUNCT = sorted(
    ['{', '}', '(', ')', '[', ']', ';', ',', '<', '>', '<=', '>=', '==', '!=', '===', '!==', '+', '-', '*', '/',
     '%', '**', '++', '--', '<<', '>>', '>>>', '&', '|', '^', '!', '~', '&&', '||', '??', '?', '?.', ':', '=',
     '+=', '-=', '*=', '/=', '%=', '**=', '<<=', '>>=', '>>>=', '&=', '|=', '^=', '&&=', '||=', '??=', '=>', '.',
     '...'], key=len, reverse=True)
_JS_IDENT = re.compile(r"[A-Za-z_$\u0080-\uffff][\w$\u0080-\uffff]*")
_JS_NUM = re.compile(r"(?:\d[\w.]*|\.\d[\w]*)")
_JS_REGEX_AFTER_WORDS = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw",
                         "instanceof", "yield", "await"}


def _js_tokens(src: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i = _js_scan(src, 0, out, in_expr=False)
    if i != len(src):
        raise _TokenizeError(f"stopped at offset {i}")
    return out


_JS_REGEX_AFTER_PUNCT = {"=", "(", ",", ":", "[", "!", "&", "|", "?", "{", "}", ";", "&&", "||", "??", "=>",
                         "==", "===", "!=", "!=="}


def _js_regex_allowed(out: list[tuple[str, str]]) -> bool:
    """True only where a "/" can only start a regex: at the start, after = ( , : [ ! & | ? { } ; && || ?? => and
    the comparison operators, or after `return`. Everywhere else the caller treats "/" as division, and only once
    it has proved that no regex can start there (see _js_scan)."""
    prev = next((tk for tk in reversed(out) if tk[0] != "nl"), None)
    if prev is None:
        return True
    kind, val = prev
    if kind == "punct":
        return val in _JS_REGEX_AFTER_PUNCT
    return kind == "ident" and val == "return"


def _js_scan(src: str, i: int, out: list[tuple[str, str]], in_expr: bool) -> int:
    n, depth, nl = len(src), 0, False
    while i < n:
        c = src[i]
        if c in " \t\r\n\ufeff\u00a0":
            nl = nl or c == "\n"
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise _TokenizeError("unterminated comment")
            nl = nl or "\n" in src[i:j]
            i = j + 2
            continue
        if nl and out:
            out.append(("nl", ""))
        nl = False
        if in_expr and c == "}" and depth == 0:
            return i
        if c in "'\"":
            j, buf = i + 1, []
            while True:
                if j >= n or src[j] == "\n":
                    raise _TokenizeError("unterminated string or raw newline in a string")
                if src[j] == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                if src[j] == c:
                    break
                buf.append(src[j])
                j += 1
            out.append(("lit", "".join(buf)))
            out.append(("punct", "'"))  # string delimiter marker: a string never compares equal to a template
            i = j + 1
            continue
        if c == "`":
            out.append(("tpl_open", "`"))
            j, buf = i + 1, []
            while True:
                if j >= n:
                    raise _TokenizeError("unterminated template literal")
                if src[j] == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                if src[j] == "`":
                    out.append(("lit", "".join(buf)))
                    out.append(("tpl_close", "`"))
                    i = j + 1
                    break
                if src.startswith("${", j):
                    out.append(("lit", "".join(buf)))
                    buf = []
                    out.append(("expr_open", "${"))
                    j = _js_scan(src, j + 2, out, in_expr=True)
                    if j >= n or src[j] != "}":
                        raise _TokenizeError("unbalanced ${ in a template literal")
                    out.append(("expr_close", "}"))
                    j += 1
                    continue
                buf.append(src[j])
                j += 1
            continue
        if c == "/" and not _js_regex_allowed(out):
            # Division, provably: a regex literal must close with "/" on the same line, so a "/" with no further
            # "/" before the end of its line cannot start one. Anything else is ambiguous: fail closed.
            eol = src.find("\n", i)
            if "/" in src[i + 1: n if eol < 0 else eol]:
                raise _TokenizeError(f"ambiguous '/' at offset {i}")
        elif c == "/":
            j, cls = i + 1, False
            while True:
                if j >= n or src[j] == "\n":
                    raise _TokenizeError("unterminated regex literal")
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    cls = True
                elif ch == "]":
                    cls = False
                elif ch == "/" and not cls:
                    break
                j += 1
            m = _JS_IDENT.match(src, j + 1)
            end = m.end() if m else j + 1
            out.append(("regex", src[i:end]))
            i = end
            continue
        m = _JS_IDENT.match(src, i) or _JS_NUM.match(src, i)
        if m:
            out.append(("ident" if not c.isdigit() and c != "." else "num", m.group(0)))
            i = m.end()
            continue
        for p in _JS_PUNCT:
            if src.startswith(p, i):
                if p == "{":
                    depth += 1
                elif p == "}":
                    depth -= 1
                    if depth < 0:
                        raise _TokenizeError("unbalanced }")
                out.append(("punct", p))
                i += len(p)
                break
        else:
            raise _TokenizeError(f"unexpected character {c!r} at offset {i}")
    if in_expr:
        raise _TokenizeError("unterminated ${ expression")
    return i


# Named text constants (policy `text_constant_modules`): the only change a listed module may carry without
# propagating is the plain-text value of a top-level `const NAME = '<text>';` whose NAME is listed and which is used
# nowhere but as `${NAME}` inside an untagged template literal that is not compared or indexed, and EVERY such use
# sits in a safe HTML context (_text_const_use_ctx): element text between tags, or a quoted value of an allowlisted
# attribute. Anything the scanner cannot classify fails closed (the module propagates as a normal code change).
_TEXT_CONST_FORBIDDEN = re.compile(r"[<>\"'`&\\]|\{\{|\$\{|javascript\s*:", re.I)
# Attributes whose quoted value is inert text. Deliberately an allowlist (not a denylist of on*/href/src/action/
# formaction/style/srcdoc): an attribute not named here, e.g. <object data="...">, fails closed.
_TEXT_CONST_SAFE_ATTRS = {"alt", "title", "aria-label"}
# Elements whose content is not plain element text (raw text, script, foreign content): any use after one of these
# in the holding template fails closed.
_TEXT_CONST_RAW_ELEMENTS = {"script", "style", "svg", "math", "iframe", "noscript", "template", "textarea", "title",
                            "xmp", "noembed", "noframes", "plaintext", "object", "embed"}
_TAGGING_PREV = {"ident", "num", "tpl_close"}
_COMPARE = {"==", "===", "!=", "!==", "<", ">", "<=", ">=", "in", "instanceof"}


def _text_const_decls(tokens: list[tuple[str, str]], names: set[str]) -> dict[int, str] | str:
    """{index of the value lit token: NAME} for each top-level `const NAME = '<text>';` (NAME listed, not
    exported), or a reason string if a listed NAME is used any other way than a plain `${NAME}` interpolation."""
    depth, tpl, decls, holders = 0, 0, {}, set()
    nz = [k for k, tk in enumerate(tokens) if tk[0] != "nl"]
    pos = {k: x for x, k in enumerate(nz)}

    def at(k: int, d: int) -> tuple[str, str]:
        x = pos[k] + d
        return tokens[nz[x]] if 0 <= x < len(nz) else ("", "")

    for k, (kind, val) in enumerate(tokens):
        if kind == "tpl_open":
            tpl += 1
        elif kind == "tpl_close":
            tpl -= 1
        elif kind == "punct" and val in "{}" and tpl == 0:
            depth += 1 if val == "{" else -1
        if kind != "ident" or val not in names:
            continue
        if (depth == 0 and tpl == 0 and at(k, -1) == ("ident", "const") and at(k, -2) != ("ident", "export")
                and at(k, 1) == ("punct", "=") and at(k, 2)[0] == "lit" and at(k, 3) == ("punct", "'")
                and at(k, 4) == ("punct", ";")):
            if val in decls.values():
                return f"{val} declared twice"
            decls[nz[pos[k] + 2]] = val
            continue
        if at(k, -1) != ("expr_open", "${") or at(k, 1) != ("expr_close", "}"):
            return f"{val} used other than as a ${{{val}}} interpolation"
        bad, holder = _text_const_interp(tokens, nz, pos, k, val)
        if bad:
            return bad
        if holder:
            holders.add(holder)
    missing = names - set(decls.values())
    if missing:
        return f"no top-level plain const for {sorted(missing)}"
    bad = _text_const_holders(tokens, nz, pos, names, holders)
    if bad:
        return bad
    bad = _text_const_dynamic_access(tokens, nz, pos, names, holders)
    if bad:
        return bad
    return decls


def _text_const_interp(tokens: list[tuple[str, str]], nz: list[int], pos: dict[int, int], k: int,
                       val: str) -> tuple[str | None, str | None]:
    """(reason, None) when the `${val}` at token k (an ident directly inside ${ }) is not provably inert text, else
    (None, holder): holder is the IDENT the enclosing template is assigned to (`IDENT = `...`;`; a `return`ed
    template fails closed in _text_const_use_ctx, since its caller is unchecked). The template must be untagged, not compared, indexed or called on, and pass
    _text_const_use_ctx."""
    def at(i: int, d: int) -> tuple[str, str]:
        x = pos[i] + d
        return tokens[nz[x]] if 0 <= x < len(nz) else ("", "")

    o = next((x for x in range(k - 1, -1, -1) if tokens[x][0] == "tpl_open" and _tpl_owner_ok(tokens, x, k)), -1)
    if o < 0:
        return f"{val} interpolation has no enclosing template literal", None
    before, close = at(o, -1), _tpl_close_of(tokens, o)
    after = at(close, 1) if close >= 0 else ("", "")
    tagged = before[0] in _TAGGING_PREV and not (before[0] == "ident" and before[1] in _JS_REGEX_AFTER_WORDS)
    if tagged or before == ("punct", ")") or before == ("punct", "]") or before[1] in _COMPARE \
            or after[1] in _COMPARE or after in (("punct", "."), ("punct", "?."), ("punct", "["), ("punct", "(")):
        return f"{val} interpolated into a template that is tagged, compared or indexed", None
    bad = _text_const_use_ctx(tokens, nz, pos, o, close, nz[pos[k] - 1])
    if bad:
        return f"{val} use fails closed: {bad}", None
    if before != ("punct", "="):
        return f"{val} template is not assigned to an identifier", None
    return None, at(o, -2)[1]


def _open_brackets(tokens: list[tuple[str, str]], end: int) -> list[tuple[str, int]]:
    """Stack of (opener, token index) still open just before token <end>: ( [ { tpl_open expr_open."""
    stack: list[tuple[str, int]] = []
    pairs = {")": "(", "]": "[", "}": "{", "tpl_close": "tpl_open", "expr_close": "expr_open"}
    for x in range(end):
        kind, v = tokens[x]
        key = kind if kind in ("tpl_open", "tpl_close", "expr_open", "expr_close") else (v if kind == "punct" else "")
        if key in ("(", "[", "{", "tpl_open", "expr_open"):
            stack.append((key, x))
        elif key in pairs:
            if not stack or stack[-1][0] != pairs[key]:
                return [("?", x)]
            stack.pop()
    return stack


def _text_const_holders(tokens: list[tuple[str, str]], nz: list[int], pos: dict[int, int], names: set[str],
                        holders: set[str]) -> str | None:
    """Follow every holder (an IDENT assigned a template that interpolates a listed constant or another holder).
    None when each holder is declared exactly once with let/const, is only ever assigned a template or '', and
    every other occurrence is a property value of an object literal that is the whole value of a `return`, or a
    whole `${holder}` interpolation in another template that passes the same rules (whose IDENT then becomes a
    holder too, transitively). Any other occurrence fails closed."""
    def at(i: int, d: int) -> tuple[str, str]:
        x = pos[i] + d
        return tokens[nz[x]] if 0 <= x < len(nz) else ("", "")

    def value_ok(eq: int) -> bool:
        """The value after the `=` at token eq is a whole template or '' ending the statement."""
        v = at(eq, 1)
        if v[0] == "tpl_open":
            close = _tpl_close_of(tokens, nz[pos[eq] + 1])
            return close >= 0 and at(close, 1) in (("punct", ";"), ("punct", "}"))
        return v == ("lit", "") and at(eq, 2) == ("punct", "'") and at(eq, 3) in (("punct", ";"), ("punct", "}"))

    done: set[str] = set()
    todo = sorted(holders)
    while todo:
        h = todo.pop()
        if h in done:
            continue
        done.add(h)
        if h in names or not _JS_IDENT.fullmatch(h or "") or h in _JS_REGEX_AFTER_WORDS:
            return f"holder {h!r} is not a plain identifier"
        n_decl = 0
        for k, (kind, v) in enumerate(tokens):
            if kind != "ident" or v != h:
                continue
            p1, p2, p3, n1 = at(k, -1), at(k, -2), at(k, -3), at(k, 1)
            stack = _open_brackets(tokens, k)
            if any(b != "{" for b, _ in stack):
                if p1 == ("expr_open", "${") and n1 == ("expr_close", "}"):
                    bad, nxt = _text_const_interp(tokens, nz, pos, k, h)
                    if bad:
                        return f"holder {bad}"
                    todo.append(nxt)
                    continue
                return f"holder {h} used outside an object-literal value or a ${{{h}}} interpolation"
            if n1 == ("punct", "=") and p1[1] in ("let", "const") and p1[0] == "ident":
                if p2 == ("ident", "export") or not value_ok(nz[pos[k] + 1]):
                    return f"holder {h} declaration is not a non-exported let/const of a template or ''"
                n_decl += 1
                continue
            if n1 == ("punct", "=") and (p1 in (("punct", ";"), ("punct", "{"), ("punct", "}"), ("punct", ")"))
                                         or p1 == ("ident", "else")):
                if not value_ok(nz[pos[k] + 1]):
                    return f"holder {h} is assigned something other than a template or ''"
                continue
            # property value of an object literal that is the whole value of a `return`
            obj = stack[-1][1] if stack else -1
            shorthand = p1 in (("punct", "{"), ("punct", ",")) and n1 in (("punct", ","), ("punct", "}"))
            keyed = (p1 == ("punct", ":") and p2[0] == "ident" and p3 in (("punct", "{"), ("punct", ","))
                     and n1 in (("punct", ","), ("punct", "}")))
            if obj >= 0 and (shorthand or keyed) and at(obj, -1) == ("ident", "return"):
                oclose = _brace_close_of(tokens, obj)
                # (every opener around the object is already a `{`: the stack check at k covers it)
                if oclose >= 0 and at(oclose, 1) in (("punct", ";"), ("punct", "}")):
                    continue
            return f"holder {h} used outside an object-literal value or a ${{{h}}} interpolation"
        if n_decl != 1:
            return f"holder {h} is not declared exactly once with let/const ({n_decl})"
    return None


def _brace_close_of(tokens: list[tuple[str, str]], o: int) -> int:
    d = 0
    for x in range(o, len(tokens)):
        if tokens[x] == ("punct", "{"):
            d += 1
        elif tokens[x] == ("punct", "}"):
            d -= 1
            if d == 0:
                return x
    return -1


# Dynamic name lookup in a text-constant module: anything that can reach a binding by a computed name fails closed.
_TEXT_CONST_BANNED_IDENTS = {"eval", "Function", "with", "globalThis"}
_TEXT_CONST_BANNED_INDEXED = {"window", "self", "this"}


def _text_const_dynamic_access(tokens: list[tuple[str, str]], nz: list[int], pos: dict[int, int], names: set[str],
                               holders_seed: set[str]) -> str | None:
    """None unless the module could reach a listed constant or a holder by a computed name: ident eval, Function,
    with or globalThis; window[ / self[ / this[ (also via ?.[); import( ; or any string literal or template text
    naming a listed constant (substring), or a holder (identifier-bounded in a quoted string, or a whole template
    chunk equal to its name; template markup such as class="bcorp" stays legal)."""
    def at(i: int, d: int) -> tuple[str, str]:
        x = pos[i] + d
        return tokens[nz[x]] if 0 <= x < len(nz) else ("", "")

    for k, (kind, v) in enumerate(tokens):
        if kind != "ident":
            continue
        n1, n2 = at(k, 1), at(k, 2)
        if v in _TEXT_CONST_BANNED_IDENTS:
            return f"module uses {v!r} (dynamic name lookup)"
        if v in _TEXT_CONST_BANNED_INDEXED and (n1 == ("punct", "[") or (n1 == ("punct", "?.") and n2 == ("punct", "["))):
            return f"module indexes {v!r} by a computed name"
        if v == "import" and n1 == ("punct", "("):
            return "module uses dynamic import()"
    holders = _text_const_all_holders(tokens, nz, pos, holders_seed)
    for k, (kind, v) in enumerate(tokens):
        if kind != "lit":
            continue
        for n in names:
            if n in v:
                return f"a string literal names {n}"
        quoted = k + 1 < len(tokens) and tokens[k + 1] == ("punct", "'")
        for h in holders:
            if (quoted and re.search(rf"(?<![\w$]){re.escape(h)}(?![\w$])", v)) or v.strip() == h:
                return f"a string literal names holder {h}"
    return None


def _text_const_all_holders(tokens: list[tuple[str, str]], nz: list[int], pos: dict[int, int],
                            seed: set[str]) -> set[str]:
    """seed plus every IDENT assigned a template that interpolates `${holder}` (transitively)."""
    out, todo = set(), list(seed)
    while todo:
        h = todo.pop()
        if h in out:
            continue
        out.add(h)
        for k, (kind, v) in enumerate(tokens):
            if kind == "ident" and v == h and k > 0 and tokens[k - 1] == ("expr_open", "${") \
                    and k + 1 < len(tokens) and tokens[k + 1] == ("expr_close", "}"):
                _, nxt = _text_const_interp(tokens, nz, pos, k, h)
                if nxt:
                    todo.append(nxt)
    return out


def _text_const_use_ctx(tokens: list[tuple[str, str]], nz: list[int], pos: dict[int, int], o: int, close: int,
                        target: int) -> str | None:
    """None when the `${NAME}` interpolation whose expr_open is at <target>, directly inside the template literal
    tokens[o..close], is provably inert text; else the reason it fails closed. Three checks:
    (1) enclosure: the template is a whole statement value (`IDENT = `...`;` not exported; never `return `...`;`,
        whose caller could compare or index the result unseen) with
        no open ( [ (call, `new`, argument, grouping) and no open template or ${ around it;
    (2) HTML context of the interpolation in the template's static text: element text after a closed start/end tag
        and followed by a `<`, or a double/single-quoted value of an allowlisted attribute that closes in the same
        template; never after a raw-text or foreign element, `<!`, or a backslash escape;
    (3) any other interpolation before it must itself sit in element text or a quoted value."""
    if close < 0:
        return "template literal never closes"
    # (1) enclosure
    stack: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{", "tpl_close": "tpl_open", "expr_close": "expr_open"}
    for x in range(o):
        kind, v = tokens[x]
        key = kind if kind in ("tpl_open", "tpl_close", "expr_open", "expr_close") else (v if kind == "punct" else "")
        if key in ("(", "[", "{", "tpl_open", "expr_open"):
            stack.append(key)
        elif key in pairs:
            if not stack or stack[-1] != pairs[key]:
                return "unbalanced brackets before the template"
            stack.pop()
    if any(b != "{" for b in stack):
        return "template sits inside a call, `new`, argument list, array, or another template"

    def nzat(i: int, d: int) -> tuple[str, str]:
        y = pos[i] + d
        return tokens[nz[y]] if 0 <= y < len(nz) else ("", "")

    before = nzat(o, -1)
    if before == ("punct", "="):
        tgt, pre, pre2 = nzat(o, -2), nzat(o, -3), nzat(o, -4)
        if tgt[0] != "ident" or pre in (("punct", "."), ("punct", "?.")):
            return "template is not assigned to a plain identifier"
        if pre[1] in ("const", "let", "var") and pre2 == ("ident", "export"):
            return "template is exported"
    else:
        return f"template opens after {before[1]!r}, not after `IDENT =`"
    if nzat(close, 1) not in (("punct", ";"), ("punct", "}"), ("", "")):
        return f"template is followed by {nzat(close, 1)[1]!r}, not a statement end"
    # (2)+(3) HTML context: direct children of the template, in order
    parts: list[tuple[str, object]] = []
    d, x = 0, o + 1
    while x < close:
        kind, v = tokens[x]
        if kind == "expr_open":
            if d == 0:
                parts.append(("expr", x))
            d += 1
        elif kind == "expr_close":
            d -= 1
        elif kind == "lit" and d == 0:
            parts.append(("text", v))
        x += 1
    st, tag, attr, end_tag, seen_tag, hit = "data", "", "", False, False, None
    for kind, v in parts:
        if kind == "expr":
            if hit is None and v == target:
                if st == "data":
                    if not seen_tag:
                        return "element-text use with no tag before it in the template"
                    hit = "data"
                elif st in ("dq", "sq"):
                    if end_tag or attr not in _TEXT_CONST_SAFE_ATTRS:
                        return f"quoted value of attribute {attr!r} is not on the text allowlist"
                    hit = st
                else:
                    return f"interpolated in HTML state {st!r} (unquoted value, attribute name or tag)"
                continue
            if st not in ("data", "dq", "sq"):
                return f"another interpolation in HTML state {st!r} precedes or encloses the use"
            continue
        if "\\" in v:
            return "backslash escape in the template's static text"
        for c in v:
            if hit == "data" and c == "<":
                return None
            if st == "data":
                if c == "<":
                    st, tag, end_tag = "open", "", False
            elif st == "open":
                if c == "/" and not end_tag and not tag:
                    end_tag = True
                elif c.isalpha():
                    st, tag = "tagname", c.lower()
                else:
                    return "markup the scanner cannot classify (`<!`, `<?`, or a bare `<`)"
            elif st == "tagname":
                if c in " \t\n\r\f":
                    st = "battr"
                elif c == ">":
                    st, seen_tag = "data", True
                elif c == "/":
                    st = "selfclose"
                else:
                    tag += c.lower()
            elif st in ("battr", "aattr"):
                if c in " \t\n\r\f":
                    pass
                elif c == ">":
                    st, seen_tag = "data", True
                elif c == "/":
                    st = "selfclose"
                elif c == "=" and st == "aattr":
                    st = "bval"
                elif c in "\"'<=":
                    return "malformed attribute"
                else:
                    st, attr = "attr", c.lower()
            elif st == "attr":
                if c in " \t\n\r\f":
                    st = "aattr"
                elif c == "=":
                    st = "bval"
                elif c == ">":
                    st, seen_tag = "data", True
                elif c == "/":
                    st = "selfclose"
                elif c in "\"'<":
                    return "malformed attribute name"
                else:
                    attr += c.lower()
            elif st == "bval":
                if c in " \t\n\r\f":
                    pass
                elif c == '"':
                    st = "dq"
                elif c == "'":
                    st = "sq"
                else:
                    st = "uval"
            elif st == "dq" or st == "sq":
                if c == ('"' if st == "dq" else "'"):
                    if hit is not None:
                        return None
                    st = "aval"
            elif st == "aval":
                if c in " \t\n\r\f":
                    st = "battr"
                elif c == ">":
                    st, seen_tag = "data", True
                elif c == "/":
                    st = "selfclose"
                else:
                    return "attribute value not followed by a space or tag end"
            elif st == "uval":
                if c in " \t\n\r\f":
                    st = "battr"
                elif c == ">":
                    st, seen_tag = "data", True
            elif st == "selfclose":
                if c == ">":
                    st, seen_tag = "data", True
                else:
                    return "malformed self-closing tag"
            if (st == "data" and seen_tag and c == ">" and not end_tag and tag in _TEXT_CONST_RAW_ELEMENTS
                    and hit is None):
                return f"use follows a <{tag}> element (raw text or foreign content)"
    if hit is None:
        return "interpolation not found in the template"
    return "use context does not close inside the template"


def _tpl_close_of(tokens: list[tuple[str, str]], o: int) -> int:
    d = 0
    for x in range(o, len(tokens)):
        if tokens[x][0] == "tpl_open":
            d += 1
        elif tokens[x][0] == "tpl_close":
            d -= 1
            if d == 0:
                return x
    return -1


def _tpl_owner_ok(tokens: list[tuple[str, str]], o: int, k: int) -> bool:
    """tpl_open at o directly holds the ${...} that contains token k (k is in one of its own expressions)."""
    close = _tpl_close_of(tokens, o)
    if close < k:
        return False
    d = 0
    for x in range(o + 1, k):
        kind = tokens[x][0]
        if kind == "tpl_open":
            d += 1
        elif kind == "tpl_close":
            d -= 1
    return d == 0


def text_constant_change(repo: Path, b: str, s: str, path: str, names: list[str]) -> dict:
    """Whether base..sha changed the listed JS module <path> ONLY in the plain-text values of its listed top-level
    text constants, each used solely as a `${NAME}` interpolation at both commits. Fail closed on everything else,
    including any ambiguous "/" in the tokenizer."""
    old_src, new_src = _show(repo, b, path), _show(repo, s, path)
    if old_src is None or new_src is None:
        return {"exempt": False, "reason": "absent at base or sha"}
    try:
        old, new = _js_tokens(old_src), _js_tokens(new_src)
    except _TokenizeError as e:
        return {"exempt": False, "reason": f"tokenizer failure: {e}"}
    want = set(names or [])
    if not want:
        return {"exempt": False, "reason": "policy lists no text_constants"}
    d_old, d_new = _text_const_decls(old, want), _text_const_decls(new, want)
    for d in (d_old, d_new):
        if isinstance(d, str):
            return {"exempt": False, "reason": d}
    if len(old) != len(new):
        return {"exempt": False, "reason": f"token count differs ({len(old)} -> {len(new)}): code changed"}
    changed = []
    for k, ((ka, va), (kb, vb)) in enumerate(zip(old, new)):
        if ka == kb and va == vb:
            continue
        if ka != "lit" or kb != "lit" or k not in d_old or d_old.get(k) != d_new.get(k):
            return {"exempt": False, "reason": f"token changed outside a listed text constant: {va!r} -> {vb!r}"}
        if _TEXT_CONST_FORBIDDEN.search(vb):
            return {"exempt": False, "reason": f"{d_new[k]} new value is not plain text"}
        changed.append(d_new[k])
    for commit, toks in ((b, old), (s, new)):
        bad = _text_const_key_sinks(repo, commit, path, toks, want, set(_changed_set(repo, b, s)))
        if bad:
            return {"exempt": False, "reason": bad}
    return {"exempt": True, "changed_constants": changed,
            "evidence": "only listed top-level text constants changed, plain text, used only as ${NAME} in element text "
                        "or a quoted alt/title/aria-label value at both commits; each holder's object key is read only "
                        "as a {{key}} TEMPLATES placeholder by an unchanged renderer"}


def _changed_set(repo: Path, b: str, s: str) -> list[str]:
    try:
        return [p for e in changed_paths(repo, b, s) for p in e["paths"]]
    except ValueError:
        return ["<git diff failed>"]


_JS_ESC = re.compile(r"\\(?:x([0-9a-fA-F]{2})|u\{([0-9a-fA-F]{1,6})\}|u([0-9a-fA-F]{4})|(.))", re.DOTALL)


def _js_unescape(text: str) -> str:
    r"""JS string / identifier escapes decoded (\xHH, \uHHHH, \u{H..}, \c -> c), so an escaped name still matches."""
    def one(m: re.Match) -> str:
        hx = m.group(1) or m.group(2) or m.group(3)
        if hx:
            try:
                return chr(int(hx, 16))
            except ValueError:
                return "\ufffd"
        return m.group(4)
    return _JS_ESC.sub(one, text)


def _text_const_sink_keys(tokens: list[tuple[str, str]], names: set[str]) -> tuple[set[str], set[str], set[int]]:
    """(holders, object keys, key token indexes): every holder of a listed constant, the key each holder is returned
    under (shorthand `h,` -> h; `key: h` -> key) and the token index of each such key. _text_const_holders has
    already proved these are the holders' only object-literal positions."""
    nz = [k for k, tk in enumerate(tokens) if tk[0] != "nl"]
    pos = {k: x for x, k in enumerate(nz)}

    def at(i: int, d: int) -> tuple[str, str]:
        x = pos[i] + d
        return tokens[nz[x]] if 0 <= x < len(nz) else ("", "")

    seed = set()
    for k, (kind, v) in enumerate(tokens):
        if kind == "ident" and v in names and at(k, -1) == ("expr_open", "${") and at(k, 1) == ("expr_close", "}"):
            _, h = _text_const_interp(tokens, nz, pos, k, v)
            if h:
                seed.add(h)
    holders = _text_const_all_holders(tokens, nz, pos, seed)
    keys, at_keys = set(), set()
    for k, (kind, v) in enumerate(tokens):
        if kind != "ident" or v not in holders:
            continue
        p1, p2, p3, n1 = at(k, -1), at(k, -2), at(k, -3), at(k, 1)
        if p1 in (("punct", "{"), ("punct", ",")) and n1 in (("punct", ","), ("punct", "}")):
            keys.add(v)
            at_keys.add(k)
        elif p1 == ("punct", ":") and p2[0] == "ident" and p3 in (("punct", "{"), ("punct", ",")) \
                and n1 in (("punct", ","), ("punct", "}")):
            keys.add(p2[1])
            at_keys.add(nz[pos[k] - 2])
    return holders, keys, at_keys


def _text_const_key_sinks(repo: Path, commit: str, module: str, tokens: list[tuple[str, str]], names: set[str],
                          changed: set[str]) -> str | None:
    """None when each object key a holder is returned under (see _text_const_sink_keys) is read nowhere but as a
    {{key}} placeholder in a string value of site_assets.gen.js TEMPLATES, substituted by a renderer that did not
    change. Every .js/.mjs file under WORKER_SRC at <commit> is scanned, whole words only (class="bcorp" or bcorp-line
    in markup is text, not a read): in the listed module a key may appear only at its key position in the returned
    object literal (or as a holder already vetted by _text_const_holders); elsewhere an identifier or property
    (`.k`, destructuring, a variable), a string equal to the key (`['k']`) or a {{k}} placeholder outside TEMPLATES
    fails closed, as does a module that substitutes {{...}} placeholders and changed base..sha (other than the
    listed module, whose code is token-equal by then)."""
    holders, keys, at_keys = _text_const_sink_keys(tokens, names)
    sa_path = WORKER_SRC + "site_assets.gen.js"
    ph = {k: re.compile(r"\{\{\s*" + re.escape(k) + r"\s*\}\}") for k in keys}
    word = {k: re.compile(rf"(?<![\w$]){re.escape(k)}(?![\w$])") for k in keys}

    def lit_bad(v: str, where: str, allow_placeholder: bool = False) -> str | None:
        d = _js_unescape(v)
        for k in keys:
            if d.strip() == k:
                return f"key {k} named by a string in {where}"
            if not allow_placeholder and ph[k].search(d):
                return f"key {k} {{{{{k}}}}} placeholder outside site_assets TEMPLATES, in {where}"
        return None

    for x, (kind, v) in enumerate(tokens):
        if kind == "ident" and v in keys and v not in holders and x not in at_keys:
            return f"key {v} used in {module} outside the returned object literal"
        if kind == "lit":
            bad = lit_bad(v, module)
            if bad:
                return bad
    try:
        files = _tree_files(repo, commit, WORKER_SRC)
    except ValueError as e:
        return f"key sink scan failed: {e}"
    for f in files:
        if f == module or not f.endswith((".js", ".mjs")):
            continue
        src = _show(repo, commit, f)
        if src is None:
            return f"key sink scan cannot read {f}"
        if f == sa_path:
            data = _parse_data_module(src)
            if data is None:
                return "key sink scan: site_assets.gen.js is not a parseable generated data module"
            bad = _data_key_sink(data, keys, ph)
            if bad:
                return bad
            continue
        flat = _js_unescape(src)
        if f not in changed and "{{" not in flat.replace("\\", "") and not any(w.search(flat) for w in word.values()):
            continue
        if f in changed and "{{" in flat.replace("\\", ""):
            return f"{f} substitutes {{{{...}}}} placeholders and changed: the renderer is not provably plain"
        if not any(w.search(flat) for w in word.values()):
            continue
        try:
            ftoks = _js_tokens(src)
        except _TokenizeError as e:
            return f"key sink scan: {f} names a holder key and does not tokenize ({e})"
        for kind, v in ftoks:
            if kind == "ident" and _js_unescape(v) in keys:
                return f"key {_js_unescape(v)} read in {f}"
            if kind == "lit":
                bad = lit_bad(v, f)
                if bad:
                    return bad
    return None


def _data_key_sink(data: dict, keys: set[str], ph: dict) -> str | None:
    def walk(v, export: str, path: str) -> str | None:
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if k2 in keys:
                    return f"key {k2} is a key in site_assets {path}"
                bad = walk(v2, export, f"{path}.{k2}")
                if bad:
                    return bad
        elif isinstance(v, list):
            for i, v2 in enumerate(v):
                bad = walk(v2, export, f"{path}[{i}]")
                if bad:
                    return bad
        elif isinstance(v, str):
            for k in keys:
                if v.strip() == k:
                    return f"key {k} named by a string in site_assets {path}"
                if export != "TEMPLATES" and ph[k].search(v):
                    return f"key {k} {{{{{k}}}}} placeholder outside site_assets TEMPLATES, in {path}"
        return None

    for name, v in data.items():
        bad = walk(v, name, name)
        if bad:
            return bad
    return None


def compute_impact(
    repo: Path,
    base: str,
    sha: str,
    policy: dict | None = None,
    cases: list[dict] | None = None,
) -> dict:
    """Deterministic change impact of base..sha under the policy. verdict PASS only with no blocking reason."""
    policy = policy or load_policy()
    if cases is None:
        cases = _cases()[0]
    phase = {c["id"]: c.get("phase") for c in cases}
    blocking: list[str] = []
    b, s = _resolve_commit(repo, base), _resolve_commit(repo, sha)
    rep: dict = {"base": b or base, "sha": s or sha, "policy_sha256": hashlib.sha256(
        json.dumps(policy, sort_keys=True).encode()).hexdigest()}
    if not b or not s:
        blocking.append(f"[impact] base {base!r} or sha {sha!r} is not a commit in {repo}")
        return {**rep, "verdict": "FAIL", "blocking": blocking}
    rc, _ = _git(repo, "merge-base", "--is-ancestor", b, s)
    if rc != 0:
        blocking.append(f"[baseline] baseline {b[:12]} is not an ancestor of {s[:12]}")
        return {**rep, "verdict": "FAIL", "blocking": blocking}
    entries = changed_paths(repo, b, s)
    paths = sorted({p for e in entries for p in e["paths"]})
    files: dict[str, list[str]] = {}
    non_runtime, unmapped, migrations = [], [], []
    for p in paths:
        caps = capabilities_for(p, policy)
        if path_matches(p, policy.get("migrations_paths") or []):
            migrations.append(p)
        if caps:
            files[p] = caps
        elif path_matches(p, policy.get("non_runtime") or []):
            non_runtime.append(p)
        else:
            unmapped.append(p)
    seeds = {p for p in paths if p.startswith(WORKER_SRC)}
    # A listed data module changed in content only does not seed its importers; it stays in `files`, so its own
    # capability (and every other changed module's propagation) is unaffected. Anything else fails closed.
    content_only: dict[str, dict] = {}
    for p, spec in sorted((policy.get("content_only_data_modules") or {}).items()):
        if p in seeds:
            content_only[p] = content_only_change(repo, b, s, p, spec)
            if content_only[p]["exempt"]:
                seeds.discard(p)
    for ent in policy.get("text_constant_modules") or []:
        p = ent.get("module") if isinstance(ent, dict) else None
        if p in seeds:
            content_only[p] = text_constant_change(repo, b, s, p, list(ent.get("text_constants") or []))
            if content_only[p]["exempt"]:
                seeds.discard(p)
    propagated: dict[str, str] = {}
    for commit in (b, s):  # importers at both ends: a deleted module's former importers changed behaviour too
        if seeds:
            for imp, origin in _closure(seeds, worker_importers(repo, commit)).items():
                if imp not in seeds:
                    propagated.setdefault(imp, origin)
    prop_caps: dict[str, list[str]] = {}
    for imp in sorted(propagated):
        caps = capabilities_for(imp, policy)
        if caps:
            prop_caps[imp] = caps
        else:
            unmapped.append(imp)
    if unmapped:
        blocking.append(f"[impact] {len(unmapped)} unmapped file(s) (no capability, not non_runtime): {sorted(set(unmapped))}")
    if migrations:
        blocking.append(f"[impact] migration change(s) are never a maintenance release: {migrations}")
    touched = sorted({c for v in list(files.values()) + list(prop_caps.values()) for c in v})
    markers = skip_markers(policy)
    assertion = assertion_re(policy)
    changed_set = set(paths)
    caps_rep: dict[str, dict] = {}
    for name in touched:
        c = policy["capabilities"][name]
        listed = list(c.get("tests") or [])
        # Release line (operator decision pending, 2026-12-18): a listed test absent at BOTH base and sha was never
        # on this release line, so it cannot vouch and is not required; every other listed test must vouch, and a
        # capability left with no vouching test fails. A test deleted by the payload (present at base) still blocks.
        off_line = [t for t in listed if _show(repo, b, t) is None and _show(repo, s, t) is None]
        tests = [t for t in listed if t not in off_line]
        tp = test_problems(repo, s, tests, markers, assertion) if tests or not listed else [
            f"{_OFF_LINE_PREFIX} (listed, absent at base and sha: {off_line})"]
        # A test (or a helper it imports) changed in this change set vouches for nothing: the payload wrote it.
        deps = {d for t in tests for commit in (b, s) for d in test_dependencies(repo, commit, t)}
        caps_rep[name] = {
            "tests_ok": not tp,
            "test_problems": tp,
            "tests_changed": sorted(deps & changed_set),
            "tests_off_release_line": off_line,
            "ci_jobs": sorted(c.get("ci_jobs") or []),
            "cases": sorted(x for x in c.get("cases") or [] if phase.get(x) == "pre_deploy"),
            "deployed_by_promote": bool(c.get("deployed_by_promote")),
            "tooling": bool(c.get("tooling")),
        }
        if tp:
            blocking.append(f"[impact] capability {name}: tests cannot vouch: {tp}")
        if c.get("blocks_in_maintenance"):
            why = c.get("block_reason") or c.get("rationale")
            blocking.append(f"[impact] capability {name} changed: {why}; changed: {sorted(p for p, v in files.items() if name in v)}")
        if not c.get("deployed_by_promote") and not c.get("tooling"):
            why = c.get("block_reason") or "is deployed outside release.py promote"
            blocking.append(f"[impact] capability {name} changed: {why}")
    baseline = sorted((policy.get("baseline_safety_cases") or {}).keys())
    required = sorted(set(baseline) | {x for v in caps_rep.values() for x in v["cases"]})
    return {
        **rep,
        "verdict": "FAIL" if blocking else "PASS",
        "blocking": blocking,
        "changed": entries,
        "files": files,
        "propagated": {
            k: {"via": propagated[k], "capabilities": v}
            for k, v in sorted(prop_caps.items())
        },
        "content_only": content_only,
        "non_runtime": non_runtime,
        "unmapped": sorted(set(unmapped)),
        "migrations": migrations,
        "capabilities": caps_rep,
        "baseline_cases": baseline,
        "required_cases": required,
    }


def fetch_check_runs(sha: str, repo: str, fetch=_gh_api, max_pages: int = 20) -> dict[str, str]:
    """name -> conclusion of the newest check run of each name on <sha>, paginated per_page=100 until a short page.
    Raises RuntimeError on any API failure (the caller fails closed)."""
    if not SHA40.match(sha or "") or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        raise RuntimeError(f"check-runs need a 40-hex sha and owner/name repo, got {sha!r} {repo!r}")
    newest: dict[str, tuple[str, int, str]] = {}
    for page in range(1, max_pages + 1):
        doc = fetch(f"repos/{repo}/commits/{sha}/check-runs?per_page=100&page={page}")
        batch = doc.get("check_runs") if isinstance(doc, dict) else None
        if not isinstance(batch, list):
            raise RuntimeError("check-runs listing has no 'check_runs' array")
        for r in batch:
            if not isinstance(r, dict) or r.get("head_sha", sha) != sha:
                continue
            key = (str(r.get("started_at") or ""), int(r.get("id") or 0))
            name = str(r.get("name"))
            concl = str(r.get("conclusion") or r.get("status") or "none")
            if name not in newest or key > newest[name][:2]:
                newest[name] = (key[0], key[1], concl)
        if len(batch) < 100:
            break
    else:
        raise RuntimeError(f"check-runs listing exceeded {max_pages} pages")
    return {k: v[2] for k, v in sorted(newest.items())}


def smoke_summary(smoke: object) -> dict | None:
    if not isinstance(smoke, dict):
        return None
    return {
        "env": smoke.get("env"), "mode": smoke.get("mode"), "sha": smoke.get("sha"), "status": smoke.get("status"),
        "skipped": list(smoke.get("skipped") or []),
        "checks": [{"name": c.get("name"), "status": c.get("status")} for c in smoke.get("checks") or [] if isinstance(c, dict)],
    }


def _smoke_status(smoke: object, name: str) -> str:
    for c in (smoke or {}).get("checks") or [] if isinstance(smoke, dict) else []:
        if isinstance(c, dict) and c.get("name") == name:
            return str(c.get("status"))
    return "absent"


def staging_smoke_problems(sm: object, sha: str, env: str) -> list[str]:
    if not isinstance(sm, dict):
        return ["no staging smoke in the evidence"]
    out = []
    if sm.get("env") != env:
        out.append(f"staging smoke env {sm.get('env')!r} != {env!r}")
    if sm.get("sha") != sha:
        out.append(f"staging smoke sha {str(sm.get('sha'))[:12]!r} != {sha[:12]!r}")
    if sm.get("mode") != "full":
        out.append(f"staging smoke mode {sm.get('mode')!r} is not full")
    if sm.get("status") != "pass":
        out.append(f"staging smoke status {sm.get('status')!r} is not pass")
    checks = sm.get("checks") if isinstance(sm.get("checks"), list) else []
    if not checks:
        out.append("staging smoke has no checks")
    bad = [f"{c.get('name')}={c.get('status')}" for c in checks if not isinstance(c, dict) or c.get("status") != "pass"]
    if bad or sm.get("skipped"):
        out.append(f"staging smoke not all pass / skips: {bad[:10]} skipped {list(sm.get('skipped') or [])[:10]}")
    return out


# ── trusted CI (operator Option A, 15 Dec) ─────────────────────────────────────────────────────────────────────
# Mandatory suites run from pinned main-branch tooling (tooling_sha) against the exact candidate payload (app_sha):
# deploy/trusted_ci.py overlays ONLY release_impact.json trusted_ci.overlay_allowlist paths, runs greenjobs_ci.yml's
# commands and writes this evidence. It satisfies a required CI job absent from the candidate's check runs, or a
# capability test file absent at the candidate sha, and nothing else; a job present in check runs keeps its own result.
TRUSTED_CI_KIND = "greenjobs_trusted_ci"
_ABSENT_TEST = re.compile(r"^(\S+) absent at [0-9a-f]{12}$")
_OFF_LINE_PREFIX = "capability has no vouching test on this release line"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CLOCK_SKEW_S = 300


def overlay_path_problem(path: object, tpol: dict) -> str | None:
    """Why <path> may not be overlaid from tooling onto the candidate payload (None = allowed)."""
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path or any(
            p in ("", ".", "..") for p in path.split("/")):
        return f"overlay path {path!r} is not a clean repo-relative path"
    if path_matches(path, tpol.get("overlay_denylist") or []):
        return f"overlay path {path} touches an application, schema, migration, Worker config or site file"
    if not path_matches(path, tpol.get("overlay_allowlist") or []):
        return f"overlay path {path} is not an allowlisted test-harness path"
    return None


def undeclared_skips(names: object, skip: int, allowed: list) -> list[str]:
    """The skips of one trusted-CI job that release_impact.json trusted_ci.allowed_skips does not declare. Every skip
    must be named in the job record; a name is allowed only when it equals a declared entry's name exactly, and each
    entry covers one skip. A skip count that differs from the number of names is itself undeclared."""
    names = list(names) if isinstance(names, list) and all(isinstance(x, str) for x in names) else None
    if names is None or len(names) != skip:
        return [f"{skip} skip(s) counted but {0 if names is None else len(names)} named"] if skip or names else []
    left = [str(a.get("name")) for a in allowed if isinstance(a, dict) and str(a.get("reason") or "").strip()]
    out = []
    for x in names:
        if x in left:
            left.remove(x)
        else:
            out.append(x)
    return out


KNOWN_GAP_ENV = "GJ_RELEASE_KNOWN_GAP_EXCEPTION"
KNOWN_GAP_MIN_REASON = 20


def known_gap_exception(doc: object) -> dict | None:
    """The operator's known-gap exception bound into the trusted-CI evidence at merge (workflow input
    known_gap_exception), or None. Only a non-empty reason counts; without one every check is exactly as before."""
    x = doc.get("known_gap_exception") if isinstance(doc, dict) else None
    if not isinstance(x, dict) or not str(x.get("reason") or "").strip():
        return None
    return x


def known_gap_refusals(job: str, r: dict, n: dict, sha: str, exc: dict, tpol: dict,
                       payload_repo: Path | None) -> list[str]:
    """Why a failing job may NOT be excepted ([] = excepted). Every condition must hold: reason >= 20 chars, the
    presentation lane, the job listed in trusted_ci.known_gaps, a clean run apart from failures (no error, at least
    one pass, every skip declared), each failing test named and listed, fail count == named failures (no unnamed
    failure, no crash), and every known_gaps_require_unchanged path byte-identical between the baseline and the
    candidate sha in the payload checkout (unknown baseline or no checkout = refused)."""
    out: list[str] = []
    reason = str(exc.get("reason") or "").strip()
    if len(reason) < KNOWN_GAP_MIN_REASON:
        out.append(f"reason shorter than {KNOWN_GAP_MIN_REASON} characters")
    if exc.get("lane") != "presentation":
        out.append(f"lane {exc.get('lane')!r} is not presentation")
    env_reason = os.environ.get(KNOWN_GAP_ENV)
    if env_reason is not None and env_reason.strip() and env_reason.strip() != reason:
        out.append(f"evidence reason differs from {KNOWN_GAP_ENV}")
    env_lane = os.environ.get("GJ_RELEASE_LANE")
    if env_lane and env_lane != "presentation":
        out.append(f"GJ_RELEASE_LANE {env_lane!r} is not presentation")
    listed = (tpol.get("known_gaps") or {}).get(job)
    if not isinstance(listed, list) or not listed:
        return out + [f"job {job} has no trusted_ci.known_gaps entry"]
    if r.get("error"):
        out.append(f"recorded error: {str(r.get('error'))[:120]}")
    if n["pass"] < 1:
        out.append("no passing test")
    und = undeclared_skips(r.get("skipped"), n["skip"], (tpol.get("allowed_skips") or {}).get(job) or [])
    if und:
        out.append(f"undeclared skip(s): {und}")
    names = r.get("failed_tests")
    if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
        out.append("failing tests are not named in the evidence")
        names = []
    if len(names) != n["fail"]:
        out.append(f"fail {n['fail']} != {len(names)} named failing test(s): an unnamed failure or a crash")
    left = [str(e.get("name")) for e in listed
            if isinstance(e, dict) and e.get("name") and str(e.get("reason") or "").strip()]
    unlisted = []
    for x in names:
        if x in left:
            left.remove(x)
        else:
            unlisted.append(x)
    if unlisted:
        out.append(f"failing test(s) not in known_gaps: {unlisted[:5]}")
    guard = tpol.get("known_gaps_require_unchanged") or []
    base = str(exc.get("baseline_sha") or "")
    if not isinstance(guard, list) or not guard:
        out.append("known_gaps_require_unchanged is empty")
    elif not SHA40.match(base):
        out.append(f"baseline_sha {base[:12]!r} unknown: guarded paths cannot be compared")
    elif payload_repo is None:
        out.append("no payload checkout: guarded paths cannot be compared")
    else:
        for g in guard:
            rb, ob = _git(Path(payload_repo), "rev-parse", f"{base}:{g}")
            rs, osha = _git(Path(payload_repo), "rev-parse", f"{sha}:{g}")
            if rb != 0 or rs != 0:
                out.append(f"guarded path {g} not resolvable at baseline {base[:12]} or candidate {sha[:12]}")
            elif ob.strip() != osha.strip():
                out.append(f"guarded path {g} changed between baseline {base[:12]} and candidate {sha[:12]}")
    return out


def verify_trusted_ci(doc: object, sha: str, tooling_sha: str | None, cases_sha: str, policy: dict, max_age_h: float,
                      now: dt.datetime, tooling_repo: Path | None, payload_repo: Path | None = None,
                      excepted: dict | None = None) -> tuple[dict[str, list[str]], list[str]]:
    """({job: test files} of the trusted-CI jobs whose evidence is bound and clean, problems). A binding problem
    (kind, app_sha, tooling_sha, cases sha, age, overlay) rejects the whole document; a job problem drops that job.
    excepted (a dict the caller passes) receives {job: {"fail", "names", "reason"}} for each job accepted only under
    the operator's known-gap exception (known_gap_refusals); such a job vouches for no test files."""
    tpol = policy.get("trusted_ci") or {}
    if not isinstance(doc, dict) or doc.get("kind") != TRUSTED_CI_KIND or doc.get("schema") != 1:
        return {}, ["evidence unreadable or not a greenjobs_trusted_ci schema 1 document"]
    probs: list[str] = []
    if not SHA40.match(str(tooling_sha or "")):
        probs.append(f"tooling sha {tooling_sha!r} is not a pinned 40-hex commit")
    if doc.get("app_sha") != sha:
        probs.append(f"app_sha {str(doc.get('app_sha'))[:12]!r} != candidate {sha[:12]!r}")
    if doc.get("tooling_sha") != tooling_sha:
        probs.append(f"tooling_sha {str(doc.get('tooling_sha'))[:12]!r} != pinned tooling {str(tooling_sha)[:12]!r}")
    if doc.get("cases_sha256") != cases_sha:
        probs.append(f"cases_sha256 {str(doc.get('cases_sha256'))[:12]!r} != registry {cases_sha[:12]!r}")
    if not str(doc.get("run_id") or "").strip():
        probs.append("run_id missing")
    ts = _parse_ts(doc.get("generated_at"))
    if ts is None:
        probs.append(f"generated_at {doc.get('generated_at')!r} unparseable")
    else:
        age = (now - ts).total_seconds()
        if age < -_CLOCK_SKEW_S or age > max_age_h * 3600:
            probs.append(f"generated_at {doc.get('generated_at')} is {age / 3600:.1f} h old (window 0-{max_age_h:g} h)")
    ov = doc.get("overlay")
    paths: set[str] = set()
    if not isinstance(ov, list) or not ov:
        probs.append("overlay file list missing or empty")
        ov = []
    for o in ov:
        p = o.get("path") if isinstance(o, dict) else None
        why = overlay_path_problem(p, tpol)
        if why:
            probs.append(why)
            continue
        if p in paths:
            probs.append(f"overlay path {p} listed twice")
        paths.add(p)
        h = o.get("sha256")
        if not _SHA256.match(str(h or "")):
            probs.append(f"overlay {p} sha256 {h!r} is not 64-hex")
        elif tooling_repo is None or not SHA40.match(str(tooling_sha or "")):
            probs.append(f"overlay {p} not verifiable: no tooling checkout")
        else:
            rc, body = _git(Path(tooling_repo), "show", f"{tooling_sha}:{p}")
            if rc != 0:
                probs.append(f"overlay {p} absent at tooling {str(tooling_sha)[:12]}")
            elif hashlib.sha256(body).hexdigest() != h:
                probs.append(f"overlay {p} sha256 differs from tooling {str(tooling_sha)[:12]}")
    if probs:
        return {}, probs
    jobs = doc.get("jobs") if isinstance(doc.get("jobs"), dict) else {}
    globs = policy.get("ci_job_test_globs") or {}
    ok: dict[str, list[str]] = {}
    exc_hit: dict[str, dict] = {}
    for j in tpol.get("jobs") or []:
        r = jobs.get(j)
        if not isinstance(r, dict):
            continue  # not run: the job stays absent and the gate's own CI check reports it
        n = {k: r.get(k) for k in ("pass", "fail", "skip", "exit_code")}
        jp: list[str] = []
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in n.values()):
            jp.append(f"counts not integers: {n}")
        elif n["fail"] != 0 or n["exit_code"] != 0 or n["pass"] < 1:
            exc = known_gap_exception(doc) if n["fail"] > 0 else None
            why = known_gap_refusals(j, r, n, sha, exc, tpol, payload_repo) if exc is not None else None
            if why == []:
                exc_hit[j] = {"fail": n["fail"], "names": sorted(r.get("failed_tests") or []),
                              "reason": str(exc.get("reason")).strip()}
            elif why:
                jp.append(f"not clean: pass {n['pass']} fail {n['fail']} skip {n['skip']} exit {n['exit_code']}; "
                          f"known-gap exception refused: {why}")
            else:
                jp.append(f"not clean: pass {n['pass']} fail {n['fail']} skip {n['skip']} exit {n['exit_code']}")
        else:
            und = undeclared_skips(r.get("skipped"), n["skip"], (tpol.get("allowed_skips") or {}).get(j) or [])
            if und:
                jp.append(f"not clean: pass {n['pass']} fail 0 skip {n['skip']} exit 0; undeclared skip(s): {und}")
        cmd = str(r.get("command") or "")
        miss = [x for x in (tpol.get("command_must_contain") or {}).get(j) or [] if x not in cmd]
        if miss:
            jp.append(f"command {cmd!r} lacks {miss}")
        # test_source: "overlay" = main's test files from the tooling overlay (these alone can clear an absent-test
        # blocker); "candidate" = the candidate's own tests under main's command; "checks" = scanner steps, no files
        src = (tpol.get("test_source") or {}).get(j, "overlay")
        files = r.get("test_files")
        if not isinstance(files, list) or (not files and src != "checks"):
            jp.append("test_files missing or empty")
            files = []
        if src == "checks" and files:
            jp.append(f"a checks job lists test files {files[:3]}")
        for t in files:
            if src == "overlay" and t not in paths:
                jp.append(f"test file {t!r} did not run from the tooling overlay")
            elif src == "candidate" and t in paths:
                jp.append(f"test file {t!r} is overlaid but {j} runs the candidate's own tests")
            elif not path_matches(t, (globs.get(j) or {}).get("globs") or []):
                jp.append(f"test file {t} is not a {j} test")
        if src not in ("overlay", "candidate", "checks"):
            jp.append(f"unknown test_source {src!r}")
        if jp:
            probs.append(f"job {j}: {jp}")
            exc_hit.pop(j, None)
        elif j in exc_hit:
            ok[j] = []  # excepted: it vouches for no absent test file
        else:
            ok[j] = sorted(files) if src == "overlay" else []
    if excepted is not None:
        excepted.update(exc_hit)
    return ok, probs


def check_maintenance(
    ev: object,
    sha: str,
    env: str,
    cases: list[dict],
    cases_sha: str,
    artifact: dict | None,
    impact: dict | None,
    ci: dict | None,
    policy: dict,
    max_age_h: float = MAX_AGE_H_DEFAULT,
    now: dt.datetime | None = None,
    baseline: str | None = None,
    run_prefix: str | None = None,
    trusted: object = None,
    tooling_sha: str | None = None,
    tooling_repo: Path | None = None,
    payload_repo: Path | None = None,
) -> dict:
    """The maintenance promote gate. Provenance as strict mode, then baseline, staging smoke, impact, CI, the required
    cases and the production_only protections. Reports every one of the registry's cases."""
    now = now or dt.datetime.now(dt.timezone.utc)
    strict = check_evidence(ev, sha, env, cases, cases_sha, artifact, max_age_h, now)
    # provenance problems of strict mode stay fail-closed; its all-pre_deploy-PASS and unverifiable judgements are
    # replaced below by the required set and the named protections
    probs: list[tuple[str, str]] = []
    for p in strict["problems"]:
        cls = p[1:p.index("]")]
        if cls in ("missing", "stale", "sha", "env", "artifact") or (
            cls == "incomplete" and ("registry" in p.split("]", 1)[1][:40])):
            probs.append((cls, p.split("] ", 1)[1]))
    ev_ok = isinstance(ev, dict) and isinstance(ev.get("cases"), dict)
    e = ev if ev_ok else {}
    rid = str(e.get("run_id") or "")
    if ev_ok and not STAGING_RUN_ID.match(rid):
        probs.append(("provenance", f"evidence run_id {rid!r} is not cd-staging-<run id>-<attempt>"))
    if ev_ok and run_prefix and not rid.startswith(run_prefix):
        probs.append(("provenance", f"evidence run_id {rid!r} is not from staging run {run_prefix!r}"))
    bsha = e.get("baseline_sha")
    if ev_ok and not SHA40.match(str(bsha or "")):
        probs.append(("baseline", f"evidence baseline_sha {bsha!r} is not a 40-hex commit"))
    if ev_ok and baseline is not None and bsha != baseline:
        probs.append(("baseline", f"evidence baseline_sha {str(bsha)[:12]!r} != last-known-good {str(baseline)[:12]!r}"))
    if ev_ok:
        for x in staging_smoke_problems(e.get("staging_smoke"), sha, env):
            probs.append(("smoke", x))
    # trusted CI (Option A): absent evidence changes nothing; supplied evidence must bind or it is a problem
    trusted_jobs: dict[str, list[str]] = {}
    trusted_excepted: dict[str, dict] = {}
    if trusted is not None:
        trusted_jobs, tprobs = verify_trusted_ci(trusted, sha, tooling_sha, cases_sha, policy, strict["max_age_h"], now,
                                                 tooling_repo, payload_repo, trusted_excepted)
        probs += [("ci", f"trusted-ci: {x}") for x in tprobs]
        kge = known_gap_exception(trusted)
        if trusted_excepted and kge is not None and ev_ok and kge.get("baseline_sha") != bsha:
            probs.append(("baseline", f"known-gap exception baseline {str(kge.get('baseline_sha'))[:12]!r} != evidence "
                                      f"baseline_sha {str(bsha)[:12]!r}"))
        if ev_ok and e.get("tooling_sha") is not None and e.get("tooling_sha") != tooling_sha:
            probs.append(("provenance", f"evidence tooling_sha {str(e.get('tooling_sha'))[:12]!r} != pinned tooling "
                                        f"{str(tooling_sha)[:12]!r}"))
    tpol = policy.get("trusted_ci") or {}
    caps = (impact.get("capabilities") or {}) if isinstance(impact, dict) else {}
    trusted_files = {t for v in trusted_jobs.values() for t in v}

    def trusted_absent_ok(name: str) -> bool:
        """Every problem of the capability's tests is an absent file that ran clean from the tooling overlay in one
        of the capability's own CI jobs, and the tooling copy of each passes the same static check compute_impact
        applies to payload tests (no skip marker, at least one assertion)."""
        c = caps.get(name) or {}
        tp = c.get("test_problems") or []
        own = {t for j in c.get("ci_jobs") or [] for t in trusted_jobs.get(j) or []}
        # Release-line rule (18 Dec): listed tests absent at base AND sha are reported as one "no vouching test"
        # problem; they are absent at the candidate sha all the same, so the tooling overlay may vouch for them.
        off = [str(t) for t in c.get("tests_off_release_line") or []]
        names = [m.group(1) if m else None for m in (_ABSENT_TEST.match(str(x)) for x in tp
                                                      if not str(x).startswith(_OFF_LINE_PREFIX))]
        names += off if any(str(x).startswith(_OFF_LINE_PREFIX) for x in tp) else []
        if not tp or not names or not all(n and n in own and n in trusted_files for n in names):
            return False
        static = test_problems(Path(tooling_repo), str(tooling_sha), names, skip_markers(policy),
                               assertion_re(policy))
        if static:
            probs.append(("ci", f"trusted-ci: capability {name} tooling tests cannot vouch: {static}"))
        return not static

    cc_name = tpol.get("ci_config_capability")
    cc_req = set(tpol.get("ci_config_requires") or ["__unset__"])
    waived: list[str] = []
    waived_caps: set[str] = set()
    if not isinstance(impact, dict):
        probs.append(("impact", "impact could not be computed from the payload"))
        impact = {}
    else:
        for x in impact.get("blocking") or []:
            cls = x[1:x.index("]")] if x.startswith("[") else "impact"
            mt = re.match(r"^\[impact\] capability (\S+): tests cannot vouch: ", x)
            if trusted_jobs and mt and trusted_absent_ok(mt.group(1)):
                waived.append(x)
                waived_caps.add(mt.group(1))
                continue
            if trusted_jobs and cc_name and x.startswith(f"[impact] capability {cc_name} changed: ") and cc_req <= set(trusted_jobs):
                waived.append(x)
                continue
            probs.append((cls if cls in MAINT_CLASSES else "impact", x.split("] ", 1)[-1]))
        if impact.get("base") != bsha and ev_ok:
            probs.append(("baseline", f"impact computed from {str(impact.get('base'))[:12]!r}, evidence baseline {str(bsha)[:12]!r}"))
        evi = e.get("impact") if isinstance(e.get("impact"), dict) else None
        canon = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
        if ev_ok and (evi is None or canon(evi) != canon(impact)):
            probs.append(("impact", "evidence impact absent or differs from the impact recomputed from the payload"))
    req_ci = list(policy.get("required_ci_jobs") or [])
    ci_from_trusted: list[str] = []
    if ci is None:
        probs.append(("ci", "check runs of this sha unavailable (GitHub API)"))
        ci = {}
    else:
        # a job ABSENT from the candidate's check runs counts as success only on bound, clean trusted-CI evidence
        ci_from_trusted = sorted(j for j in trusted_jobs if j not in ci)
        ci = {**ci, **{j: "success" for j in ci_from_trusted}}
        bad = {j: ci.get(j, "absent") for j in req_ci if ci.get(j) != "success"}
        if bad:
            probs.append(("ci", f"required CI job(s) not success on {sha[:12]}: {bad}"))
    baseline_cases = set((policy.get("baseline_safety_cases") or {}).keys())
    required = set(impact.get("required_cases") or baseline_cases)
    caps = impact.get("capabilities") or {}

    def cap_vouches(name: str) -> str | None:
        c = caps.get(name) or {}
        if not c.get("tests_ok") and name not in waived_caps:
            return f"{name} tests: {c.get('test_problems')}"
        if c.get("tests_changed", True):  # absent key = evidence from an older gate: fail closed
            return f"{name} tests changed between baseline and sha: {c.get('tests_changed', 'unknown')}"
        miss = {j: ci.get(j, "absent") for j in c.get("ci_jobs") or [] if ci.get(j) != "success"}
        return f"{name} CI not success: {miss}" if miss else None

    reg = {c["id"]: c for c in cases}
    ev_cases = e.get("cases") if ev_ok else {}
    smoke = e.get("staging_smoke")
    prot = policy.get("production_only_protections") or {}
    res: dict[str, dict] = {}
    for c in cases:
        cid = c["id"]
        if c.get("phase") == "production_only":
            if cid in prot:
                plist, fails = [], []
                for pr in prot[cid].get("pre") or []:
                    if "staging_case" in pr:
                        st = judge_case(reg[pr["staging_case"]], ev_cases.get(pr["staging_case"]))[0] if pr["staging_case"] in reg else "UNKNOWN"
                        plist.append(f"staging case {pr['staging_case']}={st}")
                        ok = st == "PASS"
                    elif "staging_smoke" in pr:
                        st = _smoke_status(smoke, pr["staging_smoke"])
                        plist.append(f"staging smoke {pr['staging_smoke']}={st}")
                        ok = st == "pass" and not staging_smoke_problems(smoke, sha, env)
                    else:
                        plist.append(f"unknown protection {pr}")
                        ok = False
                    if not ok:
                        fails.append(plist[-1])
                if not prot[cid].get("pre") or not prot[cid].get("post"):
                    fails.append("protections incomplete (needs pre and post)")
                if fails:
                    probs.append(("protection", f"{cid} protection missing or not PASS: {fails}"))
                res[cid] = {"phase": "production_only", "status": "FAIL" if fails else "PROTECTED_NOT_VERIFIED",
                            "required": True, "protections": plist,
                            "post_deploy_protections": [p.get("production_smoke") for p in prot[cid].get("post") or []]}
            elif c.get("needs") in POST_DEPLOY_RUNNER_NEEDS and not held_status(c):
                res[cid] = {"phase": "production_only", "status": "SCHEDULED_POST_DEPLOY", "required": True}
            else:
                probs.append(("unverifiable", f"{cid}: production_only, no post-deploy runner and no named protection"))
                res[cid] = {"phase": "production_only", "status": "FAIL", "required": True}
            continue
        row_present = cid in (ev_cases or {})
        st, gap = judge_case(c, ev_cases.get(cid)) if row_present else (held_status(c) or "NOT_RUN", None)
        if cid not in required:
            res[cid] = {"phase": "pre_deploy", "status": "trend", "evidence_status": st, "required": False}
            continue
        entry = {"phase": "pre_deploy", "evidence_status": st, "required": True, "baseline": cid in baseline_cases}
        if st == "PASS":
            entry["status"] = "PASS"
        elif st in COVERABLE and cid not in baseline_cases:
            listing = sorted(n for n, v in caps.items() if cid in (v.get("cases") or []))
            why = [w for w in (cap_vouches(n) for n in listing) if w] if listing else ["no touched capability lists it"]
            if why:
                entry["status"] = "FAIL"
                entry["reason"] = f"{st}, not covered: {why}"
                probs.append(("failed", f"{cid} {st} and not COVERED_BY_TEST: {why}"))
            else:
                entry["status"] = "COVERED_BY_TEST"
                entry["covered_by"] = listing
        else:
            entry["status"] = "FAIL"
            entry["reason"] = f"{st}" + (f" missing sites {gap}" if gap else "") + (" (baseline safety case)" if cid in baseline_cases else "")
            cls = "incomplete" if gap else "failed"
            probs.append((cls, f"{cid} required: {entry['reason']}"))
        res[cid] = entry
    counts: dict[str, int] = {}
    trend: dict[str, int] = {}
    for v in res.values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
        if v["status"] == "trend":
            trend[v["evidence_status"]] = trend.get(v["evidence_status"], 0) + 1
    classes = sorted({c for c, _ in probs}, key=MAINT_CLASSES.index)
    return {
        "gate": "staging_evidence_maintenance",
        "verdict": "FAIL" if probs else "PASS",
        "classes": classes,
        "problems": [f"[{c}] {m}" for c, m in probs],
        "sha": sha,
        "env": env,
        "run_id": e.get("run_id"),
        "baseline_sha": bsha,
        "evaluated_at": now.isoformat(timespec="seconds"),
        "max_age_h": strict["max_age_h"],
        "cases_json_sha256": cases_sha,
        "cases_total": len(res),
        "counts": dict(sorted(counts.items())),
        "trend_by_status": dict(sorted(trend.items())),
        "required_cases": sorted(required),
        "impact": {k: impact.get(k) for k in ("base", "sha", "verdict", "blocking", "unmapped", "files", "propagated")}
                  | {"capabilities": sorted(caps)},
        "ci": ci,
        "trusted_ci": None if trusted is None else {
            "tooling_sha": tooling_sha,
            "run_id": trusted.get("run_id") if isinstance(trusted, dict) else None,
            "jobs_accepted": sorted(trusted_jobs),
            "ci_from_trusted": ci_from_trusted,
            "blocking_satisfied": waived,
            **({"jobs_excepted": {j: {**v, "status": f"EXCEPTED ({v['fail']} known gaps: operator: {v['reason']})"}
                                  for j, v in sorted(trusted_excepted.items())}} if trusted_excepted else {}),
        },
        "cases": res,
    }


def run_check_maintenance(
    evidence_path: Path | None,
    sha: str,
    env: str,
    max_age_h: float = MAX_AGE_H_DEFAULT,
    cases_path: Path = CASES,
    evidence_dir: Path = EVIDENCE,
    repo: Path = ROOT,
    gh_repo: str | None = None,
    baseline: str | None = None,
    run_prefix: str | None = None,
    fetch=_gh_api,
    policy_path: Path = POLICY,
    now: dt.datetime | None = None,
    trusted_path: Path | None = None,
    tooling_sha: str | None = None,
    tooling_repo: Path = ROOT,
) -> dict:
    """Read, recompute impact from the payload checkout, fetch CI, evaluate, write the report, return it.
    trusted_path: trusted-CI evidence (deploy/trusted_ci.py); verified against tooling_sha in tooling_repo, the
    gate's own pinned checkout. Unreadable evidence is passed as {} so the gate reports it."""
    cases, cases_sha = _cases(cases_path)
    policy = load_policy(policy_path)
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
    impact = None
    base = (ev or {}).get("baseline_sha") if isinstance(ev, dict) else None
    if base:
        try:
            impact = compute_impact(Path(repo), str(base), sha, policy, cases)
        except (ValueError, OSError) as e:
            print(f"impact: {e}", file=sys.stderr)
    ci = None
    try:
        ci = fetch_check_runs(sha, gh_repo or "", fetch)
    except RuntimeError as e:
        print(f"check-runs: {e}", file=sys.stderr)
    trusted = None
    if trusted_path is not None:
        try:
            trusted = json.loads(Path(trusted_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            trusted = {}
    rep = check_maintenance(ev, sha, env, cases, cases_sha, art, impact, ci, policy, max_age_h, now, baseline, run_prefix,
                            trusted, tooling_sha, tooling_repo, payload_repo=Path(repo))
    d = Path(evidence_dir)
    d.mkdir(parents=True, exist_ok=True)
    tag = sha[:12] if SHA40.match(sha or "") else "nosha"
    (d / f"staging_evidence_maintenance_gate_{tag}.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    return rep


def post_deploy_maintenance(matrix: object, smoke: object, cases: list[dict], cases_sha: str, sha: str | None,
                            policy: dict) -> dict:
    """Maintenance post-deploy: production_only cases with a post-deploy runner (J6-SMOKE-001) must PASS on live; a
    protected case is PROTECTED_NOT_VERIFIED when every named production smoke check is present and pass, else FAIL.
    A protected case is never PASS. Any FAIL -> the workflow rolls back."""
    prot = policy.get("production_only_protections") or {}
    probs: list[str] = []
    m = matrix if isinstance(matrix, dict) else {}
    meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
    scheduled = [c for c in cases if c.get("phase") == "production_only" and c["id"] not in prot]
    if scheduled and not m:
        probs.append("[missing] no post-deploy matrix results")
    if m and meta.get("env") != "live":
        probs.append(f"[env] post-deploy matrix env {meta.get('env')!r} != 'live'")
    if m and meta.get("cases_sha256") != cases_sha:
        probs.append("[incomplete] post-deploy matrix ran a different registry")
    sm = smoke if isinstance(smoke, dict) else None
    if sm is None:
        probs.append("[missing] no production smoke.json")
    else:
        if sm.get("env") != "production":
            probs.append(f"[env] smoke env {sm.get('env')!r} != 'production'")
        if sha and sm.get("sha") != sha:
            probs.append(f"[sha] smoke sha {str(sm.get('sha'))[:12]!r} != {sha[:12]!r}")
    rows: dict[str, list[str]] = {}
    for r in m.get("rows") or []:
        rows.setdefault(str(r.get("case_id")), []).append(str(r.get("status")))
    res = {}
    for c in cases:
        if c.get("phase") != "production_only":
            continue
        cid = c["id"]
        if cid in prot:
            names = [p.get("production_smoke") for p in prot[cid].get("post") or []]
            got = {n: (_smoke_status(sm, n) if sm else "absent") for n in names}
            bad = {n: s for n, s in got.items() if s != "pass"}
            ok = bool(names) and not bad and sm is not None and not any(p.startswith(("[env] smoke", "[sha] smoke")) for p in probs)
            res[cid] = "PROTECTED_NOT_VERIFIED" if ok else "FAIL"
            if not ok:
                probs.append(f"[protection] {cid}: post-deploy protection missing or not pass: {bad or 'smoke invalid'}")
            continue
        st = held_status(c) or _row_status(rows.get(cid, []))
        res[cid] = st
        if st != "PASS":
            probs.append(f"[failed] {cid}: {st}")
    return {"gate": "post_deploy_production_only", "mode": "maintenance", "verdict": "FAIL" if probs else "PASS",
            "sha": sha, "results": res, "problems": probs}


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
    b.add_argument("--baseline", default=None, help="maintenance: last-known-good sha the change set is measured from")
    b.add_argument("--smoke", type=Path, default=None, help="maintenance: this run's staging smoke.json")
    b.add_argument("--tooling-sha", default=None, help="the pinned main-branch tooling sha this run used")
    c = sub.add_parser("check-evidence")
    c.add_argument("--evidence", type=Path, default=None)
    c.add_argument("--sha", required=True)
    c.add_argument("--env", required=True)
    c.add_argument("--max-age-h", type=float, default=MAX_AGE_H_DEFAULT)
    c.add_argument("--evidence-dir", type=Path, default=EVIDENCE)
    c.add_argument("--payload-dir", type=Path, default=ROOT, help="checkout of the release sha (artifact identity source)")
    c.add_argument("--mode", choices=("strict", "maintenance"), default="strict")
    c.add_argument("--baseline", default=None, help="maintenance: last-known-good sha the evidence must be measured from")
    c.add_argument("--repo", default=None, help="maintenance: owner/name for the CI check-runs of --sha")
    c.add_argument("--run-prefix", default=None, help="maintenance: evidence run_id must start with this")
    c.add_argument("--trusted-ci", type=Path, default=None, help="maintenance: trusted-CI evidence (trusted_ci.py)")
    c.add_argument("--tooling-sha", default=None, help="maintenance: pinned tooling sha the trusted CI must match")
    g = sub.add_parser("impact")
    g.add_argument("--base", required=True)
    g.add_argument("--sha", required=True)
    g.add_argument("--payload-dir", type=Path, default=ROOT, help="git checkout holding both commits")
    f = sub.add_parser("find-staging-run")
    f.add_argument("--sha", required=True)
    f.add_argument("--artifact", choices=STAGING_ARTIFACTS, required=True)
    f.add_argument("--repo", required=True)
    p = sub.add_parser("post-deploy")
    p.add_argument("--matrix", type=Path, required=True)
    p.add_argument("--sha", default=None)
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--mode", choices=("strict", "maintenance"), default="strict")
    p.add_argument("--smoke", type=Path, default=None, help="maintenance: production smoke.json of this deploy")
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
    if a.cmd == "impact":
        try:
            imp = compute_impact(a.payload_dir, a.base, a.sha, None, cases)
        except (OSError, ValueError) as e:
            print(f"impact: {e}", file=sys.stderr)
            return 2
        print(json.dumps(imp, indent=1, sort_keys=True))
        return 0 if imp["verdict"] == "PASS" else 1
    if a.cmd == "build-evidence":
        try:
            ms = [json.loads(Path(x).read_text(encoding="utf-8")) for x in a.matrix]
            extra: dict = {}
            if a.baseline is not None:
                extra["baseline_sha"] = _resolve_commit(a.payload_dir, a.baseline) or a.baseline
                try:
                    extra["impact"] = compute_impact(a.payload_dir, a.baseline, a.sha, None, cases)
                except (OSError, ValueError) as e:
                    extra["impact"] = {"verdict": "FAIL", "error": str(e)}
            if a.tooling_sha is not None:
                extra["tooling_sha"] = a.tooling_sha
            if a.smoke is not None:
                try:
                    extra["staging_smoke"] = smoke_summary(json.loads(a.smoke.read_text(encoding="utf-8"))) or {}
                except (OSError, ValueError):
                    extra["staging_smoke"] = {}  # unreadable smoke: recorded empty, the maintenance gate rejects it
            doc = build_evidence(ms, a.sha, a.env, a.run_id, cases, cases_sha, artifact_identity(a.payload_dir), **extra)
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
    if a.cmd == "check-evidence" and a.mode == "maintenance":
        rep = run_check_maintenance(a.evidence, a.sha, a.env, a.max_age_h, evidence_dir=a.evidence_dir,
                                    repo=a.payload_dir, gh_repo=a.repo, baseline=a.baseline, run_prefix=a.run_prefix,
                                    trusted_path=a.trusted_ci, tooling_sha=a.tooling_sha)
        print(f"staging evidence maintenance gate {rep['verdict']} {rep['classes']}: {rep['cases_total']} cases "
              f"{rep['counts']} trend {rep['trend_by_status']}")
        for j, v in sorted(((rep.get("trusted_ci") or {}).get("jobs_excepted") or {}).items()):
            print(f"  trusted-ci {j}: {v['status']}; fail {v['fail']}; excepted {v['names']}")
        for x in rep["problems"]:
            print(f"  - {x}", file=sys.stderr)
        return 0 if rep["verdict"] == "PASS" else 1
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
    if a.mode == "maintenance":
        try:
            sm = json.loads(a.smoke.read_text(encoding="utf-8")) if a.smoke else None
        except (OSError, ValueError):
            sm = None
        try:
            pol = load_policy()
        except (OSError, ValueError) as e:
            print(f"release_impact.json unreadable: {e}", file=sys.stderr)
            return 2
        rep = post_deploy_maintenance(m, sm, cases, cases_sha, a.sha, pol)
    else:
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
    if argv and argv[0] in ("build-evidence", "check-evidence", "post-deploy", "phase-ids", "find-staging-run", "impact"):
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
