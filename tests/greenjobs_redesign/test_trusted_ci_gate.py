"""Trusted CI (operator Option A, 15 Dec): mandatory suites run from pinned main-branch tooling against the exact
candidate payload; the maintenance gate accepts that evidence ONLY for a required CI job absent from the candidate's
check runs, or a capability test file absent at the candidate sha, and only when bound to the same app_sha,
tooling_sha and cases.json sha256, fresh, with fail 0 and skip 0. Everything else stays as strict as before.
Offline: temporary git repos stand in for the payload and the tooling checkout; no network, no Cloudflare, no GitHub.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_maintenance_gate as tm  # noqa: E402
from test_maintenance_gate import (
    NOW,
    REAL_POLICY,
    REPO,
    W,
    _commit,
    _evidence,
    _git,
    _run,
    _write,
)  # noqa: E402

gate = tm.gate
sys.path.insert(0, str(tm.CODE / "deploy"))
import trusted_ci  # noqa: E402

G = gate._G
WT = G + "platform_worker/test/"
VTEST = WT + "w.test.mjs"
SEC = "tests/greenjobs_redesign/security/security_routes.test.mjs"
JRN = "tests/greenjobs_redesign/journeys/journey_01.test.mjs"
TPOL = REAL_POLICY["trusted_ci"]
BODY = "import { it, expect } from 'vitest';\nit('w', () => { expect(1).toBe(1); });\n"


# ── fixtures ─────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture()
def world(tmp_path: Path):
    """payload repo (base -> sha changes cap_w code; its test file is absent at sha) + tooling repo holding the test."""
    r = tmp_path / "payload"
    r.mkdir()
    _git(r, "init", "-q")
    _write(r, W + "w.js", "export const w = 1;\n")
    _write(r, "docs/readme.md", "x\n")
    base = _commit(r, "base")
    _write(r, W + "w.js", "export const w = 2;\n")
    sha = _commit(r, "change w")
    t = tmp_path / "tooling"
    t.mkdir()
    _git(t, "init", "-q")
    _write(t, VTEST, BODY)
    _write(
        t,
        SEC,
        "import test from 'node:test';\nimport assert from 'node:assert';\ntest('s', () => assert.ok(1));\n",
    )
    _write(t, JRN, "import test from 'node:test';\nimport assert from 'node:assert';\ntest('j', () => assert.ok(1));\n")
    _write(
        t, G + "platform_worker/package.json", '{"scripts": {"test": "vitest run"}}\n'
    )
    _write(t, W + "w.js", "export const w = 'tooling app code';\n")  # never overlaid
    _write(
        t,
        "deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0099_x.sql",
        "select 1;\n",
    )
    tsha = _commit(t, "tooling")
    pol = {
        "skip_markers_regex": REAL_POLICY["skip_markers_regex"],
        "assertion_regex": REAL_POLICY["assertion_regex"],
        "required_ci_jobs": ["tests", "worker-vitest"],
        "ci_job_test_globs": copy.deepcopy(REAL_POLICY["ci_job_test_globs"]),
        "migrations_paths": ["migrations/**"],
        "non_runtime": ["docs/**", "tests/**"],
        "baseline_safety_cases": {c: "fixture" for c in tm.BASELINE_CASES},
        "production_only_protections": copy.deepcopy(
            REAL_POLICY["production_only_protections"]
        ),
        "trusted_ci": copy.deepcopy(TPOL),
        "capabilities": {
            "cap_w": {
                "paths": [W + "w.js"],
                "cases": ["J3-SEARCH-001"],
                "tests": [VTEST],
                "ci_jobs": ["worker-vitest"],
                "deployed_by_promote": True,
                "tooling": False,
            },
        },
    }
    imp = gate.compute_impact(r, base, sha, pol, tm._cases()[0])
    return {
        "r": r,
        "base": base,
        "sha": sha,
        "t": t,
        "tsha": tsha,
        "pol": pol,
        "imp": imp,
    }


CMD_EXTRA = {
    "sast": "release.py scan-secrets F; python workspace_sast.py --files F; node --check F; release.py check-config",
    "python-pytest": "python -m pytest tests/greenjobs_redesign/smoke -q && python -m pytest -q "
    "tests/greenjobs_redesign/test_dpa_guards.py tests/greenjobs_redesign/test_strategies_cv_fetch.py "
    "tests/greenjobs_redesign/test_repo_member_data.py",
    "tests": "bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh && node --no-warnings --test "
    "tests/greenjobs_redesign/platform/uptime_cron.test.mjs",
}
CAND = {  # candidate-sourced test files (never in the overlay)
    "sast": [],
    "python-pytest": ["tests/greenjobs_redesign/smoke/test_release.py"],
    "tests": ["tests/greenjobs_redesign/test_build.py"],
}


def _sha256_at(repo: Path, sha: str, path: str) -> str:
    rc, body = gate._git(repo, "show", f"{sha}:{path}")
    assert rc == 0, path
    return hashlib.sha256(body).hexdigest()


def _trusted(
    app_sha: str, tsha: str, trepo: Path, jobs: dict[str, list[str]], /, **over
) -> dict:
    files = sorted(
        {f for j, v in jobs.items() if j not in CAND for f in v}
        | set(over.pop("extra_overlay", []))
    )
    doc = {
        "kind": gate.TRUSTED_CI_KIND,
        "schema": 1,
        "app_sha": app_sha,
        "tooling_sha": tsha,
        "cases_sha256": tm._cases()[1],
        "run_id": "cd-staging-555-1",
        "generated_at": (NOW - dt.timedelta(hours=2)).isoformat(),
        "overlay": [{"path": f, "sha256": _sha256_at(trepo, tsha, f)} for f in files],
        "jobs": {
            j: {
                "command": {
                    "worker-vitest": "npm test -- --reporter=json",
                    "journeys": "node --test --test-concurrency=1 tests/greenjobs_redesign/journeys/journey_*.test.mjs",
                    "security-tenant-isolation": "node --test --test-concurrency=1 "
                    "tests/greenjobs_redesign/security/security_routes*.test.mjs",
                    **CMD_EXTRA,
                }[j],
                "pass": 7,
                "fail": 0,
                "skip": 0,
                "exit_code": 0,
                "test_files": v,
            }
            for j, v in jobs.items()
        },
    }
    doc.update(over)
    return doc


def _go(w, trusted, ci=None, **kw):
    ev = _evidence(w["sha"], w["base"], w["imp"])
    kw.setdefault("tooling_sha", w["tsha"])
    kw.setdefault("tooling_repo", w["t"])
    return _run(
        ev,
        w["sha"],
        w["imp"],
        w["pol"],
        ci=ci or {"tests": "success"},
        trusted=trusted,
        **kw,
    )


def _good(w, **over):
    return _trusted(w["sha"], w["tsha"], w["t"], {"worker-vitest": [VTEST]}, **over)


def _absent_blocker(rep) -> bool:
    return any("cap_w: tests cannot vouch" in p for p in rep["problems"])


def _ci_absent(rep) -> bool:
    return any("worker-vitest" in p and "not success" in p for p in rep["problems"])


# ── baseline behaviour of the fixture ───────────────────────────────────────────────────────────────────────────


def test_fixture_blocks_without_trusted_ci(world):
    rep = _go(world, None)
    assert rep["verdict"] == "FAIL" and _absent_blocker(rep) and _ci_absent(rep)
    assert rep["trusted_ci"] is None


def test_valid_trusted_ci_clears_absent_test_and_absent_ci_job(world):
    rep = _go(world, _good(world))
    assert not _absent_blocker(rep) and not _ci_absent(rep), rep["problems"]
    assert rep["verdict"] == "PASS", rep["problems"]
    assert rep["trusted_ci"]["ci_from_trusted"] == ["worker-vitest"]
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "PASS"
    assert rep["ci"]["tests"] == "success"


# ── D2 negatives: every one must FAIL ────────────────────────────────────────────────────────────────────────────


def _job(w, **kv):
    d = _good(w)
    d["jobs"]["worker-vitest"].update(kv)
    return d


@pytest.mark.parametrize(
    "name,mk,needle",
    [
        ("fail>0 (P2-17)", lambda w: _job(w, fail=1), "not clean"),
        ("skip>0", lambda w: _job(w, skip=1), "not clean"),
        ("exit!=0", lambda w: _job(w, exit_code=1), "not clean"),
        ("zero passes", lambda w: _job(w, **{"pass": 0}), "not clean"),
        ("app_sha mismatch", lambda w: _good(w, app_sha=w["base"]), "app_sha"),
        (
            "tooling_sha mismatch",
            lambda w: _good(w, tooling_sha="0" * 40),
            "tooling_sha",
        ),
        (
            "cases_sha256 mismatch",
            lambda w: _good(w, cases_sha256="0" * 64),
            "cases_sha256",
        ),
        (
            "stale",
            lambda w: _good(w, generated_at=(NOW - dt.timedelta(hours=25)).isoformat()),
            "h old",
        ),
        (
            "future",
            lambda w: _good(w, generated_at=(NOW + dt.timedelta(hours=1)).isoformat()),
            "h old",
        ),
        (
            "wrong kind",
            lambda w: _good(w, kind="greenjobs_staging_evidence"),
            "not a greenjobs_trusted_ci",
        ),
        ("unreadable", lambda w: {}, "not a greenjobs_trusted_ci"),
        (
            "overlay sha256 differs",
            lambda w: _good(w, overlay=[{"path": VTEST, "sha256": "1" * 64}]),
            "differs",
        ),
        (
            "overlay touches app src",
            lambda w: _good(w, extra_overlay=[W + "w.js"]),
            "application",
        ),
        (
            "overlay touches migration",
            lambda w: _good(
                w,
                extra_overlay=[
                    "deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0099_x.sql"
                ],
            ),
            "application",
        ),
        (
            "test file not from overlay",
            lambda w: _job(w, test_files=[VTEST, WT + "other.test.mjs"]),
            "did not run from",
        ),
        (
            "test file of another job",
            lambda w: _trusted(w["sha"], w["tsha"], w["t"], {"worker-vitest": [SEC]}),
            "is not a worker-vitest test",
        ),
        (
            "command not main's",
            lambda w: _job(w, command="npx vitest run --passWithNoTests"),
            "lacks",
        ),
    ],
)
def test_trusted_ci_negative_fails(world, name, mk, needle):
    rep = _go(world, mk(world))
    assert rep["verdict"] == "FAIL", name
    assert _absent_blocker(rep) and _ci_absent(rep), (name, rep["problems"])
    assert any(
        p.startswith("[ci] trusted-ci:") and needle in p for p in rep["problems"]
    ), (name, rep["problems"])


def test_missing_trusted_evidence_fails(world):
    rep = _go(world, None)
    assert rep["verdict"] == "FAIL" and _absent_blocker(rep) and _ci_absent(rep)


def test_unpinned_or_unverifiable_tooling_fails(world):
    for kw in ({"tooling_sha": None}, {"tooling_repo": None}):
        rep = _go(world, _good(world), **kw)
        assert rep["verdict"] == "FAIL" and _absent_blocker(rep) and _ci_absent(rep), kw


def test_skip_marker_in_tooling_test_fails(world):
    t = world["t"]
    _write(t, VTEST, BODY.replace("it('w'", "it.skip('w'"))
    tsha = _commit(t, "skip")
    w = {**world, "tsha": tsha}
    rep = _go(w, _trusted(w["sha"], tsha, t, {"worker-vitest": [VTEST]}))
    assert rep["verdict"] == "FAIL" and _absent_blocker(rep)
    assert any("skip marker" in p for p in rep["problems"])


def test_failed_check_run_is_never_overridden(world):
    rep = _go(world, _good(world), ci={"tests": "success", "worker-vitest": "failure"})
    assert rep["verdict"] == "FAIL"
    assert any("'worker-vitest': 'failure'" in p for p in rep["problems"])
    assert rep["trusted_ci"]["ci_from_trusted"] == []


def test_only_absent_problems_are_satisfied(world):
    """A capability whose test has another problem (skip marker in the payload copy, test changed) stays blocked."""
    w = world
    imp = copy.deepcopy(w["imp"])
    imp["capabilities"]["cap_w"]["test_problems"].append(
        f"{VTEST}:1 skip marker 'it.skip('"
    )
    ev = _evidence(w["sha"], w["base"], imp)
    rep = _run(
        ev,
        w["sha"],
        imp,
        w["pol"],
        ci={"tests": "success"},
        trusted=_good(w),
        tooling_sha=w["tsha"],
        tooling_repo=w["t"],
    )
    assert rep["verdict"] == "FAIL" and _absent_blocker(rep)


@pytest.mark.parametrize(
    "cls",
    ["migration", "unmapped", "artifact", "baseline", "lkg", "smoke", "staging_sha"],
)
def test_other_gates_unchanged_with_valid_trusted_ci(world, cls):
    """Migration in the diff, an unmapped runtime change, asset drift, a missing or non-LKG baseline and a failed
    smoke all still FAIL when trusted-CI evidence is valid."""
    w = world
    r, pol = w["r"], w["pol"]
    sha, imp = w["sha"], w["imp"]
    kw = {}
    ev = None
    if cls in ("migration", "unmapped"):
        _write(
            r, "migrations/0001.sql" if cls == "migration" else W + "nomap.js", "x\n"
        )
        sha = _commit(r, cls)
        imp = gate.compute_impact(r, w["base"], sha, pol, tm._cases()[0])
    ev = _evidence(sha, w["base"], imp)
    if cls == "artifact":
        kw["artifact"] = {"identity": "e" * 64}
    elif cls == "baseline":
        ev.pop("baseline_sha")
    elif cls == "lkg":
        kw["baseline"] = "a" * 40
    elif cls == "smoke":
        ev["staging_smoke"] = gate.smoke_summary(tm._smoke(sha, status="fail"))
    elif cls == "staging_sha":
        ev["app_sha"] = w["base"]
    rep = _run(
        ev,
        sha,
        imp,
        pol,
        ci={"tests": "success"},
        trusted=_trusted(sha, w["tsha"], w["t"], {"worker-vitest": [VTEST]}),
        tooling_sha=w["tsha"],
        tooling_repo=w["t"],
        **kw,
    )
    assert rep["verdict"] == "FAIL", (cls, rep["problems"])
    want = {
        "migration": "migration",
        "unmapped": "unmapped",
        "artifact": "[artifact]",
        "baseline": "[baseline]",
        "lkg": "last-known-good",
        "smoke": "[smoke]",
        "staging_sha": "[sha]",
    }[cls]
    assert any(want in p for p in rep["problems"]), (cls, rep["problems"])


def test_staging_evidence_tooling_sha_must_match(world):
    w = world
    ev = _evidence(w["sha"], w["base"], w["imp"])
    ev["tooling_sha"] = "b" * 40
    rep = _run(
        ev,
        w["sha"],
        w["imp"],
        w["pol"],
        ci={"tests": "success"},
        trusted=_good(w),
        tooling_sha=w["tsha"],
        tooling_repo=w["t"],
    )
    assert rep["verdict"] == "FAIL" and any(
        "[provenance] evidence tooling_sha" in p for p in rep["problems"]
    )


def _cc_run(w, trusted):
    imp = copy.deepcopy(w["imp"])
    line = "[impact] capability ci_config changed: changes how the mandatory tests or CI run; changed: ['x']"
    imp["blocking"] = imp["blocking"] + [line]
    ev = _evidence(w["sha"], w["base"], imp)
    return _run(ev, w["sha"], imp, w["pol"], ci={"tests": "success"}, trusted=trusted,
                tooling_sha=w["tsha"], tooling_repo=w["t"])


def _cc_blocks(rep) -> bool:
    return any("capability ci_config changed" in p for p in rep["problems"])


def _all6(w, **over):
    jobs = {"worker-vitest": [VTEST], "security-tenant-isolation": [SEC], "journeys": [JRN], **CAND}
    return _trusted(w["sha"], w["tsha"], w["t"], jobs, **over)


def test_ci_config_stays_blocking_unless_all_required_jobs_are_trusted(world):
    assert _cc_blocks(_cc_run(world, _good(world)))


def test_ci_config_clears_when_all_six_required_jobs_are_trusted_and_clean(world):
    rep = _cc_run(world, _all6(world))
    assert not _cc_blocks(rep), rep["problems"]
    assert rep["verdict"] == "PASS", rep["problems"]
    assert sorted(rep["trusted_ci"]["jobs_accepted"]) == sorted(TPOL["ci_config_requires"])


@pytest.mark.parametrize("job", TPOL["ci_config_requires"])
@pytest.mark.parametrize("how", ["missing", "failed", "skipped", "exit"])
def test_ci_config_blocks_when_any_required_job_is_missing_or_not_clean(world, job, how):
    d = _all6(world)
    if how == "missing":
        del d["jobs"][job]
    else:
        d["jobs"][job].update({"failed": {"fail": 1}, "skipped": {"skip": 1}, "exit": {"exit_code": 1}}[how])
    rep = _cc_run(world, d)
    assert _cc_blocks(rep) and rep["verdict"] == "FAIL"


@pytest.mark.parametrize(
    "job,files,needle",
    [
        ("python-pytest", ["tests/greenjobs_redesign/test_build.py"], "not a python-pytest test"),
        ("python-pytest", [VTEST], "is overlaid but python-pytest runs the candidate"),
        ("tests", [JRN], "is overlaid but tests runs the candidate"),
        ("python-pytest", [], "test_files missing or empty"),
        ("sast", ["tests/greenjobs_redesign/test_build.py"], "a checks job lists test files"),
    ],
)
def test_candidate_and_checks_jobs_are_bound_to_their_source(world, job, files, needle):
    d = _all6(world)
    d["jobs"][job]["test_files"] = files
    rep = _cc_run(world, d)
    assert _cc_blocks(rep) and any(needle in p for p in rep["problems"]), rep["problems"]


def test_candidate_job_files_never_clear_an_absent_test_blocker(world):
    """python-pytest / tests run the candidate's own files: only overlay jobs can vouch for an absent test."""
    w = world
    pol = copy.deepcopy(w["pol"])
    pol["capabilities"]["cap_w"]["ci_jobs"] = ["python-pytest"]
    imp = gate.compute_impact(w["r"], w["base"], w["sha"], pol, tm._cases()[0])
    assert any("cap_w: tests cannot vouch" in b for b in imp["blocking"])
    d = _all6(w)
    rep = _run(_evidence(w["sha"], w["base"], imp), w["sha"], imp, pol, ci={"tests": "success"}, trusted=d,
               tooling_sha=w["tsha"], tooling_repo=w["t"])
    assert rep["verdict"] == "FAIL" and any("cap_w: tests cannot vouch" in p for p in rep["problems"])


