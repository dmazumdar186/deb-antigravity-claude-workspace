"""release_count_gate + release.py promote wiring: positive fire tests (offline, no network, no Cloudflare)."""

from __future__ import annotations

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
RUN = "run-20261210-1"


def _now(minutes_ago=1):
    return (
        dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=minutes_ago)
    ).isoformat(timespec="seconds")


def _ids():
    return [c["id"] for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"]]


def _matrix(**kw):
    rows = [{"case_id": i, "site": "ie", "status": "PASS"} for i in _ids()]
    meta = {"run_id": RUN, "finished_at": _now()}
    return {"meta": meta, "rows": rows} | kw


def _smoke(**kw):
    return {
        "status": "pass",
        "checks": [{"name": "a", "status": "pass"}],
        "skipped": [],
    } | kw


@pytest.fixture
def run(tmp_path):
    def go(matrix=None, smoke=None, run_id=RUN, cases=CASES):
        m, s = tmp_path / "m.json", tmp_path / "s.json"
        m.write_text(json.dumps(matrix or _matrix()), encoding="utf-8")
        s.write_text(json.dumps(smoke or _smoke()), encoding="utf-8")
        return gate.run_gate(m, s, run_id, 120, cases, tmp_path / "ev")

    go.tmp = tmp_path
    return go


def test_97_cases_registered():
    assert len(_ids()) == 97


def test_passes_97_of_97(run):
    rep = run()
    assert (
        rep["verdict"] == "PASS" and rep["cases_pass"] == 97 and rep["problems"] == []
    )
    ev = json.loads((run.tmp / "ev" / f"release_gate_{RUN}.json").read_text())
    assert ev["run_id"] == RUN and len(ev["cases_json_sha256"]) == 64


def test_blocks_96_cases(run):
    m = _matrix()
    gone = m["rows"].pop()["case_id"]
    rep = run(m)
    assert rep["verdict"] == "FAIL" and gone in rep["missing"]


def test_blocks_not_automated(run):
    m = _matrix()
    m["rows"][3]["status"] = "NOT_AUTOMATED"
    rep = run(m)
    assert (
        rep["verdict"] == "FAIL"
        and m["rows"][3]["case_id"] in rep["ids_by_status"]["NOT_AUTOMATED"]
    )


def test_blocks_blocked_and_fail(run):
    for st in ("BLOCKED", "SKIP", "FAIL"):
        m = _matrix()
        m["rows"][0]["status"] = st
        assert run(m)["verdict"] == "FAIL"


def test_blocks_smoke_skip(run):
    rep = run(smoke=_smoke(checks=[{"name": "x", "status": "skip"}]))
    assert rep["verdict"] == "FAIL" and rep["smoke_skips"] == ["x"]


def test_blocks_stale_run(run):
    m = _matrix()
    m["meta"]["finished_at"] = _now(500)
    rep = run(m)
    assert rep["verdict"] == "FAIL" and any("stale" in p for p in rep["problems"])


def test_blocks_wrong_run_id(run):
    assert run(run_id="other-run")["verdict"] == "FAIL"


def test_blocks_duplicate_id(run):
    m = _matrix()
    m["rows"].append(dict(m["rows"][0]))
    rep = run(m)
    assert rep["verdict"] == "FAIL" and rep["duplicates"]


def test_blocks_wrong_cases_sha(run):
    m = _matrix()
    m["meta"]["cases_sha256"] = "0" * 64
    rep = run(m)
    assert rep["verdict"] == "FAIL" and any("sha" in p for p in rep["problems"])


def test_blocks_wrong_cases_file(run, tmp_path):
    doc = json.loads(CASES.read_text(encoding="utf-8"))
    doc["cases"].pop()
    alt = tmp_path / "cases.json"
    alt.write_text(json.dumps(doc), encoding="utf-8")
    assert run(cases=alt)["verdict"] == "FAIL"


def test_cli_exit_codes(run, tmp_path):
    m, s = tmp_path / "m.json", tmp_path / "s.json"
    m.write_text(json.dumps(_matrix()), encoding="utf-8")
    s.write_text(json.dumps(_smoke()), encoding="utf-8")
    base = [
        "--matrix",
        str(m),
        "--smoke",
        str(s),
        "--evidence-dir",
        str(tmp_path / "ev"),
    ]
    assert gate.main(base + ["--run-id", RUN]) == 0
    assert gate.main(base + ["--run-id", "nope"]) == 1
    assert (
        gate.main(
            ["--matrix", str(tmp_path / "none"), "--smoke", str(s), "--run-id", RUN]
        )
        == 2
    )


# release.py wiring: promote must refuse (exit 3) and never reach Release.promote when the gate fails
@pytest.fixture
def promote_spy(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        release.Release, "promote", lambda self, *a, **k: calls.append(a)
    )
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path / "ev")
    monkeypatch.setattr(release, "git_sha", lambda: "abc")
    return calls


def _argv(tmp_path, matrix, run_id=RUN, execute=False):
    m, s = tmp_path / "m.json", tmp_path / "s.json"
    m.write_text(json.dumps(matrix), encoding="utf-8")
    s.write_text(json.dumps(_smoke()), encoding="utf-8")
    a = [
        "promote",
        "--sha",
        "abc",
        "--ledger-dir",
        str(tmp_path / "led"),
        "--matrix-results",
        str(m),
        "--smoke-result",
        str(s),
        "--run-id",
        run_id,
    ]
    return a + (["--execute"] if execute else [])


