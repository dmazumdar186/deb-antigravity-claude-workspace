"""Set up and load the Instantly campaign "DM_Jacob Tyler" from a partner-approved referral email batch.

description: Parses the partner-approved batch email (N sections of Email 1 + five-day follow-up), finds and
             verifies each prospect's address (JT campaigns -> LeadOcean -> Reoon), gates every domain against
             Instantly's send log and blocklist, picks 2 warm idle inboxes, then creates/updates a PAUSED campaign
             and upserts leads with custom variables. Dry run by default; nothing writes to Instantly without --live.
inputs: subcommand count-check (--email F --expect N [--waiver "<operator's words>"]), plan, seed, seed-pass, apply, activate, status or holiday; plan: --input (Instantly thread JSON)
        or --input-text (plain-text batch), --email-id, --sequence v1|v2, --sectors JSON, --domains JSON,
        --emails JSON, --release N,N, --accounts, --verify, --max-reoon, --leadocean, --max-leadocean-rows;
        seed: --plan --live [--activate]; seed-pass: --plan --received FILE;
        apply: --plan FILE --live (refused until seed-pass PASS for that plan) [--take-from-drafts] [v2: --confirm-go,
        --skip-new, --no-reactivate]; activate: --live --confirm-go "<partner's go>"; status (read-only); env INSTANTLY_API_KEY,
        LEADOCEAN_API_KEY (optional), REOON_API_KEY/REOON_TOKEN (--verify), GMAIL_SMTP_USER (seed lead).
outputs: stdout report; .tmp/jt_campaign/plan_<date>.json; .tmp/jt_campaign/ledger.jsonl (spend rows) and
         .tmp/reoon_ledger.jsonl; .tmp/jt_campaign/go_log.jsonl (activate, v2 apply). --live: POST/PATCH
         /api/v2/campaigns, /custom-tags, /custom-tags/toggle-resource, /leads, PATCH /leads/{id}, DELETE /leads/{id}
         (--take-from-drafts, never-emailed draft leads only);
         /campaigns/{id}/activate|pause.

Usage:
    python3 execution/gtm_client_workflows/jt_campaign.py plan [--input F] [--verify] [--domains '{"6":"x.com"}']
    python3 execution/gtm_client_workflows/jt_campaign.py count-check --email batch.txt --expect 10  # before Les
    python3 execution/gtm_client_workflows/jt_campaign.py plan --sequence v2 --input-text batch.txt [--verify]
    python3 execution/gtm_client_workflows/jt_campaign.py status                 # live sequence + lead stepIDs
    python3 execution/gtm_client_workflows/jt_campaign.py seed --plan P --live --activate   # seed-only 24/7 twin
    python3 execution/gtm_client_workflows/jt_campaign.py seed-pass --plan P --received received_body.txt
    python3 execution/gtm_client_workflows/jt_campaign.py apply --plan .tmp/jt_campaign/plan_2026-11-30.json --live
    python3 execution/gtm_client_workflows/jt_campaign.py activate --live --confirm-go "go - Les, 30 Nov"
    python3 execution/gtm_client_workflows/jt_campaign.py holiday [--live]     # pause 24 Dec-1 Jan, resume after

See also: directives/gtm_client_workflows/jt_campaign.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import hashlib
import html
import io
import json
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # dotenv is optional in cloud; env vars are already set there
    pass

from execution.infrastructure.instantly_oneoff_send import to_html
from execution.lead_sourcing import reoon_verify as reoon

API = "https://api.instantly.ai/api/v2"
UA = "Mozilla/5.0 (X11; Linux x86_64) jt-campaign/1.0"
OUT = ROOT / ".tmp" / "jt_campaign"
LEDGER = OUT / "ledger.jsonl"
GO_LOG = OUT / "go_log.jsonl"
SEED_PASS = OUT / "seed_pass.json"
WAIVERS = OUT / "count_waivers.jsonl"
DEFAULT_INPUT = ROOT / ".tmp" / "instantly_threads" / "jacobtyler.com.json"
DEFAULT_EMAIL_ID = "01a22790-4e57-799b-82f7-efa0d95e907f"
CAMPAIGN = "DM_Jacob Tyler"
SEED_CAMPAIGN = "DM_Jacob Tyler - seed"
SOURCE_TAG = "Deb_Oct 6 26"
LIVE_TAG = "Deb_JT_live"
JT_PREFIX = "JT -"
TZ = "America/Chicago"
START_DATE = "2026-12-01"
HOLIDAY = ((12, 24), (1, 1))  # inclusive, month/day, America/Chicago
SEED_ENV = "GMAIL_SMTP_USER"
EXCLUDED_DOMAINS = {
    "jacobtyler.com",
    "prodcrafttech.com",
    "prodcraft.ai",
    "aiprodcraft.com",
}
TLDS = r"com|net|org|io|co|us|bank|health|ai|biz|med|bio|tech|info"
DOMAIN_RE = re.compile(
    rf"\b((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:{TLDS}))\b", re.IGNORECASE
)
SEP_RE = re.compile(r"^~{5,}[ \t]*$", re.MULTILINE)
HEAD_RE = re.compile(r"^(\d+)\.\s+(.+?)\s+\(([^)]+)\)(?:\s*-\s*new)?\s*$")
QUOTE_HTML = (
    r"<div[^>]*class=\"[^\"]*reply-timestamp-box",
    r"<blockquote",
    r"<div[^>]*class=\"[^\"]*gmail_quote",
)
QUOTE_LINE = re.compile(r"^On .{5,120}wrote:\s*$")
READ_POSTS = {"/leads/list"}
WARMUP_MIN = 90
SENIORITY = ["owner", "founder", "c_suite", "partner", "vp"]
MAX_PAGES = 50
# Instantly campaign status: 0 draft, 1 active, 2 paused, 3 completed
DRAFT, ACTIVE = 0, 1
# Seconds between read-back retries when an added lead is not yet listed (Instantly can lag a write briefly).
READBACK_WAITS = (2.0, 5.0)


# ----------------------------------------------------------------------------- parsing
def html_to_text(markup: str) -> str:
    """HTML -> text, normalising only line breaks: each <div> is a line, <div><br /></div> a blank line.
    Everything from the quoted thread (reply header / blockquote) onward is dropped."""
    m = re.search(r"<body[^>]*>(.*)</body>", markup, re.DOTALL | re.IGNORECASE)
    b = m.group(1) if m else markup
    for pat in QUOTE_HTML:
        q = re.search(pat, b, re.IGNORECASE)
        if q:
            b = b[: q.start()]
    b = re.sub(r"<br\s*/?>\s*(?=</div>)", "", b, flags=re.IGNORECASE)
    b = re.sub(r"<br\s*/?>", "\n", b, flags=re.IGNORECASE)
    b = re.sub(r"</div>", "\n", b, flags=re.IGNORECASE)
    b = re.sub(r"<[^>]+>", "", b)
    return html.unescape(b)


def _trim(lines: list[str]) -> str:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(lines)


def parse_sections(text: str, expect: int = 10) -> list[dict[str, Any]]:
    """Split on the ~~~~ separator lines; each section is `N. COMPANY (City)`, `Email 1`, `Subject: ...`,
    body, `Follow-up, five days later`, body. Fails loud unless exactly `expect` complete sections parse.
    """
    parts = SEP_RE.split(text)[1:]
    out, errors = [], []
    for i, sec in enumerate(parts, 1):
        lines = sec.split("\n")
        idx = [j for j, line in enumerate(lines) if line.strip()]
        head = HEAD_RE.match(lines[idx[0]].strip()) if idx else None
        try:
            e1 = next(j for j, line in enumerate(lines) if line.strip() == "Email 1")
            sj = next(
                j for j in range(e1 + 1, len(lines)) if lines[j].startswith("Subject:")
            )
            fu = next(
                j
                for j in range(sj + 1, len(lines))
                if lines[j].strip().lower().startswith("follow-up, five days")
            )
        except StopIteration:
            errors.append(
                f"section {i}: missing 'Email 1' / 'Subject:' / 'Follow-up, five days later'"
            )
            continue
        tail = lines[fu + 1 :]
        cut = next(
            (j for j, line in enumerate(tail) if QUOTE_LINE.match(line)), len(tail)
        )
        body_1, body_2 = _trim(lines[sj + 1 : fu]), _trim(tail[:cut])
        subject = lines[sj][len("Subject:") :].strip()
        salute = body_1.split("\n", 1)[0].strip()
        if not head:
            errors.append(
                f"section {i}: header not 'N. COMPANY (City)': {lines[idx[0]][:80] if idx else ''!r}"
            )
            continue
        if not (subject and body_1 and body_2 and salute.endswith(",")):
            errors.append(
                f"section {i}: empty subject/body_1/body_2 or no salutation line"
            )
            continue
        out.append(
            {
                "n": int(head.group(1)),
                "company": head.group(2).strip(),
                "city": head.group(3).strip(),
                "first_name": salute[:-1].strip(),
                "subject_1": subject,
                "body_1": body_1,
                "body_2": body_2,
            }
        )
    if errors or len(out) != expect:
        raise SystemExit(
            f"PARSE FAILED: found {len(out)} complete sections, expected {expect}. "
            + " | ".join(errors)
        )
    return out


def count_sections(text: str) -> tuple[list[str], list[str]]:
    """Company sections in a batch email (an `N. COMPANY (City)` header opening a ~~~~-separated part).
    Returns (unique headers in order, duplicate headers). Quoted thread text is ignored."""
    if re.search(r"<(html|body|div|br|p)\b", text, re.IGNORECASE):
        text = html_to_text(text)
    lines = text.split("\n")
    cut = next((i for i, line in enumerate(lines) if QUOTE_LINE.match(line)), len(lines))
    seen: dict[str, None] = {}
    dupes: list[str] = []
    for part in SEP_RE.split("\n".join(lines[:cut])):
        first = next((line.strip() for line in part.split("\n") if line.strip()), "")
        head = HEAD_RE.match(first)
        if not head:
            continue
        key = f"{head.group(2).strip().upper()} ({head.group(3).strip()})"
        if key in seen:
            dupes.append(key)
        else:
            seen[key] = None
    return list(seen), dupes


def count_check(text: str, expect: int, waiver: str = "") -> dict[str, Any]:
    """Promised-count gate (brain lesson promised-count-client-met-items-still): the batch email must hold exactly
    `expect` distinct company sections (floor and ceiling). Otherwise FAIL, unless the operator's words waive it."""
    heads, dupes = count_sections(text)
    ok = len(heads) == expect
    result = "PASS" if ok else ("WAIVED" if waiver.strip() else "FAIL")
    return {"result": result, "found": len(heads), "expect": expect, "sections": heads, "duplicates": dupes,
            "waiver": "" if ok else waiver.strip()}