def test_record_parsers_junit_log_steps(tmp_path):
    x = tmp_path / "r.xml"
    x.write_text('<testsuites><testsuite tests="5" failures="1" errors="1" skipped="1"/></testsuites>')
    assert trusted_ci.parse_junit([x]) == {"pass": 2, "fail": 2, "skip": 1}
    log = ("== 2/6\n====== 12 passed, 1 skipped in 3.2s ======\n# tests 4\n# pass 4\n# fail 0\n# skipped 0\n"
           "25 passed, 0 failed\n\u2139 tests 4\n\u2139 pass 3\n\u2139 fail 0\n\u2139 todo 1\n")
    assert trusted_ci.parse_log(log) == {"pass": 44, "fail": 0, "skip": 2}
    with pytest.raises(ValueError):
        trusted_ci.parse_log("nothing here\n")
    assert trusted_ci.parse_steps(["scan=0", "sast=0", "cfg=2"]) == {"pass": 2, "fail": 1, "skip": 0}
    r = trusted_ci.record("tests", "c", 0, tmp_path, log=tmp_path / "missing.log")
    assert r["fail"] == 1 and r["pass"] == 0 and "error" in r


# ── overlay helper ───────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        W + "index.js",
        G + "platform_worker/wrangler.toml",
        "deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql",
        "deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0001.sql",
        "deliverables/greenjobs_redesign_2026-09-22/src/index.html",
        G + "build_site.py",
        "../" + VTEST,
        "/" + VTEST,
        WT + "../src/x.js",
    ],
)
def test_overlay_refuses_application_paths(path):
    assert gate.overlay_path_problem(path, TPOL)


