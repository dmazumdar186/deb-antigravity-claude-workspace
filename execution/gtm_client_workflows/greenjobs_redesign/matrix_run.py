"""GreenJobs 97-case test matrix runner: live_ro cases in a real browser, one results page.

description: Runs the GreenJobs 97-case test matrix (live_ro cases) in a real browser; JSON + HTML results.
  Loads tests/greenjobs_matrix/cases.json (the 97 cases of TEST_MATRIX.md,
  commit b50f955f) and runs every case whose `needs` is live_ro against the live (or a
  staging) board of each site, in real Chromium (Playwright) plus plain HTTP probes:
  search, filters, sector landings, job pages, the apply form (render only), company
  pages, links, HTTP->HTTPS, security headers, robots, sitemaps, RSS, redirects
  (legacy domains included) and timings. Read-only by construction: every browser
  request that is not GET/HEAD/OPTIONS is aborted (a self-test proves the guard fires
  before the first page), analytics hosts are aborted, the only form submitted is the
  GET hero search, and the HTTP client refuses write methods. Each case-site row ends
  PASS (at least one assertion executed, none failed), FAIL (an assertion failed),
  BLOCKED (a sub-run could not complete, with the exact error) or NOT_AUTOMATED (the
  case needs sign-in, an inbox, writes or CI; the reason names it).
inputs: --env live|staging|staging-gj (default live); --needs (default live_ro; any other
  value enumerates every case as NOT_AUTOMATED); --ids (comma list of case ids);
  --sites (default ie,uk); --out (path, extension optional); --plan (offline counts,
  no network); --gap (seconds between navigations and requests, floor 1.0);
  --sample-jobs (job pages per site, default 6). Staging only, optional env:
  GREENJOBS_SMOKE_ACCESS_CLIENT_ID / GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET (Access
  service token headers, never printed).
outputs: <out>.json and <out>.html (default
  deliverables/greenjobs_migration_2026-11-06/qa/evidence/matrix_<needs>[_<env>]_<date>),
  one screenshot per browser sub-run under .tmp/matrix/<date>/ (not committed), one
  summary line on stdout. Evidence holds ids, counts, statuses and URLs only (search
  values in URLs are masked); no names, emails or CV text are written. Exit 0 all
  PASS/NOT_AUTOMATED, 1 any FAIL or BLOCKED, 2 the runner itself broke.
"""

from __future__ import annotations

import argparse
import hashlib
import base64
import datetime as dt
import html
import json
import os
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import (
    parse_qs,
    parse_qsl,
    quote,
    unquote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

try:
    from dotenv import load_dotenv

    load_dotenv()
except (
    ImportError
):  # optional: the live_ro run needs no secret; staging Access headers are optional too
    print(
        "note: python-dotenv not installed; reading the process environment only",
        file=sys.stderr,
    )

ROOT = Path(__file__).resolve().parents[3]
CASES_PATH = ROOT / "tests" / "greenjobs_matrix" / "cases.json"
ENVS_PATH = (
    ROOT
    / "execution"
    / "gtm_client_workflows"
    / "greenjobs_redesign"
    / "deploy"
    / "environments.json"
)
FORWARD_MAP = (
    ROOT
    / "deliverables"
    / "greenjobs_migration_2026-11-06"
    / "build"
    / "dns"
    / "network_forward_map.json"
)
# the deployed seed is payload: read it from the release sha's checkout when the workflow names one (15 Dec)
_PAYLOAD = Path(os.environ["GREENJOBS_PAYLOAD_DIR"]).resolve() if os.environ.get("GREENJOBS_PAYLOAD_DIR") else ROOT
SEED_DIR = _PAYLOAD / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "data"
OUT_DIR = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa" / "evidence"
SHOT_ROOT = ROOT / ".tmp" / "matrix"

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "HeadlessChrome/131.0 Safari/537.36 GreenJobsMatrixBot/1.0"
)
MIN_GAP = 1.0
MAX_CONTEXTS = 3  # laptop, phone, and one anonymous (no Access headers) context
ANON_SUFFIX = "-anon"
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT_AUTOMATED")
NEEDS = ("live_ro", "live_signin", "live_write", "staging_write", "inbox", "ci")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ANALYTICS_HOSTS = (
    "google-analytics.com",
    "googletagmanager.com",
    "analytics.google.com",
    "doubleclick.net",
    "cloudflareinsights.com",
    "plausible.io",
    "hotjar.com",
    "clarity.ms",
    "facebook.net",
    "facebook.com",
    "segment.io",
    "mixpanel.com",
    "posthog.com",
)
ACCESS_HOST_SUFFIX = ".cloudflareaccess.com"
DEVICES = {
    "laptop": {"viewport": {"width": 1366, "height": 900}},
    "phone": {
        "viewport": {"width": 390, "height": 844},
        "is_mobile": True,
        "has_touch": True,
        "device_scale_factor": 2,
    },
}
PHONE_WIDTH = 390
# Budgets: page figures are the matrix's own J6-PERF-001 expectation; the API bar is
# PERF_TEST_2026-11-22 (p95 < 800 ms), applied here as a max over 3 sequential calls.
BUDGET = {"load_laptop_ms": 3000, "load_phone_ms": 4000, "ttfb_ms": 800, "api_ms": 800}
ADMIN_GET_ROUTES = (
    "/api/admin/jobs",
    "/api/admin/accounts",
    "/api/admin/entitlements",
    "/api/admin/review",
    "/api/admin/import",
    "/api/admin/list-measures",
    "/api/admin/employers",
    "/api/admin/registrations",
    "/api/admin/signups.csv",
    "/api/admin/accounts/cv-manifest",
)
CV_ROUTES = (
    "/api/employer/cvs",
    "/api/employer/jobs",
    "/api/employer/applications/1/files/0",
)
KEYWORDS = ("engineer", "ecolog", "manager", "officer")
NO_MATCH_Q = "zzqxj nomatchprobe"
INJECTION_Q = "<script>window.__gjx=1</script>\"'><img src=x onerror=window.__gjx=2>"
SQL_Q = "' OR 1=1 --"
EXTERNAL_OK = frozenset(
    {401, 403, 429, 999}
)  # a bot wall still proves the target answers

STOP = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
        "we",
        "you",
        "your",
        "our",
        "will",
        "this",
        "that",
    }
)


# --------------------------------------------------------------------------- pure helpers (unit-tested)


def is_write_request(method: str, url: str = "") -> bool:
    """True for any request that could write: every method but GET/HEAD/OPTIONS."""
    return (method or "").upper() not in SAFE_METHODS


def is_analytics(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ANALYTICS_HOSTS)


def is_access_host(host: str | None) -> bool:
    return bool(host) and (host or "").lower().endswith(ACCESS_HOST_SUFFIX)


def clean_url(u: str | None) -> str | None:
    """Evidence URL: Access login query dropped, search/person-like values masked."""
    if not u:
        return u
    p = urlsplit(u)
    if is_access_host(p.hostname):
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    # an employer slug can be a sole trader's name: company-page and legacy employer paths are masked like q
    path = re.sub(r"/(employers|browse-jobs)/(?!index\.html)[^/]+", r"/\1/*", p.path)
    if p.query:
        qs = [
            (k, "*" if k.lower() in ("q", "email", "name", "token", "code") else v)
            for k, v in parse_qsl(p.query, keep_blank_values=True)
        ]
        return urlunsplit((p.scheme, p.netloc, path, urlencode(qs, safe="*"), ""))
    return (
        urlunsplit((p.scheme, p.netloc, path, "", p.fragment)) if path != p.path else u
    )


# Sources whose jobs have a public page: platform_worker/src/routes/board.js SLUG_RE (strat = numeric slug).
PAGE_SOURCES = ("strat", "gj", "gaia", "broadbean", "idibu", "logicmelon")
CLOSED_PAGES, CLOSED_PROBES = 4, 20  # J3-SEARCH-003 closed-job lookup ceiling (read-only GETs)


# board.js SLUG_RE, ref part: a strat ref is 1-20 digits, any other source's ref 1-64 of [A-Za-z0-9-]. A ref outside
# this can never have a public page (idOfSlug -> null -> 404), so it is no fixture for the 410 check.
STRAT_REF_RE = re.compile(r"\d{1,20}")
SOURCE_REF_RE = re.compile(r"[A-Za-z0-9-]{1,64}")


def closed_slugs(rows: list, site: str) -> list[str]:
    """Public page slugs of admin-list rows of `site`: '<site>:strat:N' -> 'N', '<site>:<src>:<ref>' -> '<src>-<ref>'
    for every source the Worker's board.js SLUG_RE serves (PAGE_SOURCES); any id SLUG_RE would refuse is skipped.
    J3-SEARCH-003 (run 50313859244): the old '[A-Za-z0-9-]+' check let through refs SLUG_RE never serves (a strat
    ref that is not all digits, such as the importer's closed stub 'strat:no-job-id', or a ref over 64 characters),
    which answer 404 however the job is closed."""
    out = []
    for r in rows or []:
        p = str((r or {}).get("id") or "").split(":")
        if len(p) != 3 or p[0] != site or p[1] not in PAGE_SOURCES:
            continue
        if p[1] == "strat":
            if STRAT_REF_RE.fullmatch(p[2]):
                out.append(p[2])
        elif SOURCE_REF_RE.fullmatch(p[2]):
            out.append(f"{p[1]}-{p[2]}")
    return out


def short(e: BaseException | str, n: int = 220) -> str:
    s = e if isinstance(e, str) else f"{type(e).__name__}: {e}"
    s = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", str(s))
    return re.sub(r"\s+", " ", s).strip()[:n]


