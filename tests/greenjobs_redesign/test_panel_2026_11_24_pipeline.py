"""Panel review 24 Nov 2026: fix 6 (overlapping export windows never duplicate an application in D1) and fix 12
(the UK import and reconcile refuse --expect-site-tag: the 8 sector domains' rows live in the UK export).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_jobs_applications_history as H  # noqa: E402

si, rj = H.si, H.rj


def test_overlapping_application_windows_import_each_application_once(capsys, tmp_path):
    jobs_csv, apps_csv = H.report_set(tmp_path)
    lines = apps_csv.read_text(encoding="utf-8").splitlines(keepends=True)
    overlap = (
        tmp_path / "apps_delta.csv"
    )  # a later window repeating two of the same source rows
    overlap.write_text("".join(lines[:3]), encoding="utf-8")
    db = H.db_file(tmp_path)
    js, as_ = tmp_path / "jobs.sql", tmp_path / "apps.sql"
    code, d = H.imp(
        capsys,
        "--site",
        "ie",
        "--report",
        "jobs",
        "--csv",
        jobs_csv,
        "--as-of",
        H.AS_OF,
        "--emit-sql",
        js,
        "--max-reject-rate",
        "0.5",
    )
    assert code == 0, d
    code, d = H.imp(
        capsys,
        "--site",
        "ie",
        "--report",
        "applications",
        "--csv",
        apps_csv,
        "--csv",
        overlap,
        "--jobs-csv",
        jobs_csv,
        "--as-of",
        H.AS_OF,
        "--emit-sql",
        as_,
        "--max-reject-rate",
        "0.5",
    )
    assert code == 0, d
    assert d["totals"]["records_out"] == 3 and d["totals"]["duplicates_collapsed"] == 2
    H.apply(db, js, as_)
    # the same three applications as the single-file import (two by one person on different days stay distinct)
    assert H.q(db, "SELECT COUNT(*) FROM applications") == [(3,)]
    H.apply(db, js, as_)  # re-run converges
    assert H.q(db, "SELECT COUNT(*) FROM applications") == [(3,)]


def test_uk_import_refuses_expect_site_tag(capsys, tmp_path):
    jobs_csv, _apps = H.report_set(tmp_path)
    code = si.main(
        [
            "--site",
            "uk",
            "--report",
            "jobs",
            "--csv",
            str(jobs_csv),
            "--expect-site-tag",
            "UK",
            "--as-of",
            H.AS_OF,
        ]
    )
    assert code == 2
    assert "refused for --site uk" in capsys.readouterr().out + capsys.readouterr().err
    with pytest.raises(si.UsageError):
        si.refuse_uk_site_tag("uk", "GJUK")
    si.refuse_uk_site_tag("ie", "IE")  # IE may still filter
    si.refuse_uk_site_tag("uk", None)


def test_uk_reconcile_refuses_expect_site_tag(capsys):
    assert rj.main(["--site", "uk", "--expect-site-tag", "UK"]) == 2