def test_overlay_allows_only_the_harness():
    for p in (
        VTEST,
        G + "platform_worker/package.json",
        G + "platform_worker/vitest.config.mjs",
        SEC,
        "tests/greenjobs_redesign/journeys/journey_01_x.test.mjs",
        "tests/greenjobs_redesign/journeys/_helpers/harness.mjs",
    ):
        assert gate.overlay_path_problem(p, TPOL) is None, p


def test_overlay_copies_harness_only_and_prunes(world, tmp_path):
    w = world
    p = w["r"]
    _write(p, WT + "stale.test.mjs", "candidate-only\n")
    _commit(p, "candidate test")
    man = trusted_ci.overlay(w["t"], p, w["tsha"], REAL_POLICY)
    paths = [o["path"] for o in man["overlay"]]
    assert (
        VTEST in paths and SEC in paths and G + "platform_worker/package.json" in paths
    )
    assert W + "w.js" not in paths and not any("migrations" in x for x in paths)
    assert (
        p / W / "w.js"
    ).read_text() == "export const w = 2;\n"  # candidate app code untouched
    assert (
        man["pruned"] == [WT + "stale.test.mjs"]
        and not (p / WT / "stale.test.mjs").exists()
    )
    assert (p / VTEST).read_text() == BODY


def test_overlay_refuses_policy_that_allowlists_app_code(world):
    pol = copy.deepcopy(REAL_POLICY)
    pol["trusted_ci"]["overlay_allowlist"].append(W + "*")
    with pytest.raises(ValueError, match="refused"):
        trusted_ci.overlay(world["t"], world["r"], world["tsha"], pol)
    assert (world["r"] / W / "w.js").read_text() == "export const w = 2;\n"


