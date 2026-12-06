"""Strategies "Download Reports" CSV -> GreenJobs D1: offline validator, mapper and SQL emitter.

description: Validates one Strategies report type (recruiters, candidates, profiles, jobs, applications)
  for one site against strategies_mapping.json: encoding/delimiter sniff, header aliases (fail loud on
  a required field with no header), hostile-input checks (formula / prompt injection, path traversal,
  control chars, invalid emails, max lengths), retention filter, cross-batch dedupe, and bounded
  yield / reject-rate gates. Dry run by default: prints a JSON summary that never carries a full
  email, name or phone. --emit-sql writes idempotent SQL (the exact upsert shapes of
  d1/upserts.sql) plus an import_batches skip-if-done row per input file.
  Jobs: classified by job_classifier.py (sectors + confidence, regions, job type, workplace, contract tags;
  job_facets + job_review rows of migration 0003). Operator ruling 2026-11-22 (zero data loss, customers see no
  change): EVERY job (live and expired) and EVERY application is emitted, with no retention cut and no consent
  filter (an application is the employer's record); closed jobs stay 410 on the board and visible to their
  employer. Every source row of those two reports, kept or refused, is also written verbatim to
  strategies_source_rows (migration 0009), plus job_strategies_meta (JobRef, counters), job_history (LastChange /
  EditedBy) and application_accounts (the member's own history); reconcile_jobs.py is the gate.
  Personal data (candidates, profiles) is OFF by default: --emit-sql for those reports needs
  --candidate-config (Keith's retention choice: reports, categories, date range, fields). Only consented rows
  (Consent/Marketing: no explicit 0 and at least one 1) and only the configured fields reach D1; the CSVs
  themselves stay in the raw archive. Jobs By Email -> pending alert subscriptions under the same consent rule.
  No network, no D1 call: the operator applies the SQL with `npx wrangler@4 d1 execute`.
inputs: --site ie|uk, --report TYPE (alerts = Jobs By Email; needs --candidates-csv), --csv PATH (repeatable; outside the repo, or tests/**/fixtures/),
  --candidate-config PATH (personal reports), --profiles-csv PATH (candidate categories), --include-closed, --taxonomy PATH,
  --uk-jobs-csv PATH (--site ie jobs: UK roles keep sterling via their greenjobs.co.uk twin, build_site's rule)
  or --report TYPE --sniff FILE: header row + first data row only; prints header names with a
  mapped/unmapped verdict, missing required fields and unknown headers, never a cell value
outputs: stdout JSON summary; optional --report-out (no PII; outside repo or <repo>/.tmp/);
  optional --emit-sql (member data: only inside this run's $GJ_RUN_DIR, dpa_guard.py; synthetic fixtures exempt)
exit codes: 0 ok / no-op, 2 usage, config or mapping error, 3 gate failure

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("Strategies data import").
Mapping doc: deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import html
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

EXIT_OK, EXIT_USAGE, EXIT_GATE = 0, 2, 3
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import dpa_guard  # noqa: E402  (DPA 8.2/8.4: member-data paths and the one masking helper)


def _find_repo_root() -> Path:
    for p in [HERE, *HERE.parents]:
        if (p / ".git").exists():
            return p
    return HERE.parents[2]


REPO_ROOT = _find_repo_root()
DEFAULT_MAPPING = HERE / "strategies_mapping.json"
DEFAULT_UPSERTS = REPO_ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1" / "upserts.sql"

REPORTS = ("recruiters", "candidates", "profiles", "jobs", "applications", "alerts")
TYPES = {"text", "email", "date", "int", "money", "bool", "list", "id", "url", "filename"}
MAX_FILE_BYTES = 200 * 1024 * 1024
RETENTION_MIN, RETENTION_MAX = 6, 84
STDOUT_ISSUE_CAP = 50
SITE_CURRENCY = {"ie": "EUR", "uk": "GBP"}
DEFAULT_UPSERTS_0003 = DEFAULT_UPSERTS.parent / "upserts_0003.sql"
DEFAULT_UPSERTS_0009 = DEFAULT_UPSERTS.parent / "upserts_0009.sql"
PERSONAL_REPORTS = ("candidates", "profiles", "applications")
CONSENT_GATED_REPORTS = (
    "candidates",
    "profiles",
)  # applications are the employer's record: always imported
FULL_HISTORY_REPORTS = (
    "jobs",
    "applications",
)  # no retention cut, every source row kept verbatim (0009)
SOURCE_ENTITY = {"jobs": "job", "applications": "application"}
CANDIDATE_FIELDS = ("first_name", "last_name", "phone", "home_location", "preferred_region", "headline", "sectors",
                    "cover_note")
DEFAULT_CANDIDATE_FIELDS = ["first_name", "last_name", "headline", "sectors", "preferred_region"]
LOGO_KEY_TEMPLATE = "strategies/{site}/logos/{filename}"
# GAP 7: the live boards' featured flags, captured by capture_live_brand.py (the Jobs export's FeaturedAdvert wins
# when it carries a value). Job logos need no import step: the Worker maps the Strategies job id / employer name to
# the captured file (render/brand.js); the Recruiters export has no logo column and the live pages expose no ClientPK.
DEFAULT_BRAND = REPO_ROOT / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "data" / "brand_live.json"
_BRAND: dict = {}


def live_featured(site: str, sid: str, path: Path = DEFAULT_BRAND) -> int:
    """1 when the live board showed this Strategies job as a featured advert on capture day, else 0."""
    if "sites" not in _BRAND:
        try:
            _BRAND.update(json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"sites": {}})
        except (OSError, ValueError) as e:
            print(f"WARN  {path.name}: {e}; featured flags default to 0", file=sys.stderr)
            _BRAND["sites"] = {}
    job = ((_BRAND.get("sites") or {}).get(site, {}).get("jobs") or {}).get(str(sid)) or {}
    return 1 if job.get("featured") else 0

CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
NUMERICISH_RE = re.compile(r"[+-][\d\s().\-/]*")
EMAIL_RE = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}")
EMAIL_IN_TEXT_RE = re.compile(r"[^\s@<>\"',;]+@[^\s@<>\"',;]+")
DIGITS_RE = re.compile(r"\d[\d\s()-]{5,}\d")
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}")
URL_RE = re.compile(r"https?://[^\s<>\"'`]+", re.I)
PROMPT_INJECTION_RE = re.compile(
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above) (?:instructions|prompts?)|disregard (?:all |the )?"
    r"(?:previous|prior|above)|system prompt|you are now|</?script|javascript:|<iframe|onerror\s*=",
    re.I,
)
BOOL_MAP = {"1": 1, "y": 1, "yes": 1, "true": 1, "on": 1, "t": 1, "x": 1,
            "0": 0, "n": 0, "no": 0, "false": 0, "off": 0, "f": 0}
PERIOD_MAP = {"year": "year", "yearly": "year", "annum": "year", "perannum": "year", "pa": "year", "annual": "year",
              "annually": "year", "peryear": "year", "day": "day", "daily": "day", "perday": "day", "pd": "day",
              "hour": "hour", "hourly": "hour", "perhour": "hour", "ph": "hour", "month": "month",
              "monthly": "month", "permonth": "month", "pm": "month"}
CURRENCY_MAP = {"eur": "EUR", "euro": "EUR", "euros": "EUR", "€": "EUR",
                "gbp": "GBP", "stg": "GBP", "sterling": "GBP", "£": "GBP"}


class UsageError(Exception):
    """Usage, config or mapping error -> exit 2."""


class RowReject(Exception):
    def __init__(self, reason: str, column: str | None, evidence: str = ""):
        super().__init__(reason)
        self.reason, self.column, self.evidence = reason, column, evidence


class RowExclude(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Raw:
    """A trusted SQL expression built by this script (never from input text)."""
    sql: str


# --------------------------------------------------------------------------- evidence (never PII)

def mask_email(s: str) -> str:
    return dpa_guard.mask_email(s)  # a***@d***.ie (DPA 8.4): one masking helper for every script


def safe_text_evidence(s: str) -> str:
    s = EMAIL_IN_TEXT_RE.sub(lambda m: mask_email(m.group(0)), s)
    s = DIGITS_RE.sub("#", s)
    s = CONTROL_RE.sub("?", s).replace("\n", " ").replace("\r", " ").replace("\t", " ")
    return s[:40]


def pii_shape(s: str) -> str:
    lead = s[:1]
    lead_part = f" lead={lead!r}" if lead and not lead.isalnum() else ""
    return f"len={len(s)}{lead_part}"[:40]


def evidence_for(value: str | None, spec: dict) -> str:
    if value is None:
        return ""
    s = str(value)
    if spec.get("type") == "email":
        return mask_email(s)
    if spec.get("pii"):
        return pii_shape(s)
    return safe_text_evidence(s)


# --------------------------------------------------------------------------- mapping

def norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", h).lower())


def load_mapping(path: Path) -> dict:
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise UsageError(f"mapping unreadable: {path.name}: {e}") from e
    if not isinstance(m, dict) or not isinstance(m.get("reports"), dict) or not m.get("date_formats"):
        raise UsageError("mapping: needs 'reports' and 'date_formats'")
    for r in REPORTS:
        rep = m["reports"].get(r)
        if not isinstance(rep, dict) or not isinstance(rep.get("fields"), dict):
            raise UsageError(f"mapping: report '{r}' needs 'fields'")
        if not rep.get("activity_chain") and rep.get("activity_from") != "candidates":
            raise UsageError(f"mapping: report '{r}' needs 'activity_chain' (or activity_from: candidates)")
        ign = rep.get("ignored_headers", [])
        if not isinstance(ign, list) or not all(isinstance(h, str) and norm_header(h) for h in ign):
            raise UsageError(f"mapping: report '{r}' ignored_headers must be a list of header names")
        for fname, spec in rep["fields"].items():
            if spec.get("type") not in TYPES:
                raise UsageError(f"mapping: {r}.{fname} has unknown type {spec.get('type')!r}")
            if spec.get("on_invalid", "reject_row") not in ("reject_row", "drop_value"):
                raise UsageError(f"mapping: {r}.{fname} bad on_invalid")
            if spec.get("on_too_long", "reject_row") not in ("reject_row", "truncate"):
                raise UsageError(f"mapping: {r}.{fname} bad on_too_long")
            aliases = spec.get("aliases")
            if not aliases or not all(isinstance(a, str) and norm_header(a) for a in aliases):
                raise UsageError(f"mapping: {r}.{fname} needs non-empty aliases")
        for f in rep.get("activity_chain", []):
            if f not in rep["fields"]:
                raise UsageError(f"mapping: {r} activity_chain names unknown field {f}")
    return m


def show_header(h: str) -> str:
    """A header name safe to print. A headerless export puts a data row here: mask emails and digit runs."""
    h = h.strip()
    if EMAIL_IN_TEXT_RE.search(h) or DIGITS_RE.search(h) or CONTROL_RE.search(h):
        return safe_text_evidence(h)
    return h[:60]


def match_headers(rep: dict, header: list[str]) -> tuple[dict[str, int], list[str], list[str]]:
    """Match headers to fields without raising. Returns (field->column index, missing required, duplicate headers).

    Matching is case/whitespace/punctuation-insensitive (norm_header) and alias order is a priority:
    the most specific alias of every field is tried before any field's second alias."""
    # A header that appears more than once is ambiguous (the real Jobs export lists ReferralAmount twice):
    # neither copy is mapped, so the import can never silently pick one; process() warns once per file.
    seen: dict[str, int] = {}
    for h in header:
        n = norm_header(h)
        if n:
            seen[n] = seen.get(n, 0) + 1
    index = {norm_header(h): i for i, h in enumerate(header) if norm_header(h) and seen[norm_header(h)] == 1}
    dupes: list[str] = []
    for h in header:
        n = norm_header(h)
        if n and seen[n] > 1 and show_header(h) not in dupes:
            dupes.append(show_header(h))
    fields = rep["fields"]
    mapped: dict[str, int] = {}
    claimed: set[int] = set()
    max_rank = max(len(f["aliases"]) for f in fields.values())
    for rank in range(max_rank):  # most specific alias first across all fields
        for fname, spec in fields.items():
            if fname in mapped or rank >= len(spec["aliases"]):
                continue
            idx = index.get(norm_header(spec["aliases"][rank]))
            if idx is not None and idx not in claimed:
                mapped[fname] = idx
                claimed.add(idx)
    missing = [f for f, s in fields.items() if s.get("required") and f not in mapped]
    for group in rep.get("require_one_of", []):
        if not any(g in mapped for g in group):
            missing.append("one of " + "/".join(group))
    return mapped, missing, dupes