def cmd_count_check(a: argparse.Namespace) -> dict:
    if a.expect < 1:
        raise SystemExit("--expect must be >= 1")
    text = Path(a.email).read_text(encoding="utf-8", errors="replace")
    if a.if_batch and not SEP_RE.search(html_to_text(text) if "<" in text else text):
        print("count-check N/A: no ~~~~ section separators, not a batch email")
        return {"result": "N/A"}
    rec = count_check(text, a.expect, a.waiver)
    print(f"count-check {rec['result']}: {rec['found']} company sections, promised {rec['expect']}")
    for h in rec["sections"]:
        print(f"  {h}")
    for d in rec["duplicates"]:
        print(f"  duplicate (not counted): {d}")
    if rec["result"] == "WAIVED":
        OUT.mkdir(parents=True, exist_ok=True)
        row = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "email": str(a.email),
               "found": rec["found"], "expect": rec["expect"], "waiver": rec["waiver"]}
        with WAIVERS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"  operator waiver logged to {WAIVERS.name}: {rec['waiver']!r}")
    if rec["result"] == "FAIL":
        print(f"  refill to {rec['expect']} with newly verified prospects "
              f"(execution/gtm_icp_filters/jt_trigger_candidates.py), or pass --waiver \"<operator's exact words>\"")
        raise SystemExit(1)
    return rec


def load_email_html(path: Path, email_id: str) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    for e in data.get("emails", []):
        if e.get("id") == email_id:
            body = e.get("body") or {}
            return body.get("html") or html.escape(body.get("text") or "").replace(
                "\n", "<br>"
            )
    raise SystemExit(f"email {email_id} not found in {path}")


# ----------------------------------------------------------------------------- sequence v2 (2026-12-06)
# Operator 2026-12-06: only the personalization line is per lead; the rest is the shared spintaxed template in
# jt_copy_v2.py. The per-lead line is the batch copy's "Congratulations on ... I noticed ..." paragraph.
PERS_START = re.compile(r"^Congratulations\b")
# A trailing ", so <reader> ... can't/sees ..." clause is an inference about the prospect's site, not an
# observation (brain: one observation, no jabs). It is cut; the observation before it stays word for word.
SO_CLAUSE = re.compile(r",\s+so\s+(?:a|an|the|any)\s+[^.]*\.\s*$")


def extract_personalization(body_1: str) -> str:
    """The trigger + site-gap paragraph (first paragraph after the salutation), house-voice cased:
    'Congratulations' -> 'congratulations', ' I noticed' -> ' i noticed'. Fails loud if it is not there.
    """
    paras = [p.strip() for p in re.split(r"\n\s*\n", body_1) if p.strip()]
    para = next((p for p in paras[1:] if PERS_START.match(p)), "")
    if not para:
        raise SystemExit(
            f"PERSONALIZATION NOT FOUND: no paragraph starting 'Congratulations' in: {body_1[:120]!r}"
        )
    para = " ".join(para.split())
    para = SO_CLAUSE.sub(".", para)
    para = "c" + para[1:]
    return re.sub(r"(?<=[.!] )I (noticed|saw)\b", r"i \1", para)


def v2_fields(sec: dict[str, Any], sector_override: str = "") -> dict[str, Any]:
    """Section + sector, personalization, jt_proof, jt_second_proof (the v2 per-lead variables)."""
    from execution.gtm_client_workflows import jt_copy_v2 as v2

    text = "\n".join((sec["subject_1"], sec["body_1"], sec["body_2"]))
    sec_name = sector_override or v2.sector(text)
    if sec_name not in v2.PROOFS:
        raise SystemExit(f"unknown sector {sec_name!r} for {sec['company']}")
    p1, p2 = v2.PROOFS[sec_name]
    return {
        **sec,
        "sector": sec_name,
        "personalization": extract_personalization(sec["body_1"]),
        "jt_proof": p1,
        "jt_second_proof": p2,
    }


ONE_MORE = re.compile(r"One more on Jacob Tyler:\s*(.+?)\s*(?:\n|$)")


def inflight_proof_2(payload: dict) -> str:
    """For a lead that already got the old step 1: its approved second proof, taken from its own old body_2
    ("One more on Jacob Tyler: X" -> "x"), so the v2 bump repeats nothing it was already told. '' if absent.
    """
    body_2 = html_to_text(payload.get("body_2") or "")
    m = ONE_MORE.search(body_2)
    if not m:
        return ""
    return m.group(1).strip()


def extract_domain(sec: dict[str, Any]) -> str:
    """Most frequent site domain named in the subject and bodies (the 'on example.com' reference)."""
    hits = [
        d.lower().removeprefix("www.")
        for f in ("subject_1", "body_1", "body_2")
        for d in DOMAIN_RE.findall(sec[f])
    ]
    hits = [d for d in hits if d not in EXCLUDED_DOMAINS and "@" not in d]
    return Counter(hits).most_common(1)[0][0] if hits else ""


TITLES = {"dr", "mr", "ms", "mrs", "prof"}


def name_key(salutation: str) -> tuple[str, str]:
    """('first_name', 'val') for "Val"; ('last_name', 'chang') for "Dr. Chang" (titled salutations name the
    surname). Matching uses that one field only."""
    toks = [t for t in re.split(r"[\s.,]+", salutation.lower()) if t]
    if toks and toks[0] in TITLES:
        return "last_name", " ".join(toks[1:])
    return "first_name", " ".join(toks)


def candidates(
    rows: list[dict], domain: str, key: tuple[str, str], fields: dict[str, str]
) -> list[str]:
    """Distinct addresses @domain whose first (or, for titled salutations, last) name equals the key."""
    field, want = key
    out: list[str] = []
    for r in rows:
        em = (r.get(fields["email"]) or "").lower()
        if callable(fields.get("pick")):
            em = fields["pick"](r)
        if (
            em.endswith("@" + domain)
            and (r.get(fields[field]) or "").strip().lower() == want
            and em not in out
        ):
            out.append(em)
    return out


# ----------------------------------------------------------------------------- Instantly client
class WriteBlocked(RuntimeError):
    pass


class Instantly:
    """Thin v2 client. Every non-read call raises WriteBlocked unless live=True (sandbox by construction)."""

    def __init__(
        self, key: str, live: bool = False, session: Any = None, email_gap: float = 3.2
    ) -> None:
        self.live, self.email_gap = live, email_gap
        self.s = session or requests.Session()
        if hasattr(self.s, "headers"):
            self.s.headers.update({"Authorization": f"Bearer {key}", "User-Agent": UA})
        self.writes: list[tuple[str, str]] = []

    def req(self, method: str, path: str, **kw: Any) -> Any:
        is_write = method != "GET" and not (method == "POST" and path in READ_POSTS)
        if is_write:
            if not self.live:
                raise WriteBlocked(f"{method} {path} needs --live")
            self.writes.append((method, path))
        for attempt in range(5):
            try:
                r = self.s.request(method, f"{API}{path}", timeout=60, **kw)
            except requests.RequestException as e:
                if attempt == 4:
                    raise SystemExit(
                        f"Instantly {method} {path} failed: {e.__class__.__name__}"
                    ) from None
                time.sleep(2**attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 ** (attempt + 1))
                continue
            if r.status_code >= 400:
                raise SystemExit(
                    f"Instantly {method} {path} HTTP {r.status_code}: {r.text[:300]}"
                )
            return r.json() if r.content else {}
        raise SystemExit(f"Instantly {method} {path}: gave up after retries")

    def paged(
        self, path: str, params: dict | None = None, gap: float = 0.0
    ) -> list[dict]:
        items, after = [], None
        for _ in range(MAX_PAGES):
            p = dict(params or {}, limit=100)
            if after:
                p["starting_after"] = after
            d = self.req("GET", path, params=p)
            items += d.get("items", []) or []
            after = d.get("next_starting_after")
            if not after or not d.get("items"):
                return items
            time.sleep(gap)
        raise SystemExit(
            f"FAIL CLOSED: GET {path} still paging after {MAX_PAGES} pages"
        )

    def _lead_list(self, base: dict[str, Any], what: str) -> list[dict]:
        items, after = [], None
        for _ in range(MAX_PAGES):
            body: dict[str, Any] = {**base, "limit": 100}
            if after:
                body["starting_after"] = after
            d = self.req("POST", "/leads/list", json=body)
            items += d.get("items", []) or []
            after = d.get("next_starting_after")
            if not after or not d.get("items"):
                return items
        raise SystemExit(f"FAIL CLOSED: {what} still paging after {MAX_PAGES} pages")

    def leads(self, campaign_id: str) -> list[dict]:
        return self._lead_list({"campaign": campaign_id}, f"leads of {campaign_id}")

    def search_leads(self, email: str) -> list[dict]:
        """Every workspace lead whose address is exactly `email` (read-only POST /leads/list search, paged)."""
        em = email.lower()
        return [
            x
            for x in self._lead_list({"search": em}, f"lead search for @{em.split('@')[-1]}")
            if (x.get("email") or "").lower() == em
        ]

    def campaigns(self, search: str) -> list[dict]:
        return self.paged("/campaigns", {"search": search})

    def campaign_by_name(self, name: str) -> dict | None:
        found = [c for c in self.campaigns(name) if c.get("name") == name]
        if len(found) > 1:
            raise SystemExit(
                f"REFUSED: {len(found)} campaigns named {name!r}; merge them by hand first"
            )
        return found[0] if found else None

    def tag_id(self, label: str) -> str | None:
        return next(
            (t["id"] for t in self.paged("/custom-tags") if t.get("label") == label),
            None,
        )


