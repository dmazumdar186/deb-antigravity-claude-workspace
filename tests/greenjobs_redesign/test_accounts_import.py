"""Accounts import (every account holder) + the reconciliation release gate, on synthetic exports with the REAL headers.

Fixtures: tests/greenjobs_redesign/fixtures/strategies/accounts/ (make_fixtures.py; fake people only).
"""

from __future__ import annotations

import glob
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(PKG))
import accounts_import as ai  # noqa: E402
import reconcile_accounts as rc  # noqa: E402
import strategies_import as si  # noqa: E402

F = ROOT / "tests/greenjobs_redesign/fixtures/strategies/accounts"
D1 = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/d1"
HEADERS = json.loads(
    (
        ROOT
        / "deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json"
    ).read_text()
)["sites"]

IE_ARGS = [
    "--site",
    "ie",
    "--registration-csv",
    str(F / "ie_registration.csv"),
    "--profiles-csv",
    str(F / "ie_profiles.csv"),
    "--alerts-csv",
    str(F / "ie_alerts.csv"),
    "--saved-jobs-csv",
    str(F / "ie_saved_jobs.csv"),
    "--recruiters-csv",
    str(F / "ie_recruiters.csv"),
    "--cv-dir",
    str(F / "cvs"),
]


def fresh_db(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path)
    c.isolation_level = None
    c.executescript((D1 / "schema.sql").read_text())
    for m in sorted(glob.glob(str(D1 / "migrations/*.sql"))):
        c.executescript("BEGIN;\n" + Path(m).read_text() + "\nCOMMIT;")
    return c


def run_import(
    tmp_path: Path, extra: list[str] | None = None, args=IE_ARGS
) -> tuple[int, dict, Path]:
    sql = tmp_path / "acct.sql"
    code, summary = ai.run([*args, "--emit-sql", str(sql), *(extra or [])])
    return code, summary, sql


def test_fixture_headers_are_the_real_ones():
    reg = (F / "ie_registration.csv").read_text().splitlines()[0].split(",")
    assert reg == HEADERS["ie"]["Members registration details"]
    rec = (F / "ie_recruiters.csv").read_text().splitlines()[0].split(",")
    assert rec == HEADERS["ie"]["Recruiters"]


def test_every_holder_imported_no_retention_no_consent_filter(tmp_path):
    code, s, sql = run_import(tmp_path)
    assert code == 0 and s["status"] == "ok"
    st = s["stats"]
    assert (
        st["candidates"] == 6 and st["employers"] == 2
    )  # incl. the 2013 login (outside any retention) and Consent=0
    assert st["needs_recovery"] == {"email_absent": 2, "email_invalid": 1}
    # recorded consent (5001) -> 2 active alerts, no re-confirmation; Consent=0 (5002) -> kept pending, no mail
    assert st["alerts_emitted"] == 3 and st["alerts_active"] == 2
    assert st["alerts_pending_no_mail"] == 1 and st["alerts_pending_confirm_mail"] == 0
    assert st["cv_found"] == 1 and st["cv_not_supplied"] == 1
    out = json.dumps(s)
    for pii in ("ana.test@example.com", "shared@example.com", "Ana", "+353"):
        assert pii not in out, pii  # the summary carries counts only
    assert {m["field"] for m in s["must_request_from_strategies"]} >= {
        "saved jobs (wish list)",
        "CV files",
    }


