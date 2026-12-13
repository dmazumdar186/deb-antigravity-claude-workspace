"""Shared constants and helpers for the GreenJobs ops scripts (redirects, DNS watcher, probe, metrics).

description: One place for the 10 domains, canonical hosts, the sector-domain
  forwards, the zone-inventory baseline (MX + SPF), a DNS-over-HTTPS resolver
  with an injectable transport, atomic JSON/JSONL writes and the site route set
  (built from build_site.py's own vocabulary, never copied).
inputs: none (library)
outputs: none (library)
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
REDESIGN = HERE.parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REDESIGN))

import build_site  # noqa: E402  (vocabulary source: TAXONOMY, slugify, LANDINGS, PAGES_FOR_SITEMAP, CONTRACT_LABEL)

MIGRATION = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build"
INVENTORY_JSON = MIGRATION / "dns" / "zone_inventory_2026-11-20.json"
REDIRECT_MAP = MIGRATION / "live_snapshot_2026-11-20" / "redirect_map.json"
SITE_SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
GENERATED = HERE / "generated"
STATE_DIR = (
    REPO / ".tmp" / "greenjobs_ops"
)  # scratch: state, outbox, ledger, probe log (never committed)

BOARDS = {"ie": "greenjobs.ie", "uk": "greenjobs.co.uk"}
CANONICAL = {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}
# Sector domain -> the canonical sector it forwards to on greenjobs.co.uk (/sectors/<slug>/).
# The sector NAME is checked against build_site.TAXONOMY at import (build-time assertion).
SECTOR_DOMAINS = {
    "conservationjobsuk.com": "Ecology, nature recovery & biodiversity",
    "ecologyjobsuk.com": "Ecology, nature recovery & biodiversity",
    "environmentaljobsuk.com": "Environmental science & consulting",
    "renewableenergyjobsuk.com": "Renewable energy & storage",
    "windjobsuk.com": "Wind energy",
    "solarjobsuk.com": "Solar energy",
    "wastejobsuk.com": "Waste & circular economy",
    "waterjobsuk.com": "Water & flood",
}
NOT_A_DOMAIN = "renewablejobsuk.com"  # NXDOMAIN (ZONE_INVENTORY §4.1); never watched, never redirected
DOMAINS = list(BOARDS.values()) + list(SECTOR_DOMAINS)
# Sold scope (engagement record 2026-11-20 §2 P11): the two boards. The 8 network domains are "quoted
# separately": their forwards are prepared config only and never part of the go/no-go gate.
CORE_DOMAINS = list(BOARDS.values())


def scope_of(host_or_domain: str) -> str:
    d = host_or_domain.lower().removeprefix("www.")
    return "core" if d in CORE_DOMAINS else "optional"
_TAX_NAMES = [t[0] for t in build_site.TAXONOMY]
assert len(DOMAINS) == 10 and NOT_A_DOMAIN not in DOMAINS
assert all(
    s in _TAX_NAMES for s in SECTOR_DOMAINS.values()
), "SECTOR_DOMAINS names a sector build_site.TAXONOMY lacks"

# Query keys the new board understands (js/lib.js KEYS, platform_worker board.js filters). Values: sector NAME,
# region NAME (loc), contract key (type), free text (q: the employer name; q searches the employer field).
FILTER_KEYS = ("sector", "loc", "type", "q")
# 13 Dec (request 9): ?board=<key> is not a filter (lib.js KEYS ignores it); main.js reads it to show that
# specialist board's logo. UK only; its values are the board keys of the 8 sector domains (main.js BOARDS).
QUERY_KEYS = FILTER_KEYS + ("board",)
# New static pages (GAP J12/J17): board-relative path -> template under SITE_SRC/templates. Redirects target them
# only once build_site.py renders them (see redirects.new_page_ready); until then those old URLs go home.
NEW_PAGES = {"account/": "account.html", "account/register/": "register.html", "account/register-company/": "register_company.html", "contact/": "contact.html", "report-a-concern/": "report_concern.html"}


def now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_iso(s: Any) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def sector_slug(name: str) -> str:
    return build_site.slugify(name)


def expected_host(domain: str) -> str:
    """Host a domain (apex or www) must finally answer 200 on."""
    if domain == BOARDS["ie"]:
        return urllib.parse.urlsplit(CANONICAL["ie"]).hostname or ""
    return urllib.parse.urlsplit(CANONICAL["uk"]).hostname or ""


# Where each sector domain lands (GAP X3, 2026-11-21): a real page in the UK Pages tree, edition prefix included.
# A UK landing page where one covers the sector (build_site.LANDINGS["uk"]), else the board filtered by the
# sector NAME (the board matches ?sector= against sector names, js/lib.js filterJobs; board.js applyFilters).
# /uk/sectors/<slug>/ is not used: it is Worker-only and 404s on Pages (USER_IMPACT_DIFF X3, fetched).
SECTOR_LANDING = {
    "conservationjobsuk.com": "ecology-jobs-uk",
    "ecologyjobsuk.com": "ecology-jobs-uk",
    "renewableenergyjobsuk.com": "renewable-energy-jobs-uk",
}


def sector_forward_path(domain: str) -> str:
    """Edition-prefixed path (+ query) a sector domain forwards to on CANONICAL["uk"]: the LIVE board filtered by
    the domain's sector. 3 Dec switch: the landing pages (SECTOR_LANDING) are a build-time snapshot, so a job
    posted in the console never appeared on them; the board's single-sector filter is live (verified in a browser:
    ecology 16 roles, renewable energy & storage 7).
    13 Dec (request 9): the target also names the domain's board (?board=conservationjobs), so the site shows that
    board's own logo; two domains share one sector, so the sector alone cannot tell them apart."""
    return "/uk/jobs/?" + urllib.parse.urlencode(
        {"board": board_key(domain), "sector": SECTOR_DOMAINS[domain]}, quote_via=urllib.parse.quote
    )


