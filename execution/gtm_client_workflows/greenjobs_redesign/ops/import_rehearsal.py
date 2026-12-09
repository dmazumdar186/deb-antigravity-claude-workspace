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
            # the other site's Recruiters export is always fetched: accounts_import's cross-site gate needs it
            # (9 Dec 2026 incident), even on a single-site --sites run
            or (e["site"] not in sites and not (e["report"] == "recruiters" and e["site"] in ("ie", "uk")))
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


def employers_without_login(con: sqlite3.Connection) -> dict:
    """Employers with no employer_accounts row, by reason (counts only): panel finding 28 Nov (2,040 vs 2,018)."""
    rows = con.execute(
        "SELECT e.contact_email FROM employers e WHERE NOT EXISTS "
        "(SELECT 1 FROM employer_accounts ea WHERE ea.employer_id = e.id)"
    ).fetchall()
    shared = {
        r[0]
        for r in con.execute(
            "SELECT lower(trim(contact_email)) FROM employers WHERE contact_email IS NOT NULL "
            "GROUP BY lower(trim(contact_email)) HAVING COUNT(*) > 1"
        )
    }
    out = {
        "total": len(rows),
        "no_email": 0,
        "invalid_email": 0,
        "email_shared_with_another_employer": 0,
        "other": 0,
    }
    for (em,) in rows:
        e = (em or "").strip().lower()
        if not e:
            out["no_email"] += 1
        elif "@" not in e or "." not in e.split("@")[-1]:
            out["invalid_email"] += 1
        elif e in shared:
            out["email_shared_with_another_employer"] += 1
        else:
            out["other"] += 1
    return out


CF_API = "https://api.cloudflare.com/client/v4/accounts/{account}/d1/database"
SCRATCH_PREFIX = "greenjobs-rehearsal-"


def _cf(method: str, url: str, body: dict | None = None) -> dict:
    import urllib.request  # local: the offline rehearsal never needs it

    tok = (
        os.environ.get("GREENJOBS_CF_TOKEN")
        or os.environ.get("CLOUDFLARE_API_TOKEN")
        or "proxy-injected"
    )
    req = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
    )
    if not url.startswith("https://api.cloudflare.com/client/v4/"):
        raise ValueError("only the Cloudflare API is called here")
    with urllib.request.urlopen(req, timeout=60) as r:  # nosemgrep: dynamic-urllib-use-detected (fixed https host, checked above)
        return json.loads(r.read() or b"{}")


