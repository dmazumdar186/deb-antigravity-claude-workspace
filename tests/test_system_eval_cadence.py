"""Tests for the AIS-OS cadence target (D1-D5 + N5) in execution/infrastructure/system_eval.py.

Offline: no network, no paid calls. Fixtures live in tmp_path; system_eval.ROOT is pointed at it.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.infrastructure import system_eval as se  # noqa: E402

TODAY = date(2026, 11, 26)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(se, "ROOT", tmp_path)
    (tmp_path / "wf.yml").write_text(
        'on:\n  schedule:\n    - cron: "13 8 * * *"\nconcurrency:\n  group: x\n'
        "  - name: Open GitHub issue on failure\n    if: failure()\n",
        encoding="utf-8",
    )
    (tmp_path / "directive.md").write_text(
        "To recover, re-run the workflow.\n", encoding="utf-8"
    )
    (tmp_path / "history").mkdir()
    (tmp_path / "runs").mkdir()
    return tmp_path


def target(**over):
    t = {
        "id": "cadence",
        "kind": "cadence",
        "label": "cadence",
        "expected_interval_hours": 24,
        "window_days": 10,
        "trigger": {"file": "wf.yml", "pattern": r'^\s*- cron: "[^"]+"'},
        "runs": [{"kind": "github_runs"}],
        "alerts": {
            "file": "wf.yml",
            "pattern": "Open GitHub issue on failure",
            "sources": [{"kind": "facts", "key": "alert_dates"}],
        },
        "controls": {
            "doc_file": "directive.md",
            "doc_pattern": "recover",
            "guard_file": "wf.yml",
            "guard_pattern": "^concurrency:",
            "evidence_regex": "lock",
        },
        "reviews": {"sources": [{"kind": "file_dates", "glob": "history/*.json"}]},
    }
    t.update(over)
    return t


def gh_runs(days, conclusion="success", event="schedule", hour=8):
    out = []
    for i, d in enumerate(days):
        out.append(
            {
                "at": f"{d.isoformat()}T{hour:02d}:13:00Z",
                "conclusion": conclusion,
                "event": event,
                "status": "completed",
                "id": 1000 + i,
            }
        )
    return out


def window_days():
    return [TODAY - timedelta(days=i) for i in range(1, 11)]


def test_config_without_run_fails(ws):
    """Positive check: a configured scheduler with zero dated runs must FAIL (config is not a run)."""
    res = se.eval_cadence(target(), {}, {"run_records": [], "gaps": []}, TODAY)
    assert res["status"] == "unmet"
    d1 = res["checks"]["D1"]
    assert d1["level"] == 1 and d1["status"] == "unmet"
    assert any("wf.yml:3" in e for e in d1["evidence"])  # the config quote is cited
    assert any("config is not a run" in e for e in d1["evidence"])
    for cid, c in res["checks"].items():
        assert c["level"] <= 1, cid
        assert (
            c["status"] == "unmet" and c["evidence"]
        ), cid  # every non-pass carries evidence
    assert "D1 1/5" in res["note"]


def test_file_source_with_config_but_empty_dir_fails(ws):
    t = target(
        runs=[
            {
                "kind": "file_dates",
                "glob": "runs/ledger_*.csv",
                "date_regex": r"ledger_(\d{4}-\d{2}-\d{2})T(\d{2})(\d{2})",
                "unattended": True,
            }
        ]
    )
    res = se.eval_cadence(t, {}, {}, TODAY)
    assert res["status"] == "unmet"
    assert "runs/ledger_*.csv n=0" in " ".join(res["checks"]["D2"]["evidence"])


def test_no_readable_source_is_unknown(ws):
    res = se.eval_cadence(target(), {}, {"gaps": ["network disabled"]}, TODAY)
    assert res["status"] == "unknown"
    assert res["note"] == "no run data"  # short report line; the source detail stays in checks
    assert "network disabled" in " ".join(res["checks"]["D2"]["evidence"])


def test_full_evidence_scores_five(ws):
    for d in ("2026-11-06", "2026-11-16"):
        (ws / "history" / f"{d}.json").write_text("{}", encoding="utf-8")
    days = window_days()
    runs = gh_runs(days)
    fail_day = days[3]
    runs.append(
        {
            "at": f"{fail_day.isoformat()}T07:00:00Z",
            "conclusion": "failure",
            "event": "schedule",
            "status": "completed",
            "id": 1,
        }
    )
    facts = {"alert_dates": [f"{fail_day.isoformat()}T07:30:00Z"]}
    t = target(
        runs=[
            {"kind": "github_runs"},
            {"kind": "facts", "key": "lock_notes", "unattended": True},
        ]
    )
    facts["lock_notes"] = [
        {
            "at": f"{days[0].isoformat()}T09:00:00",
            "note": "email_lock: already sent today",
        }
    ]
    res = se.eval_cadence(t, facts, {"run_records": runs}, TODAY)
    levels = {k: v["level"] for k, v in res["checks"].items()}
    assert levels == {"D1": 5, "D2": 5, "D3": 5, "D4": 5, "D5": 5, "N5": 5}, res[
        "checks"
    ]
    assert res["status"] == "met"


def test_missed_due_days_are_quoted(ws):
    days = window_days()
    runs = gh_runs(days[:2] + days[5:])  # three missed days
    res = se.eval_cadence(target(), {}, {"run_records": runs}, TODAY)
    d2 = res["checks"]["D2"]
    assert d2["level"] == 3 and d2["status"] == "met"
    missed = next(e for e in d2["evidence"] if e.startswith("missed"))
    assert days[2].isoformat() in missed and days[4].isoformat() in missed


def test_manual_runs_are_not_due_executions(ws):
    runs = gh_runs(window_days(), event="workflow_dispatch")
    res = se.eval_cadence(target(), {}, {"run_records": runs}, TODAY)
    assert res["checks"]["D1"]["level"] == 3  # ran, but not shown unattended
    assert (
        res["checks"]["D2"]["level"] == 1 and res["checks"]["D2"]["status"] == "unmet"
    )


def test_stale_success_fails_freshness(ws):
    runs = gh_runs([TODAY - timedelta(days=4)])
    res = se.eval_cadence(target(), {}, {"run_records": runs}, TODAY)
    n5 = res["checks"]["N5"]
    assert n5["level"] == 1 and "STALE" in n5["evidence"][0]


def test_jsonl_source_filters_and_parses(ws):
    rows = [
        {
            "run_id": "20261125T081300-abc123",
            "mode": "live",
            "dry_run": False,
            "acceptance": "PASS",
            "email_lock": "acquired",
        },
        {
            "run_id": "20261124T081300-def456",
            "mode": "live",
            "dry_run": True,
            "acceptance": "skipped",
        },
        {
            "run_id": "20261123T081300-aaa111",
            "mode": "live",
            "dry_run": False,
            "acceptance": "FAIL (x)",
        },
        "not json",
    ]
    (ws / "runs" / "run_log.jsonl").write_text(
        "\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n",
        encoding="utf-8",
    )
    src = {
        "kind": "jsonl",
        "path": "runs/run_log.jsonl",
        "time_field": "run_id",
        "time_regex": r"^(\d{8}T\d{6})",
        "time_format": "%Y%m%dT%H%M%S",
        "ok_field": "acceptance",
        "ok_regex": "^(PASS|DEGRADED)",
        "where": {"dry_run": False},
        "note_fields": ["acceptance", "email_lock"],
    }
    recs, label = se._cadence_records(src, {}, {})
    assert label == "runs/run_log.jsonl"
    assert [r["ok"] for r in recs] == [True, False]
    assert recs[0]["at"] == datetime(2026, 11, 25, 8, 13, tzinfo=timezone.utc)


def test_registry_wires_cadence_to_registered_systems_only():
    reg = json.loads((ROOT / "config" / "system_eval.json").read_text(encoding="utf-8"))
    with_cadence = {
        n
        for n, s in reg["systems"].items()
        if any(t.get("kind") == "cadence" for t in s.get("targets", []))
    }
    assert with_cadence == {"job_search_v2", "linkedin_connect"}
    for name in with_cadence:
        t = next(t for t in reg["systems"][name]["targets"] if t["kind"] == "cadence")
        assert t["runs"], name  # every cadence target names a dated-run evidence source
        assert (ROOT / t["trigger"]["file"]).is_file(), name


def test_eval_targets_offline_real_registry():
    """Default offline behaviour: real registry, no network, no facts -> cadence is unknown, not a crash."""
    reg = json.loads((ROOT / "config" / "system_eval.json").read_text(encoding="utf-8"))
    for name in ("job_search_v2", "linkedin_connect"):
        out = se.eval_targets(
            reg["systems"][name], {}, {"gaps": ["network disabled"]}, TODAY, 10
        )
        cad = next(t for t in out if t["id"] == "cadence")
        assert cad["status"] in ("unknown", "unmet")
        assert set(cad["checks"]) == set(se.CADENCE_CHECKS)


def test_since_is_the_only_grace_for_new_routines(ws):
    days = window_days()
    runs = gh_runs(days[:3])  # only the last three days ran
    res = se.eval_cadence(target(), {}, {"run_records": runs}, TODAY)
    assert res["checks"]["D2"]["level"] == 3  # 7 missed days stay visible
    res = se.eval_cadence(target(since=days[2].isoformat()), {}, {"run_records": runs}, TODAY)
    assert res["checks"]["D2"]["level"] == 5


# ----------------------------------------------------------------------------- audit fix pass (2026-11-26)
class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._b


def _fake_fetch(monkeypatch, runs, seen):
    def fake(req, timeout=None):
        seen.append(req.full_url)
        return _Resp({"workflow_runs": runs})
    monkeypatch.setenv("GITHUB_TOKEN", "dummy")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(se.urllib.request, "urlopen", fake)


def _api_runs(n):
    out = []
    for i in range(n):
        t = datetime(2026, 11, 25, 19, 0, tzinfo=timezone.utc) - timedelta(hours=12 * i)
        out.append({"run_started_at": t.isoformat(), "updated_at": (t + timedelta(minutes=20)).isoformat(),
                    "status": "completed", "conclusion": "success", "event": "schedule", "id": i})
    return out


def test_fix1_fetch_covers_window_and_ops_lens_keeps_last_n(ws, monkeypatch):
    seen: list[str] = []
    _fake_fetch(monkeypatch, _api_runs(40), seen)
    spec = {"ops": {"kind": "github_workflow", "workflow_file": "wf.yml", "runs": 10, "cadence_runs": 40}}
    m = se.lens_operations(spec, {}, TODAY, False, 30)["metrics"]
    assert "per_page=40" in seen[0]
    assert m["runs"] == 10 and len(m["run_records"]) == 40  # ops lens formula unchanged; cadence sees 20 days
    res = se.eval_cadence(target(), {}, m, TODAY)
    assert res["checks"]["D2"]["level"] == 5, res["checks"]["D2"]  # no invented misses


def test_fix1_truncated_fetch_cuts_due_days(ws):
    # Two fires/day, 10 records = 5 days, and the fetch limit was hit: older days are not "missed".
    recs = [{"at": r["run_started_at"], "conclusion": "success", "event": "schedule", "status": "completed", "id": r["id"]}
            for r in _api_runs(10)]
    res = se.eval_cadence(target(), {}, {"run_records": recs, "run_records_truncated": True}, TODAY)
    d2 = res["checks"]["D2"]
    assert d2["level"] == 5 and not any(e.startswith("missed") for e in d2["evidence"])
    assert any("cut at oldest fetched run 2026-11-21" in e for e in d2["evidence"])
    untrunc = se.eval_cadence(target(), {}, {"run_records": recs, "run_records_truncated": False}, TODAY)
    assert untrunc["checks"]["D2"]["level"] == 3  # without truncation the gap is real and quoted


def test_fix2_cadence_unmet_does_not_flip_headline(ws):
    targets = se.eval_targets({"targets": [target()]}, {}, {"run_records": []}, TODAY)
    assert targets[0]["status"] == "unmet" and targets[0]["advisory"] is True
    cur = {"lenses": {l: {"score": 5} for l in se.LENSES}, "targets": targets}
    comp = se.compare_runs(cur, None)
    assert comp["degraded"] is False and comp["unmet"] == []
    # a non-advisory target still degrades
    cur["targets"].append({"label": "x", "status": "unmet"})
    assert se.compare_runs(cur, None)["degraded"] is True


def test_fix3_old_success_outside_window_keeps_cap(ws):
    runs = gh_runs([TODAY - timedelta(days=40)])
    res = se.eval_cadence(target(), {}, {"run_records": runs}, TODAY)
    assert res["checks"]["D1"]["level"] == 1
    assert "config is not a run" in res["note"]


def test_fix4_authenticated_empty_fetch_is_unmet(ws, monkeypatch):
    seen: list[str] = []
    _fake_fetch(monkeypatch, [], seen)
    spec = {"ops": {"kind": "github_workflow", "workflow_file": "wf.yml", "runs": 10}}
    m = se.lens_operations(spec, {}, TODAY, False, 30)["metrics"]
    assert m["run_records"] == []
    assert se.eval_cadence(target(), {}, m, TODAY)["status"] == "unmet"


def test_fix5_single_due_day_cannot_reach_five(ws):
    yday = TODAY - timedelta(days=1)
    runs = gh_runs([yday, TODAY - timedelta(days=2)])
    res = se.eval_cadence(target(since=yday.isoformat()), {}, {"run_records": runs}, TODAY)
    assert res["checks"]["D2"]["level"] == 3


def test_fix6_unknown_cadence_is_one_short_line(ws):
    targets = se.eval_targets({"targets": [target()]}, {}, {"gaps": ["network disabled"]}, TODAY)
    res = {"system": "s", "overall": 5, "lenses": {l: {"score": 5, "evidence": ["ok"]} for l in se.LENSES},
           "targets": targets, "fixes": []}
    md = se.render_report([res], [se.compare_runs(res, None)], TODAY, 10)
    assert [ln for ln in md.splitlines() if "cadence" in ln] == ["- cadence: unknown (no run data)"]
    res2 = dict(res, system="t")
    md = se.render_report([res, res2], [se.compare_runs(res, None)] * 2, TODAY, 10)
    assert [ln for ln in md.splitlines() if "cadence" in ln] == ["- cadence: unknown (no run data)"]  # one line, not per system
