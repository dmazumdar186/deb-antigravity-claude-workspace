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
  rows are daily (as live). Migration 0008 (2026-11-22): Jobs By Email rows with recorded consent are imported
  'active' (no re-confirmation; watermark = import time, so the first digest has only new jobs); rows without follow
  --alert-policy (panel 24 Nov; the client decides): hold (default) and consented_only = 'pending', NO mail, no
  alerts; carry = 'active' (alerts as service mail with one-click unsubscribe). No confirm mail unless
  --alert-confirm-mail (off); Consent = 0 is never carried; at most 10 per address per board (as live). Legacy
  recruiters flagged Pending keep posting rights (pending imported 0, counted: employers_legacy_pending_granted).
  No password hashes are imported (2026-11-24: password sign-in is off, members sign in by emailed link, and the
  DPA lists no password data). --suppression-csv:
  unsubscribes, bounces, complaints -> mail_suppression (honoured by every send). --mail-capacity: sends/day and the
  Resend plan for the given alert export. Migration 0010 (2026-11-22): Recruiters expiryEmail + Pending ->
  employer_mail_prefs (the job expiry reminder, listmail/expiry.js; a pending recruiter cannot post until staff
  approve); --credit-history-csv -> employer_credit_history (E19); --cv-folders-csv -> employer_cv_folders + items
  (E21, "Manage Folders"); --newsletter-csv -> newsletter_subscribers (E42: recorded consent -> active, none ->
  pending and never mailed, an explicit 0 / unsubscribed / suppressed address -> unsubscribed). Cross-site link check
  (9 Dec 2026: a client linked on ie only got a candidate page on uk): with --other-site-recruiters-csv, every company
  on both sites (same name_norm; phone / contact-email domain reported as corroboration) whose login is linked on one
  side only must be linked (--link-cross-site: confirmed pairs only, created_by 'import:cross-site') or listed in
  --cross-site-allowlist, else the run stops (exit 4, no SQL). Dry run by default: a JSON summary
  with counts only (no email, name or phone). Run as `strategies_import.py --report accounts ...` or directly.
inputs: --site ie|uk; --registration-csv (repeat), --profiles-csv, --alerts-csv, --saved-jobs-csv (format requested
  from Strategies: CandidatePK, JobPK, DateAdded), --recruiters-csv, --cv-dir DIR (+ --cv-index CSV CandidatePK,path
  [,SiteTag], or Email,path: email -> CandidatePK via this site's registration email, exact + case-insensitive;
  else <dir>/<site>/<CandidatePK|email>/<file> or <dir>/<site>/<email>.<ext>; never by bare CVName; ambiguous matches
  (incl. an email held by several candidates) refused + listed in cv_ambiguous, unknown emails in cv_unmatched),
  --alert-policy hold|consented_only|carry, --alert-confirm-mail,
  --as-of, --emit-sql PATH, --cv-manifest-out PATH (CV upload plan), --report-out PATH, --done-sha256 FILE,
  --suppression-csv (repeat) [+ --suppression-default],
  --mail-capacity [--members-total N], --credit-history-csv, --cv-folders-csv, --newsletter-csv (each repeatable),
  --other-site-recruiters-csv (repeat), --cross-site-allowlist JSON, --link-cross-site, --cross-site-detail-out PATH
outputs: stdout JSON summary (emails masked); optional SQL + CV manifest (member data: only inside $GJ_RUN_DIR,
  dpa_guard.py; under <repo>/.tmp/ only when every input is a
  tests/**/fixtures/ synthetic file), report JSON, cross-site detail JSON (member data, same path rules); stdout
  cross_site block holds counts + employer/account ids only. No network, no D1 call.
exit codes: 0 ok / no-op, 2 usage or header error, 3 gate failure (unidentifiable rows above --max-reject-rate),
  4 cross-site gate failure (one-sided logins neither linked nor allowlisted)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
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
        "field": "unsubscribes, bounces, complaints",
        "why": "no suppressed address may ever be mailed again (alerts and newsletter)",
        "ask": "Email, Type (unsubscribe / hard bounce / soft bounce / complaint), List, Date",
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
    {
        "field": "job / CV credit usage history",
        "why": "recruiters run a credit history report today (E19); no report in the 19 Nov export carries it",
        "ask": "ClientPK, Date, Type (Job / CV), Credits used, Ref (or JobCreditsUsed, CVCreditsUsed per month)",
    },
    {
        "field": "saved-candidate folders (Manage Folders)",
        "why": "recruiters' shortlists (E21) are in no report",
        "ask": "ClientPK, FolderPK, FolderName, CandidatePK, DateAdded, Notes",
    },
    {
        "field": "weekly newsletter recipients",
        "why": "who receives the newsletter today (E42) is in no report",
        "ask": "Email, Consent (or Marketing), Status (subscribed / unsubscribed), Date, and the sending system",
    },
    {
        "field": "expiryEmail meaning and the reminder timing",
        "why": "Recruiters carries expiryEmail (E17); read as an address or a yes/no flag, reminder sent EXPIRY_REMINDER_DAYS (default 3) before closing",
        "ask": "what expiryEmail holds, how many days before expiry Strategies sends the reminder, and its wording",
    },
]

# --------------------------------------------------------------------------- migration 0008

MAX_ALERTS_PER_EMAIL = 10  # live jobsbyemail.asp: "create up to 10 Job Alerts by Email" (listmail/alerts.js)
# Unsubscribes / bounces / complaints: NOT in the 19 Nov header rows ("full export" request). Accepted CSV: an email
# column, and a type column (or --suppression-default for a file of one kind), optional list and date columns.
SUPPRESSION_SPEC = {
    "require_one_of": [],
    "fields": {
        "email": {"type": "email", "required": False, "on_invalid": "drop_value", "max_len": 254,
                  "aliases": ["Email", "EmailAddress", "Email Address", "CandEmail", "Address", "Recipient"]},
    },
}
SUP_TYPE_ALIASES = ["Type", "Reason", "Event", "Status", "SuppressionType"]
SUP_LIST_ALIASES = ["List", "Channel", "ListName", "Mailing"]
SUP_DATE_ALIASES = ["Date", "DateAdded", "CreatedAt", "Timestamp", "When"]
SUP_KINDS = {  # normalised type -> (reason, scope, site); site None = the run's site, 'all' = both boards
    "unsubscribe": ("unsubscribe", "list", None),
    "hard_bounce": ("hard_bounce", "all", "all"),
    "complaint": ("complaint", "list", "all"),
    "soft_bounce": None,  # a temporary failure: the address may work; counted, not suppressed
}

# --------------------------------------------------------------------------- migration 0010 (E17, E19, E21, E42)
# None of these is in the 19 Nov header rows: the formats below are what we request from Strategies (MUST_REQUEST);
# the aliases are not real headers yet. strategies_full_import.py treats the OWNED_TABLES as owned here.

# Credit usage history (recruiter "credit history" report): one row per event or per month. A row has a kind column
# (Job / CV) and a quantity column, or one quantity column per kind (JobCreditsUsed, CVCreditsUsed): two rows.
CREDIT_HISTORY_SPEC = {
    "require_one_of": [],
    "fields": {
        "client_id": {
            "type": "id",
            "required": True,
            "max_len": 40,
            "aliases": ["ClientPK", "ClientFK", "RecruiterPK", "ClientID"],
        },
        "at": {
            "type": "date",
            "required": True,
            "on_invalid": "reject_row",
            "aliases": [
                "Date",
                "Month",
                "UsageDate",
                "DateUsed",
                "CreateDate",
                "Period",
            ],
        },
    },
}
CH_KIND_ALIASES = ["Type", "CreditType", "Kind", "Credit"]
CH_QTY_ALIASES = [
    "Credits",
    "Quantity",
    "Qty",
    "Used",
    "CreditsUsed",
    "Amount",
    "Number",
]
CH_WIDE = {
    "job": ["JobCreditsUsed", "JobCredits", "JobsUsed", "Jobs"],
    "cv": ["CVCreditsUsed", "CVCredits", "CVsUsed", "CVs"],
}
CH_REF_ALIASES = ["Ref", "Reference", "JobPK", "JobRef", "CandidatePK", "Description"]