def test_sql_idempotent_and_cross_site_one_account(tmp_path):
    _c, _s, sql_ie = run_import(tmp_path)
    uk = tmp_path / "uk.sql"
    assert (
        ai.run(
            [
                "--site",
                "uk",
                "--registration-csv",
                str(F / "uk_registration.csv"),
                "--emit-sql",
                str(uk),
            ]
        )[0]
        == 0
    )
    c = fresh_db(tmp_path / "d1.sqlite")
    counts = []
    for _ in range(2):
        c.executescript(sql_ie.read_text())
        c.executescript(uk.read_text())
        counts.append(
            [
                c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in (
                    "accounts",
                    "account_sources",
                    "account_saved_jobs",
                    "alert_subscriptions",
                    "account_cvs",
                    "employer_accounts",
                )
            ]
        )
    assert counts[0] == counts[1] == [8, 9, 2, 3, 1, 1]
    shared = c.execute(
        "SELECT a.id, COUNT(*) FROM accounts a JOIN account_sources s ON s.account_id = a.id WHERE a.email_norm = 'shared@example.com'"
    ).fetchone()
    assert shared[1] == 2  # IE 5002 + UK 7001: one login identity reaches both boards
    assert sorted(c.execute("SELECT status FROM alert_subscriptions").fetchall()) == [
        ("active",),
        ("active",),
        ("pending",),
    ]
    # a holder's own edit and deletion survive a re-import
    c.execute(
        "UPDATE accounts SET first_name = 'Anna' WHERE email_norm = 'ana.test@example.com'"
    )
    c.execute(
        "UPDATE accounts SET status = 'deleted', email_norm = NULL WHERE id = (SELECT account_id FROM account_sources WHERE source_id = '5006')"
    )
    c.executescript(sql_ie.read_text())
    assert c.execute(
        "SELECT first_name FROM accounts WHERE email_norm = 'ana.test@example.com'"
    ).fetchone() == ("Anna",)
    assert c.execute(
        "SELECT status FROM accounts WHERE id = (SELECT account_id FROM account_sources WHERE source_id = '5006')"
    ).fetchone() == ("deleted",)
    assert c.execute(
        "SELECT COUNT(*) FROM accounts WHERE email_norm = 'cv.missing@example.com'"
    ).fetchone() == (0,)


def test_missing_id_is_a_loud_gate(tmp_path):
    bad = tmp_path / "reg.csv"
    lines = (F / "ie_registration.csv").read_text().splitlines()
    cells = lines[1].split(",")
    cells[1] = ""  # CandidatePK blank
    bad.write_text("\n".join([lines[0], ",".join(cells), *lines[2:]]) + "\n")
    code, s = ai.run(
        [
            "--site",
            "ie",
            "--registration-csv",
            str(bad),
            "--emit-sql",
            str(tmp_path / "x.sql"),
        ]
    )
    assert (
        code == 3 and s["status"] == "gate_failed" and not (tmp_path / "x.sql").exists()
    )


def test_inputs_inside_repo_refused_outside_fixtures(tmp_path):
    with pytest.raises(si.UsageError):
        ai.run(["--site", "ie", "--registration-csv", str(ROOT / "README.md")])


def recon(tmp_path, db: Path, manifest: dict | None, extra=None):
    args = [*IE_ARGS, "--d1-sqlite", str(db), "--out", str(tmp_path / "rep.json")]
    if manifest is not None:
        (tmp_path / "m.json").write_text(json.dumps(manifest))
        args += ["--cv-manifest", str(tmp_path / "m.json")]
    code = rc.main(args + (extra or []))
    return code, json.loads((tmp_path / "rep.json").read_text())


def manifest_for(c: sqlite3.Connection, ok=True) -> dict:
    rows = c.execute(
        "SELECT store_key, sha256 FROM account_cvs WHERE status = 'current'"
    ).fetchall()
    return {
        "cvs": [
            {"key": k, "sha256": s, "present": ok, "stored_sha256": s if ok else None}
            for k, s in rows
        ]
    }


def test_reconcile_fails_without_tickets_then_passes(tmp_path):
    _c, _s, sql = run_import(tmp_path)
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    code, rep = recon(tmp_path, db, manifest_for(c))
    assert code == 1 and rep["gate"] == "fail"
    t = rep["totals"]
    assert t["source_accounts"] == 8 and t.get("missing", 0) == 0
    assert (
        t["needs-staff-recovery"] == 4 and t["needs-staff-recovery_without_ticket"] == 4
    )  # 3 emails + 1 CV not in export
    # staff open a ticket per needs-recovery account -> gate passes
    for r in rep["accounts"]:
        if r["status"] == "needs-staff-recovery":
            c.execute(
                "INSERT INTO account_recoveries (id, account_id, kind, ticket, status, requested_by, created_at, updated_at) "
                "VALUES (?, ?, 'other', 'GJ-1', 'pending', 'staff@greenjobs.ie', 't', 't')",
                (f"rcv:{r['account_id']}", r["account_id"]),
            )
    code, rep = recon(tmp_path, db, manifest_for(c))
    assert code == 0 and rep["gate"] == "pass" and rep["totals"]["imported"] == 4
    ana = next(r for r in rep["accounts"] if r["source_id"] == "5001")
    assert ana["saved_jobs"] == {"expected": 2, "found": 2} and ana["alerts"] == {
        "expected": 2,
        "found": 2,
    }
    assert ana["cv"]["store_sha256_match"] is True and ana["email"].startswith("a***@")
    assert "ana.test@example.com" not in (tmp_path / "rep.json").read_text()


