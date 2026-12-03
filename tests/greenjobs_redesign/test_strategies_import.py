"""pytest suite for execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py.

description: Synthetic-fixture tests for the Strategies CSV -> D1 importer: header aliases, cp1252 +
  semicolon + CRLF batch, cross-batch dedupe, retention, hostile input (formula, prompt injection,
  traversal, ragged, NUL), every gate (yield floor, reject ceiling, retention bounds, missing header),
  path refusals (repo, .tmp, symlink escape), no PII in stdout/report, and emitted SQL applied twice
  to d1/schema.sql in sqlite3 :memory: with identical row counts.
inputs: tests/greenjobs_redesign/fixtures/strategies/*.csv (fake data only)
outputs: pytest result; temp files under pytest's tmp_path only
Run: python3 -m pytest tests/greenjobs_redesign/test_strategies_import.py -q
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "strategies_import.py"
SCHEMA = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1" / "schema.sql"
FIX = Path(__file__).resolve().parent / "fixtures" / "strategies"
CFG = FIX / "candidate_config_all.json"  # test-only: every personal report and field (import is off without it)
MIG2 = SCHEMA.parent / "migrations" / "0002_job_facets.sql"
MIG3 = SCHEMA.parent / "migrations" / "0003_classifier_feed_review_employers.sql"
AS_OF = "2026-11-07"

# One strategies_import module per process (audit 2026-12-01 L2): re-executing it under the same sys.modules name
# replaced the module that accounts_import / reconcile_* already hold, so a later `pytest.raises(si.UsageError)`
# in test_dpa_guards compared two different UsageError classes and failed only in a combined run.
if str(SCRIPT.parent) not in sys.path:
    sys.path.insert(0, str(SCRIPT.parent))
import strategies_import as si  # noqa: E402

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def fixture_emails() -> set[str]:
    out = set()
    for p in FIX.glob("*.csv"):
        out |= {e.lower() for e in EMAIL_RE.findall(p.read_bytes().decode("cp1252", errors="replace"))}
    return out


def run(capsys, *argv) -> tuple[int, dict, str]:
    code = si.main([str(a) for a in argv])
    out = capsys.readouterr().out
    return code, json.loads(out), out


def base(report, *csvs):
    args = ["--site", "ie", "--report", report, "--as-of", AS_OF]
    for c in csvs:
        args += ["--csv", c]
    return args


def write_csv(path: Path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


def fresh_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.executescript(MIG2.read_text(encoding="utf-8"))  # job_facets (the one facet table) for classified jobs
    con.executescript(MIG3.read_text(encoding="utf-8"))  # job_review for classified jobs
    con.execute("PRAGMA foreign_keys = ON")
    return con


def counts(con) -> dict:
    # Fixed literal statements per table (no string-built SQL).
    queries = {
        "employers": "SELECT COUNT(*) FROM employers",
        "jobs": "SELECT COUNT(*) FROM jobs",
        "candidates": "SELECT COUNT(*) FROM candidates",
        "applications": "SELECT COUNT(*) FROM applications",
        "import_batches": "SELECT COUNT(*) FROM import_batches",
    }
    return {t: con.execute(q).fetchone()[0] for t, q in queries.items()}


# --------------------------------------------------------------------------- dry run behaviour

def test_candidates_dry_run_two_batches(capsys):
    code, d, out = run(capsys, *base("candidates", FIX / "candidates_batch1.csv", FIX / "candidates_batch2_cp1252.csv"))
    assert code == 0 and d["status"] == "ok" and d["mode"] == "dry_run" and d["sql_written"] is False
    f1, f2 = d["files"]
    assert (f1["encoding"], f1["delimiter"]) == ("utf-8", ",")
    assert (f2["encoding"], f2["delimiter"]) == ("cp1252", ";")
    assert f1["excluded"] == {"outside_retention": 1, "no_activity_date": 1}
    assert d["reject_reasons"] == {"unsafe_filename": 1, "ragged_row": 1, "invalid_email": 1}
    assert d["totals"]["duplicates_collapsed"] == 1 and d["totals"]["records_out"] == 18
    assert d["flags"]["formula_injection"] == 1 and d["flags"]["prompt_injection"] == 1
    assert d["flags"]["nul_removed"] == 1
    for r in d["rejects"]:
        assert set(r) == {"file", "row", "column", "reason", "evidence"} and len(r["evidence"]) <= 40
    reasons = {w["reason"] for w in d["warnings"]}
    assert "formula_injection_flagged" in reasons and "prompt_injection_flagged" in reasons


def test_no_pii_in_stdout_or_report(capsys, tmp_path):
    rep = tmp_path / "report.json"
    outs = []
    for argv in (base("candidates", FIX / "candidates_batch1.csv", FIX / "candidates_batch2_cp1252.csv"),
                 base("applications", FIX / "applications.csv") + ["--jobs-csv", FIX / "jobs.csv"],
                 base("recruiters", FIX / "recruiters.csv"),
                 base("profiles", FIX / "profiles.csv") + ["--candidates-csv", FIX / "candidates_batch1.csv"]):
        _, _, out = run(capsys, *argv, "--report-out", rep)
        outs += [out, rep.read_text(encoding="utf-8")]
    blob = "\n".join(outs).lower()
    for email in fixture_emails():
        assert email not in blob, "full email leaked"
    for pii in ("candidate one", "o'candidate", "seán", "555 0101", "555 1011", "test contact one", "hyperlink"):
        assert pii not in blob, pii
    assert "n*** len=12" in blob  # masked invalid email evidence


def test_mask_and_evidence_helpers():
    assert si.mask_email("jane.doe@example.com") == "j***@e***.com"  # DPA 8.4 format
    assert "@" not in si.mask_email("nope")
    assert "e***.com" in si.safe_text_evidence("mail jane.doe@example.com now")  # DPA 8.4: domain masked too
    assert "jane.doe" not in si.safe_text_evidence("mail jane.doe@example.com now")
    assert "5550101" not in si.safe_text_evidence("call +353 1 5550101").replace(" ", "")
    assert si.evidence_for("Test Person", {"type": "text", "pii": True}) == "len=11"


def test_formula_rules():
    ctx = si.Ctx(site="ie", report="candidates", as_of=si.date(2026, 11, 7), cutoff_iso="2024-11-07T00:00:00Z",
                 date_formats=["%d/%m/%Y"])
    text = {"type": "text", "max_len": 100}
    assert si.convert("phone", text, "-", ctx) == "-"
    assert si.convert("phone", text, "+353 (1) 555-0100", ctx) == "+353 (1) 555-0100"
    # Flag only: raw text kept for D1 (no "'" prefix on the live board); CSV export neutralises.
    assert si.convert("x", text, "=1+1", ctx) == "=1+1"
    assert si.convert("x", text, "@SUM(A1)", ctx) == "@SUM(A1)"
    assert si.convert("x", text, "-Senior role", ctx) == "-Senior role"
    assert si.convert("x", text, "\t=evil", ctx) == "=evil"
    assert si.convert("x", text, "a\x07b\x00c", ctx) == "abc"
    assert ctx.flags["formula_injection"] == 4
    assert [w["reason"] for w in ctx.warnings].count("formula_injection_flagged") == 4
    with pytest.raises(si.RowReject) as e:
        si.convert("email", {"type": "email"}, "=x@example.com", ctx)
    assert e.value.reason == "formula_injection"
    for bad in ("../a.pdf", "/etc/passwd", "C:\\cv.pdf", "https://x.example.com/a.pdf", "%2e%2e%2fa"):
        with pytest.raises(si.RowReject):
            si.convert("cv", {"type": "filename"}, bad, ctx)
    assert si.convert("cv", {"type": "filename"}, "my_cv.pdf", ctx) == "my_cv.pdf"
    with pytest.raises(si.RowReject) as e:
        si.convert("t", {"type": "text", "max_len": 5}, "toolongvalue", ctx)
    assert e.value.reason == "too_long"
    assert si.convert("t", {"type": "text", "max_len": 5, "on_too_long": "truncate"}, "toolongvalue", ctx) == "toolo"


def test_header_aliases_insensitive():
    rep = si.load_mapping(si.DEFAULT_MAPPING)["reports"]["candidates"]
    mapped, _, unmapped, _ = si.map_headers("candidates", rep, ["  candidatepk ", "E-MAIL", "last_logged_in", "Shoe Size"])
    assert mapped == {"strategies_id": 0, "email": 1, "last_login": 2}
    assert unmapped == ["Shoe Size"]


def test_jobs_status_and_retention(capsys):
    code, d, _ = run(capsys, *base("jobs", FIX / "jobs.csv"))
    assert code == 0
    f = d["files"][0]
    # 2026-11-22 (zero data loss): no retention cut for jobs; the old advert is imported, closed
    assert f["excluded"] == {} and d["retention_applied"] is False
    # 2026-11-28 rescue: 7006's too-short description is rebuilt from its fields (flagged), never refused
    assert d["reject_reasons"] == {} and d["flags"]["rescued_description_short"] == 1
    assert d["totals"]["live_jobs"] == 5  # 7002 closed on 01/09/2026; 7006 now imported


def test_profiles_merge_and_unknown(capsys):
    code, d, _ = run(capsys, *base("profiles", FIX / "profiles.csv"), "--candidates-csv", FIX / "candidates_batch1.csv")
    assert code == 0 and d["reject_reasons"] == {"unknown_candidate": 1}
    assert d["reference_inputs"]["candidates"]["kept"] > 0


def test_profiles_without_email_source_is_usage_error(capsys):
    code, d, _ = run(capsys, *base("profiles", FIX / "profiles.csv"))
    assert code == 2 and "candidates-csv" in d["error"]


def test_applications_orphan_and_dedupe(capsys):
    code, d, _ = run(capsys, *base("applications", FIX / "applications.csv"), "--jobs-csv", FIX / "jobs.csv")
    # 2026-11-28 rescue: the orphan (7999, job not in the export) is kept under a closed placeholder job
    assert code == 0 and d["reject_reasons"] == {} and d["flags"]["rescued_stub_job"] == 1
    # 2026-11-22 zero data loss: the two 7001 applications of one person on different days are both kept
    assert d["totals"]["duplicates_collapsed"] == 0 and d["totals"]["records_out"] == 8
    assert "source_rows_held" not in d  # dry run: nothing emitted


def test_applications_without_jobs_warns_dry_and_refuses_sql(capsys, tmp_path):
    code, d, _ = run(capsys, *base("applications", FIX / "applications.csv"))
    assert code == 0 and any(w["reason"] == "orphan_check_skipped" for w in d["warnings"])
    code, d, _ = run(capsys, *base("applications", FIX / "applications.csv"), "--emit-sql", tmp_path / "a.sql")
    assert code == 2 and not (tmp_path / "a.sql").exists()


def test_known_job_ids_file(capsys, tmp_path):
    ids = tmp_path / "ids.txt"
    ids.write_text("# job ids\n7001\n7002\n", encoding="utf-8")
    code, d, _ = run(capsys, *base("applications", FIX / "applications.csv"), "--known-job-ids", ids,
                     "--max-reject-rate", "0.9")
    assert code == 0 and d["reject_reasons"] == {} and d["flags"]["rescued_stub_job"] == 4


# --------------------------------------------------------------------------- gates

def test_missing_required_header_exit_2(capsys):
    code, d, _ = run(capsys, *base("candidates", FIX / "candidates_no_email.csv"))
    assert code == 2 and "email" in d["error"] and "alias" in d["error"]


@pytest.mark.parametrize("months", ["5", "85", "-1"])
def test_retention_bounds(capsys, months):
    code, d, _ = run(capsys, *base("candidates", FIX / "candidates_batch1.csv"), "--retention-months", months)
    assert code == 2


@pytest.mark.parametrize("months", ["6", "84", "0"])  # 0 = no cut (Keith's "full history" option)
def test_retention_bounds_ok(capsys, months):
    code, _, _ = run(capsys, *base("candidates", FIX / "candidates_batch1.csv"), "--retention-months", months)
    assert code == 0


def test_low_yield_gate(capsys, tmp_path):
    p = write_csv(tmp_path / "old.csv", ["CandidatePK", "email", "LastLoggedIn"],
                  [[str(i), f"old{i}@example.com", "01/01/2019"] for i in range(30)])
    code, d, _ = run(capsys, *base("candidates", p), "--emit-sql", tmp_path / "o.sql", "--candidate-config", CFG)
    assert code == 3 and d["status"] == "gate_failed" and not (tmp_path / "o.sql").exists()
    g = d["gates"]["failures"][0]
    assert g["gate"] == "min_yield" and g["excluded"] == {"outside_retention": 30}
    code, d, _ = run(capsys, *base("candidates", p), "--allow-low-yield")
    assert code == 0


def test_reject_ceiling_gate(capsys, tmp_path):
    rows = [[str(i), f"ok{i}@example.com" if i % 2 else "broken-address", "01/10/2026"] for i in range(20)]
    p = write_csv(tmp_path / "bad.csv", ["CandidatePK", "email", "LastLoggedIn"], rows)
    code, d, out = run(capsys, *base("candidates", p))
    assert code == 3
    g = [x for x in d["gates"]["failures"] if x["gate"] == "max_reject_rate"][0]
    assert g["value"] == 0.5 and g["evidence"] and "invalid_email" in g["evidence"][0]
    assert "broken-address" not in out
    code, _, _ = run(capsys, *base("candidates", p), "--max-reject-rate", "0.6")
    assert code == 0


def test_bad_ratio_flag_is_usage_error(capsys):
    with pytest.raises(SystemExit) as e:
        si.main([str(a) for a in base("candidates", FIX / "candidates_batch1.csv")] + ["--min-yield", "1.5"])
    assert e.value.code == 2


def test_zero_rows_is_noop(capsys, tmp_path):
    code, d, _ = run(capsys, *base("candidates", FIX / "candidates_header_only.csv"), "--emit-sql", tmp_path / "z.sql",
                     "--candidate-config", CFG)
    assert code == 0 and d["status"] == "noop" and not (tmp_path / "z.sql").exists()


def test_done_sha256_skips_file(capsys, tmp_path):
    sha = si.read_csv(FIX / "recruiters.csv")["sha256"]
    done = tmp_path / "done.txt"
    done.write_text(sha + "\n", encoding="utf-8")
    code, d, _ = run(capsys, *base("recruiters", FIX / "recruiters.csv"), "--done-sha256", done)
    assert code == 0 and d["status"] == "noop" and d["files"][0]["skipped"] == "already_imported"


# --------------------------------------------------------------------------- path safety

def test_paths(capsys, tmp_path):
    good = FIX / "recruiters.csv"
    tmpdir = REPO / ".tmp"
    tmpdir.mkdir(exist_ok=True)
    in_repo_csv = tmpdir / f"strat_test_{uuid.uuid4().hex}.csv"
    in_repo_csv.write_bytes(good.read_bytes())
    link_in = tmp_path / "link.csv"
    link_out = tmp_path / "link.sql"
    try:
        link_in.symlink_to(in_repo_csv)
        link_out.symlink_to(tmpdir / "escape.sql")
    except OSError:  # Windows without symlink privilege: the resolve() rule is still covered on Linux CI
        in_repo_csv.unlink()
        pytest.skip("symlinks not permitted on this host")
    try:
        assert run(capsys, *base("recruiters", in_repo_csv))[0] == 2          # CSV in repo, not fixtures
        assert run(capsys, *base("recruiters", link_in))[0] == 2              # symlink into repo
        assert run(capsys, *base("recruiters", good), "--emit-sql", tmpdir / "x.sql")[0] == 2   # SQL in .tmp
        assert run(capsys, *base("recruiters", good), "--emit-sql", link_out)[0] == 2           # symlink escape
        assert run(capsys, *base("recruiters", good), "--report-out", REPO / "strat_report.json")[0] == 2
        assert run(capsys, *base("recruiters", good), "--emit-sql", tmp_path / "nodir" / "x.sql")[0] == 2
        rep = tmpdir / f"strat_report_{uuid.uuid4().hex}.json"
        assert run(capsys, *base("recruiters", good), "--report-out", rep)[0] == 0              # report in .tmp ok
        assert rep.exists()
        rep.unlink()
    finally:
        in_repo_csv.unlink()
    assert not (tmpdir / "x.sql").exists() and not (tmpdir / "escape.sql").exists()
    assert not (REPO / "strat_report.json").exists()


# --------------------------------------------------------------------------- SQL emission + idempotency

def emit_all(capsys, tmp_path) -> list[Path]:
    plan = [
        ("recruiters", [FIX / "recruiters.csv"], []),
        ("jobs", [FIX / "jobs.csv"], ["--include-closed"]),
        ("candidates", [FIX / "candidates_batch1.csv", FIX / "candidates_batch2_cp1252.csv"], ["--candidate-config", CFG]),
        ("profiles", [FIX / "profiles.csv"], ["--candidates-csv", FIX / "candidates_batch1.csv", "--candidate-config", CFG]),
        ("applications", [FIX / "applications.csv"], ["--jobs-csv", FIX / "jobs.csv", "--candidates-csv",
                                                      FIX / "candidates_batch1.csv", "--candidate-config", CFG]),
    ]
    files = []
    for report, csvs, extra in plan:
        out = tmp_path / f"{report}.sql"
        code, d, _ = run(capsys, *base(report, *csvs), *extra, "--emit-sql", out)
        assert code == 0 and d["sql_written"], (report, d.get("error"), d.get("gates"))
        files.append(out)
    return files


def test_emitted_sql_idempotent(capsys, tmp_path):
    files = emit_all(capsys, tmp_path)
    con = fresh_db()
    for f in files:
        con.executescript(f.read_text(encoding="utf-8"))
    first = counts(con)
    # Only consented candidates (Marketing/Consent 1, no explicit 0) reach D1: 1001, 1010, 1021 of 23. Jobs and
    # applications are ALL imported (operator ruling 2026-11-22, zero data loss; rescue rules 2026-11-28): 7 jobs
    # (7006's short description rebuilt) + 1 closed placeholder job (7999, not in the jobs export) and 8 applications.
    assert first == {"employers": 4, "jobs": 8, "candidates": 3, "applications": 8, "import_batches": 6}
    held = dict(con.execute("SELECT source_id, disposition FROM strategies_source_rows WHERE disposition <> 'imported'").fetchall())
    assert held == {}
    assert con.execute("SELECT status, created_by FROM jobs WHERE source_id='7999'").fetchone() == ("closed", "import:stub")
    for f in files:
        con.executescript(f.read_text(encoding="utf-8"))
    assert counts(con) == first
    # values
    assert con.execute("SELECT first_name FROM candidates WHERE source_id='1021'").fetchone()[0] == "Zoë"  # cp1252 batch
    row = con.execute("SELECT headline FROM candidates WHERE source_id='1001'").fetchone()
    assert row == ("Senior solar engineer",)  # profile merged into the registration row
    assert con.execute("SELECT last_name FROM candidates WHERE source_id='1010'").fetchone()[0] == "O'Candidate Ten"
    gone = con.execute("SELECT COUNT(*) FROM candidates WHERE source_id IN ('1002','1004','1022')").fetchone()[0]
    assert gone == 0  # Marketing No / formula row without consent / Marketing 0: never imported
    status = dict(con.execute("SELECT source_id, status FROM jobs").fetchall())
    assert status["7001"] == "live" and status["7002"] == "closed"
    emp = dict(con.execute("SELECT source_id, employer_id FROM jobs").fetchall())
    assert emp["7001"] == "ie:strat:501" and emp["7007"] is None   # unknown employer -> NULL, FK safe
    modes = {r[0]: r[1:] for r in con.execute("SELECT source_id, apply_mode, apply_email, apply_url FROM jobs")}
    assert modes["7001"] == ("email", "jobs@example.com", None)            # Email set, AppLink empty
    assert modes["7002"] == ("link", None, "https://apply.example.com/7002")  # AppLink https wins
    app = con.execute("SELECT source_id, candidate_id, delivery_status, dedupe_key FROM applications "
                      "WHERE job_id='ie:strat:7001' AND applicant_email='test.candidate.one@example.com' ORDER BY submitted_at").fetchone()
    assert app[0] is None and app[1] == "ie:strat:1001" and app[2] == "imported"  # the export has no application id
    assert app[3] == si.hashlib.sha256(b"ie|ie:strat:7001|test.candidate.one@example.com").hexdigest()


def test_same_file_twice_is_skipped(capsys, tmp_path):
    out = tmp_path / "r.sql"
    code, d, _ = run(capsys, *base("recruiters", FIX / "recruiters.csv", FIX / "recruiters.csv"), "--emit-sql", out)
    assert code == 0 and d["files"][1]["skipped"] == "duplicate_file_in_this_run"
    sql = out.read_text(encoding="utf-8")
    assert sql.count("INSERT OR IGNORE INTO import_batches") == 1
    con = fresh_db()
    con.executescript(sql)
    con.executescript(sql)
    assert counts(con)["import_batches"] == 1 and counts(con)["employers"] == 4


def test_sql_literal_escaping():
    assert si.sql_lit("O'Brien") == "'O''Brien'"
    assert si.sql_lit(None) == "NULL" and si.sql_lit(3) == "3"
    assert si.sql_lit("a'); DROP TABLE jobs; --") == "'a''); DROP TABLE jobs; --'"
    with pytest.raises(ValueError):
        si.sql_lit("a\x00b")
    con = fresh_db()
    hostile = "x'); DROP TABLE jobs; -- ?1 ?2"
    tpl = si.load_upserts(si.DEFAULT_UPSERTS)
    stmt = si.render(tpl["employers"], ["ie:strat:1", "ie", "strategies", "1", hostile, "x", None, None, None, None,
                                        None, None, "2026-11-07T00:00:00Z"])
    con.executescript(stmt)
    assert con.execute("SELECT name FROM employers").fetchone()[0] == hostile
    assert counts(con)["jobs"] == 0


def test_upsert_shapes_match_contract():
    tpl = si.load_upserts(si.DEFAULT_UPSERTS)
    assert "ON CONFLICT (dedupe_key) DO NOTHING" in tpl["applications"]
    assert "WHERE jobs.source = 'strategies'" in tpl["jobs"]
    assert "ON CONFLICT (site, email_norm)" in tpl["candidates"]


def test_cli_subprocess_and_no_network_imports():
    r = subprocess.run([sys.executable, str(SCRIPT), "--site", "ie", "--report", "recruiters", "--csv",
                        str(FIX / "recruiters.csv"), "--as-of", AS_OF], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60)
    assert r.returncode == 0 and json.loads(r.stdout)["status"] == "ok"
    src = SCRIPT.read_text(encoding="utf-8")
    for banned in (
        "import requests",
        "urllib.request",
        "http.client",
        "socket",
        "except:",
        "except Exception",
    ):
        assert banned not in src, banned


# --------------------------------------------------------------------------- --sniff and header tolerance (2026-11-20)

JOBS_HEADER = [
    "JobPK",
    "JobTitle",
    "sVicinityDesc",
    "JobDescription",
    "Email",
    "AppLink",
    "ExpiryDate",
]
PII_ROW = [
    "8001",
    "Test Role Seán",
    "Cork",
    "A synthetic description long enough for the validator.",
    "secret.person@example.com",
    "",
    "30/12/2026",
]


def sniff(capsys, report, path):
    return run(capsys, "--report", report, "--sniff", path)


def test_sniff_reports_mapped_missing_unknown_and_never_values(capsys, tmp_path):
    p = tmp_path / "c.csv"
    write_csv(
        p,
        ["CandidatePK", "FirstName", "Shoe Size", "LastLoggedIn"],
        [["1001", "Aoibheann", "42", "01/10/2026"]],
    )
    code, d, out = sniff(capsys, "candidates", p)
    assert code == 2 and d["status"] == "missing_required" and d["mode"] == "sniff"
    assert [m["field"] for m in d["missing_required"]] == ["email"] and d[
        "missing_required"
    ][0]["aliases"]
    assert d["unknown_headers"] == ["Shoe Size"]
    assert {
        "header": "CandidatePK",
        "verdict": "mapped",
        "field": "strategies_id",
    } in d["headers"]
    assert {"header": "Shoe Size", "verdict": "unmapped"} in d["headers"]
    assert d["first_row"] == {"cells": 4, "width_matches": True}
    for v in ("Aoibheann", "1001", "01/10/2026"):
        assert v not in out


def test_sniff_ok_exit_0_and_header_variants(capsys, tmp_path):
    p = tmp_path / "j.csv"
    write_csv(
        p,
        [
            "  JOB_PK ",
            "job-title",
            "S VICINITY DESC:",
            "Job  Description",
            "app.link",
            "expiry_date",
        ],
        [PII_ROW[:4] + ["", "30/12/2026"]],
    )
    code, d, out = sniff(capsys, "jobs", p)
    assert code == 0 and d["status"] == "ok" and d["missing_required"] == []
    assert (
        d["mapped"]["strategies_id"] == "JOB_PK"
        and d["mapped"]["apply_url"] == "app.link"
    )
    assert d["mapped"]["closing"] == "expiry_date" and d["unknown_headers"] == []
    assert "Seán" not in out and "synthetic" not in out


def test_sniff_bom_semicolon_cp1252(capsys, tmp_path):
    bom = tmp_path / "bom.csv"
    bom.write_bytes(
        b"\xef\xbb\xbf"
        + (",".join(JOBS_HEADER) + "\r\n" + ",".join(PII_ROW) + "\r\n").encode("utf-8")
    )
    code, d, out = sniff(capsys, "jobs", bom)
    assert (
        code == 0
        and d["bom"] is True
        and d["encoding"] == "utf-8"
        and d["mapped"]["strategies_id"] == "JobPK"
    )
    assert "secret.person" not in out
    semi = tmp_path / "semi.csv"  # leading blank line before the header
    semi.write_bytes(
        ("\r\n" + ";".join(JOBS_HEADER) + "\r\n" + ";".join(PII_ROW) + "\r\n").encode(
            "utf-8"
        )
    )
    code, d, out = sniff(capsys, "jobs", semi)
    assert (
        code == 0 and d["delimiter"] == ";" and d["first_row"]["width_matches"] is True
    )
    cp = tmp_path / "cp.csv"
    cp.write_bytes(
        (";".join(JOBS_HEADER) + "\r\n" + ";".join(PII_ROW) + "\r\n").encode("cp1252")
    )
    code, d, out = sniff(capsys, "jobs", cp)
    assert (
        code == 0
        and d["encoding"] == "cp1252"
        and d["bom"] is False
        and d["delimiter"] == ";"
    )
    assert "secret.person" not in out and "Seán" not in out


def test_sniff_width_mismatch_and_headerless_file_is_masked(capsys, tmp_path):
    p = tmp_path / "noheader.csv"
    write_csv(
        p,
        ["1001", "someone.real@example.com", "0871234567"],
        [["1002", "other@example.com", "0879999999"]],
    )
    code, d, out = sniff(capsys, "candidates", p)
    assert code == 2
    assert (
        "someone.real" not in out
        and "0871234567" not in out
        and "other@example.com" not in out
    )
    m = tmp_path / "mixed.csv"
    m.write_text(
        "CandidatePK;email;LastLoggedIn\n1001,a@example.com,01/10/2026\n",
        encoding="utf-8",
    )
    code, d, out = sniff(capsys, "candidates", m)
    assert code == 0 and d["first_row"] == {"cells": 1, "width_matches": False}
    assert "a@example.com" not in out


def test_sniff_reads_only_first_rows_and_refuses_misuse(capsys, tmp_path):
    p = tmp_path / "big.csv"
    with p.open("w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(JOBS_HEADER) + "\n" + ",".join(PII_ROW) + "\n")
        fh.write(
            '\x00garbage,"unterminated\n' * 10
        )  # never parsed: only header + first data row are read
    code, d, _ = sniff(capsys, "jobs", p)
    assert code == 0
    code, d, _ = run(capsys, "--report", "jobs", "--sniff", p, "--csv", p)
    assert code == 2 and "--sniff" in d["error"]
    code, d, _ = run(capsys, "--report", "jobs", "--sniff", REPO / "CLAUDE.md")
    assert code == 2 and "outside the git repo" in d["error"]
    code, d, _ = run(capsys, "--report", "jobs", "--csv", FIX / "jobs.csv")
    assert code == 2 and "--site" in d["error"]


def test_decode_truncated_multibyte_tail_is_not_cp1252():
    raw = "Intitulé".encode("utf-8")
    text, enc, _ = si.decode_bytes(raw[:-1], "x", truncated=True)
    assert enc == "utf-8" and text == "Intitul"
    assert (
        si.decode_bytes(raw[:-1], "x")[1] == "cp1252"
    )  # a whole file ending mid-character is not UTF-8


def test_missing_required_message_masks_values(capsys, tmp_path):
    p = tmp_path / "noheader.csv"
    write_csv(p, ["1001", "someone.real@example.com"], [["1002", "x@example.com"]])
    code, d, out = run(capsys, *base("candidates", p))
    assert code == 2 and "--sniff" in d["error"] and "someone.real" not in out


def test_jobs_apply_mode_import(capsys, tmp_path):
    p = tmp_path / "jobs.csv"
    desc = "A synthetic description long enough for the validator to keep."
    rows = [
        [
            "9001",
            "Link Role",
            "Cork",
            desc,
            "",
            "https://ats.example.com/9001",
            "30/12/2026",
        ],
        [
            "9002",
            "Both Role",
            "Cork",
            desc,
            "HR@Example.com",
            "https://ats.example.com/9002",
            "30/12/2026",
        ],
        [
            "9003",
            "Http Role",
            "Cork",
            desc,
            "",
            "http://ats.example.com/9003",
            "30/12/2026",
        ],
        ["9004", "Script Role", "Cork", desc, "", "javascript:alert(1)", "30/12/2026"],
        ["9005", "Email Role", "Cork", desc, "Jobs@Client.ie", "", "30/12/2026"],
        ["9006", "Default Role", "Cork", desc, "", "", "30/12/2026"],
        ["9007", "Data Role", "Cork", desc, "", "data:text/html,x", "30/12/2026"],
    ]
    write_csv(p, JOBS_HEADER, rows)
    out = tmp_path / "jobs.sql"
    code, d, _ = run(capsys, *base("jobs", p), "--emit-sql", out)
    assert code == 0 and d["sql_written"], d.get("error")
    reasons = [w["reason"] for w in d["warnings"]]
    assert (
        reasons.count("invalid_url_dropped") == 3
        and "apply_email_dropped_link_mode" in reasons
    )
    con = fresh_db()
    con.executescript(out.read_text(encoding="utf-8"))
    con.executescript(out.read_text(encoding="utf-8"))
    got = {
        r[0]: r[1:]
        for r in con.execute(
            "SELECT source_id, apply_mode, apply_email, apply_url FROM jobs"
        )
    }
    assert got == {
        "9001": ("link", None, "https://ats.example.com/9001"),
        "9002": ("link", None, "https://ats.example.com/9002"),
        "9003": ("email", None, None),
        "9004": ("email", None, None),
        "9005": ("email", "jobs@client.ie", None),
        "9006": ("email", None, None),
        "9007": ("email", None, None),
    }
# --------------------------------------------------------------------------- sterling: UK roles on the IE board (2026-11-20)

STERLING_HEADER = [
    "JobPK",
    "ClientFK",
    "CompanyName",
    "JobTitle",
    "sVicinityDesc",
    "sRegionDesc",
    "SalaryMin",
    "SalaryMax",
    "SalaryDesc",
    "JobDescription",
    "AppLink",
    "LiveDate",
    "ExpiryDate",
]
DESC = (
    "A synthetic description for the sterling rule test, long enough for the importer's length gate to pass. "
    * 2
)


def _row(pk, company, title, town, region, lo, hi, desc=""):
    return [
        pk,
        "501",
        company,
        title,
        town,
        region,
        lo,
        hi,
        desc,
        DESC,
        f"https://apply.example.com/{pk}",
        "01/11/2026",
        "30/12/2026",
    ]


def _jobs(d):
    return {r["source_id"]: r for r in d["_records"]}


def run_records(capsys, monkeypatch, *argv):
    """The importer's run() with its records kept (the summary never carries them)."""
    seen = {}
    real = si.apply_sterling_rule

    def spy(records, twins):
        seen["records"] = records
        return real(records, twins)

    monkeypatch.setattr(si, "apply_sterling_rule", spy)
    code, d, _ = run(capsys, *argv)
    d["_records"] = seen.get("records", [])
    return code, d