def test_overlay_refuses_wrong_tooling_head(world):
    with pytest.raises(ValueError, match="pinned tooling sha"):
        trusted_ci.overlay(world["t"], world["r"], "0" * 40, REAL_POLICY)


def test_record_and_merge(world, tmp_path):
    tap = tmp_path / "s.tap"
    tap.write_text(
        "TAP version 13\nok 1 - a\n# tests 4\n# pass 2\n# fail 0\n# cancelled 1\n# skipped 1\n# todo 0\n"
    )
    rec = trusted_ci.record(
        "security-tenant-isolation", "cmd", 0, world["r"], tap=tap, files=[SEC]
    )
    assert (rec["pass"], rec["fail"], rec["skip"], rec["test_files"]) == (
        2,
        1,
        1,
        [SEC],
    )
    vj = tmp_path / "v.json"
    vj.write_text(
        json.dumps(
            {
                "numTotalTests": 5,
                "success": True,
                "numPassedTests": 5,
                "numFailedTests": 0,
                "numPendingTests": 0,
                "numTodoTests": 0,
                "testResults": [{"name": str(world["r"] / VTEST)}],
            }
        )
    )
    rec = trusted_ci.record("worker-vitest", "npm test", 0, world["r"], vitest=vj)
    assert (rec["pass"], rec["fail"], rec["skip"], rec["test_files"]) == (
        5,
        0,
        0,
        [VTEST],
    )
    bad = trusted_ci.record(
        "journeys", "x", 0, world["r"], tap=tmp_path / "missing.tap"
    )
    assert bad["fail"] == 1 and bad["pass"] == 0
    doc = trusted_ci.merge(
        world["sha"],
        world["tsha"],
        "cd-staging-1-1",
        {"tooling_sha": world["tsha"], "overlay": []},
        {"worker-vitest": rec},
    )
    assert (
        doc["kind"] == gate.TRUSTED_CI_KIND and doc["cases_sha256"] == gate._cases()[1]
    )