def map_headers(report: str, rep: dict, header: list[str]) -> tuple[dict[str, int], dict[str, str], list[str], list[str]]:
    """Return (field->column index, field->header text, unmapped headers, duplicate headers).
    A required field with no matching header fails loud (UsageError, exit 2)."""
    fields = rep["fields"]
    mapped, missing, dupes = match_headers(rep, header)
    if missing:
        detail = "; ".join(
            f"{f} (aliases: {', '.join(fields[f]['aliases'])})" if f in fields else f for f in missing
        )
        raise UsageError(
            f"mapping: report '{report}' has no header for required field(s): {detail}. "
            f"Headers seen: {[show_header(h) for h in header]}. Duplicated (never mapped): {dupes}. "
            f"Add the real header as an alias in strategies_mapping.json "
            f"(run --sniff FILE to see every header's verdict)."
        )
    claimed = set(mapped.values())
    ignored = {norm_header(h) for h in rep.get("ignored_headers", [])}
    dup_norm = {norm_header(d) for d in dupes}
    unmapped = [show_header(header[i]) for i in range(len(header))
                if i not in claimed and norm_header(header[i]) and norm_header(header[i]) not in ignored | dup_norm]
    return mapped, {f: show_header(header[i]) for f, i in mapped.items()}, unmapped, dupes


def ignored_in(rep: dict, header: list[str], mapped: dict[str, int]) -> list[str]:
    """Real headers present in the file that the mapping deliberately does not import."""
    ignored = {norm_header(h) for h in rep.get("ignored_headers", [])}
    claimed = set(mapped.values())
    return [show_header(h) for i, h in enumerate(header) if i not in claimed and norm_header(h) in ignored]


# --------------------------------------------------------------------------- reading

def decode_bytes(raw: bytes, name: str, truncated: bool = False) -> tuple[str, str, bool]:
    """UTF-8 (BOM stripped) first, then Windows-1252. Returns (text, encoding, had_bom).
    truncated=True: raw is a prefix of the file, so a multi-byte char cut at the very end is not an error."""
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        return raw.decode("utf-8-sig"), "utf-8", bom
    except UnicodeDecodeError as e:
        if truncated and e.start >= len(raw) - 3 and e.reason == "unexpected end of data":
            return raw[:e.start].decode("utf-8-sig"), "utf-8", bom
    try:
        return raw.decode("cp1252"), "cp1252", bom
    except UnicodeDecodeError as e:
        raise UsageError(f"{name}: neither UTF-8 nor Windows-1252: {e}") from e


def sniff_delimiter(text: str) -> str:
    """The most frequent of , ; TAB | on the first non-blank line (the header); ',' when none."""
    first = next((ln for ln in io.StringIO(text) if ln.strip()), "")
    counts = {d: first.count(d) for d in (",", ";", "\t", "|")}
    return max(counts, key=lambda d: counts[d]) if max(counts.values()) else ","


def read_csv(path: Path) -> dict:
    raw = path.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        raise UsageError(f"{path.name}: {len(raw)} bytes exceeds the {MAX_FILE_BYTES}-byte ceiling; split the batch")
    text, encoding, _ = decode_bytes(raw, path.name)
    nul = text.count("\x00")
    text = text.replace("\x00", "")
    delimiter = sniff_delimiter(text)
    csv.field_size_limit(10 * 1024 * 1024)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows: list[tuple[int, list[str]]] = []
    header: list[str] | None = None
    try:
        for cells in reader:
            if header is None:
                if not any(c.strip() for c in cells):
                    continue
                header = [c.strip() for c in cells]
                continue
            if not any(c.strip() for c in cells):
                continue
            rows.append((reader.line_num, cells))
    except csv.Error as e:
        raise UsageError(f"{path.name}: CSV parse error near line {reader.line_num}: {e}") from e
    return {"sha256": hashlib.sha256(raw).hexdigest(), "encoding": encoding,
            "delimiter": {"\t": "tab"}.get(delimiter, delimiter), "header": header or [],
            "rows": rows, "nul_removed": nul}


# --------------------------------------------------------------------------- --sniff (header check, no values)

SNIFF_BYTES = 1024 * 1024


def sniff(path: Path, report: str, mapping: dict) -> tuple[int, dict]:
    """Read only the header row and the first data row of one file and say how its headers map.

    Prints header NAMES and a mapped/unmapped verdict per header, the required fields with no header,
    and the first data row's cell count against the header width (a wrong delimiter shows up here).
    No cell value is ever returned: candidate exports hold PII. Exit 0 when every required field maps,
    2 when one is missing (the same fail-loud rule the import applies)."""
    with path.open("rb") as fh:
        raw = fh.read(SNIFF_BYTES + 1)
    truncated = len(raw) > SNIFF_BYTES
    text, encoding, bom = decode_bytes(raw[:SNIFF_BYTES], path.name, truncated=truncated)
    text = text.replace("\x00", "")
    delimiter = sniff_delimiter(text)
    header: list[str] | None = None
    first: list[str] | None = None
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if header is None:
                header = [c.strip() for c in cells]
                continue
            first = cells
            break
    except csv.Error as e:
        raise UsageError(f"{path.name}: CSV parse error in the first rows: {e}") from e
    rep_ = mapping["reports"][report]
    fields = rep_["fields"]
    header = header or []
    mapped, missing, dupes = match_headers(rep_, header)
    by_col = {i: f for f, i in mapped.items()}
    ignored = {norm_header(h) for h in rep_.get("ignored_headers", [])}
    dup_norm = {norm_header(d) for d in dupes}

    def verdict(i: int, h: str) -> str:
        if i in by_col:
            return "mapped"
        n = norm_header(h)
        return "duplicate" if n in dup_norm else ("ignored" if n in ignored else "unmapped")
    verdicts = [{"header": show_header(h), "verdict": verdict(i, h), **({"field": by_col[i]} if i in by_col else {})}
                for i, h in enumerate(header) if norm_header(h)]
    status = "ok" if header and not missing else ("no_header" if not header else "missing_required")
    out = {
        "tool": "strategies_import", "mode": "sniff", "report": report, "file": path.name,
        "status": status, "exit_code": EXIT_OK if status == "ok" else EXIT_USAGE,
        "encoding": encoding, "bom": bom, "delimiter": {"\t": "tab"}.get(delimiter, delimiter),
        "headers": verdicts,
        "mapped": {f: show_header(header[i]) for f, i in mapped.items()},
        "missing_required": [{"field": f, "aliases": fields[f]["aliases"]} if f in fields else {"field": f} for f in missing],
        "unknown_headers": [v["header"] for v in verdicts if v["verdict"] == "unmapped"],
        "duplicate_headers": dupes,
        "first_row": None if first is None else {"cells": len(first), "width_matches": len(first) == len(header)},
    }
    return out["exit_code"], out


# --------------------------------------------------------------------------- cell conversion

@dataclass
class Ctx:
    site: str
    report: str
    as_of: date
    cutoff_iso: str
    date_formats: list[str]
    file: str = ""
    line: int = 0
    taxonomy_path: str | None = None
    rejects: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    flags: dict[str, int] = field(default_factory=lambda: {
        "formula_injection": 0, "prompt_injection": 0, "control_chars": 0, "truncated": 0, "nul_removed": 0})

    def warn(self, column: str | None, reason: str, evidence: str = "") -> None:
        self.warnings.append({"file": self.file, "row": self.line, "column": column,
                              "reason": reason, "evidence": evidence[:40]})


def parse_date(s: str, formats: list[str]) -> str | None:
    s = re.sub(r"\s+", " ", s.strip())
    for fmt in formats:
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        if not 1990 <= dt.year <= 2100:
            return None
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def parse_money(s: str) -> int | None:
    t = re.sub(r"[€£$,\s]|eur|gbp|stg", "", s.lower())
    mult = 1
    if t.endswith("k"):
        mult, t = 1000, t[:-1]
    if not re.fullmatch(r"\d+(?:\.\d+)?", t):
        return None
    v = int(round(float(t) * mult))
    return v if 0 <= v <= 10_000_000 else None


# B5.3 (3 Dec): Strategies' SalaryMin/SalaryMax arrive in minor units on the real export (Department of Housing
# 8751000 = the advert's EUR 87,510; Gaia 5000000-7500000 = "EUR 50,000-75,000"), and 0/0 means "Competitive
# salary" (no figure). Live D1 rendered "EUR 5000k" / "EUR 0" and /api/stats counted 0 disclosed. A pair is scaled
# down by 100 only when it is above build_site.annual_mid's 400k ceiling, every figure is a whole multiple of 100
# and the scaled figure fits under the ceiling; plain major-unit figures (40000) pass unchanged.
SALARY_CEILING = 400_000


