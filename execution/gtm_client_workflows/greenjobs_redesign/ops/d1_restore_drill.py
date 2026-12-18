"""GreenJobs quarterly restore drill: restore the latest D1 backup into a scratch database and check row counts.

description: Takes the newest good backup in backup_log.jsonl, downloads it
  from R2 (d1/<date>.sql.gz, gunzipped locally; legacy d1/<date>.sql as is; a backup uploaded as parts is fetched
  through its d1/<date>.sql.gz.manifest.json, every part and the reassembled file checked against the manifest's
  sha256, d1_backup.fetch_backup; the sha256 in the backup_log row or --expect-sha256 is checked when there is one),
  creates a scratch D1 database named
  greenjobs-drill-<date>, reorders the dump (d1_dump_order: parents before children) and executes it, counts every
  table the backup recorded counts for (the schema's tables when it recorded none) and compares with the
  counts recorded at backup time (restored >= recorded, because the export
  runs just after the counts), then deletes the scratch database. Only a
  database whose name starts with greenjobs-drill- is ever deleted.
  `--sqlite FILE` restores a local dump into an in-memory SQLite instead (an
  offline check of the same dump; used by the tests). Dry-run by default.
  `--verify` (implied by `--key d1/<date>.sql[.gz]`, which restores that object instead of the newest logged one)
  also checks the restore against the dump itself: every table's rows equal the dump's INSERT count
  (d1_dump_order), the schema (tables, indexes, triggers, views) equals a local SQLite replay of the same ordered
  dump, PRAGMA quick_check is ok and foreign_key_check is empty, and each table's first and last row (by rowid)
  hash identically on D1 and locally. Only counts, names and match totals are logged, never row values. The
  scratch database is created with --jurisdiction eu (production is WEUR) and is never bound to a Worker.
inputs: [--live] [--sqlite DUMP.sql|DUMP.sql.gz] [--verify] [--key d1/DATE.sql.gz] [--expect-sha256 HEX]
  [--bucket ...] [--state-dir DIR]
  env (live): CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID
outputs: <state>/restore_drill_log.jsonl {at, mode, key, ok, detail}; exit 0 pass, 1 fail
Schedule: quarterly (first Monday of Jan/Apr/Jul/Oct), graded by metrics.py B2.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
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
KEY_RE = re.compile(r"d1/\d{4}-\d{2}-\d{2}\.sql(\.gz)?")
LONG_TIMEOUT = 3600  # a ~2 GB dump import outlasts BK.run_cmd's 600 s
TXN_RE = re.compile(r"\s*(BEGIN|COMMIT|END|ROLLBACK)(\s+TRANSACTION)?\s*;?\s*$", re.I)
SCHEMA_SQL = (
    "SELECT type, name FROM sqlite_master WHERE type IN ('table','index','trigger','view') "
    "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_cf_%' ORDER BY type, name"
)


def run_long(cmd: list[str]) -> tuple[int, str]:
    """BK.run_cmd with a timeout long enough for a full-size import."""
    try:
        p = subprocess.run(cmd, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=LONG_TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {LONG_TIMEOUT}s: {' '.join(cmd[4:7])}"
    return p.returncode, p.stdout + ("\n" + p.stderr if p.returncode else "")


def parse_blocks(stdout: str) -> list[list[dict[str, Any]]]:
    """wrangler d1 execute --json -> one list of row dicts per statement. Raises ValueError on anything else."""
    i = (stdout or "").find("[")
    if i < 0:
        raise ValueError("d1 execute printed no JSON")
    js = json.loads(stdout[i:])
    if not isinstance(js, list):
        raise ValueError("d1 execute JSON is not a list")
    return [list(b.get("results") or []) for b in js]


def _norm(v: Any) -> Any:
    if isinstance(v, (bytes, bytearray, memoryview)):
        return list(bytes(v))  # D1 JSON returns a blob as an array of byte values
    if isinstance(v, float) and v.is_integer():
        return int(v)  # D1 JSON may print 1.0 as 1
    return v


def row_digest(row: dict[str, Any]) -> str:
    """Hash of one row (column -> value); compared, never logged with values."""
    body = json.dumps({k: _norm(v) for k, v in row.items()}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode("utf-8", "surrogateescape")).hexdigest()


def sample_sql(t: str) -> str:
    # t is validated against IDENT by the caller; no value is interpolated
    return (f'SELECT * FROM "{t}" WHERE rowid IN ((SELECT min(rowid) FROM "{t}"), (SELECT max(rowid) FROM "{t}")) '
            "ORDER BY rowid")


def replay_local(ordered: Path, db: Path) -> None:
    """Stream the ordered dump into an on-disk SQLite (bounded memory), foreign keys ON as D1 enforces them."""
    con = sqlite3.connect(db, isolation_level=None)  # explicit transaction control: the dump carries its own
    try:
        con.execute("PRAGMA foreign_keys=ON")  # must precede BEGIN; a PRAGMA inside the dump is then a no-op
        con.execute("BEGIN")
        with ordered.open(encoding=DO.ENCODING, errors=DO.ERRORS, newline="") as f:
            for stmt in DO.split_statements(f):
                if TXN_RE.match(stmt):
                    continue  # the dump's own BEGIN/COMMIT; one outer transaction keeps the replay atomic
                con.execute(stmt)
        con.execute("COMMIT")
    finally:
        con.close()


def verify_restore(
    scratch: str,
    ordered: Path,
    local_db: Path,
    dump_tables: dict[str, int],
    restored: dict[str, int],
    runner: BK.Runner,
) -> tuple[list[str], dict[str, Any]]:
    """Schema, integrity, exact row counts and first/last-row hashes of the scratch restore versus the dump.
    Returns (problems, summary); the summary holds counts and names only."""
    problems = [
        f"{t}: restored {restored.get(t)} != dump {n}" for t, n in dump_tables.items() if restored.get(t) != n
    ]
    bad = [t for t in dump_tables if not IDENT.fullmatch(t)]
    if bad:
        raise ValueError(f"unexpected table name(s) {bad[:3]}")
    replay_local(ordered, local_db)
    con = sqlite3.connect(local_db)
    con.row_factory = sqlite3.Row
    try:
        local_schema = {(r[0], r[1]) for r in con.execute(SCHEMA_SQL)}
        local_ic = [r[0] for r in con.execute("PRAGMA integrity_check")]
        local_rows: dict[str, list[str]] = {}
        for t in sorted(dump_tables):
            try:
                local_rows[t] = [row_digest(dict(r)) for r in con.execute(sample_sql(t))]
            except sqlite3.OperationalError:  # WITHOUT ROWID table: no rowid sample (reported below)
                problems.append(f"{t}: no rowid sample")
    finally:
        con.close()
    if local_ic != ["ok"]:
        problems.append(f"local integrity_check: {local_ic[:3]}")

    def remote(sql: str) -> list[list[dict[str, Any]]]:
        code, out = runner(BK.WRANGLER + ["d1", "execute", scratch, "--remote", "--json", "--command", sql])
        if code != 0:
            raise RuntimeError(f"d1 execute failed: {dpa_guard.scrub(out[-300:])}")
        return parse_blocks(out)

    remote_schema = {(r["type"], r["name"]) for r in remote(SCHEMA_SQL)[0]}
    if remote_schema != local_schema:
        problems.append(
            f"schema differs: only on D1 {sorted(remote_schema - local_schema)[:5]}, "
            f"only local {sorted(local_schema - remote_schema)[:5]}"
        )
    missing = sorted(set(dump_tables) - {n for k, n in remote_schema if k == "table"})
    if missing:
        problems.append(f"tables in the dump missing on D1: {missing[:5]}")
    qc = [next(iter(r.values())) for r in remote("PRAGMA quick_check")[0]]
    if qc != ["ok"]:
        problems.append(f"quick_check: {qc[:3]}")
    fk = remote("PRAGMA foreign_key_check")[0]
    if fk:
        problems.append(f"foreign_key_check: {len(fk)} violation(s) in {sorted({r.get('table') for r in fk})[:5]}")
    names = sorted(local_rows)
    remote_rows = remote("; ".join(sample_sql(t) for t in names)) if names else []
    if len(remote_rows) != len(names):
        problems.append(f"sample query returned {len(remote_rows)} result sets for {len(names)} tables")
    matched = 0
    for t, rows in zip(names, remote_rows):
        if [row_digest(r) for r in rows] == local_rows[t]:
            matched += 1
        else:
            problems.append(f"{t}: first/last row differs from the dump")
    summary = {
        "tables": sum(1 for k, _ in remote_schema if k == "table"),
        "indexes": sum(1 for k, _ in remote_schema if k == "index"),
        "rows": sum(restored.get(t, 0) for t in dump_tables),
        "dump_rows": sum(dump_tables.values()),
        "quick_check": qc[:1],
        "fk_violations": len(fk),
        "samples_matched": f"{matched}/{len(names)}",
    }
    return problems, summary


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
    runner: BK.Runner = run_long,
    verify: bool = False,
    key: str | None = None,
    expect_sha256: str | None = None,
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
    if key is not None:
        if not KEY_RE.fullmatch(key):
            raise ValueError(f"--key must look like d1/YYYY-MM-DD.sql.gz, got {key!r}")
        if expect_sha256 is not None and not BK.SHA_RE.fullmatch(expect_sha256):
            raise ValueError("--expect-sha256 must be 64 lower-case hex characters")
        verify = True
        b = {"key": key, "counts": {}, "sha256": expect_sha256}
    else:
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
            BK.WRANGLER + ["d1", "create", scratch, "--jurisdiction", "eu"],  # EU-only; no --binding/--update-config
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
        order_step = create_step + 1
        dump_tables: dict[str, int] = {}
        vproblems: list[str] = []
        summary: dict[str, Any] = {}
        source: dict[str, Any] = {}
        try:
            for n, cmd in enumerate(steps if not missing else []):
                if n == len(steps) - 1 and dump_tables:  # verify: count every table the dump holds
                    cmd = BK.WRANGLER + ["d1", "execute", scratch, "--remote", "--json", "--command",
                                         BK.count_sql(sorted(dump_tables))]
                if n == 0:  # single object, or parts through the manifest; checksums verified before any restore
                    code, out, source = BK.fetch_backup(bucket, str(b["key"]), fetched, runner, b.get("sha256"))
                else:
                    code, out = runner(cmd)
                if code != 0:
                    break
                created = created or n == create_step
                if verify and n == order_step:  # d1_dump_order prints one JSON summary line
                    dump_tables = dict(json.loads(out.strip().splitlines()[-1])["tables"])
                if n == len(steps) - 1:  # the count query is the last step
                    restored = BK.parse_counts(out)
            if verify and code == 0 and not missing:
                try:
                    vproblems, summary = verify_restore(scratch, ordered, Path(td) / "local.db", dump_tables,
                                                        restored, runner)
                except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error, DO.DumpError) as e:
                    vproblems = [f"verify error: {type(e).__name__}: {dpa_guard.scrub(str(e))[:200]}"]
        finally:
            if created:
                runner(cleanup)  # scratch database only (name prefix asserted above)
        if code != 0:
            problems = [f"step failed: {dpa_guard.scrub(out[-300:])}"]
        elif verify:
            problems = (compare(b["counts"], restored) if b.get("counts") else []) + vproblems
        else:
            problems = compare(b.get("counts") or {}, restored)
        detail = "; ".join(problems) or (f"verified {json.dumps(summary)}" if verify else f"counts {restored}")
        row = {
            "at": C.now_iso(),
            "mode": "live",
            "key": b["key"],
            "ok": not problems,
            "detail": detail,
        }
        if source:
            row["source"] = {k: source[k] for k in ("source", "bytes", "sha256", "parts", "manifest_sha256") if k in source}
        if verify:
            row["verify"] = summary
            row["est_rows_written"] = sum(dump_tables.values())  # D1 bills rows written: the import's cost driver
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
    ap.add_argument("--verify", action="store_true", help="also check schema, integrity and row hashes vs the dump")
    ap.add_argument("--key", help="restore this R2 object (d1/YYYY-MM-DD.sql.gz); implies --verify")
    ap.add_argument("--expect-sha256", help="with --key: the whole-file sha256 the backup run printed; a mismatch fails")
    a = ap.parse_args(argv)
    r = drill(a.state_dir, a.bucket, a.live, a.sqlite, verify=a.verify, key=a.key, expect_sha256=a.expect_sha256)
    print(f"restore drill {r['mode']}: ok={r['ok']} {r['detail']}")
    return 0 if r["ok"] is not False else 1


if __name__ == "__main__":
    sys.exit(main())
