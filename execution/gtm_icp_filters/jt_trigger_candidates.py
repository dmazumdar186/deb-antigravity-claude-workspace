"""
jt_trigger_candidates.py
description: Find lead companies with a dated public trigger (openFDA 510(k) clearance, USAspending construction
             contract award >= $1M) whose website does not show it, for weekly referral-intro batches.
             Read-only: free keyless GETs/POST-searches, a Playwright site check (GETs only). No spend, no sends.
inputs:  --med-chunks <prefix> / --con-chunks <prefix> (lead CSV chunk files <prefix>NN, split with
         `split -C 1800000 -d`; only chunk 00 has the header); --since/--until YYYY-MM-DD; [--exclude-file];
         [--out-dir .tmp/jt_candidates/<until>/]; [--max-site-checks 200 (600 with --all-parties)];
         [--min-emp 10] [--max-emp 1000]; [--include-ledger]; [--ledger .tmp/jt_candidates/ledger.jsonl];
         [--no-ledger-write]; [--all-parties] [--max-parties 800]; [--only-domains a.com,b.com] (test aid).
         --out-dir and --ledger must resolve under the repo .tmp/.
outputs: <out-dir>/candidates.csv (ranked GAP_STRONG, GAP_HOMEPAGE, NO_GAP, ERROR, NO_SITE; newest first),
         <out-dir>/summary.txt, <out-dir>/site_results.jsonl (+ resolve_results.jsonl with --all-parties);
         GAP rows appended to the ledger (deduped) unless --no-ledger-write.
         Exit 1 if a trigger source fails entirely; per-site errors are ERROR rows.
usage:   python3 execution/gtm_icp_filters/jt_trigger_candidates.py --med-chunks .tmp/x/leads/med_ \
             --con-chunks .tmp/x/leads/con_ --since 2026-08-01 --until 2026-11-29 --exclude-file .tmp/x/used.txt
Directive: directives/gtm_icp_filters/jt_trigger_candidates.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
NODE_HELPER = os.path.join(HERE, "jt_site_check.js")
FDA_URL = "https://api.fda.gov/device/510k.json"
USA_URL = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
FDA_MAX_PAGES = 25  # 25,000 records: openFDA's skip ceiling
USA_MAX_PAGES = 60  # 6,000 awards
USA_MIN_AMOUNT = 1_000_000
CLASS_ORDER = {"GAP_STRONG": 0, "GAP_HOMEPAGE": 1, "NO_GAP": 2, "ERROR": 3, "NO_SITE": 4}
GAP_CLASSES = ("GAP_STRONG", "GAP_HOMEPAGE")

SUFFIXES = {
    "inc",
    "llc",
    "corp",
    "corporation",
    "co",
    "company",
    "ltd",
    "the",
    "incorporated",
    "lp",
    "llp",
    "pllc",
    "pc",
}
# Normalised names too generic to match on their own (catch-all names).
GENERIC_NAMES = {
    "medical",
    "construction",
    "contractors",
    "contracting",
    "builders",
    "services",
    "group",
    "holdings",
    "industries",
    "enterprises",
    "solutions",
    "technologies",
    "systems",
    "usa",
    "america",
    "international",
}
GENERIC_DEVICE_WORDS = {
    "system",
    "systems",
    "device",
    "devices",
    "kit",
    "kits",
    "set",
    "sets",
    "the",
    "and",
    "for",
    "with",
    "of",
    "in",
    "single",
    "use",
    "disposable",
    "sterile",
    "non",
    "surgical",
    "medical",
    "catheter",
    "catheters",
    "implant",
    "implants",
    "screw",
    "screws",
    "plate",
    "plates",
    "assembly",
    "instrument",
    "instruments",
    "accessories",
    "accessory",
    "family",
    "model",
    "series",
    "spinal",
    "spine",
    "bone",
    "cervical",
    "lumbar",
    "anterior",
    "posterior",
    "interbody",
    "fusion",
    "fixation",
    "total",
    "knee",
    "hip",
    "shoulder",
    "dental",
    "orthopedic",
    "software",
    "platform",
    "monitor",
    "monitoring",
    "electrode",
    "electrodes",
    "sensor",
    "guidewire",
    "sheath",
    "needle",
    "needles",
    "tube",
    "tubing",
    "pump",
    "test",
    "assay",
    "reagent",
    "control",
    "controls",
    "x",
    "ray",
    "imaging",
    "ultrasound",
    "laser",
    "wound",
    "dressing",
    "suture",
    "sutures",
    "stent",
    "balloon",
    "introducer",
    "unit",
    "universal",
    "standard",
    "new",
    "mini",
    "micro",
    "pro",
    "plus",
    "ii",
    "iii",
    "iv",
    "v",
    "tm",
    "r",
}
AGENCY_TOKENS = [  # (substring of awarding agency or sub agency, site token)
    ("Corps of Engineers", "Corps of Engineers"),
    ("Naval Facilities", "NAVFAC"),
    ("Department of the Navy", "Navy"),
    ("Department of the Army", "Army"),
    ("Department of the Air Force", "Air Force"),
    ("Veterans Affairs", "VA"),
    ("General Services Administration", "GSA"),
    ("Customs and Border", "CBP"),
    ("National Park", "National Park"),
    ("Department of State", "Department of State"),
    ("Department of Energy", "Department of Energy"),
    ("Federal Aviation", "FAA"),
    ("Bureau of Prisons", "Bureau of Prisons"),
    ("Forest Service", "Forest Service"),
]
TITLE_RANK = [
    (0, re.compile(r"\b(ceo|chief executive|founder|co-founder|cofounder|owner)\b")),
    (1, re.compile(r"\bpresident\b")),
    (2, re.compile(r"\b(coo|chief operating|cmo|chief marketing)\b")),
    (
        3,
        re.compile(
            r"\b(marketing)\b.*\b(director|head|lead|manager|vp)\b|\b(director|head|lead|vp|vice president)\b.*\bmarketing\b"
        ),
    ),
]
OUT_FIELDS = [
    "gap_class",
    "trigger_type",
    "trigger_id",
    "trigger_date",
    "trigger_text",
    "trigger_url",
    "trigger_count",
    "company",
    "domain",
    "domain_source",
    "matched_lead",
    "emp",
    "city",
    "state",
    "match_type",
    "matched_party",
    "contact_name",
    "contact_title",
    "contact_email",
    "site_token",
    "home_status",
    "final_url",
    "home_has_token",
    "search_url",
    "search_supported",
    "search_note",
    "search_token_count",
    "search_result_links",
    "search_no_results",
    "copyright",
    "viewport",
    "generator",
    "site_error",
]


class SourceError(RuntimeError):
    pass


def norm_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower().replace("&", " and "))
    words = [w for w in s.split() if w not in SUFFIXES]
    return " ".join(words)


def norm_domain(d: str) -> str:
    d = (d or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


def truthy(v) -> bool:
    return str(v).strip().lower() in {"true", "1", "yes", "y", "t"}


def contact_rank(title: str) -> int | None:
    t = (title or "").lower()
    if (
        re.search(r"\b(vice president|vp|assistant|associate|executive assistant)\b", t)
        and "marketing" not in t
    ):
        return None
    for rank, rx in TITLE_RANK:
        if rx.search(t):
            return rank
    return None


def read_chunks(prefix: str) -> list[dict]:
    files = sorted(
        f for f in glob.glob(glob.escape(prefix) + "*") if re.fullmatch(r"\d+", f[len(prefix) :])
    )
    if not files:
        raise SourceError(f"no chunk files match {prefix}NN")
    buf = io.StringIO()
    for f in files:
        with open(f, encoding="utf-8", errors="replace", newline="") as fh:
            buf.write(fh.read())
    buf.seek(0)
    return list(csv.DictReader(buf))


def load_companies(prefixes: list[str]) -> dict[str, dict]:
    comps: dict[str, dict] = {}
    for p in prefixes:
        for r in read_chunks(p):
            dom = norm_domain(r.get("Company Domain") or r.get("domain") or "")
            if not dom:
                continue
            c = comps.setdefault(
                dom,
                {
                    "domain": dom,
                    "company": (r.get("Company Name") or "").strip(),
                    "emp": r.get("Employees Count") or "",
                    "city": r.get("Company City") or "",
                    "state": r.get("Company State") or "",
                    "contacts": [],
                },
            )
            rank = contact_rank(r.get("Title", ""))
            if (
                rank is not None
                and truthy(r.get("is_safe_to_send"))
                and (r.get("Email") or r.get("email"))
            ):
                c["contacts"].append(
                    (
                        rank,
                        (r.get("Full Name") or "").strip(),
                        (r.get("Title") or "").strip(),
                        (r.get("Email") or r.get("email")).strip(),
                    )
                )
    return comps


def emp_int(v) -> int | None:
    try:
        return int(float(str(v).replace(",", "")))
    except (ValueError, OverflowError):
        return None


def json_or_fail(r, what: str) -> dict:
    try:
        return r.json()
    except ValueError as e:
        raise SourceError(f"{what} returned non-JSON: {e}") from e


def with_retry(fn, what: str, tries: int = 4, ok_404: bool = False):
    last = None
    for i in range(tries):
        try:
            r = fn()
            if r.status_code == 404 and ok_404:
                return r  # openFDA: 404 = no matches
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r
        except (requests.RequestException, ValueError) as e:
            last = e
            time.sleep(2 * (i + 1))
    raise SourceError(f"{what} failed after {tries} tries: {last}")


def fetch_fda(since: dt.date, until: dt.date) -> list[dict]:
    rng = f"[{since:%Y%m%d}+TO+{until:%Y%m%d}]"
    out, skip, total = [], 0, None
    for _ in range(FDA_MAX_PAGES):
        url = f"{FDA_URL}?search=decision_date:{rng}+AND+country_code:US&limit=1000&skip={skip}"
        r = with_retry(
            lambda: requests.get(url, timeout=60), "openFDA 510(k)", ok_404=True
        )
        if r.status_code == 404:
            break
        j = json_or_fail(r, "openFDA 510(k)")
        total = j.get("meta", {}).get("results", {}).get("total", 0)
        res = j.get("results", [])
        out.extend(res)
        skip += len(res)
        if not res or skip >= total:
            break
    if total and len(out) < total:
        print(f"WARN openFDA page ceiling: {len(out)}/{total}", file=sys.stderr)
    return [
        {
            "trigger_type": "fda_510k",
            "trigger_id": x.get("k_number", ""),
            "party": x.get("applicant", ""),
            "trigger_date": (
                f"{x['decision_date'][:4]}-{x['decision_date'][4:6]}-{x['decision_date'][6:8]}"
                if len(x.get("decision_date", "")) == 8
                else x.get("decision_date", "")
            ),
            "trigger_text": x.get("device_name", ""),
            "trigger_url": f"{FDA_URL}?search=k_number:{x.get('k_number', '')}",
        }
        for x in out
    ]


def fetch_usaspending(since: dt.date, until: dt.date) -> list[dict]:
    fields = [
        "Award ID",
        "Recipient Name",
        "Award Amount",
        "Awarding Agency",
        "Awarding Sub Agency",
        "Start Date",
        "Base Obligation Date",
        "Description",
        "generated_internal_id",
    ]
    body = {
        "filters": {
            "award_type_codes": ["A", "B", "C", "D"],
            "time_period": [
                {
                    "start_date": since.isoformat(),
                    "end_date": until.isoformat(),
                    "date_type": "new_awards_only",
                }
            ],
            "naics_codes": {
                "require": ["23"]
            },  # API takes 2/4/6-digit codes; 23 = 236+237+238
            "award_amounts": [{"lower_bound": USA_MIN_AMOUNT}],
        },
        "fields": fields,
        "limit": 100,
        "sort": "Award Amount",
        "order": "desc",
    }
    out, has_next = [], False
    for page in range(1, USA_MAX_PAGES + 1):
        body["page"] = page
        r = with_retry(
            lambda: requests.post(USA_URL, json=body, timeout=90), "USAspending awards"
        )
        j = json_or_fail(r, "USAspending awards")
        out.extend(j.get("results", []))
        has_next = j.get("page_metadata", {}).get("hasNext", False)
        if not has_next:
            break
    if has_next:
        print(
            f"WARN USAspending page ceiling hit at {len(out)} awards", file=sys.stderr
        )
    rows = []
    for x in out:
        date = (x.get("Base Obligation Date") or x.get("Start Date") or "")[:10]
        if (
            not (since.isoformat() <= date <= until.isoformat())
            or (x.get("Award Amount") or 0) < USA_MIN_AMOUNT
        ):
            continue
        agency = " / ".join(
            a for a in (x.get("Awarding Agency"), x.get("Awarding Sub Agency")) if a
        )
        rows.append(
            {
                "trigger_type": "usaspending_award",
                "trigger_id": x.get("Award ID", ""),
                "party": x.get("Recipient Name", ""),
                "trigger_date": date,
                "trigger_text": f"${x.get('Award Amount', 0):,.0f} {agency}: {(x.get('Description') or '').strip()}"[
                    :300
                ],
                "trigger_url": f"https://www.usaspending.gov/award/{x.get('generated_internal_id', '')}",
                "agency": agency,
            }
        )
    return rows


def build_index(comps: dict[str, dict]):
    exact: dict[str, list[str]] = {}
    by_first: dict[str, list[tuple[str, str]]] = {}
    for dom, c in comps.items():
        n = norm_name(c["company"])
        if len(n) < 4 or n in GENERIC_NAMES:
            continue
        exact.setdefault(n, []).append(dom)
        by_first.setdefault(n.split()[0], []).append((n, dom))
    return exact, by_first


def match_party(party: str, exact, by_first) -> list[tuple[str, str]]:
    p = norm_name(party)
    if len(p) < 4 or p in GENERIC_NAMES:
        return []
    if p in exact:
        return [(d, "exact") for d in exact[p]]
    if len(p) <= 6:
        return []
    hits = []
    for n, dom in by_first.get(p.split()[0], []):
        if len(n) <= 6:
            continue
        short, long_ = (n, p) if len(n) <= len(p) else (p, n)
        if long_.startswith(short + " "):
            hits.append((dom, "prefix"))
    return hits


def site_token(t: dict) -> str:
    if t["trigger_type"] == "fda_510k":
        for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]*", t["trigger_text"]):
            if len(w) >= 3 and w.lower() not in GENERIC_DEVICE_WORDS:
                return w.strip("-")
        return "510(k)"
    for sub, tok in AGENCY_TOKENS:
        if sub.lower() in t.get("agency", "").lower():
            return tok
    return "contract"


def classify(s: dict) -> str:
    if s.get("error") or not s.get("home_status"):
        return "ERROR"
    if s.get("home_has_token") or (
        s.get("search_supported") and (s.get("search_result_links") or 0) > 0
    ):
        return "NO_GAP"
    if s.get("search_supported") and s.get("search_no_results"):
        return "GAP_STRONG"
    return "GAP_HOMEPAGE"


def run_node(mode: str, items: list[dict], out_dir: str, what: str) -> list[dict]:
    """Run jt_site_check.js in `mode` (check | resolve) over items; return its JSON lines."""
    if not items:
        return []
    in_path = os.path.join(out_dir, f"{mode}_input.json")
    out_path = os.path.join(
        out_dir, "site_results.jsonl" if mode == "check" else "resolve_results.jsonl"
    )
    with open(in_path, "w", encoding="utf-8") as fh:
        json.dump(items, fh)
    budget = 60 + 130 * (len(items) // 6 + 1)
    proc = subprocess.run(
        ["node", NODE_HELPER, "--mode", mode, in_path, out_path],
        cwd=HERE,
        timeout=budget,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        text=True,
    )
    res = []
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as fh:
            res = [json.loads(line) for line in fh if line.strip()]
    if proc.returncode != 0:
        if not res:
            raise SourceError(f"{what} helper failed: {proc.stderr.strip()[:300]}")
        print(
            f"WARN {what} helper exit {proc.returncode} (partial results kept): "
            f"{proc.stderr.strip()[:300]}",
            file=sys.stderr,
        )
    return res


def run_site_checks(items: list[dict], out_dir: str) -> dict[str, dict]:
    return {d["domain"]: d for d in run_node("check", items, out_dir, "site check")}


def domain_candidates(party: str) -> list[dict]:
    """Derive up to 3 .com guesses from an applicant/recipient name, each with the phrase(s) the
    homepage must show. Full-name guesses need the distinctive token; truncated guesses need the
    first two name words as a phrase (a bare first word is too easy to collide on)."""
    n = norm_name(
        re.split(r"\b(?:d/?b/?a|doing business as)\b", party or "", flags=re.I)[0]
    )
    words = [w for w in n.split() if w not in {"and"}]
    if not words or n in GENERIC_NAMES:
        return []
    token = next(
        (
            w
            for w in words
            if len(w) >= 3 and w not in GENERIC_NAMES and not w.isdigit()
        ),
        None,
    )
    if not token:
        return []
    out, seen = [], set()

    def add(label: str, need: list[str]):
        if 3 <= len(label) <= 40 and label not in seen:
            seen.add(label)
            out.append({"domain": f"{label}.com", "need": need})

    add("".join(words), [token])
    if len(words) >= 3:
        add("".join(words[:2]), [" ".join(words[:2])])
    if len(words) >= 2 and len(words[0]) >= 5 and words[0] not in GENERIC_NAMES:
        add(words[0], [" ".join(words[:2])])
    return out


def load_set(path: str | None) -> set[str]:
    if not path:
        return set()
    with open(path, encoding="utf-8") as fh:
        return {norm_domain(x) for x in re.split(r"[\s,]+", fh.read()) if x.strip()}


def load_ledger(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def repo_root() -> Path:
    return Path(HERE).resolve().parents[1]


def tmp_roots() -> list[Path]:
    """The repo's .tmp/, plus the main checkout's .tmp/ when running from a git worktree."""
    root = repo_root()
    roots = [root / ".tmp"]
    g = root / ".git"
    if g.is_file():
        m = re.match(r"gitdir:\s*(.+)", g.read_text(encoding="utf-8").strip())
        if m:
            gd = Path(m.group(1))
            gd = (gd if gd.is_absolute() else root / gd).resolve()
            if gd.parent.name == "worktrees":
                roots.append(gd.parent.parent.parent / ".tmp")
    return [r.resolve() for r in roots]


def under_tmp(path: str) -> bool:
    p = Path(path).resolve()
    return any(p.is_relative_to(r) for r in tmp_roots())


def csv_safe(v):
    """Formula-injection guard: prefix ' on string cells that a spreadsheet would evaluate."""
    if isinstance(v, str) and v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--med-chunks")
    ap.add_argument("--con-chunks")
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", required=True)
    ap.add_argument("--exclude-file")
    ap.add_argument("--out-dir")
    ap.add_argument(
        "--max-site-checks", type=int, help="default 200 (600 with --all-parties)"
    )
    ap.add_argument("--min-emp", type=int, default=10)
    ap.add_argument("--max-emp", type=int, default=1000)
    ap.add_argument("--include-ledger", action="store_true")
    ap.add_argument("--ledger")
    ap.add_argument(
        "--no-ledger-write", action="store_true", help="read the ledger, append nothing"
    )
    ap.add_argument(
        "--all-parties",
        action="store_true",
        help="keep every trigger party, not just lead-list matches; derive a site for unmatched",
    )
    ap.add_argument("--max-parties", type=int, default=800)
    ap.add_argument(
        "--only-domains", help="comma list: site-check only these (test aid)"
    )
    a = ap.parse_args(argv)
    since, until = dt.date.fromisoformat(a.since), dt.date.fromisoformat(a.until)
    if since > until:
        ap.error("--since is after --until")
    if not (a.med_chunks or a.con_chunks):
        ap.error("give --med-chunks and/or --con-chunks")
    if a.max_site_checks is None:
        a.max_site_checks = 600 if a.all_parties else 200
    # Absolute: the node helper runs with cwd=HERE, so a relative --out-dir broke (2026-12-06).
    out_dir = os.path.abspath(a.out_dir or str(repo_root() / ".tmp" / "jt_candidates" / a.until))
    a.ledger = a.ledger or str(repo_root() / ".tmp" / "jt_candidates" / "ledger.jsonl")
    for name, path in (("--out-dir", out_dir), ("--ledger", a.ledger)):
        if not under_tmp(path):
            ap.error(f"{name} must resolve under the repo .tmp/ (got {path})")
    os.makedirs(out_dir, exist_ok=True)
    batch = a.until
    counts: dict[str, int] = {}

    # Each entry: one company/domain (or one site-less party) with all its triggers.
    entries: dict[str, dict] = {}

    def add_entry(key, c, t, match_type, source, matched):
        e = entries.setdefault(
            key,
            {
                "c": c,
                "triggers": [],
                "match_type": match_type,
                "domain_source": source,
                "matched_lead": matched,
                "ids": set(),
            },
        )
        if match_type == "exact":
            e["match_type"] = "exact"
        if (t["trigger_type"], t["trigger_id"]) not in e["ids"]:
            e["ids"].add((t["trigger_type"], t["trigger_id"]))
            e["triggers"].append(t)

    try:
        sources = []  # (prefix, fetcher)
        if a.med_chunks:
            sources.append((a.med_chunks, fetch_fda))
        if a.con_chunks:
            sources.append((a.con_chunks, fetch_usaspending))
        parties: dict[tuple, dict] = {}
        for prefix, fetcher in sources:
            src = fetcher.__name__[6:]
            comps = load_companies([prefix])
            counts[f"leads_{src}"] = len(comps)
            triggers = fetcher(since, until)
            counts[f"fetched_{src}"] = len(triggers)
            exact, by_first = build_index(comps)
            for t in triggers:
                key = (src, norm_name(t["party"]) or (t["party"] or "").strip().lower())
                p = parties.setdefault(
                    key,
                    {
                        "party": t["party"],
                        "triggers": [],
                        "comps": comps,
                        "ix": (exact, by_first),
                    },
                )
                p["triggers"].append(t)
    except SourceError as e:
        print(f"FAIL source: {e}", file=sys.stderr)
        return 1
    counts["parties"] = len(parties)

    plist = sorted(
        parties.items(),
        key=lambda kv: (max(t["trigger_date"] for t in kv[1]["triggers"]), kv[0]),
        reverse=True,
    )
    if a.all_parties:
        counts["over_party_ceiling"] = max(0, len(plist) - max(0, a.max_parties))
        plist = plist[: max(0, a.max_parties)]
    to_resolve = []
    for key, p in plist:
        hits = match_party(p["party"], *p["ix"])
        for dom, mtype in hits:
            for t in p["triggers"]:
                add_entry(dom, p["comps"][dom], t, mtype, "lead_list", True)
        if not hits and a.all_parties:
            to_resolve.append((key, p))
    counts["matched"] = sum(1 for e in entries.values() if e["matched_lead"])

    only = (
        {norm_domain(x) for x in a.only_domains.split(",")} if a.only_domains else None
    )
    if a.all_parties:
        items = [
            {"key": "|".join(key), "candidates": domain_candidates(p["party"])}
            for key, p in to_resolve
        ]
        if only is not None:  # test aid: resolve only guesses on the list
            for it in items:
                it["candidates"] = [x for x in it["candidates"] if x["domain"] in only]
        counts["unmatched_parties"] = len(items)
        try:
            resolved = {
                d["key"]: d
                for d in run_node(
                    "resolve",
                    [i for i in items if i["candidates"]],
                    out_dir,
                    "domain resolve",
                )
            }
        except (SourceError, subprocess.TimeoutExpired) as e:
            print(f"FAIL domain resolve: {e}", file=sys.stderr)
            return 1
        for (key, p), it in zip(to_resolve, items):
            dom = norm_domain(resolved.get(it["key"], {}).get("domain") or "")
            if dom and dom in p["comps"]:  # derived site turns out to be a lead company
                c, matched = p["comps"][dom], True
            else:
                c = {
                    "domain": dom,
                    "company": p["party"].strip(),
                    "emp": "",
                    "city": "",
                    "state": "",
                    "contacts": [],
                }
                matched = False
            for t in p["triggers"]:
                add_entry(
                    dom or ("nosite:" + "|".join(key)),
                    c,
                    t,
                    "",
                    "derived" if dom else "none",
                    matched,
                )
        counts["derived_domains"] = sum(
            1 for e in entries.values() if e["domain_source"] == "derived"
        )
        counts["no_site"] = sum(
            1 for e in entries.values() if e["domain_source"] == "none"
        )

    excluded = load_set(a.exclude_file)
    ledger = load_ledger(a.ledger)
    prior = {x["domain"] for x in ledger if x.get("batch") != batch}
    cands, nosite = [], []
    for key, m in entries.items():
        c = m["c"]
        dom = c["domain"]
        e = emp_int(c["emp"])
        if a.all_parties:
            # Range filter only where the lead list gives a count; contacts optional.
            if e is not None and not (a.min_emp <= e <= a.max_emp):
                counts["emp_filtered"] = counts.get("emp_filtered", 0) + 1
                continue
        elif e is None or not (a.min_emp <= e <= a.max_emp) or not c["contacts"]:
            continue
        counts["in_range"] = counts.get("in_range", 0) + 1
        if dom and dom in excluded:
            counts["excluded"] = counts.get("excluded", 0) + 1
            continue
        if dom and dom in prior and not a.include_ledger:
            counts["ledger_skipped"] = counts.get("ledger_skipped", 0) + 1
            continue
        if only is not None and dom not in only:
            continue
        ts = sorted(
            m["triggers"],
            key=lambda t: (t["trigger_date"], t["trigger_id"]),
            reverse=True,
        )
        best = min(c["contacts"], key=lambda x: (x[0], x[1])) if c["contacts"] else None
        x = {
            "c": c,
            "t": ts[0],
            "n": len(ts),
            "match_type": m["match_type"],
            "contact": best,
            "emp": c["emp"] if e is not None else "",
            "domain_source": m["domain_source"],
            "matched_lead": m["matched_lead"],
        }
        (cands if dom else nosite).append(x)
    cands.sort(key=lambda x: (x["t"]["trigger_date"], x["c"]["domain"]), reverse=True)
    counts.setdefault("in_range", 0)
    to_check = cands[: max(0, a.max_site_checks)]
    counts["over_ceiling"] = len(cands) - len(to_check)

    items = [
        {"domain": x["c"]["domain"], "token": site_token(x["t"])} for x in to_check
    ]
    try:
        site = run_site_checks(items, out_dir)
    except (SourceError, subprocess.TimeoutExpired) as e:
        print(f"FAIL site check: {e}", file=sys.stderr)
        return 1
    counts["site_checked"] = len(site)

    rows = []
    checked = [
        (x, it, site.get(it["domain"], {"error": "no site result"}))
        for x, it in zip(to_check, items)
    ]
    checked += [(x, {"domain": "", "token": site_token(x["t"])}, None) for x in nosite]
    for x, it, s in checked:
        c, t = x["c"], x["t"]
        cls = classify(s) if s is not None else "NO_SITE"
        s = s or {}
        counts[cls] = counts.get(cls, 0) + 1
        ct = x["contact"] or ("", "", "", "")
        rows.append(
            {
                "gap_class": cls,
                "trigger_type": t["trigger_type"],
                "trigger_id": t["trigger_id"],
                "trigger_date": t["trigger_date"],
                "trigger_text": t["trigger_text"],
                "trigger_url": t["trigger_url"],
                "trigger_count": x["n"],
                "company": c["company"],
                "domain": c["domain"],
                "domain_source": x["domain_source"],
                "matched_lead": x["matched_lead"],
                "emp": x["emp"],
                "city": c["city"],
                "state": c["state"],
                "match_type": x["match_type"],
                "matched_party": t["party"],
                "contact_name": ct[1],
                "contact_title": ct[2],
                "contact_email": ct[3],
                "site_token": it["token"],
                "home_status": s.get("home_status", ""),
                "final_url": s.get("final_url", ""),
                "home_has_token": s.get("home_has_token", ""),
                "search_url": s.get("search_url", ""),
                "search_supported": s.get("search_supported", ""),
                "search_note": s.get("search_note", ""),
                "search_token_count": s.get("search_token_count", ""),
                "search_result_links": s.get("search_result_links", ""),
                "search_no_results": s.get("search_no_results", ""),
                "copyright": s.get("copyright", ""),
                "viewport": s.get("viewport", ""),
                "generator": s.get("generator", ""),
                "site_error": s.get("error", ""),
            }
        )
    rows.sort(
        key=lambda r: (
            CLASS_ORDER[r["gap_class"]],
            -int(r["trigger_date"].replace("-", "") or 0),
            r["domain"],
            r["company"],
        )
    )
    for r in rows:
        if r["gap_class"] in GAP_CLASSES:
            counts[f"{r['gap_class']}_{r['trigger_type']}"] = (
                counts.get(f"{r['gap_class']}_{r['trigger_type']}", 0) + 1
            )

    with open(
        os.path.join(out_dir, "candidates.csv"), "w", encoding="utf-8", newline=""
    ) as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        w.writeheader()
        w.writerows({k: csv_safe(v) for k, v in r.items()} for r in rows)

    # Ledger: GAP rows only (the ones a batch can use); one row per (domain, batch), so re-runs converge.
    have = {(x["domain"], x.get("batch")) for x in ledger}
    new = [
        r
        for r in rows
        if r["gap_class"] in GAP_CLASSES and (r["domain"], batch) not in have
    ]
    if new and not a.no_ledger_write:
        os.makedirs(os.path.dirname(os.path.abspath(a.ledger)), exist_ok=True)
        with open(a.ledger, "a", encoding="utf-8") as fh:
            for r in new:
                fh.write(
                    json.dumps(
                        {
                            "domain": r["domain"],
                            "batch": batch,
                            "gap_class": r["gap_class"],
                            "trigger_id": r["trigger_id"],
                            "logged": dt.date.today().isoformat(),
                        }
                    )
                    + "\n"
                )
    counts["ledger_written"] = 0 if a.no_ledger_write else len(new)

    summary = "jt_trigger_candidates " + " ".join(f"{k}={v}" for k, v in counts.items())
    if not rows:
        summary += " | no candidates in window (empty CSV)"
    with open(os.path.join(out_dir, "summary.txt"), "w", encoding="utf-8") as fh:
        fh.write(summary + "\n")
    print(summary)
    print(f"out: {os.path.join(out_dir, 'candidates.csv')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
