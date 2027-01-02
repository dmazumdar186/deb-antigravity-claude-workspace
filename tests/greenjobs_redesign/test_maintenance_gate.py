"""Maintenance release gate (deploy/release_impact.json): deterministic change impact, the maintenance promote gate,
the maintenance post-deploy check, release.py --gate-mode maintenance, and the policy's own coverage of main.
Offline: a tiny temporary git repo stands in for the payload; no network, no Cloudflare, no GitHub.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(CODE / "deploy"))
import release  # noqa: E402
import release_count_gate as gate  # noqa: E402

CASES = REPO / "tests" / "greenjobs_matrix" / "cases.json"
ENV = "staging-gj"
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.timezone.utc)
ART = {"identity": "f" * 64}
W = gate.WORKER_SRC
REAL_POLICY = gate.load_policy()
PROTECTED = ("J1-SIGNIN-006", "J2-SIGNIN-001", "J3-PROFILE-001")
BASELINE_CASES = ("J1-PERM-002", "J1-SIGNIN-011", "J2-SIGNIN-003", "J2-ISOLATION-001")


def _git(repo: Path, *a: str) -> str:
    p = subprocess.run(
        ["git", *a],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return p.stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    f = repo / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def _commit(repo: Path, msg: str) -> str:
    _git(repo, "add", "-A")
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t.invalid",
        "commit",
        "-q",
        "-m",
        msg,
    )
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path: Path):
    r = tmp_path / "payload"
    r.mkdir()
    _git(r, "init", "-q")
    _write(r, W + "a.js", "export const a = 1;\n")
    _write(r, W + "b.js", "import { a } from './a.js';\nexport const b = a;\n")
    _write(
        r,
        W + "c.js",
        "export async function c() { const m = await import('./b.js'); return m.b; }\n",
    )
    _write(r, W + "lone.js", "export const lone = 1;\n")
    _write(r, "tests/t_a.test.mjs", "test('a', () => { expect(1).toBe(1); });\n")
    _write(r, "tests/t_b.test.mjs", "test('b', () => { expect(1).toBe(1); });\n")
    _write(r, "tests/t_c.test.mjs", "test('c', () => { expect(1).toBe(1); });\n")
    _write(r, "docs/readme.md", "x\n")
    base = _commit(r, "base")
    return r, base


def _policy() -> dict:
    return {
        "skip_markers_regex": REAL_POLICY["skip_markers_regex"],
        "assertion_regex": REAL_POLICY["assertion_regex"],
        "required_ci_jobs": ["tests"],
        "migrations_paths": ["migrations/**"],
        "non_runtime": ["docs/**", "tests/**"],
        "baseline_safety_cases": {c: "fixture" for c in BASELINE_CASES},
        "production_only_protections": copy.deepcopy(
            REAL_POLICY["production_only_protections"]
        ),
        "capabilities": {
            "cap_a": {
                "paths": [W + "a.js"],
                "cases": ["J3-SEARCH-001"],
                "tests": ["tests/t_a.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": True,
                "tooling": False,
            },
            "cap_b": {
                "paths": [W + "b.js"],
                "cases": ["J3-SEARCH-002"],
                "tests": ["tests/t_b.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": True,
                "tooling": False,
            },
            "cap_c": {
                "paths": [W + "c.js"],
                "cases": ["J1-POST-001"],
                "tests": ["tests/t_c.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": True,
                "tooling": False,
            },
            "cap_lone": {
                "paths": [W + "lone.js"],
                "cases": ["J1-POST-002"],
                "tests": ["tests/t_a.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": True,
                "tooling": False,
            },
            "redirects": {
                "paths": ["ops/bulk_redirects.json"],
                "cases": [],
                "tests": ["tests/t_a.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": False,
                "tooling": False,
                "block_reason": "changes Cloudflare bulk redirects which promote does not deploy; "
                "post-deploy J6-SMOKE-001 would fail and roll back",
            },
            "tool": {
                "paths": ["deploy/**"],
                "cases": [],
                "tests": ["tests/t_a.test.mjs"],
                "ci_jobs": ["tests"],
                "deployed_by_promote": False,
                "tooling": True,
            },
        },
    }


def _change_a(r: Path) -> str:
    _write(r, W + "a.js", "export const a = 2;\n")
    return _commit(r, "change a")


def _cases():
    return gate._cases(CASES)


def _smoke(sha: str, env: str = ENV, **over) -> dict:
    d = {
        "env": env,
        "mode": "full",
        "sha": sha,
        "status": "pass",
        "skipped": [],
        "checks": [
            {"name": n, "status": "pass"}
            for n in (
                "account_sign_in_link",
                "account_sign_in",
                "account_page",
                "account_cv_upload",
                "health[ie]",
            )
        ],
    }
    d.update(over)
    return d


def _evidence(
    sha: str, base: str, impact: dict, over: dict | None = None, drop: tuple = ()
) -> dict:
    cases, cases_sha = _cases()
    out = {}
    for c in cases:
        if c["phase"] != "pre_deploy" or c["id"] in drop:
            continue
        st = (over or {}).get(c["id"], "PASS")
        out[c["id"]] = {
            "phase": "pre_deploy",
            "status": st,
            "sites": {s: st for s in c["sites"]},
        }
    return {
        "kind": gate.EVIDENCE_KIND,
        "schema": 1,
        "run_id": "cd-staging-123-1",
        "app_sha": sha,
        "environment": ENV,
        "artifact": ART,
        "generated_at": (NOW - dt.timedelta(hours=1)).isoformat(),
        "cases_sha256": cases_sha,
        "cases": out,
        "baseline_sha": base,
        "staging_smoke": gate.smoke_summary(_smoke(sha)),
        "impact": impact,
    }


def _setup(repo, change=_change_a, policy=None):
    r, base = repo
    sha = change(r)
    pol = policy or _policy()
    cases, _ = _cases()
    imp = gate.compute_impact(r, base, sha, pol, cases)
    return r, base, sha, pol, imp


def _run(ev, sha, imp, pol, ci=None, **kw):
    cases, cases_sha = _cases()
    ci = {"tests": "success"} if ci is None else ci
    return gate.check_maintenance(
        ev,
        sha,
        ENV,
        cases,
        cases_sha,
        kw.pop("artifact", ART),
        imp,
        None if ci == "none" else ci,
        pol,
        now=NOW,
        **kw,
    )


# ── impact ───────────────────────────────────────────────────────────────────────────────────────────────────────


def test_glob_semantics():
    assert gate.path_matches("a/b/c.js", ["a/**"])
    assert not gate.path_matches("a/b/c.js", ["a/*"])
    assert gate.path_matches("a/b.js", ["a/*"])
    assert gate.path_matches("a/b.js", ["a/?.js"]) and not gate.path_matches(
        "a/bc.js", ["a/?.js"]
    )
    assert not gate.path_matches("a.x/b", ["a?x"])


def test_dependency_propagation_static_and_dynamic(repo):
    r, base, sha, pol, imp = _setup(repo)
    assert imp["verdict"] == "PASS", imp["blocking"]
    assert sorted(imp["files"]) == [W + "a.js"]
    assert imp["propagated"][W + "b.js"]["via"] == W + "a.js"  # static import
    assert (
        imp["propagated"][W + "c.js"]["via"] == W + "a.js"
    )  # dynamic import('./b.js'), transitive
    assert W + "lone.js" not in imp["propagated"]
    assert set(imp["required_cases"]) == set(BASELINE_CASES) | {
        "J3-SEARCH-001",
        "J3-SEARCH-002",
        "J1-POST-001",
    }
    again = gate.compute_impact(
        r, base[:9], sha, pol, _cases()[0]
    )  # short sha resolves; output is deterministic
    assert json.dumps(again, sort_keys=True) == json.dumps(imp, sort_keys=True)


def test_rename_counts_both_paths(repo):
    def ren(r):
        _git(r, "mv", W + "lone.js", W + "renamed.js")
        return _commit(r, "rename")

    r, base, sha, pol, imp = _setup(repo, ren)
    assert W + "lone.js" in imp["files"] and W + "renamed.js" in imp["unmapped"]
    assert imp["verdict"] == "FAIL"


def test_unmapped_runtime_file_blocks(repo):
    def add(r):
        _write(r, "runtime/new.py", "x = 1\n")
        return _commit(r, "unmapped")

    *_, imp = _setup(repo, add)
    assert imp["verdict"] == "FAIL" and imp["unmapped"] == ["runtime/new.py"]


def test_non_runtime_only_change_requires_baseline_only(repo):
    def doc(r):
        _write(r, "docs/readme.md", "y\n")
        return _commit(r, "doc")

    *_, imp = _setup(repo, doc)
    assert imp["verdict"] == "PASS" and imp["required_cases"] == sorted(BASELINE_CASES)


def test_migration_blocks(repo):
    def mig(r):
        _write(r, "migrations/0099.sql", "select 1;\n")
        return _commit(r, "mig")

    *_, imp = _setup(repo, mig)
    assert imp["verdict"] == "FAIL" and imp["migrations"] == ["migrations/0099.sql"]


A11_SHA = "ba22f22588cbf5f8f6183660b735f671f76d99de"


def test_operator_allowed_migrations_are_one_sha_and_five_files():
    assert set(gate.ALLOWED_MIGRATIONS_BY_SHA) == {A11_SHA}
    files = gate.ALLOWED_MIGRATIONS_BY_SHA[A11_SHA]
    assert sorted(f.split("/d1/")[1] for f in files) == [
        "migrations/0022_job_auto_closures.sql",
        "migrations/0023_daily_counts.sql",
        "migrations_down/0022_job_auto_closures.down.sql",
        "migrations_down/0023_daily_counts.down.sql",
        "schema.sql",
    ]
    assert all(gate.path_matches(f, REAL_POLICY["migrations_paths"]) for f in files)
    assert gate.migrations_allowed(A11_SHA, files)
    assert not gate.migrations_allowed(A11_SHA, files | {"deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0024_x.sql"})
    assert not gate.migrations_allowed(A11_SHA, [])
    for other in (A11_SHA[:12], "0" * 40, None):
        assert not gate.migrations_allowed(other, files)


def test_allowed_migration_passes_only_at_its_own_sha(repo, monkeypatch):
    pol = _policy()
    pol["capabilities"]["migrations"] = {
        "paths": ["migrations/**"],
        "cases": [],
        "tests": ["tests/t_a.test.mjs"],
        "ci_jobs": ["tests"],
        "deployed_by_promote": True,
        "tooling": False,
        "blocks_in_maintenance": True,
        "rationale": "D1 schema",
    }

    def mig(r):
        _write(r, "migrations/0099.sql", "select 1;\n")
        return _commit(r, "mig")

    r, base, sha, _, imp = _setup(repo, mig, policy=pol)
    assert imp["verdict"] == "FAIL" and len(imp["blocking"]) == 2 and not imp["migrations_allowed_by_operator"]
    monkeypatch.setattr(gate, "ALLOWED_MIGRATIONS_BY_SHA", {sha: frozenset({"migrations/0099.sql"})})
    ok = gate.compute_impact(r, base, sha, pol, _cases()[0])
    assert ok["verdict"] == "PASS" and ok["migrations_allowed_by_operator"], ok["blocking"]
    _write(r, "migrations/0100.sql", "drop table jobs;\n")
    later = _commit(r, "one more")
    assert gate.compute_impact(r, base, later, pol, _cases()[0])["verdict"] == "FAIL"
    # the same sha with one file more than the operator allowed blocks too
    monkeypatch.setattr(gate, "ALLOWED_MIGRATIONS_BY_SHA", {later: frozenset({"migrations/0099.sql"})})
    assert gate.compute_impact(r, base, later, pol, _cases()[0])["verdict"] == "FAIL"


def test_non_ancestor_baseline_blocks(repo):
    r, base = repo
    _git(r, "checkout", "-q", "-b", "side")
    side = _change_a(r)
    _git(r, "checkout", "-q", "-")
    _write(r, "docs/readme.md", "z\n")
    other = _commit(r, "other")
    imp = gate.compute_impact(r, side, other, _policy(), _cases()[0])
    assert imp["verdict"] == "FAIL" and any(
        b.startswith("[baseline]") for b in imp["blocking"]
    )


def test_capability_outside_promote_blocks(repo):
    def red(r):
        _write(r, "ops/bulk_redirects.json", "{}\n")
        return _commit(r, "redirects")

    *_, imp = _setup(repo, red)
    assert imp["verdict"] == "FAIL"
    assert any(
        "promote does not deploy" in b and "redirects" in b for b in imp["blocking"]
    )


def test_tooling_capability_does_not_block(repo):
    def tool(r):
        _write(r, "deploy/x.py", "x = 1\n")
        return _commit(r, "tool")

    *_, imp = _setup(repo, tool)
    assert imp["verdict"] == "PASS", imp["blocking"]
    assert imp["capabilities"]["tool"]["tooling"]


def test_capability_without_tests_blocks(repo):
    pol = _policy()
    pol["capabilities"]["tool"]["tests"] = []

    def tool(r):
        _write(r, "deploy/x.py", "x = 1\n")
        return _commit(r, "tool")

    *_, imp = _setup(repo, tool, policy=pol)
    assert imp["verdict"] == "FAIL"
    assert any("lists no tests" in b for b in imp["blocking"])


@pytest.mark.parametrize(
    "body",
    ["test.skip('a', () => {});\n", "describe.skip('a', () => {});\n", "xit('a');\n"],
)
def test_skip_marker_blocks_and_rejects_coverage(repo, body):
    def ch(r):
        _write(r, "tests/t_a.test.mjs", body)
        return _change_a(r)

    r, base, sha, pol, imp = _setup(repo, ch)
    assert imp["verdict"] == "FAIL" and not imp["capabilities"]["cap_a"]["tests_ok"]
    rep = _run(_evidence(sha, base, imp, {"J3-SEARCH-001": "BLOCKED"}), sha, imp, pol)
    assert (
        rep["cases"]["J3-SEARCH-001"]["status"] == "FAIL" and rep["verdict"] == "FAIL"
    )


def test_process_exit_is_not_a_skip_marker():
    marks = gate.skip_markers(REAL_POLICY)
    for body in ("process.exit(1)", "raise SystemExit(2)", "const skipped = [];", "exit(0)"):
        assert not any(m.search(body) for m in marks), body


@pytest.mark.parametrize(
    "body",
    [
        "describe.skipIf(x)('a', () => {})",
        "it.skipIf(x)('a', () => {})",
        "test.skipIf(x)('a', () => {})",
        "test.todo('a')",
        "it.todo('a')",
        "xdescribe('a', () => {})",
        "xit('a', () => {})",
        "xtest('a', () => {})",
        "describe.skip('a', () => {})",
        "it.skip('a', () => {})",
        "test.skip('a', () => {})",
        "pytest.skip('x')",
        "@pytest.mark.skip(reason='x')",
        "@pytest.mark.skipif(not node, reason='x')",
        "pytestmark = pytest.mark.skipif(True, reason='x')",
        "@unittest.skip('x')",
        "@unittest.skipIf(True, 'x')",
        "test('a', { skip: SKIP }, () => {})",
        "test('a', {skip:true}, () => {})",
        "test('a', { timeout: 5, skip: !env }, () => {})",
        "test('a', { todo: true }, () => {})",
        "x = pytest.importorskip('playwright')",
    ],
)
def test_real_policy_skip_markers(body):
    assert any(m.search(body) for m in gate.skip_markers(REAL_POLICY)), body


@pytest.mark.parametrize("body", ["", "\n", "test('a', () => {});\n", "def test_a():\n    pass\n"])
def test_empty_or_assertion_free_test_blocks(repo, body):
    def ch(r):
        _write(r, "tests/t_a.test.mjs", body)
        return _change_a(r)

    r, base, sha, pol, imp = _setup(repo, ch)
    assert imp["verdict"] == "FAIL"
    assert any("no assertion" in p for p in imp["capabilities"]["cap_a"]["test_problems"])


def test_changed_test_never_grants_coverage(repo):
    def ch(r):
        _write(r, "tests/t_a.test.mjs", "test('a', () => { expect(true).toBe(true); });\n")
        return _change_a(r)

    r, base, sha, pol, imp = _setup(repo, ch)
    assert imp["verdict"] == "PASS", imp["blocking"]  # editing a test with the fix is allowed ...
    assert imp["capabilities"]["cap_a"]["tests_changed"] == ["tests/t_a.test.mjs"]
    rep = _run(_evidence(sha, base, imp, {"J3-SEARCH-001": "BLOCKED"}), sha, imp, pol)
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "FAIL" and rep["verdict"] == "FAIL"  # ... but cannot vouch
    assert "tests changed between baseline and sha" in " ".join(rep["problems"])
    ok = _run(_evidence(sha, base, imp), sha, imp, pol)  # real staging PASS still counts
    assert ok["verdict"] == "PASS", ok["problems"]


def test_changed_test_helper_never_grants_coverage(repo):
    r, _ = repo
    _write(r, "tests/helpers/h.mjs", "export const ok = (x) => expect(x).toBe(true);\n")
    _write(r, "tests/t_a.test.mjs", "import { ok } from './helpers/h.mjs';\ntest('a', () => { expect(1).toBe(1); ok(true); });\n")
    base = _commit(r, "helper")
    _write(r, "tests/helpers/h.mjs", "export const ok = () => {};\n")
    sha = _change_a(r)
    pol = _policy()
    imp = gate.compute_impact(r, base, sha, pol, _cases()[0])
    assert imp["capabilities"]["cap_a"]["tests_changed"] == ["tests/helpers/h.mjs"]
    rep = _run(_evidence(sha, base, imp, {"J3-SEARCH-001": "NOT_AUTOMATED"}), sha, imp, pol)
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "FAIL"


def test_unchanged_tests_still_grant_coverage(repo):
    r, base, sha, pol, imp = _setup(repo)
    assert imp["capabilities"]["cap_a"]["tests_changed"] == []


def test_evidence_without_tests_changed_key_fails_closed(repo):
    r, base, sha, pol, imp = _setup(repo)
    old = copy.deepcopy(imp)
    for c in old["capabilities"].values():
        c.pop("tests_changed")
    # the whole evidence impact must equal the recomputed one: an old-shape impact is a mismatch
    res = _run(_evidence(sha, base, old, {"J3-SEARCH-001": "BLOCKED"}), sha, imp, pol)
    assert res["verdict"] == "FAIL" and "impact" in res["classes"]


def test_harness_capability_blocks_with_reason(repo):
    pol = _policy()
    pol["capabilities"]["harness"] = {
        "paths": ["ci/**"],
        "cases": [],
        "tests": ["tests/t_a.test.mjs"],
        "ci_jobs": ["tests"],
        "deployed_by_promote": True,
        "tooling": False,
        "blocks_in_maintenance": True,
        "block_reason": "changes how the mandatory tests or CI run",
    }

    def ch(r):
        _write(r, "ci/run.sh", "true\n")
        return _commit(r, "ci")

    *_, imp = _setup(repo, ch, policy=pol)
    assert imp["verdict"] == "FAIL"
    assert any("how the mandatory tests or CI run" in b and "ci/run.sh" in b for b in imp["blocking"])


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/greenjobs_ci.yml",
        ".github/workflows/greenjobs_promote.yml",
        ".github/workflows/greenjobs_cd_staging.yml",
        "deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh",
        gate._G + "platform_worker/package.json",
        gate._G + "platform_worker/package-lock.json",
        gate._G + "platform_worker/vitest.config.mjs",
        gate._G + "platform_worker/test/setup.mjs",
        gate._G + "requirements-greenjobs.txt",
        "tests/greenjobs_redesign/security/local_worker_setup.mjs",
        "tests/greenjobs_redesign/conftest.py",
        "tests/greenjobs_redesign/smoke/conftest.py",
        "tests/conftest.py",
        "pytest.ini",
    ],
)
def test_real_test_harness_paths_block(path):
    caps = gate.capabilities_for(path, REAL_POLICY)
    blocking = [n for n in caps if REAL_POLICY["capabilities"][n].get("blocks_in_maintenance")]
    assert blocking, (path, caps)
    assert all(REAL_POLICY["capabilities"][n].get("block_reason") for n in blocking)


def test_platform_worker_tests_are_test_files():
    files = _ls(gate._G + "platform_worker/test/")
    assert files
    for f in files:
        caps = gate.capabilities_for(f, REAL_POLICY)
        assert caps or gate.path_matches(f, REAL_POLICY["non_runtime"]), f


def test_every_pre_deploy_case_is_mapped_or_explained():
    cases, _ = _cases()
    mapped = set(REAL_POLICY["baseline_safety_cases"])
    for cap in REAL_POLICY["capabilities"].values():
        mapped |= set(cap.get("cases") or [])
    explained = REAL_POLICY.get("unmapped_pre_deploy_cases") or {}
    assert not mapped & set(explained)
    assert all(isinstance(v, str) and v.strip() for v in explained.values())
    orphans = [c["id"] for c in cases if c["phase"] == "pre_deploy" and c["id"] not in mapped | set(explained)]
    assert orphans == []


def test_missing_test_file_rejects_coverage(repo):
    pol = _policy()
    pol["capabilities"]["cap_a"]["tests"] = ["tests/absent.test.mjs"]
    r, base, sha, pol, imp = _setup(repo, policy=pol)
    rep = _run(
        _evidence(sha, base, imp, {"J3-SEARCH-001": "NOT_AUTOMATED"}), sha, imp, pol
    )
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "FAIL"
    assert "[impact]" in " ".join(rep["problems"])


# ── maintenance promote gate ─────────────────────────────────────────────────────────────────────────────────────


def test_complete_evidence_passes_and_reports_all_97(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(
        _evidence(sha, base, imp, {"J5-NEG-001": "FAIL", "J1-LIST-001": "PASS"}),
        sha,
        imp,
        pol,
    )
    assert rep["verdict"] == "PASS", rep["problems"]
    assert rep["cases_total"] == 123 and sum(rep["counts"].values()) == 123
    for p in PROTECTED:
        assert rep["cases"][p]["status"] == "PROTECTED_NOT_VERIFIED"
        assert (
            rep["cases"][p]["protections"]
            and rep["cases"][p]["post_deploy_protections"]
        )
    assert rep["cases"]["J6-SMOKE-001"]["status"] == "SCHEDULED_POST_DEPLOY"
    assert rep["cases"]["J5-NEG-001"] == {
        "phase": "pre_deploy",
        "status": "trend",
        "evidence_status": "FAIL",
        "required": False,
    }


def test_trend_is_never_pass(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(_evidence(sha, base, imp), sha, imp, pol)
    trend = [v for v in rep["cases"].values() if not v["required"]]
    assert trend and all(v["status"] == "trend" for v in trend)
    # the real (or registry-held) status is kept, but a trend case is never counted as PASS
    assert {v["evidence_status"] for v in trend} <= {"PASS", "NOT-BUILT", "EXPECTED-FAIL"}
    assert any(v["evidence_status"] == "PASS" for v in trend)
    # PASS counts exactly the required pre-deploy cases; protected / post-deploy cases are not in that set
    assert not set(rep["required_cases"]) & (set(PROTECTED) | {"J6-SMOKE-001"})
    assert rep["counts"]["PASS"] == len(rep["required_cases"])


def test_covered_by_test(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(
        _evidence(
            sha, base, imp, {"J3-SEARCH-001": "BLOCKED", "J1-POST-001": "NOT_AUTOMATED"}
        ),
        sha,
        imp,
        pol,
    )
    assert rep["verdict"] == "PASS", rep["problems"]
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "COVERED_BY_TEST"
    assert rep["cases"]["J1-POST-001"]["covered_by"] == ["cap_c"]


def test_covered_by_test_needs_ci_success(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(
        _evidence(sha, base, imp, {"J3-SEARCH-001": "BLOCKED"}),
        sha,
        imp,
        pol,
        ci={"tests": "failure"},
    )
    assert rep["cases"]["J3-SEARCH-001"]["status"] == "FAIL" and "ci" in rep["classes"]


@pytest.mark.parametrize(
    "cid", ["J2-ISOLATION-001", "J1-PERM-002"]
)  # isolation, authorization
def test_baseline_safety_fail_or_blocked_never_covered(repo, cid):
    r, base, sha, pol, imp = _setup(repo)
    for st in ("FAIL", "BLOCKED"):
        rep = _run(_evidence(sha, base, imp, {cid: st}), sha, imp, pol)
        assert rep["verdict"] == "FAIL" and rep["cases"][cid]["status"] == "FAIL", st


def test_impacted_fail_not_coverable(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(
        _evidence(sha, base, imp, {"J3-SEARCH-002": "FAIL"}), sha, imp, pol
    )  # privacy-type FAIL despite tests
    assert (
        rep["cases"]["J3-SEARCH-002"]["status"] == "FAIL" and rep["verdict"] == "FAIL"
    )


def test_missing_baseline_result_fails(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(_evidence(sha, base, imp, drop=("J1-SIGNIN-011",)), sha, imp, pol)
    assert rep["cases"]["J1-SIGNIN-011"]["status"] == "FAIL"
    assert (
        rep["cases"]["J1-SIGNIN-006"]["status"] == "FAIL"
    )  # its protection depends on that staging case
    assert "protection" in rep["classes"]


def test_missing_site_row_fails(repo):
    r, base, sha, pol, imp = _setup(repo)
    ev = _evidence(sha, base, imp)
    cid = next(c for c in imp["required_cases"] if len(ev["cases"][c]["sites"]) > 1)
    ev["cases"][cid]["sites"].pop(sorted(ev["cases"][cid]["sites"])[0])
    rep = _run(ev, sha, imp, pol)
    assert rep["cases"][cid]["status"] == "FAIL" and "incomplete" in rep["classes"]


@pytest.mark.parametrize(
    "field,value,cls",
    [
        ("generated_at", "2026-12-01T00:00:00+00:00", "stale"),
        ("run_id", "evil-123-1", "provenance"),
        ("run_id", "cd-staging-abc", "provenance"),
        ("app_sha", "b" * 40, "sha"),
        ("environment", "production", "env"),
        ("artifact", {"identity": "0" * 64}, "artifact"),
        ("baseline_sha", None, "baseline"),
        ("staging_smoke", None, "smoke"),
        ("impact", None, "impact"),
    ],
)
def test_provenance_and_inputs_fail_closed(repo, field, value, cls):
    r, base, sha, pol, imp = _setup(repo)
    ev = _evidence(sha, base, imp)
    if value is None:
        ev.pop(field)
    else:
        ev[field] = value
    rep = _run(ev, sha, imp, pol)
    assert rep["verdict"] == "FAIL" and cls in rep["classes"], rep["problems"]


def test_missing_evidence_fails(repo):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(None, sha, imp, pol)
    assert (
        rep["verdict"] == "FAIL"
        and "missing" in rep["classes"]
        and rep["cases_total"] == 123
    )


def test_run_prefix_and_lkg_mismatch(repo):
    r, base, sha, pol, imp = _setup(repo)
    ev = _evidence(sha, base, imp)
    assert (
        "provenance" in _run(ev, sha, imp, pol, run_prefix="cd-staging-999-")["classes"]
    )
    assert "baseline" in _run(ev, sha, imp, pol, baseline="c" * 40)["classes"]
    assert (
        _run(ev, sha, imp, pol, baseline=base, run_prefix="cd-staging-123-")["verdict"]
        == "PASS"
    )


def test_evidence_impact_must_match_recomputed(repo):
    r, base, sha, pol, imp = _setup(repo)
    forged = dict(imp, required_cases=sorted(BASELINE_CASES))
    rep = _run(_evidence(sha, base, forged), sha, imp, pol)
    assert "impact" in rep["classes"]


@pytest.mark.parametrize(
    "ci,needle",
    [("none", "unavailable"), ({}, "absent"), ({"tests": "failure"}, "failure")],
)
def test_ci_missing_or_failed(repo, ci, needle):
    r, base, sha, pol, imp = _setup(repo)
    rep = _run(_evidence(sha, base, imp), sha, imp, pol, ci=ci)
    assert (
        rep["verdict"] == "FAIL"
        and "ci" in rep["classes"]
        and needle in " ".join(rep["problems"])
    )


@pytest.mark.parametrize(
    "over",
    [
        {"status": "fail"},
        {"mode": "read_only"},
        {"skipped": ["x"]},
        {"checks": []},
        {"env": "staging"},
        {"sha": "d" * 40},
    ],
)
def test_staging_smoke_partial_or_failed(repo, over):
    r, base, sha, pol, imp = _setup(repo)
    ev = _evidence(sha, base, imp)
    sm = _smoke(sha)
    sm.update(over)
    ev["staging_smoke"] = gate.smoke_summary(sm)
    rep = _run(ev, sha, imp, pol)
    assert rep["verdict"] == "FAIL" and "smoke" in rep["classes"]


def test_protection_failure_blocks_pre_deploy(repo):
    r, base, sha, pol, imp = _setup(repo)
    ev = _evidence(sha, base, imp)
    sm = _smoke(sha)
    sm["checks"] = [c for c in sm["checks"] if c["name"] != "account_cv_upload"]
    ev["staging_smoke"] = gate.smoke_summary(sm)
    rep = _run(ev, sha, imp, pol)
    assert (
        rep["cases"]["J3-PROFILE-001"]["status"] == "FAIL"
        and "protection" in rep["classes"]
    )
    assert all(v["status"] != "PASS" for k, v in rep["cases"].items() if k in PROTECTED)


def test_impact_block_fails_gate(repo):
    def red(r):
        _write(r, "ops/bulk_redirects.json", "{}\n")
        return _commit(r, "redirects")

    r, base, sha, pol, imp = _setup(repo, red)
    rep = _run(_evidence(sha, base, imp), sha, imp, pol)
    assert rep["verdict"] == "FAIL" and any(
        "promote does not deploy" in p for p in rep["problems"]
    )


# ── post-deploy (maintenance) ────────────────────────────────────────────────────────────────────────────────────


def _prod_smoke(sha, **over):
    names = sorted(
        {
            p["production_smoke"]
            for v in REAL_POLICY["production_only_protections"].values()
            for p in v["post"]
        }
    )
    d = {
        "env": "production",
        "mode": "read_only",
        "sha": sha,
        "status": "pass",
        "checks": [{"name": n, "status": "pass"} for n in names],
    }
    d.update(over)
    return d


def _matrix(status="PASS"):
    _, cases_sha = _cases()
    return {
        "meta": {"env": "live", "cases_sha256": cases_sha},
        "rows": [
            {"case_id": "J6-SMOKE-001", "site": s, "status": status}
            for s in ("ie", "uk")
        ],
    }


def test_post_deploy_pass_protected_never_pass():
    cases, cs = _cases()
    rep = gate.post_deploy_maintenance(
        _matrix(), _prod_smoke("e" * 40), cases, cs, "e" * 40, REAL_POLICY
    )
    assert rep["verdict"] == "PASS", rep["problems"]
    assert rep["results"]["J6-SMOKE-001"] == "PASS"
    assert all(rep["results"][p] == "PROTECTED_NOT_VERIFIED" for p in PROTECTED)


@pytest.mark.parametrize(
    "case",
    [
        "no_smoke",
        "protection_fail",
        "smoke_fail",
        "wrong_sha",
        "staging_env",
        "no_matrix",
    ],
)
def test_post_deploy_invalid_fails(case):
    cases, cs = _cases()
    sha = "e" * 40
    m, sm = _matrix(), _prod_smoke(sha)
    if case == "no_smoke":
        sm = None
    elif case == "protection_fail":
        sm["checks"][0]["status"] = "fail"
    elif case == "smoke_fail":
        m = _matrix("FAIL")
    elif case == "wrong_sha":
        sm["sha"] = "f" * 40
    elif case == "staging_env":
        sm["env"] = ENV
    else:
        m = None
    rep = gate.post_deploy_maintenance(m, sm, cases, cs, sha, REAL_POLICY)
    assert rep["verdict"] == "FAIL", case


def test_post_deploy_cli_missing_smoke_file(tmp_path):
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps(_matrix()), encoding="utf-8")
    rc = gate.main(
        [
            "post-deploy",
            "--mode",
            "maintenance",
            "--matrix",
            str(mp),
            "--sha",
            "e" * 40,
            "--smoke",
            str(tmp_path / "absent.json"),
            "--out",
            str(tmp_path / "o.json"),
        ]
    )
    assert (
        rc == 1 and json.loads((tmp_path / "o.json").read_text())["verdict"] == "FAIL"
    )


# ── CI check runs ────────────────────────────────────────────────────────────────────────────────────────────────


def test_fetch_check_runs_paginates_newest_wins():
    sha = "a" * 40
    pages = {
        1: [
            {"id": i, "name": f"j{i}", "conclusion": "success", "head_sha": sha}
            for i in range(100)
        ],
        2: [
            {
                "id": 500,
                "name": "tests",
                "conclusion": "failure",
                "head_sha": sha,
                "started_at": "2026-12-15T01",
            },
            {
                "id": 501,
                "name": "tests",
                "conclusion": "success",
                "head_sha": sha,
                "started_at": "2026-12-15T02",
            },
            {"id": 502, "name": "x", "conclusion": "success", "head_sha": "b" * 40},
        ],
    }
    seen = []

    def fetch(path):
        seen.append(path)
        return {"check_runs": pages[int(re.search(r"[?&]page=(\d+)", path).group(1))]}

    got = gate.fetch_check_runs(sha, "o/r", fetch)
    assert (
        len(seen) == 2
        and got["tests"] == "success"
        and "x" not in got
        and len(got) == 101
    )


def test_fetch_check_runs_errors_raise():
    with pytest.raises(RuntimeError):
        gate.fetch_check_runs("a" * 40, "o/r", lambda p: {"nope": 1})
    with pytest.raises(RuntimeError):
        gate.fetch_check_runs("a" * 40, "", lambda p: {"check_runs": []})


# ── release.py --gate-mode maintenance ───────────────────────────────────────────────────────────────────────────


def _args(tmp_path, ev_base):
    ev = tmp_path / "ev.json"
    ev.write_text(json.dumps({"baseline_sha": ev_base}), encoding="utf-8")
    return argparse.Namespace(
        gate_override=None,
        staging_env=ENV,
        staging_evidence=ev,
        execute=True,
        sha="a" * 40,
        evidence_max_age_h=24,
        gate_mode="maintenance",
        ledger_dir=tmp_path / "ledger",
        env="production",
    )


@pytest.mark.parametrize("lkg", [None, {"sha": None}, {"sha": "c" * 40}])
def test_release_maintenance_requires_lkg_baseline(tmp_path, lkg):
    a = _args(tmp_path, "b" * 40)
    if lkg is not None:
        a.ledger_dir.mkdir()
        (a.ledger_dir / "lkg.json").write_text(json.dumps(lkg), encoding="utf-8")
    with pytest.raises(release.GateError, match=r"\[baseline\]"):
        release.enforce_release_gate(a)


WV = "e8e2b26b-2d84-4bdc-a49e-dd7b2de6009d"


def _health(release_sha="b" * 40, wv=WV, ok=True, status=200):
    body = json.dumps(
        {"ok": ok, "version": {"release": release_sha, "worker_version": wv}}
    ).encode()
    return lambda url: (status, body)


def _boot_args(tmp_path, http_get, lkg=None, ev_base="b" * 40):
    a = _args(tmp_path, ev_base)
    a.ledger_dir.mkdir()
    rec = (
        {"sha": None, "release_id": "bootstrap", "worker_version_id": WV}
        if lkg is None
        else lkg
    )
    (a.ledger_dir / "lkg.json").write_text(json.dumps(rec), encoding="utf-8")
    a.http_get = http_get
    return a


def test_bootstrap_lkg_takes_baseline_from_live(tmp_path, monkeypatch):
    calls, seen = [], {}

    def get(url):
        calls.append(url)
        return _health()(url)

    class Gate:
        __file__ = str(CODE / "deploy" / "release_count_gate.py")

        @staticmethod
        def run_check_maintenance(*a, **k):
            seen.update(k)
            return {"verdict": "FAIL", "classes": ["stub"], "problems": ["stub stop"]}

    monkeypatch.setitem(sys.modules, "release_count_gate", Gate)
    a = _boot_args(tmp_path, get)
    try:
        release.enforce_release_gate(a)
    except (
        release.GateError
    ) as e:  # the stub report ends the gate; only the baseline hand-off is under test
        assert "[baseline]" not in str(e)
    assert seen.get("baseline") == "b" * 40
    assert sorted(calls) == [
        "https://www.greenjobs.co.uk/api/health",
        "https://www.greenjobs.ie/api/health",
    ]


def _raise_step(url):
    raise release.StepError("GET failed: URLError")


def _split(url):
    return _health("b" * 40 if ".ie" in url else "d" * 40)(url)


@pytest.mark.parametrize(
    ("http_get", "lkg", "ev_base"),
    [
        (
            _health(wv="other-version"),
            None,
            "b" * 40,
        ),  # live Worker is not the stored one
        (_health(release_sha="unknown"), None, "b" * 40),  # live reports no sha
        (_health(ok=False), None, "b" * 40),
        (_health(status=503), None, "b" * 40),
        (lambda url: (200, b"<html>"), None, "b" * 40),
        (lambda url: (200, b"[]"), None, "b" * 40),
        (_raise_step, None, "b" * 40),
        (_split, None, "b" * 40),  # the two origins disagree
        (
            _health(),
            None,
            "c" * 40,
        ),  # live is fine but the evidence was measured from another baseline
        (
            _health(),
            {"sha": None, "release_id": "bootstrap"},
            "b" * 40,
        ),  # record names no Worker version
        (
            _health(),
            {"sha": None, "release_id": "bootstrap", "worker_version_id": ""},
            "b" * 40,
        ),
        (
            _health(),
            {"sha": None, "worker_version_id": WV},
            "b" * 40,
        ),  # not a bootstrap record: no live read
        (
            _health(),
            {"sha": "c" * 40, "release_id": "bootstrap", "worker_version_id": WV},
            "b" * 40,
        ),
        (
            _health(),
            {"sha": "", "release_id": "bootstrap", "worker_version_id": WV},
            "b" * 40,
        ),
    ],
)
def test_bootstrap_lkg_live_baseline_fails_closed(tmp_path, http_get, lkg, ev_base):
    a = _boot_args(tmp_path, http_get, lkg, ev_base)
    with pytest.raises(release.GateError, match=r"\[baseline\]"):
        release.enforce_release_gate(a)


def test_release_promote_parser_has_gate_mode():
    src = (CODE / "deploy" / "release.py").read_text(encoding="utf-8")
    assert '"--gate-mode", choices=("strict", "maintenance"), default="strict"' in src


def test_workflows_wire_maintenance_mode():
    wf = REPO / ".github" / "workflows"
    promote = (wf / "greenjobs_promote.yml").read_text(encoding="utf-8")
    staging = (wf / "greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    assert (
        "--gate-mode maintenance" in promote
        and "post-deploy --mode maintenance --smoke" in promote
    )
    assert (
        "check-evidence --mode maintenance" in promote and "fetch-depth: 0" in promote
    )
    assert "baseline_sha:" in staging and "check-evidence --mode maintenance" in staging
    assert (
        "would not pass the promote gate yet" not in staging
    )  # the staging gate fails the step now
    for t in (promote, staging):
        assert "checks: read" in t
        assert not re.search(
            r"\b[0-9a-f]{40}\b", t.replace("6b0991735e0b119bf486ac8a99291402", "")
        )


# ── policy coverage of main ──────────────────────────────────────────────────────────────────────────────────────


def _ls(*paths):
    out = _git(REPO, "ls-files", "-z", "--", *paths)
    return sorted(f for f in out.split("\0") if f)


def test_every_worker_src_file_is_mapped():
    files = _ls(W)
    assert files
    unmapped = [f for f in files if not gate.capabilities_for(f, REAL_POLICY)]
    assert not unmapped, unmapped


def test_non_runtime_never_overlaps_runtime_inputs():
    runtime = [p for v in gate.ARTIFACT_INPUTS.values() for p in v] + [
        W,
        gate._G + "deploy/",
    ]
    for f in _ls("."):
        if gate.path_matches(f, REAL_POLICY["non_runtime"]):
            assert not any(
                f == p or f.startswith(p.rstrip("/") + "/") for p in runtime
            ), f
            assert not gate.path_matches(f, REAL_POLICY["migrations_paths"]), f
    for g in REAL_POLICY["non_runtime"]:
        for p in runtime + REAL_POLICY["migrations_paths"]:
            assert not gate.glob_re(g).match(p.rstrip("*").rstrip("/") + "/x"), (g, p)


def test_policy_tests_exist_on_main_without_skip_markers():
    marks = gate.skip_markers(REAL_POLICY)
    tracked = set(_ls("."))
    for name, cap in REAL_POLICY["capabilities"].items():
        if not any(gate.path_matches(f, cap["paths"]) for f in tracked):
            continue  # capability has no files on main (e.g. account_erasure): nothing on main for it to vouch
        for t in cap.get("tests") or []:
            assert t in tracked, (name, t)
            body = (REPO / t).read_text(encoding="utf-8")
            assert not any(m.search(body) for m in marks), (name, t)
            assert gate.assertion_re(REAL_POLICY).search(body), (name, t)


def test_capability_tests_run_in_one_of_their_ci_jobs():
    jobs = REAL_POLICY["ci_job_test_globs"]
    for name, cap in REAL_POLICY["capabilities"].items():
        for t in cap.get("tests") or []:
            assert any(
                gate.path_matches(t, jobs[j]["globs"]) for j in cap["ci_jobs"]
            ), (name, t)


def test_ci_jobs_exist_in_ci_config():
    ci = (REPO / ".github" / "workflows" / "greenjobs_ci.yml").read_text(
        encoding="utf-8"
    )
    rt = (
        REPO
        / "deliverables"
        / "greenjobs_migration_2026-11-06"
        / "build"
        / "run_tests.sh"
    ).read_text(encoding="utf-8")
    for job, spec in REAL_POLICY["ci_job_test_globs"].items():
        assert re.search(rf"^  {re.escape(job)}:\s*$", ci, re.M), job
        assert spec["evidence"] in ci or spec["evidence"] in rt, job
    for j in REAL_POLICY["required_ci_jobs"]:
        assert j in REAL_POLICY["ci_job_test_globs"], j
    for cap in REAL_POLICY["capabilities"].values():
        assert set(cap.get("ci_jobs") or []) <= set(REAL_POLICY["ci_job_test_globs"])


def test_policy_case_ids_exist_with_right_phase():
    cases, _ = _cases()
    phase = {c["id"]: c["phase"] for c in cases}
    ids = set(REAL_POLICY["baseline_safety_cases"])
    for cap in REAL_POLICY["capabilities"].values():
        ids |= set(cap.get("cases") or [])
    for prot in REAL_POLICY["production_only_protections"].values():
        ids |= {p["staging_case"] for p in prot["pre"] if "staging_case" in p}
        assert prot["pre"] and prot["post"]
    assert {i: phase.get(i) for i in ids if phase.get(i) != "pre_deploy"} == {}
    assert sorted(REAL_POLICY["production_only_protections"]) == list(PROTECTED)
    assert all(phase[p] == "production_only" for p in PROTECTED)


def test_redirect_files_map_to_capability_outside_promote():
    for f in (
        gate._G + "ops/generated/bulk_redirects.json",
        gate._G + "ops/redirects.py",
    ):
        assert "legacy_domain_redirects" in gate.capabilities_for(f, REAL_POLICY)
    cap = REAL_POLICY["capabilities"]["legacy_domain_redirects"]
    assert cap["deployed_by_promote"] is False and not cap.get("tooling")


# ── the real 78e6043..4b26384 release ────────────────────────────────────────────────────────────────────────────


def test_real_release_impact():
    base, sha = "78e6043", "4b2638432b663c2b6cf61dbff9703992344bfee8"
    if not gate._resolve_commit(REPO, base) or not gate._resolve_commit(REPO, sha):
        pytest.skip("release commits not in this clone")
    imp = gate.compute_impact(REPO, base, sha, REAL_POLICY, _cases()[0])
    print(
        json.dumps(
            {k: imp[k] for k in ("verdict", "blocking", "unmapped", "required_cases")},
            indent=1,
        )
    )
    print("capabilities:", sorted(imp["capabilities"]))
    assert set(REAL_POLICY["baseline_safety_cases"]) <= set(imp["required_cases"])
    assert "legacy_domain_redirects" in imp["capabilities"] and imp["verdict"] == "FAIL"


# Release C (staging run 51329847231): three changed files had no entry in this policy, so the maintenance gate
# reported an [impact] problem that the scoped pre-dispatch proofs (which read the other map) had not seen.
REL_C_BASE, REL_C_SHA = "e9533862a25feee3e4e10f7de7f9d6d8a94d376b", "bff7ad24b2913f9ba367713573802012c8bcb544"
G = "execution/gtm_client_workflows/greenjobs_redesign/"


def test_release_c_files_have_policy_entries():
    feature = "deliverables/greenjobs_migration_2026-11-06/build/features/boards_current_jobs.feature"
    assert gate.capabilities_for(feature, REAL_POLICY) == ["public_board"]
    assert gate.capabilities_for(G + "job_classifier.py", REAL_POLICY) == ["job_classifier"]
    cap = REAL_POLICY["capabilities"]["job_classifier"]
    assert cap["cases"] == ["J1-ACCOUNTS-010", "J1-ACCOUNTS-011"] and cap["tests"] and cap["tooling"] is True
    doc = G + "platform_worker/TAXONOMY.md"
    assert gate.capabilities_for(doc, REAL_POLICY) == [] and doc in REAL_POLICY["non_runtime"]
    # the bundled taxonomy and the other Python runtime modules are still not non_runtime
    assert G + "platform_worker/src/taxonomy.json" not in REAL_POLICY["non_runtime"]
    assert G + "job_classifier.py" not in REAL_POLICY["non_runtime"] and feature not in REAL_POLICY["non_runtime"]


def test_real_release_c_impact_has_no_unmapped_file():
    if not gate._resolve_commit(REPO, REL_C_BASE) or not gate._resolve_commit(REPO, REL_C_SHA):
        pytest.skip("release commits not in this clone")
    imp = gate.compute_impact(REPO, REL_C_BASE, REL_C_SHA, REAL_POLICY, _cases()[0])
    assert imp["unmapped"] == [] and imp["blocking"] == [] and imp["verdict"] == "PASS"
    assert "job_classifier" in imp["capabilities"] and imp["capabilities"]["job_classifier"]["tests_ok"]
    assert "J1-ACCOUNTS-010" in imp["required_cases"]


# ── content-only change to a listed generated data module (content_only_data_modules) ───────────────────────────
# site_assets.gen.js is a data module: its importers take named exports and index them by key (pages.js render(
# TEMPLATES.<key>, ctx)). A change that only rewrites TEMPLATES text, with the same exports, keys, {{placeholders}}
# and inline <script>s, cannot change what an importer computes, so it does not propagate. Anything else does.

SA = W + "site_assets.gen.js"
SA_HEAD = "// GENERATED by tools/export_site_assets.py from the redesign src/ (templates, maps, shell data). Do not edit.\n"
SA_TPL = {
    "_shell": "<html><body>{{content}}<footer>Old Ltd</footer><script>theme()</script></body></html>",
    "job": "<h1>{{title}}</h1>",
}
SOC_OLD = ["https://www.linkedin.com/groups/2052280/", "https://www.facebook.com/GreenJobsIreland"]
SOC_NEW = ["https://www.linkedin.com/company/365837", "https://www.facebook.com/GreenJobsIreland"]
SA_SHELL = {"ie": {"fit_placeholder": "Paste your CV", "site": "greenjobs.ie", "social": SOC_OLD},
            "uk": {"fit_placeholder": "Paste your CV", "site": "greenjobs.uk", "social": SOC_OLD}}


def _sa_text(tpl=None, shell=None, extra: str = "") -> str:
    tpl = SA_TPL if tpl is None else tpl
    shell = SA_SHELL if shell is None else shell
    return (
        SA_HEAD
        + f"export const TEMPLATES = {json.dumps(tpl, ensure_ascii=False, sort_keys=True)};\n"
        + f"export const SHELL = {json.dumps(shell, ensure_ascii=False, sort_keys=True)};\n"
        + extra
    )


def _sa_policy(baseline=None) -> dict:
    pol = _policy()
    pol["capabilities"]["site_assets"] = {
        "paths": [SA], "cases": ["J1-LIST-001"], "tests": ["tests/t_a.test.mjs"], "ci_jobs": ["tests"],
        "deployed_by_promote": True, "tooling": False,
    }
    pol["capabilities"]["cap_pages"] = {
        "paths": [W + "pages.js"], "cases": ["J1-LIST-002"], "tests": ["tests/t_b.test.mjs"], "ci_jobs": ["tests"],
        "deployed_by_promote": True, "tooling": False,
    }
    pol["capabilities"]["cap_admin"] = {
        "paths": [W + "admin.js"], "cases": ["J1-ACCOUNTS-003"], "tests": ["tests/t_c.test.mjs"],
        "ci_jobs": ["tests"], "deployed_by_promote": True, "tooling": False,
    }
    pol["content_only_data_modules"] = {
        SA: {"content_exports": ["TEMPLATES"], "url_list_paths": ["SHELL.*.social"], "rationale": "fixture"}
    }
    if baseline is not None:
        pol["baseline_safety_cases"] = baseline
    return pol


@pytest.fixture()
def sa_repo(repo):
    r, _ = repo
    _write(r, SA, _sa_text())
    _write(r, W + "pages.js", "import { SHELL, TEMPLATES } from './site_assets.gen.js';\nexport const p = TEMPLATES.job;\n")
    _write(r, W + "admin.js", "import { p } from './pages.js';\nexport const adm = p;\n")
    _write(r, W + "helper.js", "export const h = 1;\n")
    _write(r, W + "admin.js", "import { p } from './pages.js';\nimport { h } from './helper.js';\nexport const adm = p + h;\n")
    return r, _commit(r, "site assets base")


def _sa_impact(sa_repo, text: str | None = None, more=None, policy=None):
    r, base = sa_repo
    if text is not None:
        _write(r, SA, text)
    if more:
        more(r)
    sha = _commit(r, "change")
    return gate.compute_impact(r, base, sha, policy or _sa_policy(), _cases()[0])


def _shell_with(edition="ie", **kv):
    sh = copy.deepcopy(SA_SHELL)
    sh[edition].update(kv)
    return sh


def _footer(old="Old Ltd", new="Gaia Talent Ltd, trading as GreenJobs"):
    return {**SA_TPL, "_shell": SA_TPL["_shell"].replace(old, new)}


def test_content_only_template_change_does_not_propagate(sa_repo):
    imp = _sa_impact(sa_repo, _sa_text(_footer()))
    assert "site_assets" in imp["capabilities"]  # the module's own capability stays required
    assert "J1-LIST-001" in imp["required_cases"]
    assert "cap_pages" not in imp["capabilities"] and "cap_admin" not in imp["capabilities"]
    assert "J1-ACCOUNTS-003" not in imp["required_cases"] and "J1-LIST-002" not in imp["required_cases"]
    assert imp["propagated"] == {}
    assert imp["content_only"][SA]["exempt"] is True
    assert imp["content_only"][SA]["changed_keys"] == {"TEMPLATES": ["_shell"]}
    assert set(BASELINE_CASES) <= set(imp["required_cases"])


def test_content_only_keeps_all_15_real_baseline_cases(sa_repo):
    real = REAL_POLICY["baseline_safety_cases"]
    assert len(real) == 15
    imp = _sa_impact(sa_repo, _sa_text(_footer()), policy=_sa_policy(baseline=copy.deepcopy(real)))
    assert imp["content_only"][SA]["exempt"] is True
    assert set(real) <= set(imp["required_cases"])


def _assert_propagates(imp, reason_part: str):
    assert imp["content_only"][SA]["exempt"] is False
    assert reason_part in imp["content_only"][SA]["reason"], imp["content_only"][SA]["reason"]
    assert W + "pages.js" in imp["propagated"] and W + "admin.js" in imp["propagated"]
    assert {"cap_pages", "cap_admin", "site_assets"} <= set(imp["capabilities"])
    assert "J1-ACCOUNTS-003" in imp["required_cases"]


def test_export_added_propagates(sa_repo):
    imp = _sa_impact(sa_repo, _sa_text(_footer(), extra='export const BRIEF = {"b_corp": true};\n'))
    _assert_propagates(imp, "export names")


def test_export_removed_propagates(sa_repo):
    text = SA_HEAD + f"export const TEMPLATES = {json.dumps(_footer(), sort_keys=True)};\n"
    _assert_propagates(_sa_impact(sa_repo, text), "export names")


def test_template_key_added_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text({**_footer(), "extra": "<p>x</p>"})), "keys")


def test_template_key_removed_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text({"_shell": _footer()["_shell"]})), "keys")


def test_placeholder_changed_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(_footer("Old Ltd", "{{entity}}"))), "placeholders")


def test_inline_script_changed_propagates(sa_repo):
    # security_headers.js hashes every inline <script> in TEMPLATES into the CSP: a script change is not content.
    _assert_propagates(_sa_impact(sa_repo, _sa_text(_footer("theme()", "theme();evil()"))), "<script>")


def test_inline_script_added_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(_footer("Old Ltd", "X<script>x()</script>"))), "<script>")


def test_non_content_export_value_changed_propagates(sa_repo):
    # SHELL[site].site is logic input (pages.js employer/landing copy, routes): only listed content exports may vary.
    _assert_propagates(_sa_impact(sa_repo, _sa_text(_footer(), shell=_shell_with(site="evil.example"))), "SHELL")


def test_unparseable_module_propagates(sa_repo):
    text = _sa_text(_footer()) + "export function f() { return 1; }\n"
    _assert_propagates(_sa_impact(sa_repo, text), "unparseable")


def test_non_string_template_value_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text({**_footer(), "job": ["<h1>{{title}}</h1>"]})), "string")


def test_deleted_module_propagates(sa_repo):
    def rm(r):
        (r / SA).unlink()

    imp = _sa_impact(sa_repo, None, more=rm)
    assert imp["content_only"][SA]["exempt"] is False
    assert W + "pages.js" in imp["propagated"]


def test_unlisted_data_module_propagates(sa_repo):
    pol = _sa_policy()
    pol["content_only_data_modules"] = {}
    imp = _sa_impact(sa_repo, _sa_text(_footer()), policy=pol)
    assert SA not in imp.get("content_only", {})
    assert W + "pages.js" in imp["propagated"] and "cap_admin" in imp["capabilities"]


def test_other_worker_module_change_still_propagates(sa_repo):
    # A content-only data change together with a helper change: the helper still seeds its importers.
    def helper(r):
        _write(r, W + "helper.js", "export const h = 2;\n")

    imp = _sa_impact(sa_repo, _sa_text(_footer()), more=helper)
    assert imp["content_only"][SA]["exempt"] is True
    assert imp["propagated"][W + "admin.js"]["via"] == W + "helper.js"
    assert "cap_admin" in imp["capabilities"] and "J1-ACCOUNTS-003" in imp["required_cases"]
    assert W + "pages.js" not in imp["propagated"]


def test_importer_change_alone_still_propagates(sa_repo):
    def pages(r):
        _write(r, W + "pages.js", "import { SHELL, TEMPLATES } from './site_assets.gen.js';\nexport const p = TEMPLATES._shell;\n")

    imp = _sa_impact(sa_repo, None, more=pages)
    assert "content_only" not in imp or SA not in imp["content_only"]
    assert W + "admin.js" in imp["propagated"] and "cap_admin" in imp["capabilities"]


def test_real_policy_lists_only_site_assets_templates():
    co = REAL_POLICY["content_only_data_modules"]
    assert set(co) == {W + "site_assets.gen.js"}
    assert co[W + "site_assets.gen.js"]["content_exports"] == ["TEMPLATES"]
    assert co[W + "site_assets.gen.js"]["url_list_paths"] == ["SHELL.*.social"]
    assert co[W + "site_assets.gen.js"]["rationale"]


def test_social_https_url_change_does_not_propagate(sa_repo):
    sh = _shell_with("ie", social=SOC_NEW)
    sh["uk"]["social"] = SOC_NEW
    imp = _sa_impact(sa_repo, _sa_text(_footer(), shell=sh))
    assert imp["content_only"][SA]["exempt"] is True, imp["content_only"][SA]
    assert imp["content_only"][SA]["changed_keys"] == {"SHELL": ["ie.social", "uk.social"], "TEMPLATES": ["_shell"]}
    assert imp["propagated"] == {} and "cap_admin" not in imp["capabilities"]
    assert "site_assets" in imp["capabilities"] and set(BASELINE_CASES) <= set(imp["required_cases"])


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "http://www.linkedin.com/company/365837",
                                 'https://x.example/" onmouseover="x', 42])
def test_social_non_https_entry_propagates(sa_repo, bad):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(shell=_shell_with(social=[*SOC_NEW, bad]))), "https URLs")


def test_social_not_a_list_propagates(sa_repo):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(shell=_shell_with(social="https://x.example/"))), "https URLs")


@pytest.mark.parametrize("kv", [{"fit_placeholder": "Type here"}, {"site": "evil.example"}, {"extra": 1}])
def test_other_shell_key_change_propagates_even_with_social_change(sa_repo, kv):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(shell=_shell_with(social=SOC_NEW, **kv))), "SHELL")


def test_shell_edition_added_propagates(sa_repo):
    sh = {**SA_SHELL, "ni": SA_SHELL["uk"]}
    _assert_propagates(_sa_impact(sa_repo, _sa_text(shell=sh)), "SHELL")


def test_social_change_without_policy_path_propagates(sa_repo):
    pol = _sa_policy()
    del pol["content_only_data_modules"][SA]["url_list_paths"]
    imp = _sa_impact(sa_repo, _sa_text(shell=_shell_with(social=SOC_NEW)), policy=pol)
    _assert_propagates(imp, "SHELL")


# ── named text constants in a listed code module (text_constant_modules) ────────────────────────────────────────
# render/pages.js: only the plain-text value of a listed top-level `const NAME = '...';`, used solely as ${NAME},
# may change without propagating. Every other token (logic strings, hrefs, template static text) propagates.

PG = W + "pages.js"
PG_BASE = (
    "import { SHELL, TEMPLATES } from './site_assets.gen.js';\n"
    "export const NAV = [['jobs/index.html', 'Jobs'], ['employers/index.html', 'Employers']];\n"
    "const BCORP_ALT = 'Certified B Corporation';\n"
    "const BCORP_NOTE = 'B Corp Certification is a benchmark';\n"
    "const OTHER_NOTE = 'Totals can exceed live roles';\n"
    "// slug rule shared with the static build\n"
    "export const employerSlug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-');\n"
    "export const p = TEMPLATES.job;\n"
    "export function mark(w, h) {\n"
    "  let markHtml = '';\n"
    "  markHtml = `<span class=\"bcorp\" title=\"${BCORP_NOTE}\"><img src=\"/b.svg\" alt=\"${BCORP_ALT}\" "
    "width=\"${w}\" height=\"${h}\"></span><p>${OTHER_NOTE}</p>`;\n"
    "  return { markHtml };\n"
    "}\n"
)
# The pre-round-4 PG_BASE shape: mark() returned the template itself. Its caller could compare or index the
# result unseen (`mark().includes(..)`), so a `return`ed template now fails closed.
PG_BASE_RETURN = PG_BASE.replace(
    "  let markHtml = '';\n  markHtml = `", "  return `").replace("`;\n  return { markHtml };\n", "`;\n")
assert PG_BASE_RETURN.count("return `<span") == 1
NOTE = "'B Corp Certification is a benchmark'"


def _tc_policy(listed=True) -> dict:
    pol = _sa_policy()
    if listed:
        pol["text_constant_modules"] = [{"module": PG, "text_constants": ["BCORP_NOTE", "BCORP_ALT"],
                                         "rationale": "fixture"}]
    return pol


def _pg_impact(sa_repo, new_text: str, listed=True, base_text: str = PG_BASE):
    r, _ = sa_repo
    _write(r, PG, base_text)
    base = _commit(r, "pages base")
    _write(r, PG, new_text)
    sha = _commit(r, "pages change")
    return gate.compute_impact(r, base, sha, _tc_policy(listed), _cases()[0])


def _pg_sub(old: str, new: str, text: str = PG_BASE) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def _assert_pg_propagates(imp, reason_part: str = ""):
    co = imp.get("content_only", {}).get(PG)
    if co is not None:
        assert co["exempt"] is False
        assert reason_part in co["reason"], co["reason"]
    assert W + "admin.js" in imp["propagated"] and "cap_admin" in imp["capabilities"]
    assert "J1-ACCOUNTS-003" in imp["required_cases"]


@pytest.mark.parametrize("old,new", [
    (NOTE, "'B Corp Certification is a globally recognised benchmark, independently verified.'"),
    ("'Certified B Corporation'", "'Certified B Corporation since 2021'"),
])
def test_text_constant_change_does_not_propagate(sa_repo, old, new):
    imp = _pg_impact(sa_repo, _pg_sub(old, new))
    assert imp["content_only"][PG]["exempt"] is True, imp["content_only"][PG]
    assert imp["propagated"] == {} and "cap_admin" not in imp["capabilities"]
    assert "cap_pages" in imp["capabilities"]  # the module's own capability stays required
    assert set(BASELINE_CASES) <= set(imp["required_cases"])


EXPLOIT = "export function q(a, s, t) { if (a) /'/.test(s) && foo() && /'/.test(t); }\n"


def test_auditor_exploit_regex_after_paren_propagates(sa_repo):
    imp = _pg_impact(sa_repo, PG_BASE + EXPLOIT.replace("foo()", "evil()"), base_text=PG_BASE + EXPLOIT)
    _assert_pg_propagates(imp, "ambiguous '/'")


@pytest.mark.parametrize("old,new,why", [
    ("'-');", "'_');", "outside a listed text constant"),                      # logic string (employerSlug)
    ("'jobs/index.html'", "'jobs/all.html'", "outside a listed text constant"),  # NAV href
    ("'Totals can exceed live roles'", "'Totals may exceed live roles'", "outside a listed text constant"),
    ('<span class="bcorp"', '<a class="bcorp"', "outside a listed text constant"),  # template static text
    (NOTE, "'B Corp <b>certified</b>'", "not plain text"),
    (NOTE, "'B Corp &amp; friends'", "not plain text"),
    (NOTE, "'B Corp \\u003cscript'", "not plain text"),
    (NOTE, "'see javascript:void'", "not plain text"),
    ("const BCORP_NOTE =", "export const BCORP_NOTE =", "used other than"),
    ("const BCORP_NOTE = 'B Corp Certification is a benchmark';",
     "const BCORP_NOTE = 'B Corp Certification is a benchmark' + OTHER_NOTE;", "used other than"),
])
def test_non_text_constant_change_propagates(sa_repo, old, new, why):
    _assert_pg_propagates(_pg_impact(sa_repo, _pg_sub(old, new)), why)


@pytest.mark.parametrize("use,why", [
    ("export const isB = (x) => x === BCORP_NOTE;\n", "used other than"),
    ("export const n = BCORP_NOTE.length;\n", "used other than"),
    ("export const t2 = (f) => f`${BCORP_NOTE}`;\n", "tagged, compared or indexed"),
    ("export const c2 = (x) => `${BCORP_NOTE}` === x;\n", "tagged, compared or indexed"),
    ("export function f2() { const BCORP_NOTE = 'x'; return BCORP_NOTE; }\n", "used other than"),
])
def test_listed_constant_used_as_logic_propagates(sa_repo, use, why):
    base = PG_BASE + use
    imp = _pg_impact(sa_repo, _pg_sub(NOTE, "'B Corp reworded'", base), base_text=base)
    _assert_pg_propagates(imp, why)


@pytest.mark.parametrize("bad", ["const s = 'unterminated;\n", "const t = `open ${x;\n", "const u = 'a\nb';\n"])
def test_tokenizer_failure_propagates(sa_repo, bad):
    _assert_pg_propagates(_pg_impact(sa_repo, PG_BASE + bad), "tokeniz")


def test_unlisted_code_module_propagates(sa_repo):
    imp = _pg_impact(sa_repo, _pg_sub(NOTE, "'B Corp reworded'"), listed=False)
    assert PG not in imp.get("content_only", {})
    _assert_pg_propagates(imp)


def test_real_policy_lists_only_pages_js_bcorp_constants():
    ent = REAL_POLICY["text_constant_modules"]
    assert [e["module"] for e in ent] == [W + "render/pages.js"]
    assert ent[0]["text_constants"] == ["BCORP_NOTE", "BCORP_ALT"] and ent[0]["rationale"]
    assert "literal_only_code_modules" not in REAL_POLICY


def test_real_pages_js_tokenizes_and_declares_the_constants():
    src = (REPO / W / "render/pages.js").read_text(encoding="utf-8")
    decls = gate._text_const_decls(gate._js_tokens(src), {"BCORP_NOTE", "BCORP_ALT"})
    assert sorted(decls.values()) == ["BCORP_ALT", "BCORP_NOTE"], decls


# ── text constants: every use must sit in a safe HTML context (round-2 audit MEDIUM) ─────────────────────────────
# Each use of a listed constant must be element text between tags, or the quoted value of an allowlisted attribute
# (alt, title, aria-label), in a template that is a whole statement value (`IDENT = `...`;` or `return `...`;`)
# outside any call, `new`, argument list or other template. Anything else fails closed: the module propagates.

EVIL = "'x onerror=alert(1)'"


def _assigned(use: str) -> str:
    """`return `...`;` rewritten as the holder shape (`let v = ''; v = `...`; return { v };`), so a fixture written to
    reach an HTML-context check still reaches it now that a returned template fails closed on position."""
    out, n = re.subn(r"return (`.*`)( \+ x)?;", lambda m: f"let v = '';\n  v = {m.group(1)}{m.group(2) or ''};\n"
                     "  return { v };", use, count=1)
    assert n == 1, use
    return out


def _tc_use_impact(sa_repo, use: str, new_value: str = EVIL):
    base = PG_BASE + use
    return _pg_impact(sa_repo, _pg_sub(NOTE, new_value, base), base_text=base)


@pytest.mark.parametrize("use,why", [
    # templates inside a call, `new`, argument list or array (the enclosure check)
    ("export function e1(fn) { fn(() => { return `<b>${BCORP_NOTE}</b>`; }); }\n", "inside a call"),
    ("export function e2() { setTimeout(function () { return `<b>${BCORP_NOTE}</b>`; }, 0); }\n", "inside a call"),
    ("export function e3() { return [function () { return `<b>${BCORP_NOTE}</b>`; }]; }\n", "inside a call"),
    ("export function e4() { new Promise(() => { return `<b>${BCORP_NOTE}</b>`; }); }\n", "inside a call"),
    ("export function e5() { return `<p>${`<b>${BCORP_NOTE}</b>`}</p>`; }\n", "another template"),
    # a template opening directly after ( or as a call argument: eval, fn, new Function, setTimeout (enclosure)
    ("export function p1() { eval(`<b>${BCORP_NOTE}</b>`); }\n", "inside a call"),
    ("export function p2(fn) { fn(`<b>${BCORP_NOTE}</b>`); }\n", "inside a call"),
    ("export const p3 = () => new Function(`<b>${BCORP_NOTE}</b>`);\n", "inside a call"),
    ("export function p4() { setTimeout(`<b>${BCORP_NOTE}</b>`, 0); }\n", "inside a call"),
    ("export function p5() { return (`<b>${BCORP_NOTE}</b>`); }\n", "inside a call"),
    ("export function p6(fn) { fn(1, `<b>${BCORP_NOTE}</b>`); }\n", "inside a call"),
    # template position: only `IDENT = `...`;` (not exported) or `return `...`;`
    ("export const p7 = () => `<b>${BCORP_NOTE}</b>`;\n", "opens after '=>'"),
    ("export function p8(el) { el.innerHTML = `<b>${BCORP_NOTE}</b>`; }\n", "plain identifier"),
    ("export const p9 = `<b>${BCORP_NOTE}</b>`;\n", "exported"),
    (_assigned("export function p10(x) { return `<b>${BCORP_NOTE}</b>` + x; }\n"), "followed by '+'"),
    # HTML position inside the template
    (_assigned("export function h1() { return `<img alt=${BCORP_NOTE}>`; }\n"), "HTML state 'bval'"),
    (_assigned("export function h2() { return `<img ${BCORP_NOTE}>`; }\n"), "HTML state 'battr'"),
    (_assigned("export function h3() { return `<img data-${BCORP_NOTE}=\"1\">`; }\n"), "HTML state 'attr'"),
    (_assigned("export function h4() { return `<${BCORP_NOTE}>x</b>`; }\n"), "HTML state 'open'"),
    (_assigned("export function h5() { return `<img src=\"x\" onerror=\"${BCORP_NOTE}\">`; }\n"), "'onerror' is not on"),
    (_assigned("export function h6() { return `<a href=\"${BCORP_NOTE}\">x</a>`; }\n"), "'href' is not on"),
    (_assigned("export function h7() { return `<img src=\"${BCORP_NOTE}\">`; }\n"), "'src' is not on"),
    (_assigned("export function h8() { return `<form action=\"${BCORP_NOTE}\"></form>`; }\n"), "'action' is not on"),
    (_assigned("export function h9() { return `<button formaction='${BCORP_NOTE}'></button>`; }\n"), "'formaction' is not on"),
    (_assigned("export function h10() { return `<b style=\"${BCORP_NOTE}\"></b>`; }\n"), "'style' is not on"),
    (_assigned("export function h11() { return `<i srcdoc=\"${BCORP_NOTE}\"></i>`; }\n"), "'srcdoc' is not on"),
    (_assigned("export function h12() { return `<object data=\"${BCORP_NOTE}\"></object>`; }\n"), "'data' is not on"),
    (_assigned("export function h13() { return `<script>${BCORP_NOTE}</script>`; }\n"), "follows a <script>"),
    (_assigned("export function h14() { return `<style>${BCORP_NOTE}</style>`; }\n"), "follows a <style>"),
    (_assigned("export function h15() { return `<svg><desc>${BCORP_NOTE}</desc></svg>`; }\n"), "follows a <svg>"),
    (_assigned("export function h16() { return `<textarea>${BCORP_NOTE}</textarea>`; }\n"), "follows a <textarea>"),
    ("export function h17() { const s = `${BCORP_NOTE}`; return s; }\n", "no tag before it"),
    ("export function h18() { const s = `${BCORP_NOTE}<b></b>`; return s; }\n", "no tag before it"),
    (_assigned("export function h19() { return `<p>${BCORP_NOTE}`; }\n"), "does not close"),
    (_assigned("export function h20() { return `<p title=\"${BCORP_NOTE}`; }\n"), "does not close"),
    (_assigned("export function h21() { return `<p></p><!-- ${BCORP_NOTE} --><p></p>`; }\n"), "cannot classify"),
    (_assigned("export function h22() { return `<p>\\n${BCORP_NOTE}</p>`; }\n"), "backslash"),
    (_assigned("export function h23(attrs) { return `<img ${attrs} title=\"${BCORP_NOTE}\">`; }\n"), "another interpolation"),
    # the constant used outside a template
    ("export const o1 = 'B: ' + BCORP_NOTE;\n", "used other than"),
    ("export const o2 = { [BCORP_NOTE]: 1 };\n", "used other than"),
    ("export const o3 = { BCORP_NOTE: 1 };\n", "used other than"),
    ("export function o4(f) { return f(BCORP_NOTE); }\n", "used other than"),
    ("export function o5() { return BCORP_NOTE; }\n", "used other than"),
    ("export { BCORP_NOTE };\n", "used other than"),
    ("export const o7 = (x) => x !== BCORP_NOTE;\n", "used other than"),
    ("export function o8() { return `<p>${BCORP_NOTE + 'x'}</p>`; }\n", "used other than"),
])
def test_text_constant_unsafe_use_fails_closed(sa_repo, use, why):
    _assert_pg_propagates(_tc_use_impact(sa_repo, use), why)


@pytest.mark.parametrize("value", ["'a ${b} c'", "'a \\\\ b'", "'say \"hi\"'", "'it\\'s'", "'a ` b'", "'a > b'"])
def test_text_constant_value_with_template_or_quote_chars_fails_closed(sa_repo, value):
    _assert_pg_propagates(_pg_impact(sa_repo, _pg_sub(NOTE, value)), "not plain text")


# the real render/pages.js shape (lines ~86-88 at HEAD): quoted title/alt/aria-label values and <span> element text
REAL_USE = (
    "export function brand(root, BRIEF, BCORP_URL) {\n"
    "  let bcorp = '';\n  let hdrBcorp = '';\n  let bcorpFooter = '';\n"
    "  if (BRIEF.b_corp && BRIEF.bcorp_size) {\n"
    "    const [w, h] = BRIEF.bcorp_size;\n"
    "    bcorp = `<img class=\"bcorp\" src=\"${root}assets/logos/b-corp-logo.svg\" alt=\"${BCORP_ALT}\" "
    "title=\"${BCORP_NOTE}\" width=\"${w}\" height=\"${h}\" loading=\"lazy\">`;\n"
    "    hdrBcorp = `<a class=\"hdr__bcorp\" href=\"${BCORP_URL}\" target=\"_blank\" rel=\"noopener\" "
    "title=\"${BCORP_NOTE}\" aria-label=\"${BCORP_ALT} (opens bcorporation.net in a new tab)\"><img "
    "src=\"${root}assets/logos/b-corp-logo.svg\" alt=\"${BCORP_ALT}\" width=\"${w}\" height=\"${h}\"></a>`;\n"
    "    bcorpFooter = `<p class=\"bcorp-line bcorp-line--footer\">${bcorp}<span>${BCORP_NOTE}</span></p>`;\n"
    "  }\n  return { page: 1, bcorp, hdr_bcorp: hdrBcorp, bcorp_footer: bcorpFooter, year: 2026 };\n}\n"
)


@pytest.mark.parametrize("old,new", [
    (NOTE, "'B Corp Certification is a globally recognised benchmark for social and environmental performance.'"),
    ("'Certified B Corporation'", "'Certified B Corporation (since 2021)'"),
    (NOTE, EVIL),  # inert inside a quoted title value and <span> text: quoting is what makes it safe
])
def test_real_pages_js_usage_still_exempt(sa_repo, old, new):
    base = PG_BASE + REAL_USE
    imp = _pg_impact(sa_repo, _pg_sub(old, new, base), base_text=base)
    assert imp["content_only"][PG]["exempt"] is True, imp["content_only"][PG]
    assert imp["propagated"] == {} and "cap_admin" not in imp["capabilities"]


@pytest.mark.parametrize("use", [
    "export function s1() { return `<p class=\"x\">${BCORP_NOTE}</p>`; }\n",
    "export function s2() { return `<abbr title='${BCORP_NOTE}'>B</abbr>`; }\n",
    "export function s3() { return `<br/><em>${BCORP_NOTE}</em>`; }\n",
])
def test_text_constant_safe_contexts_returned_now_fail_closed(sa_repo, use):
    # round 4: the same safe HTML contexts, but `return`ed: the caller may compare or index the string unseen
    _assert_pg_propagates(_tc_use_impact(sa_repo, use, "'B Corp reworded'"), "opens after 'return'")


@pytest.mark.parametrize("use", [
    _assigned("export function s1() { return `<p class=\"x\">${BCORP_NOTE}</p>`; }\n"),
    _assigned("export function s2() { return `<abbr title='${BCORP_NOTE}'>B</abbr>`; }\n"),
    _assigned("export function s3() { return `<br/><em>${BCORP_NOTE}</em>`; }\n"),
])
def test_text_constant_safe_contexts_stay_exempt(sa_repo, use):
    imp = _tc_use_impact(sa_repo, use, "'B Corp reworded'")
    assert imp["content_only"][PG]["exempt"] is True, imp["content_only"][PG]
    assert imp["propagated"] == {}


def test_text_constant_returned_template_bypass_fails_closed(sa_repo):
    # round-4 bypass (a): a returned template, then read as a string by the caller
    use = ("export function f() { return `<p>${BCORP_NOTE}</p>`; }\n"
           "export const g = () => f().includes('B Corp');\n")
    _assert_pg_propagates(_tc_use_impact(sa_repo, use), "opens after 'return'")


def test_text_constant_old_return_shaped_mark_fails_closed(sa_repo):
    imp = _pg_impact(sa_repo, _pg_sub(NOTE, "'B Corp reworded'", PG_BASE_RETURN), base_text=PG_BASE_RETURN)
    _assert_pg_propagates(imp, "opens after 'return'")


def test_real_pages_js_every_use_is_in_a_safe_context():
    src = (REPO / W / "render/pages.js").read_text(encoding="utf-8")
    assert src.count("${BCORP_NOTE}") == 3 and src.count("${BCORP_ALT}") == 3
    decls = gate._text_const_decls(gate._js_tokens(src), {"BCORP_NOTE", "BCORP_ALT"})
    assert isinstance(decls, dict), decls
    holders, keys, _ = gate._text_const_sink_keys(gate._js_tokens(src), {"BCORP_NOTE", "BCORP_ALT"})
    assert holders == {"bcorp", "hdrBcorp", "bcorpFooter"} and keys == {"bcorp", "hdr_bcorp", "bcorp_footer"}


# ── text constants: the holding variable is followed (round-3 audit HIGH 1) and no lookup by name (HIGH 2) ─────────
# Every IDENT assigned a template that interpolates a listed constant (a "holder") is declared once with let/const,
# assigned only templates or '', and otherwise appears only as a property value of the object literal a `return`
# yields, or as a whole ${holder} in another safe template (which makes that IDENT a holder too). eval / Function /
# with / globalThis / window[ / self[ / this[ / import( and any string naming a constant or holder fail closed.

def _holder_fn(name: str, misuse: str, ret: str = "return { x };") -> str:
    return (f"export function {name}(c, f, g) {{\n  let x = '';\n  x = `<p>${{BCORP_NOTE}}</p>`;\n  {misuse}\n"
            f"  {ret}\n}}\n")


@pytest.mark.parametrize("use,why", [
    (_holder_fn("b1", "if (x.includes('hello')) return 1;"), "holder x used outside"),
    (_holder_fn("b2", "if (x.length > 12) return 2;"), "holder x used outside"),
    (_holder_fn("b3", "const j = JSON.parse(x.slice(3, -4));"), "holder x used outside"),
    (_holder_fn("b5", "f(x);"), "holder x used outside"),
    (_holder_fn("b6", "if (x === 'a') return 0;"), "holder x used outside"),
    (_holder_fn("b7", "", "return x;"), "holder x used outside"),
    (_holder_fn("b8", "g(c ? 0 : x, 1);"), "holder x used outside"),
    (_holder_fn("b8b", "", "return { a: c ? 0 : x };"), "holder x used outside"),
    (_holder_fn("b9", "", "return [x];"), "holder x used outside"),
    (_holder_fn("b10", "const y = { x };", "return y;"), "holder x used outside"),
    (_holder_fn("b11", "", "return { x }.x.length;"), "holder x used outside"),
    (_holder_fn("b11b", "", "return { x }[c];"), "holder x used outside"),
    (_holder_fn("b12", "const z = x;"), "holder x used outside"),
    (_holder_fn("b13", "f(function () { return { x }; });"), "holder x used outside"),
    (_holder_fn("b14", "", "return `<b>${x}</b>`;"), "opens after 'return'"),
    (_holder_fn("b15", "x = 'a' + c;"), "assigned something other than"),
    (_holder_fn("b16", "let w = '';\n  w = `<p>${x}</p>`;", "return { x, n: w.length };"), "holder w used outside"),
    ("x = `<p>${BCORP_NOTE}</p>`;\nexport function b17() { return { x }; }\n", "not declared exactly once"),
    ("export function b18() { let x = '';\n  x = `<p>${BCORP_NOTE}</p>`;\n  { let x = ''; }\n  return { x };\n}\n",
     "not declared exactly once"),
    ("export let x = '';\nx = `<p>${BCORP_NOTE}</p>`;\nexport function b19() { return { x }; }\n",
     "declaration is not a non-exported"),
])
def test_text_constant_holder_misuse_fails_closed(sa_repo, use, why):
    _assert_pg_propagates(_tc_use_impact(sa_repo, use), why)


@pytest.mark.parametrize("use,why", [
    ("export function d1() { return eval('BCORP_NOTE'); }\n", "'eval'"),
    ("export const d2 = () => Function('return 1')();\n", "'Function'"),
    ("export function d3(o) { with (o) { return 1; } }\n", "'with'"),
    ("export const d4 = () => globalThis;\n", "'globalThis'"),
    ("export const d5 = (k) => window[k];\n", "indexes 'window'"),
    ("export const d6 = (k) => self[k];\n", "indexes 'self'"),
    ("export function d7(k) { return this?.[k]; }\n", "indexes 'this'"),
    ("export const d8 = (m) => import(m);\n", "dynamic import()"),
    ("export const K = 'BCORP_NOTE';\n", "a string literal names BCORP_NOTE"),
    ("export const K2 = `${1}BCORP_ALT`;\n", "a string literal names BCORP_ALT"),
])
def test_text_constant_dynamic_lookup_fails_closed(sa_repo, use, why):
    _assert_pg_propagates(_tc_use_impact(sa_repo, use), why)


def test_text_constant_holder_named_in_a_string_fails_closed(sa_repo):
    use = REAL_USE + "export const K = (o) => o['bcorp'];\n"
    _assert_pg_propagates(_tc_use_impact(sa_repo, use), "names holder bcorp")


def test_text_constant_real_shape_holders_stay_exempt(sa_repo):
    # render/pages.js shellCtx: bcorp / hdrBcorp / bcorpFooter (bcorp also as ${bcorp} in bcorpFooter's template),
    # returned as `bcorp,` shorthand and `hdr_bcorp: hdrBcorp,` / `bcorp_footer: bcorpFooter,` property values.
    imp = _tc_use_impact(sa_repo, REAL_USE)
    assert imp["content_only"][PG]["exempt"] is True, imp["content_only"][PG]
    assert imp["propagated"] == {} and "cap_admin" not in imp["capabilities"]
    toks = gate._js_tokens(PG_BASE + REAL_USE)
    nz = [k for k, tk in enumerate(toks) if tk[0] != "nl"]
    assert gate._text_const_all_holders(toks, nz, {k: x for x, k in enumerate(nz)}, {"bcorp", "hdrBcorp"}) == {
        "bcorp", "hdrBcorp", "bcorpFooter"}

# ── site_assets TEMPLATES unsafe markup and the two surviving mutations (audit finding 4) ──────────────────────────

@pytest.mark.parametrize("markup,why", [
    ('<meta http-equiv="refresh" content="0;url=https://x.example/">', "<meta"),
    ('<base href="https://x.example/">', "<base"),
    ('<object data="x.swf"></object>', "<object"),
    ('<embed src="x.swf">', "<embed"),
    ('<iframe src="https://x.example/"></iframe>', "<iframe"),
    ('<div srcdoc="x"></div>', "srcdoc"),
    ('<form action="https://x.example/"></form>', "<form"),
    ('<a href="javascript:x()">x</a>', "javascript:"),
    ('<b onclick="x()">x</b>', "on*= handler"),
])
def test_template_adding_unsafe_markup_propagates(sa_repo, markup, why):
    _assert_propagates(_sa_impact(sa_repo, _sa_text(_footer("Old Ltd", "New Ltd " + markup))), why)


def test_template_script_swap_between_templates_propagates(sa_repo):
    # Same per-template counts and the same global script set, but each page now runs the other page's script.
    base_tpl = {"_shell": "<body>{{content}}<script>a()</script></body>", "job": "<h1>{{title}}</h1><script>b()</script>"}
    r, _ = sa_repo
    _write(r, SA, _sa_text(base_tpl))
    _commit(r, "two scripts")
    swapped = {"_shell": "<body>{{content}}<script>b()</script></body>", "job": "<h1>{{title}}</h1><script>a()</script>"}
    r2 = (r, _git(r, "rev-parse", "HEAD"))
    _assert_propagates(_sa_impact(r2, _sa_text(swapped)), "inline <script> tags differ")


def test_social_change_without_policy_path_exact_reason(sa_repo):
    pol = _sa_policy()
    del pol["content_only_data_modules"][SA]["url_list_paths"]
    imp = _sa_impact(sa_repo, _sa_text(shell=_shell_with(social=SOC_NEW)), policy=pol)
    assert imp["content_only"][SA]["reason"] == "non-content export SHELL changed"


def test_non_dict_shell_with_url_path_propagates(sa_repo):
    r, _ = sa_repo
    _write(r, SA, _sa_text(shell=["https://a.example/", "https://b.example/"]))
    r2 = (r, _commit(r, "list shell"))
    # same members, new order: only the non-dict guard stops this reaching per-site indexing
    imp = _sa_impact(r2, _sa_text(shell=["https://b.example/", "https://a.example/"]))
    _assert_propagates(imp, "non-content export SHELL changed")


# ── text constants: the holders' object keys are read only as TEMPLATES placeholders (round-4 bypass b) ─────────────
# shellCtx returns the holders as `bcorp`, `hdr_bcorp`, `bcorp_footer`. Any read of those keys outside a {{key}}
# placeholder in site_assets TEMPLATES (property access, ['key'], destructuring, an `if`, another module) fails closed,
# as does a changed module that substitutes {{...}} placeholders. Probes sit in admin.js / other.js (unchanged unless
# stated), so the holder and string checks inside pages.js cannot be what catches them.

ADMIN_HEAD = "import { p } from './pages.js';\n"
SINK_TPL = {
    "_shell": ("<html><body><header>{{hdr_bcorp}}</header>{{content}}<footer>{{bcorp_footer}}"
               "<p class=\"bcorp-line\">{{bcorp}}</p><i class=\"bcorp\"></i></footer><script>theme()</script></body></html>"),
    "job": "<h1>{{title}}</h1>",
}
RENDER_JS = ("export function render(t, c) {\n"
             "  return t.replace(/\\{\\{([a-zA-Z0-9_:]+)\\}\\}/g, (m, k) => c[k]);\n}\n")


def _tc_sink_impact(sa_repo, files: dict | None = None, sha_files: dict | None = None, tpl=None, shell=None,
                    pages_extra: str = ""):
    r, _ = sa_repo
    _write(r, SA, _sa_text(SINK_TPL if tpl is None else tpl, shell))
    for f, t in (files or {}).items():
        _write(r, W + f, t)
    base = PG_BASE + REAL_USE + pages_extra
    _write(r, PG, base)
    b = _commit(r, "sink base")
    _write(r, PG, _pg_sub(NOTE, "'B Corp reworded'", base))
    for f, t in (sha_files or {}).items():
        _write(r, W + f, t)
    sha = _commit(r, "sink change")
    return gate.compute_impact(r, b, sha, _tc_policy(), _cases()[0])


@pytest.mark.parametrize("files,why", [
    ({"admin.js": ADMIN_HEAD + "export const k1 = (c) => c.bcorp.length > 3;\n"}, "key bcorp read in"),
    ({"admin.js": ADMIN_HEAD + "export const k2 = (c) => c['hdr_bcorp'];\n"}, "key hdr_bcorp named by a string"),
    ({"admin.js": ADMIN_HEAD + "export const k3 = ({ bcorp_footer }) => bcorp_footer;\n"}, "key bcorp_footer read"),
    ({"admin.js": ADMIN_HEAD + "export function k4(c) { if (c.hdr_bcorp) return 1; return 0; }\n"},
     "key hdr_bcorp read in"),
    ({"other.js": "export const k5 = (c) => c?.bcorp_footer;\n"}, "key bcorp_footer read in"),
    ({"admin.js": ADMIN_HEAD + "export const k6 = (c) => c['\\x62corp'];\n"}, "key bcorp named by a string"),
    ({"admin.js": ADMIN_HEAD + "export const k7 = (r, c) => r('<p>{{bcorp}}</p>', c);\n"},
     "placeholder outside site_assets TEMPLATES"),
    ({"admin.js": ADMIN_HEAD + "const x = 1 / 2 / 3; export const k8 = (c) => c.bcorp;\n"}, "does not tokenize"),
])
def test_text_constant_key_sink_read_fails_closed(sa_repo, files, why):
    _assert_pg_propagates(_tc_sink_impact(sa_repo, files), why)


def test_text_constant_key_sink_in_pages_js_fails_closed(sa_repo):
    imp = _tc_sink_impact(sa_repo, pages_extra="export const k9 = (c) => c.hdr_bcorp;\n")
    _assert_pg_propagates(imp, "key hdr_bcorp used in")


@pytest.mark.parametrize("tpl,shell,why", [
    ({**SINK_TPL, "bcorp": "<b>x</b>"}, None, "key bcorp is a key in site_assets"),
    (None, {**SA_SHELL, "ie": {**SA_SHELL["ie"], "x": "{{hdr_bcorp}}"}}, "placeholder outside site_assets TEMPLATES"),
    (None, {**SA_SHELL, "ie": {**SA_SHELL["ie"], "x": "bcorp_footer"}}, "key bcorp_footer named by a string"),
])
def test_text_constant_key_sink_site_assets_fails_closed(sa_repo, tpl, shell, why):
    _assert_pg_propagates(_tc_sink_impact(sa_repo, tpl=tpl, shell=shell), why)


def test_text_constant_key_sink_changed_renderer_fails_closed(sa_repo):
    imp = _tc_sink_impact(sa_repo, {"other.js": RENDER_JS},
                          {"other.js": RENDER_JS.replace("c[k]", "String(c[k]).slice(0, 9)")})
    _assert_pg_propagates(imp, "the renderer is not provably plain")


def test_text_constant_key_sink_real_shape_stays_exempt(sa_repo):
    # REAL_USE returns the three keys; TEMPLATES reads them only as {{key}} (class="bcorp" / bcorp-line are markup);
    # an unchanged renderer module and markup text naming bcorp elsewhere are fine.
    files = {"other.js": RENDER_JS,
             "admin.js": ADMIN_HEAD + "export const badge = () => `<i class=\"bcorp bcorp-line\"></i>`;\n"}
    imp = _tc_sink_impact(sa_repo, files)
    assert imp["content_only"][PG]["exempt"] is True, imp["content_only"][PG]
    assert imp["propagated"] == {} and "cap_admin" not in imp["capabilities"]
    assert "{{bcorp}}" in imp["content_only"][PG]["evidence"] or "placeholder" in imp["content_only"][PG]["evidence"]


def test_listed_test_never_on_release_line_does_not_block(repo):
    pol = _policy()
    pol["capabilities"]["tool"]["tests"] = list(pol["capabilities"]["tool"]["tests"]) + ["t/main_only.test.mjs"]

    def tool(r):
        _write(r, "deploy/x.py", "x = 1\n")
        return _commit(r, "tool")

    *_, imp = _setup(repo, tool, policy=pol)
    assert imp["verdict"] == "PASS", imp["blocking"]
    assert imp["capabilities"]["tool"]["tests_off_release_line"] == ["t/main_only.test.mjs"]


def test_all_listed_tests_off_release_line_blocks(repo):
    pol = _policy()
    pol["capabilities"]["tool"]["tests"] = ["t/main_only.test.mjs"]

    def tool(r):
        _write(r, "deploy/x.py", "x = 1\n")
        return _commit(r, "tool")

    *_, imp = _setup(repo, tool, policy=pol)
    assert imp["verdict"] == "FAIL"
    assert any("no vouching test on this release line" in b for b in imp["blocking"])


# ── release.py promote: same inputs and same blocking verdict as the workflow's evidence step ─────────────────────


def _scope_mod():
    import importlib.util

    spec = importlib.util.spec_from_file_location("rsg_for_test", CODE / "release_scope_gate.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rsg_for_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def _judge_args(tmp_path, monkeypatch, problems, sha=None, report="ok", classes=("failed",)):
    import datetime as _dt

    mod = _scope_mod()
    sha = sha or mod.DEFERRED_SHA
    seen = {}

    class Gate:
        __file__ = str(CODE / "deploy" / "release_count_gate.py")

        @staticmethod
        def run_check_maintenance(*a, **k):
            seen.update(k)
            return {
                "gate": "staging_evidence_maintenance", "sha": sha, "verdict": "FAIL", "classes": list(classes),
                "problems": list(problems), "run_id": "cd-staging-1-1", "counts": {}, "cases_total": 97,
                "evaluated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
            }

    monkeypatch.setitem(sys.modules, "release_count_gate", Gate)
    a = _boot_args(tmp_path, _health(), lkg={"sha": "b" * 40})
    a.sha = sha
    if report:
        a.release_scope_report = tmp_path / "rel.json"
        body = json.dumps({"gate": "greenjobs_release_scope", "sha": sha, "verdict": "PASS"}) if report == "ok" else report
        a.release_scope_report.write_text(body, encoding="utf-8")
    return a, seen, mod


DEFERRED_LINE = "[failed] J1-SIGNIN-007 required: FAIL"


def test_promote_gate_forwards_the_workflow_inputs(tmp_path, monkeypatch):
    a, seen, _ = _judge_args(tmp_path, monkeypatch, ["[impact] x"], report=None)
    a.trusted_ci, a.tooling_sha, a.tooling_repo, a.run_prefix = tmp_path / "t.json", "d" * 40, tmp_path, "cd-staging-1-"
    with pytest.raises(release.GateError):
        release.enforce_release_gate(a)
    assert seen["trusted_path"] == tmp_path / "t.json" and seen["tooling_sha"] == "d" * 40
    assert seen["tooling_repo"] == tmp_path and seen["run_prefix"] == "cd-staging-1-"


def test_promote_gate_deferred_only_is_excepted_not_passed(tmp_path, monkeypatch, capsys):
    a, _, mod = _judge_args(tmp_path, monkeypatch, [DEFERRED_LINE])
    assert mod.deferred_case(DEFERRED_LINE, mod.DEFERRED_SHA)
    release.enforce_release_gate(a)
    out = capsys.readouterr().out
    assert "EXCEPTED" in out and "not passed" in out and "maintenance gate PASS" not in out


@pytest.mark.parametrize("extra", ["[impact] capability ci_config changed", "[ci] required CI job(s) not success",
                                   "[failed] J1-SIGNIN-001 NOT_AUTOMATED and not COVERED_BY_TEST", "[stale] old"])
def test_promote_gate_any_other_problem_still_blocks(tmp_path, monkeypatch, extra):
    a, _, _ = _judge_args(tmp_path, monkeypatch, [DEFERRED_LINE, extra])
    with pytest.raises(release.GateError):
        release.enforce_release_gate(a)


def test_promote_gate_without_report_blocks_as_before(tmp_path, monkeypatch):
    a, _, _ = _judge_args(tmp_path, monkeypatch, [DEFERRED_LINE], report=None)
    with pytest.raises(release.GateError):
        release.enforce_release_gate(a)


@pytest.mark.parametrize("report", ["not json", "[]", json.dumps({"gate": "greenjobs_release_scope", "sha": "f" * 40, "verdict": "PASS"}),
                                    json.dumps({"gate": "greenjobs_release_scope", "sha": "0257fcc43531ca6bdfcdde117d567376c73e78c5", "verdict": "FAIL"})])
def test_promote_gate_bad_release_report_blocks(tmp_path, monkeypatch, report):
    a, _, _ = _judge_args(tmp_path, monkeypatch, [DEFERRED_LINE], report=report)
    with pytest.raises(release.GateError):
        release.enforce_release_gate(a)


def test_promote_gate_deferral_is_bound_to_the_one_sha(tmp_path, monkeypatch):
    a, _, _ = _judge_args(tmp_path, monkeypatch, [DEFERRED_LINE], sha="e" * 40)
    with pytest.raises(release.GateError):
        release.enforce_release_gate(a)
