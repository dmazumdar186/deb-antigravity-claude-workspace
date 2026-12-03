"""pytest: every job, every application, their history and files reach D1, and reconcile_jobs.py proves it.

description: Operator ruling 2026-11-22 (zero data loss; customers see no change except the UI). Synthetic fixtures
  only, built on the REAL Strategies header names (REAL_HEADERS_2026-11-19.json) for the report CSVs, and on the
  provisional full-export names of strategies_full_export_mapping.json for the dump. Covers: no retention cut for
  jobs / applications (a 2012 job and a 2013 application are imported), closed jobs emitted, two applications of
  one person to one job both kept, every source row verbatim (migration 0009), job meta + history, SQL applied twice
  converges; the full export as a CSV directory and as an MSSQL / MySQL dump; the schema-discovery gate failing on an
  unmapped table / column holding data, on a stated row count that differs, and passing after an archive_ok ruling;
  application files checked against the manifest, the download and the store; reconcile_jobs exit 0 on a faithful
  D1 and exit 1 on a missing row, a changed field, a refused row and a file missing from the store.
inputs: none (tmp_path fixtures)
outputs: pass / fail
"""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(PKG))

import reconcile_jobs as rj  # noqa: E402
import strategies_full_import as fi  # noqa: E402
import strategies_import as si  # noqa: E402

D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
REAL = json.loads(
    (
        REPO
        / "deliverables"
        / "greenjobs_migration_2026-11-06"
        / "build"
        / "import"
        / "REAL_HEADERS_2026-11-19.json"
    ).read_text(encoding="utf-8")
)
JOBS_H = REAL["sites"]["ie"]["Jobs (All jobs only)"]
APPS_H = REAL["sites"]["ie"]["Job Applications"]
REG_H = REAL["sites"]["ie"]["Members registration details"]
DESC = "Synthetic advert text for the history import test. Lead surveys and reporting across the region."
AS_OF = "2026-11-22"


def db_file(tmp_path: Path) -> Path:
    p = tmp_path / "d1.sqlite"
    con = sqlite3.connect(p)
    con.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        con.executescript(m.read_text(encoding="utf-8"))
    con.commit()
    con.close()
    return p


def apply(db: Path, *sql_files: Path, times: int = 2) -> None:
    con = sqlite3.connect(db)
    con.execute("PRAGMA foreign_keys = ON")
    for _ in range(times):
        for f in sql_files:
            con.executescript(f.read_text(encoding="utf-8"))
    con.commit()
    con.close()