# Saved-candidate folders ("Manage Folders"): one row per (folder, candidate); a folder with no candidate is a row
# with CandidatePK blank.
CV_FOLDERS_SPEC = {
    "require_one_of": [],
    "fields": {
        "client_id": {
            "type": "id",
            "required": True,
            "max_len": 40,
            "aliases": ["ClientPK", "ClientFK", "RecruiterPK"],
        },
        "folder": {
            "type": "text",
            "required": True,
            "on_invalid": "reject_row",
            "max_len": 120,
            "on_too_long": "truncate",
            "aliases": ["FolderName", "Folder", "Name"],
        },
        "folder_id": {
            "type": "id",
            "required": False,
            "on_invalid": "drop_value",
            "max_len": 40,
            "aliases": ["FolderPK", "FolderID", "FolderFK"],
        },
        "candidate_id": {
            "type": "id",
            "required": False,
            "on_invalid": "drop_value",
            "max_len": 40,
            "aliases": ["CandidatePK", "CandidateFK", "MemberPK"],
        },
        "added": {
            "type": "date",
            "on_invalid": "drop_value",
            "aliases": ["DateAdded", "AddedDate", "CreateDate", "Date"],
        },
        "note": {
            "type": "text",
            "on_invalid": "drop_value",
            "max_len": 2000,
            "on_too_long": "truncate",
            "aliases": ["Notes", "Note", "Comment"],
        },
    },
}

# Weekly newsletter recipients: Email + consent (Consent / Marketing / OptIn) + optional Status (Subscribed /
# Unsubscribed) and Date. Consent rule = strategies_import.consent_verdict (an explicit 0 always wins).
NEWSLETTER_SPEC = {
    "require_one_of": [],
    "fields": {
        "email": {
            "type": "email",
            "required": False,
            "on_invalid": "drop_value",
            "max_len": 254,
            "aliases": [
                "Email",
                "EmailAddress",
                "Email Address",
                "CandEmail",
                "Recipient",
            ],
        },
        "consent": {
            "type": "bool",
            "on_invalid": "drop_value",
            "aliases": ["Consent", "OptIn", "Opted In", "Subscribed"],
        },
        "marketing": {
            "type": "bool",
            "on_invalid": "drop_value",
            "aliases": ["Marketing", "MarketingConsent"],
        },
        "at": {
            "type": "date",
            "on_invalid": "drop_value",
            "aliases": [
                "Date",
                "DateAdded",
                "SubscribedDate",
                "ConsentDate",
                "CreateDate",
            ],
        },
    },
}
NL_STATUS_ALIASES = ["Status", "State"]
OWNED_TABLES = [
    "CreditHistory",
    "tblCreditHistory",
    "CreditUsage",
    "ClientCredits",
    "CreditLog",
    "Folders",
    "tblFolders",
    "CVFolders",
    "ClientFolders",
    "FolderCandidates",
    "FolderItems",
    "tblFolderCandidates",
    "Newsletter",
    "NewsletterSubscribers",
    "tblNewsletter",
    "NewsletterRecipients",
    "MailingList",
]


def owned_aliases() -> set[str]:
    """Every header this module reads beyond strategies_mapping.json (strategies_full_import's owned-column check)."""
    out: set[str] = set()
    for spec in (
        CREDIT_HISTORY_SPEC,
        CV_FOLDERS_SPEC,
        NEWSLETTER_SPEC,
        SUPPRESSION_SPEC,
    ):
        for f in spec["fields"].values():
            out |= set(f["aliases"])
    for al in (
        CH_KIND_ALIASES,
        CH_QTY_ALIASES,
        CH_REF_ALIASES,
        NL_STATUS_ALIASES,
        *CH_WIDE.values(),
        SUP_TYPE_ALIASES,
        SUP_LIST_ALIASES,
        SUP_DATE_ALIASES,
    ):
        out |= set(al)
    return out


def ch_kind(raw: str | None) -> str | None:
    t = re.sub(r"[^a-z]", "", (raw or "").lower())
    if t.startswith("cv") or "cv" in t or "candidate" in t:
        return "cv"
    if "job" in t or "post" in t or "advert" in t:
        return "job"
    return None


def ch_qty(raw: str | None) -> int | None:
    s = (raw or "").strip().replace(",", "")
    return int(s) if re.fullmatch(r"-?\d{1,6}", s) else None


def expiry_pref(raw: dict, contact: str | None) -> tuple[int, str | None]:
    """Recruiters expiryEmail -> (reminder on?, address). An address = reminders to it; a yes flag = to the employer's
    own login addresses; a no flag or blank = no reminder (what the recruiter gets today: nothing new is sent).
    """
    v = clean_value(raw_get(raw, ["expiryEmail", "ExpiryEmail"])).lower()
    if not v:
        return 0, None
    if len(v) <= 254 and si.EMAIL_RE.fullmatch(v):
        return 1, (None if v == (contact or "") else v)
    b = _bool(v)
    return (1 if b == 1 else 0), None


def sup_kind(raw: str | None) -> str | None:
    t = re.sub(r"[^a-z]", "", (raw or "").lower())
    if not t:
        return None
    if t in {"softbounce", "soft", "transient", "temporary", "deferred"}:
        return "soft_bounce"
    if "complain" in t or "spam" in t or t == "abuse":
        return "complaint"
    if "bounce" in t or t in {"hard", "invalid", "undeliverable", "permanent", "dead"}:
        return "hard_bounce"
    if "unsub" in t or "optout" in t or t in {"removed", "cancelled", "canceled"}:
        return "unsubscribe"
    return "unknown"


def sup_scope_for_list(raw: str | None) -> str | None:
    t = re.sub(r"[^a-z]", "", (raw or "").lower())
    if "newsletter" in t or "weekly" in t:
        return "newsletter"
    if "alert" in t or "jobsbyemail" in t or "jobbyemail" in t:
        return "alerts"
    return None  # blank, 'all' or unknown: every list mail


def list_hash(email: str) -> str:
    """The Worker's suppression hash (listmail/suppression.js listHash)."""
    return hashlib.sha256(f"gj-list|{email.strip().lower()}".encode("utf-8")).hexdigest()


def raw_get(raw: dict, aliases: list[str]) -> str | None:
    idx = {si.norm_header(h): v for h, v in (raw or {}).items()}
    for a in aliases:
        v = idx.get(si.norm_header(a))
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return None


# Resend plans (the Resend pricing page, read 2026-11-22): emails per month -> (plan, USD per month). No daily limit on
# any paid plan.
RESEND_PLANS = [
    (3_000, "Free", 0), (50_000, "Pro", 20), (100_000, "Pro 100k", 35), (200_000, "Scale 200k", 160),
    (500_000, "Scale 500k", 350), (1_000_000, "Scale 1M", 650), (1_500_000, "Scale 1.5M", 825),
    (2_500_000, "Scale 2.5M", 1150),
]


