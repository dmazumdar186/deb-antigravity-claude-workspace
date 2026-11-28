"""Can one `wrangler d1 execute --remote --file` load an import-sized SQL file? Synthetic data only.

description: The real-data rehearsal runs against local SQLite; the live import sends the emitted SQL files (up to
  a few hundred MB) to Cloudflare D1. This writes a synthetic file of --mb megabytes (random words, CRLF in values,
  upserts on a scratch table; no member data), runs `wrangler d1 execute <db> --remote --file` against a SCRATCH
  database named in --database (refuses the production name 'greenjobs'), then counts the rows. Reports seconds,
  exit code and row count as JSON. Never sends mail; spend 0.00 (D1 writes are within the plan).
inputs: --live (default: dry run, writes nothing), --database NAME --database-id UUID (scratch D1), --mb N (default 250), --account-id (GreenJobs account),
  --out JSON; env CLOUDFLARE_API_TOKEN (any value when the session proxy injects the token)
outputs: --out JSON {bytes, statements, seconds, exit, rows}; stdout summary
"""

from __future__ import annotations

import argparse
import json
import os
import random
import string
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WORKER_DIR = Path(__file__).resolve().parents[1] / "platform_worker"
PRODUCTION_DB = "greenjobs"


def write_sql(path: Path, target_bytes: int) -> tuple[int, int]:
    rnd = random.Random(1)
    n = size = 0
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(
            "CREATE TABLE IF NOT EXISTS lt (id TEXT PRIMARY KEY, body TEXT NOT NULL);\n"
        )
        while size < target_bytes:
            body = " ".join(
                "".join(rnd.choices(string.ascii_lowercase, k=rnd.randint(3, 10)))
                for _ in range(450)
            )
            s = (
                f"INSERT INTO lt (id, body) VALUES ('lt-{n}', '{body}\r\nline two') "
                "ON CONFLICT (id) DO UPDATE SET body = excluded.body;\n"
            )
            f.write(s)
            size += len(s)
            n += 1
    return n, size


def wrangler(
    args: list[str], cfg: Path, env: dict, timeout: int
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["npx", "--no-install", "wrangler", *args, "--config", str(cfg)],
        cwd=WORKER_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--database", required=True)
    ap.add_argument("--database-id", required=True)
    ap.add_argument("--account-id", required=True)
    ap.add_argument("--mb", type=int, default=250)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=3000)
    ap.add_argument("--live", action="store_true", help="run the import against the scratch D1 (default: dry run)")
    a = ap.parse_args(argv)
    if not a.live:
        print(json.dumps({"dry_run": True, "database": a.database, "mb": a.mb,
                          "would_run": f"wrangler d1 execute {a.database} --remote --file <{a.mb} MB synthetic SQL>"}))
        return 0
    if a.database == PRODUCTION_DB:
        print("refused: never load-test the production database", file=sys.stderr)
        return 2
    env = dict(os.environ, CLOUDFLARE_ACCOUNT_ID=a.account_id)
    env.setdefault("CLOUDFLARE_API_TOKEN", "proxy-injected")
    with tempfile.TemporaryDirectory(prefix="gj_d1cap_") as td:
        tdp = Path(td)
        cfg = tdp / "wrangler.toml"
        cfg.write_text(
            f'name = "d1-capacity-test"\n[[d1_databases]]\nbinding = "DB"\n'
            f'database_name = "{a.database}"\ndatabase_id = "{a.database_id}"\n',
            encoding="utf-8",
        )
        sql = tdp / "lt.sql"
        n, size = write_sql(sql, a.mb * 1_000_000)
        t0 = time.time()
        p = wrangler(
            ["d1", "execute", a.database, "--remote", "--file", str(sql), "--yes"],
            cfg,
            env,
            a.timeout,
        )
        took = time.time() - t0
        q = wrangler(
            [
                "d1",
                "execute",
                a.database,
                "--remote",
                "--json",
                "--command",
                "SELECT COUNT(*) AS n FROM lt",
            ],
            cfg,
            env,
            300,
        )
        try:
            rows = json.loads(q.stdout)[0]["results"][0]["n"]
        except (ValueError, KeyError, IndexError):
            rows = None
        tail = [ln for ln in (p.stdout + p.stderr).splitlines() if ln.strip()][-6:]
    res = {
        "bytes": size,
        "statements": n,
        "seconds": round(took),
        "exit": p.returncode,
        "rows": rows,
        "rows_expected": n,
        "wrangler_tail": [t[:160] for t in tail],
    }
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "wrangler_tail"}))
    return 0 if p.returncode == 0 and rows == n else 1


if __name__ == "__main__":
    sys.exit(main())