def q(db: Path, sql: str, *params):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def write_csv(path: Path, header: list[str], rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            seen: dict[str, int] = {}
            out = []
            for h in header:
                seen[h] = seen.get(h, 0) + 1
                out.append(r.get(h, "") if seen[h] == 1 else "")
            w.writerow(out)
    return path


def job(
    pk, title="Ecologist", live="01/10/2026", expiry="30/12/2026", desc=DESC, **kw
) -> dict:
    return {
        "JobPK": pk,
        "ClientFK": "501",
        "SiteFK": "1",
        "JobTitle": title,
        "LiveDate": live,
        "ExpiryDate": expiry,
        "JobRef": f"REF-{pk}",
        "SalaryMin": "40000",
        "SalaryMax": "50000",
        "SalaryFrame": "Per Annum",
        "Email": "jobs@employer.example",
        "CompanyName": "Synthetic Ecology Ltd",
        "JobDescription": desc,
        "sRegionDesc": "Munster",
        "sVicinityDesc": "Cork",
        "sJobTypeDesc": "Permanent",
        "sIndustrySectorDesc": "Ecology",
        "NoApplications": "2",
        "NoViews": "120",
        "NoSearches": "40",
        "LastChange": "02/10/2026",
        "EditedBy": "poster@employer.example",
        "JobStatus": "LIVE",  # S1 2026-12-03: live needs the Strategies status LIVE too
        **kw,
    }


def app(job_pk, email, date, name="Test Applicant") -> dict:
    return {
        "JobPk": job_pk,
        "ApplicationDate": date,
        "JobTitle": "Ecologist",
        "JobRef": f"REF-{job_pk}",
        "CompanyName": "Synthetic Ecology Ltd",
        "Name": name,
        "CandEmail": email,
        "ExpiryDate": "30/12/2026",
    }


def imp(capsys, *argv) -> tuple[int, dict]:
    code = si.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, json.loads(out)


def recon(capsys, *argv) -> tuple[int, dict]:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
    code = rj.main([str(a) for a in argv])
    capsys.readouterr()
    return code, (json.loads(out.read_text(encoding="utf-8")) if out else {})


def report_set(tmp_path: Path, *, dirty: bool = False) -> tuple[Path, Path]:
    jobs = [
        job("9001"),
        job(
            "9002",
            title="Wind Analyst",
            live="01/03/2012",
            expiry="30/04/2012",
            NoApplications="1",
        ),
    ]
    apps = [
        app("9001", "one@example.com", "10/10/2026"),
        app("9001", "One@Example.com", "12/10/2026"),
        app("9002", "two@example.com", "15/03/2012", name="Second Applicant"),
    ]
    if dirty:
        jobs.append(
            job("9003", title="Short", desc="too short")
        )  # refused by the D1 CHECK (description >= 20)
        apps.append(
            app("9999", "orphan@example.com", "01/10/2026")
        )  # job not in the export
    return (
        write_csv(tmp_path / "jobs.csv", JOBS_H, jobs),
        write_csv(tmp_path / "apps.csv", APPS_H, apps),
    )


def import_reports(capsys, tmp_path: Path, jobs_csv: Path, apps_csv: Path) -> Path:
    db = db_file(tmp_path)
    js, as_ = tmp_path / "jobs.sql", tmp_path / "apps.sql"
    code, d = imp(
        capsys,
        "--site",
        "ie",
        "--report",
        "jobs",
        "--csv",
        jobs_csv,
        "--as-of",
        AS_OF,
        "--emit-sql",
        js,
        "--max-reject-rate",
        "0.5",
    )
    assert code == 0 and d["sql_written"], d
    code, d = imp(
        capsys,
        "--site",
        "ie",
        "--report",
        "applications",
        "--csv",
        apps_csv,
        "--jobs-csv",
        jobs_csv,
        "--as-of",
        AS_OF,
        "--emit-sql",
        as_,
        "--max-reject-rate",
        "0.5",
    )
    assert code == 0 and d["sql_written"], d
    apply(db, js, as_)
    return db


# --------------------------------------------------------------------------- report CSVs


def test_all_jobs_and_applications_imported_with_history(capsys, tmp_path):
    jobs_csv, apps_csv = report_set(tmp_path)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    assert q(db, "SELECT source_id, status FROM jobs ORDER BY source_id") == [
        ("9001", "live"),
        ("9002", "closed"),
    ]
    # both applications of one person to one job (different days) and the 2013 one: no retention, nothing merged
    rows = q(
        db,
        "SELECT job_id, applicant_email, submitted_at FROM applications ORDER BY submitted_at",
    )
    assert [r[0] for r in rows] == ["ie:strat:9002", "ie:strat:9001", "ie:strat:9001"]
    canon = hashlib.sha256(b"ie|ie:strat:9001|one@example.com").hexdigest()
    assert q(db, "SELECT COUNT(*) FROM applications WHERE dedupe_key = ?", canon) == [
        (1,)
    ]  # the Worker's apply dedupe
    assert q(
        db,
        "SELECT job_ref, no_applications, no_views, edited_by FROM job_strategies_meta WHERE job_id='ie:strat:9001'",
    ) == [("REF-9001", 2, 120, "poster@employer.example")]
    assert q(
        db, "SELECT action, actor, at FROM job_history WHERE job_id='ie:strat:9001'"
    ) == [("edited", "poster@employer.example", "2026-10-02T00:00:00Z")]
    src = q(
        db,
        "SELECT entity, disposition, COUNT(*) FROM strategies_source_rows GROUP BY entity, disposition ORDER BY entity",
    )
    assert src == [("application", "imported", 3), ("job", "imported", 2)]
    raw = json.loads(
        q(db, "SELECT row_json FROM strategies_source_rows WHERE source_id='9001'")[0][
            0
        ]
    )
    assert (
        raw["NoSearches"] == "40" and raw["ReferralAmount#2"] == ""
    )  # every column verbatim, duplicate header kept
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--jobs-csv",
        jobs_csv,
        "--applications-csv",
        apps_csv,
        "--d1-sqlite",
        db,
        "--as-of",
        AS_OF,
        "--out",
        tmp_path / "r.json",
    )
    assert code == 0, rep["problems"]
    assert (
        rep["jobs"]["by_status"]["source"]
        == {"live": 1, "closed": 1}
        == rep["jobs"]["by_status"]["d1"]
    )
    assert rep["applications"]["imported"] == 3 and rep["gate"]["pass"]
    # 9002 says NoApplications=1 and has 1; 9001 says 2 and has 2: no difference listed
    assert rep["applications"]["per_job_vs_NoApplications"]["jobs_differing"] == 0