def js_str(v) -> str:
    """String(v) as the browser renders it (42.0 -> '42')."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v)


def parse_figure(s) -> float | None:
    """'€67.5k' -> 67500, '38%' -> 38, '1,204' -> 1204."""
    if s is None:
        return None
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        return float(s)
    m = re.search(r"(-?\d[\d,]*(?:\.\d+)?)\s*([kKmM]?)", str(s))
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * {"k": 1e3, "m": 1e6}.get(m.group(2).lower(), 1)


def norm(s) -> str:
    s = "" if s is None else str(s)
    return re.sub("[̀-ͯ]", "", unicodedata.normalize("NFD", s.lower()))


def tokens(s) -> list[str]:
    return [
        w for w in re.split(r"[^a-z0-9+]+", norm(s)) if len(w) > 1 and w not in STOP
    ]


def haystack(j: dict) -> str:
    parts = [
        j.get("title"),
        j.get("employer"),
        j.get("location"),
        " ".join(j.get("sectors") or []),
        j.get("type"),
        j.get("summary"),
        j.get("text"),
    ]
    return snorm(" ".join("" if p is None else str(p) for p in parts))


def snorm(s) -> str:
    """board.js / lib.js norm: lower-case, whitespace collapsed and trimmed; no accent folding, no stopwords."""
    return re.sub(r"\s+", " ", "" if s is None else str(s)).lower().strip()


def matches_q(j: dict, q: str | None) -> bool:
    """board.js applyFilters / lib.js matchesQ: every whitespace word of q is a substring of the haystack,
    which includes the description (`text`, F24/GRE-6). Needs /api/jobs fetched WITHOUT text=0."""
    words = [w for w in snorm(q).split(" ") if w]
    if not words:
        return True
    h = haystack(j)
    return all(w in h for w in words)


def recompute(
    jobs: list[dict],
    q: str | None = None,
    loc: str | None = None,
    sector: str | None = None,
) -> list[dict]:
    """Independent port of lib.js filterJobs for q / loc / sector."""
    locn = norm(loc) if loc else ""
    secs = [x.strip() for x in norm(sector).split("|") if x.strip()] if sector else []
    out = []
    for j in jobs:
        if not matches_q(j, q):
            continue
        if locn and not (
            locn in norm(j.get("location"))
            or any(norm(r) == locn for r in (j.get("regions") or []))
        ):
            continue
        if secs and not any(norm(s) in secs for s in (j.get("sectors") or [])):
            continue
        out.append(j)
    return out


def is_closed(j: dict, today_iso: str) -> bool:
    """jobs.js isClosed: status not live, or closing date before today (UTC)."""
    if j.get("status") and j.get("status") != "live":
        return True
    c = str(j.get("closing") or "")[:10]
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", c)) and c < today_iso


def employer_slug(name) -> str:
    """pages.js employerSlug: lower-case, every run of other characters one hyphen (company page /{ed}/employers/<slug>/)."""
    s = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    return s or "x"


def hsts_ok(v: str | None) -> bool:
    if not v:
        return False
    m = re.search(r"max-age\s*=\s*(\d+)", v, re.I)
    return bool(m) and int(m.group(1)) >= 31536000 and "includesubdomains" in v.lower()


def forged_expired_jwt() -> str:
    """An Access-shaped JWT that expired in 1970, for a reserved .invalid address (no real user)."""

    def b64(o):
        return (
            base64.urlsafe_b64encode(json.dumps(o, separators=(",", ":")).encode())
            .rstrip(b"=")
            .decode()
        )

    head = b64({"alg": "RS256", "kid": "matrix-forged", "typ": "JWT"})
    body = b64(
        {
            "aud": ["matrix-forged"],
            "email": "expired-probe@example.invalid",
            "exp": 1,
            "iat": 0,
            "sub": "matrix-forged",
            "type": "app",
        }
    )
    return f"{head}.{body}.AAAA"


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def case_sites(case: dict, sites: list[str]) -> list[str]:
    if "-" in case.get("sites", []):
        return ["-"]
    return [s for s in case.get("sites", []) if s in sites]


def order_cases(cases: list[dict], tiers: list) -> list[dict]:
    """Stable order for one invocation: a case in tiers[i] runs after every case of an earlier tier and after every
    case in no tier. The LAST tier is for cases that end a session (sign-out): nothing may be scheduled after them."""
    def rank(c):
        return max((i + 1 for i, ids in enumerate(tiers) if c["id"] in ids), default=0)

    return sorted(cases, key=rank)


def assert_enders_last(order: list[str], dependents, enders) -> None:
    """Raise if a case that depends on a session is scheduled after a case that ends it (before any request)."""
    first = min((i for i, cid in enumerate(order) if cid in enders), default=None)
    if first is None:
        return
    late = [cid for cid in order[first + 1 :] if cid in dependents and cid not in enders]
    if late:
        raise RuntimeError(f"session-dependent cases scheduled after the sign-out case {order[first]}: {late}")


def not_automated_reason(case: dict, needs_sel: str) -> str:
    if needs_sel != "live_ro":
        return f"--needs {needs_sel}: this runner implements the live_ro checks only; case needs {case['needs']}"
    if case.get("matrix_status") == "NOT-BUILT":
        return f"feature not built per matrix ({short(case.get('matrix_status_note') or '', 160)}); needs {case['needs']}"
    if case["needs"] != "live_ro":
        return f"needs {case['needs']}: {case.get('needs_reason') or ''}; runner executes live_ro checks only"
    return "no implementation for this case"


# --------------------------------------------------------------------------- recorder


class CaseRun:
    def __init__(self, case: dict, site: str, env: str):
        self.case, self.site, self.env = case, site, env
        self.asserts: list[dict] = []
        self.errors: list[dict] = []
        self.notes: list[str] = []
        self.subs: list[dict] = []
        self.shots: dict[str, str] = {}
        self.cur: str | None = None
        self.t0 = time.monotonic()
        self.ran_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    @contextmanager
    def sub(self, name: str, dim: bool = True):
        self.cur = name
        rec = {
            "name": name,
            "dim": dim,
            "asserts": 0,
            "failed": 0,
            "error": None,
            "skipped": None,
        }
        self.subs.append(rec)
        try:
            yield rec
        except SkipSub as e:
            rec["skipped"] = short(str(e))
        except (
            Exception
        ) as e:  # recorded, not swallowed: the row turns BLOCKED unless an assertion failed
            rec["error"] = short(e)
            self.errors.append({"sub": name, "error": short(e)})
        finally:
            self.cur = None

    def check(self, name: str, ok, detail="", url: str | None = None) -> bool:
        ok = bool(ok)
        self.asserts.append(
            {
                "sub": self.cur,
                "name": name,
                "ok": ok,
                "detail": short(str(detail), 300),
                "url": clean_url(url),
            }
        )
        for s in self.subs:
            if s["name"] == self.cur:
                s["asserts"] += 1
                s["failed"] += 0 if ok else 1
        return ok

    def error(self, msg: str):
        self.errors.append({"sub": self.cur, "error": short(msg)})
        for s in self.subs:
            if s["name"] == self.cur and not s["error"]:
                s["error"] = short(msg)

    def note(self, msg: str):
        self.notes.append(f"[{self.cur}] {short(msg, 200)}")

    def executions_covered(self) -> int:
        per_site = max(
            1,
            int(self.case.get("executions") or 0)
            // max(1, len(self.case.get("sites") or [1])),
        )
        ran = sum(1 for s in self.subs if s["dim"] and s["asserts"] and not s["error"])
        return min(per_site, ran)

    def row(self) -> dict:
        c = self.case
        failed = [a for a in self.asserts if not a["ok"]]
        na = len(self.asserts)
        partial = ""
        if c.get("coverage") == "partial" and c.get("not_covered"):
            partial = f"; partial: not covered: {c['not_covered']}"
        xf = ""
        if c.get("matrix_status") == "EXPECTED-FAIL-ON-PROD":
            xf = f" (matrix expects a fail on prod: {short(c.get('matrix_status_note') or '', 120)})"
        if failed:
            status = "FAIL"
            f0 = failed[0]
            reason = f"{len(failed)} of {na} assertions failed; first: [{f0.get('sub')}] {f0['name']}: {f0['detail']}{xf}"
        elif self.errors or not na:
            status = "BLOCKED"
            if self.errors:
                e0 = self.errors[0]
                reason = (
                    f"{len(self.errors)} sub-run(s) could not complete; first: [{e0.get('sub')}] {e0.get('error')}"
                    f" ({na} assertions passed before that)"
                )
            else:
                reason = "no assertion executed: " + (
                    "; ".join(self.notes) or "nothing to check"
                )
        else:
            status = "PASS"
            reason = f"{na} assertions passed across {sum(1 for s in self.subs if s['asserts'])} sub-runs{partial}"
        first = failed[0] if failed else (self.asserts[0] if self.asserts else None)
        shot = None
        if first and first.get("sub") in self.shots:
            shot = self.shots[first.get("sub")]
        elif self.shots:
            shot = next(iter(self.shots.values()))
        return {
            "case_id": c["id"],
            "env": self.env,
            "site": self.site,
            "status": status,
            "reason": reason,
            "evidence": {
                "url": first["url"] if first else None,
                "assertion": (
                    f"[{first.get('sub')}] {first['name']}: {first['detail']}"
                    if first
                    else None
                ),
                "screenshot": shot,
                "checks": self.asserts,
                "subs": [{k: v for k, v in s.items()} for s in self.subs],
                "errors": self.errors,
                "notes": self.notes,
            },
            "ran_at": self.ran_at,
            "duration_ms": round((time.monotonic() - self.t0) * 1000),
            "journey": c["journey"],
            "priority": c["priority"],
            "needs": c["needs"],
            "matrix_status": c.get("matrix_status"),
            "coverage": c.get("coverage"),
            "not_covered": c.get("not_covered"),
            "executions_covered": self.executions_covered(),
        }


class SkipSub(Exception):
    """A sub-run that does not apply here (e.g. no apex host on staging); not an error."""


def normalize_row(row, case: dict, site: str, env: str) -> dict:
    """Make one row safe for the summary/HTML writers; a malformed row becomes a BLOCKED row with evidence.

    Run 49539347471 crashed three times (KeyError: 'sub') in build_html because matrix_signin's checks carry
    {name, ok, detail} with no 'sub'. One bad row must cost one row, never the whole run's report."""
    try:
        if not isinstance(row, dict):
            raise TypeError(f"row is {type(row).__name__}, not a dict")
        if row.get("status") not in STATUSES:
            raise ValueError(f"status {row.get('status')!r} not in {STATUSES}")
        for k in ("case_id", "site", "reason"):
            if k not in row:
                raise KeyError(k)
        ev = row.get("evidence")
        if not isinstance(ev, dict):
            raise TypeError("evidence is not a dict")
        checks = []
        for a in ev.get("checks") or []:
            if not isinstance(a, dict):
                raise TypeError(f"check is {type(a).__name__}, not a dict")
            a = dict(a)
            a.setdefault("sub", None)
            a.setdefault("name", "?")
            a.setdefault("detail", "")
            a["ok"] = bool(a.get("ok"))
            checks.append(a)
        errors = []
        for x in ev.get("errors") or []:
            x = dict(x) if isinstance(x, dict) else {"error": str(x)}
            x.setdefault("sub", None)
            x.setdefault("error", "")
            errors.append(x)
        ev.update({"checks": checks, "errors": errors})
        ev.setdefault("notes", [])
        ev.setdefault("screenshot", None)
        return row
    except Exception as e:  # recorded on the row, not raised
        bad = static_row(
            case,
            site,
            env,
            "BLOCKED",
            f"runner returned a malformed row ({type(e).__name__}: {short(e, 160)}); the case did not produce a "
            "trustworthy verdict",
        )
        bad["evidence"]["notes"] = [f"raw row: {short(repr(row), 400)}"]
        return bad


def static_row(case: dict, site: str, env: str, status: str, reason: str) -> dict:
    return {
        "case_id": case["id"],
        "env": env,
        "site": site,
        "status": status,
        "reason": reason,
        "evidence": {
            "url": None,
            "assertion": None,
            "screenshot": None,
            "checks": [],
            "subs": [],
            "errors": [],
            "notes": [],
        },
        "ran_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "duration_ms": 0,
        "journey": case["journey"],
        "priority": case["priority"],
        "needs": case["needs"],
        "matrix_status": case.get("matrix_status"),
        "coverage": case.get("coverage"),
        "not_covered": case.get("not_covered"),
        "executions_covered": 0,
    }


# --------------------------------------------------------------------------- network


class Pacer:
    """One clock for every navigation and HTTP request: >= gap seconds apart."""

    def __init__(self, gap: float):
        self.gap = max(MIN_GAP, float(gap))
        self.last = 0.0
        self.count = 0

    def wait(self):
        d = self.last + self.gap - time.monotonic()
        if d > 0:
            time.sleep(d)
        self.last = time.monotonic()
        self.count += 1


COND_PRIME_TRIES = 4  # GETs allowed to obtain a cache validator (floor 1): the first one only fills the edge cache
COND_TRIES = 3  # conditional GETs allowed to obtain a 304 (floor 1)
LOCKDOWN_CSP_RE = re.compile(r"default-src\s+['\"]none['\"]", re.I)


def conditional_headers(headers) -> dict:
    """The request headers that revalidate a response carrying `headers`: If-Modified-Since from Last-Modified, else
    If-None-Match from ETag. {} = the response has no validator."""
    lm = (headers.get("Last-Modified") or "").strip()
    if lm:
        return {"If-Modified-Since": lm}
    et = (headers.get("ETag") or "").strip()
    return {"If-None-Match": et} if et else {}


# x-gj-render of an answer the Worker gave without reading the live data (platform_worker/src/uptime.js DEGRADED).
STORED_RENDERS = ("stale-copy", "static-fallback", "static-unstamped")


class StoredCopy(RuntimeError):
    """The site answered from a stored or as-built copy: nothing read from it is evidence, so the row is BLOCKED."""


def stored_copy(headers, url: str) -> str:
    """'' for a normal answer, else why this answer cannot prove anything about the live site."""
    mark = next((str(v) for k, v in dict(headers or {}).items() if str(k).lower() == "x-gj-render"), "").strip().lower()
    return f"{clean_url(url)} answered with a stored copy (x-gj-render: {mark}), not a fresh one" if mark in STORED_RENDERS else ""


class Http:
    def __init__(
        self,
        pacer: Pacer,
        access_headers: dict | None = None,
        access_hosts: set | None = None,
    ):
        import requests  # lazy: --plan and the unit tests need no network stack

        self.requests = requests
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept": "*/*"})
        self.pacer = pacer
        self.access_headers = access_headers or {}
        self.access_hosts = access_hosts or set()
        self.count = 0

    def get(
        self,
        url: str,
        headers: dict | None = None,
        cookies: dict | None = None,
        timeout: float = 25,
        follow: bool = False,
        method: str = "GET",
        anon: bool = False,
    ):
        """GET via the shared session. anon=True: a clean, stateless request with no Access service-token
        headers and no session cookies (only the cookies passed here), i.e. exactly what a stranger's curl sends.
        Run 49539347471: the anonymous admin probes went out with the service token and got 200/403/405 from
        behind Access, where a stranger gets 302 to <team>.cloudflareaccess.com."""
        if is_write_request(method, url):
            raise RuntimeError(
                f"refused: {method} is a write method (read-only runner)"
            )
        h = dict(headers or {})
        if (
            not anon
            and self.access_headers
            and (urlsplit(url).hostname or "") in self.access_hosts
        ):
            h.update(self.access_headers)
        self.pacer.wait()
        self.s.cookies.clear()
        t0 = time.monotonic()
        if anon:
            h = {"User-Agent": UA, "Accept": "*/*", **h}
            r = self.requests.request(
                method,
                url,
                headers=h,
                cookies=cookies,
                allow_redirects=follow,
                timeout=timeout,
            )
        else:
            r = self.s.request(
                method,
                url,
                headers=h,
                cookies=cookies,
                allow_redirects=follow,
                timeout=timeout,
            )
        _ = r.content
        r.ms = round((time.monotonic() - t0) * 1000)
        self.count += 1
        if why := stored_copy(r.headers, url):
            raise StoredCopy(why)
        return r

    def trace(self, url: str, allowed: set, max_hops: int = 8, **kw) -> dict:
        """Follow redirects only inside `allowed` hosts; stop at the first foreign host."""
        t = self._trace(url, allowed, max_hops, **kw)
        t["anon"] = bool(kw.get("anon"))
        return t

    def _trace(self, url: str, allowed: set, max_hops: int = 8, **kw) -> dict:
        hops, cur = [], url
        for _ in range(max_hops):
            try:
                r = self.get(cur, **kw)
            except self.requests.exceptions.SSLError as e:
                return {
                    "hops": hops,
                    "final": cur,
                    "status": None,
                    "foreign": None,
                    "resp": None,
                    "error": "TLS " + short(e, 160),
                }
            except self.requests.exceptions.RequestException as e:
                return {
                    "hops": hops,
                    "final": cur,
                    "status": None,
                    "foreign": None,
                    "resp": None,
                    "error": short(e, 160),
                }
            loc = r.headers.get("Location")
            nxt = urljoin(cur, loc) if loc else None
            hops.append(
                {
                    "status": r.status_code,
                    "url": clean_url(cur),
                    "location": clean_url(nxt),
                }
            )
            if 300 <= r.status_code < 400 and nxt:
                host = (urlsplit(nxt).hostname or "").lower()
                if host not in allowed:
                    return {
                        "hops": hops,
                        "final": nxt,
                        "status": r.status_code,
                        "foreign": host,
                        "resp": r,
                        "error": None,
                    }
                cur = nxt
                continue
            return {
                "hops": hops,
                "final": cur,
                "status": r.status_code,
                "foreign": None,
                "resp": r,
                "error": None,
            }
        return {
            "hops": hops,
            "final": cur,
            "status": None,
            "foreign": None,
            "resp": None,
            "error": f"more than {max_hops} redirects",
        }