def mail_capacity(members: int, subscribers: int, alerts: int, members_total: int | None = None, headroom: float = 1.25,
                  days: int = 30, transactional_per_day: int = 0, plan_limit: int = 50_000) -> dict:
    """Sends per day at peak (every alert has a match that day: one digest per alert, as live) and the Resend plan.
    With members_total, the sample's alerts-per-member ratio is scaled to the whole membership."""
    ratio = (alerts / members) if members else 0.0
    peak_alerts = round(ratio * members_total) if members_total else alerts
    peak_day = peak_alerts + transactional_per_day
    cap = -(-int(peak_day * headroom * 100) // 100)
    month = peak_day * days
    plan = next((p for p in RESEND_PLANS if p[0] >= month), None)
    return {
        "sample": {"members": members, "subscribers": subscribers, "alerts": alerts, "alerts_per_member": round(ratio, 4)},
        "members_total": members_total,
        "peak_digests_per_day": peak_alerts,
        "transactional_per_day": transactional_per_day,
        "peak_sends_per_day": peak_day,
        "daily_cap_with_headroom": cap,
        "headroom": headroom,
        "peak_sends_per_month": month,
        "resend_pro_monthly_limit": plan_limit,
        "within_resend_pro": month <= plan_limit,
        "over_resend_pro_by": max(0, month - plan_limit),
        "plan_needed": ({"plan": plan[1], "emails_per_month": plan[0], "usd_per_month": plan[2]} if plan
                        else {"plan": "Enterprise (custom)", "emails_per_month": None, "usd_per_month": None}),
    }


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


ALERT_POLICIES = ("hold", "consented_only", "carry")
ALERT_POLICY_DEFAULT = "hold"  # the client (Keith) decides; until then alerts without recorded consent are held, unmailed
CV_INDEX_ID = ("CandidatePK", "candidate_id", "MemberID", "MemberPK")
CV_INDEX_PATH = ("path", "file", "FileName", "filename", "CVFile")
CV_INDEX_SITE = ("SiteTag", "site")
CV_INDEX_EMAIL = ("Email", "EmailAddress", "MemberEmail", "AccountEmail", "CandidateEmail")


def cv_email_index(cands: dict[str, dict]) -> dict[str, set[str]]:
    """email (lower-case) -> CandidatePKs, from THIS site's registration rows only (profile-only holders excluded)."""
    out: dict[str, set[str]] = {}
    for sid, c in cands.items():
        e = (c.get("email") or "").strip().lower()
        if e and not c.get("_profile_only"):
            out.setdefault(e, set()).add(sid)
    return out


def cv_linkage(
    site: str, cv_dir: Path | None, index: str | None, by_email: dict[str, set[str]] | None = None
) -> tuple[dict[str, Path], dict[str, str], list[dict]]:
    """(site, CandidatePK) -> CV file. Returns ({candidate_id: path}, {candidate_id: ambiguity reason}, unmatched).

    --cv-index CSV (CandidatePK or Email + path relative to --cv-dir [+ SiteTag]) is the primary join. Without it the
    layout <cv-dir>/<site>/<CandidatePK>/<one file> is used; <cv-dir>/<site>/<email>/<file> and
    <cv-dir>/<site>/<email>.<ext> are also read. Never a bare CVName. An email is mapped to a CandidatePK by an exact,
    case-insensitive match on this site's registration email (by_email): 0 matches -> listed in `unmatched`
    (masked email), >1 -> every candidate it names is refused as ambiguous; never guessed. Ambiguous = one candidate
    with several files, or one file claimed by several candidates: no link is made for any of them, each is listed."""
    links: dict[str, Path] = {}
    amb: dict[str, str] = {}
    unmatched: list[dict] = []
    by_email = by_email or {}
    if cv_dir is None:
        if index:
            raise si.UsageError("--cv-index needs --cv-dir (paths in the index are relative to it)")
        return links, amb, unmatched
    claims: dict[str, set[Path]] = {}

    def resolve_email(email: str, source: str, line: int | None) -> str | None:
        e = email.strip().lower()
        cids = by_email.get(e, set())
        if len(cids) == 1:
            return next(iter(cids))
        if not cids:
            unmatched.append(
                {"source": source, "line": line, "email": si.mask_email(e), "reason": "email_no_candidate_on_site"}
            )
        else:
            for c in cids:
                amb[c] = "email_matches_several_candidates"
        return None

    if index:
        ip = Path(index).expanduser().resolve()
        if not ip.is_file():
            raise si.UsageError("--cv-index not found")
        with ip.open(encoding="utf-8-sig", newline="") as fh:
            rd = csv.DictReader(fh)
            hdr = {si.norm_header(h): h for h in (rd.fieldnames or [])}

            def pick(names: tuple[str, ...]) -> str | None:
                return next((hdr[si.norm_header(n)] for n in names if si.norm_header(n) in hdr), None)

            hid, hpath, hsite = pick(CV_INDEX_ID), pick(CV_INDEX_PATH), pick(CV_INDEX_SITE)
            hmail = pick(CV_INDEX_EMAIL)
            if not (hid or hmail) or not hpath:
                raise si.UsageError("--cv-index needs a CandidatePK (or Email) column and a path column")
            for n, row in enumerate(rd, start=2):
                tag = (row.get(hsite) or "").strip().lower() if hsite else ""
                if tag and tag != site:
                    continue
                cid = (row.get(hid) or "").strip() if hid else ""
                rel = (row.get(hpath) or "").strip()
                mail = (row.get(hmail) or "").strip() if hmail else ""
                if not cid and "@" in mail:
                    mail_key = mail
                elif "@" in cid:  # an id column carrying member emails
                    mail_key, cid = cid, ""
                else:
                    mail_key = ""
                if not rel or not (cid or mail_key):
                    continue
                if mail_key:
                    cid = resolve_email(mail_key, "index", n) or ""
                    if not cid:
                        continue
                f = (cv_dir / rel).resolve()
                if not f.is_relative_to(cv_dir):
                    amb[cid] = "path_outside_cv_dir"
                    continue
                claims.setdefault(cid, set()).add(f)
    else:
        base = cv_dir / site
        if base.is_dir():
            for d in sorted(base.iterdir()):
                if d.is_dir():
                    fs = {f.resolve() for f in d.iterdir() if f.is_file()}
                    cid = resolve_email(d.name, "layout", None) if "@" in d.name else d.name
                elif d.is_file() and "@" in d.stem:  # <site>/<email>.<ext>
                    fs = {d.resolve()}
                    cid = resolve_email(d.stem, "layout", None)
                else:
                    continue
                if cid:
                    claims.setdefault(cid, set()).update(fs)
    owners: dict[Path, set[str]] = {}
    for cid, fs in claims.items():
        for f in fs:
            owners.setdefault(f, set()).add(cid)
    for cid, fs in claims.items():
        if cid in amb:
            continue
        if len(fs) > 1:
            amb[cid] = "several_files_for_one_candidate"
        elif len(fs) == 1:
            f = next(iter(fs))
            if len(owners[f]) > 1:
                amb[cid] = "one_file_for_several_candidates"
            else:
                links[cid] = f
    return links, amb, unmatched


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

    cv_dir = si.check_member_input(args.cv_dir, "--cv-dir (CV files)") if args.cv_dir else None
    if cv_dir is not None and not cv_dir.is_dir():
        raise si.UsageError("--cv-dir is not a directory")
    policy = getattr(args, "alert_policy", None) or ALERT_POLICY_DEFAULT
    if policy not in ALERT_POLICIES:
        raise si.UsageError(f"--alert-policy must be one of {', '.join(ALERT_POLICIES)}")
    confirm_mail = bool(getattr(args, "alert_confirm_mail", False))
    cv_links, cv_ambiguous, cv_unmatched = cv_linkage(
        site, cv_dir, getattr(args, "cv_index", None), cv_email_index(cands)
    )

    accounts: dict[str, dict] = {}  # id -> account
    sources: list[dict] = []
    reg_doc = load_profile_fields()
    stats = {
        "candidates": 0,
        "employers": 0,
        "needs_recovery": {},
        "alerts_emitted": 0,
        "alerts_active": 0,
        "alerts_pending_confirm_mail": 0,
        "alerts_pending_no_mail": 0,
        "alerts_over_cap": 0,
        "alert_policy": policy,
        "alerts_held_no_consent": 0,
        "alerts_carried_no_consent": 0,
        "alerts_withheld_no_email": 0,
        "suppressed": {},
        "suppression_not_suppressed_soft_bounce": 0,
        "suppression_email_unreadable": 0,
        "suppression_type_unknown_as_unsubscribe": 0,
        "saved_jobs": 0,
        "cv_referenced": 0,
        "cv_found": 0,
        "cv_not_supplied": 0,
        "cv_bad_file": 0,
        "cv_ambiguous": 0,
        "cv_unmatched": 0,
        "shared_email_accounts": 0,
        "profile_fields": 0,
        "profile_fields_kept_twice": 0,
        "employer_entitlements": 0,
        "employer_source_fields": 0,
        "employers_pending": 0,
        "employers_legacy_pending_granted": 0,
        "expiry_reminders_on": 0,
        "credit_history_rows": 0,
        "credit_history_unreadable": 0,
        "cv_folders": 0,
        "cv_folder_items": 0,
        "newsletter": {},
        "newsletter_email_unreadable": 0,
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
    per_addr: dict[str, int] = {}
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
        if cv_name or sid in cv_links or sid in cv_ambiguous:
            stats["cv_referenced"] += 1
            # Panel D L1.5 / exec CDO: the file is found by (site, CandidatePK), never by the bare CVName (two holders
            # with "CV.docx" would get each other's CV). An ambiguous match is refused and listed (cv_ambiguous).
            f = None if sid in cv_ambiguous else cv_links.get(sid)
            if f is not None and f.is_file():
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
                            "file": cv_name or f.name,
                            "sha256": sha,
                            "bytes": len(b),
                            "ext": kind[0],
                            "content_type": kind[1],
                            "key": f"accounts/{a['id']}/cv/import-{sha[:16]}.{kind[0]}",
                        }
                    )
                    stats["cv_found"] += 1
            elif sid in cv_ambiguous:
                stats["cv_ambiguous"] += 1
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
            if not aemail:
                stats["alerts_withheld_no_email"] += 1
                continue
            # recorded consent -> active (no re-confirmation); none -> pending + one confirm mail; Consent = 0 ->
            # pending, no mail (the holder confirms in the account). Nothing is withheld (zero data loss).
            verdict = "recorded" if why is None else ("refused" if c.get("consent") == 0 else "none")
            n_addr = per_addr.get(aemail, 0) + 1
            per_addr[aemail] = n_addr
            over = n_addr > MAX_ALERTS_PER_EMAIL
            rec = si.build(
                "alerts",
                R["alerts"],
                {**al, "email": aemail},
                ctx_alerts(ctx),
                {
                    "candidates": {
                        sid: {
                            # the consent decision is `verdict` above (status + mail); si.build only shapes the query
                            "consent": 1,
                            "marketing": 1,
                            "act": "9999",
                        }
                    }
                },
            )
            # Panel 24 Nov (A L2.4, B L2.3, C L2.3, D L3.2): no consent recorded -> NO confirm mail by default. The row
            # is imported per --alert-policy (operator/client decision, default 'hold'):
            #   hold            'pending', no mail, no alerts: held until the policy is decided (re-import converges)
            #   consented_only  'pending', no mail, no alerts: only consented alerts are ever sent
            #   carry           'active': alerts go out as service mail with the one-click unsubscribe (listmail/core.js)
            # An explicit Consent = 0 is never carried. --alert-confirm-mail (off) restores the one confirm mail for
            # held rows; the Worker also needs ALERT_RECONFIRM_ENABLED = "1" before any such mail is sent.
            carry = verdict == "none" and policy == "carry"
            status = "pending" if (over or (verdict != "recorded" and not carry)) else "active"
            mail_ok = 1 if (confirm_mail and status == "pending" and verdict == "none" and not over) else 0
            alert_rows.append({"sid": sid, **rec, "_status": status, "_verdict": verdict, "_mail_ok": mail_ok,
                               "_list_hash": list_hash(rec["email_norm"])})
            stats["alerts_emitted"] += 1
            stats["alerts_active"] += status == "active"
            stats["alerts_pending_confirm_mail"] += mail_ok
            stats["alerts_pending_no_mail"] += status == "pending" and not mail_ok
            stats["alerts_over_cap"] += over
            stats["alerts_held_no_consent"] += status == "pending" and verdict == "none" and not over
            stats["alerts_carried_no_consent"] += carry and status == "active"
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
            # Panel B L2.2: the meaning of Strategies' Pending is unseen, and a recruiter who posts today must still
            # post on 3 Dec (CUTOVER_RUNBOOK E6 "nothing is blocked on them"). An imported legacy recruiter keeps
            # posting rights: pending is imported 0; the source value stays in employer_source_fields and is counted
            # (employers_legacy_pending_granted, reconcile_accounts totals). Staff can still set pending in the console.
            if ent.get("pending") == 1:
                ent["pending"] = 0
                stats["employers_legacy_pending_granted"] += 1
        pref = None
        if r.get("name"):
            on, to = expiry_pref(r.get("_raw") or {}, email)
            pending = 1 if (ent or {}).get("pending") == 1 else 0
            pref = {"expiry_reminder": on, "expiry_to": to, "pending": pending}
            stats["employers_pending"] += pending
            stats["expiry_reminders_on"] += on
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
                "mail_prefs": pref,
            }
        )
    suppression: list[dict] = []
    for _f, _l, v in read_rows(getattr(args, "suppression_csv", []), SUPPRESSION_SPEC, ctx, "suppression", done, files):
        raw = v.get("_raw") or {}
        em = v.get("email")
        if not em:
            stats["suppression_email_unreadable"] += 1
            ctx.warn("email", "suppression_email_unreadable")
            continue
        t = raw_get(raw, SUP_TYPE_ALIASES)
        k = sup_kind(t) if t else getattr(args, "suppression_default", None)
        if k is None:
            raise si.UsageError(f"{ctx.file}: a row has no type ({', '.join(SUP_TYPE_ALIASES)}); give --suppression-default")
        if k == "unknown":
            stats["suppression_type_unknown_as_unsubscribe"] += 1
            ctx.warn("type", "suppression_type_unknown_as_unsubscribe", si.safe_text_evidence(t or ""))
            k = "unsubscribe"  # fail safe: an unreadable kind still stops every list mail
        if SUP_KINDS[k] is None:
            stats["suppression_not_suppressed_soft_bounce"] += 1
            continue
        reason, scope, ssite = SUP_KINDS[k]
        if reason == "unsubscribe":
            scope = sup_scope_for_list(raw_get(raw, SUP_LIST_ALIASES)) or scope
        when = raw_get(raw, SUP_DATE_ALIASES)
        when = si.parse_date(when, ctx.date_formats) if when else None
        suppression.append({"email": em, "hash": list_hash(em), "reason": reason, "scope": scope, "site": ssite or site, "at": when})
        key = f"{reason}:{scope}"
        stats["suppressed"][key] = stats["suppressed"].get(key, 0) + 1
    sup_hashes = {(sp["site"], sp["hash"]) for sp in suppression if sp["scope"] in ("all", "list", "newsletter")}

    # E19 credit usage history: every row kept as exported (raw_json), typed into kind / month / quantity
    credit_rows: list[dict] = []
    seen_ch: dict[str, int] = {}
    for _f, line, v in read_rows(getattr(args, "credit_history_csv", []), CREDIT_HISTORY_SPEC, ctx, "credit_history", done, files):
        raw = v.get("_raw") or {}
        at = v.get("at")
        parts: list[tuple[str, int]] = []
        k = ch_kind(raw_get(raw, CH_KIND_ALIASES))
        q = ch_qty(raw_get(raw, CH_QTY_ALIASES))
        if k and q is not None:
            parts.append((k, q))
        else:
            for kind, al in CH_WIDE.items():
                wq = ch_qty(raw_get(raw, al))
                if wq is not None:
                    parts.append((kind, wq))
        if not at or not parts:
            # never silently dropped: a loud reject with the row number (the reject-rate gate counts it)
            ctx.rejects.append({"file": ctx.file, "row": line, "column": None,
                                "reason": "credit_history_unreadable", "evidence": "no date" if not at else "no kind/quantity"})
            files[-1]["rejected"] += 1
            files[-1]["rows_kept"] -= 1
            stats["credit_history_unreadable"] += 1
            continue
        cells = {h: clean_value(c)[:2000] for h, c in raw.items() if clean_value(c)}
        ref = raw_get(raw, CH_REF_ALIASES)
        for kind, qty in parts:
            seed = json.dumps([site, v["client_id"], kind, at, qty, ref, sorted(cells.items())], ensure_ascii=False)
            n = seen_ch.get(seed, 0)
            seen_ch[seed] = n + 1  # identical rows stay distinct (occurrence index); re-runs converge
            rid = f"{site}:strat:ch-" + hashlib.sha256(f"{seed}|{n}".encode("utf-8")).hexdigest()[:24]
            credit_rows.append({"id": rid, "employer_id": si.stable_id(site, v["client_id"]), "kind": kind,
                                "period": at[:7], "at": at[:10], "quantity": qty, "ref": ref[:200] if ref else None,
                                "raw_json": json.dumps(cells, ensure_ascii=False, sort_keys=True)})
            stats["credit_history_rows"] += 1

    # E21 saved-candidate folders
    folders: dict[tuple[str, str], dict] = {}
    for _f, line, v in read_rows(getattr(args, "cv_folders_csv", []), CV_FOLDERS_SPEC, ctx, "cv_folders", done, files):
        name = (v.get("folder") or "").strip()
        if not name:
            ctx.rejects.append({"file": ctx.file, "row": line, "column": "folder", "reason": "folder_name_missing", "evidence": ""})
            files[-1]["rejected"] += 1
            files[-1]["rows_kept"] -= 1
            continue
        emp = si.stable_id(site, v["client_id"])
        f = folders.setdefault((emp, name.casefold()), {
            "id": f"{site}:fld:" + hashlib.sha256(f"{emp}|{name.casefold()}".encode("utf-8")).hexdigest()[:24],
            "employer_id": emp, "name": name, "source_id": v.get("folder_id"), "items": {}, "at": v.get("added")})
        if v.get("candidate_id"):
            it = f["items"].setdefault(v["candidate_id"], {"sid": v["candidate_id"], "note": None, "added": v.get("added")})
            if v.get("note") and not it["note"]:
                it["note"] = v["note"]
    stats["cv_folders"] = len(folders)
    stats["cv_folder_items"] = sum(len(f["items"]) for f in folders.values())

    # E42 newsletter recipients: consent honoured (strategies_import.consent_verdict), suppression honoured
    newsletter: dict[str, dict] = {}
    rank = {"unsubscribed": 2, "active": 1, "pending": 0}
    for _f, _l, v in read_rows(getattr(args, "newsletter_csv", []), NEWSLETTER_SPEC, ctx, "newsletter", done, files):
        raw = v.get("_raw") or {}
        em = v.get("email")
        if not em:
            stats["newsletter_email_unreadable"] += 1
            ctx.warn("email", "newsletter_email_unreadable")
            continue
        st_raw = re.sub(r"[^a-z]", "", (raw_get(raw, NL_STATUS_ALIASES) or "").lower())
        verdict = si.consent_verdict(v.get("consent"), v.get("marketing"))
        h = list_hash(em)
        if ("unsub" in st_raw or st_raw in {"optedout", "optout", "removed", "cancelled", "canceled", "inactive"}
                or verdict in ("candidate_consent_0", "candidate_marketing_0")
                or (site, h) in sup_hashes or ("all", h) in sup_hashes):
            status = "unsubscribed"
        elif verdict is None:
            status = "active"
        else:
            status = "pending"  # kept, never mailed (no confirm token, no expiry): consent was not recorded
        prev = newsletter.get(em)
        if prev is None or rank[status] > rank[prev["status"]]:
            newsletter[em] = {"email": em, "hash": h, "status": status, "at": v.get("at")}
    for r in newsletter.values():
        stats["newsletter"][r["status"]] = stats["newsletter"].get(r["status"], 0) + 1
    stats["cv_unmatched"] = len(cv_unmatched)
    return {
        "credit_history": credit_rows,
        "cv_folders": list(folders.values()),
        "newsletter": list(newsletter.values()),
        "suppression": suppression,
        "ctx": ctx,
        "files": files,
        "accounts": accounts,
        "sources": sources,
        "cvs": cvs,
        "alerts": alert_rows,
        "saved": saved_rows,
        "stats": stats,
        "cv_ambiguous": [{"candidate_id": k, "reason": v} for k, v in sorted(cv_ambiguous.items())],
        "cv_unmatched": cv_unmatched,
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
    for s in res["sources"]:
        pf = s.get("mail_prefs") if s["kind"] == "employer" else None
        if pf is None:
            continue
        emp = s["employer_id"]
        # E17: a staff change (source 'console') is never overwritten by a re-import
        out.append(
            "INSERT INTO employer_mail_prefs (employer_id, site, expiry_reminder, expiry_to, pending, source, created_at, updated_at) "
            f"SELECT {L(emp)}, {L(site)}, {pf['expiry_reminder']}, {L(pf['expiry_to'])}, {pf['pending']}, 'import', {L(now)}, {L(now)} "
            f"WHERE EXISTS (SELECT 1 FROM employers WHERE id = {L(emp)}) "
            "ON CONFLICT (employer_id) DO UPDATE SET expiry_reminder = excluded.expiry_reminder, expiry_to = excluded.expiry_to, "
            "pending = excluded.pending, updated_at = excluded.updated_at WHERE employer_mail_prefs.source = 'import' AND ("
            "employer_mail_prefs.expiry_reminder IS NOT excluded.expiry_reminder OR employer_mail_prefs.expiry_to IS NOT excluded.expiry_to "
            "OR employer_mail_prefs.pending IS NOT excluded.pending);"
        )
    for c in res.get("credit_history", []):
        out.append(
            "INSERT INTO employer_credit_history (id, employer_id, site, kind, period, at, quantity, ref, raw_json, origin, imported_at) "
            f"VALUES ({L(c['id'])}, {L(c['employer_id'])}, {L(site)}, {L(c['kind'])}, {L(c['period'])}, {L(c['at'])}, {c['quantity']}, "
            f"{L(c['ref'])}, {L(c['raw_json'])}, 'import', {L(now)}) ON CONFLICT (id) DO NOTHING;"
        )
    for f in res.get("cv_folders", []):
        # a folder the employer renamed or deleted in the new console stays as they left it (DO NOTHING)
        out.append(
            "INSERT INTO employer_cv_folders (id, employer_id, site, name, origin, source_id, created_at, updated_at) "
            f"VALUES ({L(f['id'])}, {L(f['employer_id'])}, {L(site)}, {L(f['name'])}, 'import', {L(f['source_id'])}, "
            f"{L(f['at'] or now)}, {L(now)}) ON CONFLICT DO NOTHING;"
        )
        for it in f["items"].values():
            acc = f"(SELECT account_id FROM account_sources WHERE site = {L(site)} AND kind = 'candidate' AND source_id = {L(it['sid'])})"
            out.append(
                "INSERT INTO employer_cv_folder_items (folder_id, item_key, account_id, candidate_source_id, note, origin, added_at) "
                f"SELECT {L(f['id'])}, {L('src:' + it['sid'])}, {acc}, {L(it['sid'])}, {L(it['note'])}, 'import', {L(it['added'] or now)} "
                f"WHERE EXISTS (SELECT 1 FROM employer_cv_folders WHERE id = {L(f['id'])} AND origin = 'import') "
                "ON CONFLICT (folder_id, item_key) DO UPDATE SET account_id = COALESCE(employer_cv_folder_items.account_id, excluded.account_id) "
                "WHERE employer_cv_folder_items.account_id IS NULL AND excluded.account_id IS NOT NULL;"
            )
    for n in res.get("newsletter", []):
        nid = f"{site}:nl:" + hashlib.sha256(f"{site}|{n['email']}".encode("utf-8")).hexdigest()[:24]
        sup = (
            f"(EXISTS (SELECT 1 FROM mail_suppression WHERE site IN ({L(site)}, 'all') AND email_hash = {L(n['hash'])} "
            "AND scope IN ('all','list','newsletter')) OR EXISTS (SELECT 1 FROM list_suppression WHERE "
            f"site = {L(site)} AND email_hash = {L(n['hash'])} AND reason = 'newsletter_unsubscribed'))"
        )
        st = f"CASE WHEN {sup} THEN 'unsubscribed' ELSE {L(n['status'])} END"
        consent = f"CASE WHEN {sup} THEN NULL ELSE {L(n['at'] or now)} END" if n["status"] == "active" else "NULL"
        unsub = f"CASE WHEN {sup} OR {L(n['status'])} = 'unsubscribed' THEN {L(n['at'] or now)} ELSE NULL END"
        # an unsubscribe (in the source or the suppression list) always wins; recorded consent upgrades a 'pending'
        # row; an unsubscribed row is never re-activated
        out.append(
            "INSERT INTO newsletter_subscribers (id, site, email_norm, status, consent_at, unsubscribed_at, created_at, updated_at) "
            f"VALUES ({L(nid)}, {L(site)}, {L(n['email'])}, {st}, {consent}, {unsub}, {L(now)}, {L(now)}) "
            "ON CONFLICT (site, email_norm) DO UPDATE SET status = excluded.status, "
            "consent_at = COALESCE(newsletter_subscribers.consent_at, excluded.consent_at), "
            "unsubscribed_at = COALESCE(newsletter_subscribers.unsubscribed_at, excluded.unsubscribed_at), confirm_token_hash = NULL, "
            "updated_at = excluded.updated_at WHERE newsletter_subscribers.status <> 'unsubscribed' AND ("
            "excluded.status = 'unsubscribed' OR (newsletter_subscribers.status = 'pending' AND excluded.status = 'active'));"
        )
    for sp in res["suppression"]:
        out.append(
            "INSERT INTO mail_suppression (site, email_hash, scope, reason, origin, source_at, created_at) "
            f"VALUES ({L(sp['site'])}, {L(sp['hash'])}, {L(sp['scope'])}, {L(sp['reason'])}, 'import', {L(sp['at'])}, {L(now)}) "
            "ON CONFLICT (site, email_hash, scope) DO NOTHING;"
        )
        where_site = "" if sp["site"] == "all" else f"site = {L(sp['site'])} AND "
        if sp["scope"] in ("all", "list", "alerts"):
            out.append(
                f"UPDATE alert_subscriptions SET status = 'unsubscribed', confirm_token_hash = NULL, updated_at = {L(now)} "
                f"WHERE {where_site}email_norm = {L(sp['email'])} AND status <> 'unsubscribed';"
            )
        if sp["scope"] in ("all", "list", "newsletter"):
            out.append(
                f"UPDATE newsletter_subscribers SET status = 'unsubscribed', updated_at = {L(now)} "
                f"WHERE {where_site}email_norm = {L(sp['email'])} AND status <> 'unsubscribed';"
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
        sup = (
            f"(EXISTS (SELECT 1 FROM mail_suppression WHERE site IN ({L(site)}, 'all') AND email_hash = {L(r['_list_hash'])} "
            "AND scope IN ('all','list','alerts')) OR EXISTS (SELECT 1 FROM list_suppression WHERE "
            f"site = {L(site)} AND email_hash = {L(r['_list_hash'])} AND reason IN ('alerts_unsubscribed','reconfirm_expired')))"
        )
        active = r["_status"] == "active"
        st = f"CASE WHEN {sup} THEN 'unsubscribed' ELSE {L(r['_status'])} END"
        consent_at = f"CASE WHEN {sup} THEN NULL ELSE {L(now)} END" if active else "NULL"
        # a suppressed address is imported 'unsubscribed' (kept, never mailed); recorded consent upgrades a 'pending'
        # row of an earlier import to 'active'; an unsubscribed or signup row is never touched
        out.append(
            "INSERT INTO alert_subscriptions (id, site, email_norm, query_json, query_hash, frequency, status, consent_at, created_at, updated_at) "
            f"SELECT {L(r['id'])}, {L(site)}, {L(r['email_norm'])}, {L(r['query_json'])}, {L(r['query_hash'])}, 'daily', {st}, {consent_at}, {L(now)}, {L(now)} "
            f"WHERE {not_deleted(r['sid'])} ON CONFLICT (site, email_norm, query_hash) DO "
            + (
                "UPDATE SET status = 'active', consent_at = excluded.consent_at, confirm_token_hash = NULL, updated_at = excluded.updated_at "
                "WHERE alert_subscriptions.status = 'pending' AND excluded.status = 'active' "
                "AND NOT EXISTS (SELECT 1 FROM alert_meta m WHERE m.sub_id = alert_subscriptions.id AND m.origin = 'signup');"
                if active
                else "NOTHING;"
            )
        )
        out.append(
            "INSERT INTO alert_import_consent (sub_id, verdict, mail_ok, created_at) "
            f"SELECT s.id, {L(r['_verdict'])}, {r['_mail_ok']}, {L(now)} FROM alert_subscriptions s WHERE s.site = {L(site)} "
            f"AND s.email_norm = {L(r['email_norm'])} AND s.query_hash = {L(r['query_hash'])} "
            "ON CONFLICT (sub_id) DO UPDATE SET verdict = excluded.verdict, mail_ok = excluded.mail_ok "
            "WHERE alert_import_consent.verdict IS NOT excluded.verdict OR alert_import_consent.mail_ok IS NOT excluded.mail_ok;"
        )
        if active:
            # digest watermark = the import: the first daily digest lists only jobs posted after the switch
            out.append(
                "INSERT INTO alert_meta (sub_id, origin, confirmed_at, last_digest_at, created_at, updated_at) "
                f"SELECT s.id, 'import', {L(now)}, {L(now)}, {L(now)}, {L(now)} FROM alert_subscriptions s WHERE s.site = {L(site)} "
                f"AND s.email_norm = {L(r['email_norm'])} AND s.query_hash = {L(r['query_hash'])} AND s.status = 'active' "
                "ON CONFLICT (sub_id) DO UPDATE SET confirmed_at = COALESCE(alert_meta.confirmed_at, excluded.confirmed_at), "
                "last_digest_at = COALESCE(alert_meta.last_digest_at, excluded.last_digest_at), updated_at = excluded.updated_at "
                "WHERE alert_meta.confirmed_at IS NULL OR alert_meta.last_digest_at IS NULL;"
            )
    for c in res["cvs"]:
        aid = live(c["sid"])
        out.append(
            "INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at, site) "
            f"SELECT {aid}, (SELECT COALESCE(MAX(version), 0) + 1 FROM account_cvs WHERE account_id = {aid}), {L(c['key'])}, {L(c['sha256'])}, "
            f"{c['bytes']}, {L(c['ext'])}, {L(c['content_type'])}, 'import', "
            f"CASE WHEN EXISTS (SELECT 1 FROM account_cvs WHERE account_id = {aid} AND status = 'current' AND site = {L(site)}) THEN 'previous' ELSE 'current' END, {L(now)}, {L(now)}, {L(site)} "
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


# --------------------------------------------------------------------------- cross-site link check
# 9 Dec 2026 (production): the same company is two employers rows (site ie + site uk, same name_norm) with different
# contact emails, and the import links a login only to the employer whose contact email it is. A client user linked
# on ie only signed in on uk and silently got a candidate page (329 ie/uk pairs; 110 logins at 58 companies one-sided).
# This check runs on every import (dry run included) when --other-site-recruiters-csv is given: each one-sided login
# must be linked (--link-cross-site, corroborated pairs only) or allowlisted, else the run stops with EXIT_CROSS_SITE.

EXIT_CROSS_SITE = 4
CROSS_SITE_CREATED_BY = "import:cross-site"
CROSS_SITE_LIST_CAP = 500  # open cases listed in the stdout summary (ids only); the full list goes to the detail file
FREE_MAIL = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "hotmail.com",
        "hotmail.co.uk",
        "hotmail.ie",
        "outlook.com",
        "outlook.ie",
        "live.com",
        "live.ie",
        "live.co.uk",
        "msn.com",
        "yahoo.com",
        "yahoo.co.uk",
        "yahoo.ie",
        "icloud.com",
        "me.com",
        "aol.com",
        "eircom.net",
        "btinternet.com",
        "protonmail.com",
        "proton.me",
        "mail.com",
        "gmx.com",
        "zoho.com",
    }
)


def phone_key(raw: str | None) -> str | None:
    """Digits of a phone number with the ie/uk country prefix and trunk 0 removed; None under 7 digits."""
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("00"):
        d = d[2:]
    for cc in ("353", "44"):
        if d.startswith(cc) and len(d) - len(cc) >= 7:
            d = d[len(cc) :]
            break
    d = d.lstrip("0")
    return d if len(d) >= 7 else None


def mail_domain(email: str | None) -> str | None:
    """The contact email's domain, or None for an absent address or a free-mail domain (no corroboration value)."""
    if not email or "@" not in email:
        return None
    dom = email.rsplit("@", 1)[1].strip().lower()
    return None if not dom or dom in FREE_MAIL else dom


def load_cross_site_allowlist(raw: str | None) -> list[dict]:
    """--cross-site-allowlist JSON: a list (or {"entries": [...]}) of {employer_id_pair: [a, b], account_id or
    email_hash, reason}. Holds ids and hashes only. Any malformed entry is a usage error (exit 2), never ignored.
    """
    if not raw:
        return []
    p = Path(raw).expanduser().resolve()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise si.UsageError(f"--cross-site-allowlist unreadable: {p.name}: {e}") from e
    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise si.UsageError(
            '--cross-site-allowlist: expected a JSON list or {"entries": [...]}'
        )
    out = []
    for i, e in enumerate(entries):
        pair = e.get("employer_id_pair") if isinstance(e, dict) else None
        if not (
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(x, str) and x for x in pair)
        ):
            raise si.UsageError(
                f"--cross-site-allowlist entry {i}: employer_id_pair must be two employer ids"
            )
        who = e.get("account_id") or e.get("email_hash") or e.get("email_norm_hash")
        if not isinstance(who, str) or not who.strip():
            raise si.UsageError(
                f"--cross-site-allowlist entry {i}: needs account_id or email_hash"
            )
        if not isinstance(e.get("reason"), str) or not e["reason"].strip():
            raise si.UsageError(
                f"--cross-site-allowlist entry {i}: needs a non-empty reason"
            )
        if "@" in who:
            raise si.UsageError(
                f"--cross-site-allowlist entry {i}: give the account id or email hash, not an email"
            )
        out.append(
            {
                "pair": frozenset(pair),
                "who": who.strip().lower(),
                "reason": e["reason"].strip(),
            }
        )
    return out


