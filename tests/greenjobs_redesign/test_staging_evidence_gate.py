"""Staging-evidence promote gate (pre_deploy / production_only split, operator 15 Dec): every rejection class fires,
a complete fresh evidence doc passes, the 97-case registry carries a phase on every case, and release.py promote
refuses (exit 3, Release.promote never reached) unless the gate passes. Offline: no network, no Cloudflare."""

from __future__ import annotations

import copy
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(CODE / "deploy"))
import release  # noqa: E402
import release_count_gate as gate  # noqa: E402

CASES = REPO / "tests" / "greenjobs_matrix" / "cases.json"
SHA = "a" * 40
ENV = "staging-gj"
RUN = "cd-staging-1"
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.timezone.utc)
ART = {"identity": "f" * 64}


def _real():
    return gate._cases(CASES)


def _passable():
    """The real registry made satisfiable: production_only cases get a post-deploy runner and OPEN status, every
    held status becomes OPEN. Used only to prove the gate CAN pass; the real registry cannot today (see below)."""
    cases, _ = _real()
    cases = copy.deepcopy(cases)
    for c in cases:
        c["matrix_status"] = "OPEN"
        if c["phase"] == "production_only":
            c["needs"] = "live_ro"
    return cases, "c" * 64


def _ev(cases, cases_sha, status="PASS", **kw):
    m = {"meta": {"run_id": RUN, "env": ENV, "cases_sha256": cases_sha, "needs": "live_ro"},
         "rows": [{"case_id": c["id"], "site": s, "status": status} for c in cases for s in c["sites"]]}
    return gate.build_evidence([m], SHA, ENV, RUN, cases, cases_sha, ART, now=NOW - dt.timedelta(hours=1)) | kw


def _check(ev, cases, cases_sha, **kw):
    a = {"sha": SHA, "env": ENV, "artifact": ART, "max_age_h": 24, "now": NOW} | kw
    return gate.check_evidence(ev, a["sha"], a["env"], cases, cases_sha, a["artifact"], a["max_age_h"], a["now"])


def test_all_97_cases_have_a_phase_and_reason():
    cases, _ = _real()
    assert len(cases) == 107 and len({c["id"] for c in cases}) == 107
    assert all(c.get("phase") in gate.PHASES and str(c.get("phase_reason", "")).strip() for c in cases)
    assert len(gate.phase_ids(cases, "pre_deploy")) + len(gate.phase_ids(cases, "production_only")) == 107
    # 15 Dec review: J2-SIGNIN-002 moved to pre_deploy (staging seed accounts reproduce each pattern) -> 93 / 4
    assert len(gate.phase_ids(cases, "pre_deploy")) == 103 and len(gate.phase_ids(cases, "production_only")) == 4
    by_id = {c["id"]: c for c in cases}
    assert by_id["J2-SIGNIN-002"]["phase"] == "pre_deploy"
    # J1-SIGNIN-006: the 4 Dec expected-fail (Access OTP mail intermittent) was re-checked on 15 Dec and is obsolete
    # (OTP sign-in passed live 4, 9 and 11 Dec; apex hosts gated by the same Access app). It is OPEN, not held, and
    # stays production_only: it still needs its post-deploy run, so it is still never a free PASS.
    assert by_id["J1-SIGNIN-006"]["matrix_status"] == "OPEN"
    assert gate.held_status(by_id["J1-SIGNIN-006"]) is None
    assert by_id["J1-SIGNIN-006"]["phase"] == "production_only"


def test_valid_evidence_passes():
    cases, sha = _passable()
    rep = _check(_ev(cases, sha), cases, sha)
    assert rep["verdict"] == "PASS" and rep["classes"] == [], rep["problems"]
    assert rep["pre_deploy_pass"] == rep["phase_counts"]["pre_deploy"]


def test_missing():
    cases, sha = _passable()
    rep = _check(None, cases, sha)
    assert rep["classes"] == ["missing"]
    assert _check({"kind": "other"}, cases, sha)["classes"] == ["missing"]


def test_failed():
    cases, sha = _passable()
    ev = _ev(cases, sha)
    first = gate.phase_ids(cases, "pre_deploy")[0]
    ev["cases"][first]["sites"]["ie"] = "FAIL"
    ev["cases"][first]["status"] = "FAIL"
    assert _check(ev, cases, sha)["classes"] == ["failed"]
    # a forged PASS over a failing site row is still a failure
    ev["cases"][first]["status"] = "PASS"
    assert _check(ev, cases, sha)["classes"] == ["failed"]


@pytest.mark.parametrize("status", ["BLOCKED", "NOT_AUTOMATED"])
def test_not_pass_is_failed(status):
    cases, sha = _passable()
    rep = _check(_ev(cases, sha, status=status), cases, sha)
    assert rep["classes"] == ["failed"] and rep["pre_deploy_pass"] == 0