def test_uk_roles_on_the_ie_board_keep_sterling(capsys, monkeypatch, tmp_path):
    ie = write_csv(
        tmp_path / "ie_jobs.csv",
        STERLING_HEADER,
        [
            _row(
                "9001",
                "Acme Engineering",
                "Associate Civil Engineer",
                "London",
                "England",
                "55000",
                "60000",
                "£55k - £60k",
            ),
            _row(
                "9002",
                "Mattinson Partnership",
                "Senior Ecologist",
                "Manchester",
                "England",
                "45000",
                "50000",
            ),
            _row(
                "9003",
                "Leeds Water",
                "Water Analyst",
                "Leeds",
                "England",
                "30000",
                "35000",
            ),
            _row(
                "9004",
                "Dublin Solar",
                "Solar Engineer",
                "Dublin",
                "Leinster",
                "40000",
                "50000",
                "€40k - €50k",
            ),
        ],
    )
    uk = write_csv(
        tmp_path / "uk_jobs.csv",
        STERLING_HEADER,
        [
            _row(
                "8002",
                "Mattinson Partnership",
                "Senior Ecologist",
                "Manchester",
                "England",
                "45000",
                "50000",
                "£45,000 - £50,000",
            ),
            _row(
                "8099",
                "Leeds Water",
                "Water Analyst",
                "Leeds",
                "England",
                "31000",
                "36000",
                "£31k - £36k",
            ),  # other figures: no twin
        ],
    )
    code, d = run_records(capsys, monkeypatch, *base("jobs", ie), "--uk-jobs-csv", uk)
    assert code == 0, d.get("gates")
    j = _jobs(d)
    assert j["9001"]["currency"] == "GBP"  # the advert's own £ text
    assert (
        j["9002"]["currency"] == "GBP" and j["9002"]["sal_text"] == "£45,000 - £50,000"
    )  # the greenjobs.co.uk twin
    assert j["9003"]["currency"] == "EUR"  # no matching twin: never invent sterling
    assert j["9004"]["currency"] == "EUR"  # an Irish role
    assert d["sterling"] == {
        "uk_roles": 3,
        "kept_gbp": 1,
        "restored_gbp": 1,
        "eur_unverified": 1,
    }
    assert d["reference_inputs"]["uk_jobs"]["kept"] == 2