# ----------------------------------------------------------------------------- gates
def _addresses(e: dict) -> list[str]:
    vals = [
        e.get("from_address_email"),
        e.get("to_address_email_list"),
        e.get("cc_address_email_list"),
        e.get("lead"),
        e.get("lead_email"),
    ]
    out: list[str] = []
    for v in vals:
        if isinstance(v, list):
            out += [str(x) for x in v]
        elif v:
            out += re.split(r"[,;\s]+", str(v))
    return [a.strip().lower() for a in out if "@" in a]


def send_log_hits(api: Instantly, domain: str) -> list[str]:
    """Every Instantly email (sent or received) with an address on `domain`, as evidence strings."""
    hits = []
    for e in api.paged("/emails", {"search": domain}, gap=api.email_gap):
        addrs = [a for a in _addresses(e) if a.endswith("@" + domain)]
        if addrs:
            hits.append(
                f"email {e.get('id')} {e.get('timestamp_email') or e.get('timestamp_created')} "
                f"campaign {e.get('campaign_id')} address {addrs[0]}"
            )
    return hits


def blocklist_hits(api: Instantly, domain: str, email: str = "") -> list[str]:
    items = api.paged("/block-lists-entries", {"search": domain})
    keys = {domain, email.lower()} - {""}
    return [
        f"blocklist entry {b.get('id')} value {b.get('bl_value')}"
        for b in items
        if (b.get("bl_value") or "").lower() in keys
    ]


# ----------------------------------------------------------------------------- lead placement
def lead_emailed(api: Instantly, lead: dict) -> list[str]:
    """Evidence that Instantly ever emailed this lead: its own contact fields or any /emails row to the address."""
    em = (lead.get("email") or "").lower()
    ev = []
    if lead.get("timestamp_last_contact"):
        ev.append(f"last contact {lead['timestamp_last_contact']}")
    if (lead.get("status_summary") or {}).get("lastStep"):
        ev.append("has a sent step")
    for e in api.paged("/emails", {"search": em}, gap=api.email_gap):
        if em in _addresses(e):
            ev.append(f"email {e.get('id')}")
    return ev


def lead_elsewhere(
    api: Instantly, email: str, target_id: str | None, names: dict | None = None
) -> list[dict]:
    """Where `email` already sits in the workspace outside campaign `target_id` (read-only). A lead in a DRAFT
    campaign that was never emailed is `stale_draft`: Instantly keeps it there and silently skips our add
    (2026-12-13, 4 of 7 dropped). Only a stale draft may be taken (deleted) with --take-from-drafts."""
    names = {} if names is None else names
    out = []
    for x in api.search_leads(email):
        cid = x.get("campaign") or x.get("campaign_id")
        if cid and cid == target_id:
            continue
        if not cid:
            out.append(
                {
                    "lead_id": x.get("id"),
                    "campaign_id": None,
                    "campaign": "(no campaign)",
                    "status": None,
                    "emailed": [],
                    "stale_draft": False,
                    "label": "in_workspace:(no campaign)",
                }
            )
            continue
        if cid not in names:
            names[cid] = api.req("GET", f"/campaigns/{cid}") or {}
        c = names[cid]
        name, st = c.get("name") or cid, c.get("status")
        ev = lead_emailed(api, x) if st == DRAFT else []
        stale = st == DRAFT and not ev
        out.append(
            {
                "lead_id": x.get("id"),
                "campaign_id": cid,
                "campaign": name,
                "status": st,
                "emailed": ev,
                "stale_draft": stale,
                "label": f"in_draft:{name}"
                if stale
                else f"in_campaign:{name} (status {st}{', emailed' if ev else ''})",
            }
        )
    return out


def draft_precheck(
    api: Instantly, rows: list[dict], target_id: str | None
) -> dict[str, list[dict]]:
    """Read-only: for each READY row, every other campaign its address already sits in."""
    names: dict = {}
    out = {}
    for r in rows:
        hits = lead_elsewhere(api, r["email"], target_id, names)
        if hits:
            out[r["email"].lower()] = hits
    return out


def precheck_labels(found: dict[str, list[dict]]) -> dict[str, list[str]]:
    return {e.split("@")[-1]: [h["label"] for h in hs] for e, hs in found.items()}


def refuse_stale_drafts(found: dict[str, list[dict]], take: bool) -> None:
    stale = {
        e.split("@")[-1]: [h["label"] for h in hs if h["stale_draft"]]
        for e, hs in found.items()
        if any(h["stale_draft"] for h in hs)
    }
    if stale and not take:
        raise SystemExit(
            f"REFUSED before any write: {len(stale)} READY lead(s) sit in never-emailed draft campaigns, where "
            f"Instantly keeps them and silently skips the add: {stale}. Pass --take-from-drafts to delete only "
            "those draft leads first, or drop them from the plan"
        )


def take_from_drafts(api: Instantly, email: str, target_id: str, log: list[str]) -> int:
    """Delete `email` from never-emailed DRAFT campaigns only, re-checked right before each delete. A lead in a
    non-draft campaign, or one that was ever emailed, is never deleted."""
    n = 0
    for h in lead_elsewhere(api, email, target_id):
        if not (h["stale_draft"] and h["status"] == DRAFT and not h["emailed"]):
            continue
        api.req("DELETE", f"/leads/{h['lead_id']}")
        log.append(f"took @{email.split('@')[-1]} from draft {h['campaign']!r}")
        n += 1
    return n


def readback(
    api: Instantly, camp_id: str, posted: list[str], name: str, res: Counter
) -> list[dict]:
    """Read the campaign's leads back (paged) after the adds. `added` counts only addresses actually listed. Any
    posted address missing is a loud failure naming its domain and the campaign it really sits in; the caller
    has not activated yet, so the campaign is never activated with missing leads."""
    want = [e.lower() for e in posted]
    leads: list[dict] = []
    for wait in (*READBACK_WAITS, None):
        leads = api.leads(camp_id)
        have = {(x.get("email") or "").lower() for x in leads}
        missing = [e for e in want if e not in have]
        if not missing or wait is None:
            break
        time.sleep(wait)
    res["added"] = len(want) - len(missing)
    if not res["added"]:
        del res["added"]
    if missing:
        where = []
        for e in missing:
            hs = lead_elsewhere(api, e, camp_id)
            loc = (
                ", ".join(f"{h['campaign']!r} ({h['label']})" for h in hs)
                or "no campaign in the workspace"
            )
            where.append(f"@{e.split('@')[-1]} sits in {loc}")
        raise SystemExit(
            f"FAILED: read-back of {name!r}: {len(missing)} of {len(want)} added lead(s) missing "
            f"({len(want) - len(missing)} landed): {'; '.join(where)}. Campaign NOT activated"
        )
    return leads


# ----------------------------------------------------------------------------- inboxes
def choose_accounts(api: Instantly, n: int = 2) -> tuple[list[str], list[str]]:
    """Accounts tagged SOURCE_TAG, active, warmup on and score >= WARMUP_MIN, in no active campaign other than
    CAMPAIGN. Accounts already tagged LIVE_TAG are preferred so re-runs converge on the same pair.
    """
    src = api.tag_id(SOURCE_TAG)
    if not src:
        raise SystemExit(f"tag {SOURCE_TAG!r} not found in Instantly")
    live_tag = api.tag_id(LIVE_TAG)
    already = (
        {a["email"].lower() for a in api.paged("/accounts", {"tag_ids": live_tag})}
        if live_tag
        else set()
    )
    busy: dict[str, str] = {}
    for c in api.paged("/campaigns"):
        if c.get("status") != ACTIVE or c.get("name") in (CAMPAIGN, SEED_CAMPAIGN):
            continue
        for e in c.get("email_list") or []:
            busy[e.lower()] = c["name"]
        for t in c.get("email_tag_list") or []:
            for a in api.paged("/accounts", {"tag_ids": t}):
                busy[a["email"].lower()] = c["name"]
    ok, rejects = [], []
    for a in api.paged("/accounts", {"tag_ids": src}):
        em = a["email"].lower()
        why = []
        if a.get("status") != 1:
            why.append(f"status {a.get('status')}")
        if a.get("warmup_status") != 1:
            why.append(f"warmup_status {a.get('warmup_status')}")
        if (a.get("stat_warmup_score") or 0) < WARMUP_MIN:
            why.append(f"warmup score {a.get('stat_warmup_score')}")
        if a.get("setup_pending"):
            why.append("setup pending")
        if em in busy:
            why.append(f"in active campaign {busy[em]!r}")
        (rejects.append(f"{em}: " + "; ".join(why)) if why else ok.append(em))
    ok.sort(key=lambda e: (e not in already, e))
    if len(ok) < n:
        raise SystemExit(
            f"only {len(ok)} eligible inboxes under {SOURCE_TAG!r}; need {n}. Rejects: {rejects}"
        )
    return ok[:n], rejects


# ----------------------------------------------------------------------------- email finding
def jt_leads(api: Instantly) -> list[dict]:
    out = []
    for c in api.campaigns(JT_PREFIX):
        if c.get("name", "").startswith(JT_PREFIX):
            out += api.leads(c["id"])
    return out


JT_FIELDS = {"email": "email", "first_name": "first_name", "last_name": "last_name"}