def _wr(
    args: list[str], cfg: Path, account: str, timeout: int = 3600
) -> subprocess.CompletedProcess:
    env = dict(os.environ, CLOUDFLARE_ACCOUNT_ID=account)
    env.setdefault("CLOUDFLARE_API_TOKEN", "proxy-injected")
    return subprocess.run(
        [
            "npx",
            "--no-install",
            "--prefix",
            str(GJ / "platform_worker"),
            "wrangler",
            *args,
            "--config",
            str(cfg),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
        cwd=REPO,
    )


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def error_tail(text: str, n: int = 4) -> list[str]:
    """wrangler's last error lines for the evidence: colour codes and local log paths stripped, wrangler's own
    banner warnings dropped (the evidence carries the error, nothing local)."""
    keep = []
    for ln in ANSI.sub("", text).splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("\u25b2") or "Logs were written" in ln or "/" in ln.split(" ")[0]:
            continue
        keep.append(ln[:160])
    return keep[-n:]


D1_STATEMENT_MAX = 100_000  # bytes: D1's documented maximum SQL statement length


def sql_shape(path: Path) -> dict:
    """Counts only (no SQL text) for a file D1 refused: statements, the longest, how many exceed D1's statement
    limit, empty or comment-only statements, characters D1 import may mishandle, and the first keyword mix."""
    import d1_dump_order as DO  # noqa: PLC0415

    out = {"statements": 0, "max_bytes": 0, "over_limit": 0, "empty": 0, "with_cr": 0, "with_u2028": 0,
           "with_nonbmp": 0, "with_backslash_quote": 0, "first_keyword": {}, "first_bad_index": None}
    with path.open(encoding="utf-8", newline="") as f:
        for i, st in enumerate(DO.split_statements(f)):
            body = DO._strip_comments(st).strip().rstrip(";").strip()
            n = len(st.encode("utf-8"))
            out["statements"] += 1
            out["max_bytes"] = max(out["max_bytes"], n)
            kw = (body.split(None, 1) or ["(none)"])[0].upper()[:12]
            out["first_keyword"][kw] = out["first_keyword"].get(kw, 0) + 1
            flags = {"over_limit": n > D1_STATEMENT_MAX, "empty": not body, "with_cr": "\r" in st,
                     "with_u2028": "\u2028" in st or "\u2029" in st, "with_nonbmp": any(ord(c) > 0xFFFF for c in st),
                     "with_backslash_quote": "\\'" in st}
            for k, v in flags.items():
                out[k] += int(v)
            if out["first_bad_index"] is None and (flags["over_limit"] or flags["empty"]):
                out["first_bad_index"] = i
    return out


def remote_phase(
    run: Path, sql_files: list[Path], local_counts: dict[str, int], account: str
) -> dict:
    """Real SQL into a scratch remote D1 (schema + migrations first), timed; remote counts vs local; full-size
    export (= the backup) timed; restore of that export into a second scratch D1; counts compared; both deleted.
    """
    import d1_backup as BK  # noqa: PLC0415  (same chunked count query the live backup uses)
    import d1_dump_order as DO  # noqa: PLC0415  (parents before children for the restore)

    if not account:
        return {"error": "no account id"}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    names = [f"{SCRATCH_PREFIX}{stamp}", f"{SCRATCH_PREFIX}restore-{stamp}"]
    made: dict[str, str] = {}
    out: dict = {"scratch": names}
    try:
        for n in names:
            r = _cf(
                "POST",
                CF_API.format(account=account),
                {"name": n, "primary_location_hint": "weur"},
            )
            made[n] = r["result"]["uuid"]
        cfgs = {}
        for n, uid in made.items():
            c = run / f"wr_{n}.toml"
            c.write_text(
                f'name = "rehearsal"\n[[d1_databases]]\nbinding = "DB"\ndatabase_name = "{n}"\n'
                f'database_id = "{uid}"\n',
                encoding="utf-8",
            )
            cfgs[n] = c
        a, b = names
        setup = [D1 / "schema.sql", *sorted((D1 / "migrations").glob("*.sql"))]
        t0 = time.time()
        for f in setup:
            p = _wr(
                ["d1", "execute", a, "--remote", "--file", str(f), "--yes"],
                cfgs[a],
                account,
            )
            if p.returncode:
                return out | {"error": f"schema step {f.name} exit {p.returncode}"}
        out["schema_seconds"] = round(time.time() - t0)
        loads = []
        for f in sql_files:
            t0 = time.time()
            p = _wr(
                ["d1", "execute", a, "--remote", "--file", str(f), "--yes"],
                cfgs[a],
                account,
            )
            loads.append(
                {
                    "file": f.name,
                    "mb": round(f.stat().st_size / 1e6, 1),
                    "seconds": round(time.time() - t0),
                    "exit": p.returncode,
                }
            )
            say(f"remote load {f.name}: exit {p.returncode} in {loads[-1]['seconds']}s")
            if p.returncode:
                out["load_error_tail"] = error_tail(p.stdout + p.stderr)
                try:
                    out["load_error_shape"] = {"file": f.name, **sql_shape(f)}
                except (OSError, ValueError) as exc:  # a diagnostic only: the load already failed loudly
                    out["load_error_shape"] = {"file": f.name, "error": type(exc).__name__}
                break
        out["loads"] = loads

        def counts(db: str) -> dict[str, int]:
            q = _wr(
                [
                    "d1",
                    "execute",
                    db,
                    "--remote",
                    "--json",
                    "--command",
                    BK.count_sql(sorted(local_counts)),
                ],
                cfgs[db],
                account,
                timeout=600,
            )
            return BK.parse_counts(q.stdout)

        remote = counts(a)
        diff = {
            t: (local_counts[t], remote.get(t))
            for t in local_counts
            if remote.get(t) != local_counts[t]
        }
        out["counts_match"], out["count_diffs"] = not diff, diff
        dump = run / "remote_export.sql"
        t0 = time.time()
        p = _wr(
            ["d1", "export", a, "--remote", "--output", str(dump)], cfgs[a], account
        )
        out["export"] = {
            "exit": p.returncode,
            "seconds": round(time.time() - t0),
            "mb": round(dump.stat().st_size / 1e6, 1) if dump.exists() else None,
        }
        say(f"remote export: exit {p.returncode} in {out['export']['seconds']}s")
        if p.returncode == 0:
            t0 = time.time()
            # a raw export replays jobs after its child tables ("no such table: main.jobs", 28 Nov): reorder first
            ordered = run / "remote_export.ordered.sql"
            out["reorder"] = DO.reorder(dump, ordered)
            out["reorder_seconds"] = round(time.time() - t0)
            t0 = time.time()
            p = _wr(
                ["d1", "execute", b, "--remote", "--file", str(ordered), "--yes"],
                cfgs[b],
                account,
            )
            out["restore"] = {"exit": p.returncode, "seconds": round(time.time() - t0)}
            if p.returncode:
                out["restore"]["error_tail"] = error_tail(p.stdout + p.stderr)
            say(f"remote restore: exit {p.returncode} in {out['restore']['seconds']}s")
            if p.returncode == 0:
                rc = counts(b)
                rdiff = {
                    t: (remote.get(t), rc.get(t))
                    for t in remote
                    if rc.get(t) != remote.get(t)
                }
                out["restore_counts_match"], out["restore_count_diffs"] = (
                    not rdiff,
                    rdiff,
                )
        return out
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        return out | {"error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    finally:
        for n, uid in made.items():
            if n.startswith(SCRATCH_PREFIX):  # never anything else
                try:
                    _cf("DELETE", f"{CF_API.format(account=account)}/{uid}")
                    out.setdefault("deleted", []).append(n)
                except (
                    OSError
                ) as exc:  # report, never hide: a scratch DB left behind holds member data
                    out.setdefault("delete_errors", []).append(
                        f"{n}: {type(exc).__name__}"
                    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--sites", default="ie,uk")
    ap.add_argument("--as-of", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--r2-prefix", default="strategies_export")
    ap.add_argument(
        "--remote-d1",
        action="store_true",
        help="also load the real SQL into a SCRATCH remote D1, time it, compare counts, then export and "
        "restore it into a second scratch D1 (both created and deleted by this run; never 'greenjobs')",
    )
    ap.add_argument(
        "--remote-account",
        default=os.environ.get("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", ""),
    )
    ap.add_argument(
        "--accept-recovery-reason",
        action="append",
        default=None,
        metavar="REASON",
        help="passed to reconcile_accounts.py (repeat); default cv_not_in_export only (CUTOVER_RUNBOOK row 6)",
    )
    a = ap.parse_args(argv)
    if a.accept_recovery_reason is None:
        a.accept_recovery_reason = ["cv_not_in_export"]
    if a.remote_d1 and not a.remote_account:
        # fail before the ~70 min download/apply, not after it (2026-11-29: a run was lost this way)
        print(
            "refused: --remote-d1 needs --remote-account or $GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID",
            file=sys.stderr,
        )
        return 2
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
        # cross-site gate (9 Dec 2026 incident: a login linked on one site only). Never skipped here: if the archive
        # has no other-site Recruiters export, accounts_import refuses (exit 2) and the rehearsal shows it.
        for f in files("uk" if s == "ie" else "ie", "recruiters"):
            args += ["--other-site-recruiters-csv", f]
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
    ev["employers_without_login"] = employers_without_login(con)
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
        args += [x for r in a.accept_recovery_reason for x in ("--accept-recovery-reason", r)]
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
        # Every holder present with the right data AND reconcile_accounts' own exit 0 (audit 2026-12-01 H2: a PASS
        # verdict must never hide the failing hard gate). Recovery reasons the operator accepted are passed through
        # with --accept-recovery-reason (default cv_not_in_export); any other needs-staff-recovery holder fails.
        acc = [r for r in rep.get("accounts") or []]
        S["reconcile_accounts"]["missing"] = sum(1 for r in acc if r.get("status") == "missing")
        S["reconcile_accounts"]["accepted_recovery"] = {
            k: (v or {}).get("count", 0) for k, v in (rep.get("accepted_recovery") or {}).items()
        }
        ev["gates"][f"{s}_accounts_present"] = accounts_gate(code, rep)
    if a.remote_d1:
        ev["remote_d1"] = remote_phase(
            run, present, {t: n for t, (n, _) in second.items()}, a.remote_account
        )
        ev["gates"]["remote_d1_counts_match"] = (
            ev["remote_d1"].get("counts_match") is True
        )
        ev["gates"]["remote_restore_counts_match"] = (
            ev["remote_d1"].get("restore_counts_match") is True
        )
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


def accounts_gate(code: int, rep: dict) -> bool:
    """The rehearsal's accounts gate: reconcile_accounts exited 0 AND its report lists holders, none missing."""
    acc = rep.get("accounts") or []
    return code == 0 and bool(acc) and not any(r.get("status") == "missing" for r in acc)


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