def strategies_salary(lo, hi):
    """(sal_min, sal_max) in major units, or None for a 0 placeholder."""
    lo = None if lo == 0 else lo
    hi = None if hi == 0 else hi
    vals = [x for x in (lo, hi) if x is not None]
    if vals and max(vals) > SALARY_CEILING and all(x % 100 == 0 for x in vals) and max(vals) // 100 <= SALARY_CEILING:
        lo, hi = (None if lo is None else lo // 100), (None if hi is None else hi // 100)
    return lo, hi


def unsafe_filename_token(s: str) -> str | None:
    decoded = urllib.parse.unquote(s)
    for cand in (s, decoded):
        for tok in ("..", "/", "\\", ":"):
            if tok in cand:
                return tok
        if cand.startswith("~"):
            return "~"
    return None


def convert(fname: str, spec: dict, raw: str | None, ctx: Ctx):
    """Clean and type one cell. Returns the value or None; raises RowReject."""
    if raw is None:
        return None
    ftype = spec["type"]
    s = raw
    if CONTROL_RE.search(s):
        ctx.flags["control_chars"] += 1
        s = CONTROL_RE.sub("", s)
    leading_ws_formula = s.lstrip(" ")[:1] in ("\t", "\r", "\n") and s.strip() != ""
    s = s.strip()
    if ftype != "text":
        s = re.sub(r"\s+", " ", s)
    if not s:
        return None
    formula = leading_ws_formula or s[:1] in ("=", "@") or (
        s[:1] in ("+", "-") and len(s) > 1 and not NUMERICISH_RE.fullmatch(s))

    def invalid(reason: str, ev: str | None = None):
        if spec.get("on_invalid", "reject_row") == "drop_value":
            ctx.warn(fname, reason + "_dropped", ev if ev is not None else evidence_for(s, spec))
            return None
        raise RowReject(reason, fname, ev if ev is not None else evidence_for(s, spec))

    if formula:
        ctx.flags["formula_injection"] += 1
        if ftype not in ("text", "list"):
            return invalid("formula_injection")
        # Flag only (#11): the raw text goes to D1 unchanged, so the live board never shows a stray "'".
        # Neutralising is an export-time concern: this script writes no CSV (only SQL + a JSON report);
        # the Worker's toCsvCell() in platform_worker/src/validate.js neutralises on every CSV export.
        ctx.warn(fname, "formula_injection_flagged", evidence_for(s, spec))
    if ftype == "text":
        m = PROMPT_INJECTION_RE.search(s)
        if m:
            ctx.flags["prompt_injection"] += 1
            ctx.warn(fname, "prompt_injection_flagged", f"match={m.group(0)[:30]!r}")
    max_len, min_len = spec.get("max_len"), spec.get("min_len")
    if max_len and len(s) > max_len and ftype not in ("list",):
        if spec.get("on_too_long", "reject_row") == "truncate" and ftype == "text":
            ctx.flags["truncated"] += 1
            ctx.warn(fname, "truncated", f"len={len(s)} max={max_len}")
            s = s[:max_len].rstrip()
        else:
            raise RowReject("too_long", fname, f"len={len(s)} max={max_len}")
    if min_len and len(s) < min_len:
        raise RowReject("too_short", fname, f"len={len(s)} min={min_len}")

    if ftype == "text":
        return s
    if ftype == "id":
        s = re.sub(r"^(\d+)\.0+$", r"\1", s)
        return s if ID_RE.fullmatch(s) else invalid("invalid_id")
    if ftype == "email":
        e = s.lower()
        return e if len(e) <= 254 and EMAIL_RE.fullmatch(e) else invalid("invalid_email")
    if ftype == "date":
        d = parse_date(s, ctx.date_formats)
        return d if d else invalid("invalid_date")
    if ftype == "int":
        return int(s) if re.fullmatch(r"\d{1,12}", s) else invalid("invalid_int")
    if ftype == "money":
        v = parse_money(s)
        return v if v is not None else invalid("invalid_money")
    if ftype == "bool":
        b = BOOL_MAP.get(s.lower())
        return b if b is not None else invalid("invalid_bool")
    if ftype == "url":
        if spec.get("column") == "apply_url" and not s.lower().startswith("https://"):
            return invalid("invalid_url", "not https")
        if not URL_RE.fullmatch(s):
            return invalid("invalid_url", "not an http(s) url")
        return s
    if ftype == "filename":
        tok = unsafe_filename_token(s)
        if tok:
            return invalid("unsafe_filename", f"contains {tok!r} len={len(s)}")
        return s
    if ftype == "list":
        items: list[str] = []
        for part in re.split(r"[;|,]", s):
            p = part.strip()
            if not p:
                continue
            if p[:1] in "=+-@":
                ctx.warn(fname, "list_item_dropped", "formula-like item")
                continue
            if p not in items and len(p) <= 80:
                items.append(p)
        return json.dumps(items[:30], ensure_ascii=False)
    raise UsageError(f"unhandled type {ftype}")  # unreachable: load_mapping validated types


# --------------------------------------------------------------------------- record builders

def consent_verdict(consent, marketing) -> str | None:
    """None when a candidate may be imported / emailed, else the exclusion reason. Rule (engagement record +
    exec_CTO_CDO.md): an explicit 0 in Consent or Marketing always wins; otherwise at least one must be 1."""
    if consent == 0:
        return "candidate_consent_0"
    if marketing == 0:
        return "candidate_marketing_0"
    if consent != 1 and marketing != 1:
        return "candidate_no_affirmative_consent"
    return None


def load_candidate_config(path: Path) -> dict:
    """Keith's retention choice for personal data. Shape:
    {"enabled": true, "reports": ["candidates", "profiles", "applications"?], "active_since": "YYYY-MM-DD"?,
     "registered_from": "YYYY-MM-DD"?, "registered_to": "YYYY-MM-DD"?, "categories": ["Wind", ...]?,
     "fields": [subset of CANDIDATE_FIELDS]?  (default: names, headline, sectors, preferred region; never phone
     or home location unless listed)}"""
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise UsageError(f"--candidate-config unreadable: {e}") from e
    if not isinstance(cfg, dict) or cfg.get("enabled") is not True:
        raise UsageError("--candidate-config: 'enabled' must be true (candidate import is off by default)")
    unknown = set(cfg) - {"enabled", "reports", "active_since", "registered_from", "registered_to", "categories",
                          "fields", "note"}
    if unknown:
        raise UsageError(f"--candidate-config: unknown keys {sorted(unknown)}")
    reports = cfg.get("reports")
    if not isinstance(reports, list) or not reports or not set(reports) <= set(PERSONAL_REPORTS):
        raise UsageError(f"--candidate-config: 'reports' must list some of {list(PERSONAL_REPORTS)}")
    for k in ("active_since", "registered_from", "registered_to"):
        if cfg.get(k) is not None:
            try:
                date.fromisoformat(str(cfg[k]))
            except ValueError as e:
                raise UsageError(f"--candidate-config: {k} must be YYYY-MM-DD") from e
    cats = cfg.get("categories")
    if cats is not None and (not isinstance(cats, list) or not cats
                             or not all(isinstance(c, str) and c.strip() for c in cats)):
        raise UsageError("--candidate-config: 'categories' must be a non-empty list of names")
    fields = cfg.get("fields", DEFAULT_CANDIDATE_FIELDS)
    if not isinstance(fields, list) or not set(fields) <= set(CANDIDATE_FIELDS):
        raise UsageError(f"--candidate-config: 'fields' must be a subset of {list(CANDIDATE_FIELDS)}")
    return {**cfg, "fields": set(fields), "categories": {c.strip().lower() for c in cats} if cats else None}


def policy_filter(policy: dict, rec: dict, registered: str | None, sectors_json: str | None) -> None:
    """Date range and categories of the candidate config (RowExclude on a miss)."""
    if policy.get("active_since") and rec["_activity"][:10] < policy["active_since"]:
        raise RowExclude("config_inactive_before_active_since")
    if registered and policy.get("registered_from") and registered[:10] < policy["registered_from"]:
        raise RowExclude("config_registered_before_range")
    if registered and policy.get("registered_to") and registered[:10] > policy["registered_to"]:
        raise RowExclude("config_registered_after_range")
    if policy.get("categories") is not None:
        have = {str(x).strip().lower() for x in json.loads(sectors_json or "[]")}
        if not have & policy["categories"]:
            raise RowExclude("config_category_not_chosen")


def keep_field(policy: dict | None, name: str, value):
    """Minimisation: a personal field reaches D1 only when the config lists it."""
    if policy is None:
        return value
    return value if name in policy["fields"] else None


_CLASSIFIER: dict = {}


def classify_job(ctx, v: dict, rec: dict) -> dict:
    """job_classifier on one Strategies job. Strategies jobs are already live on the board, so the unfrozen-taxonomy
    rule does not hold them: only a low-confidence or conflicting sector is queued, and the job stays live
    (job_review.hold = 0). The source's own labels are a hint when the taxonomy maps them."""
    if "jc" not in _CLASSIFIER:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import job_classifier as jc  # noqa: PLC0415  (lazy: only the jobs report needs build_site)

        _CLASSIFIER["jc"] = jc
    jc = _CLASSIFIER["jc"]
    key = ctx.taxonomy_path or str(jc.TAXONOMY_PATH)
    if key not in _CLASSIFIER:
        try:
            _CLASSIFIER[key] = jc.load_taxonomy(Path(key))
        except jc.TaxonomyError as e:
            raise UsageError(str(e)) from e
    tax = _CLASSIFIER[key]
    try:
        jc.assert_canonical(tax)  # D1 facets are written with taxonomy.json only (one source of truth)
    except jc.TaxonomyError as e:
        raise UsageError(str(e)) from e
    labels = [str(x) for x in json.loads(rec.get("sectors_json") or "[]")]
    mapped = [tax.canon(x) for x in labels if tax.canon(x)]
    hint = {"sectors": mapped, "confidence": 1.0, "method": "source"} if mapped else None
    job = {"title": rec["title"], "employer": v.get("company_name") or "", "location": rec["location"],
           "region": rec.get("region") or "", "summary": rec.get("summary") or "",
           "description_html": rec["description"], "job_type": rec.get("job_type") or "", "source_sectors": labels}
    return jc.classify(job, ctx.site, tax, hint=hint, require_frozen=False)


# --------------------------------------------------------------------------- sterling (IE board, UK roles)

REDESIGN_SRC = REPO_ROOT / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"


def _bs():
    if "bs" not in _CLASSIFIER:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import build_site  # noqa: PLC0415  (lazy: only the IE jobs report needs the edition rule)

        _CLASSIFIER["bs"] = build_site
        _CLASSIFIER["places"] = (*build_site.place_words(REDESIGN_SRC), build_site.ni_place_words(REDESIGN_SRC))
    return _CLASSIFIER["bs"]


def _as_raw(r: dict) -> dict:
    """A Strategies jobs record in build_site's raw-job shape (what sterling_twins / sterling_correction read)."""
    return {"id": r.get("source_id"), "slug": "", "title": r.get("title"), "employer": r.get("_employer") or "",
            "location": r.get("location"), "region": r.get("region") or "", "summary": r.get("summary") or "",
            "currency": r.get("currency"), "salary_min": r.get("sal_min"), "salary_max": r.get("sal_max"),
            "salary_text": r.get("sal_text") or "", "period": r.get("period"), "posted": (r.get("posted_at") or "")[:10]}


def sterling_twin_index(uk_records: list[dict]) -> dict:
    """build_site.sterling_twins() over the UK site's Strategies jobs (same keys: id, slug, title + employer)."""
    idx: dict = {}
    for r in uk_records:
        j = _as_raw(r)
        if j["currency"] != "GBP" or not isinstance(j["salary_min"], (int, float)) and not isinstance(j["salary_max"], (int, float)):
            continue
        for key in (f"id:{str(j['id'] or '').strip()}",
                    f"te:{str(j['title'] or '').strip().lower()}|{str(j['employer'] or '').strip().lower()}"):
            if not key.endswith((":", "|")):
                idx.setdefault(key, []).append(j)
    return idx


def apply_sterling_rule(records: list[dict], twins: dict) -> dict[str, int]:
    """The staging seed's rule (build_site.sterling_correction): a role on the IE board whose location classes as UK
    and whose salary reads EUR (Strategies relabels the UK site's sterling figures, or the currency defaulted to the
    site) takes its greenjobs.co.uk twin's GBP figures when a twin with the same numbers exists. An explicit GBP
    cell stays GBP. Without a twin the euros stay (never invent sterling). Returns counts for the summary."""
    bs = _bs()
    ie_p, uk_p, ni_p = _CLASSIFIER["places"]
    out = {"uk_roles": 0, "kept_gbp": 0, "restored_gbp": 0, "eur_unverified": 0}
    for r in records:
        j = _as_raw(r)
        if bs.loc_class(j, ie_p, uk_p, "ie", ni_p) != "uk":
            continue
        out["uk_roles"] += 1
        if j["currency"] == "GBP":
            out["kept_gbp"] += 1
            continue
        fix = bs.sterling_correction(j, "uk", twins)
        if fix:
            r.update(sal_min=fix["salary_min"], sal_max=fix["salary_max"], currency="GBP",
                     sal_text=fix["salary_text"] or r.get("sal_text"), period=fix.get("period") or r.get("period"))
            out["restored_gbp"] += 1
        elif j["currency"] == "EUR" and (j["salary_min"] is not None or j["salary_max"] is not None):
            out["eur_unverified"] += 1
    return out


def text_currency(text) -> str | None:
    """GBP / EUR when a salary text names exactly one currency (sign or word), else None."""
    s = str(text or "").lower()
    gbp = "£" in s or re.search(r"\b(gbp|stg|sterling)\b", s) is not None
    eur = "€" in s or re.search(r"\b(eur|euros?)\b", s) is not None
    return "GBP" if gbp and not eur else ("EUR" if eur and not gbp else None)


def stable_id(site: str, sid: str) -> str:
    return f"{site}:strat:{sid}"


# ----------------------------------------------------------------- rescue rules (zero data loss, 2026-11-28)
# The first real test import (27 Nov) refused 286 jobs on the D1 CHECK limits (title 3..160, description 20..20000,
# location 1..120) and so orphaned 1,000 applications. A refused job never reaches the board or its employer's
# console. Rescue instead: fit the value into the limit, flag it (flags["rescued_<rule>"] + a warning with the
# evidence), and keep the verbatim source row (strategies_source_rows) as the full original. Nothing is dropped.

TITLE_MIN, TITLE_MAX, DESC_MIN, DESC_MAX, LOC_MAX, NAME_MAX = 3, 160, 20, 20000, 120, 120
NOT_STATED = "Not stated"
UNKNOWN_JOB_SID = "no-job-id"


def rescued(ctx: Ctx, column: str, rule: str, evidence: str = "") -> None:
    key = f"rescued_{rule}"
    ctx.flags[key] = ctx.flags.get(key, 0) + 1
    ctx.warn(column, key, evidence)


def fit(text: str, limit: int, marker: str = "\u2026") -> str:
    return text if len(text) <= limit else text[: limit - len(marker)].rstrip() + marker


def rescue_title(v: dict, ctx: Ctx, fallback: str) -> str:
    # 3 Dec switch: Strategies exports titles HTML-escaped ("Building &amp; Infrastructure"); a title is plain text
    t = re.sub(r"\s+", " ", html.unescape(str(v.get("title") or ""))).strip()
    company = str(v.get("company_name") or v.get("job_company") or "").strip()
    if not t:
        t = str(v.get("job_ref") or "").strip() or fallback
        rescued(ctx, "title", "title_missing", t[:40])
    if len(t) < TITLE_MIN:
        short = t
        t = f"{t} ({company})" if company else f"{t} (job)"
        if len(t) < TITLE_MIN:
            t = f"{t} role"
        rescued(ctx, "title", "title_short", f"len={len(short)}")
    if len(t) > TITLE_MAX:
        rescued(ctx, "title", "title_long", f"len={len(t)} max={TITLE_MAX}")
        t = fit(t, TITLE_MAX)
    return t


def rescue_description(v: dict, ctx: Ctx, title: str, location: str) -> str:
    d = str(v.get("description") or "")
    if len(d) > DESC_MAX:
        n0 = len(d)
        d = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t\r\f\v]+", " ", d)).strip()  # whitespace bloat first
        if len(d) > DESC_MAX:
            d = fit(d, DESC_MAX, " [\u2026]")
            rescued(ctx, "description", "description_long_truncated", f"len={n0} max={DESC_MAX}")
        else:
            rescued(ctx, "description", "description_long_whitespace", f"len={n0}->{len(d)}")
    if len(d.strip()) < DESC_MIN:
        company = str(v.get("company_name") or v.get("job_company") or "").strip()
        bits = [title + (f" at {company}" if company else ""), f"Location: {location}"]
        if v.get("closing"):
            bits.append(f"Closing date: {str(v['closing'])[:10]}")
        lead = ". ".join(bits) + "."
        rescued(ctx, "description", "description_missing" if not d.strip() else "description_short", f"len={len(d.strip())}")
        d = f"{lead}\n\n{d.strip()}" if d.strip() else f"{lead} Archived advert imported from Strategies."
        if len(d) < DESC_MIN:
            d = f"{d} Archived advert imported from Strategies."
        d = fit(d, DESC_MAX, " [\u2026]")
    return d