def test_sterling_rule_matches_build_site_twin_correction():
    bs = si._bs()
    twins = si.sterling_twin_index(
        [
            {
                "source_id": "8",
                "title": "Ecologist",
                "_employer": "Acme",
                "currency": "GBP",
                "sal_min": 40000,
                "sal_max": 45000,
                "sal_text": "£40k",
                "posted_at": "2026-11-01T00:00:00Z",
            }
        ]
    )
    job = {
        "source_id": "9",
        "title": "Ecologist",
        "_employer": "Acme",
        "currency": "EUR",
        "sal_min": 40000,
        "sal_max": 45000,
    }
    assert bs.sterling_correction(si._as_raw(job), "uk", twins)["currency"] == "GBP"
    assert si.text_currency("£40k") == "GBP" and si.text_currency("€40k") == "EUR"
    assert si.text_currency("£40k (≈ €46k)") is None and si.text_currency("") is None


def test_uk_jobs_csv_is_only_for_the_ie_jobs_report(capsys, tmp_path):
    uk = write_csv(tmp_path / "uk_jobs.csv", STERLING_HEADER, [])
    code = si.main(
        [
            "--site",
            "uk",
            "--report",
            "jobs",
            "--as-of",
            AS_OF,
            "--csv",
            str(FIX / "jobs.csv"),
            "--uk-jobs-csv",
            str(uk),
        ]
    )
    assert code == 2
    capsys.readouterr()