def test_incomplete_absent_case():
    cases, sha = _passable()
    ev = _ev(cases, sha)
    del ev["cases"][gate.phase_ids(cases, "pre_deploy")[-1]]
    assert _check(ev, cases, sha)["classes"] == ["incomplete"]


def test_incomplete_other_registry():
    cases, sha = _passable()
    assert _check(_ev(cases, sha), cases, "d" * 64)["classes"] == ["incomplete"]


def test_stale_old_and_future():
    cases, sha = _passable()
    ev = _ev(cases, sha)
    assert _check(ev, cases, sha, now=NOW + dt.timedelta(hours=30))["classes"] == ["stale"]
    assert _check(ev, cases, sha, now=NOW - dt.timedelta(hours=2))["classes"] == ["stale"]
    assert _check(_ev(cases, sha, generated_at="never"), cases, sha)["classes"] == ["stale"]


def test_max_age_is_bounded():
    cases, sha = _passable()
    ev = _ev(cases, sha)
    # a ceiling: 10,000 h is clamped to 168 h, so 200 h old evidence is still stale
    assert _check(ev, cases, sha, max_age_h=10_000, now=NOW + dt.timedelta(hours=200))["classes"] == ["stale"]
    # a floor: 0 h is raised to 1 h, so 1 h old evidence passes
    assert _check(ev, cases, sha, max_age_h=0)["verdict"] == "PASS"


def test_wrong_sha():
    cases, sha = _passable()
    assert _check(_ev(cases, sha), cases, sha, sha="b" * 40)["classes"] == ["sha"]


def test_wrong_env():
    cases, sha = _passable()
    assert _check(_ev(cases, sha), cases, sha, env="staging")["classes"] == ["env"]
    # production is never accepted as staging evidence, even if labelled consistently
    assert _check(_ev(cases, sha, environment="production"), cases, sha, env="production")["classes"] == ["env"]


def test_wrong_artifact():
    cases, sha = _passable()
    assert _check(_ev(cases, sha), cases, sha, artifact={"identity": "0" * 64})["classes"] == ["artifact"]
    assert _check(_ev(cases, sha), cases, sha, artifact=None)["classes"] == ["artifact"]


def test_held_statuses_never_count_as_pass():
    cases, sha = _passable()
    pre = gate.phase_ids(cases, "pre_deploy")
    cases[[c["id"] for c in cases].index(pre[0])]["matrix_status"] = "NOT-BUILT"
    cases[[c["id"] for c in cases].index(pre[1])]["matrix_status"] = "EXPECTED-FAIL-ON-PROD"
    ev = _ev(cases, sha)
    for i in pre[:2]:  # forge PASS rows: the registry status still wins
        ev["cases"][i] |= {"status": "PASS", "sites": {"ie": "PASS"}}
    rep = _check(ev, cases, sha)
    assert rep["classes"] == ["failed"]
    assert rep["pre_deploy_by_status"]["NOT-BUILT"] == 1 and rep["pre_deploy_by_status"]["EXPECTED-FAIL"] == 1


def test_build_evidence_refuses_foreign_run():
    cases, sha = _passable()
    m = {"meta": {"run_id": "other", "env": ENV, "cases_sha256": sha, "needs": "live_ro"}, "rows": []}
    with pytest.raises(ValueError, match="run_id"):
        gate.build_evidence([m], SHA, ENV, RUN, cases, sha, ART)


def test_build_evidence_prefers_the_cases_own_runner():
    cases, sha = _passable()
    cid = next(c["id"] for c in cases if c["needs"] == "live_signin")
    sites = next(c["sites"] for c in cases if c["id"] == cid)
    other = {"meta": {"run_id": RUN, "env": ENV, "cases_sha256": sha, "needs": "live_ro"},
             "rows": [{"case_id": cid, "site": s, "status": "NOT_AUTOMATED"} for s in sites]}
    own = {"meta": {"run_id": RUN, "env": ENV, "cases_sha256": sha, "needs": "live_signin"},
           "rows": [{"case_id": cid, "site": s, "status": "PASS"} for s in sites]}
    for order in ([other, own], [own, other]):
        ev = gate.build_evidence(order, SHA, ENV, RUN, cases, sha, ART)
        assert ev["cases"][cid]["status"] == "PASS"


def test_real_registry_cannot_pass_today_and_says_why():
    cases, sha = _real()
    rep = _check(_ev(cases, sha), cases, sha)
    assert rep["verdict"] == "FAIL"
    assert "unverifiable" in rep["classes"] and "failed" in rep["classes"]
    assert rep["pre_deploy_without_runner"]
    assert all(c["needs"] not in gate.RUNNER_NEEDS for c in cases if c["id"] in rep["pre_deploy_without_runner"])