class LeadOceanFinder:
    """LeadOcean by domain. Free count always; a domain-filtered export (bills plan rows) only with spend=True.
    Exports are cached per domain under .tmp/jt_campaign/leadocean/ so a re-run never re-bills.
    """

    def __init__(self, spend: bool, max_rows: int) -> None:
        self.spend, self.left, self.lo, self.billed = spend, max_rows, None, 0
        self.err = ""
        if os.environ.get("LEADOCEAN_API_KEY"):
            from execution.lead_sourcing import leadocean_leads as lol

            self.lol = lol
            self.lo = lol.LeadOcean()
        else:
            self.err = "LEADOCEAN_API_KEY not set"

    @staticmethod
    def filters(domain: str) -> dict[str, Any]:
        """Domain + work email + decision-maker seniority (the prospects are owners/CEOs/COOs), so an export
        bills a handful of senior rows, not the whole company."""
        return {"domain": [domain], "emailType": ["work"], "seniority": SENIORITY}

    def find(self, domain: str, key: tuple[str, str]) -> tuple[list[str], str]:
        """-> (candidate addresses matching the name key, evidence)."""
        email, ev = self._load(domain)
        if email is None:
            return [], ev
        rows = list(csv.DictReader(io.StringIO(email)))
        fields = {
            "email": "",
            "first_name": "profile_first_name",
            "last_name": "profile_last_name",
            "pick": lambda r: self.lol.pick_email(r)[0],
        }
        found = candidates(rows, domain, key, fields)
        return (
            found,
            f"leadocean: {len(found)} person(s) at domain match {key[0]}={key[1]!r}",
        )

    def _load(self, domain: str) -> tuple[str | None, str]:
        """Cached export text for the domain, or (None, why not)."""
        if not self.lo:
            return None, f"leadocean skipped: {self.err}"
        cache = OUT / "leadocean" / f"{domain}.csv"
        if not cache.exists():
            try:
                total = int(self.lo.count(self.filters(domain)).get("total") or 0)
            except RuntimeError as e:
                return None, f"leadocean count failed: {str(e)[:120]}"
            if not total:
                return None, "leadocean: 0 people with a work email at domain"
            if not self.spend:
                return (
                    None,
                    f"leadocean: {total} senior people at domain (export not run; pass --leadocean)",
                )
            if total > self.left:
                return None, (
                    f"leadocean: {total} senior people at domain > {self.left} rows left under "
                    "--max-leadocean-rows; raise it or pass the address via JT/--domains"
                )
            limit = total
            body = {
                "name": f"jt {domain} {dt.datetime.now(ZoneInfo(TZ)).date()}",
                "filters": self.filters(domain),
                "limit": limit,
                "columns": self.lol.EXPORT_COLUMNS,
                "caps": {"emails": 3},
            }
            try:
                job = self.lo.req("POST", "/v1/exports", body=body)["data"]
                for _ in range(60):
                    d = self.lo.req("GET", f"/v1/exports/{job['id']}")["data"]
                    if d.get("status") in ("done", "failed", "cancelled"):
                        break
                    time.sleep(5)
                if d.get("status") != "done":
                    return None, f"leadocean export {d.get('status')}"
                r = self.lo.req(
                    "GET", f"/v1/exports/{job['id']}/download", raw=True, timeout=180
                )
            except RuntimeError as e:
                return None, f"leadocean export failed: {str(e)[:120]}"
            self.left -= limit
            self.billed += int(d.get("billed") or limit)
            _ledger(
                {
                    "kind": "leadocean_export",
                    "domain": domain,
                    "rows_billed": int(d.get("billed") or limit),
                }
            )
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(r.text, encoding="utf-8")
        return cache.read_text(encoding="utf-8"), "leadocean cache"


class ReoonChecker:
    """Reoon power-mode verify via reoon_verify (shared cache = free re-checks). Spends only with spend=True,
    at most max_credits uncached addresses per run."""

    def __init__(
        self,
        spend: bool,
        max_credits: int,
        verify_fn: Callable | None = None,
        cache: dict | None = None,
    ) -> None:
        self.spend, self.left, self.used = spend, max_credits, 0
        self.verify_fn = verify_fn or reoon.verify_one
        self.cache = reoon.load_cache() if cache is None else cache

    def check(self, email: str) -> dict[str, Any]:
        if email in self.cache:
            res = self.cache[email]
            return {**res, "bucket": reoon.bucket(res), "source": "cache"}
        if not self.spend:
            return {
                "email": email,
                "bucket": "unverified",
                "source": "none (plan --verify spends 1 credit)",
            }
        if self.left < 1:
            return {
                "email": email,
                "bucket": "unverified",
                "source": "--max-reoon exhausted",
            }
        res = self.verify_fn(email, reoon.api_key())
        self.left -= 1
        self.used += 1
        if res.get("status") != "error":
            self.cache[email] = res
            reoon.CACHE.parent.mkdir(parents=True, exist_ok=True)
            with open(reoon.CACHE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(res) + "\n")
        return {
            **res,
            "bucket": reoon.bucket(res) if res.get("status") != "error" else "error",
            "source": "reoon",
        }