def read_other_site(
    args: argparse.Namespace, mapping: dict, other: str
) -> dict[str, dict]:
    """The other site's Recruiters rows by ClientPK (latest wins). Read in full: --done-sha256 never skips it and its
    rejects/warnings do not count against this site's gate."""
    ctx = si.Ctx(
        site=other,
        report="recruiters",
        as_of=datetime.now(timezone.utc).date(),
        cutoff_iso="",
        date_formats=mapping["date_formats"],
    )
    recs: dict[str, dict] = {}
    for _f, _l, v in read_rows(
        args.other_site_recruiters_csv,
        lenient(mapping["reports"]["recruiters"]),
        ctx,
        "recruiters_other_site",
        set(),
        [],
    ):
        tag = (v.get("site_tag") or "").strip().lower()
        if tag and tag != other:
            raise si.UsageError(
                f"--other-site-recruiters-csv: a row is tagged site '{tag}', expected '{other}' (wrong export?)"
            )
        v["_act"] = v.get("last_job_live") or v.get("registered")
        recs[v["strategies_id"]] = latest(recs.get(v["strategies_id"]), v)
    return recs


def cross_site_check(
    res: dict,
    site: str,
    other: str,
    other_recs: dict[str, dict],
    allow: list[dict],
    link: bool,
) -> dict:
    """Pair this site's and the other site's employers by name_norm; list every login linked on one side only.

    A pair is 'confirmed' when the phone or the (non free-mail) contact-email domain also matches; only confirmed
    pairs are auto-linked (--link-cross-site). Every case is resolved only by a link or an allowlist entry.
    Deterministic: sorted by employer ids, then account id."""
    mine: dict[str, list[dict]] = {}
    for s in res["sources"]:
        r = s.get("rec") or {}
        if s["kind"] != "employer" or not r.get("name"):
            continue
        nn = si.name_norm(r["name"]) or r["name"].lower()
        mine.setdefault(nn, []).append(
            {
                "id": s["employer_id"],
                "email": s["account"].get("email"),
                "phone": r.get("phone"),
                "name": r["name"],
            }
        )
    theirs: dict[str, list[dict]] = {}
    for sid, r in other_recs.items():
        if not r.get("name"):
            continue
        nn = si.name_norm(r["name"]) or r["name"].lower()
        theirs.setdefault(nn, []).append(
            {
                "id": si.stable_id(other, sid),
                "email": r.get("contact_email"),
                "phone": r.get("phone"),
                "name": r["name"],
            }
        )
    pairs, cases = [], []
    for nn in sorted(set(mine) & set(theirs)):
        for a in sorted(mine[nn], key=lambda x: x["id"]):
            for b in sorted(theirs[nn], key=lambda x: x["id"]):
                matched = []
                pa, pb = phone_key(a["phone"]), phone_key(b["phone"])
                if pa and pa == pb:
                    matched.append("phone")
                da, db = mail_domain(a["email"]), mail_domain(b["email"])
                if da and da == db:
                    matched.append("email_domain")
                confirmed = bool(matched)
                pairs.append(
                    {
                        "pair": [a["id"], b["id"]],
                        "matched_on": matched,
                        "confirmed": confirmed,
                    }
                )
                for holder, target in ((a, b), (b, a)):
                    em = holder["email"]
                    if not em or em == target["email"]:
                        continue  # no login to carry, or the same login is linked on both sides already
                    cases.append(
                        {
                            "employer_id_pair": [a["id"], b["id"]],
                            "account_id": acct_id(f"email|{em}"),
                            "email_hash": email_hash(em),
                            "linked_on": holder["id"],
                            "missing_on": target["id"],
                            "matched_on": matched,
                            "confirmed": confirmed,
                            "_email": em,
                            "_names": [a["name"], b["name"]],
                        }
                    )
    cases.sort(key=lambda c: (c["employer_id_pair"], c["account_id"], c["missing_on"]))
    used: set[int] = set()
    links = []
    for c in cases:
        hit = next(
            (
                i
                for i, e in enumerate(allow)
                if e["pair"] == frozenset(c["employer_id_pair"])
                and e["who"] in (c["account_id"], c["email_hash"])
            ),
            None,
        )
        if link and c["confirmed"]:
            c["resolution"] = "linked"
            links.append({"email": c["_email"], "employer_id": c["missing_on"]})
        elif hit is not None:
            c["resolution"] = "allowlisted"
            c["allow_reason"] = allow[hit]["reason"]
            used.add(hit)
        else:
            c["resolution"] = "open"
    open_cases = [c for c in cases if c["resolution"] == "open"]
    public = [
        {k: v for k, v in c.items() if not k.startswith("_") and k != "email_hash"}
        for c in open_cases
    ]
    summary = {
        "status": "failed" if open_cases else "ok",
        "other_site": other,
        "pairs_by_name": len(pairs),
        "pairs_confirmed": sum(p["confirmed"] for p in pairs),
        "pairs_unconfirmed": sum(not p["confirmed"] for p in pairs),
        "pairs_matched_on": {
            k: sum(k in p["matched_on"] for p in pairs)
            for k in ("phone", "email_domain")
        },
        "one_sided_logins": len(cases),
        "one_sided_logins_confirmed": sum(c["confirmed"] for c in cases),
        "one_sided_logins_unconfirmed": sum(not c["confirmed"] for c in cases),
        "linked": sum(c["resolution"] == "linked" for c in cases),
        "allowlisted": sum(c["resolution"] == "allowlisted" for c in cases),
        "open": len(open_cases),
        "open_cases": public[:CROSS_SITE_LIST_CAP],
        "open_cases_truncated": max(0, len(public) - CROSS_SITE_LIST_CAP),
        "allowlist_entries": len(allow),
        "allowlist_entries_unused": len(allow) - len(used),
    }
    detail = {
        "site": site,
        "other_site": other,
        "pairs": pairs,
        "cases": [
            {
                **{k: v for k, v in c.items() if not k.startswith("_")},
                "email_norm": c["_email"],
                "names": c["_names"],
            }
            for c in cases
        ],
    }
    return {"summary": summary, "links": links, "detail": detail}


