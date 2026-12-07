"""Strategies admin "Download Reports" -> GreenJobs-owned storage, in date windows, with a manifest (promise P16).

description: Signs into the Strategies admin of greenjobs.ie / greenjobs.co.uk, walks date windows (default 3
  months) per report type from the earliest date to today, downloads each CSV, checks its header row against
  build/import/REAL_HEADERS_2026-11-19.json (fail loud on a mismatch), counts rows and records a manifest entry
  (site, report, window, rows, sha256, bytes, downloaded_at). Idempotent: a window in the manifest whose stored
  file still hashes the same is skipped; partial downloads (.part) are discarded and retried. "Members profile
  data" only runs outside 09:00-17:00 UTC. Writes a reconciliation report (rows vs the admin's own totals, M1).
  Dry run by default (offline plan, no network); --live contacts Strategies. --discover saves only the HTML
  structure of the Download Reports page (forms, field names, options), never data.
inputs: env STRATEGIES_USER_IE / STRATEGIES_PASS_IE / STRATEGIES_USER_UK / STRATEGIES_PASS_UK (never printed or
  stored); optional emailed login code from env STRATEGIES_CODE_IE / _UK, --code-file PATH (polled) or a hidden
  stdin prompt; R2 upload env R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY and R2_ENDPOINT or
  CLOUDFLARE_ACCOUNT_ID. CLI: --r2 (required with --live: exports go straight to the Controller's R2, DPA 8.1),
  --out DIR (refused with --live; offline plan/--reconcile only inside this run's $GJ_RUN_DIR from `dpa_guard.py run`;
  --live --discover, which holds no member data, may use any dir outside a git checkout and .tmp), --live, --discover, --sites, --reports,
  --months, --since, --until, --pace, --config, --admin-totals FILE (typed from the admin UI), --accept-no-total
  (operator accepts UNMEASURED lines; recorded), --reconcile, --refresh REPORTS (re-pull those reports even if a
  window is in the manifest; keys get @<pull_id>), --pull-id ID (default: the interrupted pull's id, else today UTC),
  --delta-since YYYY-MM-DD (one window [since, until] per report, every report re-pulled: registrations, profiles,
  recruiters, jobs, applications, alerts; the importer upserts on stable ids).
  Panel 24 Nov: the undated Jobs By Email report is re-fetched on every pull (keyed by pull id); a window fully
  covered by a newer one is superseded; reconcile counts DISTINCT rows by the report's stable id (id_column, else
  the whole row) so overlapping windows never double count; a report with no admin total is UNMEASURED and fails
  (exit 4) unless a cross-check from the reports' own counts (Recruiters.NoJobs vs Jobs, Jobs.NoApplications vs
  Applications) measures it, or --accept-no-total is given.
outputs: CSVs + manifest.json + reconciliation.{json,md} under --out and/or R2 <prefix>/; discover_<site>.json
  under --out; checkpoint.json (+ ALERT_needs_login_code.txt) when a run stops for a new emailed code; stdout
  progress lines with counts only (no cell value, no secret; emails masked by dpa_guard.scrub). Live runs stage in
  one mkdtemp gj_run_ folder that is deleted on every exit path (one line to .tmp/gj_deletion_log.jsonl), and
  refuse (exit 2) before any network call unless .tmp/greenjobs_dpa_signed.json records the signed DPA.
  No other file is written.
cut-over (Dec 2026): --pin-capture (while DNS still points at Strategies) stores the SHA-256 of the leaf certificate
  presented by https://<board host> and by the site's origin_host under origin_pins in the config, then stops.
  --via-origin sends every board-host request to origin_host (SNI and CONNECT = origin_host, Host: <board host>) and
  accepts TLS only if the origin's leaf equals the pin (else exit 3, nothing sent); redirects/form actions naming the
  origin host are rewritten to the board host so the session stays on the origin route.
exit codes: 0 ok / no-op, 2 usage or refusal, 3 data contract failure (header mismatch, not a CSV, origin pin mismatch),
  4 incomplete (profiles deferred by the time window, admin total mismatch or UNMEASURED), 5 transport failure after
  retries, 6 a new emailed login code was needed mid-run and none arrived: checkpointed, re-run the same command
  (same pull id) to resume.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("Strategies export bot").
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
import getpass
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
import warnings

try:  # optional: cloud sessions have no .env and no secret ever lives in one for this script
    from dotenv import load_dotenv

    load_dotenv()
except (
    ImportError
):  # dotenv is a convenience; env vars set by the shell work without it
    pass

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import InsecureRequestWarning

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import dpa_guard  # noqa: E402  (DPA 8.2-8.4: run folder, deletion log, masking, signed marker)

EXIT_OK, EXIT_USAGE, EXIT_DATA, EXIT_INCOMPLETE, EXIT_TRANSPORT, EXIT_NEEDS_CODE = 0, 2, 3, 4, 5, 6
HERE = Path(__file__).resolve().parent


def _find_repo_root() -> Path:
    for p in [HERE, *HERE.parents]:
        if (p / ".git").exists():
            return p
    return HERE.parents[2]


REPO_ROOT = _find_repo_root()
DEFAULT_CONFIG = HERE / "strategies_export_config.json"
REAL_HEADERS = (
    REPO_ROOT
    / "deliverables"
    / "greenjobs_migration_2026-11-06"
    / "build"
    / "import"
    / "REAL_HEADERS_2026-11-19.json"
)
R2_MODULE = (
    REPO_ROOT
    / "execution"
    / "personal_workflows"
    / "prodcraft_medspa"
    / "preview"
    / "r2.py"
)
REPORTS = ("recruiters", "candidates", "profiles", "jobs", "applications", "alerts")
SITES = ("ie", "uk")
UA = "GreenJobs-export/1.0 (data export by the site owner)"
TRIES = 3
NAV_WORDS = re.compile(
    r"report|download|export|log ?out|log ?in|admin|home|search|member|candidate|recruiter|client|job|application|profile|email",
    re.I,
)
MAX_OPTIONS = 50
# A start tag that ends a radio/checkbox's trailing label text.
LABEL_STOP = frozenset({"br", "p", "div", "li", "input", "select", "textarea", "label", "tr", "form", "table", "hr", "h1", "h2", "h3", "h4"})


class Refusal(Exception):
    """Usage error or a guard refusing to run (exit 2)."""


class DataContractError(Exception):
    """The download is not the CSV we expect (exit 3)."""


class TransportError(Exception):
    """Network failure after retries (exit 5)."""


class NotCsv(Exception):
    """The server answered with HTML (usually an expired session)."""


class PinMismatch(Exception):
    """--via-origin: the origin presented a certificate other than the pinned one (exit 3, never retried)."""


class NeedsLoginCode(Exception):
    """A (re-)login needs a new emailed code and none arrived in time (exit 6, checkpointed, resumable)."""

    def __init__(self, site: str):
        super().__init__(site)
        self.site = site


# --------------------------------------------------------------------------- output (redacted, counts only)


class Out:
    """The only way this script prints. Every line passes through redact(): registered secrets never appear."""

    def __init__(self) -> None:
        self.secrets: set[str] = set()

    def secret(self, value: str) -> str:
        if value and len(value) >= 3:
            self.secrets.add(value)
        return value

    def redact(self, s: str) -> str:
        for v in sorted(self.secrets, key=len, reverse=True):
            s = s.replace(v, "[redacted]")
        return s

    def say(self, msg: str) -> None:
        print(dpa_guard.scrub(self.redact(f"[export] {msg}")), flush=True)

    def alert(self, msg: str) -> None:
        """Fail loud on delivery: stdout AND stderr, prefixed ALERT, so a wrapper or cron mail picks it up."""
        line = dpa_guard.scrub(self.redact(f"[export] ALERT {msg}"))
        print(line, flush=True)
        print(line, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- paths


def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def check_out_dir(raw: str) -> Path:
    """--out must be GreenJobs storage: never inside a git checkout (this repo or any other), never a .tmp dir."""
    p = Path(raw).expanduser().resolve()
    if _within(p, REPO_ROOT.resolve()):
        raise Refusal(
            "refused: --out is inside the git checkout; exports hold personal data and go to GreenJobs storage outside the repo"
        )
    for q in [p, *p.parents]:
        if (q / ".git").exists():
            raise Refusal(
                "refused: --out is inside a git working tree; choose a directory outside any repository"
            )
    if ".tmp" in p.parts:
        raise Refusal("refused: --out may not be a .tmp scratch directory")
    if p.exists() and not p.is_dir():
        raise Refusal("refused: --out exists and is not a directory")
    return p


# --------------------------------------------------------------------------- config, headers, windows


def load_config(path: Path) -> dict:
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Refusal(f"config unreadable: {path.name}: {type(e).__name__}") from e
    for k in ("sites", "login", "reports_page", "fields", "reports"):
        if k not in cfg:
            raise Refusal(f"config missing key: {k}")
    return cfg


def load_expected_headers(path: Path = REAL_HEADERS) -> dict[str, dict[str, list[str]]]:
    """{site: {sheet name: [header, ...]}} from the client's real header rows."""
    return json.loads(path.read_text(encoding="utf-8"))["sites"]


def expected_header(headers: dict, site: str, sheet_prefix: str) -> list[str]:
    hits = [h for name, h in headers[site].items() if name.startswith(sheet_prefix)]
    if len(hits) != 1:
        raise Refusal(
            f"REAL_HEADERS: {len(hits)} sheets match {sheet_prefix!r} for {site}"
        )
    return hits[0]


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = [
        31,
        29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ][m - 1]
    return date(y, m, min(d.day, last))


def windows(since: date, until: date, months: int) -> list[tuple[date, date]]:
    """Contiguous inclusive windows [start, end] from since to until; the last one is clamped to until."""
    if months < 1 or months > 24:
        raise Refusal("--months must be 1..24")
    if since > until:
        raise Refusal("--since is after --until")
    out, k = [], 0
    while True:
        s = add_months(since, months * k)
        if s > until:
            break
        e = min(add_months(since, months * (k + 1)) - timedelta(days=1), until)
        out.append((s, e))
        k += 1
    return out


