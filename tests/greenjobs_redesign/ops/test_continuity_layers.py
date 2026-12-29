"""Continuity layers built from a D1 export: static mirror, staff CSV lists, maintenance page.

description: Offline. A synthetic database on the real schema.sql is dumped as SQL, converted by d1_dump_to_sqlite, and
  run through mirror_deploy (dry run), staff_exports and maintenance_page. Member rows are planted to prove none of
  them reaches the mirror tree.
inputs: none
outputs: pytest results; scratch under pytest's tmp_path
"""

from __future__ import annotations

import csv
import re
import shutil
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
sys.path[:0] = [str(CODE), str(CODE / "ops")]
import d1_dump_to_sqlite  # noqa: E402
import dpa_guard  # noqa: E402
import maintenance_page  # noqa: E402
import mirror_deploy as M  # noqa: E402
import staff_exports  # noqa: E402

AT = "2026-12-28T12:00:00Z"
SECRETS = ("applicant@example.com", "Private Person", "hidden-inbox@example.com", "contact@example.com", "staff@example.com")


def make_sqlite(run: Path, uk: bool = True) -> Path:
    c = sqlite3.connect(":memory:")
    for f in ("schema.sql", "migrations/0002_job_facets.sql"):  # schema.sql leaves job_facets to its migration
        c.executescript((D1 / f).read_text(encoding="utf-8"))
    for ed in ("ie", "uk"):
        c.execute(
            "INSERT INTO employers (id, site, source, name, name_norm, contact_email, created_at, updated_at) "
            "VALUES (?, ?, 'console', 'Acme Wind', 'acme wind', 'contact@example.com', ?, ?)",
            (f"{ed}:e", ed, AT, AT),
        )
        if ed == "uk" and not uk:
            continue
        place = "Dublin" if ed == "ie" else "London"
        for key, title, status, closing in (
            ("open", "Ecologist & Surveyor", "live", "2027-01-31"),
            ("nodate", "Solar Engineer", "live", None),
            ("expired", "Expired Role", "live", "2026-12-27"),
            ("draft", "Draft Role", "draft", None),
        ):
            c.execute(
                "INSERT INTO jobs (id, site, source, employer_id, title, location, description, apply_email, status, "
                "posted_at, closing_at, created_by, created_at, updated_at) "
                "VALUES (?, ?, 'console', ?, ?, ?, 'A role in the green economy, full time.', 'hidden-inbox@example.com', "
                "?, '2026-12-20', ?, 'staff@example.com', ?, ?)",
                (f"{ed}:gj:{key}{ed}", ed, f"{ed}:e", title, place, status, closing, AT, AT),
            )
    for i, (day, state) in enumerate((("2026-12-27", "failed"), ("2026-10-01", "sent"))):
        c.execute(
            "INSERT INTO applications (id, site, source, job_id, applicant_name, applicant_email, phone, cover_note, "
            "delivery_status, dedupe_key, submitted_at, created_at, updated_at) "
            "VALUES (?, 'ie', 'apply', 'ie:gj:openie', 'Private Person', 'applicant@example.com', '+353 1 000 0000', "
            "'=HYPERLINK(\"https://evil.example\")', ?, ?, ?, ?, ?)",
            (f"a{i}", state, f"k{i}", f"{day}T10:00:00Z", AT, AT),
        )
    c.commit()
    dump = run / "dump.sql"
    dump.write_text("\n".join(c.iterdump()), encoding="utf-8")
    c.close()
    assert d1_dump_to_sqlite.main([str(dump), str(run / "d1.sqlite")]) == 0
    return run / "d1.sqlite"


@pytest.fixture
def run_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [tmp_path])
    return tmp_path


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("network call in a dry run")

    monkeypatch.setattr(M.urllib.request, "urlopen", refuse)


@pytest.fixture
def site():
    out = REPO / ".tmp" / "test_continuity_mirror"  # build_site.py only builds inside the repo's build areas
    shutil.rmtree(out, ignore_errors=True)
    yield out
    shutil.rmtree(out, ignore_errors=True)


def test_mirror_from_export_holds_live_jobs_only_and_no_member_data(run_dir, no_network, capsys, site):
    out = site
    assert M.main(["--sqlite", str(make_sqlite(run_dir)), "--at", AT, "--out", str(out)]) == 0
    assert "ie 2, uk 2" in capsys.readouterr().out
    shipped = M.files(out)
    assert not [p for p in shipped if p.name.startswith(".greenjobs") or p.name in ("_headers", "_redirects")]
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in shipped)
    assert "Solar Engineer" in text
    for absent in ("Expired Role", "Draft Role", *SECRETS):
        assert absent not in text, absent