def _ledger(row: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    row = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "tool": "jt_campaign",
        **row,
    }
    with open(LEDGER, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


# ----------------------------------------------------------------------------- plan
def _held(row: dict, reason: str, evidence: list[str]) -> None:
    row.update(status="held", reason=reason, evidence=evidence)


# Holds an operator release may NOT lift: no address, or a double-send / blocklist / duplicate risk.
UNRELEASABLE = {
    "no_domain",
    "not_found",
    "ambiguous_name",
    "prior_send",
    "blocklist",
    "duplicate_email",
}


def build_plan(
    api: Instantly,
    sections: list[dict],
    domains: dict[str, str],
    accounts: list[str] | None,
    lo: Any,
    rv: ReoonChecker,
    emails: dict[str, str] | None = None,
    release: set[int] | None = None,
) -> dict[str, Any]:
    emails, release = emails or {}, release or set()
    if accounts:
        chosen, rejects = accounts, ["--accounts override: selection skipped"]
    else:
        chosen, rejects = choose_accounts(api)
    jt = jt_leads(api)
    rows: list[dict] = []
    seen: dict[str, int] = {}
    for s in sections:
        override = domains.get(str(s["n"])) or domains.get(s["company"])
        domain = (override or extract_domain(s)).lower().removeprefix("www.")
        key = name_key(s["first_name"])
        row = {
            **s,
            "domain": domain,
            "domain_source": "override" if override else "copy",
            "name_key": list(key),
            "email": "",
            "email_source": "",
            "find_log": [],
            "gates": {},
            "status": "held",
            "reason": "",
            "evidence": [],
        }
        rows.append(row)
        given = (emails.get(str(s["n"])) or "").strip().lower()
        if not domain and given:
            domain = row["domain"] = given.split("@")[-1]
        if not domain:
            _held(
                row, "no_domain", ["no site domain in subject/bodies; pass --domains"]
            )
            continue
        gate_domains = [domain]
        if given and not given.endswith("@" + domain):
            gate_domains.append(given.split("@")[-1])
        sent = [h for d in gate_domains for h in send_log_hits(api, d)]
        blocked = [h for d in gate_domains for h in blocklist_hits(api, d)]
        row["gates"] = {"send_log": sent, "blocklist": blocked}
        if given:
            found, src = [given], "operator"
            row["find_log"].append("address supplied by --emails")
        else:
            found, src = candidates(jt, domain, key, JT_FIELDS), "jt_campaign"
            row["find_log"].append(
                f"jt campaigns: {len(found)} lead(s) @{domain} with {key[0]}={key[1]!r}"
            )
            if not found:
                found, ev = (
                    lo.find(domain, key) if lo else ([], "leadocean not configured")
                )
                src = "leadocean"
                row["find_log"].append(ev)
        if len(found) == 1:
            row.update(email=found[0], email_source=src)
        if sent:
            _held(row, "prior_send", sent)
        elif blocked:
            _held(row, "blocklist", blocked)
        elif len(found) > 1:
            _held(
                row,
                "ambiguous_name",
                [f"{len(found)} candidates ({src}): {', '.join(found)}"],
            )
        elif not found:
            _held(row, "not_found", row["find_log"])
        elif row["email"] in seen:
            _held(
                row,
                "duplicate_email",
                [f"same address as section {seen[row['email']]}"],
            )
        elif bl2 := blocklist_hits(api, row["email"].split("@")[-1], row["email"]):
            _held(row, "blocklist", bl2)
        else:
            v = rv.check(row["email"])
            row["reoon"] = {
                k: v.get(k)
                for k in ("status", "score", "catch_all", "safe", "bucket", "source")
            }
            if v["bucket"] == "main":
                row.update(status="ready", reason="verified")
            else:
                reason = {
                    "catchall": "catch_all",
                    "unverified": "unverified",
                    "error": "reoon_error",
                }.get(v["bucket"], "invalid")
                ev = (
                    f"reoon status {v.get('status')} score {v.get('score')} "
                    f"catch_all {v.get('catch_all')} ({v.get('source')})"
                )
                _held(row, reason, [ev])
        if row["email"]:
            seen.setdefault(row["email"], s["n"])
        if s["n"] in release and row["status"] == "held":
            if row["email"] and row["reason"] not in UNRELEASABLE:
                row.update(
                    status="ready",
                    released_from=row["reason"],
                    reason="operator_release",
                )
            else:
                row["evidence"].append(
                    f"--release refused: hold {row['reason']!r} cannot be released"
                )
    if rv.used:
        reoon.append_ledger(
            {
                "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "src": "jt_campaign",
                "n_verified": rv.used,
                "n_errors": 0,
                "credits_est": rv.used,
            }
        )
        _ledger({"kind": "reoon_verify", "credits": rv.used})
    return {
        "campaign": CAMPAIGN,
        "created": dt.datetime.now(ZoneInfo(TZ)).isoformat(timespec="seconds"),
        "accounts": {"chosen": chosen, "rejects": rejects},
        "leads": rows,
        "released": sorted(release),
        "seed": {
            "env": SEED_ENV,
            "present": bool(os.environ.get(SEED_ENV)),
            "variables_from": sections[0]["n"],
        },
        "spend": {"reoon_credits": rv.used, "leadocean_rows": getattr(lo, "billed", 0)},
    }


def summarise(plan: dict) -> dict[str, Any]:
    leads = plan["leads"]
    return {
        "parsed": len(leads),
        "found_by_source": dict(Counter(r["email_source"] or "none" for r in leads)),
        "ready": sum(r["status"] == "ready" for r in leads),
        "held": dict(Counter(r["reason"] for r in leads if r["status"] != "ready")),
        "accounts": plan["accounts"]["chosen"],
        "seed_env_present": plan["seed"]["present"],
        "spend": plan["spend"],
    }


# ----------------------------------------------------------------------------- campaign
def steps_v1() -> list[dict]:
    return [
        {
            "type": "email",
            "delay": 5,
            "delay_unit": "days",
            "variants": [{"subject": "{{subject_1}}", "body": "{{body_1}}"}],
        },
        {
            "type": "email",
            "delay": 0,
            "delay_unit": "days",
            "variants": [{"subject": "", "body": "{{body_2}}"}],
        },
    ]


def steps_v2() -> list[dict]:
    """Shared spintaxed 3-step template (jt_copy_v2): step 1 has one variant per subject line, follow-ups have a
    blank subject so they thread under step 1."""
    from execution.gtm_client_workflows import jt_copy_v2 as v2

    d1, d2, d3 = v2.STEP_DELAYS
    return [
        {
            "type": "email",
            "delay": d1,
            "delay_unit": "days",
            "variants": [
                {"subject": s, "body": to_html(v2.STEP1)} for s in v2.SUBJECTS
            ],
        },
        {
            "type": "email",
            "delay": d2,
            "delay_unit": "days",
            "variants": [{"subject": "", "body": to_html(v2.STEP2)}],
        },
        {
            "type": "email",
            "delay": d3,
            "delay_unit": "days",
            "variants": [{"subject": "", "body": to_html(v2.STEP3)}],
        },
    ]


SEQUENCES = {"v1": steps_v1, "v2": steps_v2}
SEED_CAMPAIGNS = {"v1": SEED_CAMPAIGN, "v2": SEED_CAMPAIGN + " v2"}


def campaign_payload(
    accounts: list[str],
    daily_limit: int,
    name: str = CAMPAIGN,
    all_hours: bool = False,
    sequence: str = "v1",
) -> dict[str, Any]:
    """The approved spec. all_hours=True is the seed twin: same settings/steps, schedule 24/7."""
    steps = SEQUENCES[sequence]()
    days = {str(d): all_hours or 1 <= d <= 5 for d in range(7)}
    timing = (
        {"from": "00:00", "to": "23:59"}
        if all_hours
        else {"from": "09:00", "to": "13:00"}
    )
    start = (
        dt.datetime.now(ZoneInfo(TZ)).date().isoformat() if all_hours else START_DATE
    )
    return {
        "name": name,
        "sequences": [{"steps": steps}],
        "campaign_schedule": {
            "start_date": start,
            "schedules": [
                {
                    "name": "seed 24/7" if all_hours else "US Central mornings",
                    "timing": timing,
                    "days": days,
                    "timezone": TZ,
                }
            ],
        },
        "email_list": accounts,
        "daily_limit": daily_limit,
        "text_only": True,
        "first_email_text_only": True,
        "open_tracking": False,
        "link_tracking": False,
        "stop_on_reply": True,
        "stop_on_auto_reply": False,
        "stop_for_company": True,
        "insert_unsubscribe_header": True,
        "match_lead_esp": True,
        "prioritize_new_leads": True,
        "allow_risky_contacts": False,
    }


SETTINGS = (
    "daily_limit",
    "text_only",
    "open_tracking",
    "link_tracking",
    "stop_on_reply",
    "stop_on_auto_reply",
    "stop_for_company",
    "insert_unsubscribe_header",
    "match_lead_esp",
)


def _steps_sig(c: dict) -> list:
    try:
        return [
            (
                s.get("delay"),
                [(v.get("subject"), v.get("body")) for v in s.get("variants", [])],
            )
            for s in c["sequences"][0]["steps"]
        ]
    except (KeyError, IndexError, TypeError):
        return []


def lead_vars(row: dict, fmt: str, sequence: str = "v1") -> dict[str, str]:
    """Custom variables. v1: the partner-approved bodies. v2: the sector proofs only (inline in the template's
    <div> paragraphs, so html mode escapes &, < and > and adds no tags)."""
    if sequence == "v2":
        conv = (lambda t: html.escape(t, quote=False)) if fmt == "html" else str
        return {
            "jt_proof": conv(row["jt_proof"]),
            "jt_second_proof": conv(row["jt_second_proof"]),
        }
    conv = to_html if fmt == "html" else (lambda t: t)
    return {
        "subject_1": row["subject_1"],
        "body_1": conv(row["body_1"]),
        "body_2": conv(row["body_2"]),
    }


def lead_top(row: dict, fmt: str, sequence: str = "v1") -> dict[str, str]:
    """Standard lead fields. v2 puts the per-lead line in Instantly's built-in `personalization` field, which the
    template reads as {{personalization}} (the live leads' payload already mirrors that field).
    """
    if sequence != "v2":
        return {}
    conv = (lambda t: html.escape(t, quote=False)) if fmt == "html" else str
    return {"personalization": conv(row["personalization"])}


def upsert_campaign(api: Instantly, want: dict, log: list[str]) -> dict:
    name = want["name"]
    camp = api.campaign_by_name(name)
    if not camp:
        camp = api.req("POST", "/campaigns", json=want)
        log.append(f"campaign {name!r} created {camp.get('id')} (paused/draft)")
        return camp
    camp = api.req("GET", f"/campaigns/{camp['id']}")
    patch = {k: want[k] for k in SETTINGS if camp.get(k) != want[k]}
    if sorted(e.lower() for e in camp.get("email_list") or []) != sorted(
        want["email_list"]
    ):
        patch["email_list"] = want["email_list"]
    if _steps_sig(camp) != _steps_sig(want):
        if camp.get("status") == ACTIVE:
            raise SystemExit(
                f"REFUSED: {name!r} is active and its sequence differs; pause it first"
            )
        patch["sequences"] = want["sequences"]
    have_sched = camp.get("campaign_schedule") or {}
    if have_sched.get("schedules") != want["campaign_schedule"]["schedules"]:
        patch["campaign_schedule"] = {
            **want["campaign_schedule"],
            "start_date": have_sched.get("start_date")
            or want["campaign_schedule"]["start_date"],
        }
    if patch:
        api.req("PATCH", f"/campaigns/{camp['id']}", json=patch)
        log.append(f"campaign {name!r} {camp['id']} updated: {sorted(patch)}")
    else:
        log.append(
            f"campaign {name!r} {camp['id']} reused unchanged (status {camp.get('status')})"
        )
    return camp


def tag_accounts(api: Instantly, accounts: list[str], log: list[str]) -> None:
    tid = api.tag_id(LIVE_TAG)
    if not tid:
        tid = api.req(
            "POST",
            "/custom-tags",
            json={"label": LIVE_TAG, "description": "DM_Jacob Tyler inboxes"},
        )["id"]
        log.append(f"tag {LIVE_TAG} created")
    have = {a["email"].lower() for a in api.paged("/accounts", {"tag_ids": tid})}
    todo = [a for a in accounts if a not in have]
    if todo:
        api.req(
            "POST",
            "/custom-tags/toggle-resource",
            json={
                "tag_ids": [tid],
                "resource_ids": todo,
                "resource_type": 1,
                "assign": True,
            },
        )
    log.append(
        f"tag {LIVE_TAG}: {len(todo)} tagged, {len(accounts) - len(todo)} already"
    )


def plan_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seed_gate(sha: str) -> str:
    """'' when seed_pass.json records PASS for this plan sha, else the refusal reason."""
    try:
        rec = json.loads(SEED_PASS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return (
            f"no {SEED_PASS.name}: run `seed`, then `seed-pass --plan F --received F`"
        )
    if rec.get("plan_sha") != sha:
        return f"{SEED_PASS.name} is for another plan (sha {str(rec.get('plan_sha'))[:12]})"
    if rec.get("result") != "PASS":
        return f"seed check result is {rec.get('result')}"
    return ""


def seed_row(plan: dict) -> dict:
    return next(r for r in plan["leads"] if r["n"] == plan["seed"]["variables_from"])


def run_seed(
    api: Instantly, plan: dict, accounts: list[str], fmt: str, seed: str, activate: bool
) -> dict[str, Any]:
    """Separate 24/7 twin campaign holding ONLY the seed lead with section #1's variables. Each sequence has its
    own seed campaign (v1: 'DM_Jacob Tyler - seed', whose lead has completed; v2: '... - seed v2').
    """

    if not seed:
        raise SystemExit(f"REFUSED: {SEED_ENV} is not set; the seed campaign needs it")
    seq = plan.get("sequence", "v1")
    name = SEED_CAMPAIGNS[seq]
    log: list[str] = []
    want = campaign_payload(accounts, 5, name=name, all_hours=True, sequence=seq)
    camp = upsert_campaign(api, want, log)
    leads = api.leads(camp["id"])
    others = [
        lead for lead in leads if (lead.get("email") or "").lower() != seed.lower()
    ]
    if others:
        raise SystemExit(f"REFUSED: {name!r} holds {len(others)} non-seed lead(s)")
    src = seed_row(plan)
    res: Counter = Counter()
    if leads:
        log.append("seed lead already in seed campaign")
    else:
        api.req(
            "POST",
            "/leads",
            json={
                "campaign": camp["id"],
                "email": seed,
                "first_name": src["first_name"],
                "company_name": "SEED",
                "website": src.get("domain", ""),
                **lead_top(src, fmt, seq),
                "custom_variables": lead_vars(src, fmt, seq),
                "skip_if_in_campaign": True,
                "skip_if_in_workspace": False,
            },
        )
        readback(api, camp["id"], [seed], name, res)
        log.append("seed lead added (read back)")
    if activate and camp.get("status") != ACTIVE:
        api.req("POST", f"/campaigns/{camp['id']}/activate")
        log.append("seed campaign activated")
    return {"campaign_id": camp.get("id"), "log": log}


def _norm_eol(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return _trim([line.rstrip() for line in lines])


def seed_pass(plan_path: Path, received: str) -> dict[str, Any]:
    """v1: diff the delivered plain-text body against body_1. v2: the delivered body must equal one spintax
    expansion of the step-1 template with the seed row's values (line endings / trailing spaces normalised only).
    """

    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    src, got = seed_row(plan), _norm_eol(received)
    if plan.get("sequence") == "v2":
        from execution.gtm_client_workflows import jt_copy_v2 as v2

        vals = v2.lead_values(src)
        ok = bool(v2.as_regex(v2.STEP1, vals).match(got))
        expansions = [v2.fill(o, vals) for o in v2.options(v2.STEP1)]
        want = max(  # the closest expansion, for a readable diff on FAIL
            expansions, key=lambda o: difflib.SequenceMatcher(None, o, got).ratio()
        )
    else:
        want = _norm_eol(src["body_1"])
        ok = want == got
    diff = list(
        difflib.unified_diff(
            want.split("\n"), got.split("\n"), "approved", "received", lineterm=""
        )
    )
    rec = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "plan": str(plan_path),
        "plan_sha": plan_sha(plan_path),
        "sequence": plan.get("sequence", "v1"),
        "result": "PASS" if ok else "FAIL",
        "diff": [] if ok else diff[:60],
    }
    SEED_PASS.parent.mkdir(parents=True, exist_ok=True)
    SEED_PASS.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return rec


def apply_plan(
    api: Instantly,
    plan: dict,
    accounts: list[str] | None,
    daily_limit: int,
    fmt: str,
    sha: str,
    take_drafts: bool = False,
    **v2_opts: Any,
) -> dict[str, Any]:
    why = seed_gate(sha)
    if why:
        raise SystemExit(f"REFUSED: seed check not passed for this plan: {why}")
    accounts = [a.lower() for a in (accounts or plan["accounts"]["chosen"])]
    if len(accounts) < 1:
        raise SystemExit("no sending accounts in plan or --accounts")
    if plan.get("sequence") == "v2":
        return apply_v2(
            api, plan, accounts, daily_limit, fmt, take_drafts=take_drafts, **v2_opts
        )
    log: list[str] = []
    prior = api.campaign_by_name(CAMPAIGN)
    ready = [r for r in plan["leads"] if r["status"] == "ready"]
    found = draft_precheck(api, ready, prior["id"] if prior else None)
    refuse_stale_drafts(found, take_drafts)
    camp = upsert_campaign(api, campaign_payload(accounts, daily_limit), log)
    tag_accounts(api, accounts, log)
    existing = {
        (lead.get("email") or "").lower(): lead for lead in api.leads(camp["id"])
    }
    res = Counter()
    posted: list[str] = []
    for row in plan["leads"]:
        if row["status"] != "ready":
            res["held_in_plan"] += 1
            continue
        email, want = row["email"].lower(), lead_vars(row, fmt)
        if email in existing:
            have = existing[email].get("payload") or {}
            if all(have.get(k) == v for k, v in want.items()):
                res["skip_already_in_campaign"] += 1
            else:
                api.req(
                    "PATCH",
                    f"/leads/{existing[email]['id']}",
                    json={"custom_variables": want},
                )
                res["updated_variables"] += 1
            continue
        dom = email.split("@")[-1]
        hits = send_log_hits(api, row["domain"]) + blocklist_hits(
            api, row["domain"], email
        )
        if dom != row["domain"]:
            hits += send_log_hits(api, dom) + blocklist_hits(api, dom, email)
        if hits:  # state changed since the plan: fail closed for this lead
            log.append(f"HOLD {row['company']}: {hits[0]}")
            res["held_at_apply"] += 1
            continue
        if take_drafts and email in found:
            res["taken_from_drafts"] += take_from_drafts(api, email, camp["id"], log)
        api.req(
            "POST",
            "/leads",
            json={
                "campaign": camp["id"],
                "email": email,
                "first_name": row["first_name"],
                "company_name": row["company"],
                "website": row["domain"],
                "custom_variables": want,
                "skip_if_in_campaign": True,
                "skip_if_in_workspace": False,
            },
        )
        existing[email] = {"email": email}
        posted.append(email)
    if posted:
        readback(api, camp["id"], posted, CAMPAIGN, res)
    return {"campaign_id": camp.get("id"), "log": log, "leads": dict(res)}


# Instantly mirrors standard lead fields into `payload`; these are not custom variables and are not re-sent.
STANDARD_PAYLOAD = {
    "campaign",
    "email",
    "firstName",
    "lastName",
    "companyName",
    "website",
    "personalization",
    "phone",
}
STEP_ID = re.compile(r"^(\d+)_(\d+)_(\d+)$")


def last_step(lead: dict) -> int | None:
    """Index of the last step sent to a lead, from status_summary.lastStep.stepID ('<seq>_<step>_<variant>',
    read live 2026-12-06: the six batch-1 leads show '0_0_0'). None = never sent. Instantly tracks progress by
    POSITION, not by a step id (the campaign's steps carry no id field), so a replaced sequence continues each
    lead at the next index. An unreadable stepID raises: progress we cannot read is never guessed.
    """
    sid = ((lead.get("status_summary") or {}).get("lastStep") or {}).get("stepID")
    if sid is None:
        if lead.get("timestamp_last_contact"):
            raise SystemExit(
                f"REFUSED: lead @{(lead.get('email') or '').split('@')[-1]} was contacted but has no stepID"
            )
        return None
    m = STEP_ID.match(str(sid))
    if not m or m.group(1) != "0":
        raise SystemExit(f"REFUSED: unreadable stepID {sid!r}")
    return int(m.group(2))


def analyse_v2(plan: dict, leads: list[dict], fmt: str) -> dict[str, Any]:
    """What a v2 apply would do to the live campaign. In-flight = a live lead not in this plan that already got a
    step: it keeps its position (no repeat of step 1) and gets `jt_second_proof` from its own approved old body_2.
    """
    n_steps = len(steps_v2())
    by_email = {(x.get("email") or "").lower(): x for x in leads}
    plan_emails = {r["email"].lower() for r in plan["leads"] if r.get("email")}
    inflight, problems = [], []
    for e, lead in by_email.items():
        if e in plan_emails:
            continue
        pos = last_step(lead)
        dom = e.split("@")[-1]
        if pos is None:
            problems.append(
                f"@{dom}: in campaign, never sent, not in this plan (no v2 variables)"
            )
            continue
        payload = lead.get("payload") or {}
        p2 = inflight_proof_2(payload)
        nxt = pos + 1
        if nxt < n_steps and nxt == 1 and not p2:
            problems.append(
                f"@{dom}: next is v2 step 2 but its old body_2 has no 'One more on Jacob Tyler:' proof"
            )
        custom = {k: v for k, v in payload.items() if k not in STANDARD_PAYLOAD}
        want = {
            **custom,
            "jt_second_proof": html.escape(p2, quote=False) if fmt == "html" else p2,
        }
        inflight.append(
            {
                "id": lead.get("id"),
                "domain": dom,
                "status": lead.get("status"),
                "last_step": pos,
                "next_v2_step": nxt + 1 if nxt < n_steps else None,
                "jt_second_proof": p2,
                "vars": want,
                "needs_patch": payload.get("jt_second_proof") != want["jt_second_proof"],
            }
        )
    ready = [r for r in plan["leads"] if r["status"] == "ready"]
    adds = [r for r in ready if r["email"].lower() not in by_email]
    updates = [r for r in ready if r["email"].lower() in by_email]
    return {
        "inflight": inflight,
        "problems": problems,
        "adds": adds,
        "updates": updates,
    }


def apply_v2(
    api: Instantly,
    plan: dict,
    accounts: list[str],
    daily_limit: int,
    fmt: str,
    confirm_go: str = "",
    skip_new: bool = False,
    reactivate: bool = True,
    take_drafts: bool = False,
) -> dict[str, Any]:
    """Live v2 update: pause if active -> PATCH in-flight leads' jt_second_proof -> replace the sequence -> read it back
    -> add/update the plan's READY leads (send-log + blocklist re-checked per new lead) -> read the leads back (every
    added address must be listed) -> verify every lead has its variables -> re-activate only if it was active (or it is new and --confirm-go is given). Any failure leaves the
    campaign PAUSED. New leads in a campaign that will send need --confirm-go (Les's go on the company list).
    """
    log: list[str] = []
    res: Counter = Counter()
    want = campaign_payload(accounts, daily_limit, sequence="v2")
    camp = api.campaign_by_name(CAMPAIGN)
    camp = api.req("GET", f"/campaigns/{camp['id']}") if camp else None
    leads = api.leads(camp["id"]) if camp else []
    a = analyse_v2(plan, leads, fmt)
    if a["problems"]:
        raise SystemExit("REFUSED before any write: " + " | ".join(a["problems"]))
    found = (
        {} if skip_new else draft_precheck(api, a["adds"], camp["id"] if camp else None)
    )
    refuse_stale_drafts(found, take_drafts)
    was_active = bool(camp and camp.get("status") == ACTIVE)
    go = confirm_go.strip()
    must_pause = was_active and (
        _steps_sig(camp) != _steps_sig(want)
        or any(f["needs_patch"] for f in a["inflight"])
    )
    will_send = (was_active and not must_pause) or (
        reactivate and (must_pause or bool(go))
    )
    if a["adds"] and not skip_new and will_send and not go:
        raise SystemExit(
            f"REFUSED before any write: {len(a['adds'])} new lead(s) would start sending; pass "
            '--confirm-go "<Les\'s go on the list>" or --skip-new (sequence + in-flight only)'
        )
    if must_pause:
        api.req("POST", f"/campaigns/{camp['id']}/pause")
        log.append("campaign paused for the sequence replacement")
    for f in a["inflight"]:
        if f["needs_patch"]:
            api.req("PATCH", f"/leads/{f['id']}", json={"custom_variables": f["vars"]})
            res["inflight_vars_patched"] += 1
        res["inflight"] += 1
    camp = upsert_campaign(api, want, log)
    got = api.req("GET", f"/campaigns/{camp['id']}")
    if _steps_sig(got) != _steps_sig(want):
        raise SystemExit(
            "FAILED: sequence read-back differs from v2; campaign left PAUSED"
        )
    log.append("sequence v2 read back identical")
    tag_accounts(api, accounts, log)
    if (
        go and a["adds"] and not skip_new
    ):  # logged before any lead is added (an active campaign sends at once)
        OUT.mkdir(parents=True, exist_ok=True)
        with open(GO_LOG, "a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": dt.datetime.now(dt.timezone.utc).isoformat(
                            timespec="seconds"
                        ),
                        "campaign_id": camp["id"],
                        "go": go,
                        "sequence": "v2",
                        "new_leads": len(a["adds"]),
                    }
                )
                + "\n"
            )
    existing = {(x.get("email") or "").lower(): x for x in api.leads(camp["id"])}
    posted: list[str] = []
    for row in plan["leads"]:
        if row["status"] != "ready":
            res["held_in_plan"] += 1
            continue
        email = row["email"].lower()
        cv, top = lead_vars(row, fmt, "v2"), lead_top(row, fmt, "v2")
        if email in existing:
            have = existing[email].get("payload") or {}
            if all(have.get(k) == v for k, v in {**cv, **top}.items()):
                res["skip_already_in_campaign"] += 1
            else:
                api.req(
                    "PATCH",
                    f"/leads/{existing[email]['id']}",
                    json={**top, "custom_variables": cv},
                )
                res["updated_variables"] += 1
            continue
        if skip_new:
            res["skipped_new"] += 1
            continue
        dom = email.split("@")[-1]
        hits = send_log_hits(api, row["domain"]) + blocklist_hits(
            api, row["domain"], email
        )
        if dom != row["domain"]:
            hits += send_log_hits(api, dom) + blocklist_hits(api, dom, email)
        if hits:  # state changed since the plan: fail closed for this lead
            log.append(f"HOLD {row['company']}: {hits[0]}")
            res["held_at_apply"] += 1
            continue
        if take_drafts and email in found:
            res["taken_from_drafts"] += take_from_drafts(api, email, camp["id"], log)
        api.req(
            "POST",
            "/leads",
            json={
                "campaign": camp["id"],
                "email": email,
                "first_name": row["first_name"],
                "company_name": row["company"],
                "website": row["domain"],
                **top,
                "custom_variables": cv,
                "skip_if_in_campaign": True,
                "skip_if_in_workspace": False,
            },
        )
        posted.append(email)
    after = (
        readback(api, camp["id"], posted, CAMPAIGN, res)
        if posted
        else api.leads(camp["id"])
    )
    missing = []
    for x in after:
        p = x.get("payload") or {}
        need = (
            ["jt_second_proof"]
            if last_step(x) is not None
            else ["personalization", "jt_proof", "jt_second_proof"]
        )
        if x.get("status") == ACTIVE and any(not (p.get(k) or x.get(k)) for k in need):
            missing.append((x.get("email") or "").split("@")[-1])
    if missing:
        raise SystemExit(
            f"FAILED: leads missing v2 variables {missing}; campaign left PAUSED"
        )
    if will_send and not (was_active and not must_pause):
        api.req("POST", f"/campaigns/{camp['id']}/activate")
        log.append("campaign activated")
    elif will_send:
        log.append("campaign stayed active (nothing to replace)")
    else:
        log.append("campaign left paused (was not active, or --no-reactivate)")
    return {"campaign_id": camp.get("id"), "log": log, "leads": dict(res)}