def window_key(site: str, report: str, w: tuple[date, date] | None, pull_id: str | None = None) -> str:
    """Manifest key. A refreshed pull (--refresh, --delta-since, and the undated report) carries @<pull_id>, so a
    re-pull is a new entry instead of an "already done" skip; the same pull id re-run is still a no-op."""
    base = f"{site}/{report}/{'all' if w is None else f'{w[0].isoformat()}_{w[1].isoformat()}'}"
    return f"{base}@{pull_id}" if pull_id else base


PULL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")


def covers(new: dict, old: dict) -> bool:
    """True when the old entry's window lies inside the new one (or both are undated). A shorter window with the same
    start never supersedes a longer one (audit 2026-11-27: its rows would silently leave the M1 count).
    """

    if new["window_start"] is None or old["window_start"] is None:
        return new["window_start"] is None and old["window_start"] is None
    return (
        new["window_start"] <= old["window_start"]
        and old["window_end"] <= new["window_end"]
    )


def plan(
    cfg: dict,
    sites: list[str],
    reports: list[str],
    since: date,
    until: date,
    months: int,
) -> list[tuple[str, str, tuple[date, date] | None]]:
    items = []
    for site in sites:
        for rep in reports:
            if cfg["reports"][rep].get("dated", True):
                # max_window_months {site: n} caps a report's window (UK jobs: quarters; a year of UK jobs is ~9 MB and
                # the server builds it slower than timeout_s), so ONE invocation covers all 12 lines for P16 (2026-12-03)
                m = min(months, int((cfg["reports"][rep].get("max_window_months") or {}).get(site, months)))
                items += [(site, rep, w) for w in windows(since, until, m)]
            else:
                items.append((site, rep, None))
    return items


def quiet_ok(rep_cfg: dict, now: datetime, margin_min: int) -> bool:
    """True when this report may run now. quiet_hours_utc [9, 17] = refused from (09:00 - margin) to 17:00 UTC."""
    q = rep_cfg.get("quiet_hours_utc")
    if not q:
        return True
    now = now.astimezone(timezone.utc)
    start = now.replace(hour=q[0], minute=0, second=0, microsecond=0) - timedelta(
        minutes=margin_min
    )
    end = now.replace(hour=q[1], minute=0, second=0, microsecond=0)
    return not (start <= now < end)


# --------------------------------------------------------------------------- CSV checks


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def looks_html(head: bytes) -> bool:
    t = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return t.startswith(b"<") and (
        b"<html" in t[:2048]
        or b"<!doctype" in t[:64]
        or b"<form" in t[:4096]
        or b"<body" in t[:4096]
    )


def check_csv(path: Path, expected: list[str]) -> int:
    """Named headers must equal `expected` as a multiset (names and counts; order free). Returns data row count.
    Raises DataContractError.
    Columns with a blank header are ignored in the comparison (2026-11-27: the live IE "Members registration
    details" export carries one unnamed column between HTML and HasCV that the client's header-only sheet of 19 Nov
    dropped); the file is archived unchanged and the importer maps by name, so nothing is lost.
    Error text names only EXPECTED headers that are missing, plus counts: never a value from the file.
    """

    text = decode(path.read_bytes())
    if not text.strip():
        raise DataContractError("empty body (no header row)")
    first = text.splitlines()[0]
    delim = (
        max([",", ";", "\t", "|"], key=first.count)
        if any(c in first for c in ",;\t|")
        else ","
    )
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    got = [h.strip() for h in next(reader) if h.strip()]
    # Same names with the same multiplicity; order is free (2026-11-27: live "Members profile" orders a few columns
    # differently from the client's sheet on both sites; the importer maps by name, so order carries no meaning).
    if Counter(got) != Counter(expected):
        missing = [h for h in expected if h not in got]
        extra = sum(1 for h in got if h not in expected)
        order = not missing and not extra
        raise DataContractError(
            "header mismatch: "
            + (f"missing {missing[:8]}" if missing else "")
            + (f" {extra} unexpected column(s)" if extra else "")
            + (" same names, different order or count" if order else "")
            + f" (expected {len(expected)} columns, got {len(got)})"
        )
    rows = 0
    for r in reader:
        if any(c.strip() for c in r):
            rows += 1
    return rows


# --------------------------------------------------------------------------- HTML forms


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.forms: list[dict] = []
        self.links: list[dict] = []
        self.scripts = 0
        self.handlers = 0
        self.js_links = 0
        self._form: dict | None = None
        self._select: dict | None = None
        self._option: dict | None = None
        self._a: dict | None = None
        self._lbl: dict | None = None  # radio/checkbox whose trailing UI text is its visible label
        self._label_for: str | None = None  # open <label for=id>
        self._label_text = ""
        self._by_id: dict[str, dict] = {}
        self._label_fors: list[tuple[str, str]] = []

    def _add(self, f: dict) -> None:
        if self._form is not None:
            self._form["fields"].append(f)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v if v is not None else "") for k, v in attrs}
        if any(k.startswith("on") for k in a):
            self.handlers += 1
        if tag in LABEL_STOP:
            self._lbl = None
        if tag == "form":
            self._form = {
                "action": a.get("action", ""),
                "method": (a.get("method") or "get").lower(),
                "id": a.get("id", ""),
                "name": a.get("name", ""),
                "fields": [],
            }
            self.forms.append(self._form)
        elif tag == "input":
            f = {
                "tag": "input",
                "type": (a.get("type") or "text").lower(),
                "name": a.get("name", ""),
                "value": a.get("value", ""),
                "checked": "checked" in a,
                "label": "",
                "placeholder": a.get("placeholder", ""),
                "maxlength": a.get("maxlength", ""),
            }
            self._add(f)
            if f["type"] in ("radio", "checkbox"):
                self._lbl = f
                if a.get("id"):
                    self._by_id[a["id"]] = f
        elif tag == "label":
            self._label_for, self._label_text = a.get("for", ""), ""
        elif tag == "textarea":
            self._add(
                {
                    "tag": "textarea",
                    "type": "textarea",
                    "name": a.get("name", ""),
                    "value": "",
                }
            )
        elif tag == "select":
            self._select = {
                "tag": "select",
                "type": "select",
                "name": a.get("name", ""),
                "options": [],
            }
            self._add(self._select)
        elif tag == "option" and self._select is not None:
            self._option = {
                "value": a.get("value") if "value" in a else None,
                "label": "",
                "selected": "selected" in a,
            }
            self._select["options"].append(self._option)
        elif tag == "a":
            self._a = {"href": a.get("href", ""), "text": ""}
            self.links.append(self._a)
            if self._a["href"].lower().startswith("javascript:"):
                self.js_links += 1
        elif tag == "script":
            self.scripts += 1

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
        elif tag == "select":
            self._select, self._option = None, None
        elif tag == "option":
            self._option = None
        elif tag == "a":
            self._a = None
        elif tag == "label":
            if self._label_for:
                self._label_fors.append((self._label_for, self._label_text))
            self._label_for = None
        if tag in ("form", "table", "label", "tr"):
            self._lbl = None

    def close(self) -> None:
        super().close()
        for fid, text in self._label_fors:  # <label for=id> beats trailing text
            if fid in self._by_id and text.strip():
                self._by_id[fid]["label"] = text

    def handle_data(self, data):
        if self._label_for is not None:
            self._label_text += data
        if self._lbl is not None and len(self._lbl["label"]) < 200:
            self._lbl["label"] += data
        if self._option is not None:
            self._option["label"] += data
        elif self._a is not None:
            self._a["text"] += data


def parse_page(html: str) -> PageParser:
    p = PageParser()
    p.feed(html)
    p.close()
    return p


def find_form(page: PageParser, has_field: str) -> dict:
    hits = [
        f
        for f in page.forms
        if any(x["name"].lower() == has_field.lower() for x in f["fields"])
    ]
    if not hits:
        raise DataContractError(
            f"no form with a field named {has_field!r} (run --discover and fix the config)"
        )
    return hits[0]


def option_value(form: dict, field_name: str, label_prefix: str) -> str:
    sel = [
        f
        for f in form["fields"]
        if f["tag"] == "select" and f["name"].lower() == field_name.lower()
    ]
    radios = [
        f
        for f in form["fields"]
        if f["type"] == "radio" and f["name"].lower() == field_name.lower()
    ]
    if not sel and not radios:
        raise DataContractError(f"no select or radio group named {field_name!r} in the report form")
    opts = sel[0]["options"] if sel else radios
    hits = [
        o
        for o in opts
        if " ".join(o["label"].split()).lower().startswith(label_prefix.lower())
    ]
    if len(hits) != 1:
        raise DataContractError(
            f"{len(hits)} options in {field_name!r} start with {label_prefix!r}; need exactly 1"
        )
    o = hits[0]
    return o["value"] if o["value"] is not None else o["label"].strip()


def form_payload(form: dict, overrides: dict[str, str]) -> list[tuple[str, str]]:
    data: list[tuple[str, str]] = []
    submit_done = False
    for f in form["fields"]:
        name = f["name"]
        if not name:
            continue
        t = f["type"]
        if f["tag"] == "select":
            opts = f["options"]
            chosen = [o for o in opts if o["selected"]] or opts[:1]
            if chosen:
                o = chosen[0]
                data.append(
                    (name, o["value"] if o["value"] is not None else o["label"].strip())
                )
        elif t in ("submit", "image"):
            if not submit_done:
                data.append((name, f["value"]))
                submit_done = True
        elif t in ("button", "reset", "file"):
            continue
        elif t in ("checkbox", "radio"):
            if f.get("checked"):
                data.append((name, f["value"] or "on"))
        else:
            data.append((name, f["value"]))
    lower = {k.lower(): k for k in overrides}
    out, seen = [], set()
    for k, v in data:
        if k.lower() in lower:
            if k.lower() in seen:
                continue
            seen.add(k.lower())
            out.append((k, overrides[lower[k.lower()]]))
        else:
            out.append((k, v))
    out += [(k, v) for k, v in overrides.items() if k.lower() not in seen]
    return out