def emit_cross_site(links: list[dict], now: str) -> str:
    """Extra employer_accounts rows for confirmed one-sided logins. Idempotent (ON CONFLICT DO NOTHING); a no-op
    until both the employer and a non-deleted account for the email exist (the second site's SQL completes it);
    a row staff disabled is never re-enabled."""
    out = [
        "-- cross-site links (--link-cross-site): confirmed ie/uk pairs only; created_by 'import:cross-site'"
    ]
    seen = set()
    for lk in links:
        key = (lk["email"], lk["employer_id"])
        if key in seen:
            continue
        seen.add(key)
        out.append(
            "INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) "
            f"SELECT {L(lk['email'])}, {L(lk['employer_id'])}, 'active', NULL, {L(CROSS_SITE_CREATED_BY)}, {L(now)}, {L(now)} "
            f"WHERE EXISTS (SELECT 1 FROM employers WHERE id = {L(lk['employer_id'])}) "
            f"AND EXISTS (SELECT 1 FROM accounts WHERE email_norm = {L(lk['email'])} AND status <> 'deleted') "
            "ON CONFLICT (email_norm, employer_id) DO NOTHING;"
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
        "suppression-csv",
        "credit-history-csv",
        "cv-folders-csv",
        "newsletter-csv",
    ):
        ap.add_argument(f"--{name}", action="append", default=[])
    ap.add_argument(
        "--suppression-default",
        choices=["unsubscribe", "hard_bounce", "complaint", "soft_bounce"],
        help="kind of every row of a --suppression-csv with no type column",
    )
    ap.add_argument("--mail-capacity", action="store_true", help="add sends/day + the Resend plan to the summary")
    ap.add_argument("--members-total", type=int, help="scale the sample's alerts-per-member to this membership")
    ap.add_argument("--transactional-per-day", type=int, default=0)
    ap.add_argument("--cv-dir")
    ap.add_argument(
        "--cv-index",
        help="CSV: CandidatePK or Email, path (relative to --cv-dir) [, SiteTag]; else <cv-dir>/<site>/<CandidatePK|email>/<file>",
    )
    ap.add_argument(
        "--alert-policy",
        choices=ALERT_POLICIES,
        default=ALERT_POLICY_DEFAULT,
        help="alerts without recorded consent: hold (default; pending, unmailed until decided) | consented_only | carry",
    )
    ap.add_argument(
        "--alert-confirm-mail",
        action="store_true",
        help="allow one 'Keep your job alerts?' mail per held row (off by default; Worker also needs ALERT_RECONFIRM_ENABLED)",
    )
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
    ap.add_argument(
        "--other-site-recruiters-csv",
        action="append",
        default=[],
        help="the OTHER site's Recruiters export: enables the cross-site link check (same company on ie and uk)",
    )
    ap.add_argument(
        "--cross-site-allowlist",
        help="JSON list of {employer_id_pair, account_id or email_hash, reason}: one-sided logins accepted as is",
    )
    ap.add_argument(
        "--skip-cross-site-gate",
        action="store_true",
        help="run without the other site's Recruiters export (9 Dec incident: the cross-site gate is on by default; "
        "skipping it must be explicit and is recorded in the summary)",
    )
    ap.add_argument(
        "--link-cross-site",
        action="store_true",
        help="emit employer_accounts rows (created_by 'import:cross-site') for one-sided logins of CONFIRMED pairs",
    )
    ap.add_argument(
        "--cross-site-detail-out",
        help="full cross-site detail JSON (emails + names: member data, same path rules as --emit-sql)",
    )
    ap.add_argument("--mapping", default=str(si.DEFAULT_MAPPING))
    ap.add_argument("--upserts", default=str(si.DEFAULT_UPSERTS))
    return ap


