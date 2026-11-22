"""Strategies export -> GreenJobs ACCOUNTS (D1 migration 0006): every candidate and employer account holder.

description: Operator ruling 2026-11-21: nobody loses access to their account at the switch. Reads the Strategies
  "Members registration details" (+ optional "Members profile data", "Jobs By Email", saved-jobs and CV files) and
  "Recruiters" exports of one site, by the REAL header names (strategies_mapping.json aliases), and emits idempotent
  SQL for accounts / account_sources / account_saved_jobs / account_cvs / employer_accounts / employers /
  alert_subscriptions. EVERY account holder is imported: no retention window and no consent filter on the holder's own
  account (they hold one). Alerts keep today's rule: only with recorded consent (strategies_import.consent_verdict)
  and always 'pending' (re-confirmed before any send). An absent or invalid email does not drop the account: it is
  imported as status 'needs_recovery' (staff re-attach it to a verified address; reconcile_accounts.py lists it).
  Same email on IE and UK (or on a candidate and an employer row) = one account. Zero data loss (2026-11-22, migration
  0007): every registration/profile column of a holder -> account_profile_fields (profile_fields.json); Recruiters
  entitlement columns -> employer_entitlements, every Recruiters column raw -> employer_source_fields; Jobs By Email
  rows are daily (as live). Dry run by default: a JSON summary
  with counts only (no email, name or phone). Run as `strategies_import.py --report accounts ...` or directly.
inputs: --site ie|uk; --registration-csv (repeat), --profiles-csv, --alerts-csv, --saved-jobs-csv (format requested
  from Strategies: CandidatePK, JobPK, DateAdded), --recruiters-csv, --cv-dir DIR (CV files named as CVName),
  --as-of, --emit-sql PATH, --cv-manifest-out PATH (CV upload plan), --report-out PATH, --done-sha256 FILE
outputs: stdout JSON summary; optional SQL (outside the repo; under <repo>/.tmp/ only when every input is a
  tests/**/fixtures/ synthetic file), CV manifest JSON, report JSON. No network, no D1 call.
exit codes: 0 ok / no-op, 2 usage or header error, 3 gate failure (unidentifiable rows above --max-reject-rate)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import strategies_import as si  # noqa: E402  (shared parser, converters, gates and path rules)

EXIT_OK, EXIT_USAGE, EXIT_GATE = 0, 2, 3
CV_MAX_BYTES = 5 * 1024 * 1024

# Saved jobs (the old wish list, jobWishList.asp): NOT in the 19 Nov header rows. This is the format we request from
# Strategies (IMPORT_MAPPING.md "Accounts: must request from Strategies"); the aliases are not real headers yet.
SAVED_JOBS_SPEC = {
    "fields": {
        "candidate_id": {
            "type": "id",
            "required": True,
            "max_len": 40,
            "aliases": ["CandidatePK", "CandidateFK"],
        },
        "job_id": {
            "type": "id",
            "required": True,
            "max_len": 40,
            "aliases": ["JobPK", "JobFK", "JobPk"],
        },
        "saved": {
            "type": "date",
            "on_invalid": "drop_value",
            "aliases": ["DateAdded", "SavedDate", "DateSaved", "CreateDate"],
        },
    },
}
MUST_REQUEST = [
    {
        "field": "saved jobs (wish list)",
        "why": "no report in the 19 Nov export lists a candidate's saved jobs",
        "ask": "one CSV per site: CandidatePK, JobPK, DateAdded",
    },
    {
        "field": "CV files",
        "why": "the registration/profile reports carry only CVName (a file name), not the file",
        "ask": "the CV files of every candidate with HasCV=1, named as CVName (or with an index CandidatePK, file name)",
    },
    {
        "field": "employer users beyond the main contact",
        "why": "Recruiters has one email + contactName per company",
        "ask": "every login user of each recruiter account: ClientPK, user email, user name",
    },
    {
        "field": "account status / last sign-in of employer users",
        "why": "Recruiters has no login date",
        "ask": "ClientPK, user email, LastLoggedIn",
    },
    {
        "field": "alert frequency",
        "why": "Jobs By Email has no frequency column (daily is assumed: the live jobsbyemail.asp page says matching jobs are emailed 'on a daily basis')",
        "ask": "Jobs By Email + Frequency",
    },
    {
        "field": "entitlement rules",
        "why": "Recruiters carries FeaturedAllowance, JobCredits, CVAccess, CVExpiry, CVCredits, AdAccess, AdExpiry, featureScore, Pending but not how Strategies spends them",
        "ask": "per column: unit (count, flag or date), what decrements it (post, feature, CV view), whether blank means none or unlimited; which allowance PremiumJob uses",
    },
]

PROFILE_FIELDS_PATH = HERE / "platform_worker" / "src" / "accounts" / "profile_fields.json"
PROFILE_VALUE_MAX = 20000
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Recruiters entitlement columns (REAL_HEADERS 19 Nov) -> employer_entitlements (migration 0007). Every Recruiters
# column (these included) is also kept raw in employer_source_fields.
ENTITLEMENT_COLUMNS = {
    "featured_allowance": ("FeaturedAllowance", "int"),
    "job_credits": ("JobCredits", "int"),
    "cv_access": ("CVAccess", "bool"),
    "cv_expiry": ("CVExpiry", "date"),
    "cv_credits": ("CVCredits", "int"),
    "ad_access": ("AdAccess", "bool"),
    "ad_expiry": ("AdExpiry", "date"),
    "feature_score": ("featureScore", "int"),
    "pending": ("Pending", "bool"),
}
TRUE_WORDS, FALSE_WORDS = {"1", "-1", "true", "yes", "y", "t", "on"}, {"0", "false", "no", "n", "f", "off"}


def load_profile_fields(path: Path = PROFILE_FIELDS_PATH) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    for rep in ("registration", "profiles"):
        doc[f"_by_{rep}"] = {
            si.norm_header(h): f["key"] for f in doc["fields"] for h in f[rep]
        }
        doc[f"_identity_{rep}"] = {si.norm_header(h) for h in doc["identity"][rep]}
    return doc


def clean_value(v: str | None) -> str:
    """The stored form of an export cell: control characters out, newlines kept (CRLF -> LF), ends trimmed."""
    if v is None:
        return ""
    return _CTRL.sub("", str(v).replace("\r\n", "\n").replace("\r", "\n")).strip()


def profile_values(reg_raw: dict | None, prof_raw: dict | None, reg_doc: dict, ctx: si.Ctx | None = None) -> dict[str, str]:
    """Every non-empty export cell of one holder (registration + profile rows of one site) -> {field key: value}.
    The profile row wins a shared key; a different registration value is kept as key__reg (zero data loss).
    A header not in profile_fields.json is kept under 'x_' + its normalised name (a column added later is never lost)."""
    out: dict[str, str] = {}
    reg: dict[str, str] = {}
    for rep, raw, dest in (("profiles", prof_raw, out), ("registration", reg_raw, reg)):
        by, ident = reg_doc[f"_by_{rep}"], reg_doc[f"_identity_{rep}"]
        for h, cell in (raw or {}).items():
            n = si.norm_header(h)
            if not n or n in ident:
                continue
            v = clean_value(cell)
            if not v:
                continue
            if len(v) > PROFILE_VALUE_MAX:
                if ctx is not None:
                    ctx.warn(by.get(n, n), "profile_value_truncated", f"len={len(v)}")
                v = v[:PROFILE_VALUE_MAX]
            key = by.get(n) or f"x_{n}"[:64]
            dest.setdefault(key, v)
    for k, v in reg.items():
        if k not in out:
            out[k] = v
        elif out[k].casefold() != v.casefold():
            out[f"{k}__reg"] = v
    return out


def profile_hash(values: dict[str, str]) -> str:
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _int(v: str) -> int | None:
    v = v.strip().replace(",", "")
    if not v:
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return int(f) if f == int(f) and 0 <= f <= 100000 else None


def _bool(v: str) -> int | None:
    w = v.strip().lower()
    return 1 if w in TRUE_WORDS else 0 if w in FALSE_WORDS else None


def entitlements_of(raw: dict, ctx: si.Ctx) -> dict:
    """Recruiters cells -> typed entitlements. A non-empty cell that does not parse is None + a warning (the raw value
    stays in employer_source_fields), never a guess."""
    by = {si.norm_header(h): clean_value(c) for h, c in (raw or {}).items()}
    out: dict = {}
    for k, (h, kind) in ENTITLEMENT_COLUMNS.items():
        v = by.get(si.norm_header(h), "")
        if kind == "int":
            val = _int(v)
        elif kind == "bool":
            val = _bool(v)
        else:
            val = si.parse_date(v, ctx.date_formats) if v else None
            val = val[:10] if val else None
        if v and val is None:
            ctx.warn(k, "entitlement_unreadable", si.safe_text_evidence(v))
        out[k] = val
    return out


def acct_id(seed: str) -> str:
    return "acct:" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def email_hash(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()


def cv_kind(head: bytes) -> tuple[str, str] | None:
    if head[:5] == b"%PDF-":
        return "pdf", "application/pdf"
    if head[:8] == bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]):
        return "doc", "application/msword"
    if head[:4] == b"PK\x03\x04" and b"word/" in head[:2_000_000]:
        return (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    return None


def read_rows(
    paths: list[Path],
    spec: dict,
    ctx: si.Ctx,
    report: str,
    done: set[str],
    files: list[dict],
):
    """Yield (file, line, values) per row. Only an unreadable identity (the id field) rejects a row; every other bad
    cell is dropped with a warning, so no account holder is lost to a stray cell."""
    fields = spec["fields"]
    for path in paths:
        data = si.read_csv(path)
        ctx.file = path.name
        summ = {
            "file": path.name,
            "report": report,
            "sha256": data["sha256"],
            "rows_in": 0,
            "rows_kept": 0,
            "rejected": 0,
            "skipped": None,
        }
        files.append(summ)
        if data["sha256"] in done:
            summ["skipped"] = "already_imported"
            continue
        if not data["header"]:
            continue
        colmap, missing, dupes = si.match_headers(spec, data["header"])
        if missing:
            raise si.UsageError(
                f"{path.name} ({report}): no header for required field(s) {', '.join(missing)}; "
                f"headers seen: {', '.join(si.show_header(h) for h in data['header'][:40])}"
            )
        width = len(data["header"])
        for line, cells in data["rows"]:
            ctx.line = line
            summ["rows_in"] += 1
            if len(cells) > width and not any(c.strip() for c in cells[width:]):
                cells = cells[:width]
            if len(cells) != width:
                ctx.rejects.append(
                    {
                        "file": path.name,
                        "row": line,
                        "column": None,
                        "reason": "ragged_row",
                        "evidence": f"{len(cells)} cells, expected {width}",
                    }
                )
                summ["rejected"] += 1
                continue
            vals: dict = {}
            bad = False
            for fname, idx in colmap.items():
                fs = fields[fname]
                try:
                    vals[fname] = si.convert(fname, fs, cells[idx], ctx)
                except si.RowReject as r:
                    if fs.get("required") and fs["type"] == "id":
                        ctx.rejects.append(
                            {
                                "file": path.name,
                                "row": line,
                                "column": fname,
                                "reason": r.reason,
                                "evidence": (r.evidence or "")[:40],
                            }
                        )
                        bad = True
                        break
                    ctx.warn(fname, r.reason + "_dropped", r.evidence or "")
                    vals[fname] = None
                if vals[fname] is None and cells[idx].strip() and fs["type"] == "email":
                    vals["_email_dropped"] = True  # a value was there but is not a usable address -> email_invalid
            if bad:
                summ["rejected"] += 1
                continue
            if any(
                fields[f].get("required")
                and fields[f]["type"] == "id"
                and not vals.get(f)
                for f in fields
            ):
                ctx.rejects.append(
                    {
                        "file": path.name,
                        "row": line,
                        "column": None,
                        "reason": "missing_id",
                        "evidence": "",
                    }
                )
                summ["rejected"] += 1
                continue
            summ["rows_kept"] += 1
            vals["_raw"] = dict(zip(data["header"], cells))  # every cell, by header: profile fields + entitlements
            yield path.name, line, vals


def lenient(rep: dict) -> dict:
    """A report spec where only the identity is required (email is not: an absent one -> needs_recovery)."""
    out = {"fields": {}, "require_one_of": []}
    for k, f in rep["fields"].items():
        g = dict(f)
        if g["type"] != "id":
            g["required"] = False
            g["on_invalid"] = "drop_value"
            if g["type"] == "text":
                g["on_too_long"] = "truncate"
        out["fields"][k] = g
    return out


def latest(a: dict | None, b: dict) -> dict:
    if a is None:
        return b
    return b if (b.get("_act") or "") >= (a.get("_act") or "") else a


def build(args: argparse.Namespace, mapping: dict) -> dict:
    site = args.site
    as_of = (
        date.fromisoformat(args.as_of)
        if args.as_of
        else datetime.now(timezone.utc).date()
    )
    ctx = si.Ctx(
        site=site,
        report="accounts",
        as_of=as_of,
        cutoff_iso="",
        date_formats=mapping["date_formats"],
    )
    done = set(si.read_id_list(Path(args.done_sha256))) if args.done_sha256 else set()
    files: list[dict] = []
    R = mapping["reports"]

    cands: dict[str, dict] = {}
    for _f, _l, v in read_rows(
        args.registration_csv,
        lenient(R["candidates"]),
        ctx,
        "registration",
        done,
        files,
    ):
        v["_act"] = v.get("last_login") or v.get("registered")
        cands[v["strategies_id"]] = latest(cands.get(v["strategies_id"]), v)
    profiles: dict[str, dict] = {}
    for _f, _l, v in read_rows(
        args.profiles_csv, lenient(R["profiles"]), ctx, "profiles", done, files
    ):
        v["_act"] = v.get("updated") or v.get("registered")
        profiles[v["candidate_id"]] = latest(profiles.get(v["candidate_id"]), v)
    for (
        cid,
        p,
    ) in (
        profiles.items()
    ):  # a profile row with no registration row is still an account holder
        if cid not in cands:
            cands[cid] = {
                "strategies_id": cid,
                "email": p.get("email"),
                "_act": p.get("_act"),
                "_profile_only": True,
            }
    alerts: dict[str, list[dict]] = {}
    for _f, _l, v in read_rows(
        args.alerts_csv, lenient(R["alerts"]), ctx, "alerts", done, files
    ):
        alerts.setdefault(v["candidate_id"], []).append(v)
    saved: dict[str, dict[str, str | None]] = {}
    for _f, _l, v in read_rows(
        args.saved_jobs_csv, SAVED_JOBS_SPEC, ctx, "saved_jobs", done, files
    ):
        saved.setdefault(v["candidate_id"], {})[v["job_id"]] = v.get("saved")
    recs: dict[str, dict] = {}
    for _f, _l, v in read_rows(
        args.recruiters_csv, lenient(R["recruiters"]), ctx, "recruiters", done, files
    ):
        v["_act"] = v.get("last_job_live") or v.get("registered")
        recs[v["strategies_id"]] = latest(recs.get(v["strategies_id"]), v)

    cv_dir = Path(args.cv_dir).expanduser().resolve() if args.cv_dir else None
    if cv_dir is not None and not cv_dir.is_dir():
        raise si.UsageError("--cv-dir is not a directory")

    accounts: dict[str, dict] = {}  # id -> account
    sources: list[dict] = []
    reg_doc = load_profile_fields()
    stats = {
        "candidates": 0,
        "employers": 0,
        "needs_recovery": {},
        "alerts_emitted": 0,
        "alerts_withheld_no_consent": 0,
        "saved_jobs": 0,
        "cv_referenced": 0,
        "cv_found": 0,
        "cv_not_supplied": 0,
        "cv_bad_file": 0,
        "shared_email_accounts": 0,
        "profile_fields": 0,
        "profile_fields_kept_twice": 0,
        "employer_entitlements": 0,
        "employer_source_fields": 0,
    }

    def account_for(kind: str, sid: str, email: str | None, raw_present: bool) -> dict:
        if email:
            aid = acct_id(f"email|{email}")
            a = accounts.get(aid)
            if a is None:
                a = accounts[aid] = {
                    "id": aid,
                    "email": email,
                    "status": "active",
                    "reason": None,
                }
            else:
                stats["shared_email_accounts"] += 1
            return a
        aid = acct_id(f"src|{site}|{kind}|{sid}")
        reason = "email_invalid" if raw_present else "email_absent"
        stats["needs_recovery"][reason] = stats["needs_recovery"].get(reason, 0) + 1
        a = accounts[aid] = {
            "id": aid,
            "email": None,
            "status": "needs_recovery",
            "reason": reason,
        }
        return a

    cvs: list[dict] = []
    alert_rows: list[dict] = []
    saved_rows: list[dict] = []
    for sid in sorted(cands):
        c = cands[sid]
        p = profiles.get(sid, {})
        email = c.get("email") or p.get("email")
        a = account_for(
            "candidate", sid, email, raw_present=bool(c.get("_email_dropped") or p.get("_email_dropped"))
        )
        stats["candidates"] += 1
        for k, val in (
            ("first_name", c.get("first_name")),
            ("last_name", c.get("last_name")),
            ("phone", c.get("phone")),
            ("location", p.get("location") or c.get("location")),
            ("headline", p.get("headline")),
            ("sectors_json", p.get("sectors")),
        ):
            if val and not a.get(k):
                a[k] = val
        cv_name = c.get("cv_filename") or p.get("cv_filename")
        prof = profile_values(c.get("_raw"), p.get("_raw"), reg_doc, ctx)
        stats["profile_fields"] += len(prof)
        stats["profile_fields_kept_twice"] += sum(1 for k in prof if k.endswith("__reg"))
        src = {
            "kind": "candidate",
            "sid": sid,
            "account": a,
            "employer_id": None,
            "email_hash": email_hash(email) if email else None,
            "cv_filename": cv_name,
            "profile": prof,
        }
        sources.append(src)
        if cv_name:
            stats["cv_referenced"] += 1
            f = (cv_dir / cv_name) if cv_dir else None
            if f is not None and f.resolve().is_relative_to(cv_dir) and f.is_file():
                b = f.read_bytes()
                kind = cv_kind(b[:2_000_100]) if len(b) <= CV_MAX_BYTES else None
                if kind is None:
                    stats["cv_bad_file"] += 1
                else:
                    sha = hashlib.sha256(b).hexdigest()
                    cvs.append(
                        {
                            "account": a,
                            "sid": sid,
                            "path": str(f),
                            "file": cv_name,
                            "sha256": sha,
                            "bytes": len(b),
                            "ext": kind[0],
                            "content_type": kind[1],
                            "key": f"accounts/{a['id']}/cv/import-{sha[:16]}.{kind[0]}",
                        }
                    )
                    stats["cv_found"] += 1
            else:
                stats["cv_not_supplied"] += 1
        for jid, when in sorted((saved.get(sid) or {}).items()):
            saved_rows.append(
                {"sid": sid, "job_id": si.stable_id(site, jid), "saved_at": when}
            )
            stats["saved_jobs"] += 1
        for al in alerts.get(sid, []):
            why = si.consent_verdict(c.get("consent"), c.get("consent_marketing"))
            aemail = al.get("email") or email
            if why or not aemail:
                stats["alerts_withheld_no_consent"] += 1
                continue
            rec = si.build(
                "alerts",
                R["alerts"],
                {**al, "email": aemail},
                ctx_alerts(ctx),
                {
                    "candidates": {
                        sid: {
                            "consent": c.get("consent"),
                            "marketing": c.get("consent_marketing"),
                            "act": "9999",
                        }
                    }
                },
            )
            alert_rows.append({"sid": sid, **rec})
            stats["alerts_emitted"] += 1
    for sid in sorted(recs):
        r = recs[sid]
        email = r.get("contact_email")
        a = account_for(
            "employer", sid, email, raw_present=bool(r.get("_email_dropped"))
        )
        stats["employers"] += 1
        if r.get("contact_name") and not a.get("first_name"):
            parts = r["contact_name"].split(" ", 1)
            a["first_name"], a["last_name"] = parts[0][:60], (
                parts[1][:60] if len(parts) > 1 else None
            )
        raw = {
            h: clean_value(v)[:PROFILE_VALUE_MAX]
            for h, v in (r.get("_raw") or {}).items()
            if clean_value(v) and si.norm_header(h) != si.norm_header("ClientPK")
        }
        ent = entitlements_of(r.get("_raw") or {}, ctx) if r.get("name") else None
        if ent is not None:
            stats["employer_entitlements"] += 1
            stats["employer_source_fields"] += len(raw)
        sources.append(
            {
                "kind": "employer",
                "sid": sid,
                "account": a,
                "employer_id": si.stable_id(site, sid),
                "email_hash": email_hash(email) if email else None,
                "cv_filename": None,
                "rec": r,
                "entitlements": ent,
                "source_fields": raw if ent is not None else {},
            }
        )
    return {
        "ctx": ctx,
        "files": files,
        "accounts": accounts,
        "sources": sources,
        "cvs": cvs,
        "alerts": alert_rows,
        "saved": saved_rows,
        "stats": stats,
        "as_of": as_of,
    }


def ctx_alerts(ctx: si.Ctx) -> si.Ctx:
    c = si.Ctx(
        site=ctx.site,
        report="alerts",
        as_of=ctx.as_of,
        cutoff_iso="",
        date_formats=ctx.date_formats,
    )
    return c


# --------------------------------------------------------------------------- SQL

L = si.sql_lit


def emit(res: dict, site: str, now: str, upserts: dict) -> str:
    out = [
        f"-- GreenJobs accounts import: site={site} generated={now}",
        "-- Idempotent (re-running converges; a holder's own edits, deletions and recoveries are never undone). Contains PII: never commit.",
        "-- Needs migration 0006_accounts.sql. Apply AFTER recruiters + jobs: npx wrangler@4 d1 execute <db> --remote --file=THIS_FILE",
    ]
    for a in res["accounts"].values():
        aid, email = a["id"], a.get("email")
        guard = (
            f"WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE email_norm = {L(email)} AND id <> {L(aid)})"
            if email
            else "WHERE 1"
        )
        out.append(
            "INSERT INTO accounts (id, email_norm, status, recovery_reason, first_name, last_name, phone, location, headline, sectors_json, origin, created_at, updated_at) "
            f"SELECT {L(aid)}, {L(email)}, {L(a['status'])}, {L(a.get('reason'))}, {L(a.get('first_name'))}, {L(a.get('last_name'))}, "
            f"{L(a.get('phone'))}, {L(a.get('location'))}, {L(a.get('headline'))}, {L(a.get('sectors_json') or '[]')}, 'import', {L(now)}, {L(now)} {guard} "
            "ON CONFLICT (id) DO UPDATE SET first_name = COALESCE(accounts.first_name, excluded.first_name), last_name = COALESCE(accounts.last_name, excluded.last_name), "
            "phone = COALESCE(accounts.phone, excluded.phone), location = COALESCE(accounts.location, excluded.location), headline = COALESCE(accounts.headline, excluded.headline), "
            "sectors_json = CASE WHEN accounts.sectors_json = '[]' THEN excluded.sectors_json ELSE accounts.sectors_json END "
            "WHERE accounts.status <> 'deleted' AND (accounts.first_name IS NULL OR accounts.last_name IS NULL OR accounts.phone IS NULL OR accounts.location IS NULL "
            "OR accounts.headline IS NULL OR accounts.sectors_json = '[]');"
        )
    for s in res["sources"]:
        a = s["account"]
        acc = (
            f"COALESCE((SELECT id FROM accounts WHERE email_norm = {L(a['email'])}), {L(a['id'])})"
            if a.get("email")
            else L(a["id"])
        )
        if s["kind"] == "employer":
            r = s["rec"]
            if r.get("name"):
                rec = {
                    "id": s["employer_id"],
                    "source_id": s["sid"],
                    "name": r["name"],
                    "name_norm": si.name_norm(r["name"]) or r["name"].lower(),
                    "contact_name": r.get("contact_name"),
                    "contact_email": r.get("contact_email"),
                    "phone": r.get("phone"),
                    "website": r.get("website"),
                    "logo_key": None,
                    "last_active_at": r.get("_act"),
                }
                table, params = si.params_for("recruiters", site, rec, now)
                out.append(si.render(upserts[table], params))
        out.append(
            "INSERT INTO account_sources (site, kind, source_id, account_id, employer_id, source_email_hash, cv_filename, imported_at) "
            f"VALUES ({L(site)}, {L(s['kind'])}, {L(s['sid'])}, {acc}, {L(s['employer_id'])}, {L(s['email_hash'])}, {L(s['cv_filename'])}, {L(now)}) "
            "ON CONFLICT (site, kind, source_id) DO UPDATE SET source_email_hash = excluded.source_email_hash, "
            "cv_filename = COALESCE(excluded.cv_filename, account_sources.cv_filename) "
            "WHERE (SELECT status FROM accounts WHERE id = account_sources.account_id) IS NOT 'deleted' "
            "AND (account_sources.source_email_hash IS NOT excluded.source_email_hash OR account_sources.cv_filename IS NOT COALESCE(excluded.cv_filename, account_sources.cv_filename));"
        )
        if s["kind"] == "employer" and a.get("email") and s["rec"].get("name"):
            # an existing row (disabled by staff or by a deletion) is never re-enabled by a re-run
            out.append(
                "INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) "
                f"SELECT {L(a['email'])}, {L(s['employer_id'])}, 'active', NULL, 'import', {L(now)}, {L(now)} "
                f"WHERE EXISTS (SELECT 1 FROM employers WHERE id = {L(s['employer_id'])}) "
                f"AND NOT EXISTS (SELECT 1 FROM accounts WHERE id = {acc} AND status = 'deleted') "
                "ON CONFLICT (email_norm, employer_id) DO NOTHING;"
            )
    for s in res["sources"]:
        if s["kind"] == "candidate" and s.get("profile"):
            # one statement per holder: every profile field; a holder's own edit (origin 'account') is never overwritten
            vals = ", ".join(f"({L(k)}, {L(v)})" for k, v in sorted(s["profile"].items()))
            out.append(
                "INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at) "
                f"SELECT a.id, {L(site)}, f.column1, f.column2, 'import', {L(now)} FROM (VALUES {vals}) AS f, "
                f"(SELECT id FROM accounts WHERE id = (SELECT account_id FROM account_sources WHERE site = {L(site)} AND kind = 'candidate' AND source_id = {L(s['sid'])}) "
                "AND status <> 'deleted') AS a WHERE 1 "
                "ON CONFLICT (account_id, site, field) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at "
                "WHERE account_profile_fields.origin = 'import' AND account_profile_fields.value IS NOT excluded.value;"
            )
        if s["kind"] == "employer" and s.get("entitlements") is not None:
            e, emp = s["entitlements"], s["employer_id"]
            cols = ["featured_allowance", "job_credits", "cv_access", "cv_expiry", "cv_credits", "ad_access", "ad_expiry", "feature_score", "pending"]
            # staff adjustments (source 'console') and any spend (a ledger row) win over a re-import
            out.append(
                f"INSERT INTO employer_entitlements (employer_id, site, {', '.join(cols)}, source, version, created_at, updated_at) "
                f"SELECT {L(emp)}, {L(site)}, {', '.join(L(e[c]) for c in cols)}, 'import', 1, {L(now)}, {L(now)} "
                f"WHERE EXISTS (SELECT 1 FROM employers WHERE id = {L(emp)}) "
                "ON CONFLICT (employer_id) DO UPDATE SET "
                + ", ".join(f"{c} = excluded.{c}" for c in cols)
                + ", updated_at = excluded.updated_at WHERE employer_entitlements.source = 'import' "
                "AND NOT EXISTS (SELECT 1 FROM employer_entitlement_ledger l WHERE l.employer_id = employer_entitlements.employer_id) AND ("
                + " OR ".join(f"employer_entitlements.{c} IS NOT excluded.{c}" for c in cols)
                + ");"
            )
            if s.get("source_fields"):
                vals = ", ".join(f"({L(k)}, {L(v)})" for k, v in sorted(s["source_fields"].items()))
                out.append(
                    "INSERT INTO employer_source_fields (employer_id, field, value, imported_at) "
                    f"SELECT {L(emp)}, f.column1, f.column2, {L(now)} FROM (VALUES {vals}) AS f WHERE EXISTS (SELECT 1 FROM employers WHERE id = {L(emp)}) "
                    "ON CONFLICT (employer_id, field) DO UPDATE SET value = excluded.value, imported_at = excluded.imported_at "
                    "WHERE employer_source_fields.value IS NOT excluded.value;"
                )
    live = lambda sid: (
        f"(SELECT account_id FROM account_sources WHERE site = {L(site)} AND kind = 'candidate' AND source_id = {L(sid)})"
    )
    not_deleted = (
        lambda sid: f"EXISTS (SELECT 1 FROM accounts WHERE id = {live(sid)} AND status <> 'deleted')"
    )
    for r in res["saved"]:
        out.append(
            "INSERT INTO account_saved_jobs (account_id, job_id, origin, saved_at) "
            f"SELECT {live(r['sid'])}, {L(r['job_id'])}, 'import', {L(r['saved_at'] or now)} WHERE {not_deleted(r['sid'])} "
            "ON CONFLICT (account_id, job_id) DO NOTHING;"
        )
    for r in res["alerts"]:
        out.append(
            "INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, created_at, updated_at) "
            f"SELECT {L(r['id'])}, {L(site)}, {L(r['email_norm'])}, {L(r['query_json'])}, {L(r['query_hash'])}, 'daily', 'pending', {L(now)}, {L(now)} "
            f"WHERE {not_deleted(r['sid'])} ON CONFLICT (site, email_norm, query_hash) DO NOTHING;"
        )
    for c in res["cvs"]:
        aid = live(c["sid"])
        out.append(
            "INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at) "
            f"SELECT {aid}, (SELECT COALESCE(MAX(version), 0) + 1 FROM account_cvs WHERE account_id = {aid}), {L(c['key'])}, {L(c['sha256'])}, "
            f"{c['bytes']}, {L(c['ext'])}, {L(c['content_type'])}, 'import', "
            f"CASE WHEN EXISTS (SELECT 1 FROM account_cvs WHERE account_id = {aid} AND status = 'current') THEN 'previous' ELSE 'current' END, {L(now)}, {L(now)} "
            f"WHERE {not_deleted(c['sid'])} AND NOT EXISTS (SELECT 1 FROM account_cvs WHERE store_key = {L(c['key'])}) "
            f"AND NOT EXISTS (SELECT 1 FROM account_cvs WHERE account_id = {aid} AND origin = 'import' AND sha256 = {L(c['sha256'])});"
        )
    for f in res["files"]:
        if not f["skipped"]:
            out.append(
                "INSERT OR IGNORE INTO account_import_batches (sha256, site, report, rows_in, rows_kept, imported_at) "
                f"VALUES ({L(f['sha256'])}, {L(site)}, {L(f['report'])}, {f['rows_in']}, {f['rows_kept']}, {L(now)});"
            )
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- CLI


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="strategies_import.py --report accounts",
        description=__doc__.split("\n")[2].strip(),
    )
    ap.add_argument("--site", required=True, choices=["ie", "uk"])
    for name in (
        "registration-csv",
        "profiles-csv",
        "alerts-csv",
        "saved-jobs-csv",
        "recruiters-csv",
    ):
        ap.add_argument(f"--{name}", action="append", default=[])
    ap.add_argument("--cv-dir")
    ap.add_argument("--as-of")
    ap.add_argument(
        "--max-reject-rate",
        type=si.ratio(0.0, 1.0, "--max-reject-rate"),
        default=0.0,
        help="unidentifiable rows (no readable CandidatePK/ClientPK) allowed; default 0: every holder or a loud stop",
    )
    ap.add_argument("--done-sha256")
    ap.add_argument("--emit-sql")
    ap.add_argument("--cv-manifest-out")
    ap.add_argument("--report-out")
    ap.add_argument("--mapping", default=str(si.DEFAULT_MAPPING))
    ap.add_argument("--upserts", default=str(si.DEFAULT_UPSERTS))
    return ap


def synthetic_only(paths: list[Path]) -> bool:
    return bool(paths) and all(
        si._within(p, si.REPO_ROOT) for p in paths
    )  # check_input allows only tests/**/fixtures/ in-repo


def run(argv: list[str]) -> tuple[int, dict]:
    args = parser().parse_args(argv)
    if not args.registration_csv and not args.recruiters_csv and not args.profiles_csv:
        raise si.UsageError("give --registration-csv and/or --recruiters-csv")
    for k in (
        "registration_csv",
        "profiles_csv",
        "alerts_csv",
        "saved_jobs_csv",
        "recruiters_csv",
    ):
        setattr(args, k, [si.check_input(p) for p in getattr(args, k)])
    inputs = [
        *args.registration_csv,
        *args.profiles_csv,
        *args.alerts_csv,
        *args.saved_jobs_csv,
        *args.recruiters_csv,
    ]
    if args.alerts_csv and not args.registration_csv:
        raise si.UsageError(
            "--alerts-csv needs --registration-csv (the Consent gate comes from the candidate row)"
        )
    mapping = si.load_mapping(Path(args.mapping))
    res = build(args, mapping)
    ctx: si.Ctx = res["ctx"]
    rows_in = sum(f["rows_in"] for f in res["files"])
    rejected = sum(f["rejected"] for f in res["files"])
    summary = {
        "tool": "accounts_import",
        "site": args.site,
        "files": res["files"],
        "accounts": len(res["accounts"]),
        "stats": res["stats"],
        "rejects": ctx.rejects[:50],
        "warnings": ctx.warnings[:50],
        "warnings_total": len(ctx.warnings),
        "must_request_from_strategies": MUST_REQUEST,
    }
    code = EXIT_OK
    if rows_in and rejected / rows_in > args.max_reject_rate:
        summary["status"] = "gate_failed"
        summary["gate"] = (
            f"{rejected} of {rows_in} rows have no readable account id (ceiling {args.max_reject_rate}); no SQL written"
        )
        code = EXIT_GATE
    else:
        summary["status"] = "ok"
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        allow_tmp = synthetic_only(inputs)
        if args.emit_sql and res["accounts"]:
            out = si.check_output(args.emit_sql, allow_tmp, inputs)
            si.atomic_write(
                out, emit(res, args.site, now, si.load_upserts(Path(args.upserts)))
            )
            summary["sql_written"] = True
        if args.cv_manifest_out:
            out = si.check_output(args.cv_manifest_out, allow_tmp, inputs)
            plan = [
                {
                    "account_id": c["account"]["id"],
                    "path": c["path"],
                    "key": c["key"],
                    "sha256": c["sha256"],
                    "content_type": c["content_type"],
                }
                for c in res["cvs"]
            ]
            si.atomic_write(
                out,
                json.dumps(
                    {
                        "site": args.site,
                        "cvs": plan,
                        "upload": "npx wrangler@4 r2 object put <bucket>/<key> --file <path> --content-type <content_type> --remote",
                    },
                    indent=2,
                )
                + "\n",
            )
    if args.report_out:
        si.atomic_write(
            si.check_output(args.report_out, True, inputs),
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        )
    return code, summary


def main(argv: list[str] | None = None) -> int:
    try:
        code, summary = run(list(sys.argv[1:] if argv is None else argv))
    except si.UsageError as e:
        print(
            json.dumps(
                {
                    "tool": "accounts_import",
                    "status": "error",
                    "exit_code": EXIT_USAGE,
                    "error": str(e),
                }
            )
        )
        return EXIT_USAGE
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
