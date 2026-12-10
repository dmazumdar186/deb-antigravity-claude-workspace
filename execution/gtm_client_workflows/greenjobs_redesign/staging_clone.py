"""GreenJobs staging-gj full-volume MASKED clone of production D1 (+ placeholder CV objects in the staging R2 bucket).

description: Operator order 2026-12-10: staging-gj holds every account (~171k), job, table and row of production so it
    behaves like prod, with NO personal data (the DPA is signed). Production is only ever READ (paginated keyset
    SELECTs through the D1 query API; the prod handle has no write method and refuses non-SELECT SQL). The only write
    target is the D1 database named by environments.json envs.staging-gj.d1 and its R2 bucket envs.staging-gj.r2; any
    other --env is refused and the target id is asserted != the production id.
    Every column has a treatment (TREATMENTS below == the table in directives/gtm_client_workflows/staging_clone.md):
    keep | email (mask-<hmac>@example.invalid, 1:1 so logins still map) | name | phone | text | filename | hashid
    (secrets, tokens, sessions, OTP: replaced by an unusable keyed hash) | actor | json | drop-to-constant.
    Unknown tables or columns (a new migration) fail the run: default-deny, nothing is copied unmasked.
    Idempotent: per table a keyed digest of the masked rows lives in staging table _staging_clone_ledger; a table
    whose digest is unchanged is not touched (second run == zero writes). Changed tables are replaced (children
    first), loaded in <= 40 MB import files via the D1 import API, then the synthetic matrix overlay is re-applied.
inputs: --execute (without it: dry-run, reads prod, builds + digests, writes nothing to staging), --check (counts
    prod vs staging, exit 1 on any difference, for the release gate), --verify (sample 200 ids per table: every
    non-masked column equal, every masked column == mask(prod value) and != prod), --tables a,b, --env staging-gj,
    --evidence PATH. Env: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (or GREENJOBS_PROD_CLOUDFLARE_*),
    GREENJOBS_CLONE_MASK_KEY (optional; else a random key kept in .tmp/staging_clone/mask_key, never committed).
outputs: .tmp/staging_clone/ (run files, manifest.json), deliverables/greenjobs_migration_2026-11-06/qa/
    evidence_staging_clone_2026-12-10.md (counts only, no personal data).
CLI:
  python3 execution/gtm_client_workflows/greenjobs_redesign/staging_clone.py --execute
  python3 execution/gtm_client_workflows/greenjobs_redesign/staging_clone.py --check
Directive: directives/gtm_client_workflows/staging_clone.md
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENV_FILE = HERE / "deploy" / "environments.json"
WORK = ROOT / ".tmp" / "staging_clone"
QA_DIR = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa"
OVERLAY_FILE = QA_DIR / "staging_matrix_overlay_2026-12-10.json"
EVIDENCE = QA_DIR / "evidence_staging_clone_2026-12-10.md"
API = "https://api.cloudflare.com/client/v4"
LEDGER = "_staging_clone_ledger"
TARGET_ENV = "staging-gj"
MAX_FILE = 4 * 1024 * 1024  # D1 import chunk (40 MB overloaded the DB in run7)
PROGRESS = "_staging_clone_progress"
IMPORT_TRIES = 6
RETRY_RE = re.compile(r"isOverloaded|timeout|HTTP (429|5\d\d)|7400|reset", re.I)
MAX_STMT = 80 * 1024
EXCLUDED = {
    "d1_migrations"
}  # staging is one migration ahead (0018); the ledger of applied migrations is not data
SAMPLE = 200


class CloneError(RuntimeError):
    pass


# ── treatments: one entry per column that is NOT kept verbatim; every other column of a KNOWN table is kept ─────────
# kinds: email name{first,last,contact,generic} phone text filename hashid actor json const:<sql literal> pfield efield
T = {
    "accounts": {
        "email_norm": "email",
        "first_name": "first",
        "last_name": "last",
        "phone": "phone",
        "location": "text",
        "headline": "text",
    },
    "account_cvs": {"sha256": "cvsha", "bytes": "cvbytes"},
    "account_cv_blobs": {"data": "const:X''"},
    "account_login_names": {"login_norm": "login"},
    "account_login_tokens": {"token_hash": "hashid", "email_hash": "hashid"},
    "account_password_failures": {"ident_hash": "hashid"},
    "account_passwords": {"cred_id": "hashid", "hash": "hashid", "salt": "hashid"},
    "account_profile_fields": {"value": "pfield"},
    "account_recoveries": {
        "ticket": "hashid",
        "new_email_norm": "email",
        "requested_by": "actor",
    },
    "account_sessions": {"session_hash": "hashid"},
    "account_signups": {
        "token_hash": "hashid",
        "email_hash": "hashid",
        "payload_json": "const:'{}'",
    },
    "account_sources": {"source_email_hash": "hashid", "cv_filename": "filename"},
    "alert_subscriptions": {
        "email_norm": "email",
        "confirm_token_hash": "hashid",
        "unsub_token_hash": "hashid",
    },
    "application_answers": {"question": "keep", "answer": "text"},
    "application_files": {"file_name": "filename", "sha256": "hashid"},
    "applications": {
        "applicant_name": "name",
        "applicant_email": "email",
        "phone": "phone",
        "cover_note": "text",
        "dedupe_key": "hashid",
    },
    "audit_log": {"actor": "actor", "entity_id": "actor", "detail_json": "json"},
    "candidates": {
        "email_norm": "email",
        "first_name": "first",
        "last_name": "last",
        "phone": "phone",
        "location": "text",
        "headline": "text",
    },
    "employer_accounts": {"email_norm": "email", "created_by": "actor"},
    "employer_credit_history": {"ref": "actor", "raw_json": "json"},
    "employer_cv_folder_items": {"note": "text"},
    "employer_cv_folders": {"name": "text"},
    "employer_entitlement_ledger": {"actor": "actor", "ref": "actor"},
    "employer_registrations": {
        "email_norm": "email",
        "contact_name": "name",
        "phone": "phone",
        "decided_by": "actor",
    },
    "employer_source_fields": {"value": "efield"},
    "employers": {"contact_name": "name", "contact_email": "email", "phone": "phone"},
    "job_history": {"actor": "actor", "detail_json": "json"},
    "job_review": {"decided_by": "actor"},
    "job_strategies_meta": {"edited_by": "actor"},
    "jobs": {"apply_email": "email", "created_by": "actor"},
    "list_suppression": {"email_hash": "hashid"},
    "mail_events": {"email_hash": "hashid"},
    "mail_suppression": {"email_hash": "hashid"},
    "newsletter_subscribers": {"email_norm": "email", "confirm_token_hash": "hashid"},
    "staff_idp_flows": {
        "id_hash": "hashid",
        "email": "email",
        "code_hash": "hashid",
        "state": "hashid",
        "nonce": "hashid",
        "code_challenge": "hashid",
        "auth_code_hash": "hashid",
    },
    "strategies_source_rows": {
        "row_sha256": "hashid",
        "row_json": "const:'{\"masked\":true}'",
    },
}
# tables kept 100% verbatim (no personal data): listed so an unknown table fails loud
KEEP_TABLES = {
    "account_import_batches",
    "account_registrations",
    "account_saved_jobs",
    "alert_import_consent",
    "alert_meta",
    "application_accounts",
    "employer_entitlements",
    "employer_mail_prefs",
    "employer_profiles",
    "import_batches",
    "job_counters",
    "job_expiry_reminders",
    "job_facets",
    "job_flags",
    "job_links",
    "job_promotions",
    "list_mail_ledger",
    "list_measures",
    "newsletters",
}
# free-text columns that are public job advert content (kept; operator: "job descriptions are public")
PUBLIC_TEXT = {
    ("jobs", "description"),
    ("jobs", "summary"),
    ("jobs", "title"),
    ("jobs", "sal_text"),
    ("job_facets", "search_text"),
    ("newsletters", "intro"),
    ("newsletters", "items_json"),
    ("newsletters", "subject"),
    ("employer_profiles", "profile_text"),
}
# account_profile_fields.field values kept verbatim (flags, dates, categories, salary bands); everything else is masked
PF_KEEP = {
    "site_tag",
    "registered",
    "marketing",
    "last_logged_in",
    "html_email",
    "has_jobs_by_email",
    "has_cv",
    "consent",
    "anonymous",
    "salary_min",
    "salary_max",
    "salary_frame",
    "active",
    "country",
    "education_level",
    "career_level",
    "new_marketing",
    "uk_eligible",
    "eu_eligible",
    "willing_to_relocate",
    "notice_period",
    "management_experience",
    "time_in_current_role",
    "desired_job_type",
    "current_job_type",
    "where_heard",
    "last_year_of_study",
    "current_region",
    "preferred_work_region",
}
PF_KIND = {
    "first_name": "first",
    "last_name": "last",
    "full_name": "name",
    "profile_email": "email",
    "mobile": "phone",
    "home_phone": "phone",
    "cv_name": "filename",
}
EF_KEEP = {
    "featureScore",
    "SiteTag",
    "RemotePostID",
    "Pending",
    "NoLiveJobs",
    "NoJobs",
    "NoApps",
    "LastJobPK",
    "LastJobLiveDate",
    "JobCredits",
    "FeaturedAllowance",
    "CreateDate",
    "CompanyName",
    "CVCredits",
    "CVAccess",
    "AdAccess",
    "AdExpiry",
    "CVExpiry",
    "website",
    "country",
}
EF_KIND = {
    "telephone": "phone",
    "fax": "phone",
    "contactName": "name",
    "email": "email",
    "expiryEmail": "email",
}
# FK parents (child -> parents) from the production schema; a reloaded parent forces its children to reload
FK = {
    "applications": ["jobs", "candidates"],
    "job_flags": ["jobs"],
    "job_promotions": ["jobs"],
    "job_strategies_meta": ["jobs"],
    "job_facets": ["jobs"],
    "jobs": ["employers"],
    "employer_profiles": ["employers"],
    "application_files": ["applications"],
    "application_answers": ["applications"],
    "application_accounts": ["applications"],
    "employer_cv_folder_items": ["employer_cv_folders"],
}
LOAD_FIRST = ["employers", "candidates", "jobs", "employer_cv_folders", "applications"]
WIDE = {
    "jobs": 400,
    "strategies_source_rows": 1500,
    "job_facets": 1500,
    "account_profile_fields": 8000,
}  # rows per page
PLACEHOLDER_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 100]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
    b"4 0 obj<</Length 56>>stream\nBT /F1 12 Tf 10 50 Td (Synthetic staging CV placeholder) Tj ET\nendstream endobj\n"
    b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
)
PLACEHOLDER_SHA = hashlib.sha256(PLACEHOLDER_PDF).hexdigest()
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w.])\+?\d[\d\s().-]{8,}\d(?![\w])")
SAFE_DOMAINS = ("example.invalid", "example.com")


# ── masking ─────────────────────────────────────────────────────────────────────────────────────────────────────────
class Masker:
    def __init__(self, key: bytes):
        self.key = key
        self.safety_hits: dict[str, int] = {}

    def h(self, tag: str, v: str) -> str:
        return hmac.new(self.key, f"{tag}|{v}".encode(), hashlib.sha256).hexdigest()

    def email(self, v: str) -> str:
        n = v.strip().lower()
        if n.endswith("@example.invalid"):
            return n
        return f"mask-{self.h('email', n)[:20]}@example.invalid"

    def scrub(self, s: str) -> str:
        s = EMAIL_RE.sub(
            lambda m: (
                m.group(0)
                if m.group(0).lower().endswith(SAFE_DOMAINS)
                else self.email(m.group(0))
            ),
            s,
        )
        return PHONE_RE.sub("+000000000", s)

    def apply(self, kind: str, v, col: str = "", row: dict | None = None):
        if v is None or v == "":
            return v
        s = str(v)
        if kind == "keep":
            return v
        if kind == "email":
            return self.email(s)
        if kind == "first":
            return "Fn" + self.h("first", s.lower())[:6]
        if kind == "last":
            return "Ln" + self.h("last", s.lower())[:6]
        if kind == "name":
            return "Name " + self.h("name", s.lower())[:8]
        if kind == "phone":
            return "+000" + str(
                int(self.h("phone", re.sub(r"\D", "", s))[:12], 16) % 10**9
            ).zfill(9)
        if kind == "text":
            return "[masked " + self.h("text", s)[:12] + "]"
        if kind == "login":
            return "login-" + self.h("login", s.lower())[:14]
        if kind == "filename":
            ext = (
                os.path.splitext(s)[1][:8]
                if re.fullmatch(r"\.[A-Za-z0-9]{1,6}", os.path.splitext(s)[1])
                else ""
            )
            return "cv-" + self.h("filename", s)[:12] + ext
        if kind == "hashid":
            return self.h("hashid", s)
        if (
            kind == "actor"
        ):  # staff/system actors stay readable; anything email-shaped is masked
            return self.scrub(s) if "@" in s else v
        if kind == "json":
            return self.json_scrub(s)
        if kind == "cvsha":
            return PLACEHOLDER_SHA
        if kind == "cvbytes":
            return len(PLACEHOLDER_PDF)
        raise CloneError(f"unknown treatment {kind}")

    def json_scrub(self, s: str) -> str:
        try:
            obj = json.loads(s)
        except ValueError:
            return self.scrub(s)

        def walk(o, k=""):
            if isinstance(o, dict):
                return {kk: walk(vv, kk) for kk, vv in o.items()}
            if isinstance(o, list):
                return [walk(x, k) for x in o]
            if isinstance(o, str):
                if re.search(r"(name|phone|address|note|agent|ip)$", k, re.I):
                    return "[masked]"
                return self.scrub(o)
            return o

        return json.dumps(walk(obj), separators=(",", ":"), ensure_ascii=False)

    def mask_row(self, table: str, row: dict) -> dict:
        out = dict(row)
        spec = T.get(table, {})
        for col, v in row.items():
            if table == "account_profile_fields" and col == "value":
                f = row["field"]
                kind = "keep" if f in PF_KEEP else PF_KIND.get(f, "text")
            elif table == "employer_source_fields" and col == "value":
                f = row["field"]
                kind = "keep" if f in EF_KEEP else EF_KIND.get(f, "text")
            else:
                kind = spec.get(col, "keep")
            if kind.startswith("const:"):
                out[col] = ("CONST", kind[6:])
                continue
            nv = self.apply(kind, v, col, row)
            if (
                kind == "keep"
                and isinstance(nv, str)
                and (table, col) not in PUBLIC_TEXT
                and "@" in nv
            ):
                sc = self.scrub(
                    nv
                )  # safety net: email-shaped text in a column we meant to keep
                if sc != nv:
                    self.safety_hits[f"{table}.{col}"] = (
                        self.safety_hits.get(f"{table}.{col}", 0) + 1
                    )
                    nv = sc
            out[col] = nv
        return out


def lit(v) -> str:
    if isinstance(v, tuple) and v and v[0] == "CONST":
        return v[1]
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, list):  # BLOB as byte list
        return "X'" + bytes(v).hex() + "'"
    s = str(v).replace("'", "''")
    return "'" + s + "'"


# ── Cloudflare D1 / R2 REST ─────────────────────────────────────────────────────────────────────────────────────────
def _sleep(s):
    time.sleep(s)


def _req(method, url, token, body=None, ctype="application/json", raw=False, tries=8):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    for i in range(tries):
        r = urllib.request.Request(
            url,
            data,
            {"Authorization": "Bearer " + token, "Content-Type": ctype},
            method=method,
        )
        try:
            with urllib.request.urlopen(r, timeout=180) as resp:
                b = resp.read()
                return b if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            # 401 "Authentication error" is intermittent on the CF edge under load (token verifies active)
            if e.code in (401, 429, 500, 502, 503, 504) and i < tries - 1:
                wait = min(60, 2**i)
                try:  # honour Retry-After on 429/503
                    wait = max(wait, min(120, float(e.headers.get("Retry-After", 0))))
                except (TypeError, ValueError, AttributeError):
                    pass
                _sleep(wait)
                continue
            raise CloneError(
                f"{method} {url.split('/accounts/')[-1][:80]} -> HTTP {e.code} {e.read()[:200]!r}"
            )
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if i < tries - 1:
                _sleep(min(60, 2**i))
                continue
            raise CloneError(f"{method} {url[-60:]} -> {e}")


class D1:
    def __init__(self, acct, token, db_id, name, writable):
        self.acct, self.token, self.id, self.name, self.writable = (
            acct,
            token,
            db_id,
            name,
            writable,
        )
        self.base = f"{API}/accounts/{acct}/d1/database/{db_id}"

    def query(self, sql, params=None):
        if not self.writable and not re.match(
            r"\s*(SELECT|WITH|PRAGMA table_info)\b", sql, re.I
        ):
            raise CloneError(f"READ-ONLY handle {self.name}: refused non-SELECT SQL")
        d = _req(
            "POST",
            self.base + "/query",
            self.token,
            {"sql": sql, "params": params or []},
        )
        if not d.get("success"):
            raise CloneError(f"query failed on {self.name}: {d.get('errors')}")
        return d["result"][0]["results"]

    def import_sql(self, text: bytes):
        """Import with backoff+retry on overload/timeout/429/5xx/7400 (re-imports are idempotent: INSERT OR REPLACE)."""
        if not self.writable:
            raise CloneError(f"READ-ONLY handle {self.name}: refused import")
        for i in range(IMPORT_TRIES):
            try:
                return self._import_once(text)
            except CloneError as e:
                if i == IMPORT_TRIES - 1 or not RETRY_RE.search(str(e)):
                    raise
                _sleep(min(120, 5 * 2**i))

    def _import_once(self, text: bytes):
        # D1 de-duplicates imports by etag: a nonce keeps repeated identical files (DDL, DELETEs) from being skipped
        text = text + f"\n-- nonce {time.time_ns()}\n".encode()
        etag = hashlib.md5(text).hexdigest()
        init = _req(
            "POST", self.base + "/import", self.token, {"action": "init", "etag": etag}
        )["result"]
        if init.get("upload_url"):
            self._put(init["upload_url"], text)
        res = _req(
            "POST",
            self.base + "/import",
            self.token,
            {"action": "ingest", "etag": etag, "filename": init["filename"]},
        )["result"]
        bm = res.get("at_bookmark")
        for _ in range(900):
            if res.get("status") == "complete" or res.get("final"):
                if "Not currently importing" in str(res.get("error", "")):
                    return res
                if res.get("success") is False or res.get("error"):
                    raise CloneError(f"import failed: {str(res)[:300]}")
                return res
            if bm is None:
                # no bookmark to poll: ingest already finished (or errored); surface an error, else done
                if res.get("error") or res.get("success") is False:
                    raise CloneError(f"import failed: {str(res)[:300]}")
                time.sleep(3)
                return res
            _sleep(2)
            res = _req(
                "POST",
                self.base + "/import",
                self.token,
                {"action": "poll", "current_bookmark": bm},
            )["result"]
            bm = res.get("at_bookmark") or bm  # never poll with a null bookmark (HTTP 400 code 7400)
            if "Not currently importing" in str(res.get("error", "")):
                # import finished between polls; counts/ledger verify the outcome
                return res
            if res.get("status") == "error" or res.get("error"):
                raise CloneError(f"import failed: {str(res)[:300]}")
        raise CloneError("import poll timeout")

    @staticmethod
    def _put(url, data):
        for i in range(5):
            r = urllib.request.Request(
                url, data, {"Content-Type": "application/octet-stream"}, method="PUT"
            )
            try:
                urllib.request.urlopen(r, timeout=300).read()
                return
            except (urllib.error.URLError, TimeoutError) as e:
                if i == 4:
                    raise CloneError(f"upload failed: {e}")
                time.sleep(2**i)


def connect(env_name: str):
    if env_name != TARGET_ENV:
        raise CloneError(
            f"refused: target env must be {TARGET_ENV!r}, got {env_name!r} (production is read-only here)"
        )
    cfg = json.loads(ENV_FILE.read_text())["envs"]
    st, pr = cfg[TARGET_ENV], cfg["production"]
    if st.get("kind") != "staging" or st["d1"] == pr["d1"]:
        raise CloneError("environments.json: staging-gj is not a distinct staging env")
    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID") or os.environ.get(
        "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID"
    )
    token = os.environ.get("CLOUDFLARE_API_TOKEN") or os.environ.get(
        "GREENJOBS_PROD_CLOUDFLARE_API_TOKEN"
    )
    if not acct or not token:
        raise CloneError("CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN missing")
    if acct != st["account_id"]:
        raise CloneError(
            "account id does not match environments.json staging-gj.account_id (GreenJobs account)"
        )
    dbs = {
        d["name"]: d["uuid"]
        for d in _req("GET", f"{API}/accounts/{acct}/d1/database?per_page=100", token)[
            "result"
        ]
    }
    if st["d1"] not in dbs or pr["d1"] not in dbs:
        raise CloneError("staging or production D1 not found by name")
    if dbs[st["d1"]] == dbs[pr["d1"]]:
        raise CloneError("staging and production D1 ids are equal: refusing")
    return (
        acct,
        token,
        st,
        D1(acct, token, dbs[st["d1"]], st["d1"], True),
        D1(acct, token, dbs[pr["d1"]], pr["d1"], False),
    )


# ── schema + reading ────────────────────────────────────────────────────────────────────────────────────────────────
def schema(db: D1) -> dict[str, list[dict]]:
    names = [
        r["name"]
        for r in db.query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_cf_%' ORDER BY 1"
        )
    ]
    return {n: db.query(f'PRAGMA table_info("{n}")') for n in names}


def pk_cols(cols):
    return [
        c["name"] for c in sorted((c for c in cols if c["pk"]), key=lambda c: c["pk"])
    ]


def plan_tables(prod_schema, stg_schema, only):
    tabs = [t for t in prod_schema if t not in EXCLUDED]
    unknown = [t for t in tabs if t not in T and t not in KEEP_TABLES]
    if unknown:
        raise CloneError(
            f"no masking decision for table(s) {unknown}: add to TREATMENTS and the directive (default-deny)"
        )
    for t in tabs:
        if t not in stg_schema:
            raise CloneError(
                f"staging lacks table {t}: apply the migrations to staging first"
            )
        pc, sc = [c["name"] for c in prod_schema[t]], [c["name"] for c in stg_schema[t]]
        if pc != [c for c in sc if c in pc] or any(c not in sc for c in pc):
            raise CloneError(f"column mismatch on {t}: prod {pc} vs staging {sc}")
        for c in T.get(t, {}):
            if c not in pc:
                raise CloneError(
                    f"TREATMENTS names {t}.{c} which production does not have"
                )
        if not pk_cols(prod_schema[t]):
            raise CloneError(f"{t} has no primary key")
    order = [t for t in LOAD_FIRST if t in tabs] + sorted(
        t for t in tabs if t not in LOAD_FIRST
    )
    if only:
        order = [t for t in order if t in only]
    return order


def read_pages(prod: D1, table, cols):
    pk = pk_cols(cols)
    names = [c["name"] for c in cols]
    sel = ", ".join(f'"{n}"' for n in names)
    page = WIDE.get(table, 5000)
    last = None
    order = ", ".join(f'"{c}"' for c in pk)
    while True:
        if last is None:
            rows = prod.query(
                f'SELECT {sel} FROM "{table}" ORDER BY {order} LIMIT {page}'
            )
        else:
            ph = ",".join("?" * len(pk))
            rows = prod.query(
                f'SELECT {sel} FROM "{table}" WHERE ({order}) > ({ph}) ORDER BY {order} LIMIT {page}',
                last,
            )
        if not rows:
            return
        yield rows
        last = [rows[-1][c] for c in pk]
        if len(rows) < page:
            return


def build_table(table, cols, prod: D1, masker: Masker, out_dir: Path, cv_keys: dict, max_file: int = None):
    """Read prod rows, mask, write <=MAX_FILE insert files, return (rows, digest, files)."""
    names = [c["name"] for c in cols]
    head = f'INSERT OR REPLACE INTO "{table}" ({",".join(chr(34) + n + chr(34) for n in names)}) VALUES\n'
    dig = hashlib.sha256()
    files, buf, size, n, pending = [], [], 0, 0, []

    def flush_stmt():
        nonlocal pending, size
        if pending:
            s = head + ",\n".join(pending) + ";\n"
            buf.append(s)
            size += len(s.encode())
            pending = []

    def spill(force=False):
        nonlocal buf, size
        if buf and (force or size >= (max_file or MAX_FILE)):
            p = out_dir / f"{table}.{len(files):04d}.sql"
            p.write_text("".join(buf), encoding="utf-8")
            files.append(p)
            buf, size = [], 0

    plen = 0
    for rows in read_pages(prod, table, cols):
        for r in rows:
            if table == "account_cvs" and r.get("store_key"):
                cv_keys[r["store_key"]] = r.get("content_type") or "application/pdf"
            if table == "applications" and r.get("cv_key"):
                cv_keys.setdefault(r["cv_key"], "application/pdf")
            if table == "candidates" and r.get("cv_key"):
                cv_keys.setdefault(r["cv_key"], "application/pdf")
            m = masker.mask_row(table, r)
            tup = "(" + ",".join(lit(m[c]) for c in names) + ")"
            if len(tup) > MAX_STMT:
                raise CloneError(
                    f"{table}: a masked row is {len(tup)} bytes (> {MAX_STMT}); import statement limit"
                )
            dig.update(tup.encode())
            if plen + len(tup) > MAX_STMT or len(pending) >= 100:
                flush_stmt()
                plen = 0
            pending.append(tup)
            plen += len(tup)
            n += 1
        flush_stmt()
        plen = 0
        spill()
    flush_stmt()
    spill(force=True)
    return n, dig.hexdigest(), files


# ── overlay: the synthetic matrix fixtures already in staging (captured once, re-applied after every reload) ───────
OVERLAY_ACCT_SQL = (
    "SELECT id FROM accounts WHERE email_norm IN (SELECT email_norm FROM employer_accounts) "
    "OR email_norm = 'smoke-account@example.com' OR email_norm LIKE 'gj-%@example.com' OR email_norm LIKE 'matrix-%@example.com'"
)


def capture_overlay(stg: D1, schema_: dict) -> dict:
    """Rows of the matrix fixture (not the bulk synthetic-N accounts) as {table: [row,...]}."""
    ov: dict[str, list] = {}

    def get(t, sql):
        ov[t] = stg.query(sql) if t in schema_ else []

    get("employer_accounts", "SELECT * FROM employer_accounts")
    get("accounts", f"SELECT * FROM accounts WHERE id IN ({OVERLAY_ACCT_SQL})")
    emp = "(SELECT employer_id FROM employer_accounts)"
    get("employers", f"SELECT * FROM employers WHERE id IN {emp}")
    jobs = f"(SELECT id FROM jobs WHERE employer_id IN {emp})"
    get("jobs", f"SELECT * FROM jobs WHERE employer_id IN {emp}")
    for t in (
        "job_facets",
        "job_flags",
        "job_promotions",
        "job_counters",
        "job_history",
        "job_strategies_meta",
    ):
        get(t, f"SELECT * FROM {t} WHERE job_id IN {jobs}")
    for t in (
        "employer_entitlements",
        "employer_mail_prefs",
        "employer_entitlement_ledger",
        "employer_source_fields",
        "employer_profiles",
    ):
        get(t, f"SELECT * FROM {t} WHERE employer_id IN {emp}")
    get(
        "employer_registrations",
        "SELECT * FROM employer_registrations WHERE email_norm IN (SELECT email_norm FROM employer_accounts)",
    )
    acc = f"({OVERLAY_ACCT_SQL})"
    for t in (
        "account_sources",
        "account_cvs",
        "account_profile_fields",
        "account_registrations",
        "account_saved_jobs",
        "account_passwords",
    ):
        get(t, f"SELECT * FROM {t} WHERE account_id IN {acc}")
    get(
        "account_login_names",
        f"SELECT * FROM account_login_names WHERE account_id IN {acc}",
    )
    return {t: r for t, r in ov.items() if r}


def overlay_sql(ov: dict, schema_: dict) -> str:
    out = []
    for t in ["employers", "accounts", "jobs"] + [
        x for x in ov if x not in ("employers", "accounts", "jobs")
    ]:
        rows = ov.get(t)
        if not rows:
            continue
        names = [c["name"] for c in schema_[t]]
        for r in rows:
            out.append(
                f'INSERT OR IGNORE INTO "{t}" ({",".join(chr(34) + n + chr(34) for n in names)}) VALUES ({",".join(lit(r.get(n)) for n in names)});'
            )
    return "\n".join(out) + "\n"


def overlay_counts(ov):
    return {t: len(r) for t, r in ov.items()}


# ── R2 placeholders ─────────────────────────────────────────────────────────────────────────────────────────────────
def r2_list(acct, token, bucket) -> dict[str, tuple[str, int]]:
    out, cursor = {}, None
    while True:
        u = f"{API}/accounts/{acct}/r2/buckets/{bucket}/objects?per_page=1000" + (
            f"&cursor={urllib.parse.quote(cursor)}" if cursor else ""
        )
        d = _req("GET", u, token)
        for o in d["result"]:
            out[o["key"]] = (
                (o.get("http_metadata") or {}).get("contentType", ""),
                int(o.get("size", -1)),
            )
        cursor = (d.get("result_info") or {}).get("cursor")
        if not cursor or not d["result"]:
            return out


class Throttle:
    """Global requests-per-second limiter shared by R2 worker threads."""

    def __init__(self, rps):
        self.gap = 1.0 / rps if rps and rps > 0 else 0.0
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        if not self.gap:
            return
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        if at > now:
            _sleep(at - now)


def r2_put_all(acct, token, bucket, keys: dict, log, rps=20.0, checkpoint=2000, on_checkpoint=None):
    """Throttled, resumable: objects already present with the right type/size (bucket listing) are skipped."""
    have = r2_list(acct, token, bucket)
    todo = [k for k, ct in keys.items() if have.get(k) != (ct, len(PLACEHOLDER_PDF))]
    log(
        f"r2: {len(keys)} cv keys, {len(keys) - len(todo)} already correct, {len(todo)} to put (<= {rps} rps)"
    )
    done = [0]
    lock = threading.Lock()
    thr = Throttle(rps)

    def put(k):
        u = f"{API}/accounts/{acct}/r2/buckets/{bucket}/objects/{urllib.parse.quote(k, safe='')}"
        thr.wait()
        _req("PUT", u, token, PLACEHOLDER_PDF, ctype=keys[k], raw=True, tries=40)
        with lock:
            done[0] += 1
            if done[0] % checkpoint == 0:
                log(f"r2: put {done[0]}/{len(todo)}")
                if on_checkpoint:
                    on_checkpoint(done[0])

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(put, todo))
    extra = len([k for k in have if k not in keys])
    return {"expected": len(keys), "put": len(todo), "extra_in_bucket": extra}


def collect_cv_keys(prod: D1, ps: dict) -> dict:
    """CV object keys straight from prod (read-only) for --phase r2, without building any D1 file."""
    out: dict = {}
    for t, col, ct in (("account_cvs", "store_key", None), ("applications", "cv_key", "application/pdf"), ("candidates", "cv_key", "application/pdf")):
        if t not in ps:
            continue
        for rows in read_pages(prod, t, ps[t]):
            for r in rows:
                if r.get(col):
                    if t == "account_cvs":
                        out[r[col]] = r.get("content_type") or "application/pdf"
                    else:
                        out.setdefault(r[col], ct)
    return out


# ── ledger ──────────────────────────────────────────────────────────────────────────────────────────────────────────
LEDGER_DDL = (
    f"CREATE TABLE IF NOT EXISTS {LEDGER} (table_name TEXT PRIMARY KEY, digest TEXT NOT NULL, row_count INTEGER NOT NULL, "
    "key_fp TEXT NOT NULL, cloned_at TEXT NOT NULL);"
)


def ledger_row(t, digest, n, key_fp):
    return f"INSERT OR REPLACE INTO {LEDGER} VALUES ('{t}','{digest}',{n},'{key_fp}','{datetime.now(timezone.utc).isoformat(timespec='seconds')}');\n"


PROGRESS_DDL = (
    f"CREATE TABLE IF NOT EXISTS {PROGRESS} (phase TEXT NOT NULL, tbl TEXT NOT NULL, chunk INTEGER NOT NULL, "
    "digest TEXT NOT NULL, done_at TEXT NOT NULL, PRIMARY KEY (phase, tbl, chunk));"
)


def progress_row(phase, t, chunk, digest):
    return f"INSERT OR REPLACE INTO {PROGRESS} VALUES ('{phase}','{t}',{chunk},'{digest}','{datetime.now(timezone.utc).isoformat(timespec='seconds')}');\n"


def read_progress(stg: D1) -> set:
    try:
        return {
            (r["tbl"], r["chunk"], r["digest"])
            for r in stg.query(f"SELECT tbl, chunk, digest FROM {PROGRESS} WHERE phase = 'd1'")
        }
    except CloneError:
        return set()


def read_ledger(stg: D1) -> dict:
    try:
        return {r["table_name"]: r for r in stg.query(f"SELECT * FROM {LEDGER}")}
    except CloneError:
        return {}


def reload_closure(changed: set, order):
    out = set(changed)
    grew = True
    while grew:
        grew = False
        for child, parents in FK.items():
            if child in order and child not in out and any(p in out for p in parents):
                out.add(child)
                grew = True
    return out


# ── commands ────────────────────────────────────────────────────────────────────────────────────────────────────────
def get_key() -> bytes:
    k = os.environ.get("GREENJOBS_CLONE_MASK_KEY")
    if k:
        return k.encode()
    WORK.mkdir(parents=True, exist_ok=True)
    f = WORK / "mask_key"
    if not f.exists():
        f.write_text(os.urandom(32).hex())
        f.chmod(0o600)
    return f.read_text().strip().encode()


def make_logger():
    WORK.mkdir(parents=True, exist_ok=True)
    lf = open(WORK / "run.log", "a", encoding="utf-8")

    def log(m):
        line = f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} {m}"
        print(line, flush=True)
        lf.write(line + "\n")
        lf.flush()

    return log


def counts(db: D1, tabs):
    return {t: db.query(f'SELECT COUNT(*) AS c FROM "{t}"')[0]["c"] for t in tabs}


def cmd_run(a, log):
    t0 = time.time()
    acct, token, st, stg, prod = connect(a.env)
    key = get_key()
    key_fp = hashlib.sha256(key).hexdigest()[:12]
    masker = Masker(key)
    ps, ss = schema(prod), schema(stg)
    only = set(a.tables.split(",")) if a.tables else None
    order = plan_tables(ps, ss, only)
    log(
        f"target {stg.name} ({stg.id[:8]}), source {prod.name} read-only; {len(order)} tables; mask key fp {key_fp}"
    )
    phase = getattr(a, "phase", "all")
    fresh = getattr(a, "fresh", False)
    if phase == "r2":
        return run_r2(a, log, acct, token, st, stg, prod, ps, only)
    run_dir = WORK / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    for f in run_dir.glob("*.sql"):
        f.unlink()
    cv_keys: dict = {}
    res: dict = {}

    def work(t):
        s = time.time()
        n, dg, files = build_table(t, ps[t], prod, masker, run_dir, cv_keys, int(getattr(a, "chunk_mb", 4) * 1024 * 1024))
        res[t] = (n, dg, files)
        log(f"built {t}: {n} rows, {len(files)} file(s), {time.time() - s:.0f}s")

    big_first = sorted(order, key=lambda t: t != "account_profile_fields")
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(work, big_first))
    ledger = read_ledger(stg)
    changed = {
        t
        for t in order
        if ledger.get(t, {}).get("digest") != res[t][1]
        or ledger.get(t, {}).get("key_fp") != key_fp
    }
    # a table can also have been altered in staging since: compare counts (overlay rows are extra, never fewer)
    sc = counts(stg, order) if ledger else {}
    ov = json.loads(OVERLAY_FILE.read_text()) if OVERLAY_FILE.exists() else None
    ovc = overlay_counts(ov) if ov else {}
    for t in order:
        if t not in changed and sc.get(t, -1) != res[t][0] + ovc.get(t, 0):
            changed.add(t)
    if fresh:
        changed = set(order)  # --fresh: full wipe + reload of every table
    reload = reload_closure(changed, order)
    log(
        f"digests: {len(changed)} changed, reload set {len(reload)} of {len(order)}; safety-net hits {masker.safety_hits}"
    )
    manifest = {
        "started": datetime.now(timezone.utc).isoformat(),
        "reload": sorted(reload),
        "rows": {t: res[t][0] for t in order},
        "safety_hits": masker.safety_hits,
    }
    if not a.execute:
        log("dry-run: nothing written to staging (use --execute)")
        (WORK / "manifest.json").write_text(json.dumps(manifest, indent=1))
        return 0
    stg.import_sql((LEDGER_DDL + "\n" + PROGRESS_DDL).encode())
    if fresh:
        stg.import_sql(f"DELETE FROM {PROGRESS};\n".encode())
    done_chunks = read_progress(stg)
    if reload and ov is None:
        ov = capture_overlay(stg, ss)
        QA_DIR.mkdir(parents=True, exist_ok=True)
        OVERLAY_FILE.write_text(
            json.dumps(ov, indent=1, ensure_ascii=False, sort_keys=True)
        )
        log(f"overlay captured: {overlay_counts(ov)}")
    if reload:
        # wipe-window announcement: the matrix must not run while this row exists
        stg.import_sql(
            (
                "CREATE TABLE IF NOT EXISTS _staging_clone_lock (id INTEGER PRIMARY KEY, started_at TEXT, note TEXT);\n"
                f"INSERT OR REPLACE INTO _staging_clone_lock VALUES (1, '{datetime.now(timezone.utc).isoformat()}', 'clone wipe window: staging D1 is being reloaded');\n"
            ).encode()
        )
        order_r = [t for t in order if t in reload]
        if fresh:  # the ONLY place staging is wiped
            dele = "".join(
                f"DELETE FROM \"{t}\";\nDELETE FROM {LEDGER} WHERE table_name = '{t}';\n"
                for t in reversed(order_r)
            )
            stg.import_sql(("PRAGMA defer_foreign_keys = on;\n" + dele).encode())
            log(f"--fresh: staging cleared for {len(order_r)} tables")
        else:
            log(f"resume: no wipe; {len(order_r)} tables to (re)load, {len(done_chunks)} chunks already done")
        for t in order_r:
            n, dg, files = res[t]
            skipped = 0
            for i, f in enumerate(files):
                if (t, i, dg) in done_chunks:
                    skipped += 1
                    continue
                body = f.read_text(encoding="utf-8")
                if i == len(files) - 1:
                    body += ledger_row(t, dg, n, key_fp) + f"DELETE FROM {PROGRESS} WHERE phase = 'd1' AND tbl = '{t}';\n"
                else:
                    body += progress_row("d1", t, i, dg)
                stg.import_sql(("PRAGMA defer_foreign_keys = on;\n" + body).encode())
            if not files:
                stg.import_sql(ledger_row(t, dg, n, key_fp).encode())
            elif skipped == len(files):  # every chunk was done but the closing ledger row was not
                stg.import_sql((ledger_row(t, dg, n, key_fp) + f"DELETE FROM {PROGRESS} WHERE phase = 'd1' AND tbl = '{t}';\n").encode())
            log(f"loaded {t}: {n} rows ({len(files)} file(s), {skipped} skipped)")
    if ov:
        ovsql = overlay_sql(ov, ss)
        ovd = hashlib.sha256(ovsql.encode()).hexdigest()
        if reload or ledger.get("_overlay", {}).get("digest") != ovd:
            stg.import_sql(
                (
                    "PRAGMA defer_foreign_keys = on;\n"
                    + ovsql
                    + ledger_row("_overlay", ovd, sum(ovc.values()), key_fp)
                ).encode()
            )
            log(f"overlay re-applied: {ovc}")
    if reload:
        stg.import_sql(b"DELETE FROM _staging_clone_lock;\n")
    # R2 placeholders (separate phase: --phase d1 stops here)
    r2 = {}
    if phase == "all" and (not only or "account_cvs" in only):
        r2 = r2_phase(a, log, acct, token, st, stg, cv_keys)
    manifest.update({"r2": r2, "elapsed_s": round(time.time() - t0)})
    (WORK / "manifest.json").write_text(json.dumps(manifest, indent=1))
    log(f"done in {time.time() - t0:.0f}s; reloaded {len(reload)} tables; r2 {r2}")
    return 0


def r2_phase(a, log, acct, token, st, stg, cv_keys):
    def ck(n):
        stg.import_sql(PROGRESS_DDL.encode() + b"\n" + progress_row("r2", "cv", n, "-").encode())

    return r2_put_all(
        acct, token, st["r2"], cv_keys, log,
        rps=getattr(a, "r2_rps", 20.0), checkpoint=getattr(a, "checkpoint", 2000), on_checkpoint=ck,
    )


def run_r2(a, log, acct, token, st, stg, prod, ps, only):
    cv_keys = collect_cv_keys(prod, ps)
    if not a.execute:
        log(f"dry-run r2: {len(cv_keys)} cv keys (use --execute)")
        return 0
    r2 = r2_phase(a, log, acct, token, st, stg, cv_keys)
    log(f"r2 phase done: {r2}")
    return 0


def overlay_delta() -> dict:
    return (
        overlay_counts(json.loads(OVERLAY_FILE.read_text()))
        if OVERLAY_FILE.exists()
        else {}
    )


def cmd_check(a, log, quiet=False):
    acct, token, st, stg, prod = connect(a.env)
    ps, ss = schema(prod), schema(stg)
    order = plan_tables(ps, ss, set(a.tables.split(",")) if a.tables else None)
    ovc = overlay_delta()
    pc, sc = counts(prod, order), counts(stg, order)
    bad = []
    rows = []
    for t in order:
        exp = pc[t] + ovc.get(t, 0)
        ok = sc[t] == exp
        rows.append((t, pc[t], ovc.get(t, 0), sc[t], ok))
        if not ok:
            bad.append(t)
    if not quiet:
        for t, p, o, s, ok in rows:
            log(
                f"{'OK  ' if ok else 'DIFF'} {t:32} prod {p:>9} overlay {o:>4} staging {s:>9}"
            )
        log(f"check: {'PASS' if not bad else 'FAIL ' + str(bad)}")
    return (0 if not bad else 1), rows


def cmd_verify(a, log):
    """Independent sample check: SAMPLE ids per table by rowid stride; non-masked columns equal, masked == mask(prod)."""
    acct, token, st, stg, prod = connect(a.env)
    masker = Masker(get_key())
    ps, ss = schema(prod), schema(stg)
    order = plan_tables(ps, ss, set(a.tables.split(",")) if a.tables else None)
    report, fails = [], 0
    for t in order:
        cols = ps[t]
        names = [c["name"] for c in cols]
        pk = pk_cols(cols)
        n = prod.query(f'SELECT COUNT(*) AS c FROM "{t}"')[0]["c"]
        k = max(1, n // SAMPLE)
        sample = prod.query(
            f'SELECT * FROM "{t}" WHERE rowid % {k} = 0 ORDER BY rowid LIMIT {SAMPLE}'
        )
        if not sample:
            report.append((t, 0, 0, 0, 0))
            continue
        got = {}
        for i in range(0, len(sample), 50):
            chunk = sample[i : i + 50]
            if len(pk) == 1:
                rows = stg.query(
                    f'SELECT * FROM "{t}" WHERE "{pk[0]}" IN ({",".join("?" * len(chunk))})',
                    [r[pk[0]] for r in chunk],
                )
            else:
                cond = " OR ".join(
                    "(" + " AND ".join(f'"{c}" = ?' for c in pk) + ")" for _ in chunk
                )
                rows = stg.query(
                    f'SELECT * FROM "{t}" WHERE {cond}',
                    [r[c] for r in chunk for c in pk],
                )
            for r in rows:
                got[tuple(r[c] for c in pk)] = r
        kept = masked = missing = bad = 0
        spec = T.get(t, {})
        for r in sample:
            s = got.get(tuple(r[c] for c in pk))
            if s is None:
                missing += 1
                continue
            m = masker.mask_row(t, r)
            for c in names:
                if m[c] != s[c] and not (isinstance(m[c], tuple)):
                    bad += 1
                elif isinstance(m[c], tuple) and s[c] is None and r[c] is not None:
                    bad += 1
                same_as_prod = s[c] == r[c] and r[c] not in (None, "")
                if (
                    c in spec
                    or t in ("account_profile_fields", "employer_source_fields")
                    and c == "value"
                ):
                    masked += 1
                    if same_as_prod and m[c] != r[c] and not isinstance(m[c], tuple):
                        bad += 1  # a masked column still carries the production value
                else:
                    kept += 1
        fails += missing + bad
        report.append((t, len(sample), kept, masked, missing + bad))
        log(
            f"verify {t:32} sample {len(sample):>3} kept-cols {kept:>6} masked-cols {masked:>6} defects {missing + bad}"
        )
    return (0 if not fails else 1), report


def cmd_evidence(a, log):
    rc1, rows = cmd_check(a, log, quiet=True)
    rc2, rep = cmd_verify(a, log)
    mf = (
        json.loads((WORK / "manifest.json").read_text())
        if (WORK / "manifest.json").exists()
        else {}
    )
    L = [
        "# Staging clone evidence 2026-12-10 (staging-gj vs production D1)",
        "",
        "Counts only; no personal data. Source: read-only paginated SELECTs on `greenjobs`; target: `greenjobs-staging` (staging-gj).",
        "",
        f"Count check: **{'PASS' if rc1 == 0 else 'FAIL'}**. Sample check ({SAMPLE} ids/table, rowid stride, independent query path): **{'PASS' if rc2 == 0 else 'FAIL'}**.",
        "",
        "Staging expected count = production count + synthetic matrix overlay rows (re-seeded fixtures).",
        "",
        "| table | prod | overlay | staging | match | sampled | kept cols checked | masked cols checked | defects |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|",
    ]
    rd = {t: r for t, *r in rep}
    for t, p, o, s, ok in rows:
        sm = rd.get(t, [0, 0, 0, 0])
        L.append(
            f"| {t} | {p} | {o} | {s} | {'yes' if ok else 'NO'} | {sm[0]} | {sm[1]} | {sm[2]} | {sm[3]} |"
        )
    L += [
        "",
        f"R2 placeholders: {mf.get('r2')}",
        f"Safety-net hits (email-shaped text in kept columns, masked): {mf.get('safety_hits')}",
        f"Run elapsed (s): {mf.get('elapsed_s')}",
        "",
    ]
    QA_DIR.mkdir(parents=True, exist_ok=True)
    (Path(a.evidence)).write_text("\n".join(L), encoding="utf-8")
    log(f"evidence written {a.evidence}")
    return 0 if rc1 == 0 and rc2 == 0 else 1


def cmd_reseed(a, log):
    """Re-apply overlay + matrix_signin.seed_sql (INSERT OR IGNORE) and confirm fixtures by id and label."""
    import importlib.util

    acct, token, st, stg, prod = connect(a.env)
    ss = schema(stg)
    sp = Path(__file__).with_name("matrix_signin.py")
    spec = importlib.util.spec_from_file_location("matrix_signin_seed", sp)
    ms = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ms  # dataclasses need the module registered
    spec.loader.exec_module(ms)
    sql = "PRAGMA defer_foreign_keys = on;\n"
    if OVERLAY_FILE.exists():
        sql += overlay_sql(json.loads(OVERLAY_FILE.read_text()), ss)
    sql += "".join(ms.seed_sql(s) for s in ("ie", "uk"))
    stg.import_sql(sql.encode())
    want = {
        f"employer-{w}-{s}": f"acct:matrix-employer-{w}-{s}"
        for w in ("a", "b")
        for s in ("ie", "uk")
    }
    bad = 0
    for label, aid in want.items():
        n = stg.query("SELECT COUNT(*) c FROM accounts WHERE id = ?", [aid])[0]["c"]
        m = stg.query(
            "SELECT COUNT(*) c FROM employer_accounts ea JOIN accounts a ON a.email_norm = ea.email_norm WHERE a.id = ?",
            [aid],
        )[0]["c"]
        log(f"reseed {label}: account {n}, employer link {m}")
        bad += n != 1 or m < 1
    sm = stg.query(
        "SELECT COUNT(*) c FROM accounts WHERE email_norm = ?", [ms.SMOKE_ACCOUNT]
    )[0]["c"]
    log(f"reseed smoke-account: {sm}")
    return 1 if bad or sm != 1 else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--reseed", action="store_true", help="re-seed matrix fixtures")
    ap.add_argument("--env", default=TARGET_ENV)
    ap.add_argument(
        "--execute", action="store_true", help="write to staging-gj (default: dry-run)"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="per-table COUNT(*) prod vs staging; exit 1 on difference",
    )
    ap.add_argument("--verify", action="store_true")
    ap.add_argument(
        "--evidence",
        nargs="?",
        const=str(EVIDENCE),
        default=None,
        help="run check+verify and write the evidence file",
    )
    ap.add_argument("--tables", default="")
    ap.add_argument("--phase", choices=("all", "d1", "r2"), default="all", help="d1 = tables only, r2 = CV placeholders only")
    ap.add_argument("--fresh", action="store_true", help="wipe + reload everything and reset progress (default: resume, never wipe)")
    ap.add_argument("--r2-rps", type=float, default=20.0, help="R2 PUT requests per second (default 20)")
    ap.add_argument("--chunk-mb", type=float, default=4.0, help="D1 import chunk size in MB (default 4)")
    ap.add_argument("--checkpoint", type=int, default=2000, help="R2 progress checkpoint every N puts")
    a = ap.parse_args(argv)
    log = make_logger()
    try:
        if a.reseed:
            return cmd_reseed(a, log)
        if a.evidence:
            return cmd_evidence(a, log)
        if a.check:
            return cmd_check(a, log)[0]
        if a.verify:
            return cmd_verify(a, log)[0]
        return cmd_run(a, log)
    except CloneError as e:
        log(f"FAIL: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
