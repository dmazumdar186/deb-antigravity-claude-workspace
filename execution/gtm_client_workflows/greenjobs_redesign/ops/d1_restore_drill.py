"""GreenJobs quarterly restore drill: restore the latest D1 backup into a scratch database and check row counts.

description: Takes the newest good backup in backup_log.jsonl, downloads it
  from R2 (d1/<date>.sql.gz, gunzipped locally; legacy d1/<date>.sql as is), creates a scratch D1 database named
  greenjobs-drill-<date>, reorders the dump (d1_dump_order: parents before children) and executes it, counts every
  table the backup recorded counts for (the schema's tables when it recorded none) and compares with the
  counts recorded at backup time (restored >= recorded, because the export
  runs just after the counts), then deletes the scratch database. Only a
  database whose name starts with greenjobs-drill- is ever deleted.
  `--sqlite FILE` restores a local dump into an in-memory SQLite instead (an
  offline check of the same dump; used by the tests). Dry-run by default.
inputs: [--live] [--sqlite DUMP.sql|DUMP.sql.gz] [--bucket ...] [--state-dir DIR]
  env (live): CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID
outputs: <state>/restore_drill_log.jsonl {at, mode, key, ok, detail}; exit 0 pass, 1 fail
Schedule: quarterly (first Monday of Jan/Apr/Jul/Oct), graded by metrics.py B2.
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))  # dpa_guard

import common as C  # noqa: E402
import d1_dump_order as DO  # noqa: E402
import dpa_guard  # noqa: E402
import d1_backup as BK  # noqa: E402

IDENT = re.compile(r"[a-z_][a-z0-9_]{0,63}")

SCRATCH_PREFIX = "greenjobs-drill-"


def compare(recorded: dict[str, int], restored: dict[str, int]) -> list[str]:
    problems = [
        f"{t}: restored {restored.get(t)} < recorded {n}"
        for t, n in recorded.items()
        if restored.get(t) is None or restored[t] < n
    ]
    if not recorded:
        problems.append("backup row has no recorded counts")
    return problems


def count_names(recorded: dict[str, int] | None) -> list[str]:
    """Tables to count after a restore: the ones the backup recorded (the live tables that night), else the schema's."""
    return sorted(recorded) if recorded else BK.tables()


def gunzip_file(src: Path, dst: Path) -> None:
    with gzip.open(src, "rb") as fi, dst.open("wb") as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)


def restore_sqlite(dump: Path, names: list[str]) -> dict[str, int]:
    """Replay the dump the way the live drill does: dependency-ordered (d1_dump_order) with foreign keys ON, as D1
    enforces them. Without both, a D1 export (jobs after its child tables) passed offline and failed on D1 (28 Nov).
    A .gz dump (d1_backup since 14 Dec) is decompressed next to itself first and removed after."""
    plain = None
    if dump.suffix == ".gz":
        plain = dump.with_name(dump.name.removesuffix(".gz") + ".restore.sql")
        gunzip_file(dump, plain)
        dump = plain
    ordered = dump.with_name(dump.name + ".ordered.sql")
    try:
        DO.reorder(dump, ordered)
    finally:
        if plain:
            plain.unlink(missing_ok=True)
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys=ON")
    try:
        con.executescript(ordered.read_text(encoding="utf-8"))
    finally:
        ordered.unlink(missing_ok=True)
    bad = [t for t in names if not IDENT.fullmatch(t)]
    if bad:
        raise ValueError(f"unexpected table name(s) {bad[:3]}")
    # identifiers only, from our own schema.sql (validated above); no value is interpolated
    return {
        t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query, python.lang.security.audit.formatted-sql-query.formatted-sql-query
        for t in names
    }


def latest_backup(state: Path) -> dict[str, Any] | None:
    rows = [
        r
        for r in C.read_jsonl(Path(state) / "backup_log.jsonl")
        if r.get("ok") is True and r.get("mode") == "live"
    ]
    return max(rows, key=lambda r: r["at"]) if rows else None


