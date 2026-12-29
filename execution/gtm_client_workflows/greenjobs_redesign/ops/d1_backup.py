"""GreenJobs daily D1 backup to GreenJobs' own R2 bucket (dry-run by default).

description: Exports the live D1 database (`wrangler d1 export --remote`),
  records the row count of every user table that exists in the LIVE database
  (listed from sqlite_master at run time; the schema list only sets a floor),
  gzips the dump and uploads it to R2. Below 85% of wrangler's 300 MiB `r2 object put`
  limit it is one object, d1/<YYYY-MM-DD>.sql.gz, as before. From 85% up it is split into
  fixed-size parts (d1/<date>.sql.gz.<sha12>.part-NNNN-of-MMMM, 100 MiB each), every part is
  read back and its sha256 compared, then d1/<date>.sql.gz.manifest.json (part names, sizes,
  per-part sha256, whole-file sha256, row counts) is written last and read back; a backup
  without its manifest is not a backup. Never truncates: over the split capacity
  (MAX_PARTS parts) nothing is uploaded and the run fails. A run also exits 1 ("degraded",
  the backup is stored) when the split upload had to fall back to one object or the size is
  within the margin of the split capacity. Appends a backup_log row (key, bytes + sha256 of
  the whole .gz, raw_bytes, counts, and for a split upload manifest_key/manifest_sha256/parts).
  Idempotent: a day that already has a good live backup (.sql.gz or a legacy
  .sql) is skipped. Dry-run prints the commands and writes nothing remote. Backup age
  is graded by metrics.py (B1); the quarterly restore drill is
  d1_restore_drill.py (B2). Sold as part of the maintenance service (P8).
  Production is addressed through [env.production] of platform_worker/wrangler.toml, and a live run first
  requires that `wrangler d1 list` gives the database exactly the id pinned in deploy/environments.json (d1_id);
  a missing, doubled or different id fails before anything is read. Live runs back up production only.
inputs: [--live] [--db greenjobs] [--bucket env GJ_BACKUP_BUCKET|greenjobs-backups] [--state-dir DIR] [--date YYYY-MM-DD]
  env (optional): GJ_BACKUP_PART_BYTES (default 104857600), GJ_BACKUP_LIMIT_MARGIN (default 0.15: split, and alert,
    within 15% of a hard limit)
  env (live): CLOUDFLARE_ACCOUNT_ID and a Cloudflare token: the first usable of CLOUDFLARE_API_TOKEN,
    GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B (placeholders skipped; common.cf_token), pinned into wrangler's env
outputs: <state>/backup_log.jsonl, <state>/cost_ledger.jsonl (live), R2 object <bucket>/d1/<date>.sql.gz or its
  parts + manifest (live); exit 0 ok/skipped, 1 failed or degraded (fail loud: a missed backup is a missed deliverable)
Schedule: daily, outside 09:00-17:00 UTC.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent))  # dpa_guard

import common as C
import dpa_guard

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # cloud sessions carry env vars only
    pass

SCHEMA = C.MIGRATION / "d1" / "schema.sql"
WRANGLER = ["npx", "--no-install", "--prefix=execution/gtm_client_workflows/greenjobs_redesign/platform_worker", "wrangler"]  # pinned (package-lock.json)
WORKER_DIR = Path(__file__).resolve().parent.parent / "platform_worker"
ENVIRONMENTS = Path(__file__).resolve().parent.parent / "deploy" / "environments.json"  # d1_id: the pinned database ids
Runner = Callable[[list[str]], tuple[int, str]]


def tables(schema: Path = SCHEMA) -> list[str]:
    """Tables the schema creates (the source of truth; never a copied list)."""
    return re.findall(
        r"CREATE TABLE IF NOT EXISTS (\w+)", schema.read_text(encoding="utf-8")
    )


LIST_TABLES_SQL = "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
# Internal tables: D1's own (_cf_*, unreadable), SQLite's (sqlite_*), wrangler's migration ledger.
INTERNAL_TABLE = re.compile(r"^(_cf_|sqlite_)|^d1_migrations$")
SCHEMA_FLOOR = 0.5  # at least this share of the schema's tables must exist live, or the target database is wrong
SCHEMA_CEILING = 3  # at most this multiple of the schema's table count may exist live, or the target database is wrong
# wrangler 4 `r2 object put` refuses bodies over 300 MiB ("Wrangler only supports uploading files up to 300 MiB").
R2_PUT_MAX_BYTES = 300 * 1024 * 1024
# 14 Dec: the first .gz was 288,266,373 bytes = 91.6% of the limit (16 Dec: 288,315,603 = 91.7%). From this share of
# a hard limit up the dump is uploaded as parts (below), and at this share of the split capacity the run alerts.
SIZE_WARN_SHARE = 0.85
# Split upload (16 Dec): same bucket, same token, same `r2 object put`; no S3 keys and no new service. wrangler 4 has
# no multipart command, so the parts are ordinary objects and a manifest names them.
PART_BYTES = 100 * 1024 * 1024  # 33% of the put limit; today's dump is 3 parts
MAX_PARTS = 40  # ceiling: 4,000 MiB compressed, 14x the 16 Dec dump; more than that is a wrong database or a redesign
MANIFEST_VERSION = 1
MANIFEST_SUFFIX = ".manifest.json"
KEY_NOT_FOUND = re.compile(r"specified key does not exist", re.I)  # wrangler r2 object get, missing key
SHA_RE = re.compile(r"[0-9a-f]{64}")


def parse_live_tables(stdout: str, schema_names: list[str]) -> tuple[list[str], list[str]]:
    """wrangler d1 execute --json of LIST_TABLES_SQL -> (user tables that exist live, schema tables absent live).
    13 Dec: schema.sql gained job_auto_closures before prod had it; counting from the schema list made every
    nightly backup fail ("no such table") from 2 Dec. Raises CountsError on empty/unparseable output or when
    fewer than SCHEMA_FLOOR of the schema's tables exist (wrong database)."""
    i = (stdout or "").find("[")
    if i < 0:
        raise CountsError("table list: wrangler exited 0 but printed no JSON (empty or unexpected output)")
    try:
        js = json.loads(stdout[i:])
        names = sorted({str(r["name"]) for block in js for r in block.get("results", [])})
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise CountsError(f"table list: output does not parse ({type(e).__name__})") from None
    live = [n for n in names if not INTERNAL_TABLE.search(n)]
    bad = [n for n in live if not re.fullmatch(r"\w+", n)]
    if bad:
        raise CountsError(f"table list: unexpected table name(s) {bad[:3]}")
    absent = sorted(set(schema_names) - set(live))
    present = len(schema_names) - len(absent)
    if not live or present < SCHEMA_FLOOR * len(schema_names):
        raise CountsError(f"table list: only {present} of {len(schema_names)} schema tables exist live (floor "
                          f"{SCHEMA_FLOOR:.0%}); wrong database?")
    if len(live) > SCHEMA_CEILING * len(schema_names):
        extra = sorted(set(live) - set(schema_names))
        raise CountsError(f"table list: {len(live)} user tables exist live, over {SCHEMA_CEILING}x the "
                          f"{len(schema_names)} schema tables (ceiling {SCHEMA_CEILING * len(schema_names)}); "
                          f"wrong database? not in schema: {extra[:5]}")
    return live, absent