def board_key(domain: str) -> str:
    """conservationjobsuk.com -> conservationjobs: the key of the board's logo on the site (main.js BOARDS)."""
    return domain.removesuffix("uk.com")


# ---------------------------------------------------------------- files


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data: Any) -> None:
    """Atomic write: a crash never leaves a half state file (idempotent re-runs read a whole file or none)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for ln in lines:
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                continue  # a torn last line from a killed run is skipped, not fatal
    return out


# ---------------------------------------------------------------- DNS

Fetch = Callable[[str, dict[str, str], float], tuple[int, bytes]]
DOH_URL = "https://cloudflare-dns.com/dns-query"


def http_get(url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url, headers={"User-Agent": "GreenJobsOps/1.0", **headers}
    )
    try:
        with urllib.request.urlopen(
            req, timeout=timeout
        ) as r:  # noqa: S310 (https only, fixed host)
            return r.status, r.read(1_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""


DOH_TYPES = {"A": 1, "NS": 2, "CNAME": 5, "SOA": 6, "MX": 15, "TXT": 16, "AAAA": 28, "SRV": 33, "CAA": 257}


def doh(
    name: str, rtype: str, fetch: Fetch = http_get, timeout: float = 8.0, endpoint: str = DOH_URL
) -> dict[str, Any]:
    """{'ok': bool, 'status': rcode|None, 'data': [answer strings of rtype]}; never raises.

    endpoint: any JSON DoH API with the same shape (cloudflare-dns.com/dns-query, dns.google/resolve)."""
    url = f"{endpoint}?name={urllib.parse.quote(name)}&type={rtype}"
    try:
        code, body = fetch(url, {"Accept": "application/dns-json"}, timeout)
        if code != 200:
            return {"ok": False, "status": None, "data": [], "error": f"HTTP {code}"}
        js = json.loads(body.decode("utf-8"))
    except (
        Exception
    ) as e:  # timeout, DNS, TLS, bad JSON: the caller marks the domain "unknown", never "changed"
        return {"ok": False, "status": None, "data": [], "error": type(e).__name__}
    status = js.get("Status")
    if status not in (0, 3):  # SERVFAIL / REFUSED: unknown, not empty
        return {"ok": False, "status": status, "data": [], "error": f"rcode {status}"}
    want = DOH_TYPES.get(rtype)
    data = [
        a.get("data", "")
        for a in js.get("Answer") or []
        if want is None or a.get("type") == want
    ]
    return {"ok": True, "status": status, "data": data}


def norm_host(h: str) -> str:
    return h.strip().lower().rstrip(".")


def norm_mx(values: list[str]) -> list[str]:
    out = []
    for v in values:
        parts = v.split()
        if len(parts) == 2:
            out.append(f"{int(parts[0])} {norm_host(parts[1])}")
    return sorted(set(out))


def txt_join(v: str) -> str:
    """'"v=spf1 a" "b"' -> 'v=spf1 ab' (DNS splits long TXT into quoted 255-byte strings)."""
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', v)
    return "".join(parts) if parts else v.strip()


def spf_of(txts: list[str]) -> list[str]:
    return sorted(
        {
            re.sub(r"\s+", " ", txt_join(t)).strip()
            for t in txts
            if txt_join(t).lower().startswith("v=spf1")
        }
    )


def inventory_baseline(path: Path = INVENTORY_JSON) -> dict[str, dict[str, list[str]]]:
    """{domain: {'mx': [...], 'spf': [...], 'ns': [...]}} from the 2026-11-20 public zone inventory."""
    inv = read_json(path)
    by = {d["domain"]: d.get("dns", {}) for d in inv["domains"]}
    out = {}
    for dom in DOMAINS:
        dns = by.get(dom, {})

        def ans(key: str, rtype: str) -> list[str]:
            return [
                a["data"]
                for a in dns.get(key, {}).get("answers", [])
                if a.get("type") == rtype
            ]

        out[dom] = {
            "mx": norm_mx(ans(f"{dom}|MX", "MX")),
            "spf": spf_of(ans(f"{dom}|TXT", "TXT")),
            "ns": sorted(norm_host(x) for x in ans(f"{dom}|NS", "NS")),
        }
    return out


# ---------------------------------------------------------------- the new site's route set


def region_table(ed: str) -> dict[str, Any]:
    return build_site.load_region_table(SITE_SRC, ed)


def region_slugs(ed: str) -> dict[str, str]:
    """slug of a region name or alias -> slug of the canonical region (Worker lstRegion lookup)."""
    out: dict[str, str] = {}
    for name, aliases in region_table(ed)["regions"].items():
        canon = build_site.slugify(name)
        for a in [name, *aliases]:
            out.setdefault(build_site.slugify(a), canon)
    return out


def employer_names(ed: str, extra: list[str] | None = None) -> dict[str, str]:
    """slug -> employer name (clients_<ed>.json, the /for-employers.asp scrape, plus extra)."""
    names = [
        c["name"] for c in read_json(SITE_SRC / "data" / f"clients_{ed}.json", [])
    ] + list(extra or [])
    out: dict[str, str] = {}
    for n in names:
        if n:
            out.setdefault(build_site.slugify(n), n)
    return out


def employer_slugs(ed: str, extra: list[str] | None = None) -> set[str]:
    return set(employer_names(ed, extra))


def vocab(ed: str, employers: list[str] | None = None) -> dict[str, set[str]]:
    return {
        "sector": set(_TAX_NAMES),
        "loc": set(region_table(ed)["regions"]),
        "type": set(build_site.CONTRACT_LABEL),
        "q": set(employer_names(ed, employers).values()),
        "board": {board_key(d) for d in SECTOR_DOMAINS} if ed == "uk" else set(),
    }


def static_routes(ed: str) -> set[str]:
    paths = {"/"} | {
        "/" + p[: -len("index.html")] for p in build_site.PAGES_FOR_SITEMAP
    }
    paths |= {f"/{spec['slug']}/" for spec in build_site.LANDINGS[ed]}
    return paths


def prefixed(ed: str, path: str) -> str:
    """Board-relative path -> the real path on the production host (/uk/jobs/; GAP X3)."""
    return f"/{ed}{path}"


class Routes:
    """Paths the new site serves on one board, edition prefix included (/uk/jobs/; GAP X3). Static set from
    build_site (override with a published route list; board-relative), plus ready NEW_PAGES, /{ed}/jobs/<id>/
    only for live ids, /{ed}/jobs/?k=v only for keys in QUERY_KEYS and values in vocab.
    """

    def __init__(
        self,
        ed: str,
        live_ids: set[str],
        static: set[str] | None = None,
        employers: list[str] | None = None,
        pages: set[str] | None = None,
    ):
        self.ed = ed
        self.static = (set(static) if static is not None else static_routes(ed)) | set(pages or ())
        self.live_ids = {str(i) for i in live_ids}
        self.vocab = vocab(ed, employers)

    def serves(self, url: str) -> bool:
        u = urllib.parse.urlsplit(url)
        if (u.scheme or u.netloc) and f"{u.scheme}://{u.netloc}" != CANONICAL[self.ed]:
            return False
        path, query = u.path, u.query
        pre = f"/{self.ed}"
        if not path.startswith(pre + "/"):
            return False
        path = path[len(pre):]
        if not query:
            if path in self.static:
                return True
            m = re.fullmatch(r"/jobs/([A-Za-z0-9_-]+)/", path)
            return bool(m and m.group(1) in self.live_ids)
        if path != "/jobs/":
            return False
        q = urllib.parse.parse_qs(query, keep_blank_values=True)
        if not q or any(k not in QUERY_KEYS or len(v) != 1 for k, v in q.items()):
            return False
        return all(v[0] in self.vocab[k] for k, v in q.items())


# ---------------------------------------------------------------- Cloudflare token resolution
# Since 30 Nov the cloud session proxy no longer injects a Cloudflare token, so scheduled tasks that still pass
# CLOUDFLARE_API_TOKEN=proxy-injected must fall through to the real tokens. Never print a token; only its env name.
CF_TOKEN_ENVS = ("CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN", "GREENJOBS_CF_TOKEN_B")
_CF_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{30,}")
_CF_PLACEHOLDERS = {"proxy-injected", "proxy"}  # also caught by the length rule; named for the reader


class CfTokenError(RuntimeError):
    """No usable Cloudflare token in any of the candidate env vars (message names the vars, never a value)."""


def cf_token_usable(value: str | None) -> bool:
    """False for empty values and placeholders (proxy-injected, proxy, anything without 30+ [A-Za-z0-9_-])."""
    v = (value or "").strip()
    return bool(v) and v.lower() not in _CF_PLACEHOLDERS and _CF_TOKEN_RE.search(v) is not None


def cf_token_source(order: tuple[str, ...] = CF_TOKEN_ENVS, environ: Any = None) -> tuple[str, str] | None:
    """(env name, token) of the first usable candidate in `order`, or None."""
    env = os.environ if environ is None else environ
    for name in order:
        val = (env.get(name) or "").strip()
        if cf_token_usable(val):
            return name, val
    return None


def cf_token(order: tuple[str, ...] = CF_TOKEN_ENVS, environ: Any = None, log: bool = True) -> str:
    """First usable Cloudflare token from `order`; raises CfTokenError (naming the vars) when none is usable.
    Logs only the source env name to stderr."""
    hit = cf_token_source(order, environ)
    if hit is None:
        raise CfTokenError(
            "no usable Cloudflare token: " + ", ".join(order) + " are all unset or placeholders"
        )
    if log:
        print(f"cloudflare token source: {hit[0]}", file=sys.stderr)
    return hit[1]
