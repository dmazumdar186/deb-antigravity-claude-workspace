"""GreenJobs switch day, runbook §2 row 7 step 1: attach the four custom domains to the Pages projects (dry-run default).

description: Adds `www.greenjobs.ie` + `greenjobs.ie` to Pages project `greenjobs-ie` and `www.greenjobs.co.uk` +
    `greenjobs.co.uk` to `greenjobs-uk` (POST /pages/projects/<p>/domains), only those missing, then reads the domain
    list back. Cloudflare's Pages docs (custom-domains page, read 1 Dec 2026): "If your site is already managed as a
    Cloudflare zone, the CNAME record will be added automatically after you confirm your DNS record" and, for an apex,
    "Cloudflare will proceed by creating a CNAME record for you"; the page says nothing about the API or an existing
    record. So adding a domain MAY change a live web record: this runs inside row 7 (after the import and the
    reconcile), immediately before `dns_flip.py`, never earlier. It snapshots the four web records (A/AAAA/CNAME only)
    before the POSTs and compares after; a change is reported loudly (exit 3: run dns_flip.py --execute now, it
    converges). It never writes a DNS record itself.
inputs: --project greenjobs-ie|greenjobs-uk (repeatable; default both); --execute (else dry run, GET only); env
    CLOUDFLARE_API_TOKEN (fallback GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B; never printed) and CLOUDFLARE_ACCOUNT_ID
    (must be GreenJobs' account; unset = the pin in dns_flip.py).
outputs: stdout plan / result lines, `spend: 0.00`. Exit 0 ok (all 4 listed; status pending until the flip is
    normal), 1 a POST or the read-back failed, 2 input / gate refused, 3 domains attached but Pages changed a web record.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dns_flip as F  # noqa: E402

DOMAINS = {
    "greenjobs-ie": ("greenjobs.ie", ["www.greenjobs.ie", "greenjobs.ie"]),
    "greenjobs-uk": ("greenjobs.co.uk", ["www.greenjobs.co.uk", "greenjobs.co.uk"]),
}


def listed(api: F.Api, acct: str, project: str) -> dict[str, str]:
    """The project's custom domains (this endpoint takes no per_page/page options; a project has a handful)."""
    r = api("GET", f"/accounts/{acct}/pages/projects/{project}/domains", None)
    if not r.get("success"):
        raise F.Gate(f"GET {project} domains refused: {F.errors(r)}")
    return {d.get("name"): str(d.get("status")) for d in r.get("result") or []}


def snapshot(api: F.Api, acct: str, zone: str) -> list[tuple[Any, ...]]:
    zid = F.zone_id(api, zone, acct)
    return sorted(
        (r.get("name"), r.get("type"), r.get("content"), r.get("proxied"))
        for n in (f"www.{zone}", zone)
        for r in F.web_records(api, zid, n)
    )


def run_project(api: F.Api, acct: str, project: str, execute: bool) -> int:
    zone, names = DOMAINS[project]
    have = listed(api, acct, project)
    missing = [n for n in names if n not in have]
    print(f"{project}: listed {sorted(have) or 'none'}; to add {missing or 'none'}")
    if not execute:
        for n in missing:
            print(
                f'  plan: POST /accounts/<acct>/pages/projects/{project}/domains {{"name": "{n}"}}'
            )
        return 0
    before = snapshot(api, acct, zone)
    for n in missing:
        r = api(
            "POST", f"/accounts/{acct}/pages/projects/{project}/domains", {"name": n}
        )
        msg = F.errors(r)
        ok = r.get("success") or "already" in msg.lower()
        print(
            f"  {'ok' if ok else 'FAIL'}: add {n}"
            + ("" if r.get("success") else f" ({msg})")
        )
        if not ok:
            return 1
    now = listed(api, acct, project)
    bad = [n for n in names if n not in now]
    for n in names:
        print(f"  read-back {n}: {now.get(n, 'MISSING')}")
    after = snapshot(api, acct, zone)
    if after != before:
        print(
            f"  DNS CHANGED BY PAGES on {zone}: before {before} after {after}. Run dns_flip.py --zone {zone} --execute NOW"
        )
        return 1 if bad else 3
    print(f"  web records on {zone}: unchanged")
    return 1 if bad else 0


def main(
    argv: list[str] | None = None, api: F.Api | None = None, environ: Any = None
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", action="append", choices=list(DOMAINS))
    ap.add_argument(
        "--execute", action="store_true", help="write (else dry run, GET only)"
    )
    a = ap.parse_args(argv)
    rc = 0
    try:
        acct = F.account(environ)
        api = api or F.urllib_api(F.token(environ))
        if not a.execute:
            print("DRY RUN: GET only. Add --execute to write.")
        for p in a.project or list(DOMAINS):
            r = run_project(api, acct, p, a.execute)
            rc = max(
                rc, r
            )  # 3 ("Pages rewrote DNS: flip now") must survive a later failure (audit 1 Dec)
            if r == 1:
                break
    except F.Gate as e:
        print(f"GATE: {e}", file=sys.stderr)
        rc = 2
    print("spend: 0.00")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