def refusal_ok(t: dict, allow_access: bool = True) -> bool:
    """The exact correct refusal for an anonymous admin probe: the chain ends in a redirect to the Access login
    host (Pages behind Access: 302 to <team>.cloudflareaccess.com) or in 401/403 (Worker / Access edge), and no
    hop answered 200. A 200 (data served to a stranger), a 405 (the Worker was reached), a 5xx or a redirect to
    any other host all FAIL."""
    if any(h.get("status") == 200 for h in t.get("hops") or []):
        return False
    s = t.get("status") or 0
    if allow_access and is_access_host(t.get("foreign")) and s in (301, 302, 303, 307, 308):
        return True
    return not t.get("foreign") and s in (401, 403)


def chain(t: dict) -> str:
    s = " -> ".join(str(h["status"]) for h in t["hops"])
    if t.get("foreign"):
        s += f" -> {t['foreign']}"
    if t.get("error"):
        s += f" ({t['error']})"
    return s or "no response"


# --------------------------------------------------------------------------- browser

NAV_JS = r"""() => { const n = performance.getEntriesByType('navigation')[0];
  return n ? {ttfb: Math.round(n.responseStart), load: Math.round(n.loadEventEnd), dcl: Math.round(n.domContentLoadedEventEnd)} : null; }"""

JOBS_STATE_JS = r"""() => { const c = document.querySelector('[data-count]'); const b = c && c.querySelector('b');
  const t = c ? c.textContent : ''; const m = t.match(/\d[\d,]*/);
  const rows = [...document.querySelectorAll('article.row[data-id]')];
  const jobA = r => r.querySelector('a[href*="/jobs/"]:not([href*="?"])');
  const first = rows.find(r => jobA(r));
  const sel = document.querySelector('#f-sector'), q = document.querySelector('#f-q');
  return { n: b ? parseInt(b.textContent.replace(/,/g, ''), 10) : (m ? parseInt(m[0].replace(/,/g, ''), 10) : null),
    countText: t.replace(/\s+/g, ' ').trim().slice(0, 60), rows: rows.length,
    visible: rows.filter(e => !e.hidden && e.getClientRects().length > 0).length,
    sector: sel ? sel.value : null, qlen: q ? q.value.length : null,
    live: !!document.querySelector('[data-board][data-live]'), firstJob: first ? jobA(first).href : null,
    sw: document.documentElement.scrollWidth, iw: window.innerWidth }; }"""

JOB_PAGE_JS = r"""() => { const f = document.querySelector('#apply-form');
  const fld = n => f ? f.querySelector('[name="' + n + '"]') : null;
  const vis = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const h1 = document.querySelector('h1');
  const emp = [...document.querySelectorAll('main a[href]:not([data-ad])')].map(a => a.href)
    .find(h => /\/(ie|uk)\/employers\/[a-z0-9-]+\/?$/.test(new URL(h).pathname) || /\/browse-jobs\/[^/]+\/?$/.test(new URL(h).pathname)) || null;
  return { h1: !!(h1 && h1.textContent.trim()), form: !!f,
    action: f ? (f.getAttribute('action') || '') : null, method: f ? (f.getAttribute('method') || '').toLowerCase() : null,
    req: Object.fromEntries(['name', 'email', 'cv', 'consent'].map(n => [n, !!(fld(n) && fld(n).required)])),
    vis: Object.fromEntries(['name', 'email', 'cv', 'consent'].map(n => [n, vis(fld(n))])),
    accept: fld('cv') ? (fld('cv').getAttribute('accept') || '') : null,
    honeypot: !!fld('website'), jobId: !!(fld('job_id') && fld('job_id').value),
    apply: [...document.querySelectorAll('a[data-apply]')].map(a => a.getAttribute('href') || ''),
    emp: emp, sw: document.documentElement.scrollWidth, iw: window.innerWidth }; }"""

# Company page (/{ed}/employers/<slug>/): "<n> live roles" lede, then one card per role linking /{ed}/jobs/<id>/
# (live 9 Dec renders article.role cards; the worker source renders article.row: both are read through the links).
COMPANY_JS = r"""() => { const l = document.querySelector('.pagehead .lede'); const h1 = document.querySelector('h1');
  const m = l ? l.textContent.replace(/,/g, '').match(/(\d+)\s+live/) : null;
  const keys = [...document.querySelectorAll('.emp-profile a[href]')].map(a => new URL(a.href, location.href).pathname)
    .map(p => (p.match(/\/jobs\/([^/]+)\/(index\.html)?$/) || [])[1]).filter(k => k && k !== 'index.html');
  return { h1: !!(h1 && h1.textContent.trim()), lede: m ? parseInt(m[1], 10) : (l && /No live roles/.test(l.textContent) ? 0 : null),
    ids: [...new Set(keys)] }; }"""


def job_key(path: str) -> str:
    """The <id> segment of a job page path /{ed}/jobs/<id>/ (company-page links and /api/jobs hrefs compare on it)."""
    m = re.search(r"/jobs/([^/?#]+)/(?:index\.html)?$", str(path or ""))
    return m.group(1) if m and m.group(1) != "index.html" else ""


HOME_LIVE_JS = r"""() => ({
  live: [...document.querySelectorAll('[data-live]')].map(e => [e.getAttribute('data-live'), e.textContent.trim()]),
  stat: [...document.querySelectorAll('[data-stat]')].map(e => [e.getAttribute('data-stat'), e.textContent.trim().slice(0, 24)]),
  sec: [...document.querySelectorAll('[data-live-sector]')].map(e => { const n = e.querySelector('.n');
    return [e.getAttribute('data-live-sector'), n && n.firstChild ? String(n.firstChild.nodeValue || '').trim() : '']; }),
  liveApi: document.body.getAttribute('data-live-api') })"""

BUTTONS_JS = r"""() => [...document.querySelectorAll('button, input[type=submit]')]
  .filter(b => b.getClientRects().length > 0)
  .map(b => (b.innerText || b.value || '').replace(/\s+/g, ' ').trim()).filter(Boolean).slice(0, 24)"""

OVERFLOW_JS = (
    "() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})"
)

INJ_JS = r"""() => ({gjx: typeof window.__gjx, img: document.querySelectorAll('img[src="x"]').length,
  scr: [...document.scripts].filter(s => (s.textContent || '').includes('__gjx')).length})"""


class Browser:
    def __init__(
        self,
        pw,
        pacer: Pacer,
        meta: dict,
        shot_dir: Path,
        access_headers=None,
        access_hosts=None,
    ):
        from playwright.sync_api import TimeoutError as PWTimeout  # lazy import

        self.PWTimeout = PWTimeout
        self.b = pw.chromium.launch()
        self.meta = meta
        self.pacer = pacer
        self.shot_dir = shot_dir
        self.access_headers = access_headers or {}
        self.access_hosts = access_hosts or set()
        self.pages: dict[str, tuple] = {}
        self.stored: list[str] = []  # answers this case got from a stored copy (stored_copy)
        self.meta["browser"] = f"chromium {self.b.version}"

    def _route(self, route, request, anon: bool = False):
        if is_analytics(request.url):
            self.meta["blocked_analytics"] += 1
            route.abort()
            return
        if is_write_request(request.method, request.url):
            self.meta["blocked_writes"] += 1
            route.abort()
            return
        if (
            not anon
            and self.access_headers
            and (urlsplit(request.url).hostname or "") in self.access_hosts
        ):
            route.continue_(headers={**request.headers, **self.access_headers})
            return
        route.continue_()

    def page(self, device: str):
        if device in self.pages:
            return self.pages[device][1]
        if len(self.pages) >= MAX_CONTEXTS:
            raise RuntimeError("context cap reached")
        # "<device>-anon": a separate, cookie-less context whose requests never get the Access service-token
        # headers (a stranger's browser), for the "/admin/ lands on the Access login page" checks.
        anon = device.endswith(ANON_SUFFIX)
        ctx = self.b.new_context(
            user_agent=UA, **DEVICES[device[: -len(ANON_SUFFIX)] if anon else device]
        )
        ctx.route(
            "**/*", lambda route, req, anon=anon: self._route(route, req, anon=anon)
        )
        pg = ctx.new_page()
        pg.set_default_timeout(20000)
        log: list = []
        pg.on("request", lambda r, log=log: log.append((r.method, r.url)))
        pg.on("response", self._note_stored)
        self.pages[device] = (ctx, pg, log)
        self._guard_selftest(device, pg)
        return pg

    def _note_stored(self, resp):
        if why := stored_copy(resp.headers, resp.url):
            self.stored.append(why)

    def assert_fresh(self):
        """Raise when the browser was given a stored copy since the last call, whatever request asked for it."""
        got, self.stored = self.stored, []
        if got:
            raise StoredCopy(got[0])

    def _guard_selftest(self, device: str, pg):
        """Prove the write guard fires before any real page: a POST to a reserved .invalid host."""
        before = self.meta["blocked_writes"]
        res = pg.evaluate(
            "() => fetch('https://matrix-guard-probe.invalid/x', {method: 'POST', body: 'x'})"
            ".then(r => 'sent:' + r.status, e => 'blocked:' + e.name)"
        )
        fired = self.meta["blocked_writes"] > before and str(res).startswith("blocked")
        self.meta["guard_selftest"][device] = bool(fired)
        if not fired:
            raise SystemExit(
                f"write guard did not fire on {device} ({res}); aborting to stay read-only"
            )
        self.meta["blocked_writes"] = (
            before  # the probe is not a page write; keep the counter honest
        )

    def reset(self, device: str):
        if device in self.pages:
            self.pages.pop(device)[0].close()

    def log(self, device: str) -> list:
        return self.pages[device][2] if device in self.pages else []

    def goto(self, device: str, url: str):
        pg = self.page(device)
        self.pages[device][2].clear()
        self.pacer.wait()
        self.meta["navigations"] += 1
        resp = pg.goto(url, wait_until="load", timeout=30000)
        self.settle(pg)
        return pg, resp

    def settle(self, pg, idle_ms: int = 8000, extra_ms: int = 600):
        try:
            pg.wait_for_load_state("networkidle", timeout=idle_ms)
        except self.PWTimeout:
            self.meta[
                "idle_timeouts"
            ] += 1  # a long-lived request; the page is read after `load` instead
        pg.wait_for_timeout(extra_ms)
        self.assert_fresh()

    def shot(self, device: str, name: str) -> str | None:
        if device not in self.pages:
            return None
        self.shot_dir.mkdir(parents=True, exist_ok=True)
        p = self.shot_dir / (re.sub(r"[^A-Za-z0-9_.-]+", "_", name) + ".png")
        self.pages[device][1].screenshot(path=str(p))
        return p.relative_to(ROOT).as_posix()

    def close(self):
        for d in list(self.pages):
            self.reset(d)
        self.b.close()


# --------------------------------------------------------------------------- site config + data


@dataclass
class SiteCfg:
    site: str
    www: str
    apex: str | None
    api: str
    hosts: set = field(default_factory=set)

    @property
    def ed(self) -> str:
        return self.site

    @property
    def www_host(self) -> str:
        return urlsplit(self.www).hostname or ""

    def base(self, host: str) -> str:
        if host == "apex":
            if not self.apex:
                raise SkipSub("this environment has one host per site (no apex)")
            return self.apex
        return self.www


JOBS_SHAPE_LIMIT = 50
JOB_LIST_FIELDS = (
    "id", "title", "employer", "location", "region", "regions", "type", "sal_text", "sectors", "posted", "closing",
    "summary",
)
MAX_JOB_REGIONS = 10  # facets.js MAX_REGIONS / job_facets.regions_json CHECK


def job_regions_defect(job) -> str | None:
    """Why one /api/jobs entry breaks the multi-region shape (None = fine). The pre-request-4 Worker has neither
    `region` nor `regions`, so every one of its jobs is a defect."""
    if not isinstance(job, dict):
        return "not an object"
    missing = [f for f in JOB_LIST_FIELDS if f not in job]
    if missing:
        return f"missing field(s) {', '.join(missing)}"
    region, regions = job["region"], job["regions"]
    if not isinstance(region, str):
        return "region is not text"
    if not isinstance(regions, list) or not all(isinstance(x, str) and x.strip() for x in regions):
        return "regions is not a list of non-empty names"
    if len(set(regions)) != len(regions):
        return "regions repeats a name"
    if len(regions) > MAX_JOB_REGIONS:
        return f"regions lists {len(regions)} names (more than {MAX_JOB_REGIONS})"
    if region and not regions:
        return "region is set but regions is empty"
    return None


def site_cfgs(env: str, envs: dict, sites: list[str]) -> dict[str, SiteCfg]:
    out = {}
    for s in sites:
        if env == "live":
            e = envs["envs"]["production"]
            www = e["smoke_origins"]["board_urls"][s].rstrip("/")
            apex = e["board_urls"][s].rstrip("/")
            api = ((e.get("api_base") or {}).get(s) or www).rstrip("/")
        else:
            e = envs["envs"][env]
            www, apex = e["board_urls"][s].rstrip("/"), None
            api = ((e.get("api_base") or {}).get(s) or www).rstrip("/")
        hosts = {urlsplit(www).hostname}
        if apex:
            hosts.add(urlsplit(apex).hostname)
        out[s] = SiteCfg(site=s, www=www, apex=apex, api=api, hosts=hosts)
    return out


