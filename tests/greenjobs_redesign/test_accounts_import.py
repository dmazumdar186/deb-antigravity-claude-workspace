"""Accounts import (every account holder) + the reconciliation release gate, on synthetic exports with the REAL headers.

Fixtures: tests/greenjobs_redesign/fixtures/strategies/accounts/ (make_fixtures.py; fake people only).
"""

from __future__ import annotations

import re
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



def _count_sql(table: str) -> str:
    """Row-count SQL for a fixed test table name (identifier-checked, never user input)."""
    if not re.fullmatch(r"[a-z_]+", table):
        raise ValueError(f"unexpected table {table!r}")
    return "SELECT COUNT(*) FROM " + table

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
    # single-site fixtures: the cross-site gate is tested in test_accounts_import_crosssite.py
    gate = ["--skip-cross-site-gate"] if "--recruiters-csv" in args and "--other-site-recruiters-csv" not in args else []
    code, summary = ai.run([*args, *gate, "--emit-sql", str(sql), *(extra or [])])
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
                c.execute(_count_sql(t)).fetchone()[0]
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
    assert "passwords" not in st  # 2026-11-24: no password import (sign-in by emailed link; not in the DPA)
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
                c.execute(_count_sql(t)).fetchone()[0]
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
    assert counts[0] == counts[1] == [0, 0, 4, 17, 17, 12]  # 14 consented, 2 of them suppressed (imported unsubscribed: no meta)


def test_password_import_removed_and_suppression_needs_a_type(tmp_path, capsys):
    for flag in ("--passwords-csv", "--legacy-hash-scheme"):
        with pytest.raises(SystemExit) as e:  # the option is gone: argparse refuses it (exit 2)
            ai.main(["--site", "ie", flag, str(FM / "ie_passwords_sha1.csv")])
        assert e.value.code == 2
    capsys.readouterr()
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
    # The fixture-scaled estimate above (76,191 alerts) is superseded by the real export (1 Dec,
    # qa/evidence/mail_volume_2026-12-01.json: 109 alert subscriptions, busiest application day 46). Both streams share
    # one Resend Pro team (50,000/month, overage off): 31 x (MAIL_DAILY_CAP + LIST_MAIL_DAILY_CAP) <= 50,000, the list
    # cap still covers one digest per real alert subscription, and the transactional cap is MAIL_DAILY_CAP (wrangler.toml).
    assert (int(v["MAIL_DAILY_CAP"]), int(v["LIST_MAIL_DAILY_CAP"])) == (1_300, 300)
    assert 31 * (int(v["MAIL_DAILY_CAP"]) + int(v["LIST_MAIL_DAILY_CAP"])) <= 50_000
    assert int(v["LIST_MAIL_DAILY_CAP"]) >= 109
    ticks = (
        24 - int(v["LIST_DIGEST_HOUR_UTC"])
    ) * 60  # one tick a minute from the digest hour
    assert prod["triggers"]["crons"] == ["* * * * *"]
    assert int(v["LIST_MAIL_RUN_CAP"]) * ticks >= int(v["LIST_MAIL_DAILY_CAP"])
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
                c.execute(_count_sql(t)).fetchone()[0]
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


# --------------------------------------------------------------------------- audit 2026-12-01 H2: accepted recovery


def _imported_db(tmp_path):
    _c, _s, sql = run_import(tmp_path)
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    return db, c


def _recovery_reasons(rep) -> set[str]:
    return {x for r in rep["accounts"] if r["status"] == "needs-staff-recovery" for x in r["recovery"]}


def test_accept_recovery_reason_explains_only_the_named_reason(tmp_path):
    db, c = _imported_db(tmp_path)
    code, rep = recon(tmp_path, db, manifest_for(c))
    reasons = _recovery_reasons(rep)
    assert code == 1 and "cv_not_in_export" in reasons and reasons - {"cv_not_in_export"}
    # accepting cv_not_in_export only: the email_* holders still have no ticket -> still FAIL
    code, rep = recon(tmp_path, db, manifest_for(c), ["--accept-recovery-reason", "cv_not_in_export"])
    assert code == 1 and rep["gate"] == "fail"
    acc = rep["accepted_recovery"]
    assert set(acc) == {"cv_not_in_export"} and acc["cv_not_in_export"]["count"] >= 1
    assert all(i.startswith("ie:candidate:") for i in acc["cv_not_in_export"]["ids"])
    assert rep["totals"]["missing_for_gate"] == rep["totals"]["needs-staff-recovery_without_ticket"] - acc[
        "cv_not_in_export"]["count"] > 0
    # every reason present accepted -> PASS, each reason reported with its count and ids
    extra = [x for r in sorted(reasons) for x in ("--accept-recovery-reason", r)]
    code, rep = recon(tmp_path, db, manifest_for(c), extra)
    assert code == 0 and rep["gate"] == "pass" and rep["totals"]["missing_for_gate"] == 0
    assert set(rep["accepted_recovery"]) == reasons
    assert sum(len(v["ids"]) for v in rep["accepted_recovery"].values()) >= rep["totals"]["needs-staff-recovery_accepted"]
    assert rep["accepted_recovery_reasons"] == sorted(reasons)


def test_accept_recovery_reason_unknown_name_refused(tmp_path, capsys):
    db, c = _imported_db(tmp_path)
    code = rc.main([*IE_ARGS, "--d1-sqlite", str(db), "--accept-recovery-reason", "everything"])
    assert code == 2 and "not a recovery reason" in capsys.readouterr().err


@pytest.mark.parametrize(
    "damage",
    [
        "DELETE FROM account_sources WHERE source_id = '5001'",  # a dropped holder
        "UPDATE account_profile_fields SET value = 'tampered' WHERE rowid = (SELECT MIN(rowid) FROM account_profile_fields)",
    ],
)
def test_accept_all_recovery_reasons_still_fails_on_real_loss(tmp_path, damage):
    db, c = _imported_db(tmp_path)
    m = manifest_for(c)
    c.execute(damage)
    extra = [x for r in rc.RECOVERY_REASONS for x in ("--accept-recovery-reason", r)]
    code, rep = recon(tmp_path, db, m, extra)
    assert code == 1 and rep["gate"] == "fail" and rep["totals"]["missing"] >= 1