def drill(
    state: Path,
    bucket: str,
    live: bool,
    sqlite_dump: Path | None = None,
    recorded: dict[str, int] | None = None,
    runner: BK.Runner = BK.run_cmd,
) -> dict[str, Any]:
    log = Path(state) / "restore_drill_log.jsonl"
    if sqlite_dump:
        restored = restore_sqlite(sqlite_dump, count_names(recorded))
        problems = compare(recorded or {}, restored)
        row = {
            "at": C.now_iso(),
            "mode": "sqlite",
            "key": str(sqlite_dump.name),
            "ok": not problems,
            "detail": "; ".join(problems) or f"counts {restored}",
        }
        C.append_jsonl(log, row)
        return row
    b = latest_backup(state)
    if not b:
        row = {
            "at": C.now_iso(),
            "mode": "live" if live else "dry_run",
            "key": None,
            "ok": False,
            "detail": "no good backup to restore",
        }
        C.append_jsonl(log, row)
        return row
    names = count_names(b.get("counts"))
    bad = [t for t in names if not IDENT.fullmatch(t)]
    if bad:
        raise ValueError(f"unexpected table name(s) {bad[:3]}")
    scratch = SCRATCH_PREFIX + C.now_iso()[:10].replace("-", "")
    assert scratch.startswith(SCRATCH_PREFIX)
    with dpa_guard.RunDir() as td:  # DPA 8.2: gj_run_ folder, deleted on every exit, logged
        dump = Path(td) / "restore.sql"
        ordered = Path(td) / "restore.ordered.sql"
        gz = str(b["key"]).endswith(".gz")
        fetched = Path(td) / ("restore.sql.gz" if gz else "restore.sql")
        steps = [
            BK.WRANGLER
            + [
                "r2",
                "object",
                "get",
                f"{bucket}/{b['key']}",
                "--file",
                str(fetched),
                "--remote",
            ],
            # python -m gzip -d restore.sql.gz writes restore.sql
            *([[sys.executable, "-m", "gzip", "-d", str(fetched)]] if gz else []),
            BK.WRANGLER + ["d1", "create", scratch],
            # a raw export replays jobs after its child tables ("no such table: main.jobs"): reorder first
            [sys.executable, str(Path(__file__).resolve().parent / "d1_dump_order.py"), "--in", str(dump),
             "--out", str(ordered)],
            BK.WRANGLER
            + ["d1", "execute", scratch, "--remote", "--yes", "--file", str(ordered)],
            BK.WRANGLER
            + [
                "d1",
                "execute",
                scratch,
                "--remote",
                "--json",
                "--command",
                BK.count_sql(names),
            ],
        ]
        cleanup = BK.WRANGLER + ["d1", "delete", scratch, "--skip-confirmation"]
        if not live:
            row = {
                "at": C.now_iso(),
                "mode": "dry_run",
                "key": b["key"],
                "ok": None,
                "detail": " && ".join(" ".join(s) for s in steps + [cleanup]),
            }
            C.append_jsonl(log, row)
            return row
        missing = [] if os.environ.get("CLOUDFLARE_ACCOUNT_ID") else ["CLOUDFLARE_ACCOUNT_ID"]
        try:
            os.environ["CLOUDFLARE_API_TOKEN"] = C.cf_token()  # wrangler children inherit it (no placeholder)
        except C.CfTokenError:
            missing.insert(0, "CLOUDFLARE_API_TOKEN (or GREENJOBS_CF_TOKEN / GREENJOBS_CF_TOKEN_B)")
        out, code, restored = "", 0, {}
        if missing:
            code, out = 1, f"missing env {', '.join(missing)}"
        created = False
        create_step = 2 if gz else 1
        for n, cmd in enumerate(steps if not missing else []):
            code, out = runner(cmd)
            if code != 0:
                break
            created = created or n == create_step
            if n == len(steps) - 1:  # the count query is the last step
                restored = BK.parse_counts(out)
        if created:
            runner(cleanup)  # scratch database only (name prefix asserted above)
        problems = (
            [f"step failed: {dpa_guard.scrub(out[-300:])}"]
            if code != 0
            else compare(b.get("counts") or {}, restored)
        )
        row = {
            "at": C.now_iso(),
            "mode": "live",
            "key": b["key"],
            "ok": not problems,
            "detail": "; ".join(problems) or f"counts {restored}",
        }
        C.append_jsonl(log, row)
        return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true")
    ap.add_argument(
        "--sqlite",
        type=Path,
        help="restore this local dump into in-memory SQLite (offline check)",
    )
    ap.add_argument(
        "--bucket", default=os.environ.get("GJ_BACKUP_BUCKET", "greenjobs-backups")
    )
    ap.add_argument("--state-dir", type=Path, default=C.STATE_DIR)
    a = ap.parse_args(argv)
    r = drill(a.state_dir, a.bucket, a.live, a.sqlite)
    print(f"restore drill {r['mode']}: ok={r['ok']} {r['detail']}")
    return 0 if r["ok"] is not False else 1


if __name__ == "__main__":
    sys.exit(main())