def preview_v2(api: Instantly, plan: dict, fmt: str) -> dict[str, Any]:
    """Read-only dry run of apply_v2 against the live campaign (GETs and /leads/list only; writes are blocked by
    the client). Prints the actions a --live run would take."""
    camp = api.campaign_by_name(CAMPAIGN)
    camp = api.req("GET", f"/campaigns/{camp['id']}") if camp else None
    leads = api.leads(camp["id"]) if camp else []
    a = analyse_v2(plan, leads, fmt)
    want = campaign_payload([], 0, sequence="v2")
    found = draft_precheck(api, a["adds"], camp["id"] if camp else None)
    out = {
        "campaign": CAMPAIGN,
        "exists": bool(camp),
        "status": camp.get("status") if camp else None,
        "would_pause": bool(camp and camp.get("status") == ACTIVE),
        "sequence_differs": bool(camp) and _steps_sig(camp) != _steps_sig(want),
        "inflight": [
            {
                k: f[k]
                for k in (
                    "domain",
                    "last_step",
                    "next_v2_step",
                    "jt_second_proof",
                    "needs_patch",
                )
            }
            for f in a["inflight"]
        ],
        "problems": a["problems"],
        "would_add": [r["company"] for r in a["adds"]],
        "would_update": [r["company"] for r in a["updates"]],
        "elsewhere": precheck_labels(found),
        "held_in_plan": [
            f"{r['company']}: {r['reason']}"
            for r in plan["leads"]
            if r["status"] != "ready"
        ],
    }
    print("V2 PREVIEW " + json.dumps(out, indent=1, ensure_ascii=False))
    return out