def size_warning(size: int, limit: int | None = None, share: float | None = None) -> dict[str, Any] | None:
    """{bytes, percent, limit_bytes} when an uploadable .gz is at or above `share` of `limit` (default: SIZE_WARN_SHARE
    of the put limit), else None."""
    limit = R2_PUT_MAX_BYTES if limit is None else limit
    share = SIZE_WARN_SHARE if share is None else share
    if not share * limit <= size <= limit:
        return None
    return {"bytes": size, "percent": round(100 * size / limit, 1), "limit_bytes": limit}


class ConfigError(ValueError):
    """A split-upload setting is unusable (fail loud before anything is uploaded)."""


class ManifestError(ValueError):
    """A parts manifest is missing a field, inconsistent with itself, or names an object outside the backup."""


def part_config() -> tuple[int, float]:
    """(part size in bytes, share of a hard limit from which we split / alert). Raises ConfigError when a part could
    itself come within the margin of the put limit."""
    try:
        part = int(os.environ.get("GJ_BACKUP_PART_BYTES") or PART_BYTES)
        margin = float(os.environ.get("GJ_BACKUP_LIMIT_MARGIN") or (1 - SIZE_WARN_SHARE))
    except ValueError:
        raise ConfigError("GJ_BACKUP_PART_BYTES must be an integer and GJ_BACKUP_LIMIT_MARGIN a number") from None
    if not 0 < margin <= 0.9:
        raise ConfigError(f"GJ_BACKUP_LIMIT_MARGIN must be above 0 and at most 0.9, got {margin}")
    share = 1 - margin
    if not 0 < part <= share * R2_PUT_MAX_BYTES:
        raise ConfigError(f"part size {part} bytes must be above 0 and at most {share:.0%} of the {R2_PUT_MAX_BYTES}-byte "
                          f"r2 object put limit ({int(share * R2_PUT_MAX_BYTES)})")
    return part, share


