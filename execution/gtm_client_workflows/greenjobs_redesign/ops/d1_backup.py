"""GreenJobs daily D1 backup to GreenJobs' own R2 bucket (dry-run by default).

description: Exports the live D1 database (`wrangler d1 export --remote`),
  records the row count of every table the schema defines, uploads the dump
  to R2 as d1/<YYYY-MM-DD>.sql and appends a backup_log row (key, bytes,
  sha256, counts). Idempotent: a day that already has a good live backup is
  skipped. Dry-run prints the commands and writes nothing remote. Backup age
  is graded by metrics.py (B1); the quarterly restore drill is
  d1_restore_drill.py (B2). Sold as part of the maintenance service (P8).
inputs: [--live] [--db greenjobs] [--bucket env GJ_BACKUP_BUCKET|greenjobs-backups] [--state-dir DIR] [--date YYYY-MM-DD]
  env (live): CLOUDFLARE_ACCOUNT_ID and a Cloudflare token: the first usable of CLOUDFLARE_API_TOKEN,
    GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B (placeholders skipped; common.cf_token), pinned into wrangler's env
outputs: <state>/backup_log.jsonl, <state>/cost_ledger.jsonl (live), R2 object <bucket>/d1/<date>.sql (live);
  exit 0 ok/skipped, 1 failed (fail loud: a missed backup is a missed deliverable)
Schedule: daily, outside 09:00-17:00 UTC.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))  # dpa_guard

import common as C  # noqa: E402
import dpa_guard  # noqa: E402

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # cloud sessions carry env vars only
    pass

SCHEMA = C.MIGRATION / "d1" / "schema.sql"
WRANGLER = ["npx", "--no-install", "--prefix=execution/gtm_client_workflows/greenjobs_redesign/platform_worker", "wrangler"]  # pinned (package-lock.json)
Runner = Callable[[list[str]], tuple[int, str]]


def tables(schema: Path = SCHEMA) -> list[str]:
    """Tables the schema creates (the source of truth; never a copied list)."""
    return re.findall(
        r"CREATE TABLE IF NOT EXISTS (\w+)", schema.read_text(encoding="utf-8")
    )


COUNT_TERMS_PER_SELECT = 4  # D1 refuses a long compound SELECT ("too many terms", SQLITE_ERROR 7500; first live run 28 Nov)


def count_sql(names: list[str]) -> str:
    """Row counts of every table as several short statements (one result block each; parse_counts merges them)."""
    parts = [f"SELECT '{t}' AS t, count(*) AS n FROM {t}" for t in names]
    return "; ".join(
        " UNION ALL ".join(parts[i : i + COUNT_TERMS_PER_SELECT])
        for i in range(0, len(parts), COUNT_TERMS_PER_SELECT)
    )


class CountsError(ValueError):
    """The row-count query answered but its output is empty or not the JSON we expect (fail loud)."""


def parse_counts(stdout: str) -> dict[str, int]:
    """wrangler d1 execute --json -> [{"results": [{"t":..,"n":..}], ...}]. Raises CountsError, never a bare
    ValueError, when the output is empty or does not parse: a backup with no counts is a failed backup."""
    i = (stdout or "").find("[")
    if i < 0:
        raise CountsError("row counts: wrangler exited 0 but printed no JSON (empty or unexpected output)")
    try:
        js = json.loads(stdout[i:])
        rows = [r for block in js for r in block.get("results", [])]
        counts = {r["t"]: int(r["n"]) for r in rows}
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise CountsError(f"row counts: output does not parse ({type(e).__name__})") from None
    if not counts:
        raise CountsError("row counts: the query returned no rows")
    return counts


def run_cmd(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    return p.returncode, p.stdout + ("\n" + p.stderr if p.returncode else "")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


OFFSITE_REGION = "eu-west-1"
OFFSITE_DEFAULT_BUCKET = "greenjobs-d1-offsite-eu"
# DPA (Schedule 2/3, clause 4): the operator's AWS account is not a listed sub-processor. A dump of a database that
# holds member data (anything but *-staging) goes offsite only once the Controller's written approval is recorded here.
OFFSITE_APPROVAL = Path(__file__).resolve().parent / "dpa_offsite_approval.json"


def offsite_approved(db: str, approval: Path = OFFSITE_APPROVAL) -> tuple[bool, str]:
    if db.endswith("-staging"):
        return True, "staging (test data only)"
    try:
        rec = json.loads(approval.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"dpa: no approval record ({type(e).__name__})"
    if rec.get("approved") is True and rec.get("approved_by") and rec.get("evidence"):
        return True, f"dpa: approved by {rec['approved_by']} ({rec['evidence']})"
    return False, "dpa: Controller approval for the AWS sub-processor not recorded"


def _s3_client():  # boto3 if present, else None (caller falls back to the aws CLI)
    try:
        import boto3  # noqa: PLC0415

        return boto3.client("s3", region_name=OFFSITE_REGION)
    except ImportError:
        return None


def offsite_copy(dump: Path, key: str, digest: str, size: int, client: Any = None, runner: Runner = run_cmd,
                 db: str = "greenjobs", approval: Path = OFFSITE_APPROVAL) -> dict[str, Any]:
    """Second copy of the export on AWS S3 (outside Cloudflare). Skips with a printed line when keys are absent or
    the DPA approval for a member-data database is not recorded; verifies by HEAD (size + sha256 metadata).
    Returns {"offsite": "skipped"|"ok"|"failed", ...}; never raises."""
    bucket = os.environ.get("GREENJOBS_OFFSITE_BUCKET", OFFSITE_DEFAULT_BUCKET)
    allowed, why = offsite_approved(db, approval)
    if not allowed:
        print(f"offsite: skipped ({why})")
        return {"offsite": "skipped", "offsite_reason": why}
    if client is None and not (os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY")):
        print("offsite: skipped (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY not set)")
        return {"offsite": "skipped", "offsite_reason": "no aws env"}
    try:
        client = client or _s3_client()
        if client is not None:
            client.put_object(Bucket=bucket, Key=key, Body=dump.read_bytes(), Metadata={"sha256": digest}, ServerSideEncryption="AES256")
            h = client.head_object(Bucket=bucket, Key=key)
            got, meta = int(h["ContentLength"]), (h.get("Metadata") or {}).get("sha256")
        else:
            code, out = runner(["aws", "s3api", "put-object", "--bucket", bucket, "--key", key, "--body", str(dump),
                                "--metadata", f"sha256={digest}", "--region", OFFSITE_REGION])
            if code:
                raise RuntimeError(out[-200:])
            code, out = runner(["aws", "s3api", "head-object", "--bucket", bucket, "--key", key, "--region", OFFSITE_REGION])
            if code:
                raise RuntimeError(out[-200:])
            h = json.loads(out[out.find("{"):])
            got, meta = int(h["ContentLength"]), (h.get("Metadata") or {}).get("sha256")
        if got != size or meta != digest:
            raise RuntimeError(f"verify mismatch (size {got} vs {size}, sha256 match {meta == digest})")
    except Exception as e:  # noqa: BLE001  (fail loud in the log row; the R2 backup stands)
        msg = dpa_guard.scrub(f"{type(e).__name__}: {e}"[:300])
        print(f"offsite: FAILED {msg}")
        return {"offsite": "failed", "offsite_error": msg}
    print(f"offsite: ok s3://{bucket}/{key} ({size} bytes)")
    return {"offsite": "ok", "offsite_bucket": bucket}


def already_done(log: Path, key: str) -> bool:
    return any(
        r.get("key") == key and r.get("ok") is True and r.get("mode") == "live"
        for r in C.read_jsonl(log)
    )


def backup(
    state: Path, date: str, db: str, bucket: str, live: bool, runner: Runner = run_cmd
) -> dict[str, Any]:
    log = Path(state) / "backup_log.jsonl"
    key = f"d1/{date}.sql"
    names = tables()
    with dpa_guard.RunDir() as td:  # DPA 8.2: gj_run_ folder, deleted on every exit, logged
        dump = Path(td) / f"{date}.sql"
        cmds = {
            "export": WRANGLER
            + ["d1", "export", db, "--remote", "--output", str(dump)],
            "counts": WRANGLER
            + [
                "d1",
                "execute",
                db,
                "--remote",
                "--json",
                "--command",
                count_sql(names),
            ],
            "upload": WRANGLER
            + [
                "r2",
                "object",
                "put",
                f"{bucket}/{key}",
                "--file",
                str(dump),
                "--remote",
            ],
        }
        if not live:
            row = {
                "at": C.now_iso(),
                "mode": "dry_run",
                "key": key,
                "ok": None,
                "commands": [" ".join(c) for c in cmds.values()],
                "spend_usd": 0.00,
            }
            C.append_jsonl(log, row)
            return {"status": "dry_run", **row}
        if already_done(log, key):
            return {"status": "skipped", "key": key}
        missing = [] if os.environ.get("CLOUDFLARE_ACCOUNT_ID") else ["CLOUDFLARE_ACCOUNT_ID"]
        try:
            # wrangler children inherit os.environ: pin the resolved token so a "proxy-injected" placeholder never
            # reaches Cloudflare (the proxy stopped injecting on 30 Nov).
            os.environ["CLOUDFLARE_API_TOKEN"] = C.cf_token()
        except C.CfTokenError:
            missing.insert(0, "CLOUDFLARE_API_TOKEN (or GREENJOBS_CF_TOKEN / GREENJOBS_CF_TOKEN_B)")
        if missing:
            row = {
                "at": C.now_iso(),
                "mode": "live",
                "key": key,
                "ok": False,
                "error": f"missing env {', '.join(missing)}",
            }
            C.append_jsonl(log, row)
            return {"status": "failed", **row}
        # Counts first, export second: rows written between the two make the dump >= counts, which the drill accepts.
        code, out = runner(cmds["counts"])
        counts: dict[str, int] = {}
        if code == 0:
            try:
                counts = parse_counts(out)
            except CountsError as e:
                code, out = 1, str(e)  # fail loud: recorded as a failed backup, no export, no upload
        if code == 0:
            code, out = runner(cmds["export"])
        if code == 0 and (not dump.exists() or dump.stat().st_size == 0):
            code, out = 1, "export produced no file"
        if code == 0:
            size, digest = dump.stat().st_size, sha256_file(dump)
            code, out = runner(cmds["upload"])
        ok = code == 0
        off = offsite_copy(dump, key, digest, size, runner=runner, db=db) if ok else {}
        row = {
            "at": C.now_iso(),
            "mode": "live",
            "key": key,
            "ok": ok,
            "bucket": bucket,
            "db": db,
        }
        if ok:
            row.update({"bytes": size, "sha256": digest, "counts": counts, **off})
            C.append_jsonl(
                Path(state) / "cost_ledger.jsonl",
                {
                    "at": row["at"],
                    "service": "cloudflare-r2",
                    "units": size,
                    "unit": "bytes",
                    "cost_usd": 0.00,
                    "key": key,
                },
            )
        else:
            row["error"] = dpa_guard.scrub(out[-500:])
        C.append_jsonl(log, row)
        return {"status": "ok" if ok else "failed", **row}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--db", default="greenjobs")
    ap.add_argument(
        "--bucket", default=os.environ.get("GJ_BACKUP_BUCKET", "greenjobs-backups")
    )
    ap.add_argument("--state-dir", type=Path, default=C.STATE_DIR)
    ap.add_argument("--date", default=C.now_iso()[:10])
    a = ap.parse_args(argv)
    r = backup(a.state_dir, a.date, a.db, a.bucket, a.live)
    print(
        f"backup {r['status']}: {r.get('key')}"
        + (f" ({r.get('error')})" if r.get("error") else "")
    )
    if r["status"] == "dry_run":
        print("\n".join("  " + c for c in r["commands"]))
    return 1 if r["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