def test_reconcile_fails_on_missing_changed_and_refused(capsys, tmp_path):
    jobs_csv, apps_csv = report_set(tmp_path)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    con = sqlite3.connect(db)
    con.execute("UPDATE jobs SET title = 'Tampered Title' WHERE id = 'ie:strat:9002'")
    con.execute("DELETE FROM applications WHERE submitted_at LIKE '2012%'")
    con.commit()
    con.close()
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--jobs-csv",
        jobs_csv,
        "--applications-csv",
        apps_csv,
        "--d1-sqlite",
        db,
        "--as-of",
        AS_OF,
        "--out",
        tmp_path / "r.json",
    )
    assert code == 1
    assert rep["jobs"]["mismatched"] == 1 and rep["applications"]["missing"] == 1
    assert {p["reason"] for p in rep["problems"]} >= {"fields:title", "not_in_d1"}
    # a console edit is explained, not a mismatch
    con = sqlite3.connect(db)
    con.execute("UPDATE jobs SET source = 'console' WHERE id = 'ie:strat:9002'")
    con.commit()
    con.close()
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--jobs-csv",
        jobs_csv,
        "--d1-sqlite",
        db,
        "--as-of",
        AS_OF,
        "--out",
        tmp_path / "r2.json",
    )
    assert code == 0 and rep["jobs"]["explained"] == {"edited_on_platform": 1}


def test_dirty_rows_are_rescued_and_the_gate_passes(capsys, tmp_path):
    # 2026-11-28 rescue rules (zero data loss): a too-short job description is rebuilt from the job's own fields and
    # an application to a job missing from the export lands on a closed placeholder job. Nothing is refused.
    jobs_csv, apps_csv = report_set(tmp_path, dirty=True)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    held = q(db, "SELECT entity, disposition FROM strategies_source_rows WHERE disposition <> 'imported'")
    assert held == []
    (desc,) = q(db, "SELECT description FROM jobs WHERE id='ie:strat:9003'")[0]
    assert len(desc) >= 20 and desc.endswith("too short")  # the original text is kept, after a built lead
    assert q(db, "SELECT status, created_by FROM jobs WHERE id='ie:strat:9999'") == [("closed", "import:stub")]
    assert q(db, "SELECT COUNT(*) FROM applications WHERE job_id='ie:strat:9999'") == [(1,)]
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--jobs-csv",
        jobs_csv,
        "--applications-csv",
        apps_csv,
        "--d1-sqlite",
        db,
        "--as-of",
        AS_OF,
        "--out",
        tmp_path / "r.json",
    )
    assert code == 0 and rep["gate"]["missing"] == 0, rep.get("problems")