# ── D1: the real eea8efd candidate ───────────────────────────────────────────────────────────────────────────────

D1_BASE, D1_SHA, D1_TOOLING = (
    "78e6043442f9cbf7f1006c4da947539b3171d960",
    "eea8efdd6d577c025545c0d51214a879446ba50d",
    "770e6d0",
)


def test_d1_real_candidate_with_passing_trusted_ci():
    tsha = gate._resolve_commit(REPO, D1_TOOLING)
    if not all(gate._resolve_commit(REPO, x) for x in (D1_BASE, D1_SHA)) or not tsha:
        pytest.skip("release commits not in this clone")
    cases = tm._cases()[0]
    imp = gate.compute_impact(REPO, D1_BASE, D1_SHA, REAL_POLICY, cases)
    before = [b for b in imp["blocking"]]
    # operator 19 Dec: under the approved release-line rule only ci_config remains blocking
    assert len(before) == 1, before
    assert "capability ci_config changed" in before[0], before

    def tree(prefix: str, pat: str) -> list[str]:
        rc, out = gate._git(REPO, "ls-tree", "-r", "--name-only", tsha, "--", prefix)
        return sorted(
            f for f in out.decode().split("\n") if f and gate.path_matches(f, [pat])
        )

    jobs = {
        "worker-vitest": tree(WT, WT + "*.test.mjs"),
        "journeys": tree(
            "tests/greenjobs_redesign/journeys/",
            "tests/greenjobs_redesign/journeys/journey_*.test.mjs",
        ),
        "security-tenant-isolation": tree(
            "tests/greenjobs_redesign/security/",
            "tests/greenjobs_redesign/security/security_routes*.test.mjs",
        ),
    }
    trusted = _trusted(D1_SHA, tsha, REPO, jobs)
    ev = _evidence(D1_SHA, D1_BASE, imp)
    ci = {
        "Cloudflare Pages": "success",
        "python-pytest": "success",
        "sast": "success",
        "tests": "success",
    }
    without = _run(copy.deepcopy(ev), D1_SHA, imp, REAL_POLICY, ci=ci)
    rep = _run(
        ev,
        D1_SHA,
        imp,
        REAL_POLICY,
        ci=ci,
        trusted=trusted,
        tooling_sha=tsha,
        tooling_repo=REPO,
    )
    print(
        json.dumps(
            {
                "verdict": rep["verdict"],
                "classes": rep["classes"],
                "problems": rep["problems"],
                "trusted_ci": rep["trusted_ci"],
            },
            indent=1,
        )
    )
    assert any("not success" in p for p in without["problems"])
    assert not any(p.startswith("[ci] trusted-ci:") for p in rep["problems"]), rep[
        "problems"
    ]
    assert not any(
        "not success" in p for p in rep["problems"]
    )  # absent worker-vitest / security cleared
    for cap in ("accounts_signin", "routing", "staff_admin"):
        assert not any(
            f"capability {cap}: tests cannot vouch" in p for p in rep["problems"]
        ), cap
    # ci_config needs trusted coverage of every required job (python-pytest, tests, sast too): stays blocking
    assert any("capability ci_config changed" in p for p in rep["problems"])
    assert rep["verdict"] == "FAIL"


