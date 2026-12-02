"""Turn a `wrangler d1 export` SQL dump into an on-disk SQLite file for the reconcilers' --d1-sqlite.

description: reconcile_accounts.py / reconcile_jobs.py with --d1-dump load the whole dump into an in-memory SQLite
  (the full production dump is killed for memory on a 15 GB cloud container, T-1 2 Dec 2026). This streams the dump
  line by line (newline="" so CRLF inside values survives, as wrangler reads it), executes complete statements in
  batches inside one transaction, and writes DST. Both files must be inside this run's $GJ_RUN_DIR (member data,
  DPA 8.2). Re-running overwrites DST (idempotent). Local only; no network; spend 0.00.
inputs: SRC (the .sql dump), DST (the .sqlite to write), [--batch N statements per executescript, default 2000]
outputs: DST; stdout one line: statements and seconds (counts only). Exit 0 ok, 2 usage/refusal, 1 SQL error.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("Switch-day helpers").
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dpa_guard  # noqa: E402


def convert(src: Path, dst: Path, batch: int = 2000) -> int:
    if dst.exists():
        dst.unlink()
    c = sqlite3.connect(dst)
    c.execute("PRAGMA journal_mode=OFF")
    c.execute("PRAGMA synchronous=OFF")
    c.execute("PRAGMA foreign_keys=OFF")
    n, stmt, buf = 0, [], []
    with open(src, encoding="utf-8", newline="") as f:
        for line in f:
            stmt.append(line)
            if line.rstrip().endswith(";"):
                s = "".join(stmt)
                if sqlite3.complete_statement(s):
                    up = s.lstrip().upper()
                    if not (
                        up.startswith("BEGIN")
                        or up.startswith("COMMIT")
                        or up.startswith("PRAGMA")
                    ):
                        buf.append(s)
                        n += 1
                    stmt = []
                    if len(buf) >= batch:
                        c.executescript("BEGIN;" + "".join(buf) + "COMMIT;")
                        buf = []
    if "".join(stmt).strip():
        buf.append("".join(stmt))
        n += 1
    if buf:
        c.executescript("BEGIN;" + "".join(buf) + "COMMIT;")
    c.close()
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--batch", type=int, default=2000)
    a = ap.parse_args(argv)
    src, dst = Path(a.src), Path(a.dst)
    try:
        dpa_guard.require_run_path(src)
        dpa_guard.require_run_path(dst)
    except Exception as e:  # refusal: member data outside the run folder
        print(f"refusing: {dpa_guard.scrub(str(e))}", file=sys.stderr)
        return 2
    if not src.is_file() or a.batch < 1:
        print("usage: SRC must be a file and --batch >= 1", file=sys.stderr)
        return 2
    t = time.time()
    try:
        n = convert(src, dst, a.batch)
    except sqlite3.Error as e:
        print(f"sql error: {type(e).__name__}", file=sys.stderr)
        return 1
    print(f"d1 snapshot: {n} statements in {time.time() - t:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