def structure(page: PageParser) -> dict:
    """Forms, field names and option labels only: no field values, no page text, no hidden token values."""
    forms = []
    for f in page.forms:
        fields = []
        for x in f["fields"]:
            d = {"tag": x["tag"], "type": x["type"], "name": x["name"]}
            if x["tag"] == "select":
                if len(x["options"]) <= MAX_OPTIONS:
                    d["options"] = [
                        {"value": o["value"], "label": o["label"].strip()[:80]}
                        for o in x["options"]
                    ]
                else:
                    d["options_count"] = len(x["options"])
                    sel = [o for o in x["options"] if o["selected"]] or x["options"][:1]
                    if sel:  # the default the form posts (e.g. "all clients"); one label, not the list
                        d["default_option"] = {"value": (sel[0]["value"] or "")[:40], "label": sel[0]["label"].strip()[:80]}
            elif x["type"] == "text":  # format hints for date boxes; never the value
                for k in ("placeholder", "maxlength"):
                    if x.get(k):
                        d[k] = x[k][:40]
            elif x["type"] in ("submit", "radio", "checkbox"):
                d["value"] = x["value"][:40]
                if x["type"] != "submit":  # visible UI label of the choice, never a field value
                    d["label"] = " ".join(x.get("label", "").split())[:80]
            fields.append(d)
        forms.append(
            {
                "action": urlsplit(f["action"]).path,
                "method": f["method"],
                "id": f["id"],
                "name": f["name"],
                "fields": fields,
            }
        )
    links, seen = [], set()
    for a in page.links:
        href = a["href"]
        if href.lower().startswith(("javascript:", "mailto:", "#")):
            continue
        path = urlsplit(href).path
        text = " ".join(a["text"].split())[:40]
        text = text if NAV_WORDS.search(text) else ""
        if (path, text) not in seen and path:
            seen.add((path, text))
            links.append({"path": path, "text": text})
    return {
        "forms": forms,
        "links": links[:200],
        "scripts": page.scripts,
        "event_handlers": page.handlers,
        "javascript_links": page.js_links,
        "needs_browser_hint": bool(page.js_links or (page.handlers and not page.forms)),
    }


# --------------------------------------------------------------------------- R2 (S3-compatible)


def _load_sigv4():
    spec = importlib.util.spec_from_file_location("greenjobs_r2_sigv4", R2_MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.sigv4_sign


class R2:
    """Minimal S3 client for one bucket (path-style), signed with the workspace's SigV4 (prodcraft_medspa/preview/r2.py)."""

    def __init__(
        self,
        endpoint: str,
        bucket: str,
        access_key: str,
        secret_key: str,
        prefix: str,
        out: Out,
    ):
        self.endpoint, self.bucket, self.prefix = (
            endpoint.rstrip("/"),
            bucket,
            prefix.strip("/"),
        )
        self._ak, self._sk = out.secret(access_key), out.secret(secret_key)
        self._sign = _load_sigv4()

    @classmethod
    def from_env(cls, prefix: str, out: Out) -> "R2":
        need = ["R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"]
        missing = [n for n in need if not os.environ.get(n)]
        ep = os.environ.get("R2_ENDPOINT") or (
            f"https://{os.environ['CLOUDFLARE_ACCOUNT_ID']}.r2.cloudflarestorage.com"
            if os.environ.get("CLOUDFLARE_ACCOUNT_ID")
            else ""
        )
        if not ep:
            missing.append("R2_ENDPOINT or CLOUDFLARE_ACCOUNT_ID")
        if missing:
            raise Refusal(f"--r2 needs env: {', '.join(missing)}")
        return cls(
            ep,
            os.environ["R2_BUCKET"],
            os.environ["R2_ACCESS_KEY_ID"],
            os.environ["R2_SECRET_ACCESS_KEY"],
            prefix,
            out,
        )

    def key(self, rel: str) -> str:
        return f"{self.prefix}/{rel}" if self.prefix else rel

    def _call(
        self, method: str, rel: str, body: bytes = b"", headers: dict | None = None
    ) -> requests.Response:
        url = f"{self.endpoint}/{self.bucket}/{quote(self.key(rel), safe='/~')}"
        last = None
        for i in range(TRIES):
            try:
                signed = self._sign(
                    method, url, headers or {}, body, self._ak, self._sk, "auto", "s3"
                )
                r = requests.request(
                    method, url, headers=signed, data=body, timeout=120
                )
                if r.status_code >= 500 or r.status_code == 429:
                    last = f"HTTP {r.status_code}"
                    time.sleep(2**i)
                    continue
                return r
            except requests.RequestException as e:
                last = type(e).__name__
                time.sleep(2**i)
        raise TransportError(f"R2 {method} failed after {TRIES} tries: {last}")

    def put_file(
        self,
        rel: str,
        path: Path,
        sha: str,
        content_type: str = "text/csv; charset=utf-8",
    ) -> None:
        r = self._call(
            "PUT",
            rel,
            path.read_bytes(),
            {"content-type": content_type, "x-amz-meta-sha256": sha},
        )
        if r.status_code not in (200, 201):
            raise TransportError(f"R2 PUT HTTP {r.status_code}")

    def head_sha(self, rel: str) -> str | None:
        r = self._call("HEAD", rel)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TransportError(f"R2 HEAD HTTP {r.status_code}")
        return r.headers.get("x-amz-meta-sha256")

    def get_bytes(self, rel: str) -> bytes | None:
        r = self._call("GET", rel)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TransportError(f"R2 GET HTTP {r.status_code}")
        return r.content

    def get_json(self, rel: str) -> dict | None:
        r = self._call("GET", rel)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TransportError(f"R2 GET HTTP {r.status_code}")
        return r.json()

    def list_objects(self, rel_prefix: str = "") -> list[dict]:
        """Every object under prefix/rel_prefix (ListObjectsV2, paginated to the end). Returns
        [{"key": full key, "rel": key relative to self.prefix, "size": int, "etag": str}]. Read-only.
        """
        import xml.etree.ElementTree as ET

        full = (
            self.key(rel_prefix)
            if rel_prefix
            else (self.prefix + "/" if self.prefix else "")
        )
        enc = lambda s: quote(
            s, safe="-_.~"
        )  # noqa: E731  (sigv4_sign keeps query values as given)
        out_rows, token = [], None
        ns = "{http://s3.amazonaws.com/doc/2006-03-01/}"
        while True:
            q = f"list-type=2&max-keys=1000&prefix={enc(full)}"
            if token:
                q += f"&continuation-token={enc(token)}"
            url = f"{self.endpoint}/{self.bucket}?{q}"
            last = None
            for i in range(TRIES):
                try:
                    signed = self._sign(
                        "GET", url, {}, b"", self._ak, self._sk, "auto", "s3"
                    )
                    r = requests.get(url, headers=signed, timeout=120)
                    if r.status_code >= 500 or r.status_code == 429:
                        last = f"HTTP {r.status_code}"
                        time.sleep(2**i)
                        continue
                    break
                except requests.RequestException as e:
                    last, r = type(e).__name__, None
                    time.sleep(2**i)
            else:
                raise TransportError(f"R2 LIST failed after {TRIES} tries: {last}")
            if r.status_code != 200:
                raise TransportError(f"R2 LIST HTTP {r.status_code}")
            root = ET.fromstring(r.content)
            for c in root.iter(f"{ns}Contents"):
                k = c.findtext(f"{ns}Key") or ""
                if k.endswith("/"):
                    continue
                rel = (
                    k[len(self.prefix) + 1 :]
                    if self.prefix and k.startswith(self.prefix + "/")
                    else k
                )
                out_rows.append(
                    {
                        "key": k,
                        "rel": rel,
                        "size": int(c.findtext(f"{ns}Size") or 0),
                        "etag": (c.findtext(f"{ns}ETag") or "").strip('"'),
                    }
                )
            if (root.findtext(f"{ns}IsTruncated") or "").lower() != "true":
                return out_rows
            token = root.findtext(f"{ns}NextContinuationToken")
            if not token:
                raise TransportError("R2 LIST truncated without continuation token")

    def put_json(self, rel: str, obj: dict) -> None:
        body = json.dumps(obj, indent=1, sort_keys=True).encode("utf-8")
        r = self._call("PUT", rel, body, {"content-type": "application/json"})
        if r.status_code not in (200, 201):
            raise TransportError(f"R2 PUT HTTP {r.status_code}")


# --------------------------------------------------------------------------- manifest


class RunLock:
    """One live pull at a time per output (2026-11-28): two runs at once overwrote each other's manifest and
    checkpoint. An O_EXCL lock file beside the manifest (or, R2-only, in the temp dir keyed on the R2 prefix);
    a lock left by a dead process is taken over, a live one refuses the run."""

    def __init__(self, path: Path):
        self.path, self.held = path, False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                try:
                    pid = int(self.path.read_text(encoding="utf-8").split()[0])
                except (OSError, ValueError, IndexError):
                    pid = 0
                if pid and _pid_alive(pid, self.path):
                    raise Refusal(f"refused: another export run (pid {pid}) holds {self.path.name}; one pull at a time")
                self.path.unlink(missing_ok=True)  # stale: its process is gone
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(f"{os.getpid()} {datetime.now(timezone.utc).isoformat()}\n")
            self.held = True
            return
        raise Refusal(f"refused: could not take the run lock {self.path.name}")

    def release(self) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)
            self.held = False


LOCK_STALE_S = 12 * 3600  # Windows: no safe liveness probe, so a lock older than this counts as abandoned