def test_dump_view_and_usage_errors(capsys, tmp_path):
    jobs_csv, apps_csv = report_set(tmp_path)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    dump = tmp_path / "d1.sql"
    con = sqlite3.connect(db)
    dump.write_text("\n".join(con.iterdump()), encoding="utf-8")
    con.close()
    code, _ = recon(
        capsys,
        "--site",
        "ie",
        "--jobs-csv",
        jobs_csv,
        "--d1-dump",
        dump,
        "--as-of",
        AS_OF,
    )
    assert code == 0
    assert rj.main(["--site", "ie", "--d1-dump", str(dump)]) == 2  # no source
    assert (
        rj.main(
            [
                "--site",
                "ie",
                "--applications-csv",
                str(apps_csv),
                "--d1-dump",
                str(dump),
            ]
        )
        == 2
    )
    capsys.readouterr()


# --------------------------------------------------------------------------- full database export

FILE_A = b"%PDF-1.4 synthetic cv one\n"
FILE_B = b"%PDF-1.4 synthetic cover two\n"


def full_export(
    tmp_path: Path, *, extra_col: bool = False, lookup: bool = False
) -> Path:
    exp = tmp_path / "export"
    exp.mkdir()
    jh = JOBS_H + (["SecretNotes"] if extra_col else [])
    j1 = job("9001")
    if extra_col:
        j1["SecretNotes"] = "internal note"
    write_csv(
        exp / "Jobs.csv", jh, [j1, job("9002", live="01/03/2012", expiry="30/04/2012")]
    )
    ah = [
        "ApplicationPK",
        "JobPk",
        "CandidateFK",
        "ApplicationDate",
        "Name",
        "CandEmail",
        "CoverLetter",
    ]
    write_csv(
        exp / "Applications.csv",
        ah,
        [
            {
                "ApplicationPK": "A1",
                "JobPk": "9001",
                "CandidateFK": "1001",
                "ApplicationDate": "10/10/2026",
                "Name": "Test Applicant",
                "CandEmail": "one@example.com",
                "CoverLetter": "Dear hiring manager, it's me.",
            },
            {
                "ApplicationPK": "A2",
                "JobPk": "9001",
                "CandidateFK": "1001",
                "ApplicationDate": "12/10/2026",
                "Name": "Test Applicant",
                "CandEmail": "one@example.com",
                "CoverLetter": "",
            },
            {
                "ApplicationPK": "A3",
                "JobPk": "9002",
                "CandidateFK": "1002",
                "ApplicationDate": "15/03/2012",
                "Name": "Second Applicant",
                "CandEmail": "two@example.com",
                "CoverLetter": "",
            },
        ],
    )
    write_csv(
        exp / "FilterQuestions.csv",
        ["QuestionPK", "JobFK", "QuestionText", "SortOrder"],
        [
            {
                "QuestionPK": "Q1",
                "JobFK": "9001",
                "QuestionText": "Do you hold a full driving licence?",
                "SortOrder": "1",
            }
        ],
    )
    write_csv(
        exp / "FilterAnswers.csv",
        ["AnswerPK", "ApplicationFK", "QuestionFK", "Answer"],
        [
            {
                "AnswerPK": "N1",
                "ApplicationFK": "A1",
                "QuestionFK": "Q1",
                "Answer": "Yes",
            }
        ],
    )
    write_csv(
        exp / "ApplicationFiles.csv",
        ["FilePK", "ApplicationFK", "FileType", "FilePath", "FileName"],
        [
            {
                "FilePK": "F1",
                "ApplicationFK": "A1",
                "FileType": "CV",
                "FilePath": "files/a1/cv.pdf",
                "FileName": "cv.pdf",
            },
            {
                "FilePK": "F2",
                "ApplicationFK": "A1",
                "FileType": "Cover letter",
                "FilePath": "files/a1/cover.pdf",
                "FileName": "cover.pdf",
            },
        ],
    )
    write_csv(
        exp / "JobHistory.csv",
        ["HistoryPK", "JobFK", "Action", "EditedBy", "ChangeDate"],
        [
            {
                "HistoryPK": "H1",
                "JobFK": "9001",
                "Action": "added",
                "EditedBy": "poster@employer.example",
                "ChangeDate": "01/10/2026",
            },
            {
                "HistoryPK": "H2",
                "JobFK": "9002",
                "Action": "expired",
                "EditedBy": "system",
                "ChangeDate": "30/04/2012",
            },
        ],
    )
    write_csv(
        exp / "Candidates.csv",
        REG_H,
        [{"CandidatePK": "1001", "email": "one@example.com", "FirstName": "Test"}],
    )
    if lookup:
        write_csv(
            exp / "tblColours.csv",
            ["ColourPK", "Colour"],
            [{"ColourPK": "1", "Colour": "green"}],
        )
    files = tmp_path / "files"
    (files / "files" / "a1").mkdir(parents=True)
    (files / "files" / "a1" / "cv.pdf").write_bytes(FILE_A)
    (files / "files" / "a1" / "cover.pdf").write_bytes(FILE_B)
    man = tmp_path / "manifest.csv"
    write_csv(
        man,
        ["path", "record_id", "record_type", "size", "sha256"],
        [
            {
                "path": "files/a1/cv.pdf",
                "record_id": "A1",
                "record_type": "application",
                "size": str(len(FILE_A)),
                "sha256": hashlib.sha256(FILE_A).hexdigest(),
            },
            {
                "path": "files/a1/cover.pdf",
                "record_id": "A1",
                "record_type": "application",
                "size": str(len(FILE_B)),
                "sha256": hashlib.sha256(FILE_B).hexdigest(),
            },
            {
                "path": "members/1001/cv.docx",
                "record_id": "1001",
                "record_type": "member",
                "size": "10",
                "sha256": "0" * 64,
            },
        ],
    )
    return exp