@pytest.mark.parametrize(
    "damage,reason",
    [
        (
            "DELETE FROM account_saved_jobs WHERE job_id = 'ie:strat:1002'",
            "saved_jobs 1/2",
        ),
        (
            "DELETE FROM alert_subscriptions WHERE query_json LIKE '%Solar%'",
            "alerts 1/2",
        ),
        (
            "UPDATE accounts SET email_norm = 'other@example.com' WHERE email_norm = 'ana.test@example.com'",
            "email_mismatch",
        ),
        ("DELETE FROM account_sources WHERE source_id = '5001'", "account_absent"),
        ("DELETE FROM employer_accounts", "employer_mapping_absent"),
        ("UPDATE account_cvs SET sha256 = '" + "0" * 64 + "'", "cv_absent_in_d1"),
    ],
)
def test_reconcile_fail_cases(tmp_path, damage, reason):
    _c, _s, sql = run_import(tmp_path)
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    m = manifest_for(c)
    c.execute(
        "INSERT INTO account_recoveries (id, account_id, kind, ticket, status, requested_by, created_at, updated_at) "
        "SELECT 'rcv:' || id, id, 'other', 'GJ-2', 'pending', 's', 't', 't' FROM accounts WHERE status = 'needs_recovery' OR email_norm = 'cv.missing@example.com'"
    )
    c.execute(damage)
    code, rep = recon(tmp_path, db, m)
    assert code == 1 and rep["totals"]["missing"] >= 1
    assert any(reason in " ".join(r["reasons"]) for r in rep["accounts"]), [
        r["reasons"] for r in rep["accounts"]
    ]


def test_reconcile_cv_store_mismatch_and_unverified(tmp_path):
    _c, _s, sql = run_import(tmp_path)
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    c.execute(
        "INSERT INTO account_recoveries (id, account_id, kind, ticket, status, requested_by, created_at, updated_at) "
        "SELECT 'rcv:' || id, id, 'other', 'GJ-3', 'pending', 's', 't', 't' FROM accounts"
    )
    assert recon(tmp_path, db, manifest_for(c, ok=False))[0] == 1
    code, rep = recon(tmp_path, db, None)
    assert code == 1 and any(
        "cv_store_unverified" in " ".join(r["reasons"]) for r in rep["accounts"]
    )
    assert recon(tmp_path, db, manifest_for(c))[0] == 0


def test_reconcile_deleted_by_holder_is_not_missing(tmp_path):
    _c, _s, sql = run_import(tmp_path)
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    c.execute(
        "UPDATE accounts SET status = 'deleted', email_norm = NULL WHERE email_norm = 'ana.test@example.com'"
    )
    code, rep = recon(tmp_path, db, manifest_for(c))
    ana = next(r for r in rep["accounts"] if r["source_id"] == "5001")
    assert ana["status"] == "deleted-by-holder"