def _pid_alive(pid: int, path: Path) -> bool:
    if os.name == "nt":  # os.kill(pid, 0) on Windows sends CTRL_C_EVENT to that process: never call it there
        try:
            return time.time() - path.stat().st_mtime < LOCK_STALE_S
        except OSError:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # exists but not ours (PermissionError), or unknown: be safe, treat as alive
    return True


@dataclass
class Store:
    """Where exports land: a local dir (--out) and/or R2. The manifest lives beside the CSVs."""

    out_dir: Path | None
    r2: R2 | None
    manifest: dict = field(
        default_factory=lambda: {"version": 1, "entries": {}, "admin_totals": {}}
    )

    def load(self) -> None:
        m = None
        if self.out_dir and (self.out_dir / "manifest.json").is_file():
            m = json.loads((self.out_dir / "manifest.json").read_text(encoding="utf-8"))
        elif self.r2 and not self.out_dir:
            m = self.r2.get_json("manifest.json")
        if m:
            m.setdefault("entries", {})
            m.setdefault("admin_totals", {})
            self.manifest = m

    def save(self) -> None:
        if self.out_dir:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.out_dir / "manifest.json.tmp"
            tmp.write_text(
                json.dumps(self.manifest, indent=1, sort_keys=True), encoding="utf-8"
            )
            os.replace(tmp, self.out_dir / "manifest.json")
        if self.r2:
            self.r2.put_json("manifest.json", self.manifest)

    def checkpoint(self, obj: dict) -> None:
        """Resume record (exit 6): which pull stopped, where, and what is left. Overwritten on the next run."""
        if self.out_dir:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.out_dir / "checkpoint.json.tmp"
            tmp.write_text(json.dumps(obj, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.out_dir / "checkpoint.json")
            alert = self.out_dir / "ALERT_needs_login_code.txt"
            if obj.get("status") == "needs_login_code":
                alert.write_text(
                    f"{obj['at']} {obj['site']}: the Strategies admin asked for a new emailed login code and none "
                    f"arrived. {len(obj['pending'])} window(s) left in pull {obj['pull_id']}. Write the code to the "
                    "--code-file (or set the code env) and re-run the same command to resume.\n",
                    encoding="utf-8",
                )
            else:
                alert.unlink(missing_ok=True)
        if self.r2:
            self.r2.put_json("checkpoint.json", obj)

    def read_checkpoint(self) -> dict | None:
        if self.out_dir and (self.out_dir / "checkpoint.json").is_file():
            return json.loads((self.out_dir / "checkpoint.json").read_text(encoding="utf-8"))
        if self.r2 and not self.out_dir:
            return self.r2.get_json("checkpoint.json")
        return None

    def is_done(self, key: str) -> bool:
        e = self.manifest["entries"].get(key)
        if not e:
            return False
        if self.out_dir:
            p = self.out_dir / e["file"]
            if not p.is_file() or sha256_file(p) != e["sha256"]:
                return False
        return not (self.r2 and self.r2.head_sha(e["file"]) != e["sha256"])

    def record(self, key: str, entry: dict) -> None:
        ents = self.manifest["entries"]
        for (
            k,
            e,
        ) in (
            ents.items()
        ):  # an earlier open window with the same start is superseded by this one
            if (
                k != key
                and e["site"] == entry["site"]
                and e["report"] == entry["report"]
                and covers(entry, e)
                and not e.get("superseded_by")
            ):
                e["superseded_by"] = key
        ents[key] = entry
        self.save()


# --------------------------------------------------------------------------- --via-origin transport (cut-over day)


def norm_fp(fp: str) -> str:
    return re.sub(r"[^0-9a-f]", "", (fp or "").lower())


class OriginAdapter(HTTPAdapter):
    """Sends every request for the board host to Strategies' origin hostname instead of DNS.

    After the DNS flip www.greenjobs.* points at the new site, but Strategies still serves the old boards by Host
    header on their origin hostname. This adapter is mounted on http(s)://<board host> of one Admin session: it
    rewrites the URL to https://<origin host> (TCP + proxy CONNECT + TLS SNI = origin host), sends Host: <board host>,
    and accepts the TLS connection only when the origin's leaf certificate SHA-256 equals the pinned one
    (urllib3 assert_fingerprint, checked before any byte of the request is sent; no CA or hostname check, the pin
    replaces both). The caller keeps seeing board URLs (response.url, cookies, redirects), and an absolute Location
    naming the origin host is rewritten to the board host so a redirect never leaves the origin route.
    """

    def __init__(self, site: str, board_netloc: str, origin_host: str, pin: str, scheme: str = "https"):
        super().__init__()
        self.site, self.board_netloc = site, board_netloc.lower()
        self.board = (urlsplit(f"//{self.board_netloc}").hostname or "").lower()
        self.origin, self.pin, self.scheme = origin_host.lower(), norm_fp(pin), scheme
        if len(self.pin) != 64:
            raise Refusal(f"{site}: origin pin is not a SHA-256 fingerprint; run --pin-capture")

    def to_origin(self, url: str) -> str:
        sp = urlsplit(url)
        if (sp.hostname or "").lower() != self.board:
            raise Refusal(f"{self.site}: refused: --via-origin got a request for another host")
        netloc = self.origin + (f":{sp.port}" if sp.port else "")
        return urlunsplit((self.scheme, netloc, sp.path, sp.query, sp.fragment))

    def to_board(self, url: str) -> str:
        sp = urlsplit(url)
        if (sp.hostname or "").lower() != self.origin:
            return url
        netloc = self.board + (f":{sp.port}" if sp.port else "")
        return urlunsplit((sp.scheme, netloc, sp.path, sp.query, sp.fragment))

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host_params, pool_kwargs = super().build_connection_pool_key_attributes(request, verify, cert)
        if (host_params.get("host") or "").lower() != self.origin:
            raise Refusal(f"{self.site}: refused: --via-origin connection target is not the origin host")
        if host_params.get("scheme") == "https":
            for k in ("ssl_context", "ca_certs", "ca_cert_dir"):
                pool_kwargs.pop(k, None)
            pool_kwargs["cert_reqs"] = "CERT_NONE"  # the pin below is the check (no CA, no hostname)
            pool_kwargs["assert_fingerprint"] = self.pin
        return host_params, pool_kwargs

    def send(self, request, **kw):
        board_url = request.url
        sp = urlsplit(board_url)
        p = request.copy()
        p.url = self.to_origin(board_url)
        p.headers["Host"] = sp.hostname + (f":{sp.port}" if sp.port else "")
        for h in ("Origin", "Referer"):
            if h in p.headers:
                p.headers[h] = self.to_board(p.headers[h])
        try:
            r = super().send(p, **kw)
        except requests.exceptions.SSLError as e:
            if "Fingerprints did not match" in str(e):
                raise PinMismatch(
                    f"{self.site}: origin {self.origin} presented a TLS certificate that is not the pinned one "
                    "(origin_pins in the config); refusing to send anything. Check with Strategies; re-capture "
                    "only while DNS still points at Strategies"
                ) from None
            raise
        r.request, r.url = request, board_url
        loc = r.headers.get("location")
        if loc:
            r.headers["location"] = self.to_board(loc)
        return r


def _peer_der(r: requests.Response) -> tuple[bytes, dict]:
    conn = getattr(r.raw, "connection", None) or getattr(r.raw, "_connection", None)
    sock = getattr(conn, "sock", None)
    if sock is None:
        raise TransportError("pin capture: no TLS socket on the response")
    der = sock.getpeercert(binary_form=True)
    try:
        info = sock.getpeercert() or {}
    except ValueError:
        info = {}
    return der, info


def fetch_leaf(url: str, verify: bool, timeout: float = 30) -> tuple[str, dict]:
    """SHA-256 of the leaf certificate the server at `url` presents (and, when verified, its parsed fields).
    One GET, nothing sent but the User-Agent, body never read."""
    s = requests.Session()
    s.headers["User-Agent"] = UA
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", InsecureRequestWarning)
            r = s.get(url, verify=verify, stream=True, timeout=timeout, allow_redirects=False)
        try:
            der, info = _peer_der(r)
        finally:
            r.close()
    except requests.RequestException as e:
        raise TransportError(f"pin capture: {urlsplit(url).hostname}: {type(e).__name__}") from e
    return hashlib.sha256(der).hexdigest(), info


def pin_capture(cfg_path: Path, cfg: dict, sites: list[str], out: Out, clock: Callable[[], datetime],
                fetch: Callable[[str, bool], tuple[str, dict]] = fetch_leaf) -> int:
    """While DNS still points at Strategies: record the board host's verified leaf and the origin's leaf (SHA-256,
    public data) under origin_pins.<site>. A pin the board host does not vouch for (different cert) is stored only
    when there is no earlier pin, so a run after the DNS flip can never replace a good pin."""
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    pins = raw.setdefault("origin_pins", {})
    for site in sites:
        sc = cfg["sites"][site]
        origin = sc.get("origin_host")
        if not origin:
            raise Refusal(f"{site}: config sites.{site}.origin_host missing")
        board = urlsplit(sc["base_url"]).hostname
        b_fp, b_info = fetch(f"https://{board}/", True)
        o_fp, _ = fetch(f"https://{origin}/", False)
        names = [v.lower() for k, v in b_info.get("subjectAltName", ()) if k == "DNS"]
        same = b_fp == o_fp
        old = norm_fp((pins.get(site) or {}).get("origin_leaf_sha256", ""))
        if not same and old and old != o_fp:
            raise Refusal(
                f"{site}: refused: origin leaf {o_fp[:16]}... differs from the board host's ({b_fp[:16]}...) and "
                f"from the stored pin ({old[:16]}...); DNS may already have moved. Pin left unchanged"
            )
        pins[site] = {
            "board_host": board,
            "origin_host": origin,
            "board_leaf_sha256": b_fp,
            "origin_leaf_sha256": o_fp,
            "same_cert": same,
            "board_cert_lists_board_host": board.lower() in names,
            "not_after": b_info.get("notAfter", ""),
            "captured_at": clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        out.say(
            f"{site}: pin captured: board {board} leaf {b_fp}; origin {origin} leaf {o_fp}; same cert: {same}; "
            f"cert expires {b_info.get('notAfter', '?')}"
        )
        if not same:
            out.alert(f"{site}: the origin certificate differs from the board host's; the pin is trust-on-first-use only")
    raw["origin_pins"] = pins
    cfg_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    out.say(f"pins written to {cfg_path.name} (origin_pins)")
    return EXIT_OK


# --------------------------------------------------------------------------- the admin session


class Admin:
    def __init__(
        self,
        site: str,
        cfg: dict,
        out: Out,
        pace: float,
        sleeper: Callable[[float], None],
        code_file: Path | None,
        code_wait_s: int,
        via_origin: bool = False,
    ):
        self.site, self.cfg, self.out, self.pace, self.sleep = (
            site,
            cfg,
            out,
            pace,
            sleeper,
        )
        sc = cfg["sites"][site]
        self.base = sc["base_url"].rstrip("/") + "/"
        self.timeout = cfg.get("timeout_s", 180)
        self.code_file, self.code_wait_s = code_file, code_wait_s
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.origin: OriginAdapter | None = None
        if via_origin:
            bs = urlsplit(self.base)
            pin = (cfg.get("origin_pins") or {}).get(site) or {}
            if not sc.get("origin_host") or not pin.get("origin_leaf_sha256"):
                raise Refusal(f"{site}: --via-origin needs sites.{site}.origin_host and origin_pins.{site} (run --pin-capture)")
            self.origin = OriginAdapter(site, bs.netloc, sc["origin_host"], pin["origin_leaf_sha256"], bs.scheme)
            for scheme in ("http", "https"):  # every request for the board host, any port, goes via the origin
                self.s.mount(f"{scheme}://{self.origin.board}", self.origin)
        user, pw = os.environ.get(sc["user_env"], ""), os.environ.get(
            sc["pass_env"], ""
        )
        if not user or not pw:
            raise Refusal(f"missing env {sc['user_env']} / {sc['pass_env']}")
        self._user, self._pw = out.secret(user), out.secret(pw)
        self.code_env = sc.get("code_env", "")
        self.page_url, self.page_html, self.landing_url = "", "", ""

    def url(self, path: str) -> str:
        return urljoin(self.base, path.lstrip("/"))

    def on_route(self, url: str) -> str:
        """--via-origin: an absolute link or form action naming the origin host goes back to the board host."""
        return self.origin.to_board(url) if self.origin else url

    def req(self, method: str, url: str, **kw) -> requests.Response:
        last = None
        for i in range(TRIES):
            self.sleep(self.pace)
            try:
                r = self.s.request(method, url, timeout=self.timeout, **kw)
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"HTTP {r.status_code}"
                    ra = r.headers.get("Retry-After", "")
                    self.sleep(min(int(ra), 60) if ra.isdigit() else self.pace * (2**i))
                    continue
                return r
            except requests.RequestException as e:
                last = type(e).__name__
                self.sleep(self.pace * (2**i))
        raise TransportError(
            f"{self.site}: {method} {urlsplit(url).path} failed after {TRIES} tries: {last}"
        )

    def submit(
        self, page_url: str, form: dict, overrides: dict[str, str], stream: bool = False
    ) -> requests.Response:
        action = self.on_route(urljoin(page_url, form["action"] or page_url))
        data = form_payload(form, overrides)
        if form["method"] == "post":
            return self.req(
                "POST", action, data=data, stream=stream, allow_redirects=True
            )
        return self.req("GET", action, params=data, stream=stream, allow_redirects=True)

    def _read_code(self) -> str:
        code = os.environ.get(self.code_env, "") if self.code_env else ""
        if code:
            return code
        if self.code_file:
            # Panel B L1.1 / D L1.4: alert the moment a code is needed (not after the wait), then wait; on timeout
            # the run checkpoints and exits 6 (resumable), never a silent stop.
            self.out.alert(
                f"{self.site}: the admin emailed a new login code; waiting up to {self.code_wait_s}s for {self.code_file.name}"
            )
            deadline = time.monotonic() + self.code_wait_s
            while True:  # the file is checked at least once, even with --code-wait 0
                if self.code_file.is_file():
                    code = self.code_file.read_text(encoding="utf-8").strip()
                    self.code_file.unlink()
                    if code:
                        return code
                if time.monotonic() >= deadline:
                    break
                self.sleep(5)
            raise NeedsLoginCode(self.site)
        if sys.stdin and sys.stdin.isatty():
            return getpass.getpass(
                f"{self.site}: login code from the email (hidden): "
            ).strip()
        raise Refusal(
            f"{self.site}: the admin asked for an emailed login code; set {self.code_env or 'the code env'} or pass --code-file"
        )

    def login(self) -> str:
        lc = self.cfg["login"]
        url = self.url(lc["path"])
        r = self.req("GET", url)
        form = find_form(parse_page(r.text), lc["form_has_field"])
        r = self.submit(
            r.url, form, {lc["user_field"]: self._user, lc["pass_field"]: self._pw}
        )
        page = parse_page(r.text)
        code_field = lc.get("code_form_has_field")
        if code_field and any(
            any(x["name"].lower() == code_field.lower() for x in f["fields"])
            for f in page.forms
        ):
            code = self.out.secret(self._read_code())
            r = self.submit(
                r.url, find_form(page, code_field), {lc["code_field"]: code}
            )
        if lc["ok_marker"].lower() not in r.text.lower():
            raise Refusal(
                f"{self.site}: login did not reach the admin (marker {lc['ok_marker']!r} absent); check the credentials or the config"
            )
        self.landing_url = r.url
        self.out.say(f"{self.site}: logged in" + (f" via origin {self.origin.origin}" if self.origin else ""))
        return r.text

    def reports_page(self, landing_html: str | None = None) -> tuple[str, str]:
        rp = self.cfg["reports_page"]
        url = self.url(rp["path"])
        if landing_html and rp.get("link_text"):
            for a in parse_page(landing_html).links:
                if rp["link_text"].lower() in " ".join(
                    a["text"].split()
                ).lower() and not a["href"].lower().startswith("javascript:"):
                    url = self.on_route(urljoin(self.landing_url or self.base, a["href"]))
                    break
        r = self.req("GET", url)
        self.page_url, self.page_html = r.url, r.text
        return r.url, r.text


# --------------------------------------------------------------------------- run


@dataclass
class Ctx:
    cfg: dict
    out: Out
    store: Store
    headers: dict
    clock: Callable[[], datetime]
    margin_min: int
    staging: Path
    pull_id: str = ""
    refresh: frozenset = frozenset()
    delta: bool = False

    def key(self, site: str, rep: str, w: tuple[date, date] | None) -> str:
        """Undated reports, --refresh reports and every --delta-since report are keyed per pull."""
        fresh = w is None or rep in self.refresh or self.delta
        return window_key(site, rep, w, self.pull_id if fresh and self.pull_id else None)


def admin_totals_from(html: str, cfg: dict, site: str) -> dict[str, int]:
    found = {}
    text = re.sub(r"<[^>]+>", " ", html)
    for rep, rc in cfg["reports"].items():
        rx = rc.get("total_regex")
        if rx:
            m = re.search(rx, text, re.I)
            if m:
                found[rep] = int(m.group(1).replace(",", ""))
    return found


def fetch_to(admin: Admin, part: Path, form: dict, ov: dict[str, str], key: str) -> tuple[str, int]:
    """Stream one download into `part`. Retries transport errors and short bodies; raises NotCsv on HTML."""
    for attempt in range(TRIES):
        try:
            r = admin.submit(admin.page_url, form, ov, stream=True)
            if r.status_code != 200:
                raise DataContractError(f"{key}: HTTP {r.status_code} for the download")
            if "text/html" in r.headers.get("content-type", "").lower():
                raise NotCsv()
            h, n, first = hashlib.sha256(), 0, True
            with part.open("wb") as fh:
                for chunk in r.iter_content(1 << 16):
                    if first and looks_html(chunk[:4096]):
                        raise NotCsv()
                    first = False
                    fh.write(chunk)
                    h.update(chunk)
                    n += len(chunk)
            cl = r.headers.get("content-length", "")
            if cl.isdigit() and int(cl) != n:
                raise requests.exceptions.ChunkedEncodingError("short body")
            return h.hexdigest(), n
        except requests.RequestException as e:
            part.unlink(missing_ok=True)
            if attempt == TRIES - 1:
                raise TransportError(f"{key}: download failed after {TRIES} tries: {type(e).__name__}") from e
            admin.sleep(admin.pace * (2**attempt))
        except NotCsv:
            part.unlink(missing_ok=True)
            raise
    raise TransportError(f"{key}: download failed")  # unreachable: the loop returns or raises


def download_one(ctx: Ctx, admin: Admin, site: str, rep: str, w: tuple[date, date] | None) -> dict:
    cfg, rc, fields = ctx.cfg, ctx.cfg["reports"][rep], ctx.cfg["fields"]
    key = ctx.key(site, rep, w)
    rel = key + ".csv"
    part = ctx.staging / (rel + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    part.unlink(missing_ok=True)  # a partial file from a crashed run is never trusted
    fmt = cfg.get("date_format", "%d/%m/%Y")
    for relogged in (False, True):
        form = find_form(parse_page(admin.page_html), cfg["reports_page"]["form_has_field"])
        val = option_value(form, fields["type"], rc["option_label"])
        if rc.get("option_value") and val != rc["option_value"]:  # the page changed since --discover
            raise DataContractError(
                f"{key}: {rc['option_label']!r} has value {val!r} on the page, config says {rc['option_value']!r}"
            )
        ov = {fields["type"]: val}
        if w is not None:
            # dtEndDate is exclusive on the live server (pull of 2026-11-27: 0 rows dated on any window's last day
            # across 88 windows x 3 dated reports, ~250 on first days), so the inclusive window w[1] is sent as w[1]+1
            end = (
                w[1] + timedelta(days=1)
                if cfg.get("end_date_exclusive", True)
                else w[1]
            )
            ov[fields["from"]], ov[fields["to"]] = w[0].strftime(fmt), end.strftime(fmt)
        try:
            sha, n = fetch_to(admin, part, form, ov, key)
            break
        except NotCsv:
            if relogged:
                raise DataContractError(f"{key}: the server returned HTML, not a CSV, after a fresh login") from None
            ctx.out.say(f"{key}: got HTML instead of CSV; logging in again once")
            admin.reports_page(admin.login())
    try:
        rows = check_csv(part, expected_header(ctx.headers, site, rc["header_sheet"]))
    except DataContractError as e:
        part.unlink(missing_ok=True)
        raise DataContractError(f"{key}: {e}") from None
    entry = {
        "site": site,
        "report": rep,
        "window_start": w[0].isoformat() if w else None,
        "window_end": w[1].isoformat() if w else None,
        "rows": rows,
        "sha256": sha,
        "bytes": n,
        "downloaded_at": ctx.clock().astimezone(timezone.utc).isoformat(timespec="seconds"),
        "file": rel,
        "pull_id": ctx.pull_id or None,
        "delta": ctx.delta,
    }
    if ctx.store.r2:
        ctx.store.r2.put_file(rel, part, sha)
    final = (ctx.store.out_dir or ctx.staging) / rel  # R2 runs: kept in the gj_run_ folder for this run's M1 only
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(part, final)
    ctx.store.record(key, entry)
    return entry


def run_live(
    ctx: Ctx, admin_factory: Callable[[str], Admin], items: list, sites: list[str]
) -> int:
    deferred = 0
    for site in sites:
        todo = [
            it
            for it in items
            if it[0] == site and not ctx.store.is_done(ctx.key(*it))
        ]
        skipped = sum(1 for it in items if it[0] == site) - len(todo)
        if skipped:
            ctx.out.say(
                f"{site}: {skipped} window(s) already in the manifest with a matching hash: skipped"
            )
        if not todo:
            continue
        admin = admin_factory(site)
        try:
            landing = admin.login()
            admin.reports_page(landing)
            # the admin's counters sit on the landing menu ("Site Applications (24,321)", 27 Nov), not only on the
            # Download Reports page: read both (2026-12-03); the reports page wins where both match
            tot = {**admin_totals_from(landing, ctx.cfg, site), **admin_totals_from(admin.page_html, ctx.cfg, site)}
            if tot:
                ctx.store.manifest["admin_totals"].setdefault(site, {}).update(tot)
                ctx.store.save()
            for _, rep, w in todo:
                if not quiet_ok(ctx.cfg["reports"][rep], ctx.clock(), ctx.margin_min):
                    deferred += 1
                    continue
                e = download_one(ctx, admin, site, rep, w)
                ctx.out.say(
                    f"{ctx.key(site, rep, w)}: {e['rows']} rows, {e['bytes']} bytes, sha256 {e['sha256'][:12]}"
                )
        except NeedsLoginCode:
            pending = [ctx.key(*it) for it in items if not ctx.store.is_done(ctx.key(*it))]
            ctx.store.checkpoint(
                {
                    "status": "needs_login_code",
                    "site": site,
                    "pull_id": ctx.pull_id,
                    "delta": ctx.delta,
                    "refresh": sorted(ctx.refresh),
                    "at": ctx.clock().astimezone(timezone.utc).isoformat(timespec="seconds"),
                    "pending": pending,
                }
            )
            raise
    if deferred:
        ctx.out.say(
            f"INCOMPLETE: {deferred} profile window(s) deferred: 'Members profile data' runs only outside "
            f"09:00-17:00 UTC; run again after 17:00 UTC"
        )
    ctx.store.checkpoint(
        {
            "status": "complete" if not deferred else "deferred",
            "site": ",".join(sites),
            "pull_id": ctx.pull_id,
            "delta": ctx.delta,
            "refresh": sorted(ctx.refresh),
            "at": ctx.clock().astimezone(timezone.utc).isoformat(timespec="seconds"),
            "pending": [],
        }
    )
    return deferred


# --------------------------------------------------------------------------- reconcile helpers

CROSS_CHECKS = (  # (name, source report, numeric column summed, target report): measured from the reports' own counts
    ("recruiters.NoJobs_vs_jobs_rows", "recruiters", "NoJobs", "jobs"),
    ("jobs.NoApplications_vs_applications_rows", "jobs", "NoApplications", "applications"),
)
CROSS_PASS, CROSS_WARN = 0.005, 0.02  # exec panel M-R7: within 0.5% pass, 0.5-2% warn, > 2% fail


def _records(path: Path) -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(decode(path.read_bytes()))))
    return (rows[0], rows[1:]) if rows else ([], [])


def distinct_rows(ctx: Ctx, active: list[dict], id_column: str | None) -> tuple[int | None, dict[str, dict]]:
    """Distinct source records across the active entries (overlapping windows never double count): by the report's
    stable id column, else the whole row. Returns (count, {id: row dict}) or (None, {}) when a file is not local."""
    base = ctx.store.out_dir or (ctx.staging if ctx.store.r2 else None)
    if base is None:
        return None, {}
    seen: dict[str, dict] = {}
    for e in sorted(active, key=lambda x: x["downloaded_at"]):
        p = base / e["file"]
        if not p.is_file() and ctx.store.r2 and not ctx.store.out_dir:  # DPA 8.2: fetched into the run folder only
            body = ctx.store.r2.get_bytes(e["file"])
            if body is not None and hashlib.sha256(body).hexdigest() == e["sha256"]:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(body)
        if not p.is_file():
            return None, {}
        hdr, rows = _records(p)
        idx = hdr.index(id_column) if id_column and id_column in hdr else None
        occ: Counter = Counter()
        for r in rows:
            if not any(c.strip() for c in r):
                continue
            if idx is not None and idx < len(r) and r[idx].strip():
                k = r[idx].strip()
            else:  # no stable id: the n-th copy of a row within ONE file is its own record (2026-12-03: UK has two
                # identical applications that Jobs.NoApplications counts as 2); the same copy in an overlapping
                # window still collapses, so the count is the per-file maximum of each row, never a sum
                whole = "\x1f".join(r)
                occ[whole] += 1
                k = f"{whole}\x1e{occ[whole]}"
            seen[k] = dict(zip(hdr, r))  # a later pull of the same id wins
    return len(seen), seen


def _sum_col(rows: dict[str, dict], col: str) -> int | None:
    tot = 0
    for r in rows.values():
        v = (r.get(col) or "").strip().replace(",", "")
        if v == "":
            continue
        if not re.fullmatch(r"\d+", v):
            return None  # an unreadable count: the cross-check is UNMEASURED, never a guess
        tot += int(v)
    return tot


# Recruiters.NoJobs is not a lifetime count: on the live pull of 2026-11-27 no recruiter had fewer jobs downloaded
# than its NoJobs and 147 (ie) / 660 (uk) had more (expired and deleted jobs); the sum (1331 ie) is ~7% of the
# 19,260 distinct JobPKs. So it is graded as a floor per recruiter: MISMATCH only if some recruiter is short.
FLOOR_CHECKS = {
    "recruiters.NoJobs_vs_jobs_rows": ("ClientPK", "ClientFK")
}  # name: (parent id, child foreign key)


def _floor_grade(
    parents: dict[str, dict], children: dict[str, dict], col: str, pk: str, fk: str
) -> tuple[str, int | None]:
    if not children:
        return "UNMEASURED", None
    have: dict[str, int] = {}
    for c in children.values():
        k = (c.get(fk) or "").strip()
        have[k] = have.get(k, 0) + 1
    short = 0
    for p in parents.values():
        v = (p.get(col) or "").strip().replace(",", "")
        if not re.fullmatch(r"\d+", v or "0"):
            return "UNMEASURED", None
        if have.get((p.get(pk) or "").strip(), 0) < int(v or 0):
            short += 1
    # FLOOR_PASS, not MATCH (2026-11-28): it proves each recruiter has at least its stated jobs, not a total match
    return ("FLOOR_PASS" if short == 0 else "MISMATCH"), short


def _grade(got: int, want: int) -> str:
    if want == got:
        return "MATCH"
    rel = abs(got - want) / max(want, 1)
    return "MATCH" if rel <= CROSS_PASS else "WARN" if rel <= CROSS_WARN else "MISMATCH"


def reconcile(
    ctx: Ctx, items: list, sites: list[str], reports: list[str], manual: dict, accept_no_total: bool = False,
    live: bool = True,
) -> tuple[dict, bool]:
    """Distinct rows downloaded vs a source total: typed from the admin UI (--admin-totals) > the live admin page
    (total_regex) > a cross-check from the reports' own counts (CROSS_CHECKS). No total at all = UNMEASURED, which
    fails (exit 4) unless the operator passes --accept-no-total (recorded in the report). UNMEASURED is not PASS."""
    ents = ctx.store.manifest["entries"]
    live_tot = ctx.store.manifest.get("admin_totals", {})
    rows_out, bad = [], False
    seen_rows: dict[tuple[str, str], dict[str, dict]] = {}
    measured: dict[tuple[str, str], int] = {}
    for site in sites:
        for rep in reports:
            active = [
                e
                for k, e in ents.items()
                if e["site"] == site and e["report"] == rep and not e.get("superseded_by")
            ]
            got_windows = {(e["window_start"], e["window_end"]) for e in ents.values() if e["site"] == site and e["report"] == rep}
            planned = [it for it in items if it[0] == site and it[1] == rep]
            # live: this pull's own keys; offline (--reconcile, maybe another day): any pull of the same window
            done = sum(
                1
                for it in planned
                if ctx.key(*it) in ents
                or (not live and ((it[2][0].isoformat(), it[2][1].isoformat()) if it[2] else (None, None)) in got_windows)
            )
            distinct, recs = distinct_rows(ctx, active, ctx.cfg["reports"][rep].get("id_column"))
            total = distinct if distinct is not None else sum(e["rows"] for e in active)
            seen_rows[(site, rep)] = recs
            measured[(site, rep)] = total
            rows_out.append(
                {
                    "site": site,
                    "report": rep,
                    "windows_planned": len(planned),
                    "windows_done": done,
                    "rows": total,
                    "rows_downloaded": sum(e["rows"] for e in active),
                    "bytes": sum(e["bytes"] for e in active),
                    "admin_total": None,
                    "admin_total_source": None,
                    "delta": None,
                    "status": None,
                }
            )
    cross: list[dict] = []
    for site in sites:
        for name, src_rep, col, target in CROSS_CHECKS:
            if (site, src_rep) not in seen_rows or (site, target) not in measured:
                continue
            want = (
                _sum_col(seen_rows[(site, src_rep)], col)
                if seen_rows[(site, src_rep)]
                else None
            )
            got = measured[(site, target)]
            if name in FLOOR_CHECKS and want is not None:
                st, short = _floor_grade(
                    seen_rows[(site, src_rep)],
                    seen_rows.get((site, target)) or {},
                    col,
                    *FLOOR_CHECKS[name],
                )
                cross.append(
                    {
                        "site": site,
                        "check": name,
                        "expected": want,
                        "rows": got,
                        "status": st,
                        "rule": "floor per parent",
                        "parents_short": short,
                    }
                )
                continue
            st = "UNMEASURED" if want is None else _grade(got, want)
            cross.append(
                {
                    "site": site,
                    "check": name,
                    "expected": want,
                    "rows": got,
                    "status": st,
                }
            )
        reg = seen_rows.get((site, "candidates")) or {}
        if reg:
            n_cv = sum(1 for r in reg.values() if (r.get("HasCV") or "").strip().lower() in ("1", "true", "yes", "y"))
            cross.append({"site": site, "check": "candidates.HasCV (CV files expected in the CV drop)", "expected": n_cv,
                          "rows": None, "status": "INFO"})
    by_target = {(c["site"], c["check"].split("_vs_")[1].split("_rows")[0]): c for c in cross if "_vs_" in c["check"]}
    for r in rows_out:
        site, rep = r["site"], r["report"]
        admin_total, src = None, None
        for name, tot in (("typed", manual), ("admin_page", live_tot)):
            if tot.get(site, {}).get(rep) is not None:
                admin_total, src = int(tot[site][rep]), name
                break
        cc = by_target.get((site, rep))
        if admin_total is None and cc and cc["expected"] is not None:
            admin_total, src = cc["expected"], f"cross_check:{cc['check']}"
        r["admin_total"], r["admin_total_source"] = admin_total, src
        r["delta"] = None if admin_total is None else r["rows"] - admin_total
        if r["windows_done"] < r["windows_planned"]:
            status = "INCOMPLETE"
        elif admin_total is None:
            status = "UNMEASURED_ACCEPTED" if accept_no_total else "UNMEASURED"
        elif src.startswith("cross_check"):
            status = cc["status"]
        else:
            status = "MATCH" if admin_total == r["rows"] else "MISMATCH"
        r["status"] = status
        bad |= status in ("INCOMPLETE", "MISMATCH", "UNMEASURED")
    for c in cross:
        bad |= c["status"] == "MISMATCH"
    rep_obj = {
        "generated_at": ctx.clock()
        .astimezone(timezone.utc)
        .isoformat(timespec="seconds"),
        "metric": "M1",
        "lines": rows_out,
        "cross_checks": cross,
        "accept_no_total": bool(accept_no_total),
        "pull_id": ctx.pull_id or None,
        "verdict": "FAIL" if bad else "PASS",
    }
    md = [
        "# Strategies export reconciliation (M1)",
        "",
        f"Generated {rep_obj['generated_at']}. Distinct rows downloaded vs the admin's own totals (typed from the "
        "admin UI or read from the page), else a cross-check from the reports' own counts. UNMEASURED is not PASS.",
        "",
        "| Site | Report | Windows | Rows | Admin total | Delta | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows_out:
        md.append(
            f"| {r['site']} | {r['report']} | {r['windows_done']}/{r['windows_planned']} | {r['rows']} | "
            f"{'' if r['admin_total'] is None else r['admin_total']} | {'' if r['delta'] is None else r['delta']} | {r['status']} |"
        )
    if cross:
        md += ["", "| Site | Cross-check | Expected | Rows | Status |", "|---|---|---|---|---|"]
        md += [f"| {c['site']} | {c['check']} | {'' if c['expected'] is None else c['expected']} | "
               f"{'' if c['rows'] is None else c['rows']} | {c['status']} |" for c in cross]
    if accept_no_total:
        md += ["", "Operator passed --accept-no-total: UNMEASURED lines are accepted, not passed."]
    md += ["", f"Verdict: {rep_obj['verdict']}"]
    if ctx.store.out_dir:
        ctx.store.out_dir.mkdir(parents=True, exist_ok=True)
        (ctx.store.out_dir / "reconciliation.json").write_text(
            json.dumps(rep_obj, indent=1), encoding="utf-8"
        )
        (ctx.store.out_dir / "reconciliation.md").write_text(
            "\n".join(md) + "\n", encoding="utf-8"
        )
    if ctx.store.r2:
        ctx.store.r2.put_json("reconciliation.json", rep_obj)
    for r in rows_out:
        ctx.out.say(
            f"M1 {r['site']}/{r['report']}: {r['rows']} rows, admin {r['admin_total']}, {r['status']}"
        )
    return rep_obj, bad


EVIDENCE_LINE_KEYS = ("site", "report", "windows_planned", "windows_done", "rows", "rows_downloaded", "bytes",
                      "admin_total", "admin_total_source", "delta", "status")
EVIDENCE_CROSS_KEYS = ("site", "check", "expected", "rows", "status")
EVIDENCE_TOP_KEYS = ("generated_at", "metric", "accept_no_total", "pull_id", "verdict")


def write_evidence(rep_obj: dict, path: Path, source: str) -> Path:
    """Counts-only copy of the M1 reconciliation for the acceptance checklist (P16). Whitelisted keys only, and
    every value must be a number, bool, None or a short label, so no member data can reach the repo. `source` is
    "live" (a pull just ran) or "offline" (--reconcile of an existing run folder); P16 accepts live only."""

    def clean(src: dict, keys: tuple[str, ...]) -> dict:
        outd = {}
        for k in keys:
            v = src.get(k)
            if isinstance(v, str) and (len(v) > 120 or "@" in v):
                raise DataContractError(f"evidence field {k} is not a label; refusing to write it")
            if v is not None and not isinstance(v, (int, float, bool, str)):
                raise DataContractError(f"evidence field {k} is not a scalar; refusing to write it")
            outd[k] = v
        return outd

    if source not in ("live", "offline"):
        raise DataContractError(f"evidence source must be live or offline, not {source!r}")
    ev = clean(rep_obj, EVIDENCE_TOP_KEYS)
    ev["source"] = source
    ev["lines"] = [clean(r, EVIDENCE_LINE_KEYS) for r in rep_obj.get("lines", [])]
    ev["cross_checks"] = [clean(c, EVIDENCE_CROSS_KEYS) for c in rep_obj.get("cross_checks", [])]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(ev, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def discover(ctx: Ctx, admin: Admin) -> Path:
    landing = admin.login()
    url, html = admin.reports_page(landing)
    obj = {
        "site": admin.site,
        "landing": structure(parse_page(landing)),
        "reports_page_path": urlsplit(url).path,
        "reports_page": structure(parse_page(html)),
        "note": "Structure only: forms, field names, option labels, nav link paths. No values, no page text.",
    }
    p = ctx.store.out_dir / f"discover_{admin.site}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    f = obj["reports_page"]
    ctx.out.say(
        f"{admin.site}: discover saved {p.name}: {len(f['forms'])} form(s), "
        f"{sum(len(x['fields']) for x in f['forms'])} field(s), browser needed: {f['needs_browser_hint']}"
    )
    return p


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Strategies Download Reports -> GreenJobs storage (dry run by default)"
    )
    ap.add_argument(
        "--live",
        action="store_true",
        help="contact Strategies (default: offline plan only)",
    )
    ap.add_argument(
        "--discover",
        action="store_true",
        help="with --live: save the Download Reports page structure and stop",
    )
    ap.add_argument(
        "--reconcile",
        action="store_true",
        help="offline: rebuild the reconciliation report from the manifest",
    )
    ap.add_argument(
        "--out", help="local destination directory, outside any git checkout"
    )
    ap.add_argument(
        "--evidence",
        help="also write a counts-only copy of the reconciliation here (acceptance P16 reads "
        "qa/evidence/export_reconciliation.json)",
    )
    ap.add_argument(
        "--r2",
        action="store_true",
        help="also upload to R2 (env R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT|CLOUDFLARE_ACCOUNT_ID)",
    )
    ap.add_argument("--r2-prefix", default="strategies_export")
    ap.add_argument("--sites", default="ie,uk")
    ap.add_argument("--reports", default=",".join(REPORTS))
    ap.add_argument("--months", type=int, default=3)
    ap.add_argument("--since", help="YYYY-MM-DD (default: config earliest)")
    ap.add_argument("--until", help="YYYY-MM-DD (default: today UTC)")
    ap.add_argument("--pace", type=float, default=3.0, help="seconds between requests")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument(
        "--admin-totals",
        help="JSON {site: {report: total}} typed from the admin screens",
    )
    ap.add_argument(
        "--accept-no-total",
        action="store_true",
        help="operator accepts report lines with no admin total and no cross-check (UNMEASURED_ACCEPTED, recorded)",
    )
    ap.add_argument(
        "--refresh",
        default="",
        help="comma list of reports to pull again even if their windows are in the manifest (keys get @pull_id)",
    )
    ap.add_argument("--pull-id", help="names this pull (default: an interrupted pull's id, else today UTC)")
    ap.add_argument(
        "--delta-since",
        help="YYYY-MM-DD: one window [delta-since, until] per report, every report re-pulled (Wed/Thu/Fri/Sat deltas)",
    )
    ap.add_argument(
        "--code-file",
        help="file the operator writes the emailed login code into (read once, then deleted)",
    )
    ap.add_argument("--code-wait", type=int, default=600)
    ap.add_argument(
        "--via-origin",
        action="store_true",
        help="connect to each site's origin_host (Strategies) with Host: <board host>, TLS pinned to origin_pins",
    )
    ap.add_argument(
        "--pin-capture",
        action="store_true",
        help="while DNS still points at Strategies: store the board and origin leaf SHA-256 in the config, then stop",
    )
    ap.add_argument(
        "--profile-margin-min",
        type=int,
        default=15,
        help="no profile download starts this close to 09:00 UTC",
    )
    return ap.parse_args(argv)


def main(
    argv: list[str] | None = None,
    clock: Callable[[], datetime] | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> int:
    out = Out()
    clock = clock or (lambda: datetime.now(timezone.utc))
    sleeper = sleeper or time.sleep
    lock: RunLock | None = None
    try:
        a = parse_args(argv)
        cfg = load_config(Path(a.config))
        sites = [s.strip() for s in a.sites.split(",") if s.strip()]
        reports = [r.strip() for r in a.reports.split(",") if r.strip()]
        if not sites or any(s not in SITES or s not in cfg["sites"] for s in sites):
            raise Refusal(f"--sites must be from {SITES}")
        if not reports or any(
            r not in REPORTS or r not in cfg["reports"] for r in reports
        ):
            raise Refusal(f"--reports must be from {REPORTS}")
        if a.pin_capture:  # public certificates only: no credentials, no data, no destination needed
            return pin_capture(Path(a.config), cfg, sites, out, clock)
        if a.via_origin:
            for s in sites:
                if not cfg["sites"][s].get("origin_host") or not ((cfg.get("origin_pins") or {}).get(s) or {}).get(
                    "origin_leaf_sha256"
                ):
                    raise Refusal(f"{s}: --via-origin needs sites.{s}.origin_host and origin_pins.{s} (run --pin-capture)")
        if not a.out and not a.r2:
            raise Refusal(
                "give a destination: --out DIR (outside the repo) and/or --r2"
            )
        if a.live and not a.discover:  # DPA 8.1/8.2: live exports go straight to the Controller's R2, never to disk
            if a.out:
                raise Refusal("refused: --live writes to the Controller's R2 only; drop --out and use --r2 (DPA 8.2)")
            if not a.r2:
                raise Refusal("refused: --live needs --r2 (exports go straight to the Controller's R2, DPA 8.1)")
        out_dir = check_out_dir(a.out) if a.out else None
        if out_dir and not a.discover:  # offline --reconcile/plan: only inside this run's gj_run_ folder
            dpa_guard.require_run_path(out_dir, "--out (Strategies report CSVs)")
        if a.discover and not out_dir:
            raise Refusal("--discover needs --out")
        headers = load_expected_headers()
        for s in sites:
            for r in reports:
                expected_header(headers, s, cfg["reports"][r]["header_sheet"])
        now = clock()
        until = (
            date.fromisoformat(a.until)
            if a.until
            else now.astimezone(timezone.utc).date()
        )
        since = (
            date.fromisoformat(a.since)
            if a.since
            else date.fromisoformat(cfg.get("earliest", "2005-01-01"))
        )
        refresh = frozenset(r.strip() for r in a.refresh.split(",") if r.strip())
        if any(r not in REPORTS for r in refresh):
            raise Refusal(f"--refresh must be from {REPORTS}")
        delta = bool(a.delta_since)
        if delta:
            since = date.fromisoformat(a.delta_since)
            if since > until:
                raise Refusal("--delta-since is after --until")
            items = [
                (s_, r_, (since, until) if cfg["reports"][r_].get("dated", True) else None)
                for s_ in sites
                for r_ in reports
            ]
        else:
            items = plan(cfg, sites, reports, since, until, a.months)
        manual = (
            json.loads(Path(a.admin_totals).read_text(encoding="utf-8"))
            if a.admin_totals
            else {}
        )
        if a.pull_id and not PULL_ID_RE.match(a.pull_id):
            raise Refusal("--pull-id: letters, digits, '-', '_', '.' only (max 40)")

        if not a.live:  # offline: no network, no R2, no credentials read
            store = Store(out_dir, None)
            if out_dir:
                store.load()
            pull_id = a.pull_id or ((store.read_checkpoint() or {}).get("pull_id") if out_dir else None) or now.astimezone(timezone.utc).date().isoformat()
            octx = Ctx(cfg, out, store, headers, clock, a.profile_margin_min, out_dir or Path("."), pull_id, refresh, delta)
            done = sum(
                1 for it in items if octx.key(*it) in store.manifest["entries"]
            )
            for s in sites:
                env = cfg["sites"][s]
                have = all(os.environ.get(env[k]) for k in ("user_env", "pass_env"))
                out.say(
                    f"{s}: credentials env {env['user_env']}/{env['pass_env']} {'set' if have else 'MISSING'}"
                )
            out.say(
                f"plan: {len(items)} window(s) over {len(sites)} site(s) x {len(reports)} report(s), "
                f"{done} already in the local manifest; config verified={cfg.get('verified', False)}"
            )
            if "profiles" in reports and not quiet_ok(
                cfg["reports"]["profiles"], now, a.profile_margin_min
            ):
                out.say("note: profiles would be deferred now (09:00-17:00 UTC)")
            if a.reconcile and out_dir:
                rep_obj, bad = reconcile(octx, items, sites, reports, manual, a.accept_no_total, live=False)
                if a.evidence:
                    out.say(f"evidence: {write_evidence(rep_obj, Path(a.evidence), 'offline')}")
                return EXIT_INCOMPLETE if bad else EXIT_OK
            out.say("dry run: nothing contacted (add --live to download)")
            return EXIT_OK

        if not a.discover:
            # DPA 1.4: no data download before both parties signed; before any network. --discover saves only the
            # page structure (forms, field names, options), never member data, so it may run before signature.
            dpa_guard.require_dpa_signed()
        if not a.discover and not cfg.get("verified"):
            raise Refusal(
                "config verified=false: run --live --discover, fix strategies_export_config.json, set verified=true"
            )
        if (
            not a.discover
            and reports == ["profiles"]
            and not quiet_ok(cfg["reports"]["profiles"], now, a.profile_margin_min)
        ):
            raise Refusal(
                "refused: 'Members profile data' runs only outside 09:00-17:00 UTC (and not in the "
                f"{a.profile_margin_min} min before 09:00)"
            )
        r2 = R2.from_env(a.r2_prefix, out) if a.r2 else None
        lock = RunLock(out_dir / ".pull.lock" if out_dir else Path(tempfile.gettempdir())
                       / f"gj_export_{hashlib.sha256(str(a.r2_prefix).encode()).hexdigest()[:12]}.lock")
        lock.acquire()
        store = Store(out_dir, r2)
        store.load()
        cp = store.read_checkpoint() or {}
        pull_id = a.pull_id or (cp.get("pull_id") if cp.get("status") == "needs_login_code" else None) \
            or now.astimezone(timezone.utc).date().isoformat()
        if cp.get("status") == "needs_login_code":
            out.say(f"resuming pull {pull_id}: {len(cp.get('pending') or [])} window(s) were left at the code stop")
        code_file = Path(a.code_file).expanduser().resolve() if a.code_file else None
        if code_file and _within(code_file, REPO_ROOT.resolve()):
            raise Refusal("refused: --code-file must live outside the repo")

        def factory(site: str) -> Admin:
            return Admin(site, cfg, out, a.pace, sleeper, code_file, a.code_wait, a.via_origin)

        with dpa_guard.RunDir() as td:  # DPA 8.2: deleted on success, failure, exception and Ctrl-C; logged
            staging = td  # the gj_run_ folder: the only local place a live CSV ever touches
            ctx = Ctx(cfg, out, store, headers, clock, a.profile_margin_min, staging, pull_id, refresh, delta)
            if a.discover:
                for s in sites:
                    discover(ctx, factory(s))
                return EXIT_OK
            deferred = run_live(ctx, factory, items, sites)
            rep_obj, bad = reconcile(ctx, items, sites, reports, manual, a.accept_no_total)
        if a.evidence:
            out.say(f"evidence: {write_evidence(rep_obj, Path(a.evidence), 'live')}")
        if deferred or bad:
            out.say("INCOMPLETE: see reconciliation (exit 4)")
            return EXIT_INCOMPLETE
        out.say("done")
        return EXIT_OK
    except (Refusal, dpa_guard.DpaRefusal) as e:
        out.say(str(e))
        return EXIT_USAGE
    except DataContractError as e:
        out.say(f"FAIL (data contract): {e}")
        return EXIT_DATA
    except PinMismatch as e:
        out.alert(f"FAIL (origin pin): {e}")
        return EXIT_DATA
    except TransportError as e:
        out.say(f"FAIL (transport): {e}")
        return EXIT_TRANSPORT
    except NeedsLoginCode as e:
        out.alert(
            f"{e.site}: STOPPED: a new emailed login code was needed and none arrived. Checkpoint written; put the "
            "code in the --code-file and re-run the same command to resume (exit 6)"
        )
        return EXIT_NEEDS_CODE
    finally:
        if lock is not None:
            lock.release()


if __name__ == "__main__":
    sys.exit(main())
