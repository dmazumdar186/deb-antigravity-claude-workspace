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
