"""go_live_monitor: each check fires on what it must catch and stays quiet otherwise; dead-man, heartbeat,
known-failure downgrade, SELECT-only guard, telegram only with --send. Offline: SQLite D1 built from the real schema.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import go_live_monitor as G

REPO = Path(__file__).resolve().parents[3]
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)  # 3 h after the 09:00 switch
SWITCH = "2026-12-03T09:00:00Z"


def iso(dt: datetime) -> str:
    return G.iso(dt)


class FakeTLS:
    """Stands in for socket + ssl: {host: days_left | Exception} -> getpeercert notAfter. No network."""

    def __init__(self, table, default_days=90):
        self.table, self.default, self.opened = table, default_days, []

    def connect(self, addr, timeout):
        self.opened.append((addr, timeout))
        v = self.table.get(addr[0], self.default)
        if isinstance(v, BaseException) and not isinstance(v, G.ssl.SSLCertVerificationError):
            raise v
        return _Ctx(addr[0])

    def context(self):
        fake = self

        class Ctx:
            def wrap_socket(self, raw, server_hostname):
                v = fake.table.get(server_hostname, fake.default)
                if isinstance(v, BaseException):
                    raise v
                org = "Let's Encrypt"
                if isinstance(v, tuple):  # (days_left, issuer org): an intercepting proxy re-signs with its own CA
                    v, org = v
                exp = NOW + timedelta(days=v)
                return _Ctx({"notAfter": exp.strftime("%b %d %H:%M:%S %Y GMT"),
                             "issuer": ((("organizationName", org),),)})

        return Ctx()


class _Ctx:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def getpeercert(self):
        return self.payload


@pytest.fixture(autouse=True)
def tls(monkeypatch):
    fake = FakeTLS({})
    monkeypatch.setattr(G.socket, "create_connection", fake.connect)
    monkeypatch.setattr(G.ssl, "create_default_context", fake.context)
    return fake


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any un-mocked HTTP (crt.sh, D1, R2) fails like an outage; tests that need answers patch urlopen themselves."""

    def offline(req, timeout=None):
        raise G.urllib.error.URLError("offline in tests")

    monkeypatch.setattr(G.urllib.request, "urlopen", offline)


@pytest.fixture(autouse=True)
def no_cf_env(monkeypatch):
    for v in (
        "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID",
        "GREENJOBS_CF_TOKEN",
        "CLOUDFLARE_API_TOKEN",
    ):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def db(tmp_path) -> Path:
    p = tmp_path / "d1.sqlite"
    con = sqlite3.connect(p)
    con.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        con.executescript(m.read_text(encoding="utf-8"))
    con.commit()
    con.close()
    return p




_n = 0


def add_app(
    db: Path, status: str, created: datetime, updated: datetime | None = None
) -> None:
    """Insert one application; FKs are off by default in sqlite3, so job_id need not exist."""
    global _n
    _n += 1
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, delivery_status, dedupe_key,"
        " submitted_at, created_at, updated_at) VALUES (?, 'ie', 'apply', 'j1', 'A', 'a@example.com', ?, ?, ?, ?, ?)",
        (
            f"a{_n}",
            status,
            f"k{_n}",
            iso(created),
            iso(created),
            iso(updated or created),
        ),
    )
    con.commit()
    con.close()


def add_audit(db: Path, action: str, reason: str, at: datetime) -> None:
    global _n
    _n += 1
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json) VALUES (?, 'system', ?, 'application', ?, ?, ?)",
        (iso(at), action, f"x{_n}", f"r{_n}", json.dumps({"reason": reason})),
    )
    con.commit()
    con.close()


def add_suppression(db: Path, n: int) -> None:
    global _n
    con = sqlite3.connect(db)
    for _ in range(n):
        _n += 1
        con.execute(
            "INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, created_at) VALUES ('all', ?, 'all', 'hard_bounce', 'webhook', ?)",
            (f"h{_n}", iso(NOW)),
        )
    con.commit()
    con.close()


def run(tmp_path, db, *extra, now=NOW, capsys=None):
    args = [
        "--d1-sqlite",
        str(db),
        "--state-dir",
        str(tmp_path / "state"),
        "--known-failures",
        str(tmp_path / "known.json"),
        "--switch-at",
        SWITCH,
        "--now",
        iso(now),
        *extra,
    ]
    code = G.main(args)
    out = json.loads(capsys.readouterr().out) if capsys else None
    return code, out


@pytest.fixture
def no_tg(monkeypatch):
    calls = []

    def fake(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, "sent", "")

    monkeypatch.setattr(G.subprocess, "run", fake)
    return calls


def baseline(tmp_path, db, capsys):
    """First run takes the suppression baseline and the heartbeat state."""
    return run(tmp_path, db, capsys=capsys)


# ------------------------------------------------------------------ a. failed deliveries (gap 3)


def test_clean_db_is_all_ok_exit_0(tmp_path, db, capsys, no_tg):
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["alerts"] == 0
    assert {c["status"] for c in out["checks"].values()} == {"ok"}
    assert no_tg == []


def test_failed_delivery_in_window_alerts(tmp_path, db, capsys, no_tg):
    add_app(db, "failed", NOW - timedelta(minutes=30))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["failed_deliveries"]["status"] == "alert"
    assert out["checks"]["failed_deliveries"]["count"] == 1


def test_deferred_failure_on_an_old_application_alerts_via_updated_at(
    tmp_path, db, capsys, no_tg
):
    add_app(
        db, "failed", NOW - timedelta(hours=20), updated=NOW - timedelta(minutes=10)
    )
    code, out = run(tmp_path, db, capsys=capsys)
    assert out["checks"]["failed_deliveries"]["count"] == 1 and code == 1


def test_old_failures_and_sent_rows_stay_quiet(tmp_path, db, capsys, no_tg):
    add_app(db, "failed", NOW - timedelta(hours=5))
    add_app(db, "sent", NOW - timedelta(minutes=5))
    code, out = run(tmp_path, db, capsys=capsys)
    assert out["checks"]["failed_deliveries"] == {
        "status": "ok",
        "count": 0,
        "message": "0 failed application deliveries in the last 2 h",
    }
    assert code == 0


# ------------------------------------------------------------------ b. dry run after switch (gap 9)


