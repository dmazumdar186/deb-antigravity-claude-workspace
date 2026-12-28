"""metrics_daily: a missed target, a failed read and an unmeasured required metric each fail the run; counts only leave
the process; SELECT only; targets carry their written source. Offline: SQLite D1 from the real schema, no network."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

import go_live_monitor as G
import metrics_daily as D

REPO = Path(__file__).resolve().parents[3]
D1 = REPO / "deliverables/greenjobs_migration_2026-11-06/build/d1"
WORKER = REPO / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WORKFLOW = REPO / ".github/workflows/greenjobs_metrics.yml"
NOW = datetime(2026, 12, 28, 4, 47, tzinfo=timezone.utc)
SECRETS = ("Zebedee Quux", "zq@person.example", "Secret Employer", "Hidden Job Title")
ALL_LIVE = 6 * 24 * 7 * 4  # checks in the window


def ago(**kw) -> str:
    return G.iso(NOW - timedelta(**kw))


# Fixed statements: table and column names never come from a caller, and a wrong column fails the insert.
INSERT = {
    "audit_log": (
        "INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) "
        "VALUES (:at, :actor, :action, :entity, :entity_id, :request_id, :detail_json)"
    ),
    "applications": (
        "INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, delivery_status, dedupe_key, submitted_at, created_at, updated_at) "
        "VALUES (:id, :site, :source, :job_id, :applicant_name, :applicant_email, :delivery_status, :dedupe_key, :submitted_at, :created_at, :updated_at)"
    ),
    "employers": (
        "INSERT INTO employers (id, site, source, name, name_norm, created_at, updated_at) "
        "VALUES (:id, :site, :source, :name, :name_norm, :created_at, :updated_at)"
    ),
    "jobs": (
        "INSERT INTO jobs (id, site, source, employer_id, title, location, description, status, closing_at, posted_at, created_by, created_at, updated_at) "
        "VALUES (:id, :site, :source, :employer_id, :title, :location, :description, :status, :closing_at, :posted_at, :created_by, :created_at, :updated_at)"
    ),
    "mail_events": (
        "INSERT INTO mail_events (event_id, stream, kind, email_hash, day, created_at) "
        "VALUES (:event_id, :stream, :kind, :email_hash, :day, :created_at)"
    ),
    "account_login_tokens": (
        "INSERT INTO account_login_tokens (token_hash, email_hash, purpose, site, expires_at, used_at, created_at) "
        "VALUES (:token_hash, :email_hash, :purpose, :site, :expires_at, :used_at, :created_at)"
    ),
}


def ins(con, table, **kw):
    sql = INSERT[table]
    row = dict.fromkeys(re.findall(r":(\w+)", sql))
    assert kw.keys() <= row.keys(), f"{table}: not in its statement: {kw.keys() - row.keys()}"
    con.execute(sql, row | kw)


def audit(con, action, entity, entity_id, at):
    ins(con, "audit_log", at=at, actor="staff@person.example", action=action, entity=entity, entity_id=entity_id,
        request_id=f"{action}{entity_id}", detail_json="{}")


def application(con, i, status, at):
    ins(con, "applications", id=f"a{i}", site="ie", source="apply", job_id="ie:0", applicant_name=SECRETS[0],
        applicant_email=SECRETS[1], delivery_status=status, dedupe_key=f"k{i}", submitted_at=at, created_at=at, updated_at=at)


@pytest.fixture()
def db(tmp_path):
    p = tmp_path / "d1.sqlite"
    con = sqlite3.connect(p)
    con.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        try:
            con.executescript(m.read_text(encoding="utf-8"))
        except sqlite3.OperationalError as exc:  # schema.sql already holds this migration's columns
            assert "duplicate column" in str(exc), exc
    ins(con, "employers", id="e1", site="ie", source="console", name=SECRETS[2], name_norm=SECRETS[2].lower(),
        created_at=ago(days=90), updated_at=ago(days=90))
    for n, (site, status, closing) in enumerate([("ie", "live", None), ("ie", "live", "2026-12-28"), ("ie", "live", "2026-12-27"),
                                                 ("ie", "closed", None), ("uk", "live", ago(hours=-1)), ("uk", "live", ago(hours=1))]):
        ins(con, "jobs", id=f"{site}:{n}", site=site, source="console", employer_id="e1", title=SECRETS[3], location="Dublin",
            description="d" * 30, status=status, closing_at=closing, posted_at=ago(days=5), created_by="staff@person.example",
            created_at=ago(days=5), updated_at=ago(days=5))
    for d in range(7):
        audit(con, "ops.heartbeat", "ops", f"day{d}", ago(days=d, hours=2))
    for i in range(4):
        application(con, i, "sent", ago(days=1))
    con.commit()
    yield con, p
    con.close()


def stats(ie=2, uk=1, code=200):
    def fetch(url, headers, timeout):
        return code, json.dumps({"live_jobs": ie if "site=ie" in url else uk}).encode()
    return fetch


def collect(db, fetch=None):
    con, p = db
    con.commit()
    return D.collect(G.sqlite_query(p), NOW, D.load_targets(D.TARGETS), fetch or stats())


def by(res):
    return {m["id"]: m for m in res["metrics"]}


def test_healthy_run_is_ok_and_says_what_was_not_measured(db):
    res = collect(db)
    m = by(res)
    assert res["status"] == "ok" and res["failed"] == []
    assert (m["M3"]["status"], m["M3"]["value"]) == ("met", 1)
    assert (m["M8"]["status"], m["M8"]["value"]) == ("met", 1)
    assert m["APPLY_7D"]["status"] == "no_target" and m["APPLY_7D"]["counts"]["sent"] == 4
    assert m["JOBS_IE"]["value"] == 0 and m["JOBS_IE"]["counts"] == {"stats": 2, "database": 2}
    assert m["JOBS_UK"]["counts"] == {"stats": 1, "database": 1}
    for i in ("M1", "M4", "M10", "B2", "EMAIL_7D", "SIGNIN_7D"):
        assert m[i]["status"] == "not_measured" and m[i]["value"] is None, i


def gaia_console_job(con):
    ins(con, "employers", id="g1", site="ie", source="console", name="Gaia Talent", name_norm="gaia talent",
        created_at=ago(days=90), updated_at=ago(days=90))
    ins(con, "jobs", id="ie:g", site="ie", source="console", employer_id="g1", title=SECRETS[3], location="Dublin",
        description="d" * 30, status="closed", posted_at=ago(days=5), created_by="staff@person.example",
        created_at=ago(days=5), updated_at=ago(days=5))


def test_report_only_miss_is_shown_and_warned_about_but_only_a_failed_read_fails_the_run(db, capsys):
    gaia_console_job(db[0])
    res = collect(db)
    m6 = by(res)["M6"]
    assert (m6["status"], m6["value"], m6["target"], m6["report_only"]) == ("missed", 0, 0.95, True)
    assert res["failed"] == [] and res["status"] == "ok"
    assert "::warning::M6 " in capsys.readouterr().out and "missed (report only)" in D.table(res)
    assert [i for i, m in by(res).items() if m["report_only"]] == ["M6"]
    db[0].execute("DROP TABLE applications")
    assert "M6" in collect(db)["failed"]


@pytest.mark.parametrize("extra", [{}, {"reason": ""}, {"reason": "x", "required": True}])
def test_report_only_without_a_reason_or_on_a_required_metric_is_refused(tmp_path, extra):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"metrics": {"M8": {"name": "x", "op": ">=", "target": 1, "source": "s", "report_only": True} | extra}}),
                 encoding="utf-8")
    with pytest.raises(ValueError):
        D.load_targets(p)


def test_missed_apply_target_fails(db):
    application(db[0], 9, "failed", ago(days=2))
    res = collect(db)
    assert by(res)["M8"]["status"] == "missed" and by(res)["M8"]["value"] == 0.8
    assert res["failed"] == ["M8"] and res["status"] == "failed"


# 20 rows = the last best case at or above 99.5% of 4032 checks; 3 rows = the last worst case (18 failed checks) above it
@pytest.mark.parametrize("rows,status", [(0, "met"), (3, "met"), (4, "undetermined"), (20, "undetermined"), (21, "missed")])
def test_uptime_bounds(db, rows, status):
    for h in range(rows):
        audit(db[0], "uptime.down", "uptime", f"https://x/@{h}", ago(hours=h + 1))
    m = by(collect(db))["M3"]
    assert m["counts"]["checks"] == ALL_LIVE and m["status"] == status


def test_uptime_rows_outside_the_week_do_not_count(db):
    for h in range(50):
        audit(db[0], "uptime.down", "uptime", f"https://x/@{h}", ago(days=8, hours=h))
    assert by(collect(db))["M3"]["status"] == "met"


def test_silent_worker_is_not_uptime(db):
    db[0].execute("DELETE FROM audit_log WHERE entity_id = 'day3'")
    res = collect(db)
    assert by(res)["M3"]["status"] == "not_measured" and by(res)["M3"]["value"] is None and res["failed"] == ["M3"]


@pytest.mark.parametrize("minutes", [0, 1, 30, 180, 720, 1430])
def test_a_run_near_the_heartbeat_time_is_no_false_alarm(db, minutes):
    con, p = db
    con.execute("DELETE FROM audit_log")
    for d in range(12):
        audit(con, "ops.heartbeat", "ops", f"d{d}", G.iso(NOW - timedelta(days=d, minutes=minutes)))
    con.commit()
    q = G.sqlite_query(p)
    assert D.availability(q, NOW, 0.995, (4, 10))["status"] == "met"
    con.execute("DELETE FROM audit_log WHERE entity_id = 'd4'")
    con.commit()
    assert D.availability(q, NOW, 0.995, (4, 10))["value"] is None


def test_uptime_check_switched_off_is_not_measured(db):
    con, p = db
    r = D.availability(G.sqlite_query(p), NOW, 0.995, (0, 10))
    assert r["value"] is None and r["status"] is None


def test_production_uptime_config_is_the_four_board_pages():
    assert D.uptime_config() == (4, 10)


def test_no_live_application_fails_as_not_measured(db):
    db[0].execute("DELETE FROM applications")
    res = collect(db)
    assert by(res)["M8"]["status"] == "not_measured" and "M8" in res["failed"]


@pytest.mark.parametrize("fetch", [stats(code=503), lambda *_: (200, b"<html>"), lambda *_: (200, b'{"live_jobs": null}'), lambda *_: (200, b"[]")])
def test_unreadable_stats_fails_and_the_rest_is_still_recorded(db, fetch):
    res = collect(db, fetch)
    m = by(res)
    assert m["JOBS_IE"]["status"] == m["JOBS_UK"]["status"] == "error" and res["status"] == "failed"
    assert m["M8"]["status"] == "met"


@pytest.mark.parametrize("throttled,error,calls,ok", [(0, "HTTP 429", 1, True), (2, "HTTP 429", 3, True), (3, "HTTP 429", 3, False), (1, "HTTP 403", 1, False)])
def test_only_a_throttled_read_is_retried_and_only_twice(throttled, error, calls, ok):
    seen, waits = [], []

    def q(sql, params):
        seen.append(sql)
        if len(seen) <= throttled:
            raise G.CheckError(error)
        return [{"n": 1}]
    run = D.retrying(q, waits.append)
    if ok:
        assert run("SELECT 1", []) == [{"n": 1}]
    else:
        with pytest.raises(G.CheckError):
            run("SELECT 1", [])
    assert len(seen) == calls and sum(waits) <= 120


def test_missing_table_fails(db):
    db[0].execute("DROP TABLE mail_events")
    assert collect(db)["failed"] == ["EMAIL_7D"]


def test_email_and_signin_measures(db):
    con = db[0]
    for i, ent in enumerate(["application", "application", "alert", "list.weekly"]):
        audit(con, "mail.send", ent, f"m{i}", ago(days=1))
    ins(con, "mail_events", event_id="b1", stream="transactional", kind="hard_bounce", email_hash="h", day="2026-12-27", created_at=ago(days=1))
    for i, used in enumerate([ago(days=1), None, None, None]):
        ins(con, "account_login_tokens", token_hash=f"t{i}", email_hash="h", purpose="sign_in", site="ie", expires_at=ago(days=1),
            used_at=used, created_at=ago(days=1))
    m = by(collect(db))
    assert m["EMAIL_7D"]["value"] == 0.5 and m["EMAIL_7D"]["counts"]["sends"] == 2
    assert m["SIGNIN_7D"]["value"] == 0.25 and m["SIGNIN_7D"]["status"] == "no_target"


def test_export_pages_past_one_page(db, monkeypatch):
    monkeypatch.setattr(D, "PAGE", 2)
    got = D.export_d1(G.sqlite_query(db[1]))["tables"]
    assert len(got["jobs"]) == 6 and len(got["applications"]) == 4


def test_every_statement_is_a_select_and_reads_no_applicant_column(db):
    con, p = db
    seen, real = [], G.sqlite_query(p)

    def q(sql, params):
        seen.append(G.assert_select(sql))
        return real(sql, params)
    D.collect(q, NOW, D.load_targets(D.TARGETS), stats())
    assert len(seen) >= 10
    assert not re.search(r"applicant|email\b|email_hash|actor|phone|cover_note|cv_key|SELECT \*", " ".join(seen))


def test_cli_artifact_holds_counts_only_and_exit_code_follows_the_target(db, tmp_path, monkeypatch, capsys):
    con, p = db
    monkeypatch.setattr(D.C, "http_get", stats())
    monkeypatch.setattr(D.collect, "__defaults__", (stats(), *D.collect.__defaults__[1:]))
    out, summary = tmp_path / "o.json", tmp_path / "s.md"
    argv = ["--d1-sqlite", str(p), "--now", G.iso(NOW), "--out", str(out), "--summary", str(summary)]
    assert D.main(argv) == 0
    application(con, 9, "failed", ago(days=2))
    con.commit()
    assert D.main(argv) == 1
    cap = capsys.readouterr()
    text = out.read_text(encoding="utf-8") + summary.read_text(encoding="utf-8") + cap.out + cap.err
    assert "::error::GreenJobs daily metrics failed: M8" in cap.out
    assert not any(s.lower() in text.lower() for s in SECRETS) and "@" not in text and "ie:0" not in text
    for m in json.loads(out.read_text(encoding="utf-8"))["metrics"]:
        assert m["value"] is None or isinstance(m["value"], (int, float))
        assert all(isinstance(v, (int, float)) for v in m["counts"].values())


def test_below_a_metrics_py_pass_bound_is_missed_even_when_the_number_meets_the_target(db, monkeypatch):
    real = D.M.run

    def run(*a, **k):
        r = real(*a, **k)
        for m in r["metrics"]:
            if m["id"] == "M1":
                m.update(value=1.0, grade="WARN")
        return r
    monkeypatch.setattr(D.M, "run", run)
    assert collect(db)["failed"] == ["M1"]


def test_targets_match_the_written_source_and_untargeted_metrics_say_so():
    t = D.load_targets(D.TARGETS)["metrics"]
    syn = (REPO / "deliverables/greenjobs_migration_2026-11-06/rethink_2026-11-20/SYNTHESIS.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\|\s*\**(M\d+)\b\**(.*)$", syn, re.M))
    for mid, words in {"M2": "99%", "M3": "99.5%", "M5": "15 min", "M6": "95%", "M7": "4 h", "M8": "99%", "M11": "90%"}.items():
        assert words in rows[mid], (mid, rows.get(mid))
        num = float(re.match(r"[\d.]+", words).group()) / (100 if "%" in words else 1)
        assert t[mid]["target"] == pytest.approx(num)
    for mid, m in t.items():
        assert m["target"] is not None or m["note"], mid


@pytest.mark.parametrize("bad", [{"name": "x", "op": ">=", "target": 1}, {"name": "x", "target": 1, "source": "s"}, {"name": "x"}])
def test_target_without_a_source_or_op_is_refused(tmp_path, bad):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"metrics": {"M8": bad}}), encoding="utf-8")
    with pytest.raises(ValueError):
        D.load_targets(p)


def test_live_rule_is_the_workers_own():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "--input-type=module", "-e",
                        f"import {{liveWhere}} from {json.dumps((WORKER / 'src/live.js').as_uri())}; console.log(liveWhere('', '?1'))"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False)
    assert r.returncode == 0, r.stderr
    assert re.sub(r"\s+", " ", r.stdout.strip()) == D.LIVE_WHERE


def test_workflow_is_read_only_daily_and_cannot_hide_a_miss():
    text = WORKFLOW.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    on = wf.get("on", wf.get(True))
    minute, hour, *rest = on["schedule"][0]["cron"].split()
    assert rest == ["*", "*", "*"] and minute.isdigit() and not 14 <= int(hour) <= 17
    assert wf["permissions"] == {"contents": "read"}
    steps = wf["jobs"]["metrics"]["steps"]
    run = next(s for s in steps if "metrics_daily.py" in s.get("run", ""))
    assert "||" not in run["run"] and "if" not in run and not any("continue-on-error" in s for s in steps)
    up = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact"))
    assert up["if"] == "always()" and up["with"]["path"] == "${{ runner.temp }}/metrics_daily.json"
    assert "wrangler" not in text