class SiteData:
    """Per-site facts fetched once over HTTP, for the independent recompute (never printed)."""

    def __init__(self, http: Http, cfg: SiteCfg):
        self.http, self.cfg = http, cfg
        self.stats = self.fetch_stats()
        self.jobs, self.total, self.today, self.pages = self.fetch_jobs()
        utc_today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        self.today_iso = max(str(self.today or "")[:10], utc_today)
        self.live = [j for j in self.jobs if not is_closed(j, self.today_iso)]
        self.ids = {str(j.get("id")) for j in self.jobs}

    def fetch_stats(self) -> dict:
        url = f"{self.cfg.api}/api/stats?site={self.cfg.site}"
        r = self.http.get(url)
        if r.status_code != 200:
            raise RuntimeError(f"/api/stats answered {r.status_code}")
        return r.json()

    def fetch_jobs(self):
        jobs: dict[str, dict] = {}
        after, total, today, pages = None, None, None, 0
        while pages < 40:
            # text kept: the app's keyword search matches the description (F24)
            q = {"view": "board", "site": self.cfg.site, "limit": "50"}
            if after:
                q["after"] = after
            r = self.http.get(f"{self.cfg.api}/api/jobs?{urlencode(q)}")
            if r.status_code != 200:
                raise RuntimeError(
                    f"/api/jobs page {pages + 1} answered {r.status_code}"
                )
            d = r.json()
            pages += 1
            if total is None:
                total, today = d.get("total"), d.get("today")
            new = 0
            for j in d.get("jobs") or []:
                jid = str(j.get("id") or "")
                if jid and jid not in jobs:
                    jobs[jid] = j
                    new += 1
            after = d.get("next")
            if not after or not new:
                break
        return list(jobs.values()), total, today, pages

    def job_path(self, j: dict) -> str:
        href = j.get("href")
        if isinstance(href, str) and href.startswith("/"):
            return href
        return f"/{self.cfg.ed}/jobs/{j['id']}/"

    def sample(self, k: int) -> list[dict]:
        n = len(self.live)
        if not n:
            return []
        idx = sorted({min(n - 1, round(i * (n - 1) / max(1, k - 1))) for i in range(k)})
        return [self.live[i] for i in idx]

    def sectors_by_n(self) -> list[tuple[str, int]]:
        sec = [
            (s.get("name"), int(s.get("n") or 0))
            for s in self.stats.get("sectors") or []
        ]
        return sorted([x for x in sec if x[0] and x[1] > 0], key=lambda x: -x[1])

    def sector_n(self, name: str) -> int | None:
        for s in self.stats.get("sectors") or []:
            if s.get("name") == name:
                return int(s.get("n") or 0)
        return None

    def pick_keyword(self) -> tuple[str, int]:
        for kw in KEYWORDS:
            n = len(recompute(self.live, q=kw))
            if 0 < n < len(self.live):
                return kw, n
        return KEYWORDS[0], len(recompute(self.live, q=KEYWORDS[0]))

    def top_region(self) -> str | None:
        regs = sorted(
            [r for r in self.stats.get("regions") or [] if int(r.get("n") or 0) > 0],
            key=lambda r: -int(r.get("n") or 0),
        )
        return regs[0]["name"] if regs else None


# --------------------------------------------------------------------------- runner