def test_dispatch_through_strategies_import(tmp_path, capsys):
    code = si.main(
        [
            "--report",
            "accounts",
            "--site",
            "uk",
            "--registration-csv",
            str(F / "uk_registration.csv"),
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["tool"] == "accounts_import" and out["accounts"] == 1


def test_cv_manifest_plan(tmp_path):
    plan = tmp_path / "cv.json"
    code, _s, _sql = run_import(tmp_path, ["--cv-manifest-out", str(plan)])
    doc = json.loads(plan.read_text())
    assert code == 0 and len(doc["cvs"]) == 1
    want = hashlib.sha256((F / "cvs/ie/5001/ana_cv.pdf").read_bytes()).hexdigest()
    assert (
        doc["cvs"][0]["sha256"] == want
        and doc["cvs"][0]["key"].endswith(".pdf")
        and "ana" not in doc["cvs"][0]["key"]
    )
# --------------------------------------------------------------------------- migration 0008

FM = ROOT / "tests/greenjobs_redesign/fixtures/strategies/accounts_mail"
MAIL_ARGS = [
    "--site",
    "ie",
    "--registration-csv",
    str(FM / "ie_registration.csv"),
    "--alerts-csv",
    str(FM / "ie_alerts.csv"),
    "--recruiters-csv",
    str(FM / "ie_recruiters.csv"),
    "--passwords-csv",
    str(FM / "ie_passwords_sha1.csv"),
    "--legacy-hash-scheme",
    "sha1",
    "--suppression-csv",
    str(FM / "ie_suppression.csv"),
]


def test_mail_fixture_headers_are_the_real_ones():
    jbe = next(k for k in HEADERS["ie"] if k.startswith("Jobs By Email"))
    assert (FM / "ie_alerts.csv").read_text().splitlines()[0].split(",") == HEADERS[
        "ie"
    ][jbe]
    assert (FM / "ie_registration.csv").read_text().splitlines()[0].split(
        ","
    ) == HEADERS["ie"]["Members registration details"]


def test_0008_sql_idempotent_hashes_never_in_summary(tmp_path):
    code, s, sql = run_import(tmp_path, args=MAIL_ARGS)
    assert code == 0, s
    st = s["stats"]
    assert (
        st["passwords"] == 2
        and st["passwords_unusable"] == {"password_unreadable": 1}
        and st["login_names"] == 1
    )
    assert (
        st["alerts_active"] == 14
        and st["alerts_pending_confirm_mail"] == 0  # 24 Nov: no confirm mail by default (--alert-policy hold)
        and st["alerts_held_no_consent"] == 1
        and st["alerts_over_cap"] == 1
    )
    assert st["suppressed"] == {
        "unsubscribe:alerts": 1,
        "hard_bounce:all": 1,
        "complaint:list": 1,
        "unsubscribe:list": 1,
    }
    assert (
        st["suppression_not_suppressed_soft_bounce"] == 1
        and st["suppression_email_unreadable"] == 1
    )
    out = json.dumps(s)
    sha1 = hashlib.sha1(b"Keen-pass-1").hexdigest()
    for secret in (sha1, "not-a-sha1", "gone@example.com", "greenboss"):
        assert secret.lower() not in out.lower(), secret
    c = fresh_db(tmp_path / "d1.sqlite")
    counts = []
    for _ in range(2):
        c.executescript(sql.read_text())
        counts.append(
            [
                c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in (
                    "account_passwords",
                    "account_login_names",
                    "mail_suppression",
                    "alert_subscriptions",
                    "alert_import_consent",
                    "alert_meta",
                )
            ]
        )
    assert counts[0] == counts[1] == [2, 1, 4, 17, 17, 12]  # 14 consented, 2 of them suppressed (imported unsubscribed: no meta)


def test_plaintext_is_hashed_at_import_and_never_written(tmp_path):
    import base64

    pw = tmp_path / "pw.csv"
    pw.write_text("CandidatePK,Password\n6101,Plain-Text-Secret\n", encoding="utf-8")
    code, s, sql = run_import(
        tmp_path,
        args=[
            "--site",
            "ie",
            "--registration-csv",
            str(FM / "ie_registration.csv"),
            "--passwords-csv",
            str(pw),
            "--legacy-hash-scheme",
            "plaintext",
        ],
    )
    assert code == 0 and s["stats"]["passwords"] == 1
    text = sql.read_text()
    assert "Plain-Text-Secret" not in text and "'gj-pbkdf2-sha256'" in text
    c = fresh_db(tmp_path / "d1.sqlite")
    c.executescript(text)
    h, salt, it = c.execute(
        "SELECT hash, salt, iterations FROM account_passwords"
    ).fetchone()
    assert it == 100000
    assert base64.b64decode(h) == hashlib.pbkdf2_hmac(
        "sha256", b"Plain-Text-Secret", base64.b64decode(salt), it, 32
    )


@pytest.mark.parametrize(
    "scheme,value,salt,iters,ok",
    [
        ("md5", hashlib.md5(b"x").hexdigest(), None, None, True),
        (
            "md5",
            hashlib.sha1(b"x").hexdigest(),
            None,
            None,
            False,
        ),  # wrong length for md5
        ("sha256", hashlib.sha256(b"x").hexdigest().upper(), None, None, True),
        (
            "sha1-salt-pre",
            hashlib.sha1(b"x").hexdigest(),
            None,
            None,
            False,
        ),  # salt missing
        ("sha1-salt-pre", hashlib.sha1(b"x").hexdigest(), "NaCl", None, True),
        (
            "bcrypt",
            "$2b$04$manymanymanymanymanymuzGccho6/WJm/IvxaF.O8J8F/ITuKNAy",
            None,
            None,
            True,
        ),
        ("bcrypt", "$2x$04$abc", None, None, False),
        ("pbkdf2-sha256", "q83vEjRWeJA=", "s", "1000", True),
        (
            "pbkdf2-sha256",
            "q83vEjRWeJA=",
            "s",
            "200000",
            False,
        ),  # above the Workers PBKDF2 limit: email link
        ("pbkdf2-sha256", "q83vEjRWeJA=", None, "1000", False),
    ],
)
def test_password_record_formats(scheme, value, salt, iters, ok):
    rec, why = ai.password_record(scheme, value, salt, iters)
    assert (rec is not None) == ok, why
    if not ok:
        assert value not in (why or "")


def test_passwords_need_a_scheme_and_suppression_needs_a_type(tmp_path):
    assert (
        ai.main(["--site", "ie", "--passwords-csv", str(FM / "ie_passwords_sha1.csv")])
        == 2
    )
    sup = tmp_path / "s.csv"
    sup.write_text("Email\nx@example.com\n", encoding="utf-8")
    assert ai.main(["--site", "ie", "--suppression-csv", str(sup)]) == 2
    code, s = ai.run(
        [
            "--site",
            "ie",
            "--suppression-csv",
            str(sup),
            "--suppression-default",
            "hard_bounce",
        ]
    )
    assert code == 0 and s["stats"]["suppressed"] == {"hard_bounce:all": 1}


@pytest.mark.parametrize(
    "raw,kind",
    [
        ("Unsubscribed", "unsubscribe"),
        ("opt-out", "unsubscribe"),
        ("Hard Bounce", "hard_bounce"),
        ("bounced", "hard_bounce"),
        ("Soft bounce", "soft_bounce"),
        ("Spam complaint", "complaint"),
        ("weird-type", "unknown"),
        ("", None),
    ],
)
def test_suppression_kinds(raw, kind):
    assert ai.sup_kind(raw) == kind


def test_mail_capacity_from_the_real_header_fixtures():
    """Sends/day from the REAL_HEADERS fixtures (IE + UK: 7 members, 2 subscribers, 3 alerts) scaled to the live
    membership (REVIEW_2026-11-16_keith_answers.md: 147,681 UK + 30,097 IE candidates). deploy/ENVIRONMENTS.md
    "Mail capacity" and the wrangler.toml production caps quote these numbers."""
    import tomllib

    _c, ie = ai.run(
        [*IE_ARGS[:6], "--alerts-csv", str(F / "ie_alerts.csv"), "--mail-capacity"]
    )
    _c, uk = ai.run(
        [
            "--site",
            "uk",
            "--registration-csv",
            str(F / "uk_registration.csv"),
            "--mail-capacity",
        ]
    )
    members = (
        ie["mail_capacity"]["sample"]["members"]
        + uk["mail_capacity"]["sample"]["members"]
    )
    subs = (
        ie["mail_capacity"]["sample"]["subscribers"]
        + uk["mail_capacity"]["sample"]["subscribers"]
    )
    alerts = (
        ie["mail_capacity"]["sample"]["alerts"]
        + uk["mail_capacity"]["sample"]["alerts"]
    )
    assert (members, subs, alerts) == (7, 2, 3)
    cap = ai.mail_capacity(members, subs, alerts, members_total=147_681 + 30_097)
    assert cap["peak_digests_per_day"] == 76_191
    assert cap["daily_cap_with_headroom"] == 95_239
    assert cap["peak_sends_per_month"] == 2_285_730
    assert cap["within_resend_pro"] is False and cap["over_resend_pro_by"] == 2_235_730
    assert cap["plan_needed"] == {
        "plan": "Scale 2.5M",
        "emails_per_month": 2_500_000,
        "usd_per_month": 1150,
    }
    prod = tomllib.loads((PKG / "platform_worker/wrangler.toml").read_text())["env"][
        "production"
    ]
    v = prod["vars"]
    assert int(v["LIST_MAIL_DAILY_CAP"]) == cap["daily_cap_with_headroom"]
    assert int(v["MAIL_DAILY_CAP"]) == -(-((76_191 + 8_889) * 125) // 100) == 106_350
    ticks = (
        24 - int(v["LIST_DIGEST_HOUR_UTC"])
    ) * 60  # one tick a minute from the digest hour
    assert prod["triggers"]["crons"] == ["* * * * *"]
    assert int(v["LIST_MAIL_RUN_CAP"]) * ticks >= cap["daily_cap_with_headroom"]
    assert (
        int(v["LIST_MAIL_RUN_CAP"]) * int(v["LIST_MAIL_SEND_INTERVAL_MS"]) < 60_000
    )  # a run fits in its minute
    assert int(v["LIST_MAIL_RUN_CAP"]) * 8 < 1000  # D1: 1,000 queries per invocation


# --------------------------------------------------------------------------- migration 0010 (E17, E19, E21, E42)


def _csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    import csv as _c

    with path.open("w", newline="", encoding="utf-8") as fh:
        w = _c.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


def _recruiters(tmp_path: Path) -> Path:
    hdr = HEADERS["ie"]["Recruiters"]

    def row(pk, name, email, expiry, pending):
        r = {h: "" for h in hdr}
        r.update(
            {
                "ClientPK": pk,
                "SiteTag": "IE",
                "CompanyName": name,
                "email": email,
                "expiryEmail": expiry,
                "Pending": pending,
                "CreateDate": "01/02/2020",
            }
        )
        return [r[h] for h in hdr]

    return _csv(
        tmp_path / "rec.csv",
        hdr,
        [
            row(
                "900",
                "Acme Ecology Ltd",
                "jobs@acme-ecology.example",
                "ads@acme-ecology.example",
                "0",
            ),
            row("902", "Pending Partners", "hello@pending.example", "1", "1"),
            row("903", "Quiet Co", "quiet@quiet.example", "", "0"),
        ],
    )


def test_0010_pending_and_expiry_email_kept(tmp_path):
    code, s, sql = run_import(
        tmp_path, args=["--site", "ie", "--recruiters-csv", str(_recruiters(tmp_path))]
    )
    assert code == 0, s
    # Panel B L2.2 (24 Nov): a legacy Pending recruiter keeps posting rights on 3 Dec; the row is counted
    assert (
        s["stats"]["employers_pending"] == 0
        and s["stats"]["employers_legacy_pending_granted"] == 1
        and s["stats"]["expiry_reminders_on"] == 2
    )
    c = fresh_db(tmp_path / "d1.sqlite")
    for _ in range(2):
        c.executescript(sql.read_text())
    prefs = {
        r[0]: r[1:]
        for r in c.execute(
            "SELECT employer_id, expiry_reminder, expiry_to, pending FROM employer_mail_prefs"
        )
    }
    assert prefs == {
        "ie:strat:900": (1, "ads@acme-ecology.example", 0),
        "ie:strat:902": (1, None, 0),
        "ie:strat:903": (0, None, 0),
    }
    assert (
        c.execute(
            "SELECT pending FROM employer_entitlements WHERE employer_id = 'ie:strat:902'"
        ).fetchone()[0]
        == 0
    )
    # the source value is kept raw (Pending = 1) for the record
    assert c.execute(
        "SELECT value FROM employer_source_fields WHERE employer_id = 'ie:strat:902' AND field = 'Pending'"
    ).fetchone() == ("1",)
    # a staff change is never undone by a re-import
    c.execute(
        "UPDATE employer_mail_prefs SET expiry_reminder = 0, source = 'console' WHERE employer_id = 'ie:strat:900'"
    )
    c.executescript(sql.read_text())
    assert (
        c.execute(
            "SELECT expiry_reminder FROM employer_mail_prefs WHERE employer_id = 'ie:strat:900'"
        ).fetchone()[0]
        == 0
    )


def test_0010_credit_history_folders_newsletter(tmp_path):
    ch = _csv(
        tmp_path / "ch.csv",
        ["ClientPK", "Date", "Type", "Credits", "Ref"],
        [
            ["900", "03/09/2026", "Job", "1", "J-1"],
            ["900", "03/09/2026", "Job", "1", "J-1"],  # two identical uses: both kept
            ["900", "10/10/2026", "CV", "2", ""],
            ["900", "", "Job", "1", ""],  # no date: a loud reject
        ],
    )
    wide = _csv(
        tmp_path / "chw.csv",
        ["ClientPK", "Month", "JobCreditsUsed", "CVCreditsUsed"],
        [["900", "01/08/2026", "3", "4"]],
    )
    fo = _csv(
        tmp_path / "fo.csv",
        ["ClientPK", "FolderPK", "FolderName", "CandidatePK", "DateAdded", "Notes"],
        [
            ["900", "1", "Ecologists", "5001", "02/02/2026", "strong"],
            ["900", "1", "Ecologists", "5999", "", ""],
            ["900", "2", "Empty one", "", "", ""],
        ],
    )
    nl = _csv(
        tmp_path / "nl.csv",
        ["Email", "Consent", "Status", "Date"],
        [
            ["yes@example.com", "1", "Subscribed", "01/01/2025"],
            ["maybe@example.com", "", "", ""],
            ["no@example.com", "0", "", ""],
            ["left@example.com", "1", "Unsubscribed", ""],
            ["gone@example.com", "1", "", ""],
        ],
    )
    sup = _csv(
        tmp_path / "sup.csv", ["Email", "Type"], [["gone@example.com", "hard bounce"]]
    )
    args = [
        *IE_ARGS,
        "--credit-history-csv",
        str(ch),
        "--credit-history-csv",
        str(wide),
        "--cv-folders-csv",
        str(fo),
        "--newsletter-csv",
        str(nl),
        "--suppression-csv",
        str(sup),
        "--max-reject-rate",
        "0.5",
    ]
    code, s, sql = run_import(tmp_path, args=args)
    assert code == 0, s
    st = s["stats"]
    assert st["credit_history_rows"] == 5 and st["credit_history_unreadable"] == 1
    assert any(r["reason"] == "credit_history_unreadable" for r in s["rejects"])
    assert st["cv_folders"] == 2 and st["cv_folder_items"] == 2
    assert st["newsletter"] == {"active": 1, "pending": 1, "unsubscribed": 3}
    assert "yes@example.com" not in json.dumps(s)
    c = fresh_db(tmp_path / "d1.sqlite")
    counts = []
    for _ in range(2):
        c.executescript(sql.read_text())
        counts.append(
            [
                c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in (
                    "employer_credit_history",
                    "employer_cv_folders",
                    "employer_cv_folder_items",
                    "newsletter_subscribers",
                )
            ]
        )
    assert counts[0] == counts[1] == [5, 2, 2, 5]
    months = dict(
        c.execute(
            "SELECT period || kind, SUM(quantity) FROM employer_credit_history GROUP BY 1"
        )
    )
    assert months == {"2026-09job": 2, "2026-10cv": 2, "2026-08job": 3, "2026-08cv": 4}
    item = dict(
        c.execute(
            "SELECT candidate_source_id, account_id IS NOT NULL FROM employer_cv_folder_items"
        )
    )
    assert item == {
        "5001": 1,
        "5999": 0,
    }  # an unknown candidate is kept by its reference
    nls = dict(c.execute("SELECT email_norm, status FROM newsletter_subscribers"))
    assert nls == {
        "yes@example.com": "active",
        "maybe@example.com": "pending",
        "no@example.com": "unsubscribed",
        "left@example.com": "unsubscribed",
        "gone@example.com": "unsubscribed",
    }
    # an unsubscribe in a later export wins; an unsubscribed row is never re-activated
    nl2 = _csv(
        tmp_path / "nl2.csv",
        ["Email", "Consent", "Status"],
        [["yes@example.com", "1", "Unsubscribed"], ["no@example.com", "1", ""]],
    )
    sql2 = tmp_path / "nl2.sql"
    assert (
        ai.run(["--site", "ie", "--newsletter-csv", str(nl2), "--emit-sql", str(sql2)])[
            0
        ]
        == 0
    )
    c.executescript(sql2.read_text())
    got = dict(
        c.execute(
            "SELECT email_norm, status FROM newsletter_subscribers WHERE email_norm IN ('yes@example.com','no@example.com')"
        )
    )
    assert got == {"yes@example.com": "unsubscribed", "no@example.com": "unsubscribed"}


def test_0010_full_export_treats_new_tables_as_owned():
    import strategies_full_import as fi

    assert {"credithistory", "cvfolders", "newslettersubscribers"} <= {
        fi.tkey(t) for t in fi._ai_owned_tables()
    }
    known = fi.owned_known_columns(si.load_mapping(si.DEFAULT_MAPPING))
    assert {
        si.norm_header(h) for h in ("FolderName", "CVCreditsUsed", "Consent")
    } <= known