def part_key(key: str, digest: str, n: int, total: int) -> str:
    """Part names carry the whole file's sha256 prefix: a later run with other content never overwrites the parts
    an existing manifest points at; the same content gives the same names (a re-run converges)."""
    return f"{key}.{digest[:12]}.part-{n:04d}-of-{total:04d}"


def _r2(verb: str, bucket: str, key: str, file: Path) -> list[str]:
    return WRANGLER + ["r2", "object", verb, f"{bucket}/{key}", "--file", str(file), "--remote"]


def _read_back(bucket: str, key: str, size: int, digest: str, scratch: Path, runner: Runner) -> str | None:
    """Download the object just uploaded and compare size + sha256. None when it matches, else the reason."""
    scratch.unlink(missing_ok=True)
    try:
        code, out = runner(_r2("get", bucket, key, scratch))
        if code != 0:
            return f"{key}: read-back failed: {out[-200:]}"
        if not scratch.exists():
            return f"{key}: read-back wrote no file"
        got = scratch.stat().st_size
        if got != size:
            return f"{key}: read-back is {got} bytes, uploaded {size}"
        if sha256_file(scratch) != digest:
            return f"{key}: read-back sha256 differs from the uploaded part"
        return None
    finally:
        scratch.unlink(missing_ok=True)


