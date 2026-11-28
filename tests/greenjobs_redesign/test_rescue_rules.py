"""pytest: zero-data-loss rescue rules of strategies_import.py (2026-11-28).

description: The first real test import (27 Nov) refused 286 jobs on the D1 CHECK limits and so orphaned 1,000
  applications. Each refusal reason is now a rescue: the value is fitted into the limit and flagged
  (flags["rescued_<rule>"]), the verbatim source row stays in strategies_source_rows, and an application whose job
  is not in the import lands on a closed placeholder job (created_by 'import:stub') that never overwrites a real
  job, whichever SQL file is applied first. Synthetic rows on the real header names only.
inputs: none (tmp_path)
outputs: pass / fail
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_jobs_applications_history as tj  # noqa: E402


def _emit(capsys, tmp_path, report, csv_path, *extra):
    out = tmp_path / f"{report}.sql"
    code, d = tj.imp(
        capsys,
        "--site",
        "ie",
        "--report",
        report,
        "--csv",
        csv_path,
        "--as-of",
        tj.AS_OF,
        "--emit-sql",
        out,
        "--max-reject-rate",
        "0.5",
        *extra,
    )
    assert code == 0 and d["sql_written"], d
    return out, d


def _jobs(tmp_path, rows):
    return tj.write_csv(tmp_path / "jobs.csv", tj.JOBS_H, rows)


def _apps(tmp_path, rows):
    return tj.write_csv(tmp_path / "apps.csv", tj.APPS_H, rows)


def test_job_values_fitted_never_refused(capsys, tmp_path):
    long_title = "Senior " + "Environmental " * 20 + "Officer"
    bloated = (
        "Line one.\n" + ("word " + " " * 40) * 600
    )  # > 20,000 chars, mostly whitespace
    huge = "x" * 25000
    jobs = _jobs(
        tmp_path,
        [
            tj.job("8001", title=long_title),
            tj.job("8002", title="PA"),
            tj.job("8003", title=""),
            tj.job("8004", desc=bloated),
            tj.job("8005", desc=huge),
            tj.job("8006", desc=""),
            tj.job("8007", sVicinityDesc="", sRegionDesc=""),
        ],
    )
    sql, d = _emit(capsys, tmp_path, "jobs", jobs)
    assert d["reject_reasons"] == {} and d["totals"]["rows_kept"] == 7
    f = d["flags"]
    for rule in (
        "title_long",
        "title_short",
        "title_missing",
        "description_long_whitespace",
        "description_long_truncated",
        "description_missing",
        "location_missing",
    ):
        assert f.get(f"rescued_{rule}") == 1, (rule, f)
    db = tj.db_file(tmp_path)
    tj.apply(db, sql)  # applied twice: converges, and every D1 CHECK holds
    rows = {
        r[0]: r[1:]
        for r in tj.q(db, "SELECT source_id, title, description, location FROM jobs")
    }
    assert len(rows) == 7
    assert len(rows["8001"][0]) == 160 and rows["8001"][0].endswith("…")
    assert rows["8002"][0] == "PA (Synthetic Ecology Ltd)"
    assert rows["8003"][0] == "REF-8003"  # the employer's own reference names it
    assert len(rows["8004"][1]) <= 20000 and not rows["8004"][1].endswith(
        "[…]"
    )  # whitespace only, no cut
    assert len(rows["8005"][1]) == 20000 and rows["8005"][1].endswith("[…]")
    assert "Location: Cork" in rows["8006"][1]
    assert rows["8007"][2] == "Not stated"
    # the full original stays verbatim
    raw = dict(
        tj.q(
            db,
            "SELECT source_id, row_json FROM strategies_source_rows WHERE source_id='8005'",
        )
    )
    assert huge in raw["8005"]


def test_application_rescues_and_stub_never_overwrites_a_real_job(capsys, tmp_path):
    jobs = _jobs(tmp_path, [tj.job("9001")])
    apps = _apps(
        tmp_path,
        [
            tj.app("9001", "ok@example.com", "10/10/2026"),
            tj.app("9001", "", "11/10/2026"),  # no email
            tj.app("9001", "noname@example.com", "12/10/2026", name=""),  # no name
            tj.app("7777", "orphan@example.com", "13/10/2026"),  # job not in the export
            tj.app("", "nojob@example.com", "14/10/2026"),  # no job id at all
        ],
    )
    jsql, _ = _emit(capsys, tmp_path, "jobs", jobs)
    asql, d = _emit(capsys, tmp_path, "applications", apps, "--jobs-csv", jobs)
    assert d["reject_reasons"] == {} and d["totals"]["rows_kept"] == 5
    for rule in (
        "applicant_email_missing",
        "applicant_name_missing",
        "stub_job",
        "job_id_missing",
    ):
        assert d["flags"].get(f"rescued_{rule}"), (rule, d["flags"])
    db = tj.db_file(tmp_path)
    tj.apply(db, jsql, asql)  # runbook order: jobs, then applications (twice: converges)
    assert tj.q(db, "SELECT COUNT(*) FROM applications") == [(5,)]
    assert tj.q(db, "SELECT title, created_by, status FROM jobs WHERE id='ie:strat:9001'") == [
        ("Ecologist", "import", "live")]  # a real job is never a stub
    stubs = dict(tj.q(db, "SELECT source_id, status FROM jobs WHERE created_by='import:stub'"))
    assert stubs == {"7777": "closed", "no-job-id": "closed"}
    emails = [r[0] for r in tj.q(db, "SELECT applicant_email FROM applications")]
    assert sum(e.endswith("@missing.invalid") for e in emails) == 1
    assert tj.q(db, "SELECT COUNT(*) FROM applications WHERE applicant_name='(name not given)'") == [(1,)]
    # the missing job turns up in a later jobs export: the real job replaces the stub, and re-applying the
    # applications SQL (stub = ON CONFLICT DO NOTHING) never brings the placeholder back
    (tmp_path / "later").mkdir()
    jsql2, _ = _emit(capsys, tmp_path / "later", "jobs", _jobs(tmp_path / "later", [tj.job("7777", title="Hydrologist")]))
    tj.apply(db, jsql2, asql)
    assert tj.q(db, "SELECT title, created_by, status FROM jobs WHERE id='ie:strat:7777'") == [("Hydrologist", "import", "live")]
    assert tj.q(db, "SELECT COUNT(*) FROM applications WHERE job_id='ie:strat:7777'") == [(1,)]


def test_stub_title_comes_from_the_application(capsys, tmp_path):
    jobs = _jobs(tmp_path, [tj.job("9001")])
    row = tj.app("5555", "a@example.com", "10/10/2026")
    row["JobTitle"] = "Hydrologist"
    asql, _ = _emit(
        capsys, tmp_path, "applications", _apps(tmp_path, [row]), "--jobs-csv", jobs
    )
    db = tj.db_file(tmp_path)
    tj.apply(db, asql)
    ((title, desc),) = tj.q(
        db, "SELECT title, description FROM jobs WHERE source_id='5555'"
    )
    assert title == "Hydrologist" and "Synthetic Ecology Ltd" in desc