def name_norm(name: str) -> str:
    s = unicodedata.normalize("NFKC", name).lower().lstrip("'")
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(ltd|limited|plc)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def activity(rep: dict, v: dict) -> str | None:
    for f in rep["activity_chain"]:
        if v.get(f):
            return v[f]
    return None


def join_name(*parts) -> str | None:
    s = " ".join(p for p in parts if p)
    return s or None


def _old_platform(url: str) -> bool:
    """validate_site.is_old_platform_url (one rule with build_site and the Worker's oldplatform.js)."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import validate_site  # noqa: PLC0415  (stdlib-only module; imported late so this script stays standalone)

    return validate_site.is_old_platform_url(url)


def apply_fields(v: dict, ctx: Ctx) -> dict:
    """jobs.apply_mode: 'link' when the row has an https apply URL (convert() already refused http,
    javascript: and data:), else 'email' (apply_email, or NULL = the Worker's APPLY_ROUTING default).
    Exactly one target per mode: a row with both keeps the link and drops the email (warning, no value)."""
    url, email = v.get("apply_url"), v.get("apply_email")
    if url and _old_platform(url):
        # Import-time guard (eye review 2026-11-20 M3): a link into the retired Strategies platform (greenjobs.*
        # *.asp, strategies hosts) dies with it; the job applies by email (its own address, else the default inbox).
        ctx.warn("apply_url", "apply_url_old_platform_email_mode", "")
        return {"apply_mode": "email", "apply_email": email, "apply_url": None}
    if url:
        if email:
            ctx.warn("apply_email", "apply_email_dropped_link_mode", "")
        return {"apply_mode": "link", "apply_email": None, "apply_url": url}
    return {"apply_mode": "email", "apply_email": email, "apply_url": None}


def job_location(v: dict) -> str:
    """sVicinityDesc, else sRegionDesc (both optional headers; one must exist, a row needs one value)."""
    loc = v.get("location") or v.get("region")
    if not loc:
        return None  # build() rescues it (NOT_STATED) and flags it
    return loc


def build(report: str, rep: dict, v: dict, ctx: Ctx, aux: dict) -> dict:
    site = ctx.site
    if report == "alerts":
        cand = (aux.get("candidates") or {}).get(v["candidate_id"])
        if cand is None:
            raise RowExclude("candidate_not_retained")
        why = consent_verdict(cand["consent"], cand.get("marketing"))
        if why:
            raise RowExclude(why)
        act = cand["act"]
    else:
        act = activity(rep, v)
    if report in FULL_HISTORY_REPORTS:
        # zero data loss (2026-11-22): no retention cut. A job with no date at all is still imported (closed); an
        # application needs its date (submitted_at NOT NULL): refused, kept verbatim, counted missing by the gate.
        if act is None and report == "applications":
            raise RowReject("no_activity_date", "submitted", "")
        act = act or ""
    elif act is None:
        raise RowExclude("no_activity_date")
    elif act < ctx.cutoff_iso:
        raise RowExclude("outside_retention")
    if report != "jobs" and act[:10] > (ctx.as_of + timedelta(days=1)).isoformat():
        ctx.warn(None, "future_activity_date", act[:10])
    rec: dict = {"_activity": act}
    if report == "recruiters":
        sid = v["strategies_id"]
        logo = v.get("logo")
        rec.update(id=stable_id(site, sid), source_id=sid, name=v["name"], name_norm=name_norm(v["name"]) or v["name"].lower(),
                   contact_name=v.get("contact_name") or join_name(v.get("contact_first_name"), v.get("contact_last_name")),
                   contact_email=v.get("contact_email"), phone=v.get("phone"), website=v.get("website"),
                   logo_key=LOGO_KEY_TEMPLATE.format(site=site, filename=logo) if logo else None,
                   last_active_at=act)
        rec["_key"], rec["_key2"] = sid, None
    elif report == "candidates":
        sid = v["strategies_id"]
        pol = aux.get("policy")
        if pol is not None:
            why = consent_verdict(v.get("consent"), v.get("consent_marketing"))
            if why:
                raise RowExclude(why)
            psec = (aux.get("profile_sectors") or {}).get(sid)
            policy_filter(pol, rec, v.get("registered"), json.dumps(sorted(psec)) if psec is not None else "[]")
        rec.update(id=stable_id(site, sid), source_id=sid, email_norm=v["email"],
                   first_name=keep_field(pol, "first_name", v.get("first_name")),
                   last_name=keep_field(pol, "last_name", v.get("last_name")),
                   phone=keep_field(pol, "phone", v.get("phone")),
                   location=keep_field(pol, "home_location", v.get("location")), headline=None,
                   sectors_json=keep_field(pol, "sectors", v.get("sectors")) or "[]",
                   consent_marketing=v.get("consent_marketing") or 0,
                   consent_at=None, registered_at=v.get("registered"), last_active_at=act,
                   strategies_consent=v.get("consent"))
        rec["_marketing"] = v.get("consent_marketing")
        rec["_key"], rec["_key2"] = v["email"], sid
    elif report == "profiles":
        cid = v["candidate_id"]
        email = v.get("email")
        cmap = aux.get("candidate_emails")
        if not email and cmap is not None:
            email = cmap.get(cid)
        if not email:
            raise RowReject("unknown_candidate", "candidate_id", f"candidate_id={cid}"[:40])
        pol = aux.get("policy")
        if pol is not None:
            cons = (aux.get("candidate_consent") or {}).get(cid)
            if cons is None:
                raise RowExclude("candidate_not_in_registration")
            why = consent_verdict(*cons)
            if why:
                raise RowExclude(why)
            policy_filter(pol, rec, v.get("registered"), v.get("sectors"))
        rec.update(id=stable_id(site, cid), source_id=cid, email_norm=email, first_name=None, last_name=None,
                   phone=None, location=keep_field(pol, "preferred_region", v.get("location")),
                   headline=keep_field(pol, "headline", v.get("headline")),
                   sectors_json=keep_field(pol, "sectors", v.get("sectors")) or "[]", consent_marketing=0,
                   consent_at=None,
                   registered_at=None, last_active_at=act, strategies_consent=None)
        rec["_key"], rec["_key2"] = cid, None
    elif report == "jobs":
        sid = v["strategies_id"]
        sal_min, sal_max = strategies_salary(v.get("sal_min"), v.get("sal_max"))
        if sal_min is not None and sal_max is not None and sal_min > sal_max:
            ctx.warn("sal_min", "salary_range_invalid_dropped", f"{sal_min}>{sal_max}")
            sal_min = sal_max = None
        cur = CURRENCY_MAP.get((v.get("currency") or "").strip().lower().lstrip("'"))
        if cur is None and (sal_min is not None or sal_max is not None):
            # the advert's own salary text names its currency ("£55k - £60k" on a UK role on the IE board stays
            # sterling); only a text with no sign takes the site's currency
            cur = text_currency(v.get("sal_text")) or SITE_CURRENCY[site]
        period = PERIOD_MAP.get(re.sub(r"[^a-z]", "", (v.get("period") or "").lower()))
        closing = v.get("closing")
        status = "live" if closing and closing[:10] >= ctx.as_of.isoformat() else "closed"
        emp = v.get("employer_id")
        loc = job_location(v)
        if not loc:
            rescued(ctx, "location", "location_missing")
            loc = NOT_STATED
        title = rescue_title(v, ctx, f"Job {sid}")
        description = rescue_description(v, ctx, title, loc)
        v = {**v, "title": title, "description": description}  # classify_job reads the rescued values
        rec.update(id=stable_id(site, sid), source_id=sid,
                   employer_id=Raw(f"(SELECT id FROM employers WHERE id = {sql_lit(stable_id(site, emp))})") if emp else None,
                   title=title, location=loc, region=v.get("region"), job_type=v.get("job_type"),
                   sal_min=sal_min, sal_max=sal_max, currency=cur, period=period, sal_text=v.get("sal_text"),
                   sectors_json=v.get("sectors") or "[]", summary=v.get("summary"), description=description,
                   **apply_fields(v, ctx), status=status, posted_at=v.get("posted"), closing_at=closing)
        c = classify_job(ctx, v, rec)
        rec["sectors_json"] = cjson(c["sectors"] or c["suggested_sectors"])
        rec["job_type"] = c["job_type"]
        rec["_class"] = c
        rec["_employer"] = v.get("company_name") or ""
        feat = v.get("featured")
        rec["_featured"] = int(feat) if feat is not None else live_featured(site, sid)
        fs = re.sub(r"[^0-9-]", "", v.get("feature_score") or "")
        rec["_promo"] = {
            "premium": int(v["premium"]) if v.get("premium") is not None else 0,
            "feature_score": int(fs) if re.fullmatch(r"-?\d{1,6}", fs) else None,
            "hide_contact": (
                int(v["hide_contact"]) if v.get("hide_contact") is not None else None
            ),
        }
        # E03/E07/E08 (migration 0009): the employer's reference, source status, counters and last edit
        rec["_meta"] = {
            "job_ref": v.get("job_ref"),
            "source_status": v.get("job_status"),
            "no_applications": v.get("no_applications"),
            "no_views": v.get("no_views"),
            "no_searches": v.get("no_searches"),
            **last_change(v.get("updated"), ctx.date_formats),
            "edited_by": v.get("edited_by"),
        }
        rec["_key"], rec["_key2"] = sid, None
    elif report == "alerts":
        email = v["email"]
        query = {k: val for k, val in (
            ("label", v.get("search_name")), ("keywords", v.get("keywords")), ("sal_min", v.get("sal_min")),
            ("sal_max", v.get("sal_max")),
            ("period", PERIOD_MAP.get(re.sub(r"[^a-z]", "", (v.get("period") or "").lower()))),
            ("job_type", v.get("job_type")), ("sectors", json.loads(v["sectors"]) if v.get("sectors") else None),
            ("category", v.get("category")), ("region", v.get("region")), ("vicinity", v.get("vicinity")),
        ) if val not in (None, "", [])}
        qjson = json.dumps(query, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        qhash = hashlib.sha256(qjson.encode("utf-8")).hexdigest()
        aid = hashlib.sha256(f"{site}|{email}|{qhash}".encode("utf-8")).hexdigest()[:24]
        rec.update(id=stable_id(site, f"alert-{aid}"), source_id=v["candidate_id"], email_norm=email,
                   query_json=qjson, query_hash=qhash)
        rec["_key"], rec["_key2"] = f"{email}|{qhash}", None
    elif report == "applications":
        job_sid = v.get("job_id")
        if not job_sid:
            rescued(ctx, "job_id", "job_id_missing")
            job_sid = UNKNOWN_JOB_SID
        known = aux.get("job_ids")
        stub = None
        if (known is not None and job_sid not in known) or job_sid == UNKNOWN_JOB_SID:
            # the job is not in this import: a closed placeholder job built from the application's own job
            # columns, so the application (and its FK) survives. ON CONFLICT DO NOTHING: a real job always wins.
            rescued(ctx, "job_id", "stub_job", f"job_id={job_sid}"[:40])
            stub = stub_job(site, job_sid, v, ctx)
        name = v.get("applicant_name") or join_name(v.get("first_name"), v.get("last_name"))
        if not name:
            rescued(ctx, "applicant_name", "applicant_name_missing")
            name = "(name not given)"
        if len(name) > NAME_MAX:
            rescued(ctx, "applicant_name", "applicant_name_long", f"len={len(name)} max={NAME_MAX}")
            name = fit(name, NAME_MAX)
        job_id = stable_id(site, job_sid)
        email = v.get("applicant_email")
        if not email:
            # RFC 2606 .invalid: can never be delivered; unique per source row so dedupe never merges two people
            h = hashlib.sha256(f"{site}|{job_sid}|{name}|{act}|{v.get('strategies_id') or ''}".encode("utf-8")).hexdigest()[:16]
            email = f"no-email-{h}@missing.invalid"
            rescued(ctx, "applicant_email", "applicant_email_missing")
        # 2026-11-22: no consent filter and no field policy here: every application, every field the employer saw
        dk = hashlib.sha256(f"{site}|{job_id}|{email}".encode("utf-8")).hexdigest()
        app_sid = v.get("strategies_id")
        rec.update(
            id=stable_id(site, app_sid) if app_sid else None,
            source_id=app_sid,
            job_id=job_id,
            candidate_id=Raw(
                f"(SELECT id FROM candidates WHERE site = {sql_lit(site)} AND email_norm = {sql_lit(email)})"
            ),
            applicant_name=name,
            applicant_email=email,
            phone=v.get("phone"),
            cover_note=v.get("cover_note"),
            cv_key=None,
            routed_to=None,
            delivery_status="imported",
            dedupe_key=dk,
            submitted_at=act,
        )
        rec["_pair"], rec["_candidate"], rec["_stub_job"] = dk, v.get("candidate_id"), stub
        # identical (job, email, date, id) = the same application in two overlapping batches; anything else is kept
        rec["_key"], rec["_key2"] = f"{dk}|{act}|{app_sid or ''}", app_sid
    return rec


def stub_job(site: str, job_sid: str, v: dict, ctx: Ctx) -> dict:
    """A closed placeholder job for an application whose job is not in the import (created_by 'import:stub')."""
    sub = {"title": v.get("job_title"), "company_name": v.get("job_company"), "job_ref": v.get("job_ref"),
           "closing": v.get("job_closing"), "description": ""}
    title = rescue_title(sub, Ctx(site=site, report="jobs", as_of=ctx.as_of, cutoff_iso=ctx.cutoff_iso,
                                  date_formats=ctx.date_formats), f"Job {job_sid}")
    desc = (f"{title}" + (f" at {sub['company_name']}" if sub["company_name"] else "") + ". This advert is not in "
            "the Strategies jobs report; this placeholder keeps the applications made to it.")
    return {"id": stable_id(site, job_sid), "source_id": job_sid, "title": title, "description": fit(desc, DESC_MAX),
            "closing_at": sub["closing"]}


def collapse(records: list[dict], ctx: Ctx) -> tuple[list[dict], int]:
    """Keep the latest record per _key, then per _key2 (stable sort keeps file order on ties)."""
    collapsed = 0
    best: dict[str, dict] = {}
    for r in records:
        old = best.get(r["_key"])
        if old is not None:
            collapsed += 1
            if r["_activity"] < old["_activity"]:
                continue
        best[r["_key"]] = r
    out = list(best.values())
    by2: dict[str, dict] = {}
    final: list[dict] = []
    for r in out:
        k2 = r.get("_key2")
        if k2 is None:
            final.append(r)
            continue
        old = by2.get(k2)
        if old is not None:
            collapsed += 1
            ctx.warnings.append({"file": r["_file"], "row": r["_line"], "column": None,
                                 "reason": "duplicate_id_different_key_kept_latest",
                                 "evidence": f"also {old['_file']}:{old['_line']}"[:40]})
            if r["_activity"] < old["_activity"]:
                continue
        by2[k2] = r
    final.extend(by2.values())
    final.sort(key=lambda r: (r["_file_idx"], r["_line"]))
    return final, collapsed


# --------------------------------------------------------------------------- processing


def raw_row(header: list[str], cells: list[str]) -> dict[str, str]:
    """The source row verbatim, every column (a header seen twice gets '#2', '#3' ...; a blank header '#col<n>')."""
    out: dict[str, str] = {}
    for i, h in enumerate(header):
        k = h or f"#col{i + 1}"
        if k in out:
            n = 2
            while f"{k}#{n}" in out:
                n += 1
            k = f"{k}#{n}"
        out[k] = cells[i] if i < len(cells) else ""
    for i in range(len(header), len(cells)):
        out[f"#col{i + 1}"] = cells[i]
    return out


def raw_json(raw: dict) -> str:
    """A verbatim source row as stored (strategies_source_rows.row_json): compact, keys sorted, so the same row
    hashes the same whatever the export's column order (IE and UK Jobs differ; a dump differs from a report)."""
    return json.dumps(raw, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def row_sha(raw: dict) -> str:
    return hashlib.sha256(raw_json(raw).encode("utf-8")).hexdigest()


def refuse_uk_site_tag(site: str, tag: str | None) -> None:
    """Panel D L1.6 / fix 12: greenjobs.co.uk holds the 8 sector domains' data (SOURCE_strategies_2026-11-24). A
    SiteTag filter on the UK import (or its reconcile) would drop those members, jobs and applications silently."""
    if site == "uk" and tag:
        raise UsageError("--expect-site-tag is refused for --site uk: the sector domains' rows carry other SiteTags "
                         "and must be imported (SOURCE_strategies_2026-11-24)")


def drop_exact_duplicates(records: list[dict]) -> tuple[list[dict], int]:
    """Panel D L1.2 (24 Nov): the Job Applications report has no application PK, and overlapping date windows (a
    delta over the baseline, a 12-month pass over the 3-month grid) repeat the same source row. A row equal on every
    cell to an earlier one is the same application: keep the first. A real re-application differs (date, cells) and
    stays. Without this, assign_application_keys would give the repeat a NEW key and D1 a duplicate applicant."""
    seen: set[str] = set()
    out: list[dict] = []
    for r in records:
        sig = r.get("_cells_sha")
        if sig is not None and sig in seen:
            continue
        if sig is not None:
            seen.add(sig)
        out.append(r)
    return out, len(records) - len(out)


def assign_application_keys(site: str, records: list[dict]) -> None:
    """Every application kept (2026-11-22). Per (job, email) the earliest (date, id) keeps the canonical
    dedupe_key sha256(site|job_id|email) and id '{site}:strat:app-{dk[:24]}' (the shape of earlier imports and of the
    Worker's apply dedupe); each later one gets sha256(dk|date|id) and an id derived from it. Deterministic.
    """
    by_pair: dict[str, list[dict]] = {}
    for r in records:
        by_pair.setdefault(r["_pair"], []).append(r)
    for dk, group in by_pair.items():
        group.sort(
            key=lambda r: (
                r["submitted_at"] or "",
                r.get("source_id") or "",
                r["_file_idx"],
                r["_line"],
            )
        )
        for n, r in enumerate(group):
            key = (
                dk
                if n == 0
                else hashlib.sha256(
                    f"{dk}|{r['submitted_at']}|{r.get('source_id') or ''}|{n}".encode(
                        "utf-8"
                    )
                ).hexdigest()
            )
            r["dedupe_key"] = key
            if r["id"] is None:
                r["id"] = stable_id(site, f"app-{key[:24]}")


def process(
    report: str,
    paths: list[Path],
    mapping: dict,
    ctx: Ctx,
    aux: dict,
    done: set[str],
    loader=None,
) -> dict:
    """loader(path) -> the read_csv() dict; strategies_full_import passes one that serves a dump table."""
    rep = mapping["reports"][report]
    fields = rep["fields"]
    files: list[dict] = []
    kept: list[dict] = []
    held: list[dict] = (
        []
    )  # FULL_HISTORY_REPORTS: refused / excluded rows, kept verbatim (strategies_source_rows)
    seen: set[str] = set()
    keep_raw = report in FULL_HISTORY_REPORTS
    for fidx, path in enumerate(paths):
        data = (loader or read_csv)(path)
        ctx.file = path.name
        summ = {"file": path.name, "sha256": data["sha256"], "encoding": data["encoding"],
                "delimiter": data["delimiter"], "rows_in": 0, "rows_kept": 0, "rejected": 0,
                "excluded": {}, "skipped": None}
        files.append(summ)
        if data["sha256"] in seen:
            summ["skipped"] = "duplicate_file_in_this_run"
            continue
        if data["sha256"] in done:
            summ["skipped"] = "already_imported"
            continue
        seen.add(data["sha256"])
        if data["nul_removed"]:
            ctx.flags["nul_removed"] += data["nul_removed"]
        if not data["header"]:
            continue
        colmap, mapped_headers, unmapped, dupes = map_headers(report, rep, data["header"])
        summ["headers"] = {"mapped": mapped_headers, "unmapped": unmapped, "duplicate": dupes,
                           "ignored": ignored_in(rep, data["header"], colmap)}
        for d in dupes:
            ctx.line = 1
            ctx.warn(None, "duplicate_header_ignored", d)
        tags: dict[str, int] = {}
        summ["site_tags"] = tags
        width = len(data["header"])
        for line, cells in data["rows"]:
            ctx.line = line
            summ["rows_in"] += 1
            if len(cells) > width and not any(c.strip() for c in cells[width:]):
                cells = cells[:width]
            raw = raw_row(data["header"], cells) if keep_raw else None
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
                if keep_raw:
                    held.append(
                        held_row(
                            report,
                            rep,
                            data["header"],
                            cells,
                            raw,
                            "rejected:ragged_row",
                        )
                    )
                continue
            try:
                values = {}
                for fname, idx in colmap.items():
                    values[fname] = convert(fname, fields[fname], cells[idx], ctx)
                    if fields[fname].get("required") and values[fname] is None and not fields[fname].get("rescue"):
                        raise RowReject("missing_required", fname, "")
                tag = values.get("site_tag")
                if "site_tag" in colmap:
                    key = safe_text_evidence(str(tag)) if tag is not None else ""
                    tags[key] = tags.get(key, 0) + 1
                    if aux.get("expect_site_tag") is not None and str(tag or "") != aux["expect_site_tag"]:
                        raise RowExclude("other_site_tag")
                rec = build(report, rep, values, ctx, aux)
            except RowReject as r:
                ctx.rejects.append({"file": path.name, "row": line, "column": r.column, "reason": r.reason,
                                    "evidence": (r.evidence or "")[:40]})
                summ["rejected"] += 1
                if keep_raw:
                    held.append(
                        held_row(
                            report,
                            rep,
                            data["header"],
                            cells,
                            raw,
                            f"rejected:{r.reason}",
                        )
                    )
                continue
            except RowExclude as x:
                summ["excluded"][x.reason] = summ["excluded"].get(x.reason, 0) + 1
                if keep_raw:
                    held.append(
                        held_row(
                            report,
                            rep,
                            data["header"],
                            cells,
                            raw,
                            f"excluded:{x.reason}",
                        )
                    )
                continue
            rec["_file"], rec["_line"], rec["_file_idx"] = path.name, line, fidx
            if keep_raw:
                rec["_raw"] = raw
            if report == "applications":
                # content signature, column order independent: overlapping export windows repeat a row exactly
                rec["_cells_sha"] = row_sha(raw if raw is not None else raw_row(data["header"], cells))
            kept.append(rec)
            summ["rows_kept"] += 1
    records, collapsed = collapse(kept, ctx)
    if report == "recruiters":
        by_norm: dict[str, dict] = {}
        for r in records:
            prev = by_norm.get(r["name_norm"])
            if prev:
                ctx.warnings.append({"file": r["_file"], "row": r["_line"], "column": "name",
                                     "reason": "duplicate_name_norm", "evidence": f"same as {prev['_file']}:{prev['_line']}"[:40]})
            else:
                by_norm[r["name_norm"]] = r
    if report == "applications":
        records, dup = drop_exact_duplicates(records)
        collapsed += dup
        if dup:
            ctx.flags["exact_duplicate_rows"] = ctx.flags.get("exact_duplicate_rows", 0) + dup
        assign_application_keys(ctx.site, records)
    if keep_raw:
        for r in records:
            r["_source_key"] = source_key(r)
    return {"files": files, "records": records, "collapsed": collapsed, "held": held}


def source_key(r: dict) -> str:
    """strategies_source_rows.source_id of a kept record: the Strategies id, else a hash of its dedupe key."""
    if r.get("source_id"):
        return str(r["source_id"])
    return "k-" + hashlib.sha256(r["_key"].encode("utf-8")).hexdigest()[:32]


def held_row(
    report: str,
    rep: dict,
    header: list[str],
    cells: list[str],
    raw: dict,
    disposition: str,
) -> dict:
    """A refused / excluded row of a FULL_HISTORY report: its id cell when readable, else a hash of the row."""
    sid = None
    spec = rep["fields"].get("strategies_id")
    if spec:
        want = {norm_header(a) for a in spec["aliases"]}
        for i, h in enumerate(header):
            if norm_header(h) in want and i < len(cells):
                v = re.sub(r"^(\d+)\.0+$", r"\1", cells[i].strip())
                if ID_RE.fullmatch(v):
                    sid = v
                break
    return {
        "source_id": sid or "row-" + row_sha(raw)[:32],
        "disposition": disposition,
        "raw": raw,
    }


# --------------------------------------------------------------------------- SQL

def cjson(v) -> str:
    """JSON exactly as the Worker writes it (JSON.stringify): compact, non-ASCII kept, so a row written by either
    side compares equal and an unchanged re-run is a no-op."""
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def sql_lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, Raw):
        return v.sql
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return repr(v)
    s = str(v)
    if "\x00" in s:
        raise ValueError("NUL in SQL literal")
    return "'" + s.replace("'", "''") + "'"


def load_upserts(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise UsageError(f"upserts.sql unreadable: {e}") from e
    body = re.sub(r"--[^\n]*", "", text)
    stmts = [re.sub(r"\s+", " ", s).strip() for s in body.split(";") if s.strip()]
    want = {"employers": "INSERT INTO employers ", "jobs": "INSERT INTO jobs ", "candidates": "INSERT INTO candidates ",
            "applications": "INSERT INTO applications ", "alert_subscriptions": "INSERT INTO alert_subscriptions ",
            "import_batches": "INSERT OR IGNORE INTO import_batches "}
    out: dict[str, str] = {}
    for key, prefix in want.items():
        hits = [s for s in stmts if s.startswith(prefix)]
        if len(hits) != 1:
            raise UsageError(f"upserts.sql: expected one '{prefix.strip()}' statement, found {len(hits)}")
        out[key] = hits[0]
    return out


def load_named(path: Path) -> dict[str, str]:
    """`-- name: key` blocks of upserts_0003.sql -> one-line statements (comments stripped)."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise UsageError(f"{path.name} unreadable: {e}") from e
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)
    out = {}
    for name, body in zip(parts[1::2], parts[2::2]):
        st = re.sub(r"--[^\n]*", "", body).strip().rstrip(";").strip()
        out[name] = re.sub(r"\s+", " ", st)
    return out


def render(template: str, params: list) -> str:
    n = max(int(x) for x in re.findall(r"\?(\d+)", template))
    if n != len(params):
        raise UsageError(f"upsert shape changed: needs {n} params, emitter has {len(params)}")
    return re.sub(r"\?(\d+)", lambda m: sql_lit(params[int(m.group(1)) - 1]), template) + ";"


def params_for(report: str, site: str, r: dict, now: str) -> tuple[str, list]:
    if report == "recruiters":
        return "employers", [r["id"], site, "strategies", r["source_id"], r["name"], r["name_norm"], r["contact_name"],
                             r["contact_email"], r["phone"], r["website"], r["logo_key"], r["last_active_at"], now]
    if report in ("candidates", "profiles"):
        return "candidates", [r["id"], site, "strategies", r["source_id"], r["email_norm"], r["first_name"],
                              r["last_name"], r["phone"], r["location"], r["headline"], r["sectors_json"],
                              r["consent_marketing"], r["consent_at"], r["registered_at"], r["last_active_at"], now,
                              r["strategies_consent"]]
    if report == "alerts":
        return "alert_subscriptions", [r["id"], site, r["email_norm"], r["query_json"], r["query_hash"], "daily",  # live jobsbyemail.asp: "emailed to you on a daily basis"
                                       None, None, None, now]
    if report == "jobs":
        return "jobs", [r["id"], site, "strategies", r["source_id"], r["employer_id"], r["title"], r["location"],
                        r["region"], r["job_type"], r["sal_min"], r["sal_max"], r["currency"], r["period"],
                        r["sal_text"], r["sectors_json"], r["summary"], r["description"], r["apply_mode"],
                        r["apply_email"], r["apply_url"], r["status"], r["posted_at"], r["closing_at"], "import", now]
    return "applications", [r["id"], site, "strategies", r["source_id"], r["job_id"], r["candidate_id"],
                            r["applicant_name"], r["applicant_email"], r["phone"], r["cover_note"], r["cv_key"],
                            r["routed_to"], r["delivery_status"], r["dedupe_key"], r["submitted_at"], now]


def class_sql(site: str, r: dict, t3: dict, now: str) -> list[str]:
    """job_facets (migration 0002, the one facet table) + job_review (hold 0: a Strategies job is already live)
    for one classified job. The facet row is job_classifier.facet_row(): taxonomy.json vocabulary only."""
    c = r["_class"]
    jc = _CLASSIFIER["jc"]
    job = {"title": r["title"], "employer": r.get("_employer") or "", "description_html": r["description"],
           "sal_min": r.get("sal_min"), "sal_max": r.get("sal_max"), "currency": r.get("currency"),
           "period": r.get("period"), "sal_text": r.get("sal_text")}
    f = jc.facet_row(job, site, c, "import")
    out = [render(t3["job_facets_upsert"], jc.facet_params(r["id"], f, now))]
    # eye r3: an apply route the advert contradicts (R3-7) or a location naming two nations (m3) is queued for staff
    # too, with its quote; the job stays live (hold 0) and its apply mode is never changed here.
    extra = jc.extra_review_reasons({"description": r["description"], "apply_mode": r.get("apply_mode"), "location": r.get("location")})
    if c["needs_review"] or extra:
        reason = "; ".join(([c["review_reason"]] if c["needs_review"] and c["review_reason"] else []) + extra)[:300]
        suggested = c["suggested_sectors"] if c["needs_review"] else c["sectors"]
        out.append(render(t3["review_upsert"], [r["id"], site, reason, cjson(suggested),
                                                float(c["sector_confidence"]), 0, now]))
    else:
        out.append(render(t3["review_clear"], [r["id"]]))
    return out


def last_change(text: str | None, formats: list[str]) -> dict:
    """E03: the jobs report's LastChange is action text ("Job edited", ...), not a date. A value that parses as a
    date stays the event time (action "edited"); any other value is the action itself, with no time."""
    if not text:
        return {"last_change_at": None, "last_change_action": None}
    at = parse_date(text, formats)
    if at:
        return {"last_change_at": at, "last_change_action": None}
    return {"last_change_at": None, "last_change_action": text[:40].rstrip()}


def job_event_id(
    site: str, job_id: str, action: str, at: str | None, actor: str | None
) -> str:
    h = hashlib.sha256(
        f"{job_id}|{action}|{at or ''}|{actor or ''}".encode("utf-8")
    ).hexdigest()
    return stable_id(site, f"jh-{h[:24]}")


def history_sql(
    report: str, site: str, r: dict, t8: dict, src_table: str, now: str
) -> list[str]:
    """Migration 0009 rows of one kept job / application: the verbatim source row, then (jobs) the Strategies-only
    fields + the LastChange/EditedBy event, (applications) the link to the member's account.
    """
    out = [
        render(
            t8["source_row_upsert"],
            [
                site,
                src_table,
                r["_source_key"],
                SOURCE_ENTITY[report],
                r["id"],
                "imported",
                row_sha(r["_raw"]),
                raw_json(r["_raw"]),
                now,
            ],
        )
    ]
    if report == "jobs":
        m = r.get("_meta") or {}
        out.append(
            render(
                t8["job_meta_upsert"],
                [
                    r["id"],
                    site,
                    m.get("job_ref"),
                    m.get("source_status"),
                    m.get("no_applications"),
                    m.get("no_views"),
                    m.get("no_searches"),
                    m.get("last_change_at"),
                    m.get("edited_by"),
                    now,
                ],
            )
        )
        if m.get("last_change_at") or m.get("last_change_action") or m.get("edited_by"):
            action = m.get("last_change_action") or "edited"
            out.append(
                render(
                    t8["job_history_insert"],
                    [
                        job_event_id(
                            site,
                            r["id"],
                            action,
                            m.get("last_change_at"),
                            m.get("edited_by"),
                        ),
                        site,
                        r["id"],
                        action,
                        m.get("edited_by"),
                        m.get("last_change_at"),
                        cjson({"from": "LastChange/EditedBy"}),
                        now,
                    ],
                )
            )
    else:
        if r.get("_candidate"):
            out.append(
                render(
                    t8["application_link_candidate"],
                    [r["id"], site, r["_candidate"], now],
                )
            )
        out.append(
            render(t8["application_link_email"], [r["id"], r["applicant_email"], now])
        )
    return out


def emit_sql(
    report: str,
    site: str,
    result: dict,
    templates: dict,
    now: str,
    include_closed: bool = False,
    t3: dict | None = None,
) -> str:
    lines = [f"-- GreenJobs Strategies import: site={site} report={report} generated={now}",
             "-- Idempotent: canonical upserts from d1/upserts.sql; re-running converges. Contains PII: never commit.",
             "-- Apply: npx wrangler@4 d1 execute greenjobs --file=THIS_FILE   (order: recruiters, jobs, candidates, profiles, applications, alerts)"]
    if report == "jobs":
        lines.append(
            "-- Jobs need migrations/0002_job_facets.sql (job_facets), 0003 (job_review), 0005 (job_flags), 0007 (job_promotions) and 0009 (history)."
        )
    # include_closed is kept for callers only: since 2026-11-22 every job, live AND closed, is emitted (zero data loss;
    # a closed job is 410 on the board and stays in its employer's console).
    t8 = load_named(DEFAULT_UPSERTS_0009) if report in FULL_HISTORY_REPORTS else None
    src_table = result.get("source_table") or report
    if t8 is not None:
        lines.append(
            "-- Every source row verbatim -> strategies_source_rows (migration 0009), refused rows included."
        )
        for h in result.get("held", []):
            lines.append(
                render(
                    t8["source_row_upsert"],
                    [
                        site,
                        src_table,
                        h["source_id"],
                        SOURCE_ENTITY[report],
                        None,
                        h["disposition"],
                        row_sha(h["raw"]),
                        raw_json(h["raw"]),
                        now,
                    ],
                )
            )
    if report == "applications":
        stubs = {r["_stub_job"]["id"]: r["_stub_job"] for r in result["records"] if r.get("_stub_job")}
        if stubs:
            t = templates["jobs"]
            cut = t.find(" ON CONFLICT")
            if cut < 0:
                raise UsageError("upserts.sql jobs statement has no ON CONFLICT clause (stub jobs need one)")
            t_stub = t[:cut] + " ON CONFLICT (id) DO NOTHING"  # render() adds the one ";" (";;" is an empty statement D1 import refuses)
            lines.append(f"-- {len(stubs)} placeholder job(s) for applications whose job is not in the import (closed).")
            for sj in stubs.values():
                lines.append(render(t_stub, [sj["id"], site, "strategies", sj["source_id"], None, sj["title"], NOT_STATED,
                                             None, None, None, None, None, None, None, "[]", None, sj["description"],
                                             "email", None, None, "closed", None, sj["closing_at"], "import:stub", now]))
    for r in result["records"]:
        table, params = params_for(report, site, r, now)
        lines.append(render(templates[table], params))
        if t8 is not None:
            lines += history_sql(report, site, r, t8, src_table, now)
        if report == "jobs" and t3 is not None:
            lines += class_sql(site, r, t3, now)
            if "job_flags_upsert" in t3:  # GAP 7 (migration 0005); never overwrites a console choice
                lines.append(render(t3["job_flags_upsert"], [r["id"], int(r.get("_featured") or 0), "import", now]))
            if "job_promotions_upsert" in t3 and r.get("_promo"):  # migration 0007; never overwrites a console choice
                pr = r["_promo"]
                lines.append(render(t3["job_promotions_upsert"], [r["id"], pr["premium"], pr["feature_score"], pr["hide_contact"], "import", now]))
    for f in result["files"]:
        if f["skipped"]:
            continue
        lines.append(render(templates["import_batches"], [f["sha256"], site, report, f["rows_in"], f["rows_kept"], now]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- paths

def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def check_input(raw: str) -> Path:
    p = Path(raw).expanduser().resolve()
    if not p.is_file():
        raise UsageError(f"input not found or not a file: {Path(raw).name}")
    if _within(p, REPO_ROOT):
        parts = p.relative_to(REPO_ROOT).parts
        if not (parts and parts[0] == "tests" and "fixtures" in parts[1:-1]):
            raise UsageError("refused: input CSVs hold PII and must live outside the git repo "
                             "(only tests/**/fixtures/ is allowed inside it)")
    return check_member_input(p)


def check_member_input(raw: str | Path, what: str = "this input (member data)") -> Path:
    """DPA 8.2: member data is read only from this run's $GJ_RUN_DIR (fetched there from R2) or a synthetic fixture."""
    try:
        return dpa_guard.require_member_input(raw, what)
    except dpa_guard.DpaRefusal as e:
        raise UsageError(str(e)) from None


def synthetic_only(paths: list[Path]) -> bool:
    """Every input is an in-repo tests/**/fixtures/ file (check_input allows nothing else in-repo): no member data."""
    return bool(paths) and all(_within(Path(p).resolve(), REPO_ROOT) for p in paths)


def check_output(raw: str, allow_repo_tmp: bool, inputs: list[Path], member_data: bool = False) -> Path:
    p = Path(raw).expanduser().resolve()
    if p.is_dir():
        raise UsageError(f"output is a directory: {raw}")
    if not p.parent.is_dir():
        raise UsageError(f"output directory does not exist: {p.parent}")
    if p in inputs:
        raise UsageError("output path equals an input path")
    if _within(p, REPO_ROOT) and not (allow_repo_tmp and _within(p, REPO_ROOT / ".tmp")):
        where = "outside the repo or under <repo>/.tmp/" if allow_repo_tmp else "outside the git repo"
        raise UsageError(f"refused: this output must resolve {where}")
    if member_data and not synthetic_only(inputs):
        try:
            dpa_guard.require_run_path(p, "this output (member data)")
        except dpa_guard.DpaRefusal as e:
            raise UsageError(str(e)) from None
    return p


def atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".strat_import_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# --------------------------------------------------------------------------- CLI

def months_before(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + (d.month - 1) - n, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def ratio(lo: float, hi: float, name: str):
    def parse(s: str) -> float:
        try:
            v = float(s)
        except ValueError as e:
            raise argparse.ArgumentTypeError(f"{name} must be a number") from e
        if not lo <= v <= hi:
            raise argparse.ArgumentTypeError(f"{name} must be within {lo}..{hi}")
        return v
    return parse


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Strategies CSV -> GreenJobs D1 (offline; dry run by default)")
    ap.add_argument("--site", choices=["ie", "uk"], help="required unless --sniff")
    ap.add_argument("--report", required=True, choices=list(REPORTS))
    ap.add_argument("--csv", action="append", help="report CSV (repeat for date batches); required unless --sniff")
    ap.add_argument("--sniff", metavar="FILE", help="read only the header row + first data row of FILE and print "
                    "which fields map, which required fields are missing and which headers are unknown (no cell values)")
    ap.add_argument("--as-of", help="YYYY-MM-DD (default: today UTC)")
    ap.add_argument("--retention-months", type=int, default=24, help=f"0 = no cut (full history), else {RETENTION_MIN}..{RETENTION_MAX}")
    ap.add_argument("--min-yield", type=ratio(0.0, 1.0, "--min-yield"), default=0.05)
    ap.add_argument("--max-reject-rate", type=ratio(0.0, 1.0, "--max-reject-rate"), default=0.20)
    ap.add_argument("--allow-low-yield", action="store_true")
    ap.add_argument("--candidates-csv", action="append", default=[],
                    help="profiles: CandidatePK -> email; alerts (required): CandidatePK -> activity date + Consent")
    ap.add_argument("--expect-site-tag", help="IE only: keep only rows whose SiteTag/SiteFK equals this value (others "
                    "excluded). Refused with --site uk: the 8 sector domains' members live in the UK export (panel 24 Nov)")
    ap.add_argument("--jobs-csv", action="append", default=[], help="applications: kept-jobs source (orphan check)")
    ap.add_argument("--known-job-ids", help="applications: text file, one Strategies job id per line")
    ap.add_argument("--done-sha256", help="text file of sha256 already in import_batches (skip those files)")
    ap.add_argument("--candidate-config", help="personal reports: Keith's retention choice (JSON). Without it, "
                    "candidates/profiles/applications are never written to D1 (raw archive only)")
    ap.add_argument("--profiles-csv", action="append", default=[],
                    help="candidates + config categories: the profile report that holds each candidate's sectors")
    ap.add_argument("--uk-jobs-csv", action="append", default=[],
                    help="--site ie jobs: the UK site's jobs report; a UK role on the IE board takes its twin's GBP figures")
    ap.add_argument("--include-closed", action="store_true", help="jobs: accepted for old command lines; every job, live and closed, is always emitted (2026-11-22)")
    ap.add_argument("--taxonomy", help="jobs: frozen taxonomy JSON (default platform_worker/src/taxonomy.json if present)")
    ap.add_argument("--report-out")
    ap.add_argument("--emit-sql")
    ap.add_argument("--mapping", default=str(DEFAULT_MAPPING))
    ap.add_argument("--upserts", default=str(DEFAULT_UPSERTS))
    return ap


def profile_sectors(paths: list[Path], mapping: dict, ctx: Ctx) -> dict[str, set[str]]:
    """CandidatePK -> lower-cased sectors from the profile report (category filter of the candidate config)."""
    rep = mapping["reports"]["profiles"]
    out: dict[str, set[str]] = {}
    for p in paths:
        data = read_csv(p)
        colmap, _m, _u, _d = map_headers("profiles", rep, data["header"])
        if "sectors" not in colmap:
            raise UsageError(f"--profiles-csv {p.name}: no sectors column")
        for line, cells in data["rows"]:
            ctx.line = line
            try:
                cid = convert("candidate_id", rep["fields"]["candidate_id"], cells[colmap["candidate_id"]], ctx)
                sec = convert("sectors", rep["fields"]["sectors"], cells[colmap["sectors"]], ctx)
            except (RowReject, IndexError):
                continue
            if cid:
                out.setdefault(str(cid), set()).update(str(x).strip().lower() for x in json.loads(sec or "[]"))
    return out


def read_id_list(path: Path) -> set[str]:
    out = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        s = line.split("#", 1)[0].strip()
        if s:
            out.add(s)
    return out


def run(args: argparse.Namespace) -> tuple[int, dict]:
    if args.sniff:
        if args.csv or args.emit_sql or args.report_out:
            raise UsageError("--sniff reads one file and writes nothing: drop --csv, --emit-sql and --report-out")
        return sniff(check_input(args.sniff), args.report, load_mapping(Path(args.mapping)))
    if not args.site or not args.csv:
        raise UsageError("--site and --csv are required (or use --sniff FILE)")
    if args.retention_months != 0 and not RETENTION_MIN <= args.retention_months <= RETENTION_MAX:
        raise UsageError(f"--retention-months must be 0 (no cut: full history) or {RETENTION_MIN}..{RETENTION_MAX}, "
                         f"got {args.retention_months}")
    today = datetime.now(timezone.utc).date()
    if args.as_of:
        try:
            as_of = date.fromisoformat(args.as_of)
        except ValueError as e:
            raise UsageError(f"--as-of must be YYYY-MM-DD: {e}") from e
        if not date(2000, 1, 1) <= as_of <= today + timedelta(days=366):
            raise UsageError("--as-of out of range (2000-01-01 .. today+1y)")
    else:
        as_of = today
    mapping = load_mapping(Path(args.mapping))
    inputs = [check_input(c) for c in args.csv]
    aux_inputs = [check_input(c) for c in args.candidates_csv + args.jobs_csv]
    known_path = check_input(args.known_job_ids) if args.known_job_ids else None
    done = read_id_list(check_input(args.done_sha256)) if args.done_sha256 else set()
    all_in = inputs + aux_inputs + ([known_path] if known_path else [])
    report_out = check_output(args.report_out, True, all_in) if args.report_out else None
    sql_out = check_output(args.emit_sql, False, all_in, member_data=True) if args.emit_sql else None
    templates = load_upserts(Path(args.upserts)) if sql_out else None
    if args.report != "applications" and (args.jobs_csv or args.known_job_ids):
        raise UsageError("--jobs-csv / --known-job-ids apply to --report applications only")
    policy = load_candidate_config(check_input(args.candidate_config)) if args.candidate_config else None
    if args.report in CONSENT_GATED_REPORTS and sql_out and policy is None:
        raise UsageError(f"{args.report}: candidate import is off by default (data minimisation, exec_CTO_CDO.md); "
                         "the CSV stays in the raw archive. Pass --candidate-config with Keith's choice to import")
    if policy is not None and args.report not in PERSONAL_REPORTS:
        raise UsageError("--candidate-config applies to candidates / profiles / applications only")
    if policy is not None and args.report not in policy["reports"]:
        raise UsageError(f"--candidate-config does not list report '{args.report}'")
    policy_ignored = False
    if policy is not None and args.report == "applications":
        policy, policy_ignored = None, True  # 2026-11-22: every application, every field (the employer's record)
    if policy is not None and args.report == "profiles" and not args.candidates_csv:
        raise UsageError(f"{args.report} with --candidate-config needs --candidates-csv (the Consent/Marketing source)")
    if args.profiles_csv and not (policy is not None and args.report == "candidates"):
        raise UsageError("--profiles-csv applies to --report candidates with --candidate-config only")
    if (policy is not None and args.report == "candidates" and policy.get("categories") is not None
            and not args.profiles_csv):
        raise UsageError("config 'categories' on the candidates report needs --profiles-csv (where sectors live)")
    if args.include_closed and args.report != "jobs":
        raise UsageError("--include-closed applies to --report jobs only")
    if args.report not in ("profiles", "alerts", "applications") and args.candidates_csv:
        raise UsageError("--candidates-csv applies to --report profiles or alerts only (applications: accepted, unused)")
    if args.report == "alerts" and not args.candidates_csv:
        raise UsageError("alerts needs --candidates-csv (the registration report): Jobs By Email has no date "
                         "column, so retention and the Consent gate come from the candidate row")

    refuse_uk_site_tag(args.site, args.expect_site_tag)
    cutoff = months_before(as_of, args.retention_months) if args.retention_months else date(1900, 1, 1)
    ctx = Ctx(site=args.site, report=args.report, as_of=as_of, cutoff_iso=f"{cutoff.isoformat()}T00:00:00Z",
              date_formats=mapping["date_formats"], taxonomy_path=args.taxonomy)
    aux: dict = {"expect_site_tag": args.expect_site_tag, "policy": policy}
    if policy is not None and args.report == "profiles":
        sub = Ctx(site=args.site, report="candidates", as_of=as_of, cutoff_iso=ctx.cutoff_iso,
                  date_formats=mapping["date_formats"])
        res = process("candidates", [check_input(c) for c in args.candidates_csv], mapping, sub,
                      {"expect_site_tag": args.expect_site_tag}, set())
        aux["candidate_consent"] = {r["source_id"]: (r["strategies_consent"], r["_marketing"]) for r in res["records"]}
        aux["consented_emails"] = {r["email_norm"] for r in res["records"]
                                   if consent_verdict(r["strategies_consent"], r["_marketing"]) is None}
    if policy is not None and args.report == "candidates" and args.profiles_csv:
        aux["profile_sectors"] = profile_sectors([check_input(c) for c in args.profiles_csv], mapping, ctx)
    reference: dict = {}
    if args.report == "alerts":
        sub = Ctx(site=args.site, report="candidates", as_of=as_of, cutoff_iso=ctx.cutoff_iso,
                  date_formats=mapping["date_formats"])
        res = process("candidates", [check_input(c) for c in args.candidates_csv], mapping, sub,
                      {"expect_site_tag": args.expect_site_tag}, set())
        aux["candidates"] = {r["source_id"]: {"act": r["last_active_at"], "consent": r["strategies_consent"],
                                              "marketing": r["_marketing"]} for r in res["records"]}
        reference["candidates"] = {"kept": len(res["records"]), "rejected": len(sub.rejects)}
    if args.report == "profiles":
        has_email_alias = True
        if args.candidates_csv:
            sub = Ctx(site=args.site, report="candidates", as_of=as_of, cutoff_iso=ctx.cutoff_iso,
                      date_formats=mapping["date_formats"])
            res = process("candidates", [check_input(c) for c in args.candidates_csv], mapping, sub,
                          {"expect_site_tag": args.expect_site_tag}, set())
            aux["candidate_emails"] = {r["source_id"]: r["email_norm"] for r in res["records"]}
            aux.setdefault("candidate_consent", {r["source_id"]: (r["strategies_consent"], r["_marketing"])
                                                 for r in res["records"]})
            reference["candidates"] = {"kept": len(res["records"]), "rejected": len(sub.rejects)}
        else:
            has_email_alias = False
        if not has_email_alias:
            for p in inputs:
                hdr = read_csv(p)["header"]
                aliases = {norm_header(a) for a in mapping["reports"]["profiles"]["fields"]["email"]["aliases"]}
                if not aliases & {norm_header(h) for h in hdr}:
                    raise UsageError(f"profiles: {p.name} has no email column; pass --candidates-csv to map candidate id -> email")
    if args.report == "applications":
        ids: set[str] | None = None
        if args.jobs_csv:
            sub = Ctx(site=args.site, report="jobs", as_of=as_of, cutoff_iso=ctx.cutoff_iso,
                      date_formats=mapping["date_formats"])
            res = process("jobs", [check_input(c) for c in args.jobs_csv], mapping, sub,
                          {"expect_site_tag": args.expect_site_tag}, set())
            ids = {r["source_id"] for r in res["records"]}
            reference["jobs"] = {"kept": len(ids), "rejected": len(sub.rejects)}
        if known_path:
            ids = (ids or set()) | read_id_list(known_path)
            reference["known_job_ids"] = len(read_id_list(known_path))
        aux["job_ids"] = ids
        if ids is None:
            if sql_out:
                raise UsageError("applications --emit-sql needs --jobs-csv or --known-job-ids "
                                 "(applications.job_id is a NOT NULL foreign key)")
            ctx.warnings.append({"file": None, "row": None, "column": "job_id", "reason": "orphan_check_skipped",
                                 "evidence": "no --jobs-csv/--known-job-ids"})

    result = process(args.report, inputs, mapping, ctx, aux, done)
    sterling = None
    if args.report == "jobs" and args.site == "ie":
        twins: dict = {}
        if args.uk_jobs_csv:
            sub = Ctx(site="uk", report="jobs", as_of=as_of, cutoff_iso=ctx.cutoff_iso,
                      date_formats=mapping["date_formats"], taxonomy_path=args.taxonomy)
            res = process("jobs", [check_input(c) for c in args.uk_jobs_csv], mapping, sub, {"expect_site_tag": None}, set())
            twins = sterling_twin_index(res["records"])
            reference["uk_jobs"] = {"kept": len(res["records"]), "rejected": len(sub.rejects)}
        sterling = apply_sterling_rule(result["records"], twins)
    elif args.uk_jobs_csv:
        raise UsageError("--uk-jobs-csv applies to --site ie --report jobs only (the sterling twins)")
    rows_in = sum(f["rows_in"] for f in result["files"])
    gate_failures = []
    for f in result["files"]:
        if f["skipped"] or f["rows_in"] == 0:
            continue
        f["yield"] = round(f["rows_kept"] / f["rows_in"], 4)
        f["reject_rate"] = round(f["rejected"] / f["rows_in"], 4)
        ev = [f"{r['row']}:{r['column']}:{r['reason']}" for r in ctx.rejects if r["file"] == f["file"]][:5]
        if f["yield"] < args.min_yield and not args.allow_low_yield:
            gate_failures.append({"file": f["file"], "gate": "min_yield", "value": f["yield"],
                                  "threshold": args.min_yield, "excluded": f["excluded"], "evidence": ev})
        if f["reject_rate"] > args.max_reject_rate:
            gate_failures.append({"file": f["file"], "gate": "max_reject_rate", "value": f["reject_rate"],
                                  "threshold": args.max_reject_rate, "evidence": ev})
    reasons: dict[str, int] = {}
    for r in ctx.rejects:
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    status = "noop" if rows_in == 0 else ("gate_failed" if gate_failures else "ok")
    code = EXIT_GATE if gate_failures else EXIT_OK
    summary = {
        "tool": "strategies_import",
        "site": args.site,
        "report": args.report,
        "target_table": mapping["reports"][args.report]["target_table"],
        "mode": "emit_sql" if sql_out else "dry_run",
        "status": status,
        "exit_code": code,
        "as_of": as_of.isoformat(),
        "retention_months": args.retention_months,
        "cutoff": cutoff.isoformat(),
        "files": result["files"],
        "reference_inputs": reference,
        "totals": {
            "rows_in": rows_in,
            "rows_kept": sum(f["rows_kept"] for f in result["files"]),
            "rejected": len(ctx.rejects),
            "duplicates_collapsed": result["collapsed"],
            "records_out": len(result["records"]),
            "live_jobs": sum(1 for r in result["records"] if r.get("status") == "live"),
            "sector_review": sum(
                1
                for r in result["records"]
                if (r.get("_class") or {}).get("needs_review")
            ),
        },
        "retention_applied": args.report not in FULL_HISTORY_REPORTS,
        "candidate_import": (
            {"reports": sorted(policy["reports"]), "fields": sorted(policy["fields"])}
            if policy is not None
            else (
                "all applications, all fields (no consent filter: the employer's record)"
                + ("; --candidate-config not applied" if policy_ignored else "")
                if args.report == "applications"
                else (
                    "off: raw archive only"
                    if args.report in CONSENT_GATED_REPORTS
                    else None
                )
            )
        ),
        "reject_reasons": reasons,
        "flags": ctx.flags,
        "gates": {
            "min_yield": args.min_yield,
            "max_reject_rate": args.max_reject_rate,
            "allow_low_yield": args.allow_low_yield,
            "failures": gate_failures,
        },
        "rejects": ctx.rejects,
        "warnings": ctx.warnings,
        "sql_written": False,
    }
    if sterling is not None:
        summary["sterling"] = sterling
    if sql_out and status == "ok":
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        t3 = load_named(DEFAULT_UPSERTS_0003) if args.report == "jobs" else None
        text = emit_sql(args.report, args.site, result, templates, now, args.include_closed, t3)
        atomic_write(sql_out, text)
        summary["sql_written"] = True
        summary["sql_statements"] = sum(1 for ln in text.splitlines() if ln and not ln.startswith("--"))
        if args.report == "jobs":
            summary["closed_jobs_emitted"] = sum(1 for r in result["records"] if r.get("status") != "live")
        if args.report in FULL_HISTORY_REPORTS:
            summary["source_rows_held"] = len(result.get("held", []))
    if report_out:
        atomic_write(report_out, json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return code, summary


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--report" in raw and raw[raw.index("--report") + 1:raw.index("--report") + 2] == ["accounts"]:
        # every candidate + employer account holder (migration 0006): accounts_import.py, sharing this module's parser
        import accounts_import  # noqa: PLC0415  (lazy: only this report needs it)
        i = raw.index("--report")
        return accounts_import.main(raw[:i] + raw[i + 2:])
    args = build_parser().parse_args(raw)
    try:
        code, summary = run(args)
    except UsageError as e:
        print(dpa_guard.scrub(json.dumps({"tool": "strategies_import", "status": "error", "exit_code": EXIT_USAGE,
                                          "error": str(e)})))
        print(dpa_guard.scrub(f"error: {e}"), file=sys.stderr)
        return EXIT_USAGE
    out = dict(summary)
    for k in ("rejects", "warnings") if out.get("mode") != "sniff" else ():
        if len(out[k]) > STDOUT_ISSUE_CAP:
            out[k + "_truncated"] = len(out[k]) - STDOUT_ISSUE_CAP
            out[k] = out[k][:STDOUT_ISSUE_CAP]
    print(dpa_guard.scrub(json.dumps(out, indent=2, ensure_ascii=False)))
    return code


if __name__ == "__main__":
    sys.exit(main())
