"""Cross-site link check of the accounts import (9 Dec 2026 CHM case: a client linked on ie only got a candidate
page on uk). Synthetic two-site Recruiters exports with the REAL headers; fake companies and addresses only.
"""

from __future__ import annotations

import csv
import glob
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(PKG))
import accounts_import as ai  # noqa: E402

D1 = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/d1"
HEADERS = json.loads(
    (
        ROOT
        / "deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json"
    ).read_text()
)["sites"]

IE_USER, UK_USER = "client.user@chm-test.example", "uk.office@chm-test.example"


def _rec_csv(path: Path, site: str, rows: list[tuple[str, str, str, str]]) -> Path:
    hdr = HEADERS[site]["Recruiters"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(hdr)
        for pk, name, email, phone in rows:
            r = {h: "" for h in hdr}
            r.update(
                {
                    "ClientPK": pk,
                    "SiteTag": site.upper(),
                    "CompanyName": name,
                    "email": email,
                    "telephone": phone,
                    "CreateDate": "01/02/2020",
                }
            )
            w.writerow([r[h] for h in hdr])
    return path


def _sites(tmp: Path, unconfirmed: bool = False) -> tuple[Path, Path]:
    ie = [
        ("100", "CHM Ltd", IE_USER, "+353 1 234 5678"),
        ("101", "Solo Ie Only", "solo@solo-test.example", ""),
    ]
    uk = [("500", "CHM Limited", UK_USER, "00353-1-2345678")]
    if unconfirmed:
        ie = [("200", "Green Co", "x@green-ie-test.example", "01 111 1111")]
        uk = [("600", "Green Co", "y@green-uk-test.example", "020 2222 2222")]
    return _rec_csv(tmp / "ie_rec.csv", "ie", ie), _rec_csv(
        tmp / "uk_rec.csv", "uk", uk
    )


def _run(
    tmp: Path,
    site: str,
    mine: Path,
    other: Path,
    *extra: str,
    sql_name: str | None = None,
):
    sql = tmp / (sql_name or f"{site}.sql")
    code, s = ai.run(
        [
            "--site",
            site,
            "--recruiters-csv",
            str(mine),
            "--other-site-recruiters-csv",
            str(other),
            "--emit-sql",
            str(sql),
            *extra,
        ]
    )
    return code, s, sql


def _db(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path)
    c.isolation_level = None
    c.executescript((D1 / "schema.sql").read_text())
    for m in sorted(glob.glob(str(D1 / "migrations/*.sql"))):
        c.executescript("BEGIN;\n" + Path(m).read_text() + "\nCOMMIT;")
    return c


def _xs_inserts(sql: Path) -> list[str]:
    return [ln for ln in sql.read_text().splitlines() if ln.startswith("INSERT") and "'import:cross-site'" in ln]


def test_chm_case_fires_and_fails_loud(tmp_path):
    ie, uk = _sites(tmp_path)
    code, s, sql = _run(tmp_path, "ie", ie, uk)
    xs = s["cross_site"]
    assert (
        code == ai.EXIT_CROSS_SITE
        and s["status"] == "cross_site_failed"
        and not sql.exists()
    )
    assert xs["pairs_by_name"] == 1 and xs["pairs_confirmed"] == 1
    assert xs["pairs_matched_on"] == {"phone": 1, "email_domain": 1}
    assert xs["one_sided_logins"] == 2 and xs["open"] == 2 and xs["linked"] == 0
    mine = [
        c for c in xs["open_cases"] if c["account_id"] == ai.acct_id(f"email|{IE_USER}")
    ]
    assert (
        len(mine) == 1
        and mine[0]["linked_on"] == "ie:strat:100"
        and mine[0]["missing_on"] == "uk:strat:500"
    )
    # stdout block: ids and counts only, never an email or a company name
    blob = json.dumps(xs)
    assert "@" not in blob and "CHM" not in blob
    assert (
        ai.main(
            [
                "--site",
                "ie",
                "--recruiters-csv",
                str(ie),
                "--other-site-recruiters-csv",
                str(uk),
            ]
        )
        == 4
    )


def test_allowlisted_passes(tmp_path):
    ie, uk = _sites(tmp_path)
    allow = tmp_path / "allow.json"
    allow.write_text(
        json.dumps(
            [
                {
                    "employer_id_pair": ["uk:strat:500", "ie:strat:100"],
                    "account_id": ai.acct_id(f"email|{IE_USER}"),
                    "reason": "client: ie user must not see uk",
                },
                {
                    "employer_id_pair": ["ie:strat:100", "uk:strat:500"],
                    "email_hash": ai.email_hash(UK_USER),
                    "reason": "client: uk office ie-blind",
                },
            ]
        )
    )
    code, s, sql = _run(tmp_path, "ie", ie, uk, "--cross-site-allowlist", str(allow))
    assert code == 0 and s["status"] == "ok", s.get("gate")
    assert s["cross_site"]["allowlisted"] == 2 and s["cross_site"]["open"] == 0
    assert s["cross_site"]["allowlist_entries_unused"] == 0
    assert _xs_inserts(sql) == []


def test_link_cross_site_one_insert_per_user_and_idempotent(tmp_path):
    ie, uk = _sites(tmp_path)
    code, s, sql_ie = _run(tmp_path, "ie", ie, uk, "--link-cross-site")
    assert code == 0 and s["cross_site"]["linked"] == 2 and s["cross_site"]["open"] == 0
    ins = _xs_inserts(sql_ie)
    assert sum(IE_USER in ln for ln in ins) == 1 and len(ins) == 2
    assert any(IE_USER in ln and "'uk:strat:500'" in ln for ln in ins)
    # deterministic: a re-run emits the same cross-site statements
    _, _, again = _run(tmp_path, "ie", ie, uk, "--link-cross-site", sql_name="ie2.sql")
    assert _xs_inserts(again) == ins
    code, _, sql_uk = _run(tmp_path, "uk", uk, ie, "--link-cross-site")
    assert code == 0
    c = _db(tmp_path / "d1.sqlite")
    for _ in range(2):  # both sites, applied twice: converges
        c.executescript(sql_ie.read_text())
        c.executescript(sql_uk.read_text())
    rows = sorted(
        c.execute(
            "SELECT email_norm, employer_id, created_by FROM employer_accounts "
            "WHERE employer_id IN ('ie:strat:100','uk:strat:500')"
        ).fetchall()
    )
    assert rows == [
        (IE_USER, "ie:strat:100", "import"),
        (IE_USER, "uk:strat:500", "import:cross-site"),
        (UK_USER, "ie:strat:100", "import:cross-site"),
        (UK_USER, "uk:strat:500", "import"),
    ]
    # a link staff disabled is never re-enabled by a re-run
    c.execute(
        f"UPDATE employer_accounts SET status = 'disabled' WHERE email_norm = '{IE_USER}' "
        "AND employer_id = 'uk:strat:500'"
    )
    c.executescript(sql_uk.read_text())
    assert c.execute(
        f"SELECT status FROM employer_accounts WHERE email_norm = '{IE_USER}' "
        "AND employer_id = 'uk:strat:500'"
    ).fetchone() == ("disabled",)


def test_same_name_without_corroboration_is_unconfirmed_not_linked(tmp_path):
    ie, uk = _sites(tmp_path, unconfirmed=True)
    code, s, sql = _run(tmp_path, "ie", ie, uk, "--link-cross-site")
    xs = s["cross_site"]
    assert (
        xs["pairs_by_name"] == 1
        and xs["pairs_unconfirmed"] == 1
        and xs["pairs_confirmed"] == 0
    )
    assert (
        xs["one_sided_logins_unconfirmed"] == 2
        and xs["linked"] == 0
        and xs["open"] == 2
    )
    assert all(
        c["confirmed"] is False and c["matched_on"] == [] for c in xs["open_cases"]
    )
    assert code == ai.EXIT_CROSS_SITE and not sql.exists()


def test_free_mail_domain_is_not_corroboration():
    assert (
        ai.mail_domain("a@gmail.com") is None
        and ai.mail_domain("a@chm-test.example") == "chm-test.example"
    )
    assert (
        ai.phone_key("+353 1 234 5678")
        == ai.phone_key("01 234 5678")
        == ai.phone_key("00353-1-2345678")
    )
    assert ai.phone_key("123") is None


def test_detail_file_holds_full_detail(tmp_path, monkeypatch):
    ie, uk = _sites(tmp_path)
    detail = tmp_path / "xs_detail.json"
    code, _, _ = _run(tmp_path, "ie", ie, uk, "--cross-site-detail-out", str(detail))
    assert code == ai.EXIT_CROSS_SITE
    d = json.loads(detail.read_text())
    assert {c["email_norm"] for c in d["cases"]} == {IE_USER, UK_USER}


def test_gate_on_by_default_skip_must_be_explicit(tmp_path):
    """9 Dec 2026 incident: --recruiters-csv without the other site's export is refused (exit 2); running without it
    needs --skip-cross-site-gate, recorded as cross_site.status "skipped"."""
    ie, _ = _sites(tmp_path)
    assert ai.main(["--site", "ie", "--recruiters-csv", str(ie)]) == 2
    with pytest.raises(ai.si.UsageError, match="--other-site-recruiters-csv"):
        ai.run(["--site", "ie", "--recruiters-csv", str(ie)])
    code, s = ai.run(["--site", "ie", "--recruiters-csv", str(ie), "--skip-cross-site-gate"])
    assert code == 0 and s["cross_site"]["status"] == "skipped"


def test_bad_allowlist_and_wrong_site_export_are_usage_errors(tmp_path):
    ie, uk = _sites(tmp_path)
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(
            [{"employer_id_pair": ["a", "b"], "account_id": "acct:x", "reason": ""}]
        )
    )
    assert (
        ai.main(
            [
                "--site",
                "ie",
                "--recruiters-csv",
                str(ie),
                "--other-site-recruiters-csv",
                str(uk),
                "--cross-site-allowlist",
                str(bad),
            ]
        )
        == 2
    )
    # this site's own export passed as the other site's: refused (rows tagged ie)
    assert (
        ai.main(
            [
                "--site",
                "ie",
                "--recruiters-csv",
                str(uk),
                "--other-site-recruiters-csv",
                str(ie),
            ]
        )
        == 2
    )
    assert (
        ai.main(["--site", "ie", "--recruiters-csv", str(ie), "--link-cross-site"]) == 2
    )
