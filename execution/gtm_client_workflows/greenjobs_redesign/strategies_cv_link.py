"""Link the Strategies CV exports (archived in R2 by strategies_cv_fetch.py) to GreenJobs candidate accounts.

Directive: directives/gtm_client_workflows/strategies_cv_link.md

For one site, every archived zip file `Cands/CV_<n>.<ext>` (archive bucket, `<prefix>/<site>/_unmatched/<hash><ext>`)
is mapped to the candidate account whose account_sources row has (site, kind='candidate', source_id=n):
  * the file named in account_sources.cv_filename is the account's CURRENT CV, the other files of n are PREVIOUS;
  * an account whose recorded file is not in the export gets its best other file as current (`current_fallback`);
  * the bytes are copied to the production CV bucket (Cloudflare REST, key accounts/<id>/cv/import-<sha16>.<ext>)
    and one account_cvs row (origin 'import') is inserted per stored file;
  * a file that is not PDF/DOC/DOCX by its bytes is converted to PDF (LibreOffice headless) before storing;
  * a file that cannot be mapped is listed in the report with its reason (counts + internal ids only, no names).

Idempotent: a stored key already in account_cvs is skipped; every INSERT is guarded by NOT EXISTS (store_key) and by
(account_id, origin='import', sha256). Re-running converges; a second run reports 0 linked.
Sandboxed: dry run by default (reads only, writes nothing anywhere); --live writes R2 + D1.

Usage:
  python3 strategies_cv_link.py --site ie --names names_ie.json [--live] [--limit N] [--workers 12] --report out.json
  python3 strategies_cv_link.py --site ie --verify --report verify.json     # D1 rows <-> R2 listing, sizes, sha sample

--names: JSON {archive rel path -> original zip file name}, written by the fetch step (the archive hashes the name).
Env: CLOUDFLARE_ACCOUNT_ID, R2_BUCKET/R2_ACCESS_KEY_ID/R2_SECRET_ACCESS_KEY (archive, read), one of
GREENJOBS_CF_TOKEN / CLOUDFLARE_API_TOKEN / GREENJOBS_CF_TOKEN_B (D1 + R2 REST on the production account).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import strategies_export_bot as bot  # noqa: E402  (R2 archive client, Out redaction)
from accounts_import import (
    cv_kind,
)  # noqa: E402  (same magic-byte rule as the import and the worker)

TARGETS = {  # wrangler.toml: [[d1_databases]] / [[r2_buckets]] CVS binding per environment
    "production": ("80afd052-3b92-419e-8ad9-b5b3d8fc445b", "greenjobs-cvs"),
    "staging": ("0fdfac64-cd0f-47f0-b59e-9ada16d6ec21", "greenjobs-cvs-staging"),
}
DB_ID, CV_BUCKET = TARGETS["staging"]  # set by --target in main()
TOKENS = ["GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"]
NAME = re.compile(r"^CV_(\d+)\.([A-Za-z0-9]+)$")
CT = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
PREF = {"pdf": 0, "docx": 1, "doc": 2}
SQL_BATCH = 40
TRIES = 10  # ~5 min of capped backoff: production R2/D1 throttles longer than staging (2026-12-08: 29 failed at 6 tries)


class Fail(Exception):
    pass


def L(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


class CF:
    """Cloudflare REST for D1 queries and R2 objects on the production account; rotates tokens, retries 429/5xx."""

    def __init__(self, out: bot.Out) -> None:
        self.acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
        self.toks = [out.secret(os.environ[t]) for t in TOKENS if os.environ.get(t)]
        if not self.toks:
            raise SystemExit(
                "no Cloudflare API token in env (" + ", ".join(TOKENS) + ")"
            )
        self._rr = itertools.cycle(range(len(self.toks)))
        self._lock = threading.Lock()
        self.base = f"https://api.cloudflare.com/client/v4/accounts/{self.acct}"
        self.calls = collections.Counter()
        self._local = threading.local()  # one keep-alive Session per worker thread (0.80 s -> 0.43 s per call, 2026-12-08)

    def _sess(self) -> requests.Session:
        s = getattr(self._local, "s", None)
        if s is None:
            s = self._local.s = requests.Session()
        return s

    def _tok(self) -> str:
        with self._lock:
            return self.toks[next(self._rr)]

    def req(self, method: str, url: str, ok=(200,), **kw) -> requests.Response:
        last = None
        extra = kw.pop("headers", {})  # popped once: a retry after 429 keeps Content-Type
        for i in range(TRIES):
            try:
                r = self._sess().request(
                    method,
                    url,
                    headers={
                        "Authorization": "Bearer " + self._tok(),
                        **extra,
                    },
                    timeout=180,
                    **kw,
                )
                self.calls[(method, r.status_code)] += 1
                if r.status_code in ok:
                    return r
                last = f"HTTP {r.status_code}"
                if r.status_code == 429 or r.status_code >= 500:
                    time.sleep(min(60, 2**i + random.random()))
                    continue
                raise Fail(f"{method} {last}: {r.text[:200]}")
            except requests.RequestException as e:
                last = type(e).__name__
                time.sleep(2**i)
        raise Fail(f"{method} failed after {TRIES} tries: {last}")

    def d1(self, sql: str, params: list | None = None) -> list[list[dict]]:
        r = self.req(
            "POST",
            f"{self.base}/d1/database/{DB_ID}/query",
            json={"sql": sql, "params": params or []},
        )
        body = r.json()
        if not body.get("success"):
            raise Fail("D1 error: " + json.dumps(body.get("errors"))[:300])
        return [x.get("results") or [] for x in body["result"]]

    def rows(self, sql: str, page: int = 20000) -> list[dict]:
        out, off = [], 0
        while True:
            got = self.d1(f"{sql} LIMIT {page} OFFSET {off}")[0]
            out += got
            if len(got) < page:
                return out
            off += page

    def put(self, key: str, data: bytes, ctype: str) -> None:
        self.req(
            "PUT",
            f"{self.base}/r2/buckets/{CV_BUCKET}/objects/{quote(key, safe='/:')}",
            data=data,
            headers={"Content-Type": ctype},
        )

    def get(self, key: str) -> bytes | None:
        r = self.req(
            "GET",
            f"{self.base}/r2/buckets/{CV_BUCKET}/objects/{quote(key, safe='/:')}",
            ok=(200, 404),
        )
        return None if r.status_code == 404 else r.content

    def list(self, prefix: str) -> dict[str, int]:
        out, cursor = {}, None
        while True:
            params = {"prefix": prefix, "per_page": 1000}
            if cursor:
                params["cursor"] = cursor
            b = self.req(
                "GET", f"{self.base}/r2/buckets/{CV_BUCKET}/objects", params=params
            ).json()
            for o in b.get("result") or []:
                out[o["key"]] = int(o["size"])
            cursor = (b.get("result_info") or {}).get("cursor")
            if not cursor or not (b.get("result_info") or {}).get("is_truncated", True):
                return out


def salvage(data: bytes, src_ext: str) -> tuple[bytes, str, str | None]:
    """Repair what the export mangled before conversion. Returns (bytes, ext for LibreOffice, unreadable_reason).

    Seen in 5104.zip: a real PDF behind a junk prefix; LaTeX/plain text saved as .pdf; Microsoft RMS-encrypted
    .docx (MSMAMARPCRYPT, needs the sender's tenant key); a 162-byte fragment."""
    if b"MSMAMARPCRYPT" in data[:64]:
        return data, src_ext, "encrypted by Microsoft rights management (MSMAMARPCRYPT header); unreadable without the sender's key"
    i = data.find(b"%PDF-", 0, 4096)
    if i > 0 and b"endobj" in data[i:]:  # junk prefix (5105: 22 bytes of text before %PDF-, no %%EOF; pdftotext reads 350 words)
        return data[i:], "pdf", None
    if data and sum(32 <= c < 127 or c in (9, 10, 13) for c in data[:65536]) / min(len(data), 65536) >= 0.95:
        head = data[:16].lstrip().lower()
        if head.startswith(b"{\\rtf"):
            gap = data.count(b"{") - data.count(b"}")  # truncated export: close the groups so the text survives
            return (data + b"}" * gap if gap > 0 else data), "rtf", None
        if head.startswith((b"<!doctype html", b"<html")):
            return data, "html", None
        return data, "txt", None
    if len(data) < 1024 and not cv_kind(data):
        return data, src_ext, f"{len(data)}-byte fragment with no document signature"
    return data, src_ext, None


def unconvertible(data: bytes) -> str | None:
    """Why a file that LibreOffice could not convert is not a document (evidence string), or None if unknown.

    Seen in 5105: a Windows executable saved as .doc, zero-filled and signature-less blobs, an XPS document as .docx."""
    if data[:2] == b"MZ":
        return "Windows executable (MZ header), not a document; never stored"
    if data and data.count(0) / len(data) >= 0.5:
        return f"{data.count(0) * 100 // len(data)}% zero bytes, no document content"
    if data[:4] == b"PK\x03\x04" and b"FixedDocumentSequence" in data:
        return "XPS document (FixedDocumentSequence), no XPS converter in this pipeline"
    sigs = (b"%PDF-", b"\xd0\xcf\x11\xe0", b"PK\x03\x04", b"{\\rtf", b"<html", b"<!DOCTYPE", b"\xdb\xa5")
    if not any(x in data[:4096] for x in sigs):
        return f"no document signature (first bytes {data[:8].hex()})"
    return None


def to_pdf(data: bytes, src_ext: str, work: Path) -> bytes | None:
    """LibreOffice headless conversion; one profile dir per thread (parallel soffice shares nothing)."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    d = Path(tempfile.mkdtemp(dir=work))
    try:
        src = d / f"in.{re.sub(r'[^a-z0-9]', '', src_ext.lower()) or 'bin'}"
        (d / "out").mkdir()  # separate outdir: a .pdf input must never be its own output
        src.write_bytes(data)
        prof = work / f"lo_{threading.get_ident()}"
        subprocess.run(
            [
                soffice,
                f"-env:UserInstallation=file://{prof}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(d / "out"),
                str(src),
            ],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        pdf = d / "out" / "in.pdf"
        if pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-":
            return pdf.read_bytes()
        return None
    except subprocess.TimeoutExpired:
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def build_plan(
    site: str, names: dict[str, str], archive: dict[str, int], cands: list[dict]
) -> tuple[dict, list[dict]]:
    """-> ({account_id: [file recs ordered previous..current]}, unmatched recs). Pure; no I/O."""
    by = {str(r["source_id"]): r for r in cands}
    unmatched, per = [], collections.defaultdict(list)
    for rel in sorted(archive):
        name = names.get(rel)
        rec = {"rel": rel, "bytes": archive[rel]}
        m = NAME.match(name or "")
        if name is None:
            rec["reason"] = "no_name_in_names_map"
        elif not m:
            rec["reason"] = "name_not_CV_n"
        elif m.group(1) not in by:
            rec["reason"] = "no_candidate_account_for_id"
            rec["sid"] = m.group(1)
        elif (by[m.group(1)]["status"] or "deleted") == "deleted":
            rec["reason"] = "account_deleted"
            rec["sid"] = m.group(1)
        else:
            src = by[m.group(1)]
            rec.update(
                sid=m.group(1),
                account_id=src["account_id"],
                ext=m.group(2).lower(),
                role="current" if src["cv_filename"] == name else "previous",
            )
            per[src["account_id"]].append(rec)
            continue
        unmatched.append(rec)
    for aid, recs in per.items():
        full = [r for r in recs if r["bytes"] > 0]  # an empty file can never be the current CV
        if full and not any(r["role"] == "current" for r in full):
            best = min(full, key=lambda r: (PREF.get(r["ext"], 9), r["rel"]))
            best["role"] = "current_fallback"
        recs.sort(
            key=lambda r: (r["role"] != "previous", r["rel"])
        )  # previous first: current gets the top version
    return dict(per), unmatched


def load_names(p: Path) -> dict:
    """Names map from JSON, or from a .zip holding exactly one .json member
    (the 80k-row UK map is >2 MB; the redteam gate vouches only for data zips)."""
    if p.suffix.lower() != ".zip":
        return json.loads(p.read_text())
    import zipfile

    with zipfile.ZipFile(p) as zf:
        members = [n for n in zf.namelist() if not n.endswith("/")]
        if len(members) != 1 or not members[0].endswith(".json"):
            raise SystemExit(f"names zip must hold exactly one .json, has {len(members)}")
        return json.loads(zf.read(members[0]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", required=True, choices=["ie", "uk"])
    ap.add_argument("--names", help="JSON {archive rel -> zip file name}, or a .zip holding that one JSON")
    ap.add_argument(
        "--prefix",
        default="cv_inbox",
        help="archive prefix (strategies_cv_fetch --r2-prefix)",
    )
    ap.add_argument(
        "--live",
        action="store_true",
        help="write R2 + D1 (default: dry run, reads only)",
    )
    ap.add_argument(
        "--verify",
        action="store_true",
        help="prove D1 import rows == R2 objects (keys, sizes, sha sample)",
    )
    ap.add_argument(
        "--sample",
        type=int,
        default=200,
        help="--verify: objects re-downloaded and re-hashed",
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=0,
        help="process only the first N accounts (canary)",
    )
    ap.add_argument(
        "--exclude-keys",
        help="file of archive rels (one per line) that sit under --site but belong "
        "to another export (F2: 5104 IE files filed under uk/); each must exist",
    )
    ap.add_argument(
        "--skip-first",
        type=int,
        default=0,
        help="resume after a crash: skip the first N accounts of the sorted plan (keep a margin "
        "below the last progress line; the closing full rerun still covers every account)",
    )
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument(
        "--target",
        choices=sorted(TARGETS),
        required=True,
        help="D1 + CV bucket to read/write (run staging first, then production)",
    )
    ap.add_argument(
        "--report",
        required=True,
        help="JSON report path (counts + internal ids; no names/emails)",
    )
    a = ap.parse_args(argv)
    global DB_ID, CV_BUCKET
    DB_ID, CV_BUCKET = TARGETS[a.target]
    print(f"target {a.target}: d1 {DB_ID[:8]} bucket {CV_BUCKET}")
    os.umask(0o077)
    out = bot.Out()
    cf = CF(out)
    t0 = time.time()

    if a.verify:
        return verify(a, cf, out)

    if not a.names:
        ap.error("--names is required unless --verify")
    names = load_names(Path(a.names))
    arc = bot.R2.from_env(a.prefix, out)
    archive = {
        o["rel"]: o["size"]
        for o in arc.list_objects(f"{a.site}/")
        if o["rel"].startswith(f"{a.site}/")
    }
    if a.exclude_keys:
        excl = {
            ln.strip() for ln in Path(a.exclude_keys).read_text().splitlines() if ln.strip()
        }
        absent = excl - set(archive)
        overlap = excl & set(names)
        if absent or overlap:
            print(
                f"exclude-keys rejected: absent_in_archive {len(absent)} "
                f"also_in_names {len(overlap)}"
            )
            return 2
        archive = {k: v for k, v in archive.items() if k not in excl}
        print(f"excluded {len(excl)} archive keys (another export)")
    if set(archive) != set(names):
        print(
            f"names map mismatch: archive {len(archive)} names {len(names)} "
            f"missing_name {len(set(archive) - set(names))} missing_object {len(set(names) - set(archive))}"
        )
        return 2
    cands = cf.rows(
        "SELECT s.source_id, s.account_id, s.cv_filename, a.status FROM account_sources s "
        f"LEFT JOIN accounts a ON a.id = s.account_id WHERE s.kind = 'candidate' AND s.site = {L(a.site)} "
        "ORDER BY s.source_id"
    )
    per, unmatched = build_plan(a.site, names, archive, cands)
    existing = {
        r["store_key"]: r
        for r in cf.rows(
            "SELECT store_key, account_id, sha256 FROM account_cvs WHERE origin = 'import' ORDER BY store_key"
        )
    }
    accts = sorted(per)
    if a.skip_first:
        accts = accts[a.skip_first :]
    if a.limit:
        accts = accts[: a.limit]
    n_files = sum(len(per[x]) for x in accts)
    print(
        f"site {a.site}: archive {len(archive)} | accounts {len(per)} files {sum(len(v) for v in per.values())} "
        f"| unmatched {len(unmatched)} | this run: accounts {len(accts)} files {n_files} | live={a.live}"
    )

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    work = Path(tempfile.mkdtemp(prefix="cvlink_"))
    results: list[dict] = []
    res_lock = threading.Lock()
    sql_q: list[str] = []
    failed_batches: list[dict] = []
    stats = collections.Counter()

    def flush(force: bool = False) -> None:
        with res_lock:
            if not sql_q or (len(sql_q) < SQL_BATCH and not force):
                return
            batch = sql_q[:]
            sql_q.clear()
        if a.live:
            try:
                cf.d1("\n".join(batch))
            except Exception as e:  # noqa: BLE001  a failed batch is counted and reported, the run goes on
                with res_lock:
                    failed_batches.append({"statements": len(batch), "error": str(e)[:300]})
                print(f"  D1 batch FAILED ({len(batch)} statements): {str(e)[:200]}", flush=True)
                return
        stats["sql_statements"] += len(batch)

    def do_account(aid: str) -> list[str]:
        stmts, seen_sha = [], set()
        for r in per[aid]:
            o = {
                "rel": r["rel"],
                "account_id": aid,
                "sid": r["sid"],
                "role": r["role"],
                "zip_bytes": r["bytes"],
            }
            try:
                want_sha = arc.head_sha(r["rel"])
                prefix = f"accounts/{aid}/cv/import-{(want_sha or '')[:16]}."
                if want_sha and any(
                    k.startswith(prefix) for k in existing_by_acct.get(aid, ())
                ):
                    o["outcome"] = "already_linked"
                    seen_sha.add(
                        next(
                            existing[k]["sha256"]
                            for k in existing_by_acct[aid]
                            if k.startswith(prefix)
                        )
                    )
                    results.append(o)
                    continue
                if r["bytes"] == 0:  # an empty export file is not a CV: listed, nothing to store
                    o["outcome"] = "empty_file"
                    results.append(o)
                    continue
                data = arc.get_bytes(r["rel"])
                if data is None:
                    raise Fail("archive object missing")
                sha = hashlib.sha256(data).hexdigest()
                if want_sha and sha != want_sha:
                    raise Fail("archive sha mismatch")
                if len(data) != r["bytes"]:
                    raise Fail("archive size mismatch")
                data, src_ext, unreadable = salvage(data, r["ext"])
                if unreadable:  # nobody can open it (encrypted / fragment): listed with evidence, nothing stored
                    o["outcome"], o["reason"] = "unreadable_source", unreadable
                    results.append(o)
                    continue
                k = cv_kind(data[:2_000_000])
                if k:
                    ext, stored = k[0], data
                    o["converted"] = False
                else:
                    stored = to_pdf(data, src_ext, work)
                    if stored is None and (why := unconvertible(data)):
                        o["outcome"], o["reason"] = "unreadable_source", why
                        results.append(o)
                        continue
                    if stored is None:
                        raise Fail(
                            f"not pdf/doc/docx and conversion failed (.{r['ext']} as .{src_ext})"
                        )
                    ext, o["converted"] = "pdf", True
                ssha = hashlib.sha256(stored).hexdigest()
                o.update(ext=ext, bytes=len(stored), sha256=ssha)
                if ssha in seen_sha:
                    o["outcome"] = "duplicate_content_same_account"
                    results.append(o)
                    continue
                seen_sha.add(ssha)
                key = f"accounts/{aid}/cv/import-{sha[:16]}.{ext}"
                o["key"] = key
                if a.live:
                    cf.put(key, stored, CT[ext])
                status = (
                    "'previous'"
                    if r["role"] == "previous"
                    else f"CASE WHEN EXISTS (SELECT 1 FROM account_cvs WHERE account_id = {L(aid)} AND status = 'current') "
                    "THEN 'previous' ELSE 'current' END"
                )
                stmts.append(
                    "INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, "
                    f"uploaded_at, updated_at) SELECT {L(aid)}, (SELECT COALESCE(MAX(version), 0) + 1 FROM account_cvs "
                    f"WHERE account_id = {L(aid)}), {L(key)}, {L(ssha)}, {len(stored)}, {L(ext)}, {L(CT[ext])}, 'import', "
                    f"{status}, {L(now)}, {L(now)} WHERE EXISTS (SELECT 1 FROM accounts WHERE id = {L(aid)} AND status <> 'deleted') "
                    f"AND EXISTS (SELECT 1 FROM account_sources WHERE site = {L(a.site)} AND kind = 'candidate' "
                    f"AND source_id = {L(r['sid'])} AND account_id = {L(aid)}) "
                    f"AND NOT EXISTS (SELECT 1 FROM account_cvs WHERE store_key = {L(key)}) "
                    f"AND NOT EXISTS (SELECT 1 FROM account_cvs WHERE account_id = {L(aid)} AND origin = 'import' "
                    f"AND sha256 = {L(ssha)});"
                )
                o["outcome"] = "linked"
            except Exception as e:  # noqa: BLE001  one bad file is reported as failed, never aborts the run
                o["outcome"] = "failed"
                o["error"] = str(e)[:200]
                print(f"  FAILED: {o['error'][:160]}", file=sys.stderr, flush=True)  # HTTP code / ext only, no key or name
            results.append(o)
        if stmts or existing_by_acct.get(aid):  # also repairs an earlier run that left only 'previous' imports; 0 rows when a current exists
            stmts.append(
                "UPDATE account_cvs SET status = 'current' WHERE account_id = "
                f"{L(aid)} AND status = 'previous' AND origin = 'import' AND version = (SELECT MAX(version) FROM account_cvs "
                f"WHERE account_id = {L(aid)} AND status <> 'deleted') AND NOT EXISTS (SELECT 1 FROM account_cvs "
                f"WHERE account_id = {L(aid)} AND status = 'current');"
            )
        return stmts

    existing_by_acct = collections.defaultdict(list)
    for k, r in existing.items():
        existing_by_acct[r["account_id"]].append(k)

    done = 0
    try:
        with ThreadPoolExecutor(a.workers) as ex:
            futs = {ex.submit(do_account, aid): aid for aid in accts}
            for f in as_completed(futs):
                stmts = f.result()
                with res_lock:
                    sql_q.extend(
                        stmts
                    )  # one account's statements stay contiguous and ordered
                flush()
                done += 1
                if done % 1000 == 0:
                    c = collections.Counter(r["outcome"] for r in results)
                    print(
                        f"  {done}/{len(accts)} accounts {dict(c)} {int(time.time() - t0)}s",
                        flush=True,
                    )
        flush(force=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if a.live and len(results) < n_files:
            print(f"RUN INTERRUPTED: {len(results)}/{n_files} files processed", flush=True)

    c = collections.Counter(r["outcome"] for r in results)
    conv = sum(1 for r in results if r.get("converted"))
    roles = collections.Counter(r["role"] for r in results)
    reasons = collections.Counter(u["reason"] for u in unmatched)
    rep = {
        "site": a.site,
        "live": a.live,
        "at": now,
        "archive_objects": len(archive),
        "accounts_planned": len(per),
        "files_planned": sum(len(v) for v in per.values()),
        "this_run_accounts": len(accts),
        "outcomes": dict(c),
        "roles": dict(roles),
        "converted_to_pdf": conv,
        "unmatched": dict(reasons),
        "sql_statements": stats["sql_statements"],
        "failed_sql_batches": len(failed_batches),
        "target": a.target,
        "api_calls": {f"{m} {s}": n for (m, s), n in cf.calls.items()},
        "secs": int(time.time() - t0),
        "proof": {
            "archive == mapped + unmatched": len(archive)
            == sum(len(v) for v in per.values()) + len(unmatched),
            "files this run == sum(outcomes)": n_files == sum(c.values()),
        },
        "unmatched_files": [
            {k: u[k] for k in ("rel", "reason", "sid", "bytes") if k in u}
            for u in unmatched
        ],
        "failed_files": [r for r in results if r["outcome"] == "failed"],
        "failed_batches": failed_batches,
        "files": [
            {
                k: r.get(k)
                for k in (
                    "rel",
                    "account_id",
                    "role",
                    "outcome",
                    "key",
                    "ext",
                    "bytes",
                    "converted",
                    "reason",  # unreadable_source evidence (bounded gates: every reject carries its reason)
                    "error",  # failed outcome cause
                )
            }
            for r in results
        ],
    }
    Path(a.report).write_text(json.dumps(rep, indent=1))
    print(
        json.dumps(
            {
                k: v
                for k, v in rep.items()
                if k not in ("unmatched_files", "failed_files", "files")
            }
        )
    )
    return 1 if (c.get("failed") or failed_batches) else 0


def verify(a: argparse.Namespace, cf: CF, out: bot.Out) -> int:
    """Every import row for the site has its R2 object with the recorded size; a random sample re-hashes equal;
    every account with import rows has exactly one current row."""
    rows = cf.rows(
        "SELECT c.account_id, c.store_key, c.sha256, c.bytes, c.status FROM account_cvs c "
        "WHERE c.origin = 'import' AND c.status <> 'deleted' AND c.account_id IN (SELECT account_id FROM account_sources "
        f"WHERE site = {L(a.site)} AND kind = 'candidate') ORDER BY c.store_key"
    )
    objs = cf.list("accounts/")
    missing = [r["store_key"] for r in rows if r["store_key"] not in objs]
    size_bad = [
        r["store_key"]
        for r in rows
        if r["store_key"] in objs and objs[r["store_key"]] != r["bytes"]
    ]
    sample = random.sample(rows, min(a.sample, len(rows)))
    sha_bad = []
    for r in sample:
        b = cf.get(r["store_key"])
        if b is None or hashlib.sha256(b).hexdigest() != r["sha256"]:
            sha_bad.append(r["store_key"])
    cur = collections.Counter(r["account_id"] for r in rows if r["status"] == "current")
    accts = {r["account_id"] for r in rows}
    no_current = [x for x in accts if cur[x] == 0]
    upload_cur = {
        r["account_id"]
        for r in cf.rows(
            "SELECT account_id FROM account_cvs WHERE origin = 'upload' "
            "AND status = 'current' ORDER BY account_id"
        )
    }
    no_current_real = [x for x in no_current if x not in upload_cur]
    multi = [x for x, n in cur.items() if n > 1]
    rep = {
        "site": a.site,
        "target": a.target,
        "import_rows": len(rows),
        "accounts": len(accts),
        "status": dict(collections.Counter(r["status"] for r in rows)),
        "r2_objects_under_accounts": len(objs),
        "missing_in_r2": len(missing),
        "size_mismatch": len(size_bad),
        "sha_sample": len(sample),
        "sha_mismatch": len(sha_bad),
        "accounts_without_any_current": len(no_current_real),
        "accounts_with_upload_current": len([x for x in no_current if x in upload_cur]),
        "accounts_multi_current": len(multi),
        "bad_keys": (missing + size_bad + sha_bad)[:50],
    }
    Path(a.report).write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep))
    ok = not (missing or size_bad or sha_bad or no_current_real or multi)
    print("VERIFY", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