def full(capsys, *argv) -> tuple[int, dict]:
    code = fi.main([str(a) for a in argv])
    return code, json.loads(capsys.readouterr().out)


def test_discovery_fails_on_unmapped_data_then_passes_after_ruling(capsys, tmp_path):
    exp = full_export(tmp_path, extra_col=True, lookup=True)
    code, d = full(capsys, "--site", "ie", "--export", exp, "--discover")
    assert code == 3 and d["status"] == "gate_failed"
    reasons = {
        (f["table"], f["column"], f["reason"]) for f in d["discovery"]["failures"]
    }
    assert reasons == {
        ("Jobs", "SecretNotes", "unmapped_column_with_data"),
        ("tblColours", None, "unmapped_table_with_data"),
    }
    roles = {t["table"]: t["role"] for t in d["discovery"]["tables"]}
    assert (
        roles["Candidates"] == "owned_elsewhere"
        and roles["FilterAnswers"] == "application_answers"
    )
    assert "internal note" not in json.dumps(d) and "one@example.com" not in json.dumps(
        d
    )  # names and counts only
    sql = tmp_path / "x.sql"
    code, d = full(capsys, "--site", "ie", "--export", exp, "--emit-sql", sql)
    assert (
        code == 3 and not sql.exists()
    )  # nothing is imported while data would be dropped
    m = json.loads(fi.DEFAULT_FULL_MAPPING.read_text(encoding="utf-8"))
    m["entities"]["jobs"]["preserved_verbatim"] = [
        "SecretNotes"
    ]  # reviewed: the verbatim copy suffices
    m["archive_ok"]["tables"] = {
        "tblColours": "lookup table, no customer data (operator 2026-11-22)"
    }
    mp = tmp_path / "mapping_full.json"
    mp.write_text(json.dumps(m), encoding="utf-8")
    code, d = full(
        capsys, "--site", "ie", "--export", exp, "--discover", "--mapping-full", mp
    )
    assert code == 0 and d["discovery"]["pass"], d["discovery"]["failures"]


def test_row_counts_must_match(capsys, tmp_path):
    exp = full_export(tmp_path)
    counts = write_csv(
        tmp_path / "counts.csv",
        ["table", "rows"],
        [
            {"table": t, "rows": n}
            for t, n in (
                ("Jobs", 2),
                ("Applications", 4),
                ("FilterQuestions", 1),
                ("FilterAnswers", 1),
                ("ApplicationFiles", 2),
                ("JobHistory", 2),
                ("Candidates", 1),
                ("Banners", 7),
            )
        ],
    )
    code, d = full(
        capsys, "--site", "ie", "--export", exp, "--discover", "--row-counts", counts
    )
    assert code == 3
    got = {(f["table"], f["reason"]) for f in d["discovery"]["failures"]}
    assert got == {
        ("applications", "row_count_mismatch"),
        ("banners", "table_missing_from_export"),
    }


