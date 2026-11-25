"""
fda_trigger_feed.py
description: Pull FDA 510(k) clearances (openFDA, free, no key) for a decision-date window, US applicants,
             optional state filter; normalise and group per company; emit candidate rows in the
             prospect_evidence_pack schema with trigger_url / trigger_date / trigger_quote prefilled.
             Optional --join to a contacts/company CSV on normalised name or domain stem. Read-only GETs, no spend.
inputs:  --start/--end YYYY-MM-DD (or --days N ending today), [--state CA,NY], [--join contacts.csv], [--refresh]
outputs: CSV (default .tmp/fda_trigger_feed/feed_<start>_<end>[_<states>].csv); raw pages cached under
         .tmp/fda_trigger_feed/cache/; one summary line on stdout
usage:   python3 execution/lead_sourcing/fda_trigger_feed.py --days 30
         python3 execution/lead_sourcing/fda_trigger_feed.py --start 2026-10-01 --end 2026-10-31 --state CA --join x.csv
Directive: directives/lead_sourcing/fda_trigger_feed.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.fda.gov/device/510k.json"
PMN_URL = "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={k}"
PAGE = 1000  # openFDA max limit
SKIP_CAP = 25000  # openFDA max skip
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_DIR = os.path.join(ROOT, ".tmp", "fda_trigger_feed")

LEGAL_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "l l c",
    "corp",
    "corporation",
    "co",
    "company",
    "ltd",
    "limited",
    "lp",
    "llp",
    "pllc",
    "plc",
    "pc",
    "gmbh",
    "ag",
    "sa",
    "bv",
    "nv",
    "srl",
    "pty",
    "usa",
    "us",
}
PACK_COLS = [
    "company",
    "url",
    "vertical",
    "hq",
    "size",
    "size_source",
    "trigger_quote",
    "trigger_url",
    "trigger_date",
    "markers",
    "visual_verdict",
    "visual_notes",
    "desk_png",
    "mob_png",
    "finder_status",
    "verifier_status",
    "verifier_notes",
    "jev_score",
]
EXTRA_COLS = [
    "company_key",
    "applicant",
    "city",
    "state",
    "k_number",
    "k_numbers",
    "clearance_count",
    "product_codes",
    "domain",
    "join_match",
]
COLS = PACK_COLS + EXTRA_COLS
STATE_RE = re.compile(r"^[A-Z]{2}$")


# ---------------------------------------------------------------- normalisation
def norm_name(name: str) -> str:
    """Lowercase, drop punctuation and trailing legal suffixes. 'Acme Medical, Inc.' -> 'acme medical'."""
    s = (name or "").lower().replace("&", " and ")
    s = re.split(r"\b(?:dba|d/b/a)\b", s)[0]  # legal entity before any trade name
    s = re.sub(r"[^a-z0-9]+", " ", s.replace(".", "")).strip()
    toks = s.split()
    if len(toks) > 1 and toks[0] == "the":
        toks = toks[1:]
    while toks and toks[-1] in LEGAL_SUFFIXES:
        toks.pop()
    while len(toks) >= 2 and " ".join(toks[-2:]) in LEGAL_SUFFIXES:
        toks = toks[:-2]
    return " ".join(toks)


def norm_domain(value: str) -> str:
    """'https://www.Acme.com/x' or 'a@acme.com' -> 'acme.com'."""
    v = (value or "").strip().lower()
    if not v:
        return ""
    if "@" in v and "/" not in v:
        v = v.rsplit("@", 1)[1]
    if "://" not in v:
        v = "http://" + v
    host = urllib.parse.urlsplit(v).hostname or ""
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host if "." in host else ""


def domain_stem(domain: str) -> str:
    """'acme-medical.com' -> 'acmemedical' (registrable label, alnum only)."""
    if not domain:
        return ""
    parts = domain.split(".")
    label = (
        parts[-3]
        if len(parts) >= 3
        and parts[-2] in {"co", "com", "org", "net"}
        and len(parts[-1]) == 2
        else parts[-2] if len(parts) >= 2 else parts[0]
    )
    return re.sub(r"[^a-z0-9]", "", label)


# ---------------------------------------------------------------- fetching
def _http_get(url: str, timeout: int = 30) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": "fda-trigger-feed/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""


def fetch_json(
    url: str, cache_dir: str, refresh: bool = False, retries: int = 4
) -> dict:
    """GET with on-disk cache and backoff. openFDA 404 NOT_FOUND = zero results (returned as empty)."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(
        cache_dir, hashlib.sha256(url.encode()).hexdigest()[:24] + ".json"
    )
    if not refresh and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    last = ""
    for attempt in range(retries):
        try:
            status, body = _http_get(url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            status, body, last = 0, b"", f"network error: {exc}"
        if status == 200 or status == 404:
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError(
                    f"openFDA returned non-JSON ({status}): {exc}"
                ) from exc
            if status == 404:
                if (data.get("error") or {}).get("code") != "NOT_FOUND":
                    raise RuntimeError(
                        f"openFDA 404 without NOT_FOUND: {str(data)[:200]}"
                    )
                data = {
                    "meta": {"results": {"skip": 0, "limit": 0, "total": 0}},
                    "results": [],
                }
            if not isinstance(data.get("results"), list):
                raise RuntimeError(
                    f"openFDA response missing results list: {str(data)[:200]}"
                )
            tmp = path + ".part"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.replace(tmp, path)
            return data
        if status and status not in (429, 500, 502, 503, 504):
            raise RuntimeError(f"openFDA HTTP {status}: {body[:300]!r}")
        last = last or f"HTTP {status}"
        time.sleep(min(2**attempt, 8))
    raise RuntimeError(f"openFDA unreachable after {retries} tries: {last}")


def build_query(start: dt.date, end: dt.date, states: list[str]) -> str:
    q = f"decision_date:[{start:%Y%m%d} TO {end:%Y%m%d}] AND country_code:US"
    if states:
        q += " AND (" + " ".join(f"state:{s}" for s in states) + ")"
    return q


def page_url(start, end, states, skip, limit=PAGE) -> str:
    params = {
        "search": build_query(start, end, states),
        "limit": str(limit),
        "skip": str(skip),
        "sort": "k_number.exact:asc",
    }
    return (
        API
        + "?"
        + urllib.parse.urlencode(
            params, quote_via=urllib.parse.quote_plus, safe=":[]()"
        )
    )


def fetch_window(
    start, end, states, cache_dir, refresh=False, fetch=fetch_json
) -> list[dict]:
    """All records in [start, end]; splits the window when total exceeds the skip cap."""
    first = fetch(page_url(start, end, states, 0), cache_dir, refresh)
    total = int(((first.get("meta") or {}).get("results") or {}).get("total") or 0)
    if total > SKIP_CAP + PAGE:
        if start >= end:
            raise RuntimeError(
                f"{total} records on a single day {start}: cannot split under skip cap"
            )
        mid = start + (end - start) // 2
        return fetch_window(
            start, mid, states, cache_dir, refresh, fetch
        ) + fetch_window(
            mid + dt.timedelta(days=1), end, states, cache_dir, refresh, fetch
        )
    out = list(first["results"])
    skip = PAGE
    while skip < total:
        data = fetch(page_url(start, end, states, skip), cache_dir, refresh)
        if not data["results"]:
            break
        out += data["results"]
        skip += PAGE
    if len(out) < total:
        raise RuntimeError(
            f"pagination short: got {len(out)} of {total} for {start}..{end}"
        )
    return out


# ---------------------------------------------------------------- shaping
def iso(d: str) -> str:
    d = (d or "").strip()
    if re.fullmatch(r"\d{8}", d):
        d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    try:
        return dt.date.fromisoformat(d).isoformat()
    except ValueError:
        return ""


def clean_records(raw: list[dict], start, end, states) -> tuple[list[dict], int]:
    """Dedupe on k_number; keep US, in-window, state-filtered rows with an applicant. Returns (rows, dropped)."""
    seen, out, dropped = set(), [], 0
    for r in raw:
        k = (r.get("k_number") or "").strip().upper()
        d = iso(r.get("decision_date"))
        st = (r.get("state") or "").strip().upper()
        if k in seen:  # duplicate k_number: same clearance, not a drop
            continue
        if not k:
            dropped += 1
            continue
        seen.add(k)
        if (
            (r.get("country_code") or "").upper() != "US"
            or not d
            or not (start.isoformat() <= d <= end.isoformat())
            or (states and st not in states)
            or not norm_name(r.get("applicant") or "")
        ):
            dropped += 1
            continue
        out.append({**r, "k_number": k, "decision_date": d, "state": st})
    return out, dropped


def group_companies(recs: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for r in recs:
        groups.setdefault(norm_name(r["applicant"]), []).append(r)
    rows = []
    for key, items in groups.items():
        items.sort(key=lambda r: (r["decision_date"], r["k_number"]), reverse=True)
        top = items[0]
        city = (top.get("city") or "").strip()
        rows.append(
            {
                "company": (top.get("applicant") or "").strip(),
                "url": "",
                "vertical": "medtech",
                "hq": ", ".join(x for x in (city, top["state"]) if x),
                "size": "",
                "size_source": "",
                "trigger_quote": (top.get("device_name") or "").strip(),
                "trigger_url": PMN_URL.format(k=top["k_number"]),
                "trigger_date": top["decision_date"],
                "markers": "",
                "visual_verdict": "",
                "visual_notes": "",
                "desk_png": "",
                "mob_png": "",
                "finder_status": "",
                "verifier_status": "",
                "verifier_notes": "",
                "jev_score": "",
                "company_key": key,
                "applicant": (top.get("applicant") or "").strip(),
                "city": city,
                "state": top["state"],
                "k_number": top["k_number"],
                "k_numbers": "; ".join(i["k_number"] for i in items),
                "clearance_count": len(items),
                "product_codes": "; ".join(
                    sorted({i.get("product_code") or "" for i in items} - {""})
                ),
                "domain": "",
                "join_match": "",
            }
        )
    rows.sort(key=lambda r: (r["trigger_date"], r["company_key"]), reverse=True)
    return rows


NAME_COLS = (
    "company",
    "company_name",
    "organization",
    "organization_name",
    "account_name",
    "account",
)
DOMAIN_COLS = ("domain", "company_domain", "website", "company_website", "url", "email")


def join_rows(rows: list[dict], join_path: str) -> dict:
    """Fill domain/url/join_match from a contacts/company CSV. Ambiguous matches are left blank (fail closed)."""
    with open(join_path, newline="", encoding="utf-8-sig") as fh:
        rdr = csv.DictReader(fh)
        fields = {
            re.sub(r"[\s-]+", "_", f.lower().strip()): f for f in (rdr.fieldnames or [])
        }
        ncol = next((fields[c] for c in NAME_COLS if c in fields), None)
        dcols = [fields[c] for c in DOMAIN_COLS if c in fields]
        if not ncol and not dcols:
            raise SystemExit(
                f"--join CSV has no company-name or domain column (looked for {NAME_COLS + DOMAIN_COLS})"
            )
        by_name: dict[str, set] = {}
        by_stem: dict[str, set] = {}
        n_join = 0
        for rec in rdr:
            n_join += 1
            dom = next(
                (
                    norm_domain(rec.get(c) or "")
                    for c in dcols
                    if norm_domain(rec.get(c) or "")
                ),
                "",
            )
            if ncol and norm_name(rec.get(ncol) or ""):
                by_name.setdefault(norm_name(rec[ncol]), set()).add(dom)
            if dom:
                by_stem.setdefault(domain_stem(dom), set()).add(dom)
    stats = {
        "join_rows": n_join,
        "matched_name": 0,
        "matched_domain": 0,
        "ambiguous": 0,
        "unmatched": 0,
    }
    for r in rows:
        key = r["company_key"]
        cand, how = by_name.get(key), "name"
        if not cand:
            cand, how = by_stem.get(key.replace(" ", "")), "domain"
        if not cand:
            stats["unmatched"] += 1
            continue
        doms = cand - {""}
        if len(doms) > 1:
            stats["ambiguous"] += 1
            r["join_match"] = "ambiguous"
            continue
        stats["matched_" + how] += 1
        r["join_match"] = how
        if doms:
            r["domain"] = next(iter(doms))
            r["url"] = "https://" + r["domain"]
    return stats


def write_csv(rows: list[dict], path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
    ap.add_argument("--start", help="decision-date window start YYYY-MM-DD")
    ap.add_argument("--end", help="decision-date window end YYYY-MM-DD (default today)")
    ap.add_argument("--days", type=int, help="window = last N days ending --end/today")
    ap.add_argument(
        "--state", default="", help="comma list of US state codes, e.g. CA,MA"
    )
    ap.add_argument(
        "--join", help="contacts/company CSV to join on normalised name or domain stem"
    )
    ap.add_argument("--out", help="output CSV path")
    ap.add_argument("--cache-dir", default=os.path.join(DEFAULT_DIR, "cache"))
    ap.add_argument("--refresh", action="store_true", help="ignore cached pages")
    return ap.parse_args(argv)


def main(argv=None, fetch=fetch_json) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(
            stream, "reconfigure"
        ):  # cp1252 consoles: never crash on a company name
            stream.reconfigure(errors="replace")
    a = parse_args(argv)
    try:
        end = dt.date.fromisoformat(a.end) if a.end else dt.date.today()
        if a.days:
            if a.days < 1 or a.start:
                raise ValueError("--days must be >= 1 and not combined with --start")
            start = end - dt.timedelta(days=a.days - 1)
        elif a.start:
            start = dt.date.fromisoformat(a.start)
        else:
            raise ValueError("give --start or --days")
    except ValueError as exc:
        print(f"bad window: {exc}", file=sys.stderr)
        return 2
    if start > end:
        print(f"bad window: start {start} after end {end}", file=sys.stderr)
        return 2
    states = sorted({s.strip().upper() for s in a.state.split(",") if s.strip()})
    bad = [s for s in states if not STATE_RE.match(s)]
    if bad:
        print(f"bad --state value(s): {bad}", file=sys.stderr)
        return 2
    try:
        raw = fetch_window(start, end, states, a.cache_dir, a.refresh, fetch)
    except RuntimeError as exc:
        print(f"FEED FAILED: {exc}", file=sys.stderr)
        return 1
    recs, dropped = clean_records(raw, start, end, states)
    rows = group_companies(recs)
    join_stats = join_rows(rows, a.join) if a.join else None
    out = a.out or os.path.join(
        DEFAULT_DIR, f"feed_{start}_{end}{'_' + '-'.join(states) if states else ''}.csv"
    )
    write_csv(rows, out)
    msg = f"window={start}..{end} states={','.join(states) or 'ALL'} raw={len(raw)} clearances={len(recs)} dropped={dropped} companies={len(rows)}"
    if join_stats:
        msg += " " + " ".join(f"{k}={v}" for k, v in join_stats.items())
    print(msg + f" out={out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