def test_dry_run_after_switch_alerts(tmp_path, db, capsys, no_tg):
    add_app(db, "dry_run", NOW - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["dry_run_after_switch"]["count"] == 1


def test_dry_run_before_switch_is_quiet(tmp_path, db, capsys, no_tg):
    add_app(db, "dry_run", NOW - timedelta(hours=4))  # 08:00, before the flip
    code, out = run(tmp_path, db, capsys=capsys)
    assert out["checks"]["dry_run_after_switch"]["status"] == "ok" and code == 0


def test_before_switch_time_the_check_is_ok_even_with_dry_runs(
    tmp_path, db, capsys, no_tg
):
    early = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    add_app(db, "dry_run", early - timedelta(minutes=5))
    code, out = run(tmp_path, db, capsys=capsys, now=early)
    assert out["checks"]["dry_run_after_switch"]["status"] == "ok" and code == 0
    assert "before the live switch" in out["checks"]["dry_run_after_switch"]["message"]


# ------------------------------------------------------------------ c. mail caps (gap 12)


def test_daily_cap_audit_row_alerts(tmp_path, db, capsys, no_tg):
    add_audit(db, "delivery.failed", "daily_cap", NOW - timedelta(minutes=20))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["mail_caps"]["count"] == 1


def test_other_failure_reasons_and_old_cap_rows_are_quiet(tmp_path, db, capsys, no_tg):
    add_audit(db, "delivery.failed", "provider_error", NOW - timedelta(minutes=20))
    add_audit(db, "delivery.failed", "daily_cap", NOW - timedelta(hours=3))
    add_audit(db, "list.mail_failed", "daily_cap", NOW - timedelta(minutes=5))
    code, out = run(tmp_path, db, capsys=capsys)
    assert (
        out["checks"]["mail_caps"]["status"] == "ok"
        and out["checks"]["mail_caps"]["count"] == 0
        and code == 0
    )


def test_suppression_jump_vs_previous_run_alerts_small_growth_does_not(
    tmp_path, db, capsys, no_tg
):
    add_suppression(db, 100)  # imported history: the first run only takes a baseline
    code, out = baseline(tmp_path, db, capsys)
    assert code == 0 and out["checks"]["mail_caps"]["suppression_growth"] is None
    add_suppression(db, 2)
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["mail_caps"]["suppression_growth"] == 2
    add_suppression(db, 5)
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["mail_caps"]["status"] == "alert"
    assert out["checks"]["mail_caps"]["suppression_total"] == 107


def test_missing_table_is_unknown_not_alert(tmp_path, db, capsys, no_tg):
    con = sqlite3.connect(db)
    con.execute("DROP TABLE mail_suppression")
    con.commit()
    con.close()
    for _ in range(3):  # a schema gap never turns into "blind"
        code, out = run(tmp_path, db, capsys=capsys)
        assert out["checks"]["mail_caps"]["status"] == "unknown"
        assert "does not exist" in out["checks"]["mail_caps"]["message"] and code == 0


# ------------------------------------------------------------------ dead-man


def test_two_consecutive_unknowns_alert_monitor_blind(tmp_path, capsys, no_tg):
    missing = tmp_path / "nope.sqlite"
    code, out = run(tmp_path, missing, capsys=capsys)
    assert code == 0 and {out["checks"][c]["status"] for c in QUERYING} == {"unknown"}
    code, out = run(tmp_path, missing, capsys=capsys)
    assert code == 1 and all(
        out["checks"][c]["message"].startswith("monitor blind: ") for c in QUERYING
    )
    assert out["checks"]["cert_expiry"]["status"] == "ok"  # independent of D1


# DB checks that send a query at NOW (no_applications waits for 6 daytime hours after the switch, so it does not)
QUERYING = ("failed_deliveries", "dry_run_after_switch", "mail_caps", "signin_links")


def test_a_good_run_resets_the_blind_streak(tmp_path, db, capsys, no_tg):
    missing = tmp_path / "nope.sqlite"
    run(tmp_path, missing, capsys=capsys)
    code, _ = run(tmp_path, db, capsys=capsys)
    assert code == 0
    code, out = run(tmp_path, missing, capsys=capsys)
    assert code == 0 and out["checks"]["failed_deliveries"]["status"] == "unknown"


def test_missing_env_in_http_mode_is_unknown_then_blind(tmp_path, capsys, no_tg):
    args = [
        "--state-dir",
        str(tmp_path / "state"),
        "--known-failures",
        str(tmp_path / "k.json"),
        "--now",
        iso(NOW),
    ]
    assert G.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert (
        "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID not set"
        in out["checks"]["mail_caps"]["message"]
    )
    assert G.main(args) == 1


def test_http_error_is_unknown_and_token_never_printed(
    tmp_path, capsys, monkeypatch, no_tg
):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "sekretFakeTokenValue0123456789abcdefABCD")
    seen = []

    def boom(req, timeout):
        if req.data is not None:  # the D1 queries; the token verify is a GET
            seen.append(
                (req.full_url, req.get_header("Authorization"), json.loads(req.data))
            )
        raise G.urllib.error.URLError("offline")

    monkeypatch.setattr(G.urllib.request, "urlopen", boom)
    code = G.main(
        [
            "--state-dir",
            str(tmp_path / "s"),
            "--known-failures",
            str(tmp_path / "k.json"),
            "--now",
            iso(NOW),
        ]
    )
    cap = capsys.readouterr()
    assert code == 0 and "sekret" not in cap.out + cap.err
    out = json.loads(cap.out)
    assert {out["checks"][c]["status"] for c in QUERYING + ("cf_token_expiry",)} == {"unknown"}
    url, auth, body = seen[0]
    assert (
        url.endswith(f"/accounts/acct/d1/database/{G.DEFAULT_D1_ID}/query")
        and auth == "Bearer sekretFakeTokenValue0123456789abcdefABCD"
    )
    assert body["sql"].startswith("SELECT") and isinstance(body["params"], list)


