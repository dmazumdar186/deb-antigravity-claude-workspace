"""Parity with the live Strategies accounts (operator rulings 2026-11-21/22: nobody loses access, customers see no
change except the UI, zero data loss): import + reconciliation of every profile field, employer entitlements, job
promotions, daily alerts, and the switch flags (staging = production).

Fixtures: tests/greenjobs_redesign/fixtures/strategies/accounts/ (make_fixtures.py; fake people, REAL header rows).
"""

from __future__ import annotations

import glob
import json
import sqlite3
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG / "deploy"))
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
ARGS = [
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


def imported(tmp_path: Path) -> tuple[sqlite3.Connection, Path, Path]:
    sql = tmp_path / "acct.sql"
    code, _s = ai.run([*ARGS, "--skip-cross-site-gate", "--emit-sql", str(sql)])  # single-site fixture
    assert code == 0
    db = tmp_path / "d1.sqlite"
    c = fresh_db(db)
    c.executescript(sql.read_text())
    c.execute(  # tickets for the needs-recovery holders, so the gate isolates the checks under test
        "INSERT INTO account_recoveries (id, account_id, kind, ticket, status, requested_by, created_at, updated_at) "
        "SELECT 'rcv:' || id, id, 'other', 'GJ-9', 'pending', 's', 't', 't' FROM accounts "
        "WHERE status = 'needs_recovery' OR email_norm = 'cv.missing@example.com'"
    )
    return c, db, sql


def recon(tmp_path: Path, db: Path, c: sqlite3.Connection) -> tuple[int, dict]:
    rows = c.execute(
        "SELECT store_key, sha256 FROM account_cvs WHERE status = 'current'"
    ).fetchall()
    (tmp_path / "m.json").write_text(
        json.dumps(
            {
                "cvs": [
                    {"key": k, "sha256": s, "present": True, "stored_sha256": s}
                    for k, s in rows
                ]
            }
        )
    )
    out = tmp_path / "rep.json"
    code = rc.main(
        [
            *ARGS,
            "--d1-sqlite",
            str(db),
            "--cv-manifest",
            str(tmp_path / "m.json"),
            "--out",
            str(out),
        ]
    )
    return code, json.loads(out.read_text())


# ---------- 1. every profile field ----------


def test_registry_accounts_for_every_real_registration_and_profile_column():
    doc = ai.load_profile_fields()
    for site, reports in HEADERS.items():
        for prefix, key in (
            ("Members registration", "registration"),
            ("Members profile", "profiles"),
        ):
            cols = [
                h for name, hs in reports.items() if name.startswith(prefix) for h in hs
            ]
            assert cols, (site, prefix)
            covered = {si.norm_header(h) for h in doc["identity"][key]} | set(
                doc[f"_by_{key}"]
            )
            missing = [h for h in cols if si.norm_header(h) not in covered]
            assert missing == [], (site, key, missing)
    real = {
        si.norm_header(h) for r in HEADERS.values() for hs in r.values() for h in hs
    }
    for f in doc["fields"]:
        for h in f["registration"] + f["profiles"]:
            assert si.norm_header(h) in real, (f["key"], h)
    assert len({f["key"] for f in doc["fields"]}) == len(doc["fields"])


def test_account_holder_gets_every_field_the_export_holds(tmp_path):
    c, _db, _sql = imported(tmp_path)
    got = dict(
        c.execute(
            "SELECT p.field, p.value FROM account_profile_fields p JOIN accounts a ON a.id = p.account_id "
            "WHERE a.email_norm = 'ana.test@example.com' AND p.site = 'ie'"
        ).fetchall()
    )
    # the profile row's every non-empty cell (identity excepted) is there, as exported
    hdr = (F / "ie_profiles.csv").read_text().splitlines()[0].split(",")
    import csv

    with (F / "ie_profiles.csv").open(newline="") as fh:
        row = next(csv.DictReader(fh))
    by = ai.load_profile_fields()["_by_profiles"]
    for h in hdr:
        if row[h] and h != "CandidatePK":
            assert got[by[si.norm_header(h)]] == ai.clean_value(row[h]), h
    for k, v in {
        "address1": "1 Test Street",
        "postcode": "T12 TEST",
        "salary_min": "40000",
        "education_level": "Masters",
        "certification_1": "CIEEM Associate",
        "organisation_name": "Test Ecology Ltd",
        "synopsis": "Field ecologist.\nBat and bird surveys, EIA chapters.",
        "town": "Cork City",
        "town__reg": "Cork",  # registration and profile differ: both kept
        "mobile": "+353 87 000 0001",
        "registered": "01/02/2019",
    }.items():
        assert got[k] == v, k


def test_non_account_candidate_records_stay_minimised(tmp_path):
    out = tmp_path / "p.sql"
    code, _ = si.run(
        si.build_parser().parse_args(
            [
                "--site",
                "ie",
                "--report",
                "profiles",
                "--csv",
                str(F / "ie_profiles.csv"),
                "--candidates-csv",
                str(F / "ie_registration.csv"),
                "--as-of",
                "2026-11-20",
                "--candidate-config", str(F.parent / "candidate_config_all.json"),
                "--emit-sql",
                str(out),
            ]
        )
    )
    text = out.read_text()
    assert code == 0 and "INSERT INTO candidates" in text and "Ecologist" in text  # the profile WAS imported, minimised
    assert "Test Street" not in text and "T12 TEST" not in text and "CIEEM" not in text


def test_profile_import_idempotent_and_holder_edit_wins(tmp_path):
    c, _db, sql = imported(tmp_path)
    n = c.execute("SELECT COUNT(*) FROM account_profile_fields").fetchone()[0]
    c.execute(
        "UPDATE account_profile_fields SET value = 'Moved', origin = 'account' WHERE field = 'address1'"
    )
    c.executescript(sql.read_text())
    assert c.execute("SELECT COUNT(*) FROM account_profile_fields").fetchone()[0] == n
    assert c.execute(
        "SELECT value FROM account_profile_fields WHERE field = 'address1'"
    ).fetchone() == ("Moved",)


def test_reconcile_compares_every_profile_field(tmp_path):
    c, db, _sql = imported(tmp_path)
    code, rep = recon(tmp_path, db, c)
    assert code == 0, rep["totals"]
    t = rep["totals"]
    assert t["profile_fields_expected"] == t["profile_fields_found"] > 40
    assert (
        t["profile_fields_missing"]
        == t["profile_fields_mismatched"]
        == t["profile_hash_mismatch"]
        == 0
    )
    ana = next(r for r in rep["accounts"] if r["source_id"] == "5001")
    assert (
        ana["profile_fields"]["hash_match"]
        and len(ana["profile_fields"]["source_hash"]) == 64
    )
    assert (
        "1 Test Street" not in (tmp_path / "rep.json").read_text()
    ), "no profile value in the report"
    # a holder's own edit is their choice, not a loss
    c.execute(
        "UPDATE account_profile_fields SET value = 'x', origin = 'account' WHERE field = 'institution'"
    )
    code, rep = recon(tmp_path, db, c)
    assert code == 0 and rep["totals"]["profile_fields_edited_by_holder"] == 1


@pytest.mark.parametrize(
    "damage,reason",
    [
        (
            "DELETE FROM account_profile_fields WHERE field = 'sAddress1' OR field = 'address1'",
            "profile_fields missing=1",
        ),
        (
            "UPDATE account_profile_fields SET value = 'Masters!' WHERE field = 'education_level'",
            "mismatched=1",
        ),
        ("DELETE FROM employer_entitlements", "entitlements_absent"),
        (
            "UPDATE employer_entitlements SET job_credits = 99 WHERE employer_id = 'ie:strat:900'",
            "entitlements_mismatch job_credits",
        ),
        (
            "DELETE FROM employer_source_fields WHERE field = 'address1'",
            "employer_source_fields",
        ),
    ],
)
def test_reconcile_fails_on_any_lost_field(tmp_path, damage, reason):
    c, db, _sql = imported(tmp_path)
    c.execute(damage)
    code, rep = recon(tmp_path, db, c)
    assert code == 1
    assert any(reason in " ".join(r["reasons"]) for r in rep["accounts"]), [
        r["reasons"] for r in rep["accounts"]
    ]


# ---------- 2. employer entitlements + job promotions ----------


def test_entitlement_columns_are_real_and_complete():
    real = {si.norm_header(h) for h in HEADERS["ie"]["Recruiters"]}
    assert {si.norm_header(h) for h, _k in ai.ENTITLEMENT_COLUMNS.values()} <= real
    want = {
        "FeaturedAllowance",
        "JobCredits",
        "CVAccess",
        "CVExpiry",
        "CVCredits",
        "AdAccess",
        "AdExpiry",
        "featureScore",
        "Pending",
    }
    assert {h for h, _k in ai.ENTITLEMENT_COLUMNS.values()} == want
    assert HEADERS["ie"]["Recruiters"] == HEADERS["uk"]["Recruiters"]


def test_entitlements_imported_typed_and_raw_and_spend_wins_over_reimport(tmp_path):
    c, _db, sql = imported(tmp_path)
    row = c.execute(
        "SELECT featured_allowance, job_credits, cv_access, cv_expiry, cv_credits, ad_access, feature_score, source FROM employer_entitlements WHERE employer_id = 'ie:strat:900'"
    ).fetchone()
    assert row == (2, 3, 1, "2026-12-31", 2, 0, 1, "import")
    raw = dict(
        c.execute(
            "SELECT field, value FROM employer_source_fields WHERE employer_id = 'ie:strat:900'"
        ).fetchall()
    )
    hdr = HEADERS["ie"]["Recruiters"]
    assert (
        set(raw) <= set(hdr)
        and "ClientPK" not in raw
        and raw["postcode"] == "T23 TEST"
        and raw["NoJobs"] == "12"
    )
    # a spend (ledger row) or a staff change is never overwritten by a re-import
    c.execute(
        "UPDATE employer_entitlements SET job_credits = 2 WHERE employer_id = 'ie:strat:900'"
    )
    c.execute(
        "INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at) VALUES ('ie:strat:900','job_credit','ie:gj:x',-1,'e','t')"
    )
    c.executescript(sql.read_text())
    assert c.execute(
        "SELECT job_credits FROM employer_entitlements WHERE employer_id = 'ie:strat:900'"
    ).fetchone() == (2,)


def test_unreadable_entitlement_cell_is_null_plus_warning_never_a_guess():
    ctx = si.Ctx(
        site="ie",
        report="accounts",
        as_of=None,
        cutoff_iso="",
        date_formats=si.load_mapping(si.DEFAULT_MAPPING)["date_formats"],
    )
    e = ai.entitlements_of(
        {
            "FeaturedAllowance": "lots",
            "CVAccess": "True",
            "CVExpiry": "31/12/2026",
            "JobCredits": "",
        },
        ctx,
    )
    assert (
        e["featured_allowance"] is None
        and e["cv_access"] == 1
        and e["cv_expiry"] == "2026-12-31"
        and e["job_credits"] is None
    )
    assert [w["reason"] for w in ctx.warnings] == ["entitlement_unreadable"]


def test_jobs_import_carries_premium_feature_score_hide_contact(tmp_path):
    jobs = tmp_path / "jobs.csv"
    import csv

    hdr = HEADERS["ie"]["Jobs (All jobs only)"]
    with jobs.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(hdr)
        r = {h: "" for h in hdr}
        r.update(
            JobPK="4001",
            ClientFK="900",
            JobTitle="Senior Ecologist",
            LiveDate="01/11/2026",
            ExpiryDate="31/12/2026",
            JobDescription="Lead bat and bird surveys across Munster for a consultancy.",
            sRegionDesc="Cork",
            sVicinityDesc="Cork",
            FeaturedAdvert="1",
            PremiumJob="1",
            FeatureScore="3",
            HideContactDetails="1",
        )
        w.writerow([r[h] if h != "ReferralAmount" else "" for h in hdr])
    out = tmp_path / "jobs.sql"
    code, _ = si.run(
        si.build_parser().parse_args(
            [
                "--site",
                "ie",
                "--report",
                "jobs",
                "--csv",
                str(jobs),
                "--as-of",
                "2026-11-20",
                "--emit-sql",
                str(out),
            ]
        )
    )
    assert code == 0, _
    text = out.read_text()
    assert "INSERT INTO job_promotions" in text
    c = fresh_db(tmp_path / "j.sqlite")
    c.executescript(text)
    c.executescript(text)
    assert c.execute(
        "SELECT premium, feature_score, hide_contact, source FROM job_promotions"
    ).fetchall() == [(1, 3, 1, "import")]
    c.execute("UPDATE job_promotions SET premium = 0, source = 'console'")
    c.executescript(text)
    assert c.execute("SELECT premium, source FROM job_promotions").fetchone() == (
        0,
        "console",
    ), "a console choice wins"


# ---------- 3. alerts daily ----------


def test_imported_alerts_are_daily(tmp_path):
    c, _db, _sql = imported(tmp_path)
    assert {r[0] for r in c.execute("SELECT frequency FROM alert_subscriptions")} == {
        "daily"
    }
    assert any(
        "daily" in m["why"] for m in ai.MUST_REQUEST if m["field"] == "alert frequency"
    )


# ---------- 4. switch flags: staging = production ----------

TOML = tomllib.loads((PKG / "platform_worker/wrangler.toml").read_text())


@pytest.mark.parametrize("env", ["staging", "staging-uk", "production"])
def test_switch_flags_on_in_staging_and_production(env):
    v = TOML["env"][env]["vars"]
    assert (
        v["ALERTS_ENABLED"],
        v["EMPLOYER_POSTING_ENABLED"],
        v["ACCOUNTS_ENABLED"],
        v["NEWSLETTER_ENABLED"],
    ) == ("1", "1", "1", "1")


def test_release_check_config_enforces_switch_flags(tmp_path):
    import release  # noqa: E402

    cfg = json.loads((PKG / "deploy/environments.json").read_text())
    assert release.check_wrangler_toml(cfg, "staging") == []
    prod = [
        p
        for p in release.check_wrangler_toml(cfg, "production")
        if "SWITCH" in p or "switch parity" in p
    ]
    assert prod == []
    bad = (
        (PKG / "platform_worker/wrangler.toml")
        .read_text()
        .replace(
            'EMPLOYER_POSTING_ENABLED = "1"  # ON at the switch',
            'EMPLOYER_POSTING_ENABLED = "0"  # ON at the switch',
        )
    )
    p = tmp_path / "wrangler.toml"
    p.write_text(bad)
    assert any(
        "EMPLOYER_POSTING_ENABLED" in x
        for x in release.check_wrangler_toml(cfg, "production", p)
    )
    bad2 = (
        (PKG / "platform_worker/wrangler.toml")
        .read_text()
        .replace(
            'NEWSLETTER_ENABLED = "1"   # as production; never sent',
            'NEWSLETTER_ENABLED = "0"   # as production; never sent',
        )
    )
    p.write_text(bad2)
    assert any(
        "staging-uk.vars.NEWSLETTER_ENABLED" in x
        for x in release.check_wrangler_toml(cfg, "staging", p)
    )