def test_mirror_job_page_applies_by_email(run_dir, no_network, site):
    out = site
    M.main(["--sqlite", str(make_sqlite(run_dir)), "--at", AT, "--out", str(out)])
    pages = [p for p in (out / "uk" / "jobs").rglob("index.html") if "openuk" in p.parent.name]
    assert len(pages) == 1
    t = pages[0].read_text(encoding="utf-8")
    assert "/api/apply" not in t and t.count('id="apply-form"') == 1 and t.count("gj-mirror-banner") == 1
    assert re.search(r'href="mailto:info@greenjobs\.co\.uk\?subject=Application%3A%20Ecologist%20%26%20Surveyor', t)
    assert M.email_apply(out) == 0  # second pass changes nothing


def test_apply_subject_comes_from_the_job_data_or_the_build_stops(tmp_path):
    form = '<h1>Similar jobs</h1><form class="job__apply-form" action="/api/apply"><button>Go</button></form>'
    page = tmp_path / "uk" / "jobs" / "j1" / "index.html"
    page.parent.mkdir(parents=True)
    page.write_text(form, encoding="utf-8")
    assert M.APPLY_FORM_RE.search(form)
    with pytest.raises(SystemExit, match="no JobPosting title"):
        M.email_apply(tmp_path)
    ld = '<script type="application/ld+json">{"@type": "JobPosting", "title": "Bat Surveyor"}</script>'
    page.write_text(ld + form, encoding="utf-8")
    assert M.email_apply(tmp_path) == 1
    t = page.read_text(encoding="utf-8")
    assert "Bat%20Surveyor" in t and "Similar%20jobs" not in t


def test_mirror_fails_loud_when_an_edition_is_empty(run_dir, no_network, capsys):
    out = run_dir / "site"
    assert M.main(["--sqlite", str(make_sqlite(run_dir, uk=False)), "--at", AT, "--out", str(out)]) == 2
    assert "uk" in capsys.readouterr().err and not out.exists()


def test_member_data_outside_the_run_folder_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [tmp_path / "run"])
    db = str(tmp_path / "d1.sqlite")
    assert M.main(["--sqlite", db]) == 2
    assert staff_exports.main(["--sqlite", db, "--out", str(tmp_path / "x")]) == 2
    assert not (tmp_path / "x").exists()


def test_staff_exports(run_dir, capsys):
    db, out = make_sqlite(run_dir), run_dir / "csv"
    for _ in range(2):  # a re-run overwrites
        assert staff_exports.main(["--sqlite", str(db), "--out", str(out), "--at", AT]) == 0
    printed = capsys.readouterr().out
    assert "4 live jobs, 1 applications" in printed and "Private Person" not in printed
    with open(out / "jobs_live.csv", encoding="utf-8-sig", newline="") as f:
        assert {r["title"] for r in csv.DictReader(f)} == {"Ecologist & Surveyor", "Solar Engineer"}
    with open(out / "applications.csv", encoding="utf-8-sig", newline="") as f:
        (row,) = csv.DictReader(f)
    assert row["delivery_status"] == "failed" and row["applicant_email"] == "applicant@example.com"
    assert row["cover_note"].startswith("'=") and row["phone"].startswith("'+")
    assert stat.S_IMODE((out / "applications.csv").stat().st_mode) == 0o600


def test_staff_exports_closing_time_earlier_today_is_closed_as_on_the_boards(run_dir):
    """29 Dec drill on the real export: a day-only comparison listed one closed job per board as live."""
    db, out = make_sqlite(run_dir), run_dir / "csv"
    with sqlite3.connect(db) as c:
        ids = [i for (i,) in c.execute("SELECT id FROM jobs WHERE status = 'live' AND site = 'ie' ORDER BY id")]
        for i, closing in zip(ids, ("2026-12-28T11:59:00Z", "2026-12-28")):
            c.execute("UPDATE jobs SET closing_at = ? WHERE id = ?", (closing, i))
        board = {r[0] for ed in ("ie", "uk") for r in c.execute(M.release.live_jobs_sql(ed, AT, None))}
    assert staff_exports.main(["--sqlite", str(db), "--out", str(out), "--at", AT]) == 0
    with open(out / "jobs_live.csv", encoding="utf-8-sig", newline="") as f:
        got = {r["job_id"] for r in csv.DictReader(f)}
    assert got == board and ids[0] not in got and ids[1] in got


def test_maintenance_page_is_self_contained(tmp_path):
    assert maintenance_page.main(["--out", str(tmp_path / "m")]) == 0
    t = (tmp_path / "m" / "index.html").read_text(encoding="utf-8")
    assert t == (tmp_path / "m" / "404.html").read_text(encoding="utf-8")
    assert "mailto:info@greenjobs.ie" in t and "mailto:info@greenjobs.co.uk" in t
    assert not re.search(r"https?://|<script|<form|<img|<link|noindex", t)
