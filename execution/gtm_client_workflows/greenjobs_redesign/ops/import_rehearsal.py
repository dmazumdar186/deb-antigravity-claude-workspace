"""Real-data import rehearsal: the Strategies archive in R2 -> a scratch D1 (SQLite) -> counts + reconciliation gates.

description: One repeatable end-to-end proof that the archive loads. Downloads every current (not superseded) report
  file from R2 (strategies_export/manifest.json; sha256 checked), builds a fresh D1 from build/d1/schema.sql +
  migrations, runs the real importers per site in runbook order (accounts_import: every candidate and employer account
  holder + employers; strategies_import: jobs, then applications), applies the SQL twice (second pass must change no
  row), checks foreign keys, runs reconcile_jobs.py and reconcile_accounts.py, and dry-runs the retention-gated
  candidate/profile/alert imports at 24 months and with no cut (the numbers for Keith's decision). Writes COUNTS ONLY
  (no names, emails or values) to --evidence. Must run inside `dpa_guard.py run -- ...` (all member data stays in
  $GJ_RUN_DIR, deleted when the run ends, DPA 8.2). Read-only on R2; no D1 or Cloudflare write; spend 0.00.
inputs: env R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT (or CLOUDFLARE_ACCOUNT_ID), GJ_RUN_DIR;
  --evidence PATH (in-repo JSON, counts only), [--sites ie,uk], [--as-of YYYY-MM-DD], [--r2-prefix strategies_export]
outputs: --evidence JSON; stdout progress lines (counts only). Exit 0 all gates pass, 1 a gate fails, 2 usage/refusal.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
GJ = HERE.parent
REPO = GJ.parents[2]
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
sys.path.insert(0, str(GJ))

import strategies_export_bot as bot  # noqa: E402  (R2 client + manifest layout)
import dpa_guard  # noqa: E402  (DPA 1.4 signed marker; the same gate as the export bot's live download)

REPORTS = ("recruiters", "candidates", "profiles", "jobs", "applications", "alerts")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STATIC_EXCLUDE = {
    "version"
}  # the jobs upsert bumps it on every apply by design; not a data change


def say(msg: str) -> None:
    print(f"[rehearsal] {msg}", flush=True)


def numbers_only(obj, depth: int = 0):
    """Counts and short labels only: drops lists (per-row data), emails and long strings."""
    if isinstance(obj, (bool, int, float)):
        return obj
    if isinstance(obj, str):
        return obj if len(obj) <= 40 and "@" not in obj else None
    if isinstance(obj, dict) and depth < 6:
        out = {}
        for k, v in obj.items():
            if "@" in str(k):
                continue
            nv = numbers_only(v, depth + 1)
            if nv not in (None, {}, ""):
                out[str(k)] = nv
        return out
    return None


def download(r2, manifest: dict, run: Path, sites: list[str]) -> dict:
    files: dict[tuple[str, str], list[Path]] = {}
    stats = {"files": 0, "bytes": 0, "rows_manifest": {}}
    for key, e in sorted(manifest["entries"].items()):
        if (
            e.get("superseded_by")
            or e["site"] not in sites
            or e["report"] not in REPORTS
        ):
            continue
        r = r2._call("GET", e["file"])
        if r.status_code != 200:
            raise bot.TransportError(f"R2 GET {e['report']} HTTP {r.status_code}")
        body = r.content
        if hashlib.sha256(body).hexdigest() != e["sha256"]:
            raise bot.DataContractError(
                f"sha256 mismatch on a {e['site']} {e['report']} file"
            )
        dest = run / "in" / e["site"] / e["report"] / Path(e["file"]).name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        files.setdefault((e["site"], e["report"]), []).append(dest)
        stats["files"] += 1
        stats["bytes"] += len(body)
        k = f"{e['site']}.{e['report']}"
        stats["rows_manifest"][k] = stats["rows_manifest"].get(k, 0) + int(
            e.get("rows") or 0
        )
    return {"paths": files, "stats": stats}


def run_tool(
    script: Path, args: list[str], label: str, timeout: int = 7200
) -> tuple[int, dict, float]:
    t0 = time.time()
    p = subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        cwd=REPO,
    )
    took = time.time() - t0
    try:
        data = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {}
    except json.JSONDecodeError:
        data = {}
    if (
        not data
    ):  # tools that print a table: keep only the exit code (stderr may hold row detail)
        data = {"stdout_lines": len(p.stdout.splitlines())}
    say(f"{label}: exit {p.returncode} in {took:.0f}s")
    return p.returncode, data, took


def read_sql(path: Path) -> str:
    """The SQL exactly as wrangler d1 execute --file sends it: no newline translation (read_text() turns the \\r of
    a CRLF job description into \\n, a false description mismatch on ~75% of jobs; 2026-11-28 rehearsal)."""
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def fresh_db(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        con.executescript(m.read_text(encoding="utf-8"))
    con.commit()
    return con


def table_hashes(con: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    out = {}
    for (t,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ):
        if not IDENT.fullmatch(t):
            raise ValueError(f"unexpected table name in the scratch schema: {t[:40]!r}")
        cols = [r[0] for r in con.execute("SELECT name FROM pragma_table_info(?)", (t,))]
        cols = [c for c in cols if c not in STATIC_EXCLUDE]
        if not all(IDENT.fullmatch(c) for c in cols):
            raise ValueError(f"unexpected column name in table {t}")
        h = hashlib.sha256()
        n = 0
        sel = ", ".join(f'"{c}"' for c in cols)
        # identifiers only (validated against IDENT above, from our own schema files); no value is interpolated
        query = 'SELECT ' + sel + ' FROM "' + t + '" ORDER BY rowid'  # nosemgrep
        for row in con.execute(query):  # nosemgrep
            h.update(repr(row).encode("utf-8"))
            n += 1
        out[t] = (n, h.hexdigest())
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--sites", default="ie,uk")
    ap.add_argument("--as-of", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--r2-prefix", default="strategies_export")
    a = ap.parse_args(argv)
    run_env = os.environ.get("GJ_RUN_DIR")
    if not run_env or not Path(run_env).is_dir():
        print(
            "refused: run inside `python3 dpa_guard.py run -- ...` (no $GJ_RUN_DIR)",
            file=sys.stderr,
        )
        return 2
    run = Path(run_env)
    try:
        dpa_guard.require_dpa_signed()  # member data is read only once the DPA is recorded as signed
    except dpa_guard.DpaRefusal as e:
        print(str(e), file=sys.stderr)
        return 2
    evidence = Path(a.evidence).resolve()
    if evidence.is_relative_to(run):
        print(
            "refused: --evidence must live outside the run folder (it is deleted)",
            file=sys.stderr,
        )
        return 2
    sites = [s for s in a.sites.split(",") if s]
    started = time.time()
    ev: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "as_of": a.as_of,
        "source": "R2 archive (live run)",
        "counts_only": True,
        "sites": {},
        "gates": {},
    }

    out = bot.Out()
    r2 = bot.R2.from_env(a.r2_prefix, out)
    manifest = r2.get_json("manifest.json")
    if not manifest:
        print("refused: no manifest.json in the archive", file=sys.stderr)
        return 2
    dl = download(r2, manifest, run, sites)
    ev["download"] = dl["stats"]
    say(
        f"downloaded {dl['stats']['files']} files, {dl['stats']['bytes'] / 1e6:.0f} MB (sha256 checked)"
    )
    P = dl["paths"]

    def files(site: str, rep: str) -> list[Path]:
        return P.get((site, rep), [])

    outd = run / "out"
    outd.mkdir()
    sql_order: list[Path] = []
    SI, AI = GJ / "strategies_import.py", GJ / "accounts_import.py"
    for s in sites:
        S = ev["sites"].setdefault(s, {})
        # 1. accounts (every candidate + employer account holder, employers rows)
        args = [
            "--site",
            s,
            "--as-of",
            a.as_of,
            "--emit-sql",
            outd / f"{s}_accounts.sql",
        ]
        for flag, rep in (
            ("--registration-csv", "candidates"),
            ("--profiles-csv", "profiles"),
            ("--alerts-csv", "alerts"),
            ("--recruiters-csv", "recruiters"),
        ):
            for f in files(s, rep):
                args += [flag, f]
        code, d, t = run_tool(AI, args, f"{s} accounts")
        S["accounts"] = {"exit": code, "seconds": round(t), "summary": numbers_only(d)}
        sql_order.append(outd / f"{s}_accounts.sql")
        # 2. jobs, 3. applications
        uk_twin = (
            [x for f in files("uk", "jobs") for x in ("--uk-jobs-csv", f)]
            if s == "ie"
            else []
        )
        jobs_args = [x for f in files(s, "jobs") for x in ("--csv", f)]
        code, d, t = run_tool(
            SI,
            [
                "--site",
                s,
                "--report",
                "jobs",
                *jobs_args,
                *uk_twin,
                "--as-of",
                a.as_of,
                "--emit-sql",
                outd / f"{s}_jobs.sql",
                "--max-reject-rate",
                "0.05",
            ],
            f"{s} jobs",
        )
        S["jobs"] = {"exit": code, "seconds": round(t), "summary": numbers_only(d)}
        sql_order.append(outd / f"{s}_jobs.sql")
        app_args = [x for f in files(s, "applications") for x in ("--csv", f)]
        jobs_ref = [x for f in files(s, "jobs") for x in ("--jobs-csv", f)]
        code, d, t = run_tool(
            SI,
            [
                "--site",
                s,
                "--report",
                "applications",
                *app_args,
                *jobs_ref,
                "--as-of",
                a.as_of,
                "--emit-sql",
                outd / f"{s}_applications.sql",
                "--max-reject-rate",
                "0.05",
            ],
            f"{s} applications",
        )
        S["applications"] = {
            "exit": code,
            "seconds": round(t),
            "summary": numbers_only(d),
        }
        sql_order.append(outd / f"{s}_applications.sql")
        # 4. Keith's decision numbers: retention-gated marketing candidates/profiles/alerts, dry run only
        cand_args = [x for f in files(s, "candidates") for x in ("--csv", f)]
        cand_ref = [x for f in files(s, "candidates") for x in ("--candidates-csv", f)]
        for months in ("24", "0"):
            for rep, extra in (
                ("candidates", cand_args),
                (
                    "profiles",
                    [x for f in files(s, "profiles") for x in ("--csv", f)] + cand_ref,
                ),
                (
                    "alerts",
                    [x for f in files(s, "alerts") for x in ("--csv", f)] + cand_ref,
                ),
            ):
                if not extra:
                    continue
                code, d, t = run_tool(
                    SI,
                    [
                        "--site",
                        s,
                        "--report",
                        rep,
                        *extra,
                        "--as-of",
                        a.as_of,
                        "--retention-months",
                        months,
                        "--allow-low-yield",
                    ],
                    f"{s} {rep} dry run, retention {months or 'none'}",
                )
                S.setdefault("retention_dry_runs", {})[f"{rep}@{months}"] = {
                    "exit": code,
                    "summary": numbers_only(d),
                }

    # apply twice, check FKs and convergence
    db = run / "d1.sqlite"
    con = fresh_db(db)
    con.execute("PRAGMA foreign_keys = ON")
    # cross-site order: every account (both sites) before any job, every job before any application, so an IE
    # application links to an account that only the UK registration holds on the FIRST pass (2026-11-28 rehearsal)
    rank = {"accounts": 0, "jobs": 1, "applications": 2}
    sql_order.sort(key=lambda f: rank[f.stem.split("_", 1)[1]])
    present = [f for f in sql_order if f.is_file()]
    ev["sql_files_applied"] = len(present)
    t0 = time.time()
    for f in present:
        con.executescript(read_sql(f))
    con.commit()
    first = table_hashes(con)
    for f in present:
        con.executescript(read_sql(f))
    con.commit()
    second = table_hashes(con)
    ev["apply_seconds"] = round(time.time() - t0)
    ev["d1_rows"] = {t: n for t, (n, _) in sorted(first.items()) if n}
    ev["gates"]["second_apply_tables_changed"] = sorted(
        t for t in first if first[t] != second.get(t)
    )
    ev["gates"]["fk_violations"] = len(
        con.execute("PRAGMA foreign_key_check").fetchall()
    )
    ev["stub_jobs"] = con.execute(
        "SELECT COUNT(*) FROM jobs WHERE created_by = 'import:stub'"
    ).fetchone()[0]
    con.close()
    say(
        f"applied {len(present)} SQL files twice; fk violations {ev['gates']['fk_violations']}"
    )

    # reconciliation gates
    for s in sites:
        S = ev["sites"][s]
        rj = outd / f"{s}_recon_jobs.json"
        args = [
            "--site",
            s,
            *[x for f in files(s, "jobs") for x in ("--jobs-csv", f)],
            *[x for f in files(s, "applications") for x in ("--applications-csv", f)],
            *(
                [x for f in files("uk", "jobs") for x in ("--uk-jobs-csv", f)]
                if s == "ie"
                else []
            ),
            "--d1-sqlite",
            db,
            "--as-of",
            a.as_of,
            "--out",
            rj,
        ]
        code, _, t = run_tool(GJ / "reconcile_jobs.py", args, f"{s} reconcile jobs")
        rep = json.loads(rj.read_text(encoding="utf-8")) if rj.is_file() else {}
        S["reconcile_jobs"] = {
            "exit": code,
            "gate": numbers_only(rep.get("gate")),
            "problem_reasons": _reasons(rep.get("problems")),
        }
        ra = outd / f"{s}_recon_accounts.json"
        args = ["--site", s, "--d1-sqlite", db, "--as-of", a.as_of, "--out", ra]
        for flag, r in (
            ("--registration-csv", "candidates"),
            ("--profiles-csv", "profiles"),
            ("--alerts-csv", "alerts"),
            ("--recruiters-csv", "recruiters"),
        ):
            args += [x for f in files(s, r) for x in (flag, f)]
        code, _, t = run_tool(
            GJ / "reconcile_accounts.py", args, f"{s} reconcile accounts"
        )
        rep = json.loads(ra.read_text(encoding="utf-8")) if ra.is_file() else {}
        S["reconcile_accounts"] = {
            "exit": code,
            "totals": numbers_only(rep.get("totals")),
            "problem_reasons": _reasons(
                [r for r in rep.get("accounts") or [] if r.get("status") != "imported"]
            ),
        }
        ev["gates"][f"{s}_jobs_applications"] = S["reconcile_jobs"]["exit"] == 0
        # Every holder present with the right data. Recovery (CV files arrive in Strategies' CV drop, 3 Dec; a holder
        # with no usable email is re-attached by staff) is reported, not a failure; reconcile_accounts' own exit 1
        # counts recovery as missing until a ticket exists, which is the cutover gate, not this rehearsal's.
        acc = [r for r in rep.get("accounts") or []]
        S["reconcile_accounts"]["missing"] = sum(1 for r in acc if r.get("status") == "missing")
        ev["gates"][f"{s}_accounts_present"] = bool(acc) and S["reconcile_accounts"]["missing"] == 0
    ev["gates"]["converged"] = not ev["gates"]["second_apply_tables_changed"]
    ev["gates"]["fk_clean"] = ev["gates"]["fk_violations"] == 0
    ev["seconds_total"] = round(time.time() - started)
    ok = all(v for k, v in ev["gates"].items() if isinstance(v, bool))
    ev["verdict"] = "PASS" if ok else "FAIL"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(
        json.dumps(ev, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    say(f"verdict {ev['verdict']}; evidence {evidence.name}")
    return 0 if ok else 1


def _reasons(problems) -> dict:
    out: dict[str, int] = {}
    for p in problems or []:
        if isinstance(p, dict):
            keys = p.get("recovery") or p.get("reasons") or [p.get("reason") or p.get("status") or "?"]
            for r in keys if isinstance(keys, list) else [keys]:
                r = str(r)[:40]
                if "@" not in r:
                    out[r] = out.get(r, 0) + 1
    return out


if __name__ == "__main__":
    sys.exit(main())
