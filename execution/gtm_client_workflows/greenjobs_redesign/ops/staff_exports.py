"""Read-only CSV lists for staff from a D1 export (continuity layer staff_console.fallbacks[1]).

description: When the staff console cannot be reached, writes the two lists staff need from the SQLite file that
  ops/d1_dump_to_sqlite.py makes of the daily export: every live job, and the applications of the last --days days with
  their delivery status (so an application that never reached the employer can be forwarded by hand). The files hold
  member data: input and output must be inside this run's $GJ_RUN_DIR (DPA 8.2) and are written owner-only. Cells that a
  spreadsheet would run as a formula are prefixed with an apostrophe. Local, read-only, no network; spend 0.00.
  Re-running overwrites the two files (idempotent).
inputs: --sqlite PATH --out DIR [--days 30] [--at ISO, default now]
outputs: DIR/jobs_live.csv, DIR/applications.csv; stdout counts only. Exit 0 ok, 2 refusal/usage, 1 SQL error.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import dpa_guard  # noqa: E402

# "Live" as on the boards (release.live_jobs_sql): a closing time earlier today is already closed.
JOBS_SQL = """SELECT j.site, j.id AS job_id, j.title, e.name AS employer, j.location, j.posted_at, j.closing_at,
  j.apply_mode, j.apply_email, j.apply_url
FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id
WHERE j.status = 'live' AND (j.closing_at IS NULL OR CASE WHEN length(j.closing_at) <= 10
  THEN j.closing_at >= substr(:at, 1, 10) ELSE j.closing_at > :at END)
ORDER BY j.site, j.id"""
APPS_SQL = """SELECT a.site, a.submitted_at, a.delivery_status, a.routed_to, j.title AS job, e.name AS employer,
  a.applicant_name, a.applicant_email, a.phone, a.cover_note, a.cv_key, a.id AS application_id
FROM applications a LEFT JOIN jobs j ON j.id = a.job_id LEFT JOIN employers e ON e.id = j.employer_id
WHERE a.source = 'apply' AND substr(a.submitted_at, 1, 10) >= :since
ORDER BY a.submitted_at DESC, a.id"""


def cell(v: object) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r") else s


def write_csv(c: sqlite3.Connection, sql: str, params: dict[str, str], path: Path) -> int:
    cur = c.execute(sql, params)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as f:  # BOM: Excel reads names as UTF-8
        w = csv.writer(f)
        w.writerow([d[0] for d in cur.description])
        n = 0
        for row in cur:
            w.writerow([cell(v) for v in row])
            n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sqlite", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--at", default=None)
    a = ap.parse_args(argv)
    try:
        src, out = dpa_guard.require_run_path(a.sqlite), dpa_guard.require_run_path(a.out)
        at = datetime.fromisoformat((a.at or datetime.now(timezone.utc).isoformat()).replace("Z", "+00:00"))
        if a.days < 1 or not src.is_file():
            raise ValueError("--sqlite must be a file and --days >= 1")
    except (dpa_guard.DpaRefusal, ValueError) as e:
        print(f"refusing: {dpa_guard.scrub(str(e))}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"{src.as_uri()}?mode=ro", uri=True)
    try:
        jobs = write_csv(c, JOBS_SQL, {"at": at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, out / "jobs_live.csv")
        since = (at - timedelta(days=a.days)).date().isoformat()
        apps = write_csv(c, APPS_SQL, {"since": since}, out / "applications.csv")
    except sqlite3.Error as e:
        print(f"sql error: {type(e).__name__}", file=sys.stderr)
        return 1
    finally:
        c.close()
    print(f"staff exports: {jobs} live jobs, {apps} applications since {since}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