def test_artifact_identity_is_stable_and_content_bound():
    a, b = gate.artifact_identity(REPO), gate.artifact_identity(REPO)
    assert a["identity"] == b["identity"] and a["worker_files"] > 0 and a["pages_files"] > 0


def test_post_deploy():
    cases, sha = _passable()
    prod = gate.phase_ids(cases, "production_only")
    m = {"meta": {"env": "live", "cases_sha256": sha}, "rows": [{"case_id": i, "site": "ie", "status": "PASS"} for i in prod]}
    assert gate.post_deploy_check(m, cases, sha)["verdict"] == "PASS"
    m["rows"][0]["status"] = "NOT_AUTOMATED"
    assert gate.post_deploy_check(m, cases, sha)["verdict"] == "FAIL"
    m["rows"][0]["status"] = "PASS"
    assert gate.post_deploy_check(m | {"meta": {"env": "staging", "cases_sha256": sha}}, cases, sha)["verdict"] == "FAIL"
    assert gate.post_deploy_check(None, cases, sha)["verdict"] == "FAIL"
    assert gate.post_deploy_check({"meta": m["meta"], "rows": m["rows"][1:]}, cases, sha)["verdict"] == "FAIL"


def test_cli_phase_ids_and_check_exit(tmp_path, capsys):
    assert gate.main(["phase-ids", "--phase", "production_only"]) == 0
    assert capsys.readouterr().out.strip().split(",") == gate.phase_ids(_real()[0], "production_only")
    assert gate.main(["check-evidence", "--sha", SHA, "--env", ENV, "--evidence-dir", str(tmp_path)]) == 1
    assert "[missing]" in capsys.readouterr().err


# --- release.py promote wiring ------------------------------------------------------------------------------
@pytest.fixture
def promote_spy(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(release.Release, "promote", lambda self, *a, **k: calls.append(a))
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path / "ev")
    monkeypatch.setattr(release, "git_sha", lambda: SHA)
    return calls


def _argv(tmp_path, ev, execute=False):
    a = ["promote", "--sha", SHA, "--ledger-dir", str(tmp_path / "led"), "--staging-env", ENV]
    if ev is not None:
        p = tmp_path / "evidence.json"
        p.write_text(json.dumps(ev), encoding="utf-8")
        a += ["--staging-evidence", str(p)]
    return a + (["--execute"] if execute else [])


def test_release_refuses_on_failed_evidence(promote_spy, tmp_path, capsys):
    cases, sha = _real()
    assert release.main(_argv(tmp_path, _ev(cases, sha))) == 3
    assert promote_spy == []
    assert "staging evidence gate FAIL" in capsys.readouterr().err