def in_holiday(today: dt.date) -> bool:
    (m1, d1), (m2, d2) = HOLIDAY
    return (today.month, today.day) >= (m1, d1) or (today.month, today.day) <= (m2, d2)


# ----------------------------------------------------------------------------- CLI
def _client(live: bool) -> Instantly:
    key = os.environ.get("INSTANTLY_API_KEY")
    if not key:
        raise SystemExit("INSTANTLY_API_KEY is not set")
    return Instantly(key, live=live)


def cmd_plan(
    a: argparse.Namespace,
    api: Instantly | None = None,
    lo: Any = None,
    rv: ReoonChecker | None = None,
) -> dict:
    seq = getattr(a, "sequence", "v1")
    if getattr(a, "input_text", None):
        text = Path(a.input_text).read_text(encoding="utf-8")
        src = str(a.input_text)
    else:
        text = html_to_text(load_email_html(a.input, a.email_id))
        src = f"email {a.email_id}"
    sections = parse_sections(text, a.expect)
    if seq == "v2":
        sectors = json.loads(a.sectors) if getattr(a, "sectors", "") else {}
        sections = [
            v2_fields(s, sectors.get(str(s["n"])) or sectors.get(s["company"]) or "")
            for s in sections
        ]
    print(f"PARSED {len(sections)} sections from {src} (sequence {seq})")
    for s in sections:
        print("=" * 72)
        print(
            f"{s['n']}. {s['company']} ({s['city']}) | first_name={s['first_name']!r}"
        )
        print(
            f"subject_1: {s['subject_1']}\n--- body_1 ---\n{s['body_1']}\n--- body_2 ---\n{s['body_2']}"
        )
        if seq == "v2":
            print(
                f"--- v2 --- sector={s['sector']}\npersonalization: {s['personalization']}\n"
                f"jt_proof: {s['jt_proof']}\njt_second_proof: {s['jt_second_proof']}"
            )
    api = api or _client(live=False)
    lo = lo if lo is not None else LeadOceanFinder(a.leadocean, a.max_leadocean_rows)
    rv = rv or ReoonChecker(a.verify, a.max_reoon)
    domains = json.loads(a.domains) if a.domains else {}
    accounts = (
        [x.strip().lower() for x in a.accounts.split(",") if x.strip()]
        if a.accounts
        else None
    )
    emails = json.loads(a.emails) if a.emails else {}
    release = (
        {int(x) for x in a.release.split(",") if x.strip()} if a.release else set()
    )
    plan = build_plan(api, sections, domains, accounts, lo, rv, emails, release)
    plan.update(
        input=str(getattr(a, "input_text", None) or a.input),
        email_id="" if getattr(a, "input_text", None) else a.email_id,
        sequence=seq,
    )
    print("=" * 72)
    print(f"SENDING INBOXES: {', '.join(plan['accounts']['chosen'])}")
    for r in plan["accounts"]["rejects"]:
        print(f"  inbox reject: {r}")
    for r in plan["leads"]:
        print(
            f"{r['n']:>2}. {r['company'][:34]:34s} {r['domain'] or '-':26s} {r['status'].upper():5s} {r['reason']}"
            f" [{r['email_source'] or 'no email'}]"
        )
        for ev in r["evidence"]:
            print(f"      evidence: {ev}")
    OUT.mkdir(parents=True, exist_ok=True)
    path = (
        Path(a.out)
        if a.out
        else OUT / f"plan_{dt.datetime.now(ZoneInfo(TZ)).date()}.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"SUMMARY {json.dumps(summarise(plan))}\nplan -> {path}")
    return plan


def cmd_apply(a: argparse.Namespace, api: Instantly | None = None) -> dict:
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    accounts = (
        [x.strip().lower() for x in a.accounts.split(",") if x.strip()]
        if a.accounts
        else None
    )
    ready = sum(r["status"] == "ready" for r in plan["leads"])
    print(
        f"plan {a.plan}: {ready} ready, {len(plan['leads']) - ready} held; accounts {accounts or plan['accounts']['chosen']}"
    )
    sha = plan_sha(Path(a.plan))
    gate = seed_gate(sha)
    print(f"seed gate: {'PASS' if not gate else 'BLOCKED - ' + gate}")
    seq = plan.get("sequence", "v1")
    if not a.live:
        out: dict[str, Any] = {
            "dry_run": True,
            "ready": ready,
            "seed_gate": gate or "PASS",
        }
        if seq == "v2":
            out["v2"] = preview_v2(api or _client(live=False), plan, a.var_format)
        print(
            "DRY RUN: nothing written to Instantly. Re-run with --live to create/update the campaign."
        )
        return out
    api = api or _client(live=True)
    out = apply_plan(
        api,
        plan,
        accounts,
        a.daily_limit,
        a.var_format,
        sha,
        take_drafts=getattr(a, "take_from_drafts", False),
        **(
            {
                "confirm_go": getattr(a, "confirm_go", ""),
                "skip_new": getattr(a, "skip_new", False),
                "reactivate": not getattr(a, "no_reactivate", False),
            }
            if seq == "v2"
            else {}
        ),
    )
    print(json.dumps(out, indent=1))
    return out


def cmd_activate(a: argparse.Namespace, api: Instantly | None = None) -> dict:
    if not (a.live and a.confirm_go and a.confirm_go.strip()):
        raise SystemExit(
            'REFUSED: activate needs --live and --confirm-go "<the partner\'s go, quoted>"'
        )
    api = api or _client(live=True)
    camp = api.campaign_by_name(CAMPAIGN)
    if not camp:
        raise SystemExit(
            f"REFUSED: campaign {CAMPAIGN!r} does not exist; run apply first"
        )
    camp = api.req("GET", f"/campaigns/{camp['id']}")
    leads = api.leads(camp["id"])
    if not leads:
        raise SystemExit("REFUSED: campaign has no leads")
    if _steps_sig(camp) not in [
        _steps_sig(campaign_payload([], 0, sequence=s)) for s in SEQUENCES
    ]:
        raise SystemExit("REFUSED: live sequence differs from the v1 and v2 specs")
    OUT.mkdir(parents=True, exist_ok=True)
    with open(GO_LOG, "a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "ts": dt.datetime.now(dt.timezone.utc).isoformat(
                        timespec="seconds"
                    ),
                    "campaign_id": camp["id"],
                    "go": a.confirm_go.strip(),
                    "leads": len(leads),
                }
            )
            + "\n"
        )
    if camp.get("status") == ACTIVE:
        out = {"campaign_id": camp["id"], "status": "already active (no-op)"}
    else:
        api.req("POST", f"/campaigns/{camp['id']}/activate")
        out = {
            "campaign_id": camp["id"],
            "status": api.req("GET", f"/campaigns/{camp['id']}").get("status"),
        }
    print(json.dumps(out))
    return out