def test_one_strategies_import_module_per_process():
    """audit 2026-12-01 L2: the test module must not re-execute strategies_import under its own name; accounts_import,
    reconcile_* and this file must share one module, or UsageError identity breaks in a combined run."""
    import accounts_import as ai
    import reconcile_accounts as ra

    assert sys.modules["strategies_import"] is si is ai.si is ra.si


# --------------------------------------------------------------------------- S1 2026-12-03: JobStatus drives live

STATUS_HEADER = ["JobPK", "JobTitle", "sVicinityDesc", "JobDescription", "Email", "ExpiryDate", "JobStatus"]


def _status_jobs(capsys, monkeypatch, tmp_path, rows):
    """rows: (pk, closing, job_status or None for a blank cell). Imported as of today, so 'now' is the instant."""
    today = si.datetime.now(si.timezone.utc).date().isoformat()
    p = write_csv(tmp_path / "status_jobs.csv", STATUS_HEADER,
                  [[pk, f"Status Test Role {pk}", "Cork", DESC, "jobs@example.com", closing, st or ""]
                   for pk, closing, st in rows])
    code, d = run_records(capsys, monkeypatch, "--site", "ie", "--report", "jobs", "--as-of", today, "--csv", p)
    assert code == 0 and d["reject_reasons"] == {}, d
    return {pk: r["status"] for pk, r in _jobs(d).items()}