synthetic_only = si.synthetic_only  # check_input allows only tests/**/fixtures/ in-repo


def run(argv: list[str]) -> tuple[int, dict]:
    args = parser().parse_args(argv)
    if not (args.registration_csv or args.recruiters_csv or args.profiles_csv or args.suppression_csv
            or args.credit_history_csv or args.cv_folders_csv or args.newsletter_csv):
        raise si.UsageError("give --registration-csv and/or --recruiters-csv (or --suppression-csv)")
    for k in (
        "registration_csv",
        "profiles_csv",
        "alerts_csv",
        "saved_jobs_csv",
        "recruiters_csv",
        "suppression_csv",
        "credit_history_csv",
        "cv_folders_csv",
        "newsletter_csv",
    ):
        setattr(args, k, [si.check_input(p) for p in getattr(args, k)])
    args.other_site_recruiters_csv = [si.check_input(p) for p in args.other_site_recruiters_csv]
    if set(args.other_site_recruiters_csv) & set(args.recruiters_csv):
        raise si.UsageError("--other-site-recruiters-csv must be the other site's export, not this site's")
    if args.recruiters_csv and not args.other_site_recruiters_csv and not args.skip_cross_site_gate:
        raise si.UsageError(
            "--recruiters-csv needs --other-site-recruiters-csv (the other site's Recruiters export) so logins linked "
            "on one site only are caught; pass --skip-cross-site-gate to run without it"
        )
    if (args.link_cross_site or args.cross_site_allowlist or args.cross_site_detail_out) and not (
        args.other_site_recruiters_csv and args.recruiters_csv
    ):
        raise si.UsageError(
            "--link-cross-site / --cross-site-allowlist / --cross-site-detail-out need --recruiters-csv "
            "and --other-site-recruiters-csv"
        )
    allow = load_cross_site_allowlist(args.cross_site_allowlist)
    inputs = [
        *args.registration_csv,
        *args.profiles_csv,
        *args.alerts_csv,
        *args.saved_jobs_csv,
        *args.recruiters_csv,
        *args.suppression_csv,
        *args.credit_history_csv,
        *args.cv_folders_csv,
        *args.newsletter_csv,
        *args.other_site_recruiters_csv,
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
        "cv_ambiguous": res["cv_ambiguous"],  # candidate ids + reason only (refused CV links, panel D L1.5)
        "cv_unmatched": res["cv_unmatched"],  # email-keyed CVs with no candidate on this site (masked email only)
        "rejects": ctx.rejects[:50],
        "warnings": ctx.warnings[:50],
        "warnings_total": len(ctx.warnings),
        "must_request_from_strategies": MUST_REQUEST,
    }
    if args.mail_capacity:
        members = res["stats"]["candidates"]
        subs = len({r["email_norm"] for r in res["alerts"]})
        summary["mail_capacity"] = mail_capacity(
            members, subs, len(res["alerts"]), args.members_total, transactional_per_day=args.transactional_per_day
        )
    other = "uk" if args.site == "ie" else "ie"
    xs = None
    if args.other_site_recruiters_csv and args.recruiters_csv:
        xs = cross_site_check(
            res, args.site, other, read_other_site(args, mapping, other), allow, args.link_cross_site
        )
        summary["cross_site"] = xs["summary"]
    else:
        summary["cross_site"] = {
            "status": "skipped" if args.skip_cross_site_gate else "not_checked",
            "reason": "give --recruiters-csv and --other-site-recruiters-csv (the other site's Recruiters export) "
            "to check logins linked on one site only",
        }
    code = EXIT_OK
    if xs is not None and args.cross_site_detail_out:
        si.atomic_write(
            si.check_output(args.cross_site_detail_out, synthetic_only(inputs), inputs, member_data=True),
            json.dumps(xs["detail"], indent=2, ensure_ascii=False) + "\n",
        )
    if xs is not None and xs["summary"]["open"] and not (rows_in and rejected / rows_in > args.max_reject_rate):
        summary["status"] = "cross_site_failed"
        summary["gate"] = (
            f"{xs['summary']['open']} login(s) linked to a company on one site only (same company on {args.site} "
            f"and {other}); link them (--link-cross-site, confirmed pairs) or list them in --cross-site-allowlist; "
            "no SQL written"
        )
        code = EXIT_CROSS_SITE
    elif rows_in and rejected / rows_in > args.max_reject_rate:
        summary["status"] = "gate_failed"
        summary["gate"] = (
            f"{rejected} of {rows_in} rows have no readable account id (ceiling {args.max_reject_rate}); no SQL written"
        )
        code = EXIT_GATE
    else:
        summary["status"] = "ok"
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        allow_tmp = synthetic_only(inputs)
        if args.emit_sql and (res["accounts"] or res["suppression"] or res["credit_history"]
                              or res["cv_folders"] or res["newsletter"]):
            out = si.check_output(args.emit_sql, allow_tmp, inputs, member_data=True)
            sql = emit(res, args.site, now, si.load_upserts(Path(args.upserts)))
            if xs is not None and xs["links"]:
                sql += emit_cross_site(xs["links"], now)
            si.atomic_write(out, sql)
            summary["sql_written"] = True
        if args.cv_manifest_out:
            out = si.check_output(args.cv_manifest_out, allow_tmp, inputs, member_data=True)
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
                    "error": si.dpa_guard.scrub(str(e)),
                }
            )
        )
        return EXIT_USAGE
    print(si.dpa_guard.scrub(json.dumps(summary, indent=2, ensure_ascii=False)))
    return code


if __name__ == "__main__":
    sys.exit(main())