def test_release_refuses_execute_without_evidence(promote_spy, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(release, "ci_deploy_problem", lambda *a, **k: None)
    monkeypatch.setattr(release, "config_preflight", lambda *a, **k: [])
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_ENVIRONMENT", "production")
    monkeypatch.setenv("GREENJOBS_RELEASE_TARGET", "production")
    assert release.main(_argv(tmp_path, None, execute=True) + ["--authorised-by", "test"]) == 3 and promote_spy == []
    assert "[missing]" in capsys.readouterr().err


def test_release_execute_outside_ci_refused_by_ci_check_first(promote_spy, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    assert release.main(_argv(tmp_path, None, execute=True)) == 3 and promote_spy == []
    err = capsys.readouterr().err
    assert "only in GitHub Actions" in err and "staging evidence" not in err


def test_release_calls_promote_when_evidence_passes(promote_spy, tmp_path, monkeypatch):
    cases, sha = _passable()
    real = gate.run_check_evidence

    def fake(path, s, env, max_age_h=24, **kw):
        ev = json.loads(Path(path).read_text(encoding="utf-8"))
        return gate.check_evidence(ev, s, env, cases, sha, ART, max_age_h, NOW)

    monkeypatch.setattr(gate, "run_check_evidence", fake)
    try:
        assert release.main(_argv(tmp_path, _ev(cases, sha))) == 0
    finally:
        monkeypatch.setattr(gate, "run_check_evidence", real)
    assert len(promote_spy) == 1


def test_runner_needs_match_the_runners():
    src = (CODE / "matrix_signin.py").read_text(encoding="utf-8")
    assert 'SIGNIN_NEEDS = ("live_signin", "ci", "live_write")' in src
    assert set(gate.RUNNER_NEEDS) == {"live_ro", "live_signin", "ci", "live_write", "staging_write"}


# --- every site the case lists needs its own PASS (PR 63 review) -------------------------------------------
def test_partial_site_pass_is_incomplete():
    cases, sha = _passable()
    cid = next(c["id"] for c in cases if c["phase"] == "pre_deploy" and c["sites"] == ["ie", "uk"])
    ev = _ev(cases, sha)
    del ev["cases"][cid]["sites"]["uk"]  # PASS on ie only, status still forged PASS
    rep = _check(ev, cases, sha)
    assert rep["verdict"] == "FAIL" and rep["classes"] == ["incomplete"]
    assert any(cid in p and "uk" in p for p in rep["problems"])
    assert rep["pre_deploy_pass"] == rep["phase_counts"]["pre_deploy"] - 1


def test_build_evidence_marks_partial_site_pass_incomplete():
    cases, sha = _passable()
    cid = next(c["id"] for c in cases if c["phase"] == "pre_deploy" and c["sites"] == ["ie", "uk"])
    m = {"meta": {"run_id": RUN, "env": ENV, "cases_sha256": sha, "needs": "live_ro"},
         "rows": [{"case_id": c["id"], "site": s, "status": "PASS"} for c in cases for s in c["sites"]
                  if not (c["id"] == cid and s == "uk")]}
    ev = gate.build_evidence([m], SHA, ENV, RUN, cases, sha, ART, now=NOW - dt.timedelta(hours=1))
    assert ev["cases"][cid]["status"] == "INCOMPLETE" and ev["cases"][cid]["missing_sites"] == ["uk"]
    rep = _check(ev, cases, sha)
    assert rep["verdict"] == "FAIL" and rep["classes"] == ["incomplete"]


def test_site_independent_case_needs_its_dash_row():
    cases, sha = _passable()
    cid = next(c["id"] for c in cases if c["phase"] == "pre_deploy" and c["sites"] == ["-"])
    ev = _ev(cases, sha)
    ev["cases"][cid]["sites"] = {"ie": "PASS"}  # a row on another site does not stand in for "-"
    assert _check(ev, cases, sha)["classes"] == ["incomplete"]


# --- an override can never skip the staging-evidence check (PR 63 review) ----------------------------------
@pytest.fixture
def override_ok(monkeypatch):
    seen = []
    monkeypatch.setattr(release, "apply_gate_override",
                        lambda args, now=None: seen.append(args.gate_override) or {"verdict": "OVERRIDE"})
    return seen


def _ovr_argv(tmp_path, ev, execute=False):
    ov = tmp_path / "override.json"
    ov.write_text("{}", encoding="utf-8")
    return _argv(tmp_path, ev, execute) + ["--gate-override", str(ov)]


def test_override_with_missing_evidence_refused_even_on_dry_run(promote_spy, override_ok, tmp_path, capsys):
    assert release.main(_ovr_argv(tmp_path, None)) == 3
    assert promote_spy == [] and len(override_ok) == 1
    assert "[missing]" in capsys.readouterr().err


def test_override_with_missing_evidence_refused_on_execute(promote_spy, override_ok, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(release, "ci_deploy_problem", lambda *a, **k: None)
    monkeypatch.setattr(release, "config_preflight", lambda *a, **k: [])
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_ENVIRONMENT", "production")
    monkeypatch.setenv("GREENJOBS_RELEASE_TARGET", "production")
    assert release.main(_ovr_argv(tmp_path, None, execute=True) + ["--authorised-by", "test"]) == 3
    assert promote_spy == [] and "[missing]" in capsys.readouterr().err


def test_override_with_failed_evidence_refused(promote_spy, override_ok, tmp_path, capsys):
    cases, sha = _real()  # the real registry cannot pass today
    assert release.main(_ovr_argv(tmp_path, _ev(cases, sha))) == 3
    assert promote_spy == [] and len(override_ok) == 1
    assert "staging evidence gate FAIL" in capsys.readouterr().err


def test_invalid_override_still_refused(promote_spy, tmp_path, capsys):
    assert release.main(_ovr_argv(tmp_path, None)) == 3 and promote_spy == []
    assert "gate override" in capsys.readouterr().err


def test_override_never_stands_in_for_passing_evidence(promote_spy, override_ok, tmp_path, monkeypatch):
    cases, sha = _passable()

    def fake(path, s, env, max_age_h=24, **kw):
        ev = json.loads(Path(path).read_text(encoding="utf-8"))
        return gate.check_evidence(ev, s, env, cases, sha, ART, max_age_h, NOW)

    monkeypatch.setattr(gate, "run_check_evidence", fake)
    ev = _ev(cases, sha)
    ev["cases"][gate.phase_ids(cases, "pre_deploy")[0]] |= {"status": "FAIL", "sites": {"ie": "FAIL", "uk": "FAIL"}}
    assert release.main(_ovr_argv(tmp_path, ev)) == 3 and promote_spy == []
    assert release.main(_ovr_argv(tmp_path, _ev(cases, sha))) == 0 and len(promote_spy) == 1


def test_cloud_release_no_longer_wires_an_override():
    src = (CODE / "deploy" / "cloud_release.sh").read_text(encoding="utf-8")
    assert "GJ_GATE_OVERRIDE" not in src and "--gate-override" not in src