def run_full(capsys, tmp_path: Path, exp: Path) -> tuple[Path, Path, dict]:
    db = db_file(tmp_path)
    sql, plan = tmp_path / "full.sql", tmp_path / "plan.json"
    code, d = full(
        capsys,
        "--site",
        "ie",
        "--export",
        exp,
        "--as-of",
        AS_OF,
        "--manifest",
        tmp_path / "manifest.csv",
        "--files-dir",
        tmp_path / "files",
        "--emit-sql",
        sql,
        "--upload-plan-out",
        plan,
    )
    assert code == 0 and d["sql_written"], d
    apply(db, sql)
    return db, plan, d


def store_manifest_from(plan: Path, out: Path, drop: int = 0) -> Path:
    """What the staff endpoint returns once the upload plan ran (simulated R2: the plan's own sha256 / size)."""
    files = json.loads(plan.read_text(encoding="utf-8"))["files"]
    out.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "store_key": f["store_key"],
                        "sha256": f["sha256"],
                        "bytes": f["bytes"],
                        "present": True,
                    }
                    for f in files[drop:]
                ]
            }
        ),
        encoding="utf-8",
    )
    return out


def test_full_export_csv_dir_import_and_reconcile(capsys, tmp_path):
    exp = full_export(tmp_path)
    db, plan, d = run_full(capsys, tmp_path, exp)
    assert (
        d["built"]["files"] == {"ok": 2} and d["built"]["manifest_other_records"] == 1
    )
    assert q(db, "SELECT id FROM applications ORDER BY id") == [
        ("ie:strat:A1",),
        ("ie:strat:A2",),
        ("ie:strat:A3",),
    ]
    assert q(db, "SELECT cover_note FROM applications WHERE id='ie:strat:A1'") == [
        ("Dear hiring manager, it's me.",)
    ]
    assert q(db, "SELECT question, answer FROM application_answers") == [
        ("Do you hold a full driving licence?", "Yes")
    ]
    kinds = q(db, "SELECT kind, sha256, bytes FROM application_files ORDER BY kind")
    assert kinds == [
        ("cover", hashlib.sha256(FILE_B).hexdigest(), len(FILE_B)),
        ("cv", hashlib.sha256(FILE_A).hexdigest(), len(FILE_A)),
    ]
    assert q(db, "SELECT COUNT(*) FROM job_history") == [
        (4,)
    ]  # 2 from the history table + 2 LastChange events
    p = json.loads(plan.read_text(encoding="utf-8"))
    assert len(p["files"]) == 2 and all(
        f["store_key"].startswith("applications/ie/") for f in p["files"]
    )
    args = [
        "--site",
        "ie",
        "--export",
        exp,
        "--as-of",
        AS_OF,
        "--manifest",
        tmp_path / "manifest.csv",
        "--files-dir",
        tmp_path / "files",
        "--d1-sqlite",
        db,
    ]
    code, rep = recon(capsys, *args, "--out", tmp_path / "r0.json")
    assert (
        code == 1 and rep["files"]["missing"] == 2
    )  # the store was not checked: never a silent pass
    sm = store_manifest_from(plan, tmp_path / "store.json")
    code, rep = recon(
        capsys, *args, "--store-manifest", sm, "--out", tmp_path / "r1.json"
    )
    assert code == 0, rep["problems"]
    assert (
        rep["files"]["imported"] == 2
        and rep["applications"]["answers"]["imported"] == 1
    )
    assert rep["other_source_rows"]["events"]["imported"] == 2
    sm = store_manifest_from(plan, tmp_path / "store2.json", drop=1)
    code, rep = recon(
        capsys, *args, "--store-manifest", sm, "--out", tmp_path / "r2.json"
    )
    assert (
        code == 1
        and rep["files"]["missing"] == 1
        and rep["problems"][0]["reason"] == "not_in_store"
    )


