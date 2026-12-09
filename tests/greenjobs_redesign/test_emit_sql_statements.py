"""pytest: every SQL file the importer emits replays on D1's import, which refuses an empty statement
('SQL code did not contain a statement'; the 28 Nov remote rehearsal: the placeholder-job insert ended ';;')."""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "ops"))
import d1_dump_order as DO  # noqa: E402

SI = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "strategies_import.py"
FX = REPO / "tests" / "greenjobs_redesign" / "fixtures" / "strategies"


def emit(tmp_path, report, *args):
    out = tmp_path / f"{report}.sql"
    p = subprocess.run([sys.executable, str(SI), "--site", "ie", "--report", report, *args, "--as-of", "2026-11-28",
                        "--emit-sql", str(out)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr
    return out


def empty_statements(path):
    with path.open(encoding="utf-8", newline="") as f:
        return [i for i, st in enumerate(DO.split_statements(f)) if not DO._strip_comments(st).strip().rstrip(";").strip()
                and st.strip().endswith(";")]


def test_applications_with_placeholder_jobs_have_no_empty_statement(tmp_path):
    sql = emit(tmp_path, "applications", "--csv", str(FX / "applications.csv"), "--jobs-csv", str(FX / "jobs.csv"))
    assert "placeholder job" in sql.read_text(encoding="utf-8")  # the stub path is exercised
    assert empty_statements(sql) == []


def test_jobs_sql_has_no_empty_statement(tmp_path):
    assert empty_statements(emit(tmp_path, "jobs", "--csv", str(FX / "jobs.csv"))) == []


def test_accounts_sql_has_no_empty_statement(tmp_path):
    a = FX / "accounts"
    out = tmp_path / "accounts.sql"
    p = subprocess.run([sys.executable, str(SI), "--site", "ie", "--report", "accounts",
                        "--registration-csv", str(a / "ie_registration.csv"), "--profiles-csv", str(a / "ie_profiles.csv"),
                        "--alerts-csv", str(a / "ie_alerts.csv"), "--saved-jobs-csv", str(a / "ie_saved_jobs.csv"),
                        "--recruiters-csv", str(a / "ie_recruiters.csv"), "--skip-cross-site-gate", "--emit-sql", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr
    assert out.stat().st_size > 0 and empty_statements(out) == []