# --- junit reports are written while the candidate's tests run: a DTD is refused, never parsed ---------------------
_BOMB = ('<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
         '<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="c" name="&b;"/></testsuite>')
_XXE = ('<?xml version="1.0"?><!DOCTYPE t [<!ENTITY x SYSTEM "file:///etc/hostname">]>'
        '<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase classname="c" name="&x;"/></testsuite>')


@pytest.mark.parametrize("body", [_BOMB, _XXE, _BOMB.replace("<!DOCTYPE", "<!doctype")])
def test_junit_report_with_a_dtd_is_refused(tmp_path, body):
    p = tmp_path / "pytest_x.xml"
    p.write_text(body, encoding="utf-8")
    with pytest.raises((ValueError, trusted_ci.ET.ParseError)):
        trusted_ci.parse_junit([p])
    with pytest.raises((ValueError, trusted_ci.ET.ParseError)):
        trusted_ci.junit_skip_names([p])


def test_plain_junit_report_still_counts(tmp_path):
    p = tmp_path / "pytest_x.xml"
    p.write_text('<testsuites><testsuite tests="3" failures="1" errors="0" skipped="1">'
                 '<testcase classname="c" name="a"/><testcase classname="c" name="b"><skipped/></testcase>'
                 '<testcase classname="c" name="d"><failure/></testcase></testsuite></testsuites>', encoding="utf-8")
    assert trusted_ci.parse_junit([p]) == {"pass": 1, "fail": 1, "skip": 1}
    assert trusted_ci.junit_skip_names([p]) == ["c::b"]
