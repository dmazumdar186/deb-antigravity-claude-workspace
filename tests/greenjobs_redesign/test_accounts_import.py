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
    assert (
        st["alerts_emitted"] == 2 and st["alerts_withheld_no_consent"] == 1
    )  # alerts keep the consent rule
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
    assert counts[0] == counts[1] == [8, 9, 2, 2, 1, 1]
    shared = c.execute(
        "SELECT a.id, COUNT(*) FROM accounts a JOIN account_sources s ON s.account_id = a.id WHERE a.email_norm = 'shared@example.com'"
    ).fetchone()
    assert shared[1] == 2  # IE 5002 + UK 7001: one login identity reaches both boards
    assert c.execute("SELECT status FROM alert_subscriptions").fetchall() == [
        ("pending",),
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
    want = hashlib.sha256((F / "cvs/ana_cv.pdf").read_bytes()).hexdigest()
    assert (
        doc["cvs"][0]["sha256"] == want
        and doc["cvs"][0]["key"].endswith(".pdf")
        and "ana" not in doc["cvs"][0]["key"]
    )