def upload_parts(gz: Path, bucket: str, key: str, size: int, digest: str, part_bytes: int, meta: dict[str, Any],
                 runner: Runner) -> tuple[int, str, dict[str, Any]]:
    """Upload `gz` as fixed-size parts, read each one back, then write the manifest last (the commit marker) and
    read it back. Returns (0, "", {manifest_key, manifest_sha256, parts, part_bytes}) or (1, reason, {})."""
    total = -(-size // part_bytes)
    part_file, back = gz.with_name(gz.name + ".part"), gz.with_name(gz.name + ".readback")
    parts: list[dict[str, Any]] = []
    try:
        with gz.open("rb") as f:
            for n in range(1, total + 1):
                h, left = hashlib.sha256(), part_bytes
                with part_file.open("wb") as o:
                    while left and (chunk := f.read(min(1 << 20, left))):
                        o.write(chunk)
                        h.update(chunk)
                        left -= len(chunk)
                psize, pkey = part_bytes - left, part_key(key, digest, n, total)
                if psize == 0:
                    return 1, f"{pkey}: the dump ended before this part (file changed while splitting)", {}
                code, out = runner(_r2("put", bucket, pkey, part_file))
                if code != 0:
                    return 1, f"{pkey}: upload failed: {out[-200:]}", {}
                problem = _read_back(bucket, pkey, psize, h.hexdigest(), back, runner)
                if problem:
                    return 1, problem, {}
                parts.append({"n": n, "key": pkey, "bytes": psize, "sha256": h.hexdigest()})
            if f.read(1) or sum(p["bytes"] for p in parts) != size:
                return 1, f"{key}: parts hold {sum(p['bytes'] for p in parts)} bytes, the dump {size}", {}
        manifest = {"version": MANIFEST_VERSION, "key": key, "bytes": size, "sha256": digest, "part_bytes": part_bytes,
                    "parts": parts, **meta}
        body = (json.dumps(manifest, sort_keys=True, indent=1) + "\n").encode("utf-8")
        parse_manifest(body.decode("utf-8"), key)  # never publish a manifest the restore would refuse
        part_file.write_bytes(body)
        mkey, mdigest = key + MANIFEST_SUFFIX, hashlib.sha256(body).hexdigest()
        code, out = runner(_r2("put", bucket, mkey, part_file))
        if code != 0:
            return 1, f"{mkey}: upload failed: {out[-200:]}", {}
        problem = _read_back(bucket, mkey, len(body), mdigest, back, runner)
        if problem:
            return 1, problem, {}
        return 0, "", {"manifest_key": mkey, "manifest_sha256": mdigest, "parts": total, "part_bytes": part_bytes}
    except (OSError, ManifestError) as e:
        return 1, f"split upload: {type(e).__name__}: {e}", {}
    finally:
        part_file.unlink(missing_ok=True)
        back.unlink(missing_ok=True)


def parse_manifest(text: str, key: str) -> dict[str, Any]:
    """Validate a parts manifest for `key`. Every part must be named exactly as part_key() names it (nothing outside
    this backup can be pulled in), be numbered 1..N, fit under the put limit and add up to the whole. Raises
    ManifestError with the reason."""
    try:
        m = json.loads(text)
    except ValueError:
        raise ManifestError("manifest is not JSON") from None
    if not isinstance(m, dict) or m.get("version") != MANIFEST_VERSION:
        raise ManifestError(f"manifest version is not {MANIFEST_VERSION}")
    if m.get("key") != key:
        raise ManifestError(f"manifest is for {str(m.get('key'))[:80]!r}, not {key!r}")
    digest, size, parts, pb = m.get("sha256"), m.get("bytes"), m.get("parts"), m.get("part_bytes")
    ints = [size, pb]
    if not (isinstance(digest, str) and SHA_RE.fullmatch(digest)) or any(type(i) is not int or i <= 0 for i in ints):
        raise ManifestError("manifest sha256 / bytes / part_bytes missing or malformed")
    if not isinstance(parts, list) or not parts or pb > R2_PUT_MAX_BYTES or len(parts) != -(-size // pb):
        raise ManifestError(f"manifest part list does not fit {size} bytes in parts of {pb}")
    for i, p in enumerate(parts, 1):
        if not isinstance(p, dict) or p.get("n") != i or p.get("key") != part_key(key, digest, i, len(parts)):
            raise ManifestError(f"part {i}: number or object name is not this backup's")
        want = pb if i < len(parts) else size - pb * (len(parts) - 1)
        if type(p.get("bytes")) is not int or p["bytes"] != want:
            raise ManifestError(f"part {i}: size {p.get('bytes')!r} is not the expected {want}")
        if not (isinstance(p.get("sha256"), str) and SHA_RE.fullmatch(p["sha256"])):
            raise ManifestError(f"part {i}: sha256 missing or malformed")
    return m


def fetch_backup(bucket: str, key: str, dest: Path, runner: Runner,
                 expect_sha256: str | None = None) -> tuple[int, str, dict[str, Any]]:
    """Download backup `key` to `dest`: the single object when it exists (every backup before 16 Dec and every small
    one), else the parts its manifest names, each checked against its size and sha256, reassembled in order and
    checked against the whole-file sha256. `expect_sha256` (the backup_log row or the backup run's log line) is
    checked in both cases. Returns (0, "", {source, bytes, sha256, ...}) or (non-zero, reason, {})."""
    code, out = runner(_r2("get", bucket, key, dest))
    if code == 0:
        digest = sha256_file(dest)
        if expect_sha256 and digest != expect_sha256:
            return 1, f"{key}: sha256 of the downloaded object differs from the recorded one", {}
        return 0, "", {"source": "single", "bytes": dest.stat().st_size, "sha256": digest}
    if not KEY_NOT_FOUND.search(out or ""):
        return code, out, {}
    mfile, pfile = dest.with_name(dest.name + ".manifest"), dest.with_name(dest.name + ".part")
    try:
        code, out = runner(_r2("get", bucket, key + MANIFEST_SUFFIX, mfile))
        if code != 0:
            return code, f"{key}: no single object and no manifest: {out[-200:]}", {}
        body = mfile.read_bytes()
        m = parse_manifest(body.decode("utf-8", errors="replace"), key)
        if expect_sha256 and m["sha256"] != expect_sha256:
            return 1, f"{key}: manifest sha256 differs from the recorded one", {}
        whole = hashlib.sha256()
        with dest.open("wb") as o:
            for p in m["parts"]:
                pfile.unlink(missing_ok=True)
                code, out = runner(_r2("get", bucket, p["key"], pfile))
                if code != 0 or not pfile.exists():
                    return code or 1, f"part {p['n']} of {len(m['parts'])} missing or unreadable: {out[-200:]}", {}
                if pfile.stat().st_size != p["bytes"]:
                    return 1, f"part {p['n']}: {pfile.stat().st_size} bytes, manifest says {p['bytes']}", {}
                h = hashlib.sha256()
                with pfile.open("rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                        whole.update(chunk)
                        o.write(chunk)
                if h.hexdigest() != p["sha256"]:
                    return 1, f"part {p['n']}: sha256 differs from the manifest", {}
        if whole.hexdigest() != m["sha256"] or dest.stat().st_size != m["bytes"]:
            return 1, f"{key}: reassembled file does not match the manifest's whole-file sha256 / size", {}
        return 0, "", {"source": "parts", "bytes": m["bytes"], "sha256": m["sha256"], "parts": len(m["parts"]),
                       "manifest_sha256": hashlib.sha256(body).hexdigest(), "counts": m.get("counts")}
    except (OSError, ManifestError) as e:
        return 1, f"{key}: {type(e).__name__}: {e}", {}
    finally:
        mfile.unlink(missing_ok=True)
        pfile.unlink(missing_ok=True)


def gzip_file(src: Path, dst: Path) -> None:
    """Deterministic gzip (mtime 0, no file name in the header): the same dump gives the same sha256."""
    with src.open("rb") as fi, dst.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                                    compresslevel=6, mtime=0) as fo:
        shutil.copyfileobj(fi, fo, 1 << 20)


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
        check=False,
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
        import boto3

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


def production_env() -> dict[str, Any]:
    """The production entry of environments.json ({} when it cannot be read: the identity check then fails)."""
    try:
        env = json.loads(ENVIRONMENTS.read_text(encoding="utf-8"))["envs"]["production"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"environments.json: production entry unreadable ({type(e).__name__})", file=sys.stderr)
        return {}
    return env if isinstance(env, dict) else {}


def identity_problem(db: str, env: dict[str, Any], runner: Runner) -> str | None:
    """None when wrangler reports exactly one database named `db` and its id is production's pinned d1_id, else the
    reason. A name alone is not an identity: on 28 Dec a step that used only the name wrote to the wrong staging database."""
    head = "production database id"
    if not env.get("d1_id") or db != env.get("d1"):
        return f"{head}: {db!r} is not the pinned production database of environments.json (d1 / d1_id); not backed up"
    code, out = runner(WRANGLER + ["d1", "list", "--json"])
    if code != 0:
        return f"{head}: wrangler d1 list failed: {out[-300:]}"
    try:
        rows = json.loads(out[max(out.find("["), 0):])
    except ValueError:
        rows = None
    if not isinstance(rows, list):
        return f"{head}: wrangler d1 list output is unreadable"
    ids = [r.get("uuid") for r in rows if isinstance(r, dict) and r.get("name") == db]
    if len(ids) != 1:
        return f"{head}: wrangler reports {len(ids)} databases named {db!r}, expected exactly 1"
    if ids[0] != env["d1_id"]:
        return f"{head}: {db!r} is {ids[0]}, pinned {env['d1_id']}"
    return None


def already_done(log: Path, key: str) -> bool:
    """A good live row for this key, or for the same day's legacy uncompressed key (d1/<date>.sql)."""
    keys = {key, key.removesuffix(".gz")}
    return any(
        r.get("key") in keys and r.get("ok") is True and r.get("mode") == "live"
        for r in C.read_jsonl(log)
    )


def backup(
    state: Path, date: str, db: str, bucket: str, live: bool, runner: Runner = run_cmd
) -> dict[str, Any]:
    log = Path(state) / "backup_log.jsonl"
    key = f"d1/{date}.sql.gz"
    schema_names = tables()
    with dpa_guard.RunDir() as td:  # DPA 8.2: gj_run_ folder, deleted on every exit, logged
        dump = Path(td) / f"{date}.sql"
        gz = Path(td) / f"{date}.sql.gz"
        env = production_env()
        # through the production section, wrangler takes the id from the config, not from a lookup by name
        target = (["--env", env["wrangler_env"], "--config", str(WORKER_DIR / "wrangler.toml")]
                  if env.get("wrangler_env") and db == env.get("d1") else [])
        execute = WRANGLER + ["d1", "execute", db, "--remote", *target, "--json", "--command"]
        cmds = {
            "tables": execute + [LIST_TABLES_SQL],
            # dry-run shows the schema tables; live counts the tables the "tables" step finds
            "counts": execute + [count_sql(schema_names)],
            "export": WRANGLER
            + ["d1", "export", db, "--remote", *target, "--output", str(dump)],
            "upload": WRANGLER
            + [
                "r2",
                "object",
                "put",
                f"{bucket}/{key}",
                "--file",
                str(gz),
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
                "upload_plan": (f"one object below {SIZE_WARN_SHARE:.0%} of {R2_PUT_MAX_BYTES} bytes; from there up "
                                f"parts of {PART_BYTES} bytes ({key}.<sha12>.part-NNNN-of-MMMM, each read back) and "
                                f"{key}{MANIFEST_SUFFIX} last; at most {MAX_PARTS} parts"),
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
        wrong_db = identity_problem(db, env, runner)
        code, out = (1, wrong_db) if wrong_db else runner(cmds["tables"])
        counts: dict[str, int] = {}
        absent: list[str] = []
        if code == 0:
            try:
                live_names, absent = parse_live_tables(out, schema_names)
                code, out = runner(execute + [count_sql(live_names)])
                if code == 0:
                    counts = parse_counts(out)
                    if set(counts) != set(live_names):
                        raise CountsError(f"row counts: {len(set(live_names) - set(counts))} live table(s) missing")
            except CountsError as e:
                code, out = 1, str(e)  # fail loud: recorded as a failed backup, no export, no upload
        if code == 0:
            code, out = runner(cmds["export"])
        if code == 0 and (not dump.exists() or dump.stat().st_size == 0):
            code, out = 1, "export produced no file"
        warn = None
        if code == 0:
            try:
                raw_size = dump.stat().st_size
                gzip_file(dump, gz)
                dump.unlink()  # the raw dump is the largest file on disk; only the .gz is uploaded
                size, digest = gz.stat().st_size, sha256_file(gz)
            except OSError as e:  # disk full, permissions: a failed backup with a log row, never a bare traceback
                code, out = 1, f"gzip/cleanup of the export failed: {type(e).__name__}: {e}"
        split: dict[str, Any] = {}
        degraded: list[str] = []
        if code == 0:
            try:
                part_bytes, share = part_config()
                capacity = part_bytes * MAX_PARTS
            except ConfigError as e:
                code, out = 1, f"split upload settings: {e}; not uploaded"
        if code == 0:
            if size > capacity:
                code, out = 1, (f"compressed dump is {size} bytes (raw {raw_size}), over the split-upload capacity of "
                                f"{capacity} bytes ({MAX_PARTS} parts of {part_bytes}; one part must stay under the "
                                f"wrangler r2 object put limit of 300 MiB); not uploaded")
            elif size < share * R2_PUT_MAX_BYTES:
                code, out = runner(cmds["upload"])  # the single-object path, unchanged
            else:
                meta = {"db": db, "raw_bytes": raw_size, "compression": "gzip", "counts": counts,
                        "schema_tables_absent": absent}
                code, out, split = upload_parts(gz, bucket, key, size, digest, part_bytes, meta, runner)
                if code != 0 and size <= R2_PUT_MAX_BYTES:
                    # keep the mechanism that worked until today: store one object, and say so loudly (exit 1)
                    degraded.append(f"split upload failed ({dpa_guard.scrub(out[-300:])}); stored as one object")
                    code, out = runner(cmds["upload"])
                warn = size_warning(size, capacity, share)
                if warn and code == 0:
                    degraded.append(f"backup .gz is {size} bytes = {warn['percent']}% of the {capacity}-byte split "
                                    f"capacity (alert from {share:.0%}); raise MAX_PARTS or change the backup method")
        ok = code == 0
        off = offsite_copy(gz, key, digest, size, runner=runner, db=db) if ok else {}
        row = {
            "at": C.now_iso(),
            "mode": "live",
            "key": key,
            "ok": ok,
            "bucket": bucket,
            "db": db,
        }
        if warn:
            row["size_warning"] = warn
        if ok:
            row.update({"bytes": size, "sha256": digest, "raw_bytes": raw_size, "compression": "gzip",
                        "counts": counts, "schema_tables_absent": absent, "upload": "parts" if split else "single",
                        **split, **off})
            if degraded:
                row["degraded"] = "; ".join(degraded)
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
    if r["status"] == "ok":  # the checksum outlives the runner in the job log (CI state is not kept between runs)
        print(f"  bytes={r['bytes']} sha256={r['sha256']} upload={r['upload']}"
              + (f" parts={r['parts']} part_bytes={r['part_bytes']} manifest={r['manifest_key']} "
                 f"manifest_sha256={r['manifest_sha256']}" if r["upload"] == "parts" else ""))
    if r["status"] == "dry_run":
        print("\n".join("  " + c for c in r["commands"]))
        print("  plan: " + r["upload_plan"])
    if r.get("degraded"):  # the backup is stored, but the run must alert: exit 1 fires the workflow's failure step
        prefix = "::error::" if os.environ.get("GITHUB_ACTIONS") == "true" else ""
        print(f"{prefix}backup DEGRADED: {r['degraded']}")
        return 1
    return 1 if r["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