def test_d1_http_success_payload_is_parsed(tmp_path, capsys, monkeypatch, no_tg):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {
                    "success": True,
                    "errors": [],
                    "result": [{"success": True, "results": [{"n": 2}]}],
                }
            ).encode()

    monkeypatch.setattr(G.urllib.request, "urlopen", lambda req, timeout: R())
    code = G.main(
        [
            "--state-dir",
            str(tmp_path / "s"),
            "--known-failures",
            str(tmp_path / "k.json"),
            "--now",
            iso(NOW),
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and out["checks"]["failed_deliveries"]["count"] == 2


# ------------------------------------------------------------------ heartbeat (gap 2)


def test_heartbeat_sent_once_then_not_until_n_hours(tmp_path, db, capsys, no_tg):
    for h in (20, 23, 24):  # applications keep arriving, so no_applications stays quiet on the later days
        add_app(db, "sent", NOW + timedelta(hours=h) - timedelta(minutes=30))
    code, out = run(tmp_path, db, "--send", capsys=capsys)
    assert code == 0 and out["heartbeat"] == "sent" and len(no_tg) == 1
    assert "GreenJobs monitor alive" in no_tg[0][0][no_tg[0][0].index("--message") + 1]
    code, out = run(
        tmp_path, db, "--send", now=NOW + timedelta(hours=23), capsys=capsys
    )
    assert out["heartbeat"] == "not_due" and len(no_tg) == 1
    code, out = run(
        tmp_path, db, "--send", now=NOW + timedelta(hours=24), capsys=capsys
    )
    assert out["heartbeat"] == "sent" and len(no_tg) == 2


def test_heartbeat_hours_flag_and_state_file_written(tmp_path, db, capsys, no_tg):
    run(tmp_path, db, "--send", "--heartbeat-hours", "1", capsys=capsys)
    _, out = run(
        tmp_path,
        db,
        "--send",
        "--heartbeat-hours",
        "1",
        now=NOW + timedelta(minutes=61),
        capsys=capsys,
    )
    assert out["heartbeat"] == "sent" and len(no_tg) == 2
    st = json.loads((tmp_path / "state" / G.STATE_NAME).read_text())
    assert (
        st["last_run"] == iso(NOW + timedelta(minutes=61))
        and st["last_heartbeat"] == st["last_run"]
    )


def test_heartbeat_dry_run_prints_and_does_not_mark_sent(tmp_path, db, capsys, no_tg):
    G.main(
        [
            "--d1-sqlite",
            str(db),
            "--state-dir",
            str(tmp_path / "state"),
            "--known-failures",
            str(tmp_path / "k.json"),
            "--now",
            iso(NOW),
        ]
    )
    cap = capsys.readouterr()
    assert (
        json.loads(cap.out)["heartbeat"] == "due_dry_run"
        and "would send: GreenJobs monitor alive" in cap.err
    )
    assert no_tg == []
    assert (
        json.loads((tmp_path / "state" / G.STATE_NAME).read_text())["last_heartbeat"]
        is None
    )


def test_failed_heartbeat_send_exits_1(tmp_path, db, capsys, monkeypatch):
    monkeypatch.setattr(
        G.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 2, "", "refused"),
    )
    code, out = run(tmp_path, db, "--send", capsys=capsys)
    assert code == 1 and out["heartbeat"] == "send_failed" and out["delivered"] is False


# ------------------------------------------------------------------ known failures (gap 5)


def test_known_failure_downgrades_alert_to_note(tmp_path, db, capsys, no_tg):
    (tmp_path / "known.json").write_text(json.dumps(["failed_deliveries"]))
    add_app(db, "failed", NOW - timedelta(minutes=30))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["failed_deliveries"]["status"] == "note"
    add_app(
        db, "dry_run", NOW - timedelta(minutes=30)
    )  # a check not on the list still alerts
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["dry_run_after_switch"]["status"] == "alert"


def test_known_failure_does_not_hide_a_blind_monitor(tmp_path, capsys, no_tg):
    (tmp_path / "known.json").write_text(json.dumps(list(G.CHECKS)))
    missing = tmp_path / "nope.sqlite"
    run(tmp_path, missing, capsys=capsys)
    code, _ = run(tmp_path, missing, capsys=capsys)
    assert code == 1


@pytest.mark.parametrize("content", ['{"a": 1}', '["not_a_check"]', "not json"])
def test_bad_known_failures_file_is_usage_error(tmp_path, db, content, no_tg):
    (tmp_path / "known.json").write_text(content)
    assert run(tmp_path, db)[0] == 2


def test_committed_known_failures_file_is_valid():
    assert G.load_known(G.DEFAULT_KNOWN) <= set(G.CHECKS)


# ------------------------------------------------------------------ guard, telegram, usage


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM applications",
        "UPDATE applications SET x=1",
        "SELECT 1; DROP TABLE applications",
        "  insert into audit_log values (1)",
        "WITH x AS (SELECT 1) DELETE FROM jobs",
    ],
)
def test_select_only_guard_refuses_writes(sql, db):
    with pytest.raises(ValueError):
        G.assert_select(sql)
    with pytest.raises(ValueError):
        G.sqlite_query(db)(sql, [])


def test_select_guard_allows_selects():
    assert (
        G.assert_select("  SELECT COUNT(*) AS n FROM applications;")
        == "SELECT COUNT(*) AS n FROM applications"
    )