def test_job_status_live_requires_source_live_and_future_closing(capsys, monkeypatch, tmp_path):
    now = si.datetime.now(si.timezone.utc)
    future = (now + si.timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    past = (now - si.timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    earlier_today = now.strftime("%Y-%m-%d") + " 00:00:00"   # passed at import time (a date-only cut kept it live)
    st = _status_jobs(capsys, monkeypatch, tmp_path, [
        ("9101", future, "LIVE"),
        ("9102", future, " live "),          # case-insensitive, stripped
        ("9103", future, "DELETED"),         # 66 IE went live this way
        ("9104", past, "EXPIRED"),
        ("9105", future, "EXPIRED"),         # Strategies expired it early: still closed
        ("9106", earlier_today, "LIVE"),
        ("9107", future, None),              # missing JobStatus: closed (fail closed)
        ("9108", past, "LIVE"),
    ])
    assert st == {"9101": "live", "9102": "live", "9103": "closed", "9104": "closed", "9105": "closed",
                  "9106": "closed", "9107": "closed", "9108": "closed"}


def test_job_status_reimport_converges(capsys, monkeypatch, tmp_path):
    future = (si.datetime.now(si.timezone.utc) + si.timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    rows = [("9201", future, "LIVE"), ("9202", future, "DELETED")]
    first = _status_jobs(capsys, monkeypatch, tmp_path, rows)
    assert first == _status_jobs(capsys, monkeypatch, tmp_path, rows) == {"9201": "live", "9202": "closed"}


def test_import_instant():
    today = si.datetime.now(si.timezone.utc).date()
    assert si.import_instant(si.date(2026, 11, 7)) == "2026-11-07T00:00:00Z"
    before = si.datetime.now(si.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    inst = si.import_instant(today)  # today's import compares against now, not midnight
    assert before <= inst <= si.datetime.now(si.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