def cmd_holiday(a: argparse.Namespace, api: Instantly | None = None) -> dict:
    """Instantly's schedule has no blackout dates here: pause inside 24 Dec-1 Jan (Chicago), resume after, but
    only resume a campaign this command itself paused (marker file)."""
    today = dt.datetime.now(ZoneInfo(TZ)).date()
    marker = OUT / "holiday_paused.json"
    api = api or _client(live=a.live)
    camp = api.campaign_by_name(CAMPAIGN)
    if not camp:
        return {"action": "none (no campaign)"}
    if in_holiday(today) and camp.get("status") == ACTIVE:
        action = "pause"
    elif not in_holiday(today) and marker.exists() and camp.get("status") != ACTIVE:
        action = "resume"
    else:
        action = "none"
    if action != "none" and a.live:
        api.req(
            "POST",
            f"/campaigns/{camp['id']}/{'pause' if action == 'pause' else 'activate'}",
        )
        if action == "pause":
            OUT.mkdir(parents=True, exist_ok=True)
            marker.write_text(json.dumps({"paused": str(today)}), encoding="utf-8")
        else:
            marker.unlink()
    out = {
        "today": str(today),
        "in_holiday": in_holiday(today),
        "action": action,
        "live": a.live,
    }
    print(json.dumps(out))
    return out


def cmd_seed(a: argparse.Namespace, api: Instantly | None = None) -> dict:
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    accounts = [x.strip().lower() for x in a.accounts.split(",") if x.strip()] or plan[
        "accounts"
    ]["chosen"]
    seed = os.environ.get(SEED_ENV, "").strip()
    src = seed_row(plan)
    seq = plan.get("sequence", "v1")
    name = SEED_CAMPAIGNS[seq]
    print(
        f"seed campaign {name!r} (sequence {seq}): 24/7 {TZ}, inboxes {accounts}, variables from section "
        f"{src['n']}, seed address {'set' if seed else 'MISSING'} (env {SEED_ENV})"
    )
    if not a.live:
        print(
            "DRY RUN: nothing written. --live creates it (paused); --live --activate starts it."
        )
        return {"dry_run": True, "seed_campaign": name}
    out = run_seed(
        api or _client(live=True), plan, accounts, a.var_format, seed, a.activate
    )
    print(json.dumps(out, indent=1))
    return out


def cmd_seed_pass(a: argparse.Namespace) -> dict:
    received = Path(a.received).read_text(encoding="utf-8")
    rec = seed_pass(Path(a.plan), received)
    print(
        f"seed check {rec['result']} for plan sha {rec['plan_sha'][:12]} -> {SEED_PASS}"
    )
    for line in rec["diff"]:
        print(line)
    if rec["result"] != "PASS":
        raise SystemExit(1)
    return rec


PROGRESS_KEYS = (
    "status",
    "lt_interest_status",
    "email_reply_count",
    "timestamp_last_contact",
    "last_step_from",
    "last_step_id",
    "last_step_timestamp_executed",
    "status_summary",
)


def cmd_status(a: argparse.Namespace, api: Instantly | None = None) -> dict:
    """Read-only: the live sequence (step/variant keys, delays, body heads) and each lead's progress fields.
    Prints the lead's domain only, never the address."""
    api = api or _client(live=False)
    camp = api.campaign_by_name(a.campaign)
    if not camp:
        raise SystemExit(f"no campaign named {a.campaign!r}")
    camp = api.req("GET", f"/campaigns/{camp['id']}")
    steps = [
        {
            "i": i,
            "keys": sorted(s),
            "id": s.get("id"),
            "delay": s.get("delay"),
            "variants": [
                {
                    "keys": sorted(v),
                    "id": v.get("id"),
                    "subject": v.get("subject"),
                    "body_head": (v.get("body") or "")[:60],
                }
                for v in s.get("variants", [])
            ],
        }
        for i, s in enumerate((camp.get("sequences") or [{}])[0].get("steps") or [])
    ]
    leads = [
        {
            "domain": (lead.get("email") or "").split("@")[-1],
            "keys": sorted(lead),
            **{k: lead.get(k) for k in PROGRESS_KEYS},
            "vars": sorted(lead.get("payload") or {}),
        }
        for lead in api.leads(camp["id"])
    ]
    out = {
        "campaign_id": camp["id"],
        "status": camp.get("status"),
        "steps": steps,
        "leads": leads,
    }
    print(json.dumps(out, indent=1, default=str))
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="DM_Jacob Tyler campaign: plan, seed, apply, activate"
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    pl.add_argument("--email-id", default=DEFAULT_EMAIL_ID)
    pl.add_argument("--expect", type=int, default=10)
    pl.add_argument(
        "--domains", default="", help='JSON map {"<n or COMPANY>": "domain.com"}'
    )
    pl.add_argument(
        "--emails", default="", help='JSON map {"<n>": "addr"}; still Reoon-verified'
    )
    pl.add_argument(
        "--release",
        default="",
        help="comma list of section numbers: operator releases a held row that HAS an address",
    )
    pl.add_argument(
        "--accounts", default="", help="comma list of sending inboxes (skips selection)"
    )
    pl.add_argument(
        "--verify",
        action="store_true",
        help="spend Reoon credits on uncached addresses",
    )
    pl.add_argument("--max-reoon", type=int, default=15)
    pl.add_argument(
        "--leadocean",
        action="store_true",
        help="allow LeadOcean domain exports (bills plan rows)",
    )
    pl.add_argument("--max-leadocean-rows", type=int, default=60)
    pl.add_argument("--out", default="")
    cc = sub.add_parser("count-check", help="batch email holds the promised number of company sections")
    cc.add_argument("--email", required=True, help="batch email body file (text or HTML)")
    cc.add_argument("--expect", type=int, default=10)
    cc.add_argument("--waiver", default="", help="operator's exact words accepting a different count (logged)")
    cc.add_argument("--if-batch", action="store_true", help="exit 0 (N/A) when the file has no ~~~~ separators (redteam gate)")
    pl.add_argument(
        "--input-text",
        type=Path,
        default=None,
        help="plain-text batch (sections split by ~~~~); replaces --input/--email-id",
    )
    pl.add_argument("--sequence", choices=tuple(SEQUENCES), default="v1")
    pl.add_argument(
        "--sectors",
        default="",
        help='v2: JSON map {"<n or COMPANY>": "medtech|construction|other"} overriding the detected sector',
    )
    sd = sub.add_parser("seed")
    sd.add_argument("--plan", required=True)
    sd.add_argument("--accounts", default="")
    sd.add_argument("--var-format", choices=("html", "text"), default="html")
    sd.add_argument("--live", action="store_true")
    sd.add_argument("--activate", action="store_true")
    sp = sub.add_parser("seed-pass")
    sp.add_argument("--plan", required=True)
    sp.add_argument(
        "--received", required=True, help="plain-text body of the delivered seed email"
    )
    ap = sub.add_parser("apply")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--accounts", default="")
    ap.add_argument("--daily-limit", type=int, default=12)
    ap.add_argument("--var-format", choices=("html", "text"), default="html")
    ap.add_argument("--live", action="store_true")
    ap.add_argument(
        "--confirm-go",
        default="",
        help="v2: Les's go on the company list; required to add new leads to a campaign that will send",
    )
    ap.add_argument(
        "--skip-new",
        action="store_true",
        help="v2: replace the sequence and update in-flight leads only; add no new leads",
    )
    ap.add_argument(
        "--take-from-drafts",
        action="store_true",
        help="with --live: delete a READY lead's copy in a never-emailed DRAFT campaign before adding it "
        "(Instantly silently skips the add otherwise); never touches non-draft or emailed leads",
    )
    ap.add_argument(
        "--no-reactivate",
        action="store_true",
        help="v2: leave the campaign paused after the replacement",
    )
    ac = sub.add_parser("activate")
    ac.add_argument("--live", action="store_true")
    ac.add_argument("--confirm-go", default="")
    st = sub.add_parser("status")
    st.add_argument("--campaign", default=CAMPAIGN)
    ho = sub.add_parser("holiday")
    ho.add_argument("--live", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    if a.cmd == "plan":
        if a.max_reoon < 0 or a.max_reoon > 100:
            raise SystemExit("--max-reoon must be 0..100")
        cmd_plan(a)
    elif a.cmd == "count-check":
        cmd_count_check(a)
    elif a.cmd == "seed":
        cmd_seed(a)
    elif a.cmd == "seed-pass":
        cmd_seed_pass(a)
    elif a.cmd == "apply":
        cmd_apply(a)
    elif a.cmd == "activate":
        cmd_activate(a)
    elif a.cmd == "status":
        cmd_status(a)
    else:
        cmd_holiday(a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