def test_release_refuses_on_failed_gate(promote_spy, tmp_path, capsys):
    m = _matrix()
    m["rows"][0]["status"] = "NOT_AUTOMATED"
    assert release.main(_argv(tmp_path, m)) == 3
    assert promote_spy == []
    assert "release count gate FAIL" in capsys.readouterr().err


def test_release_refuses_execute_without_results(promote_spy, tmp_path, capsys, monkeypatch):
    # the origin/CI and config refusals run first (test_pipeline_hardening); here they pass, so the gate must refuse
    monkeypatch.setattr(release, "ci_deploy_problem", lambda *a, **k: None)
    monkeypatch.setattr(release, "config_preflight", lambda *a, **k: [])
    rc = release.main(
        ["promote", "--sha", "abc", "--ledger-dir", str(tmp_path / "led"), "--execute"]
    )
    assert rc == 3 and promote_spy == []
    assert "--matrix-results" in capsys.readouterr().err


def test_release_execute_outside_ci_refused_by_ci_check_first(promote_spy, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    rc = release.main(
        ["promote", "--sha", "abc", "--ledger-dir", str(tmp_path / "led"), "--execute"]
    )
    err = capsys.readouterr().err
    assert rc == 3 and promote_spy == []
    assert "only in GitHub Actions" in err and "--matrix-results" not in err


def test_release_calls_promote_when_gate_passes(promote_spy, tmp_path):
    assert release.main(_argv(tmp_path, _matrix())) == 0
    assert len(promote_spy) == 1


# --- one-time operator gate override (10 Dec) ---------------------------------------------------------------
import argparse as _ap  # noqa: E402
import subprocess as _sp  # noqa: E402

OVR = CODE / "deploy" / "gate_override_2026-12-10.json"
BASE = json.loads(OVR.read_text(encoding="utf-8"))["base_sha"]
BEFORE_EXPIRY = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)


def _ovr_args(tmp_path, sha, smoke=None, override=OVR):
    sp = tmp_path / "smoke.json"
    sp.write_text(json.dumps(smoke if smoke is not None else _smoke()), encoding="utf-8")
    return _ap.Namespace(gate_override=override, sha=sha, smoke_result=sp)


def _has_base():
    return _sp.run(["git", "cat-file", "-e", BASE], cwd=REPO, capture_output=True).returncode == 0


needs_base = pytest.mark.skipif(not _has_base(), reason="base commit not in this clone")


@needs_base
def test_override_passes_on_base_with_clean_smoke(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path)
    rep = release.apply_gate_override(_ovr_args(tmp_path, BASE), now=BEFORE_EXPIRY)
    assert rep["verdict"] == "OVERRIDE" and (tmp_path / f"release_gate_override_{BASE[:12]}.json").exists()


@needs_base
def test_override_refuses_after_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path)
    late = dt.datetime(2026, 12, 11, 0, 0, tzinfo=dt.timezone.utc)
    with pytest.raises(release.GateError, match="expired"):
        release.apply_gate_override(_ovr_args(tmp_path, BASE), now=late)


@needs_base
def test_override_refuses_smoke_skip(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path)
    bad = _smoke()
    bad["checks"] = list(bad["checks"]) + [{"name": "x", "status": "skip"}]
    with pytest.raises(release.GateError, match="0 SKIP"):
        release.apply_gate_override(_ovr_args(tmp_path, BASE, smoke=bad), now=BEFORE_EXPIRY)


@needs_base
def test_override_refuses_sha_not_descending_from_base(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path)
    parent = _sp.run(["git", "rev-parse", BASE + "~1"], cwd=REPO, capture_output=True, text=True,
                     encoding="utf-8", errors="replace").stdout.strip()
    with pytest.raises(release.GateError, match="does not descend"):
        release.apply_gate_override(_ovr_args(tmp_path, parent), now=BEFORE_EXPIRY)


def test_override_refuses_wrong_kind(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", tmp_path)
    f = tmp_path / "o.json"
    f.write_text(json.dumps({"kind": "other"}), encoding="utf-8")
    with pytest.raises(release.GateError, match="kind"):
        release.apply_gate_override(_ovr_args(tmp_path, BASE, override=f), now=BEFORE_EXPIRY)


# staging_write (J3-PROFILE-002 self-delete) is a runner kind: a PASS row counts, no row stays blocking.
def _sw_check(rows):
    case = {"id": "J3-PROFILE-002", "phase": "pre_deploy", "needs": "staging_write", "sites": ["ie", "uk"]}
    ev = {"kind": gate.EVIDENCE_KIND, "run_id": "r1", "cases": rows, "environment": "staging-gj"}
    return gate.check_evidence(ev, "a" * 40, "staging-gj", [case], "x", None)


def test_staging_write_is_a_runner_kind():
    assert "staging_write" in gate.RUNNER_NEEDS
    assert "staging_write" not in gate.POST_DEPLOY_RUNNER_NEEDS


def test_staging_write_pass_row_counts_as_passed():
    rep = _sw_check({"J3-PROFILE-002": {"status": "PASS", "sites": {"ie": "PASS", "uk": "PASS"}}})
    assert rep["pre_deploy_without_runner"] == []
    assert rep["pre_deploy_pass"] == 1
    assert not any("J3-PROFILE-002" in p for p in rep["problems"] if p.startswith(("[failed]", "[incomplete]")))


def test_staging_write_without_row_stays_blocking():
    rep = _sw_check({})
    assert rep["verdict"] == "FAIL"
    assert rep["pre_deploy_pass"] == 0
    assert any("[incomplete]" in p and "J3-PROFILE-002" in p for p in rep["problems"])