class Runner:
    def __init__(self, args, cfgs: dict[str, SiteCfg], meta: dict, shot_dir: Path):
        self.args, self.cfgs, self.meta, self.shot_dir = args, cfgs, meta, shot_dir
        self.pacer = Pacer(args.gap)
        hdrs, hosts = {}, set()
        cid, sec = os.environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID"), os.environ.get(
            "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"
        )
        if args.env != "live" and cid and sec:
            hdrs = {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec}
            hosts = {c.www_host for c in cfgs.values()}
        self.meta["access_service_token"] = bool(hdrs)
        self.http = Http(self.pacer, hdrs, hosts)
        self.access = (hdrs, hosts)
        self.br: Browser | None = None
        self._data: dict[str, SiteData] = {}
        self.forward = (
            json.loads(FORWARD_MAP.read_text(encoding="utf-8"))
            if FORWARD_MAP.exists()
            else {"domains": []}
        )

    def start(self, pw):
        self.br = Browser(pw, self.pacer, self.meta, self.shot_dir, *self.access)

    def data(self, cfg: SiteCfg) -> SiteData:
        if cfg.site not in self._data:
            self._data[cfg.site] = SiteData(self.http, cfg)
            d = self._data[cfg.site]
            self.meta["data"][cfg.site] = {
                "api_total": d.total,
                "api_pages": d.pages,
                "jobs_listed": len(d.jobs),
                "live_after_closing_filter": len(d.live),
                "stats_live_jobs": d.stats.get("live_jobs"),
                "stats_sectors": len(d.stats.get("sectors") or []),
            }
        return self._data[cfg.site]

    def run_case(self, case: dict, site: str) -> dict:
        run = CaseRun(case, site, self.args.env)
        fn = getattr(self, "c_" + case["id"].replace("-", "_"), None)
        if fn is None:
            return static_row(
                case,
                site,
                self.args.env,
                "NOT_AUTOMATED",
                "no implementation for this case",
            )
        cfg = self.cfgs[site]
        if self.br:
            self.br.stored = []
        try:
            fn(run, cfg)
            if self.br:
                self.br.assert_fresh()  # a stored copy that came with a click, after the last settle
        except SystemExit:
            raise
        except (
            Exception
        ) as e:  # recorded on the row; the run goes on with the next case
            run.errors.append({"sub": run.cur, "error": short(e)})
        return run.row()

    # ---- small shared steps -------------------------------------------------
    def shot(self, run: CaseRun, device: str):
        p = self.br.shot(device, f"{run.case['id']}_{run.site}_{run.cur}")
        if p:
            run.shots[run.cur] = p

    def nav(
        self,
        run: CaseRun,
        device: str,
        url: str,
        expect: int | None = 200,
        label: str = "page",
    ):
        pg, resp = self.br.goto(device, url)
        status = resp.status if resp else None
        if expect is not None:
            run.check(
                f"{label} answers {expect}", status == expect, f"HTTP {status}", pg.url
            )
        return pg, status

    def jobs_state(self, pg) -> dict:
        return pg.evaluate(JOBS_STATE_JS)

    def ensure_filters(self, pg):
        if not pg.is_visible("#f-sector"):
            btn = pg.locator("[data-sheet-open]:visible")
            if btn.count():
                btn.first.click()
                pg.wait_for_timeout(500)

    def close_sheet(self, pg):
        btn = pg.locator("[data-sheet-close]:visible")
        if btn.count():
            btn.last.click()
            pg.wait_for_timeout(600)

    def refused(self, run: CaseRun, t: dict, label: str, allow_access: bool = True):
        """An anonymous probe passes only on a real refusal: a redirect to the Access login host, or 401/403,
        with no 200 anywhere in the chain. A probe that carried credentials proves nothing: BLOCKED, not PASS."""
        if not t.get("anon"):
            run.error(
                f"{label}: probe was not sent anonymously (runner defect: trace without anon=True)"
            )
            return
        if t["error"] and not any(h.get("status") == 200 for h in t["hops"]):
            # The chain broke on the network before any answer could prove or disprove the refusal: BLOCKED.
            # A 200 already seen in the chain is a real leak and still FAILs below.
            run.error(f"{label}: {t['error']}")
            return
        run.check(
            f"{label} refused anonymously",
            refusal_ok(t, allow_access),
            f"chain {chain(t)}",
            t["hops"][0]["url"] if t["hops"] else None,
        )

    def search_hero(self, run: CaseRun, device: str, base: str, kw: str):
        pg, _ = self.nav(run, device, f"{base}/{run.site}/", label="home")
        pg.fill("#s-q", kw)
        # Submit with Enter in the box: no suggestion is selected, so the form submits with q. Escape is not used
        # (#s-q is type=search: Chromium clears it on Escape) and the button is not clicked (the open typeahead can
        # sit over it on a phone, and a picked "place" suggestion empties q). Trial 9 Dec, both caught.
        self.pacer.wait()
        self.br.meta["navigations"] += 1
        with pg.expect_navigation(wait_until="load", timeout=30000):
            pg.press("#s-q", "Enter")
        self.br.settle(pg)
        return pg

    # ---- J1 ---------------------------------------------------------------
    def c_J1_SIGNIN_011(self, run: CaseRun, cfg: SiteCfg):
        jwt = forged_expired_jwt()
        with run.sub("www"):
            for path in ("/admin/", "/api/admin/jobs"):
                t = self.http.trace(
                    cfg.www + path,
                    cfg.hosts,
                    headers={"Cf-Access-Jwt-Assertion": jwt},
                    cookies={"CF_Authorization": jwt},
                    anon=True,
                )
                self.refused(run, t, f"{path} with an expired token")

    def c_J1_PERM_002(self, run: CaseRun, cfg: SiteCfg):
        for host in ("www", "apex"):
            with run.sub(host):
                base = cfg.base(host)
                for path in ("/admin", "/admin/", "/admin/accounts/"):
                    self.refused(
                        run, self.http.trace(base + path, cfg.hosts, anon=True), f"{host} {path}"
                    )

    def c_J1_PERM_003(self, run: CaseRun, cfg: SiteCfg):
        for host in ("www", "apex"):
            with run.sub(host):
                base = cfg.base(host)
                for path in ADMIN_GET_ROUTES:
                    self.refused(
                        run,
                        self.http.trace(base + path, cfg.hosts, anon=True),
                        f"{host} GET {path}",
                    )

    # ---- J3 ---------------------------------------------------------------
    def c_J3_SEARCH_001(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        live, total = d.live, len(d.live)
        kw, kw_n = d.pick_keyword()
        region = d.top_region()
        ed = cfg.ed
        sector = None
        with run.sub("www-laptop"):
            pg, _ = self.nav(run, "laptop", f"{cfg.www}/{ed}/jobs/", label="jobs page")
            st = self.jobs_state(pg)
            run.check(
                "list total equals /api/jobs live count",
                st["n"] == total,
                f"page {st['n']} vs api {total} (api total field {d.total})",
                pg.url,
            )
            run.check(
                "rendered rows equal the count label",
                st["visible"] == st["n"],
                f"{st['visible']} visible rows vs label {st['n']}",
                pg.url,
            )
            self.ensure_filters(pg)
            pg.fill("#f-q", kw)
            pg.wait_for_timeout(700)
            st = self.jobs_state(pg)
            run.check(
                f"keyword '{kw}' count equals recompute",
                st["n"] == kw_n,
                f"page {st['n']} vs recompute {kw_n}",
                pg.url,
            )
            run.check(
                "keyword persists in the URL",
                parse_qs(urlsplit(pg.url).query).get("q") == [kw],
                "q param present" if "q=" in pg.url else "no q param",
                pg.url,
            )
            pg.fill("#f-q", "")
            pg.wait_for_timeout(500)
            opts = pg.eval_on_selector_all(
                "#f-sector option", "els => els.map(e => e.value)"
            )
            sector = next((s for s, _n in d.sectors_by_n() if s in opts), None)
            if not sector:
                run.error("no /api/stats sector is an option of #f-sector")
            else:
                pg.select_option("#f-sector", sector)
                pg.wait_for_timeout(700)
                st = self.jobs_state(pg)
                exp, sn = len(recompute(live, sector=sector)), d.sector_n(sector)
                run.check(
                    "sector select holds the chosen sector",
                    st["sector"] == sector,
                    f"select value matches: {st['sector'] == sector}",
                    pg.url,
                )
                run.check(
                    f"sector '{sector}' count equals recompute",
                    st["n"] == exp,
                    f"page {st['n']} vs recompute {exp}",
                    pg.url,
                )
                run.check(
                    f"sector '{sector}' count equals /api/stats n",
                    st["n"] == sn,
                    f"page {st['n']} vs stats {sn}",
                    pg.url,
                )
                run.check(
                    "sector persists in the URL",
                    parse_qs(urlsplit(pg.url).query).get("sector") == [sector],
                    (
                        "sector param present"
                        if "sector=" in pg.url
                        else "no sector param"
                    ),
                    pg.url,
                )
                pg.select_option("#f-sector", "")
                pg.wait_for_timeout(500)
            if region:
                pg.fill("#f-loc", region)
                pg.wait_for_timeout(700)
                st = self.jobs_state(pg)
                exp = len(recompute(live, loc=region))
                run.check(
                    f"region '{region}' count equals recompute",
                    st["n"] == exp,
                    f"page {st['n']} vs recompute {exp}",
                    pg.url,
                )
                run.check(
                    "region persists in the URL",
                    "loc=" in pg.url,
                    "loc param present" if "loc=" in pg.url else "no loc param",
                    pg.url,
                )
                pg.fill("#f-loc", "")
                pg.wait_for_timeout(500)
            else:
                run.note("no region with n > 0 in /api/stats")
            counts = []
            for v in ("40000", "200000"):
                pg.fill("#f-smin", v)
                pg.wait_for_timeout(700)
                counts.append(self.jobs_state(pg)["n"])
            run.check(
                "min salary 40000 count not above the total",
                counts[0] is not None and counts[0] <= total,
                f"{counts[0]} vs total {total}",
                pg.url,
            )
            run.check(
                "a higher min salary never returns more",
                counts[1] is not None
                and counts[0] is not None
                and counts[1] <= counts[0],
                f"200000 -> {counts[1]}, 40000 -> {counts[0]}",
                pg.url,
            )
            run.check(
                "min salary persists in the URL",
                "smin=" in pg.url,
                "smin param present" if "smin=" in pg.url else "no smin param",
                pg.url,
            )
            pg.fill("#f-smin", "")
            pg.wait_for_timeout(500)
            st = self.jobs_state(pg)
            if not st["firstJob"]:
                run.error("no job link in the list")
            else:
                pg, _ = self.nav(run, "laptop", st["firstJob"], label="first job page")
                run.check(
                    "job page has a heading",
                    pg.evaluate(JOB_PAGE_JS)["h1"],
                    "h1 present",
                    pg.url,
                )
            self.shot(run, "laptop")
        with run.sub("www-laptop-landings"):
            pg, _ = self.nav(
                run, "laptop", f"{cfg.www}/{ed}/sectors/", label="sectors page"
            )
            links = pg.eval_on_selector_all(
                "a[href*='sector=']", "els => els.map(a => a.href)"
            )
            want = (
                [
                    h
                    for h in links
                    if parse_qs(urlsplit(h).query).get("sector") == [sector]
                ]
                if sector
                else []
            )
            link = (want or links or [None])[0]
            if not link:
                run.error("sectors page has no sector landing link")
            else:
                sec = parse_qs(urlsplit(link).query).get("sector", [""])[0]
                pg, _ = self.nav(run, "laptop", link, label="sector landing")
                st = self.jobs_state(pg)
                exp = len(recompute(live, sector=sec))
                run.check(
                    "landing select holds its sector",
                    st["sector"] == sec,
                    f"select value matches: {st['sector'] == sec}",
                    pg.url,
                )
                run.check(
                    "sector landing count equals recompute",
                    st["n"] == exp,
                    f"page {st['n']} vs recompute {exp}",
                    pg.url,
                )
                if "|" not in sec:
                    sn = d.sector_n(sec)
                    run.check(
                        "sector landing count equals /api/stats n",
                        st["n"] == sn,
                        f"page {st['n']} vs stats {sn}",
                        pg.url,
                    )
            job = d.sample(1)[0] if live else None
            if job:
                pg, _ = self.nav(
                    run, "laptop", cfg.www + d.job_path(job), label="job page"
                )
                emp = pg.evaluate(JOB_PAGE_JS)["emp"]
                slug = employer_slug(job.get("employer"))
                run.check(
                    "job page links to the employer's company page",
                    bool(emp),
                    (
                        "employer link found"
                        if emp
                        else f"no /{ed}/employers/<slug>/ or /browse-jobs/ link in main (employer shown as plain text)"
                    ),
                    pg.url,
                )
                # Follow the link when there is one, else open the worker's company route for this job's employer
                # directly, so the company page itself is still measured.
                target = emp or f"{cfg.www}/{ed}/employers/{slug}/"
                pg, status = self.nav(run, "laptop", target, label="company page")
                cp = pg.evaluate(COMPANY_JS)
                mine = [j for j in live if employer_slug(j.get("employer")) == slug]
                own = {job_key(d.job_path(j)) for j in mine}
                shown = set(cp["ids"])
                miss_today = sum(
                    1
                    for j in mine
                    if job_key(d.job_path(j)) not in shown
                    and str(j.get("posted") or "")[:10] == d.today_iso
                )
                run.check(
                    "company page answers 200 with a heading",
                    status == 200 and cp["h1"],
                    f"status {status}, h1 {cp['h1']}",
                    pg.url,
                )
                run.check(
                    "company page lists at least one role",
                    len(shown) >= 1,
                    f"{len(shown)} role rows (lede {cp['lede']})",
                    pg.url,
                )
                run.check(
                    "company page roles equal the employer's live roles (id sets)",
                    shown == own and cp["lede"] == len(own),
                    f"page rows {len(shown)}, lede {cp['lede']} vs recompute {len(own)}; "
                    f"missing {len(own - shown)} ({miss_today} posted today), extra {len(shown - own)}",
                    pg.url,
                )
            self.shot(run, "laptop")
        with run.sub("www-phone"):
            pg = self.search_hero(run, "phone", cfg.www, kw)
            st = self.jobs_state(pg)
            u = urlsplit(pg.url)
            run.check(
                "hero search lands on the jobs page with q",
                u.path.rstrip("/").endswith("/jobs")
                and parse_qs(u.query).get("q") == [kw],
                f"path {u.path}, q present: {'q=' in u.query}",
                pg.url,
            )
            run.check(
                f"hero search '{kw}' count equals recompute",
                st["n"] == kw_n,
                f"page {st['n']} vs recompute {kw_n}",
                pg.url,
            )
            pg, _ = self.nav(run, "phone", f"{cfg.www}/{ed}/jobs/", label="jobs page")
            if sector:
                pg.locator("[data-sheet-open]:visible").first.click()
                pg.wait_for_timeout(500)
                pg.select_option("#f-sector", sector)
                pg.wait_for_timeout(600)
                self.close_sheet(pg)
                st = self.jobs_state(pg)
                sn = d.sector_n(sector)
                run.check(
                    "phone sheet sector count equals /api/stats n",
                    st["n"] == sn,
                    f"page {st['n']} vs stats {sn}",
                    pg.url,
                )
            if st.get("firstJob"):
                pg, _ = self.nav(run, "phone", st["firstJob"], label="job page (phone)")
                run.check(
                    "job page has a heading (phone)",
                    pg.evaluate(JOB_PAGE_JS)["h1"],
                    "h1 present",
                    pg.url,
                )
            self.shot(run, "phone")
        with run.sub("apex-laptop"):
            base = cfg.base("apex")
            pg, _ = self.nav(
                run,
                "laptop",
                f"{base}/{ed}/jobs/?q={quote(kw)}",
                label="apex jobs search",
            )
            st = self.jobs_state(pg)
            run.check(
                "apex redirects to the www host",
                urlsplit(pg.url).hostname == cfg.www_host,
                f"landed on {urlsplit(pg.url).hostname}",
                pg.url,
            )
            run.check(
                "apex keeps q through the redirect",
                parse_qs(urlsplit(pg.url).query).get("q") == [kw],
                "q kept" if "q=" in pg.url else "q lost",
                pg.url,
            )
            run.check(
                f"apex search '{kw}' count equals recompute",
                st["n"] == kw_n,
                f"page {st['n']} vs recompute {kw_n}",
                pg.url,
            )
            self.shot(run, "laptop")
        with run.sub("apex-phone"):
            base = cfg.base("apex")
            pg = self.search_hero(run, "phone", base, kw)
            st = self.jobs_state(pg)
            run.check(
                "apex hero search ends on the www host",
                urlsplit(pg.url).hostname == cfg.www_host,
                f"landed on {urlsplit(pg.url).hostname}",
                pg.url,
            )
            run.check(
                f"apex hero search '{kw}' count equals recompute",
                st["n"] == kw_n,
                f"page {st['n']} vs recompute {kw_n}",
                pg.url,
            )
            self.shot(run, "phone")

    def _job_page_checks(
        self, run: CaseRun, pg, device: str, externals: list, mailto: list
    ):
        jp = pg.evaluate(JOB_PAGE_JS)
        run.check("job page has a heading", jp["h1"], "h1 present", pg.url)
        ext = [h for h in jp["apply"] if h.lower().startswith(("http://", "https://"))]
        mails = [h for h in jp["apply"] if h.lower().startswith("mailto:")]
        if jp["form"]:
            if not all(jp["vis"].values()):
                cta = pg.locator("a[data-apply][href='#apply-form']:visible")
                if cta.count():
                    cta.first.click()  # in-page anchor to the form; sends nothing
                    pg.wait_for_timeout(500)
                    jp = pg.evaluate(JOB_PAGE_JS)
            run.check(
                "apply form posts to /api/apply",
                (jp["action"] or "").rstrip("/").endswith("/api/apply")
                and jp["method"] == "post",
                f"action ends /api/apply: {(jp['action'] or '').rstrip('/').endswith('/api/apply')}, method {jp['method']}",
                pg.url,
            )
            run.check(
                "name, email, CV and consent are required",
                all(jp["req"].values()),
                ", ".join(
                    f"{k}={'req' if v else 'optional'}" for k, v in jp["req"].items()
                ),
                pg.url,
            )
            acc = (jp["accept"] or "").lower()
            run.check(
                "CV accepts .pdf .doc .docx",
                all(x in acc for x in (".pdf", ".doc", ".docx")),
                f"accept {acc or 'none'}",
                pg.url,
            )
            run.check(
                "form fields visible",
                all(jp["vis"].values()),
                ", ".join(
                    f"{k}={'shown' if v else 'hidden'}" for k, v in jp["vis"].items()
                ),
                pg.url,
            )
            run.check(
                "form carries the job id and the honeypot",
                jp["jobId"] and jp["honeypot"],
                f"job_id set {jp['jobId']}, honeypot {jp['honeypot']}",
                pg.url,
            )
        elif ext:
            run.check("external apply link present", True, "link-apply job", pg.url)
        elif mails:
            run.check(
                "email apply link present",
                True,
                "mailto apply (address withheld)",
                pg.url,
            )
        else:
            run.check(
                "job offers an apply route",
                False,
                "no #apply-form and no apply link",
                pg.url,
            )
        if device == "phone":
            run.check(
                "no horizontal overflow on phone",
                jp["sw"] <= PHONE_WIDTH,
                f"scrollWidth {jp['sw']} vs {PHONE_WIDTH}",
                pg.url,
            )
        for h in ext:
            if h not in externals:
                externals.append(h)
        mailto.extend(mails)

    def c_J3_SEARCH_002(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        sample = d.sample(self.args.sample_jobs)
        externals: list[str] = []
        mailto: list[str] = []
        if not sample:
            run.error("no live job to open")
            return
        plan = [
            ("www-laptop", "www", "laptop", sample),
            ("www-phone", "www", "phone", sample[:3]),
            ("apex-laptop", "apex", "laptop", sample[:1]),
            ("apex-phone", "apex", "phone", sample[1:2] or sample[:1]),
        ]
        for name, host, device, jobs in plan:
            with run.sub(name):
                base = cfg.base(host)
                for j in jobs:
                    pg, status = self.nav(
                        run, device, base + d.job_path(j), label=f"job {j['id']}"
                    )
                    if host == "apex":
                        run.check(
                            "apex job page ends on the www host",
                            urlsplit(pg.url).hostname == cfg.www_host,
                            f"landed on {urlsplit(pg.url).hostname}",
                            pg.url,
                        )
                    if status == 200:
                        self._job_page_checks(run, pg, device, externals, mailto)
                self.shot(run, device)
        with run.sub("external-apply", dim=False):
            if not externals:
                run.note(
                    f"no link-apply job in the {len(sample)}-job sample; {len(mailto)} mailto apply links seen"
                )
                raise SkipSub("no external apply link in the sample")
            for h in externals[:3]:
                host = urlsplit(h).hostname or "?"
                try:
                    r = self.http.get(
                        h, follow=True, timeout=20, headers={"Accept": "text/html"}
                    )
                    ok = r.status_code < 400 or r.status_code in EXTERNAL_OK
                    run.check(
                        f"external apply target {host} answers",
                        ok and r.status_code not in (404, 410) and r.status_code < 500,
                        f"HTTP {r.status_code} after {len(r.history)} redirects",
                        f"https://{host}/",
                    )
                except self.http.requests.exceptions.RequestException as e:
                    run.check(
                        f"external apply target {host} answers",
                        False,
                        f"no answer: {short(e, 120)}",
                        f"https://{host}/",
                    )

    def c_J3_SEARCH_003(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        ed = cfg.ed
        with run.sub("www-laptop"):
            for label, q in (
                ("no-match", NO_MATCH_Q),
                ("injection", INJECTION_Q),
                ("sql-like", SQL_Q),
            ):
                pg, _ = self.nav(
                    run,
                    "laptop",
                    f"{cfg.www}/{ed}/jobs/?q={quote(q, safe='')}",
                    label=f"{label} search",
                )
                st = self.jobs_state(pg)
                exp = len(recompute(d.live, q=q))
                run.check(
                    f"{label} search count equals recompute",
                    st["n"] == exp,
                    f"page {st['n']} vs recompute {exp}",
                    pg.url,
                )
                if label != "sql-like":
                    run.check(
                        f"{label} search shows 0 results",
                        st["n"] == 0,
                        f"page {st['n']}",
                        pg.url,
                    )
                if label == "injection":
                    inj = pg.evaluate(INJ_JS)
                    run.check(
                        "injected script did not run",
                        inj["gjx"] == "undefined",
                        f"typeof window.__gjx = {inj['gjx']}",
                        pg.url,
                    )
                    run.check(
                        "no injected element or script in the DOM",
                        inj["img"] == 0 and inj["scr"] == 0,
                        f"img[src=x] {inj['img']}, scripts with payload {inj['scr']}",
                        pg.url,
                    )
            self.shot(run, "laptop")
        with run.sub("api", dim=False):
            url = f"{cfg.api}/api/jobs?{urlencode({'view': 'board', 'site': cfg.site, 'limit': '5', 'q': INJECTION_Q})}"
            r = self.http.get(url)
            run.check(
                "API answers the injection query below 500",
                r.status_code < 500,
                f"HTTP {r.status_code}",
                url,
            )
            try:
                r.json()
                okj = True
            except ValueError:
                okj = False
            run.check(
                "API answer is valid JSON",
                okj,
                f"content-type {r.headers.get('Content-Type', '')[:40]}",
                url,
            )
        with run.sub("closed-job", dim=False):
            seed_p = SEED_DIR / f"{cfg.site}.json"
            seed = (
                json.loads(seed_p.read_text(encoding="utf-8")).get("jobs", [])
                if seed_p.exists()
                else []
            )
            # The Worker edge-caches job pages (200/404/410, s-maxage <= 300 s), so a job closed minutes ago can
            # still be served its live copy; a per-run query keeps an edge copy out (as smoke's board_job_page does).
            bust = f"?mx={self.meta.get('run_id') or int(time.time())}"
            tried, found, seen = 0, None, {}

            def probe(slug):
                nonlocal tried, found
                tried += 1
                url = f"{cfg.www}/{ed}/jobs/{slug}/{bust}"
                sc = self.http.get(url).status_code
                seen[sc] = seen.get(sc, 0) + 1
                if sc == 410:
                    found = url

            for j in seed:
                jid = str(j.get("id") or "")
                if not jid or jid in d.ids:
                    continue
                probe(jid)
                if found or tried >= 5:
                    break
            if not found:
                # Every seed job can be live on staging; then take closed ids from the read-only admin list (the
                # staging service token may read it; newest first) and open each job's public page. Bounded: at
                # most CLOSED_PAGES pages of 50 rows and CLOSED_PROBES page probes; only GETs.
                n_rows, n_slugs, codes, probed = 0, 0, [], []
                for off in range(0, 50 * CLOSED_PAGES, 50):
                    ar = self.http.get(f"{cfg.www}/api/admin/jobs?limit=50&offset={off}&status=closed")
                    codes.append(ar.status_code)
                    try:
                        body = (ar.json() or {}) if ar.status_code == 200 else {}
                    except ValueError:
                        body = {}
                    rows = body.get("jobs") or []
                    slugs = closed_slugs(rows, cfg.site)
                    n_rows, n_slugs = n_rows + len(rows), n_slugs + len(slugs)
                    for slug in slugs:
                        if len(probed) >= CLOSED_PROBES:
                            break
                        probed.append(slug)
                        probe(slug)
                        if found:
                            break
                    if found or len(probed) >= CLOSED_PROBES or body.get("next_offset") is None:
                        break
                if not found:
                    run.error(
                        f"no closed job id answered 410 among {tried} ids tried "
                        f"(seed, then admin list status=closed: HTTP {codes}, {n_rows} rows, "
                        f"{n_slugs} with a public page; page statuses {dict(sorted(seen.items()))}; "
                        f"admin slugs probed {probed})"
                    )
            if found:
                pg, status = self.nav(
                    run, "laptop", found, expect=410, label="closed job"
                )
                has_form = pg.evaluate("() => !!document.querySelector('#apply-form')")
                run.check(
                    "closed job shows no apply form",
                    not has_form,
                    f"#apply-form present: {has_form}",
                    found,
                )
                self.shot(run, "laptop")

    def c_J3_SEARCH_004(self, run: CaseRun, cfg: SiteCfg):
        for host in ("www", "apex"):
            with run.sub(host):
                base = cfg.base(host)
                pg, _ = self.nav(run, "laptop", f"{base}/{cfg.ed}/", label="home")
                if host == "apex":
                    run.check(
                        "apex home ends on the www host",
                        urlsplit(pg.url).hostname == cfg.www_host,
                        f"landed on {urlsplit(pg.url).hostname}",
                        pg.url,
                    )
                reqs = [u for m, u in self.br.log("laptop") if "/api/stats" in u]
                run.check(
                    "home requests /api/stats",
                    bool(reqs),
                    f"{len(reqs)} /api/stats requests",
                    pg.url,
                )
                s1 = SiteData.fetch_stats(
                    self.data(cfg)
                )  # fresh figures, next to the page
                s0 = self.data(cfg).stats
                vals = pg.evaluate(HOME_LIVE_JS)
                sal = [s1.get("salary") or {}, s0.get("salary") or {}]
                for key, txt in vals["live"]:
                    if key in sal[0]:
                        want = {js_str(s[key]) for s in sal if key in s}
                        run.check(
                            f"[data-live={key}] equals /api/stats",
                            txt in want,
                            f"page '{txt}' vs api {sorted(want)}",
                            pg.url,
                        )
                secn = {}
                for s in (s0, s1):
                    for x in s.get("sectors") or []:
                        secn.setdefault(x.get("name"), set()).add(int(x.get("n") or 0))
                for name, ntxt in vals["sec"]:
                    v = parse_figure(ntxt)
                    run.check(
                        f"sector tile '{name}' equals /api/stats n",
                        name in secn and v is not None and int(v) in secn[name],
                        f"page {ntxt or 'empty'} vs api {sorted(secn.get(name, [])) or 'missing'}",
                        pg.url,
                    )
                for key, txt in vals["stat"]:
                    wants = []
                    for s in (s1, s0):
                        cur = s
                        for part in key.split("."):
                            cur = cur.get(part) if isinstance(cur, dict) else None
                        if cur is not None:
                            wants.append(parse_figure(cur))
                    if not wants:
                        run.note(f"[data-stat={key}] has no /api/stats field")
                        continue
                    pv = parse_figure(txt)
                    ok = pv is not None and any(
                        w is not None and abs(pv - w) <= max(1.0, 0.01 * abs(w))
                        for w in wants
                    )
                    run.check(
                        f"[data-stat={key}] matches /api/stats",
                        ok,
                        f"page '{txt}' vs api {[w for w in wants]}",
                        pg.url,
                    )
                self.shot(run, "laptop")

    # ---- J6 ---------------------------------------------------------------
    def c_J6_PERF_001(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        job = d.sample(1)
        pages = [("home", f"/{cfg.ed}/"), ("jobs", f"/{cfg.ed}/jobs/")] + (
            [("job", d.job_path(job[0]))] if job else []
        )
        for device in ("laptop", "phone"):
            with run.sub(f"www-{device}"):
                self.br.reset(device)  # cold context: no cache from earlier cases
                budget = (
                    BUDGET["load_laptop_ms"]
                    if device == "laptop"
                    else BUDGET["load_phone_ms"]
                )
                for label, path in pages:
                    pg, _ = self.nav(run, device, cfg.www + path, label=f"{label} page")
                    t = pg.evaluate(NAV_JS) or {}
                    run.check(
                        f"{label} load <= {budget} ms ({device})",
                        0 < (t.get("load") or 0) <= budget,
                        f"loadEventEnd {t.get('load')} ms",
                        pg.url,
                    )
                    run.check(
                        f"{label} TTFB <= {BUDGET['ttfb_ms']} ms ({device})",
                        0 < (t.get("ttfb") or 0) <= BUDGET["ttfb_ms"],
                        f"responseStart {t.get('ttfb')} ms",
                        pg.url,
                    )
                self.shot(run, device)
        with run.sub("api", dim=False):
            for path in (
                f"/api/stats?site={cfg.site}",
                f"/api/jobs?view=board&site={cfg.site}",
                f"/api/config?site={cfg.site}",
            ):
                ms, codes = [], []
                for _ in range(3):
                    r = self.http.get(cfg.api + path)
                    ms.append(r.ms)
                    codes.append(r.status_code)
                run.check(
                    f"{path.split('?')[0]} answers 200 x3",
                    all(c == 200 for c in codes),
                    f"HTTP {codes}",
                    cfg.api + path,
                )
                run.check(
                    f"{path.split('?')[0]} max <= {BUDGET['api_ms']} ms",
                    max(ms) <= BUDGET["api_ms"],
                    f"ms {ms}",
                    cfg.api + path,
                )
            run.note(
                "timed from the runner (cloud container behind an egress proxy); budgets: matrix J6-PERF-001, PERF_TEST_2026-11-22"
            )

    def _headers(self, run: CaseRun, r, label: str, url: str, html_page: bool):
        h = r.headers
        run.check(
            f"{label} HSTS >= 1 year with includeSubDomains",
            hsts_ok(h.get("Strict-Transport-Security")),
            f"HSTS '{h.get('Strict-Transport-Security') or 'missing'}'",
            url,
        )
        run.check(
            f"{label} X-Content-Type-Options nosniff",
            (h.get("X-Content-Type-Options") or "").lower() == "nosniff",
            f"'{h.get('X-Content-Type-Options') or 'missing'}'",
            url,
        )
        run.check(
            f"{label} Referrer-Policy set",
            bool(h.get("Referrer-Policy")),
            f"'{h.get('Referrer-Policy') or 'missing'}'",
            url,
        )
        run.check(
            f"{label} Permissions-Policy set",
            bool(h.get("Permissions-Policy")),
            "present" if h.get("Permissions-Policy") else "missing",
            url,
        )
        if html_page:
            csp = h.get("Content-Security-Policy") or ""
            run.check(
                f"{label} CSP with frame-ancestors",
                "frame-ancestors" in csp,
                (
                    "frame-ancestors present"
                    if "frame-ancestors" in csp
                    else ("CSP without frame-ancestors" if csp else "no CSP")
                ),
                url,
            )
            xfo = (h.get("X-Frame-Options") or "").upper()
            run.check(
                f"{label} X-Frame-Options DENY/SAMEORIGIN",
                xfo in ("DENY", "SAMEORIGIN"),
                f"'{xfo or 'missing'}'",
                url,
            )

    def c_J6_SEC_001(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        job = d.sample(1)
        paths = [
            f"/{cfg.ed}/",
            f"/{cfg.ed}/jobs/",
            f"/{cfg.ed}/account/",
            f"/api/stats?site={cfg.site}",
        ]
        if job:
            paths.insert(2, d.job_path(job[0]))
        with run.sub("www"):
            for p in paths:
                url = cfg.www + p
                r = self.http.get(url)
                run.check(
                    f"{p.split('?')[0]} answers 200",
                    r.status_code == 200,
                    f"HTTP {r.status_code}",
                    url,
                )
                self._headers(
                    run,
                    r,
                    p.split("?")[0],
                    url,
                    "text/html" in (r.headers.get("Content-Type") or ""),
                )
        with run.sub("apex"):
            base = cfg.base("apex")
            for p in paths:
                url = base + p
                r = self.http.get(url)
                loc = urljoin(url, r.headers.get("Location") or "")
                run.check(
                    f"apex {p.split('?')[0]} redirects 301/308 to www",
                    r.status_code in (301, 308)
                    and urlsplit(loc).hostname == cfg.www_host,
                    f"HTTP {r.status_code} -> {urlsplit(loc).hostname}",
                    url,
                )
                self._headers(run, r, f"apex redirect {p.split('?')[0]}", url, False)

    def c_J6_SEC_002(self, run: CaseRun, cfg: SiteCfg):
        for host in ("www", "apex"):
            with run.sub(host):
                base = cfg.base(host)
                hn = urlsplit(base).hostname
                for p in ("/", f"/{cfg.ed}/jobs/", f"/{cfg.ed}/account/"):
                    url = f"http://{hn}{p}"
                    try:
                        r = self.http.get(url)
                    except self.http.requests.exceptions.RequestException as e:
                        run.check(
                            f"http://{p} redirects to https",
                            False,
                            f"no answer: {short(e, 120)}",
                            url,
                        )
                        continue
                    loc = urljoin(url, r.headers.get("Location") or "")
                    lp = urlsplit(loc)
                    run.check(
                        f"http {host} {p} answers 301/308 to https",
                        r.status_code in (301, 308)
                        and lp.scheme == "https"
                        and lp.path == p,
                        f"HTTP {r.status_code} -> {lp.scheme or '-'}://{lp.hostname or '-'}{lp.path}",
                        url,
                    )
                for p in CV_ROUTES:
                    self.refused(
                        run, self.http.trace(base + p, cfg.hosts, anon=True), f"{host} GET {p}"
                    )

    def c_J3_SEARCH_005(self, run: CaseRun, cfg: SiteCfg):
        """The public job list (GET /api/jobs, routes/public.js listJobs -> toJobsJson) carries the legacy `region`
        and the list `regions` on every job (request 4, multi-region). One anonymous GET per board. A list with no
        job proves nothing about the shape: BLOCKED, never PASS."""
        with run.sub("api"):
            url = f"{cfg.api}/api/jobs?limit={JOBS_SHAPE_LIMIT}"
            r = self.http.get(url, anon=True)
            if not run.check("job list answers 200", r.status_code == 200, f"HTTP {r.status_code}", url):
                return
            try:
                jobs = r.json().get("jobs")
            except (ValueError, AttributeError):
                jobs = None
            if not run.check("answer is JSON with a jobs list", isinstance(jobs, list), type(jobs).__name__, url):
                return
            if not jobs:
                run.error(f"{url} lists no job: the shape of a listed job cannot be checked, so the case cannot pass")
                return
            bad = [(j.get("id") if isinstance(j, dict) else None, why) for j in jobs if (why := job_regions_defect(j))]
            run.check(
                "every listed job has all 12 fields, region as text and regions as a list of distinct names",
                not bad,
                f"{len(bad)} of {len(jobs)} job(s) wrong; first: {bad[0][0]}: {bad[0][1]}" if bad else f"{len(jobs)} job(s)",
                url,
            )
            run.note(f"{len(jobs)} job(s) checked; {sum(1 for j in jobs if len(j['regions']) > 1) if not bad else '?'} multi-region")

    def c_J6_SEC_003(self, run: CaseRun, cfg: SiteCfg):
        """A 304 Not Modified from the Worker must not carry the lock-down CSP (default-src 'none'): a browser applies
        the headers of a 304 to the page it already holds, so that policy blanks a revalidated board page
        (security_headers.js withSecurityHeaders returns a 304 untouched). Anonymous GETs only. The case passes only
        on a real 304: no validator, no 304 or a page the Worker did not render is BLOCKED, never a PASS."""
        with run.sub("www"):
            url = f"{cfg.www}/{cfg.ed}/employers/"
            first, cond, tries = None, {}, 0
            for tries in range(1, COND_PRIME_TRIES + 1):  # the first GET fills the edge cache; a HIT carries the validator
                first = self.http.get(url, anon=True)
                if first.status_code != 200:
                    break
                cond = conditional_headers(first.headers)
                if cond:
                    break
            if not run.check("board page answers 200", first.status_code == 200, f"HTTP {first.status_code}", url):
                return
            if (first.headers.get("x-gj-render") or "").strip().lower() != "worker":
                run.error(
                    f"{url} is not marked x-gj-render: worker (got {first.headers.get('x-gj-render')!r}): the 304 would "
                    "not come from the Worker's security-header wrapper, so the changed code is not exercised"
                )
                return
            if not cond:
                run.error(
                    f"no Last-Modified or ETag on {url} after {tries} GETs: no conditional request can be made, "
                    "so no 304 was observed and the case cannot pass"
                )
                return
            r = None
            for _ in range(COND_TRIES):
                r = self.http.get(url, headers=cond, anon=True)
                if r.status_code == 304:
                    break
            if r.status_code != 304:
                run.error(
                    f"conditional GET ({', '.join(sorted(cond))}) answered HTTP {r.status_code} {COND_TRIES} times, "
                    "never 304: the 304 path was not exercised and the case cannot pass"
                )
                return
            csp = r.headers.get("Content-Security-Policy") or ""
            run.check(
                "304 carries no lock-down CSP (default-src 'none')",
                not LOCKDOWN_CSP_RE.search(csp),
                f"HTTP 304, content-security-policy={short(csp, 90)!r}",
                url,
            )

    def c_J6_UX_001(self, run: CaseRun, cfg: SiteCfg):
        for host in ("www", "apex"):
            for device in ("laptop", "phone"):
                with run.sub(f"{host}-{device}"):
                    base = cfg.base(host)
                    pg, _ = self.nav(
                        run, device, f"{base}/{cfg.ed}/account/", label="account page"
                    )
                    btns = pg.evaluate(BUTTONS_JS)
                    run.check(
                        "account button reads exactly 'Email me a sign-in link'",
                        "Email me a sign-in link" in btns,
                        f"visible buttons: {btns[:6]}",
                        pg.url,
                    )
                    if device == "phone":
                        pages = [f"/{cfg.ed}/account/"] + (
                            [f"/{cfg.ed}/", f"/{cfg.ed}/jobs/"] if host == "www" else []
                        )
                        for i, p in enumerate(pages):
                            if i:
                                pg, _ = self.nav(
                                    run, device, base + p, label=f"{p} (phone)"
                                )
                            o = pg.evaluate(OVERFLOW_JS)
                            run.check(
                                f"{p} no wider than {PHONE_WIDTH} px",
                                o["sw"] <= PHONE_WIDTH,
                                f"scrollWidth {o['sw']}",
                                pg.url,
                            )
                    if host == "www" and device == "laptop":
                        pg, _ = self.nav(
                            run, "laptop-anon", f"{cfg.www}/admin/", expect=None
                        )
                        run.check(
                            "/admin/ lands on the Access login page",
                            is_access_host(urlsplit(pg.url).hostname),
                            f"landed on {urlsplit(pg.url).hostname}",
                            pg.url,
                        )
                        texts = pg.evaluate(BUTTONS_JS)
                        body = pg.evaluate(
                            "() => document.body ? document.body.innerText : ''"
                        )
                        run.check(
                            "Access page offers 'Send login code'",
                            "Send login code" in body,
                            f"visible buttons: {texts[:6]}",
                            pg.url,
                        )
                    self.shot(run, device)

    def c_J6_UX_002(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        job = d.sample(1)
        pages = [
            f"/{cfg.ed}/",
            f"/{cfg.ed}/sectors/",
            f"/{cfg.ed}/employers/",
            f"/{cfg.ed}/account/",
        ]
        if job:
            pages.append(d.job_path(job[0]))
        pages.append(f"/{cfg.ed}/jobs/")
        with run.sub("phone"):
            pg = None
            for p in pages:
                pg, _ = self.nav(run, "phone", cfg.www + p, label=p)
                o = pg.evaluate(OVERFLOW_JS)
                run.check(
                    f"{p} no wider than {PHONE_WIDTH} px",
                    o["sw"] <= PHONE_WIDTH,
                    f"scrollWidth {o['sw']}",
                    pg.url,
                )
            opts = pg.eval_on_selector_all(
                "#f-close option",
                "els => els.map(e => [e.value, e.textContent.trim()])",
            )
            close_opt = next((o for o in opts if o[0] == "open"), None)
            if not close_opt:
                run.check(
                    "'Hide closed roles' absent or meaningful",
                    True,
                    "option absent",
                    pg.url,
                )
            else:
                base_n = self.jobs_state(pg)["n"]
                pg.locator("[data-sheet-open]:visible").first.click()
                pg.wait_for_timeout(500)
                pg.select_option("#f-close", "open")
                pg.wait_for_timeout(600)
                self.close_sheet(pg)
                n2 = self.jobs_state(pg)["n"]
                run.check(
                    "'Hide closed roles' changes the count",
                    n2 != base_n,
                    f"option '{close_opt[1]}' present; count {base_n} -> {n2}",
                    pg.url,
                )
            self.shot(run, "phone")

    def c_J6_SMOKE_001(self, run: CaseRun, cfg: SiteCfg):
        d = self.data(cfg)
        ed = cfg.ed
        job = d.sample(1)
        routes = [
            "/",
            f"/{ed}/",
            f"/{ed}/jobs/",
            f"/{ed}/sectors/",
            f"/{ed}/employers/",
            f"/{ed}/account/",
        ]
        if job:
            routes.append(d.job_path(job[0]))
        with run.sub("www"):
            for p in routes:
                t = self.http.trace(cfg.www + p, {cfg.www_host})
                run.check(
                    f"www {p} ends 200",
                    t["status"] == 200 and not t["foreign"],
                    f"chain {chain(t)}",
                    cfg.www + p,
                )
            run.check(
                "/api/stats live_jobs equals /api/jobs total",
                d.stats.get("live_jobs") == d.total,
                f"stats {d.stats.get('live_jobs')} vs jobs total {d.total}",
                f"{cfg.api}/api/stats?site={cfg.site}",
            )
            run.check(
                "/api/jobs pagination returns every job once",
                len(d.jobs) == d.total,
                f"{len(d.jobs)} unique over {d.pages} pages vs total {d.total}",
                f"{cfg.api}/api/jobs?view=board&site={cfg.site}",
            )
            t = self.http.trace(cfg.www + "/admin/", {cfg.www_host}, anon=True)
            run.check(
                "/admin/ hands over to the Access gate",
                is_access_host(t["foreign"]) and refusal_ok(t),
                f"chain {chain(t)}",
                cfg.www + "/admin/",
            )
            if is_access_host(t["foreign"]):
                r = self.http.get(t["final"], follow=True, anon=True)
                run.check(
                    "Access login page answers 200",
                    r.status_code == 200,
                    f"HTTP {r.status_code}",
                    t["final"],
                )
            r = self.http.get(cfg.www + "/robots.txt")
            run.check(
                "robots.txt answers 200 with a Sitemap line",
                r.status_code == 200 and re.search(r"(?im)^sitemap:\s*\S+", r.text),
                f"HTTP {r.status_code}, sitemap line {'present' if re.search(r'(?im)^sitemap:', r.text or '') else 'missing'}",
                cfg.www + "/robots.txt",
            )
            for p, tag in (
                ("/sitemap.xml", "loc"),
                ("/sitemap-jobs.xml", "loc"),
                ("/jobboard/xmlfeeds/jobfeed.asp?type=RSS", "item"),
            ):
                url = cfg.www + p
                r = self.http.get(url)
                n, err = 0, ""
                try:
                    root = ET.fromstring(r.content)
                    n = sum(
                        1
                        for e in root.iter()
                        if e.tag.split("}")[-1]
                        in (tag, "entry" if tag == "item" else tag)
                    )
                except ET.ParseError as e:
                    err = f", XML error {short(e, 80)}"
                run.check(
                    f"{p.split('?')[0]} is well-formed with >= 1 {tag}",
                    r.status_code == 200 and n >= 1 and not err,
                    f"HTTP {r.status_code}, {n} {tag}{err}",
                    url,
                )
                if p == "/sitemap-jobs.xml":
                    run.note(
                        f"sitemap-jobs.xml lists {n} entries; /api/jobs live {len(d.live)}"
                    )
            r = self.http.get(f"{cfg.www}/{ed}/")
            hrefs = re.findall(r'href="([^"#]+)"', r.text or "")
            seen, links = set(routes), []
            for h in hrefs:
                u = urljoin(f"{cfg.www}/{ed}/", html.unescape(h))
                sp = urlsplit(u)
                if sp.scheme not in ("http", "https") or sp.hostname not in cfg.hosts:
                    continue
                if (
                    sp.path.startswith(("/api/", "/admin", "/cdn-cgi/"))
                    or sp.path in seen
                ):
                    continue
                seen.add(sp.path)
                links.append(urlunsplit((sp.scheme, sp.netloc, sp.path, sp.query, "")))
                if len(links) >= 15:
                    break
            for u in links:
                t = self.http.trace(u, cfg.hosts)
                run.check(
                    f"home link {urlsplit(u).path} answers < 400",
                    t["status"] is not None and t["status"] < 400 and not t["error"],
                    f"chain {chain(t)}",
                    u,
                )
        with run.sub("apex"):
            base = cfg.base("apex")
            for p in routes:
                t = self.http.trace(base + p, cfg.hosts)
                first = t["hops"][0] if t["hops"] else {}
                loc = urlsplit(first.get("location") or "")
                run.check(
                    f"apex {p} redirects to www, same path",
                    first.get("status") in (301, 308)
                    and loc.hostname == cfg.www_host
                    and loc.path == urlsplit(base + p).path,
                    f"chain {chain(t)}",
                    base + p,
                )
                run.check(
                    f"apex {p} ends 200",
                    t["status"] == 200,
                    f"chain {chain(t)}",
                    base + p,
                )
        legacy = [
            x
            for x in self.forward.get("domains", [])
            if urlsplit(x.get("target", "")).hostname == cfg.www_host
        ]
        # H30: a sector board that lists nothing while its jobs are live, or a page that shows an old count
        with run.sub("counts", dim=False):
            if self.args.env != "live":  # the staging boards are behind a sign-in this reader does not have
                raise SkipSub("the counts are compared on the public boards only")
            sys.path.insert(0, str(Path(__file__).resolve().parent / "ops"))
            import board_counts

            try:
                rows = board_counts.check(cfg.site, cfg.www)
            except RuntimeError as e:
                rows = [("the live job counts can be read", False, str(e), cfg.www)]
            for row in rows:
                run.check(*row)
        with run.sub("legacy-domains", dim=False):
            if self.args.env != "live":
                raise SkipSub("legacy domains forward to production only")
            if not legacy:
                raise SkipSub(f"no legacy domain forwards to {cfg.www_host}")
            for x in legacy:
                target = x["target"]
                for h in x.get("hosts") or [x["domain"]]:
                    t = self.http.trace(f"https://{h}/", {h, cfg.www_host})
                    ok = (
                        t["status"] == 200
                        and unquote(t["final"]) == unquote(target)
                        and not t["error"]
                    )
                    run.check(
                        f"{h} ends at the map target with 200 and a valid certificate",
                        ok,
                        f"chain {chain(t)}; target match {unquote(t['final']) == unquote(target)}",
                        f"https://{h}/",
                    )
            for x in legacy:
                target = x["target"]
                sec = parse_qs(urlsplit(target).query).get("sector", [""])[0]
                pg, _ = self.nav(run, "laptop", target, label=f"{x['domain']} target")
                st = self.jobs_state(pg)
                exp = len(recompute(d.live, sector=sec))
                tag = " (GRE-6)" if x["domain"].startswith("conservation") else ""
                run.check(
                    f"{x['domain']} target keeps its sector filter{tag}",
                    st["sector"] == sec,
                    f"select value matches: {st['sector'] == sec}",
                    target,
                )
                run.check(
                    f"{x['domain']} target lists >= 1 role{tag}",
                    (st["n"] or 0) >= 1,
                    f"{st['n']} roles",
                    target,
                )
                run.check(
                    f"{x['domain']} target count equals recompute{tag}",
                    st["n"] == exp,
                    f"page {st['n']} vs recompute {exp}",
                    target,
                )
            self.shot(run, "laptop")


# --------------------------------------------------------------------------- report

COLORS = {
    "PASS": ("#e3f4e8", "#1b6b34"),
    "FAIL": ("#fde7e6", "#a3221b"),
    "BLOCKED": ("#fff3d6", "#7a5200"),
    "NOT_AUTOMATED": ("#eeeeee", "#555555"),
}


def summarize(rows: list[dict], cases: list[dict], sites: list[str]) -> dict:
    def tally(rs):
        t = {s: 0 for s in STATUSES}
        for r in rs:
            t[r["status"]] += 1
        t["enumerated"] = len(rs)
        t["executed"] = t["PASS"] + t["FAIL"]
        return t

    by_j, by_s, by_n = {}, {}, {}
    for r in rows:
        by_j.setdefault(r["journey"], []).append(r)
        by_s.setdefault(r["site"], []).append(r)
        by_n.setdefault(r["needs"], []).append(r)
    total_exec = sum(int(c.get("executions") or 0) for c in cases)
    return {
        "cases": len(cases),
        "rows": len(rows),
        "total": tally(rows),
        "by_journey": {k: tally(v) for k, v in sorted(by_j.items())},
        "by_site": {k: tally(v) for k, v in sorted(by_s.items())},
        "cases_by_needs": {n: sum(1 for c in cases if c["needs"] == n) for n in NEEDS},
        "rows_by_needs": {k: tally(v) for k, v in sorted(by_n.items())},
        "matrix_executions": total_exec,
        "matrix_executions_covered": sum(
            r.get("executions_covered") or 0 for r in rows
        ),
    }


def build_html(doc: dict, cases: list[dict]) -> str:
    meta, summ, rows = doc["meta"], doc["summary"], doc["rows"]
    e = html.escape
    by = {(r["case_id"], r["site"]): r for r in rows}
    sites = meta["sites"]

    def cell(r):
        if not r:
            return (
                '<td class="st" style="background:#fafafa;color:#999">not selected</td>'
            )
        bg, fg = COLORS[r["status"]]
        return f'<td class="st" style="background:{bg};color:{fg}" title="{e(r["reason"])}">{e(r["status"])}</td>'

    def tally_rows(d: dict, label: str) -> str:
        out = [
            f"<tr><th>{e(label)}</th><th>executed / enumerated</th>"
            + "".join(f"<th>{s}</th>" for s in STATUSES)
            + "</tr>"
        ]
        for k, t in d.items():
            out.append(
                f"<tr><td>{e(k)}</td><td>{t['executed']} / {t['enumerated']}</td>"
                + "".join(
                    f'<td style="color:{COLORS[s][1]}">{t[s]}</td>' for s in STATUSES
                )
                + "</tr>"
            )
        return "<table class='tally'>" + "".join(out) + "</table>"

    body = []
    for c in cases:
        cs = c.get("sites") or []
        rs = (
            [by.get((c["id"], "-"))]
            if "-" in cs
            else [by.get((c["id"], s)) for s in ("ie", "uk")]
        )
        if all(r is None for r in rs):
            continue
        if "-" in cs:
            r = rs[0]
            bg, fg = COLORS[r["status"]]
            cells = f'<td class="st" colspan="2" style="background:{bg};color:{fg}" title="{e(r["reason"])}">{e(r["status"])} (site-independent)</td>'
        else:
            cells = "".join(cell(r) for r in rs)
        det = []
        for r in rs:
            if not r:
                continue
            ev = r["evidence"]
            fails = [a for a in ev.get("checks") or [] if not a.get("ok")]
            lines = "".join(
                f"<li>[{e(str(a.get('sub')))}] {e(str(a.get('name')))}: {e(str(a.get('detail')))}"
                + (f" <code>{e(a['url'])}</code>" if a.get("url") else "")
                + "</li>"
                for a in fails[:25]
            )
            errs = "".join(
                f"<li>[{e(str(x.get('sub')))}] {e(str(x.get('error')))}</li>"
                for x in ev.get("errors", [])[:10]
            )
            extra = ""
            if fails or errs:
                extra = f"<details><summary>{len(fails)} failed, {len(ev.get('errors', []))} errors</summary><ul>{lines}{errs}</ul></details>"
            shot = (
                f' <span class="shot">shot: {e(ev["screenshot"])}</span>'
                if ev.get("screenshot")
                else ""
            )
            det.append(
                f"<div><b>{e(r['site'].upper())}</b> {e(r['reason'])}{shot}{extra}</div>"
            )
        uc = e((c.get("use_case") or "")[:140])
        body.append(
            f"<tr><td class='id'>{e(c['id'])}</td><td>{e(c['journey'])}</td><td>{e(c['priority'])}</td>"
            f"<td>{e(c['needs'])}</td><td>{uc}</td>{cells}<td class='det'>{''.join(det)}</td></tr>"
        )
    tot = summ["total"]
    head = (
        f"<p class='big'>{tot['executed']} of {tot['enumerated']} case-site rows executed "
        f"(PASS {tot['PASS']}, FAIL {tot['FAIL']}, BLOCKED {tot['BLOCKED']}, NOT_AUTOMATED {tot['NOT_AUTOMATED']}); "
        f"{summ['cases']} cases; matrix executions covered {summ['matrix_executions_covered']} of {summ['matrix_executions']}.</p>"
        f"<p>Env <b>{e(meta['env'])}</b>, needs <b>{e(meta['needs'])}</b>, sites {e(', '.join(sites))}; "
        f"started {e(meta['started_at'])}, finished {e(meta['finished_at'])}. Read-only: the browser aborted "
        f"{meta['blocked_writes']} write requests and {meta['blocked_analytics']} analytics requests "
        f"(write-guard self-test fired: {e(json.dumps(meta['guard_selftest']))}); {meta['navigations']} navigations and "
        f"{meta['http_requests']} HTTP requests, at least {meta['gap_s']} s apart.</p>"
    )
    css = (
        "body{font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:24px;color:#1d1d1d}"
        "h1{font-size:20px;margin:0 0 8px}.big{font-size:16px;font-weight:600}"
        "table{border-collapse:collapse;margin:8px 0 18px}td,th{border:1px solid #ddd;padding:4px 7px;vertical-align:top;text-align:left}"
        "th{background:#f4f4f4}.tally td,.tally th{text-align:center}.st{font-weight:700;white-space:nowrap;text-align:center}"
        ".id{white-space:nowrap;font-family:ui-monospace,monospace}.det{font-size:12px;max-width:620px}.det div{margin-bottom:4px}"
        "code{font-size:11px;word-break:break-all}.shot{color:#777;font-size:11px}.wrap{display:flex;gap:24px;flex-wrap:wrap}"
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>GreenJobs test matrix: {e(meta['needs'])} on {e(meta['env'])}, {e(meta['date'])}</title><style>{css}</style></head><body>"
        f"<h1>GreenJobs test matrix: {e(meta['needs'])} run on {e(meta['env'])}, {e(meta['date'])}</h1>{head}"
        f"<div class='wrap'>{tally_rows(summ['by_journey'], 'Journey')}{tally_rows(summ['by_site'], 'Site')}"
        f"{tally_rows(summ['rows_by_needs'], 'Needs')}</div>"
        "<table><tr><th>Case</th><th>J</th><th>P</th><th>Needs</th><th>Use case</th><th>IE</th><th>UK</th><th>Result and evidence</th></tr>"
        + "".join(body)
        + "</table>"
        "<p>Executed = PASS or FAIL (an assertion ran). BLOCKED = could not complete, reason given. "
        "NOT_AUTOMATED = needs sign-in, an inbox, writes, staging or CI, reason given. Screenshots stay in .tmp/ (not committed).</p>"
        "</body></html>"
    )


# --------------------------------------------------------------------------- main


def resolve_out(args, date: str) -> Path:
    if args.out:
        p = Path(args.out)
        if p.suffix in (".json", ".html"):
            p = p.with_suffix("")
        return p if p.is_absolute() else (Path.cwd() / p)
    env = "" if args.env == "live" else f"_{args.env.replace('-', '_')}"
    return OUT_DIR / f"matrix_{args.needs}{env}_{date}"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Run the GreenJobs 97-case matrix (live_ro cases) and write JSON + HTML."
    )
    ap.add_argument("--env", choices=("live", "staging", "staging-gj"), default="live")
    ap.add_argument("--needs", choices=NEEDS, default="live_ro")
    ap.add_argument(
        "--session-final",
        action="store_true",
        help="this invocation is the last use of the opt-in session files: only then the staff sign-out case runs",
    )
    ap.add_argument(
        "--ids", default="", help="comma list of case ids (default: all 97)"
    )
    ap.add_argument("--sites", default="ie,uk")
    ap.add_argument(
        "--out",
        default="",
        help="output path without extension (.json/.html are added)",
    )
    ap.add_argument(
        "--plan", action="store_true", help="print counts offline; no network"
    )
    ap.add_argument(
        "--gap",
        type=float,
        default=MIN_GAP,
        help=f"seconds between navigations/requests (floor {MIN_GAP})",
    )
    ap.add_argument("--sample-jobs", type=int, default=6)
    ap.add_argument("--run-id", default="", help="release run id, recorded as meta.run_id (read by release_count_gate.py)")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    args.gap = max(MIN_GAP, args.gap)
    args.sample_jobs = max(2, min(20, args.sample_jobs))
    sites = [s.strip() for s in args.sites.split(",") if s.strip() in ("ie", "uk")]
    if not sites:
        print("error: --sites must name ie and/or uk", file=sys.stderr)
        return 2
    cases = load_cases()
    ids = {x.strip() for x in args.ids.split(",") if x.strip()}
    unknown = ids - {c["id"] for c in cases}
    if unknown:
        print(f"error: unknown case ids: {sorted(unknown)}", file=sys.stderr)
        return 2
    sel = [c for c in cases if not ids or c["id"] in ids]
    runnable = [
        c
        for c in sel
        if args.needs == "live_ro"
        and c["needs"] == "live_ro"
        and c.get("matrix_status") != "NOT-BUILT"
        and "-" not in c.get("sites", [])
    ]
    if args.plan:
        print(
            json.dumps(
                {
                    "cases": len(sel),
                    "runnable_live_ro": [c["id"] for c in runnable],
                    "by_needs": {
                        n: sum(1 for c in sel if c["needs"] == n) for n in NEEDS
                    },
                    "rows": sum(len(case_sites(c, sites)) for c in sel),
                },
                indent=1,
            )
        )
        return 0

    date = dt.date.today().isoformat()
    out = resolve_out(args, date)
    envs = json.loads(ENVS_PATH.read_text(encoding="utf-8"))
    cfgs = site_cfgs(args.env, envs, sites)
    meta = {
        "env": args.env,
        "needs": args.needs,
        "sites": sites,
        "date": date,
        "run_id": args.run_id or None,
        "cases_sha256": hashlib.sha256(CASES_PATH.read_bytes()).hexdigest(),
        "gap_s": args.gap,
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "finished_at": None,
        "ua": UA,
        "browser": None,
        "blocked_writes": 0,
        "blocked_analytics": 0,
        "guard_selftest": {},
        "navigations": 0,
        "http_requests": 0,
        "idle_timeouts": 0,
        "access_service_token": False,
        "hosts": {
            s: {"www": c.www, "apex": c.apex, "api": c.api} for s, c in cfgs.items()
        },
        "data": {},
        "source": "tests/greenjobs_matrix/cases.json (TEST_MATRIX.md @ b50f955f)",
        "budgets": BUDGET,
    }
    results: dict[tuple, dict] = {}
    if runnable:
        from playwright.sync_api import sync_playwright

        runner = Runner(args, cfgs, meta, SHOT_ROOT / date)
        with sync_playwright() as pw:
            runner.start(pw)
            try:
                for s in sites:
                    for c in runnable:
                        if s in case_sites(c, sites):
                            t0 = time.monotonic()
                            row = runner.run_case(c, s)
                            results[(c["id"], s)] = row
                            print(
                                f"{c['id']:<14} {s} {row['status']:<13} {round(time.monotonic() - t0)}s",
                                flush=True,
                            )
            finally:
                runner.br.close()
        meta["http_requests"] = runner.http.count
    if args.needs in ("live_signin", "ci", "live_write", "staging_write"):
        import matrix_signin  # sign-in / ci / live_write checks live in their own module

        for row in matrix_signin.run_cases(
            [c for c in sel if c["needs"] == args.needs], args.env, args.gap, out.parent,
            session_final=True if getattr(args, "session_final", False) else None,
        ):
            results[(row["case_id"], row["site"])] = row
    rows = []
    for c in sel:
        for s in case_sites(c, sites):
            got = results.get((c["id"], s))
            rows.append(
                normalize_row(got, c, s, args.env)
                if got is not None
                else static_row(
                    c, s, args.env, "NOT_AUTOMATED", not_automated_reason(c, args.needs)
                )
            )
    meta["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    doc = {"meta": meta, "summary": summarize(rows, sel, sites), "rows": rows}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(
        json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    try:
        html_doc = build_html(doc, sel)
    except Exception as exc:  # the JSON (the evidence the gate reads) is already written; the HTML is a view
        print(f"warning: HTML report failed: {short(exc, 300)}", file=sys.stderr)
        html_doc = (
            "<!doctype html><meta charset='utf-8'><title>matrix report failed</title>"
            f"<p>HTML report failed: {html.escape(short(exc, 300))}; see the JSON next to this file.</p>"
        )
    out.with_suffix(".html").write_text(html_doc, encoding="utf-8")
    t = doc["summary"]["total"]
    print(
        f"rows {t['enumerated']} executed {t['executed']} PASS {t['PASS']} FAIL {t['FAIL']} BLOCKED {t['BLOCKED']} "
        f"NOT_AUTOMATED {t['NOT_AUTOMATED']} -> {out.with_suffix('.json').relative_to(ROOT) if out.is_relative_to(ROOT) else out}"
    )
    return 1 if (t["FAIL"] or t["BLOCKED"]) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # the runner itself broke: fail loud with the reason
        print(f"matrix_run crashed: {short(exc, 400)}", file=sys.stderr)
        sys.exit(2)