def test_sqlite_connection_is_read_only(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("DELETE FROM applications")
    con.close()


def test_alert_calls_telegram_only_with_send(tmp_path, db, capsys, no_tg):
    add_app(db, "failed", NOW - timedelta(minutes=30))
    code, out = run(tmp_path, db, capsys=None)
    err = capsys.readouterr().err
    assert (
        code == 1
        and no_tg == []
        and "would send: GreenJobs monitor ALERT: failed_deliveries" in err
    )
    code, _ = run(tmp_path, db, "--send", capsys=capsys)
    assert code == 1 and len(no_tg) == 1
    cmd, kw = no_tg[0]
    assert cmd[1].endswith("telegram_alert.py") and "--send" in cmd
    msg = cmd[cmd.index("--message") + 1]
    assert (
        msg.startswith("GreenJobs ") and "\n" not in msg and "a@example.com" not in msg
    )
    assert kw["encoding"] == "utf-8" and kw["errors"] == "replace" and kw["timeout"]


def test_alert_send_counts_as_heartbeat(tmp_path, db, capsys, no_tg):
    add_app(db, "failed", NOW - timedelta(minutes=30))
    _, out = run(tmp_path, db, "--send", capsys=capsys)
    assert out["heartbeat"] == "covered_by_alert" and len(no_tg) == 1


def test_summary_has_counts_only_never_row_contents(tmp_path, db, capsys, no_tg):
    add_app(db, "failed", NOW - timedelta(minutes=30))
    _, out = run(tmp_path, db, capsys=capsys)
    blob = json.dumps(out)
    assert "a@example.com" not in blob and '"A"' not in blob and "k1" not in blob


def test_rerun_is_idempotent_on_the_database(tmp_path, db, capsys, no_tg):
    add_app(db, "sent", NOW)
    before = db.read_bytes()
    run(tmp_path, db, capsys=capsys)
    run(tmp_path, db, capsys=capsys)
    assert db.read_bytes() == before


@pytest.mark.parametrize(
    "extra",
    [
        ["--switch-at", "not-a-date"],
        ["--heartbeat-hours", "0"],
        ["--suppression-jump", "0"],
    ],
)
def test_usage_errors_exit_2(tmp_path, db, extra, no_tg):
    assert run(tmp_path, db, *extra)[0] == 2


def test_cli_subprocess_smoke(tmp_path, db):
    r = subprocess.run(
        [
            "python3",
            str(
                REPO
                / "execution/gtm_client_workflows/greenjobs_redesign/ops/go_live_monitor.py"
            ),
            "--d1-sqlite",
            str(db),
            "--state-dir",
            str(tmp_path / "st"),
            "--known-failures",
            str(tmp_path / "k.json"),
            "--now",
            iso(NOW),
            "--cert-hosts",
            "",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["alerts"] == 0


# ------------------------------------------------------------------ cert expiry (gap 11)


def test_cert_expiry_all_hosts_fine_is_ok_and_uses_10s_timeout(tmp_path, db, capsys, no_tg, tls):
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "ok" and c["message"].startswith("4 hosts; min 90 d left")
    assert {a[0][0] for a in tls.opened} == set(G.DEFAULT_CERT_HOSTS.split(","))
    assert all(a[0][1] == 443 and a[1] == 10.0 for a in tls.opened)


def test_cert_under_min_days_alerts(tmp_path, db, capsys, no_tg, tls):
    tls.table["www.greenjobs.co.uk"] = 20
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 1 and c["status"] == "alert" and "www.greenjobs.co.uk 20 d" in c["message"] and c["count"] == 1


def test_cert_just_above_min_days_is_ok_and_flag_changes_threshold(tmp_path, db, capsys, no_tg, tls):
    tls.table["greenjobs.ie"] = 22
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["cert_expiry"]["status"] == "ok"
    code, out = run(tmp_path, db, "--cert-min-days", "30", capsys=capsys)
    assert code == 1 and out["checks"]["cert_expiry"]["status"] == "alert"


def test_cert_failing_verification_alerts_not_unknown(tmp_path, db, capsys, no_tg, tls):
    tls.table["www.greenjobs.co.uk"] = G.ssl.SSLCertVerificationError("certificate has expired")
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 1 and c["status"] == "alert" and "failed verification: www.greenjobs.co.uk" in c["message"]


def test_unreachable_cert_host_is_unknown_then_blind(tmp_path, db, capsys, no_tg, tls):
    tls.table["greenjobs.co.uk"] = TimeoutError("timed out")
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "unknown" and "unreachable: greenjobs.co.uk (TimeoutError)" in c["message"]
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 1 and out["checks"]["cert_expiry"]["message"].startswith("monitor blind: cert_expiry")
    del tls.table["greenjobs.co.uk"]
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["cert_expiry"]["status"] == "ok"


def test_low_cert_beats_unreachable_host(tmp_path, db, capsys, no_tg, tls):
    tls.table.update({"greenjobs.ie": OSError("refused"), "www.greenjobs.ie": 3})
    _, out = run(tmp_path, db, capsys=capsys)
    assert out["checks"]["cert_expiry"]["status"] == "alert"


def test_cert_hosts_flag_ports_and_bad_entries(tmp_path, db, capsys, no_tg, tls):
    code, out = run(tmp_path, db, "--cert-hosts", "mail.greenjobs.ie:993", capsys=capsys)
    assert code == 0 and tls.opened[-1][0] == ("mail.greenjobs.ie", 993)
    assert out["checks"]["cert_expiry"]["message"].startswith("1 hosts")
    assert run(tmp_path, db, "--cert-hosts", "bad host/x")[0] == 2
    assert run(tmp_path, db, "--cert-hosts", "h.ie:abc")[0] == 2


def test_known_failure_downgrades_cert_alert(tmp_path, db, capsys, no_tg, tls):
    (tmp_path / "known.json").write_text(json.dumps(["cert_expiry"]))
    tls.table["www.greenjobs.ie"] = 5
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["cert_expiry"]["status"] == "note"


def test_cert_from_an_intercepting_proxy_is_unknown_never_ok(tmp_path, db, capsys, no_tg, tls):
    """28 Nov: inside the cloud sandbox every host served a proxy certificate ("Anthropic", 30 d); the dates are the
    proxy's, so the check must say it cannot see the host, never report the site's certificate as fine."""
    tls.table.update({h: (300, "Anthropic") for h in ("greenjobs.ie", "www.greenjobs.ie", "greenjobs.co.uk",
                                                       "www.greenjobs.co.uk", "mail.greenjobs.ie")})
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert c["status"] == "unknown" and "intercepted" in c["message"]


# ------------------------------------------------------------------ CT-log fallback when TLS is intercepted


INTERCEPTED = {h: (300, "Anthropic") for h in G.DEFAULT_CERT_HOSTS.split(",")}


class Resp:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def fake_crtsh(monkeypatch, table, calls=None, spotter=None):
    """table: host -> list of crt.sh rows, or an Exception to raise. spotter: the same for Cert Spotter (default:
    offline, so crt.sh alone decides)."""

    def urlopen(req, timeout=None):
        from urllib.parse import parse_qs, urlsplit

        u = urlsplit(req.full_url)
        if u.netloc == "api.certspotter.com":
            q = parse_qs(u.query)
            v = (spotter or {}).get(q["domain"][0], G.urllib.error.URLError("offline in tests"))
            if isinstance(v, BaseException):
                raise v
            return Resp(json.dumps(v).encode())
        assert u.scheme == "https" and u.netloc == "crt.sh" and timeout == 30.0
        q = parse_qs(u.query)
        assert q["output"] == ["json"] and q["exclude"] == ["expired"]
        assert req.get_header("User-agent") == "greenjobs-ops/1.0"
        if calls is not None:
            calls.append(q["q"][0])
        v = table.get(q["q"][0], [])
        if isinstance(v, BaseException):
            raise v
        return Resp(json.dumps(v).encode())

    monkeypatch.setattr(G.urllib.request, "urlopen", urlopen)


def ct_row(names: str, days: float) -> dict:
    return {"name_value": names, "not_after": (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")}


def test_ct_log_grades_an_intercepted_host_ok(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update(INTERCEPTED)
    calls = []
    fake_crtsh(monkeypatch, {h: [ct_row(h, 80), ct_row(h, 40)] for h in INTERCEPTED}, calls)
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "ok" and "min 80 d left" in c["message"]  # the LATEST not_after counts
    assert "graded from CT log: greenjobs.ie" in c["message"] and sorted(calls) == sorted(INTERCEPTED)


def test_ct_log_expiry_under_min_days_alerts(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update(INTERCEPTED)
    table = {h: [ct_row(h, 90)] for h in INTERCEPTED}
    table["www.greenjobs.co.uk"] = [ct_row("www.greenjobs.co.uk", 10)]
    fake_crtsh(monkeypatch, table)
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 1 and c["status"] == "alert" and "www.greenjobs.co.uk (CT log) 10 d" in c["message"]


def test_crtsh_down_is_unknown(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update({"greenjobs.ie": (300, "Anthropic")})
    fake_crtsh(monkeypatch, {"greenjobs.ie": G.urllib.error.URLError("down")})
    code, out = run(tmp_path, db, "--cert-hosts", "greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "unknown" and "intercepted" in c["message"] and "crt.sh failed" in c["message"]


def test_crtsh_http_error_is_unknown(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update({"greenjobs.ie": (300, "Anthropic")})
    err = G.urllib.error.HTTPError("https://crt.sh/", 502, "bad gateway", {}, None)
    fake_crtsh(monkeypatch, {"greenjobs.ie": err})
    _, out = run(tmp_path, db, "--cert-hosts", "greenjobs.ie", capsys=capsys)
    assert out["checks"]["cert_expiry"]["status"] == "unknown" and "crt.sh HTTP 502" in out["checks"]["cert_expiry"]["message"]


def test_ct_wildcard_match_counts(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update({"mail.greenjobs.ie": (300, "Anthropic")})
    fake_crtsh(monkeypatch, {"mail.greenjobs.ie": [ct_row("*.greenjobs.ie\ngreenjobs.ie", 37)]})
    code, out = run(tmp_path, db, "--cert-hosts", "mail.greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "ok" and "min 37 d left" in c["message"] and "(CT log)" not in c["message"].split(";")[1]


def test_ct_only_exact_or_parent_wildcard_names_match(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table.update({"www.greenjobs.ie": (300, "Anthropic")})
    rows = [ct_row("other.greenjobs.ie", 300), ct_row("*.www.greenjobs.ie", 300), ct_row("*.ie", 300),
            ct_row("www.greenjobs.ie.evil.com", 300)]
    fake_crtsh(monkeypatch, {"www.greenjobs.ie": rows})
    _, out = run(tmp_path, db, "--cert-hosts", "www.greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert c["status"] == "unknown" and "no matching certificate" in c["message"]
    fake_crtsh(monkeypatch, {"www.greenjobs.ie": rows + [ct_row("greenjobs.ie\nwww.greenjobs.ie", 15)]})
    code, out = run(tmp_path, db, "--cert-hosts", "www.greenjobs.ie", capsys=capsys)
    assert code == 1 and out["checks"]["cert_expiry"]["status"] == "alert"  # the exact-name 15 d cert, not the 300 d ones


def test_ct_not_used_when_tls_is_real(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    calls = []
    fake_crtsh(monkeypatch, {}, calls)
    run(tmp_path, db, capsys=capsys)
    assert calls == []


# ------------------------------------------------------------------ state in R2


R2 = "greenjobs-backups/monitor/state.json"


@pytest.fixture
def cf_env(monkeypatch):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")


def fake_r2(monkeypatch, get, put_code=200):
    """get: dict (200 body) or int (HTTP error code). Records every request."""
    log = []

    def urlopen(req, timeout=None):
        log.append((req.get_method(), req.full_url, req.get_header("Authorization"), req.get_header("Content-type"),
                    req.data))
        assert req.full_url == "https://api.cloudflare.com/client/v4/accounts/acct123/r2/buckets/greenjobs-backups/objects/monitor/state.json"
        if req.get_method() == "GET":
            if isinstance(get, int):
                raise G.urllib.error.HTTPError(req.full_url, get, "x", {}, None)
            return Resp(json.dumps(get).encode())
        if put_code != 200:
            raise G.urllib.error.HTTPError(req.full_url, put_code, "x", {}, None)
        return Resp(b'{"success": true}')

    monkeypatch.setattr(G.urllib.request, "urlopen", urlopen)
    return log


def test_r2_load_200_keeps_memory_and_save_puts_json(tmp_path, db, capsys, no_tg, cf_env, monkeypatch):
    prev = {"last_run": iso(NOW - timedelta(hours=1)), "last_heartbeat": iso(NOW - timedelta(hours=1)),
            "unknown_streak": {"cert_expiry": 0}, "suppression_total": 0}
    log = fake_r2(monkeypatch, prev)
    code, out = run(tmp_path, db, "--state-r2", R2, "--send", capsys=capsys)
    assert code == 0 and out["state"] == "r2" and out["state_saved"] is True
    assert out["heartbeat"] == "not_due" and no_tg == []  # heartbeat memory came from R2
    (gm, *_), (pm, _, auth, ctype, body) = log
    assert gm == "GET" and pm == "PUT" and auth == "Bearer fakeTok_0123456789abcdefghijklmnopqrstuv" and ctype == "application/json"
    assert json.loads(body)["last_run"] == iso(NOW)
    assert not (tmp_path / "state" / G.STATE_NAME).exists()  # R2 replaces the local file


def test_r2_load_404_is_empty_state(tmp_path, db, capsys, no_tg, cf_env, monkeypatch):
    log = fake_r2(monkeypatch, 404)
    code, out = run(tmp_path, db, "--state-r2", R2, capsys=capsys)
    assert code == 0 and out["state_saved"] is True and out["heartbeat"] == "due_dry_run"
    assert [m for m, *_ in log] == ["GET", "PUT"]


def test_r2_blind_streak_survives_between_runs(tmp_path, db, capsys, no_tg, cf_env, monkeypatch):
    log = fake_r2(monkeypatch, {"unknown_streak": {"failed_deliveries": 1, "dry_run_after_switch": 1, "mail_caps": 1}})
    code, out = run(tmp_path, tmp_path / "nope.sqlite", "--state-r2", R2, capsys=capsys)
    assert code == 1 and out["checks"]["mail_caps"]["message"].startswith("monitor blind: mail_caps")
    assert json.loads(log[-1][4])["unknown_streak"]["mail_caps"] == 2


def test_r2_save_500_fails_loud(tmp_path, db, capsys, no_tg, cf_env, monkeypatch):
    fake_r2(monkeypatch, 404, put_code=500)
    code, out = run(tmp_path, db, "--state-r2", R2, capsys=capsys)
    assert code == 1 and out["state_saved"] is False and out["state_error"] == "R2 state save HTTP 500"
    assert out["alerts"] == 0


def test_r2_load_error_does_not_overwrite_state(tmp_path, db, capsys, no_tg, cf_env, monkeypatch):
    log = fake_r2(monkeypatch, 503)
    code, out = run(tmp_path, db, "--state-r2", R2, capsys=capsys)
    assert code == 1 and out["state_saved"] is False and "load HTTP 503" in out["state_error"]
    assert [m for m, *_ in log] == ["GET"]  # no PUT of a blank state over the real one


@pytest.mark.parametrize("spec", ["nobucket", "Bad_Bucket/k", "b/../x", "bk/"])
def test_bad_state_r2_is_usage_error(tmp_path, db, spec, cf_env, no_tg):
    assert run(tmp_path, db, "--state-r2", spec)[0] == 2


def test_state_r2_without_env_is_usage_error(tmp_path, db, no_tg):
    assert run(tmp_path, db, "--state-r2", R2)[0] == 2


def test_local_state_save_still_default(tmp_path, db, capsys, no_tg):
    _, out = run(tmp_path, db, capsys=capsys)
    assert out["state"] == "local" and out["state_saved"] is True and (tmp_path / "state" / G.STATE_NAME).exists()


def test_dated_known_failure_downgrades_only_until_its_date(tmp_path):
    p = tmp_path / "known.json"
    p.write_text('[{"check": "cert_expiry", "until": "2026-12-03T15:00:00Z", "why": "x"}, "mail_caps"]', encoding="utf-8")
    before = G.load_known(p, datetime(2026, 12, 3, 14, 59, tzinfo=timezone.utc))
    after = G.load_known(p, datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc))
    assert before == {"cert_expiry", "mail_caps"} and after == {"mail_caps"}
    p.write_text('[{"check": "cert_expiry"}]', encoding="utf-8")
    with pytest.raises(ValueError):
        G.load_known(p, NOW)


def test_shipped_known_failures_file_is_valid():
    assert G.load_known(G.DEFAULT_KNOWN, datetime(2026, 11, 28, tzinfo=timezone.utc)) == {"cert_expiry"}


# ------------------------------------------------------------------ no_applications (broken apply form)


DAY2 = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)  # 14:00 Dublin (GMT in December), a day after the switch


def add_app_src(db: Path, source: str, created: datetime) -> None:
    global _n
    _n += 1
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO applications (id, site, source, source_id, job_id, applicant_name, applicant_email, delivery_status,"
        " dedupe_key, submitted_at, created_at, updated_at) VALUES (?, 'ie', ?, ?, 'j1', 'A', 'a@example.com', 'sent', ?, ?, ?, ?)",
        (f"s{_n}", source, f"src{_n}", f"ks{_n}", iso(created), iso(created), iso(created)),
    )
    con.commit()
    con.close()


def test_no_applications_in_daytime_window_alerts(tmp_path, db, capsys, no_tg):
    add_app_src(db, "apply", DAY2 - timedelta(hours=7))  # outside the 6 h window
    add_app_src(db, "strategies", DAY2 - timedelta(hours=1))  # imported history does not count
    code, out = run(tmp_path, db, capsys=capsys, now=DAY2)
    c = out["checks"]["no_applications"]
    assert code == 1 and c["status"] == "alert" and c["count"] == 0
    assert c["message"] == "0 applications made on the new site in the last 6 daytime h"


def test_one_new_application_keeps_it_quiet(tmp_path, db, capsys, no_tg):
    add_app_src(db, "apply", DAY2 - timedelta(hours=5, minutes=50))
    code, out = run(tmp_path, db, capsys=capsys, now=DAY2)
    assert code == 0 and out["checks"]["no_applications"] == {
        "status": "ok", "count": 1, "message": "1 applications made on the new site in the last 6 daytime h"}


def test_quiet_hours_flag_changes_the_window(tmp_path, db, capsys, no_tg):
    add_app_src(db, "apply", DAY2 - timedelta(hours=3))
    code, _ = run(tmp_path, db, capsys=capsys, now=DAY2)
    assert code == 0
    code, out = run(tmp_path, db, "--quiet-hours", "2", capsys=capsys, now=DAY2)
    assert code == 1 and out["checks"]["no_applications"]["status"] == "alert"


def test_no_applications_before_switch_is_not_checked(tmp_path, db, capsys, no_tg):
    early = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)
    code, out = run(tmp_path, db, capsys=capsys, now=early)
    c = out["checks"]["no_applications"]
    assert code == 0 and c["status"] == "ok" and "before the live switch" in c["message"]


def test_no_applications_waits_for_a_full_window_after_the_switch(tmp_path, db, capsys, no_tg):
    code, out = run(tmp_path, db, capsys=capsys, now=NOW)  # 3 h after the switch
    assert code == 0 and "since the live switch: not checked" in out["checks"]["no_applications"]["message"]
    code, out = run(tmp_path, db, capsys=capsys, now=datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc))
    assert code == 1 and out["checks"]["no_applications"]["status"] == "alert"


@pytest.mark.parametrize(
    "now, active",
    [
        (datetime(2026, 12, 10, 6, 59, tzinfo=timezone.utc), False),  # 06:59 GMT
        (datetime(2026, 12, 10, 7, 0, tzinfo=timezone.utc), True),  # 07:00 GMT
        (datetime(2026, 12, 10, 21, 59, tzinfo=timezone.utc), True),  # 21:59 GMT
        (datetime(2026, 12, 10, 22, 0, tzinfo=timezone.utc), False),  # 22:00 GMT
        (datetime(2027, 6, 15, 5, 59, tzinfo=timezone.utc), False),  # 06:59 IST (UTC+1)
        (datetime(2027, 6, 15, 6, 0, tzinfo=timezone.utc), True),  # 07:00 IST
        (datetime(2027, 6, 15, 20, 59, tzinfo=timezone.utc), True),  # 21:59 IST
        (datetime(2027, 6, 15, 21, 0, tzinfo=timezone.utc), False),  # 22:00 IST: 21:00 UTC is already quiet
    ],
)
def test_quiet_hours_follow_dublin_local_time(tmp_path, db, capsys, no_tg, now, active):
    code, out = run(tmp_path, db, capsys=capsys, now=now)
    c = out["checks"]["no_applications"]
    if active:
        assert c["status"] == "alert" and code == 1
    else:
        assert c["status"] == "ok" and "quiet hours" in c["message"]


def test_window_skips_the_night_so_mornings_do_not_false_alarm(tmp_path, db, capsys, no_tg):
    """At 07:30 the 6 daytime hours reach back to 16:30 the day before: an evening application counts."""
    morning = datetime(2026, 12, 10, 7, 30, tzinfo=timezone.utc)
    add_app_src(db, "apply", datetime(2026, 12, 9, 17, 0, tzinfo=timezone.utc))
    code, out = run(tmp_path, db, capsys=capsys, now=morning)
    assert code == 0 and out["checks"]["no_applications"]["count"] == 1
    tz = G.ZoneInfo("Europe/Dublin")
    assert G.active_window_start(morning, 6, tz) == datetime(2026, 12, 9, 16, 30, tzinfo=timezone.utc)


# ------------------------------------------------------------------ signin_links (sign-in mail not arriving)


def add_tokens(db: Path, issued: int, used: int, at: datetime, purpose: str = "sign_in") -> None:
    global _n
    con = sqlite3.connect(db)
    for i in range(issued):
        _n += 1
        con.execute(
            "INSERT INTO account_login_tokens (token_hash, email_hash, purpose, site, expires_at, used_at, created_at)"
            " VALUES (?, ?, ?, 'ie', ?, ?, ?)",
            (f"t{_n}", f"e{_n}", purpose, iso(at + timedelta(minutes=15)),
             iso(at + timedelta(minutes=2)) if i < used else None, iso(at)),
        )
    con.commit()
    con.close()


def test_many_links_few_used_alerts(tmp_path, db, capsys, no_tg):
    add_tokens(db, 10, 1, NOW - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys)
    c = out["checks"]["signin_links"]
    assert code == 1 and c["status"] == "alert" and c["issued"] == 10 and c["used"] == 1
    assert c["message"].startswith("10 sign-in links issued, 1 used in the last 6 h")


def test_links_used_at_20_percent_or_more_are_ok(tmp_path, db, capsys, no_tg):
    add_tokens(db, 10, 2, NOW - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["signin_links"]["status"] == "ok"


def test_fewer_than_10_links_never_alert(tmp_path, db, capsys, no_tg):
    add_tokens(db, 9, 0, NOW - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["signin_links"]["issued"] == 9


def test_old_pre_switch_and_recover_tokens_do_not_count(tmp_path, db, capsys, no_tg):
    later = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    add_tokens(db, 20, 0, later - timedelta(hours=7))  # outside the 6 h window
    add_tokens(db, 20, 0, later - timedelta(hours=1), purpose="recover")
    add_app_src(db, "apply", later - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys, now=later)
    assert code == 0 and out["checks"]["signin_links"]["issued"] == 0
    add_tokens(db, 20, 0, datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc))  # dry-run tests before the switch
    code, out = run(tmp_path, db, capsys=capsys)
    assert code == 0 and out["checks"]["signin_links"]["issued"] == 0


def test_signin_links_before_switch_is_not_checked(tmp_path, db, capsys, no_tg):
    early = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    add_tokens(db, 30, 0, early - timedelta(hours=1))
    code, out = run(tmp_path, db, capsys=capsys, now=early)
    c = out["checks"]["signin_links"]
    assert code == 0 and c["status"] == "ok" and "before the live switch" in c["message"]


def test_signin_summary_has_counts_not_hashes(tmp_path, db, capsys, no_tg):
    add_tokens(db, 12, 0, NOW - timedelta(hours=1))
    _, out = run(tmp_path, db, capsys=capsys)
    blob = json.dumps(out)
    assert '"t' + str(_n) + '"' not in blob and "e" + str(_n) not in blob


# ------------------------------------------------------------------ cf_token_expiry


D1_OK = {"success": True, "errors": [], "result": [{"success": True, "results": [{"n": 1, "issued": 0, "used": 0}]}]}


def fake_cf(monkeypatch, verify, calls=None):
    """D1 queries answer D1_OK; the token verify answers `verify` (dict body, or an Exception to raise)."""

    def urlopen(req, timeout=None):
        if req.full_url == G.TOKEN_VERIFY_URL:
            if calls is not None:
                calls.append((req.get_method(), req.get_header("Authorization"), timeout))
            if isinstance(verify, BaseException):
                raise verify
            return Resp(json.dumps(verify).encode())
        assert "/d1/database/" in req.full_url
        return Resp(json.dumps(D1_OK).encode())

    monkeypatch.setattr(G.urllib.request, "urlopen", urlopen)


def http_run(tmp_path, *extra, now=NOW):
    return G.main(["--state-dir", str(tmp_path / "s"), "--known-failures", str(tmp_path / "k.json"),
                   "--switch-at", SWITCH, "--now", iso(now), "--cert-hosts", "", *extra])


def verify_body(expires="2026-12-31T22:59:59Z", status="active"):
    r = {"id": "abc", "status": status}
    if expires is not None:
        r["expires_on"] = expires
    return {"success": True, "errors": [], "messages": [], "result": r}


@pytest.fixture
def cf_http_env(monkeypatch):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "sekretFakeCfToken0123456789abcdefABCDEF")


def test_token_far_from_expiry_is_ok_and_uses_the_d1_bearer(tmp_path, capsys, monkeypatch, no_tg, cf_http_env):
    calls = []
    fake_cf(monkeypatch, verify_body(), calls)
    http_run(tmp_path)
    cap = capsys.readouterr()
    c = json.loads(cap.out)["checks"]["cf_token_expiry"]
    assert c["status"] == "ok" and c["days_left"] == 28 and "2026-12-31T22:59:59Z" in c["message"]
    assert calls == [("GET", "Bearer sekretFakeCfToken0123456789abcdefABCDEF", 20.0)] and "sekret" not in cap.out + cap.err


def test_token_under_min_days_alerts(tmp_path, capsys, monkeypatch, no_tg, cf_http_env):
    fake_cf(monkeypatch, verify_body())
    code = http_run(tmp_path, now=datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc))  # 13.5 d left
    c = json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]
    assert code == 1 and c["status"] == "alert" and c["days_left"] == 13


def test_token_just_above_min_days_is_ok_and_flag_moves_it(tmp_path, capsys, monkeypatch, no_tg, cf_http_env):
    fake_cf(monkeypatch, verify_body())
    at = datetime(2026, 12, 17, 22, 0, tzinfo=timezone.utc)  # 14.04 d left
    http_run(tmp_path, now=at)
    assert json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]["status"] == "ok"
    http_run(tmp_path, "--token-min-days", "30", now=at)
    assert json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]["status"] == "alert"


def test_token_without_expiry_is_ok(tmp_path, capsys, monkeypatch, no_tg, cf_http_env):
    fake_cf(monkeypatch, verify_body(expires=None))
    http_run(tmp_path)
    c = json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]
    assert c["status"] == "ok" and "no expiry" in c["message"]


@pytest.mark.parametrize(
    "verify, needle",
    [
        (G.urllib.error.HTTPError(G.TOKEN_VERIFY_URL, 401, "no", {}, None), "token verify HTTP 401"),
        (G.urllib.error.URLError("down"), "token verify failed"),
        ({"success": False, "errors": [{"message": "Invalid API Token"}], "result": None}, "not successful"),
        (verify_body(status="disabled"), "token status"),
        (verify_body(expires="soon"), "not an ISO date"),
    ],
)
def test_token_verify_failures_are_unknown_then_blind(tmp_path, capsys, monkeypatch, no_tg, cf_http_env, verify, needle):
    fake_cf(monkeypatch, verify)
    http_run(tmp_path)
    c = json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]
    assert c["status"] == "unknown" and needle in c["message"]
    assert http_run(tmp_path) == 1
    assert json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]["message"].startswith("monitor blind")


def test_token_check_without_token_is_unknown(tmp_path, capsys, monkeypatch, no_tg):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct123")
    http_run(tmp_path)
    c = json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]
    assert c["status"] == "unknown" and "not set" in c["message"]


def test_token_check_skipped_in_sqlite_mode(tmp_path, db, capsys, no_tg, monkeypatch):
    calls = []
    fake_cf(monkeypatch, verify_body(), calls)
    _, out = run(tmp_path, db, capsys=capsys)
    assert out["checks"]["cf_token_expiry"]["status"] == "ok" and calls == []


def test_known_failure_downgrades_token_alert(tmp_path, capsys, monkeypatch, no_tg, cf_http_env):
    (tmp_path / "k.json").write_text(json.dumps(["cf_token_expiry"]))
    fake_cf(monkeypatch, verify_body(expires=iso(NOW + timedelta(days=2))))
    http_run(tmp_path)
    assert json.loads(capsys.readouterr().out)["checks"]["cf_token_expiry"]["status"] == "note"


@pytest.mark.parametrize("extra", [["--quiet-hours", "0"], ["--token-min-days", "-1"]])
def test_new_flag_usage_errors_exit_2(tmp_path, db, extra, no_tg):
    assert run(tmp_path, db, *extra)[0] == 2


# ------------------------------------------------------------------ Cloudflare edge-certificate fallback (4 Dec)


def fake_cf_edge(monkeypatch, zones, records, packs, calls=None, crtsh_rows=None):
    """Cloudflare API stand-in. zones: name -> id; records: host -> proxied bool; packs: zone id -> pack list.
    crt.sh / Cert Spotter answer from crtsh_rows (default: offline)."""

    def urlopen(req, timeout=None):
        from urllib.parse import parse_qs, urlsplit

        u = urlsplit(req.full_url)
        q = parse_qs(u.query)
        if u.netloc != "api.cloudflare.com":
            if crtsh_rows is None:
                raise G.urllib.error.URLError("offline in tests")
            host = (q.get("q") or q.get("domain"))[0]
            return Resp(json.dumps(crtsh_rows.get(host, [])).encode())
        assert req.get_method() == "GET" and req.get_header("Authorization", "").startswith("Bearer ")
        if calls is not None:
            calls.append(u.path)
        path = u.path.removeprefix("/client/v4")
        if path == "/zones":
            z = zones.get(q["name"][0])
            res = [{"id": z, "name": q["name"][0]}] if z else []
        elif path.endswith("/dns_records"):
            h = q["name"][0]
            res = [{"name": h, "type": "CNAME", "proxied": records[h]}] if h in records else []
        elif path.endswith("/ssl/certificate_packs"):
            res = packs.get(path.split("/")[2], [])
        else:
            raise AssertionError(path)
        return Resp(json.dumps({"success": True, "result": res,
                                "result_info": {"page": 1, "total_pages": 1}}).encode())

    monkeypatch.setattr(G.urllib.request, "urlopen", urlopen)


ZIE = "91654829654b1f1e9c347e3e067fd2a9"


def pack(status, cert_status, hosts, days):
    exp = (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    return {"status": status, "certificates": [{"status": cert_status, "hosts": hosts, "expires_on": exp}]}


def test_cloud_session_grades_proxied_hosts_from_cloudflare_edge_certs(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    """4 Dec 12:03 and 13:03: every host intercepted ("Anthropic") and crt.sh 429/502, so cert_expiry went blind. With
    a token the active edge certificate pack grades the host: the earliest active cert, never a backup or pending one."""
    tls.table.update({"greenjobs.ie": (300, "Anthropic"), "www.greenjobs.ie": (300, "Anthropic")})
    packs = {ZIE: [pack("active", "active", ["greenjobs.ie", "*.greenjobs.ie"], 82),
                   pack("backup_issued", "backup_issued", ["greenjobs.ie", "*.greenjobs.ie"], 5),
                   pack("pending_validation", "pending", ["greenjobs.ie"], 3)]}
    fake_cf_edge(monkeypatch, {"greenjobs.ie": ZIE}, {"greenjobs.ie": True, "www.greenjobs.ie": True}, packs)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    code, out = run(tmp_path, db, "--cert-hosts", "greenjobs.ie,www.greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "ok" and "min 82 d left" in c["message"]
    assert "graded from Cloudflare edge certificates: greenjobs.ie, www.greenjobs.ie" in c["message"]


def test_cloudflare_edge_cert_under_min_days_alerts(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table["www.greenjobs.ie"] = (300, "Anthropic")
    fake_cf_edge(monkeypatch, {"greenjobs.ie": ZIE}, {"www.greenjobs.ie": True},
            {ZIE: [pack("active", "active", ["greenjobs.ie", "*.greenjobs.ie"], 9)]})
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    code, out = run(tmp_path, db, "--cert-hosts", "www.greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 1 and c["status"] == "alert" and "www.greenjobs.ie (Cloudflare edge) 9 d" in c["message"]


def test_unproxied_host_falls_back_to_ct_log(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    """A DNS-only host is not served by the Cloudflare edge: its pack says nothing about it, the CT log decides."""
    tls.table["shop.greenjobs.ie"] = (300, "Anthropic")
    fake_cf_edge(monkeypatch, {"greenjobs.ie": ZIE}, {"shop.greenjobs.ie": False},
            {ZIE: [pack("active", "active", ["greenjobs.ie", "*.greenjobs.ie"], 80)]},
            crtsh_rows={"shop.greenjobs.ie": [ct_row("shop.greenjobs.ie", 12)]})
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    code, out = run(tmp_path, db, "--cert-hosts", "shop.greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 1 and "shop.greenjobs.ie (CT log) 12 d" in c["message"]


def test_certspotter_grades_when_crtsh_is_rate_limited(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table["greenjobs.ie"] = (300, "Anthropic")
    err = G.urllib.error.HTTPError("https://crt.sh/", 429, "too many", {}, None)
    exp = (NOW + timedelta(days=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fake_crtsh(monkeypatch, {"greenjobs.ie": err},
               spotter={"greenjobs.ie": [{"dns_names": ["*.greenjobs.ie", "greenjobs.ie"], "not_after": exp},
                                         {"dns_names": ["other.example"], "not_after": exp}]})
    code, out = run(tmp_path, db, "--cert-hosts", "greenjobs.ie", capsys=capsys)
    c = out["checks"]["cert_expiry"]
    assert code == 0 and c["status"] == "ok" and "min 60 d left" in c["message"] and "CT log" in c["message"]


def test_every_fallback_down_stays_unknown_and_names_each(tmp_path, db, capsys, no_tg, tls, monkeypatch):
    tls.table["greenjobs.ie"] = (300, "Anthropic")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    _, out = run(tmp_path, db, "--cert-hosts", "greenjobs.ie", capsys=capsys)  # urlopen offline for everything
    m = out["checks"]["cert_expiry"]["message"]
    assert out["checks"]["cert_expiry"]["status"] == "unknown"
    assert "Cloudflare edge: Cloudflare API failed" in m and "crt.sh failed" in m and "certspotter failed" in m


def test_mail_host_without_a_public_cert_is_not_a_default_cert_host():
    assert "mail.greenjobs.ie" not in G.DEFAULT_CERT_HOSTS.split(",")