def test_full_export_bad_file_is_unverified_not_uploaded(capsys, tmp_path):
    exp = full_export(tmp_path)
    (tmp_path / "files" / "files" / "a1" / "cv.pdf").write_bytes(
        b"corrupted in transit"
    )
    db, plan, d = run_full(capsys, tmp_path, exp)
    assert d["built"]["files"] == {"ok": 1, "sha_mismatch": 1}
    assert q(
        db, "SELECT kind, store_key IS NULL FROM application_files ORDER BY kind"
    ) == [("cover", 0), ("cv", 1)]
    sm = store_manifest_from(plan, tmp_path / "store.json")
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--export",
        exp,
        "--as-of",
        AS_OF,
        "--manifest",
        tmp_path / "manifest.csv",
        "--files-dir",
        tmp_path / "files",
        "--d1-sqlite",
        db,
        "--store-manifest",
        sm,
        "--out",
        tmp_path / "r.json",
    )
    assert code == 1 and rep["files"]["mismatched"] == 1


def test_sql_dump_mssql_and_mysql(capsys, tmp_path):
    mssql = """
    CREATE TABLE [dbo].[Jobs] ([JobPK] int NOT NULL, [ClientFK] int, [JobTitle] nvarchar(200), [JobDescription] ntext,
      [sVicinityDesc] nvarchar(80), [LiveDate] datetime, [ExpiryDate] datetime, [JobStatus] nvarchar(40), CONSTRAINT [PK_Jobs] PRIMARY KEY ([JobPK]));
    GO
    INSERT INTO [dbo].[Jobs] ([JobPK], [ClientFK], [JobTitle], [JobDescription], [sVicinityDesc], [LiveDate], [ExpiryDate], [JobStatus])
    VALUES (9001, 501, N'Ecologist', N'O''Brien & Co: lead habitat surveys across the region, all year.', N'Cork', '2026-10-01', '2026-12-30', 'LIVE'),
           (9002, NULL, 'Old Role', 'A long expired advert from 2012 with enough text in it.', 'Galway', '2012-03-01', '2012-04-30', 'EXPIRED');
    GO
    CREATE TABLE [dbo].[Applications] ([ApplicationPK] int, [JobPk] int, [ApplicationDate] datetime, [Name] nvarchar(120), [CandEmail] nvarchar(254));
    INSERT INTO [Applications] VALUES (1, 9001, '2026-10-10', N'Seán Ó Test', 'sean@example.com');
    """
    exp = tmp_path / "dump.sql"
    exp.write_text(mssql, encoding="utf-8")
    tables = fi.load_export(exp)
    assert (
        tables["jobs"].columns[:3] == ["JobPK", "ClientFK", "JobTitle"]
        and len(tables["jobs"].rows) == 2
    )
    assert (
        tables["jobs"].rows[0][3].startswith("O'Brien")
        and tables["jobs"].rows[1][1] is None
    )
    db = db_file(tmp_path)
    sql = tmp_path / "dump_out.sql"
    code, d = full(
        capsys, "--site", "ie", "--export", exp, "--as-of", AS_OF, "--emit-sql", sql
    )
    assert code == 0, d["discovery"]["failures"]
    apply(db, sql)
    assert q(db, "SELECT id, status FROM jobs ORDER BY id") == [
        ("ie:strat:9001", "live"),
        ("ie:strat:9002", "closed"),
    ]
    assert q(db, "SELECT applicant_name FROM applications") == [("Seán Ó Test",)]
    code, rep = recon(
        capsys,
        "--site",
        "ie",
        "--export",
        exp,
        "--as-of",
        AS_OF,
        "--d1-sqlite",
        db,
        "--out",
        tmp_path / "r.json",
    )
    assert code == 0, rep["problems"]
    my = fi.parse_sql_dump(
        "CREATE TABLE `Jobs` (`JobPK` int, `JobTitle` text) ENGINE=InnoDB;\n"
        "INSERT INTO `Jobs` VALUES (1,'It\\'s a \\\"test\\\"\\n'),(2,NULL);",
        "auto",
    )
    assert my["jobs"].rows == [["1", 'It\'s a "test"\n'], ["2", None]]
    with pytest.raises(si.UsageError):
        fi.parse_sql_dump("INSERT INTO Jobs (JobPK) VALUES (GETDATE());")
    with pytest.raises(si.UsageError):
        fi.parse_sql_dump("INSERT INTO Jobs (A, B) VALUES (1);")


def test_export_inside_repo_refused(capsys):
    code, d = full(
        capsys, "--site", "ie", "--export", REPO / "deliverables", "--discover"
    )
    assert code == 2 and "outside the git repo" in d["error"]


# --------------------------------------------------------------------------- audit 2026-12-01 M2 / M3


def test_max_explained_zero_catches_a_tampered_console_job(capsys, tmp_path):
    """M3 probe: source='console' + a tampered title is 'explained' without a content check; at the switch (freeze,
    nobody can edit) --max-explained 0 must turn it into a failure."""
    jobs_csv, apps_csv = report_set(tmp_path)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    con = sqlite3.connect(db)
    con.execute("UPDATE jobs SET source = 'console', title = 'Tampered' WHERE site = 'ie'")
    con.commit()
    con.close()
    argv = ["--site", "ie", "--jobs-csv", jobs_csv, "--applications-csv", apps_csv, "--d1-sqlite", db,
            "--as-of", AS_OF, "--out", tmp_path / "r.json"]
    code, rep = recon(capsys, *argv)
    assert code == 0 and rep["jobs"]["explained"]["edited_on_platform"] == 2  # the old hole, without the cap
    code, rep = recon(capsys, *argv, "--max-explained", "0")
    assert code == 1 and rep["gate"]["explained"] >= 2 and rep["gate"]["explained_ok"] is False
    assert recon(capsys, *argv, "--max-explained", "-1")[0] == 2


def test_max_explained_zero_passes_a_faithful_import(capsys, tmp_path):
    jobs_csv, apps_csv = report_set(tmp_path)
    db = import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    code, rep = recon(capsys, "--site", "ie", "--jobs-csv", jobs_csv, "--applications-csv", apps_csv,
                      "--d1-sqlite", db, "--as-of", AS_OF, "--max-explained", "0", "--out", tmp_path / "r.json")
    assert code == 0 and rep["gate"]["explained"] == 0, rep["problems"]


def test_ie_reconcile_needs_the_uk_jobs_csv_the_import_used(capsys, tmp_path):
    """M2: a UK role on the IE board takes its greenjobs.co.uk twin's GBP figures at import; the reconcile only
    rebuilds the same row when given the same --uk-jobs-csv (else a false 'fields:currency' FAIL)."""
    uk_role = dict(sRegionDesc="England", sVicinityDesc="Manchester", CompanyName="Mattinson Partnership",
                   SalaryMin="45000", SalaryMax="50000")
    ie = write_csv(tmp_path / "ie_jobs.csv", JOBS_H, [job("9101", title="Senior Ecologist", **uk_role)])
    uk = write_csv(tmp_path / "uk_jobs.csv", REAL["sites"]["uk"]["Jobs (All jobs only)"],
                   [job("8101", title="Senior Ecologist", SalaryDesc="£45,000 - £50,000", **uk_role)])
    db = db_file(tmp_path)
    js = tmp_path / "jobs.sql"
    code, d = imp(capsys, "--site", "ie", "--report", "jobs", "--csv", ie, "--uk-jobs-csv", uk, "--as-of", AS_OF,
                  "--emit-sql", js)
    assert code == 0 and d["sterling"]["restored_gbp"] == 1, d.get("sterling")
    apply(db, js)
    argv = ["--site", "ie", "--jobs-csv", ie, "--d1-sqlite", db, "--as-of", AS_OF, "--max-explained", "0"]
    code, rep = recon(capsys, *argv, "--out", tmp_path / "r1.json")
    assert code == 1 and any("currency" in p["reason"] for p in rep["problems"]), rep["problems"]
    code, rep = recon(capsys, *argv, "--uk-jobs-csv", uk, "--out", tmp_path / "r2.json")
    assert code == 0, rep["problems"]
