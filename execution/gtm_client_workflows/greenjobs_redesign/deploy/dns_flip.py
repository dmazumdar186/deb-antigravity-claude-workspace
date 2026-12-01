"""GreenJobs switch day, runbook §2 row 7: flip the four web records to the Pages projects (dry-run by default).

description: For greenjobs.ie and greenjobs.co.uk, makes the apex and `www` web records exactly ONE proxied CNAME to
    the edition's Pages project (`greenjobs-ie.pages.dev` / `greenjobs-uk.pages.dev`, TTL auto). It reads only the
    A / AAAA / CNAME records at those two names; every other record (MX, TXT, `mail.`, `send.`, `alerts.`,
    `_domainkey`, `_dmarc`, CAA, NS, ...) is never written, and a full-zone snapshot of the non-web records is compared
    before and after (any difference exits 1). Extra A/AAAA/CNAME at a web name are deleted first (a CNAME cannot sit
    beside them), then the remaining record is overwritten in place (PUT); if Cloudflare refuses the type change, the
    record is deleted and the CNAME created (a gap of about a second at that one name). Re-runs converge:
    `writes planned: 0` once done. Every write is read back.
inputs: --zone greenjobs.ie|greenjobs.co.uk (repeatable; default both, in that order); --execute (else dry run, GET
    only); env CLOUDFLARE_API_TOKEN (falls back to GREENJOBS_CF_TOKEN, then GREENJOBS_CF_TOKEN_B; never printed) and
    CLOUDFLARE_ACCOUNT_ID (must be GreenJobs' account, pinned below; unset = the pin).
outputs: stdout plan / result lines, with `flip-time <zone>: <ISO UTC>` just before a zone's first write (runbook
    row 8b's T7); `spend: 0.00` (Cloudflare API calls are free). Exit 0 ok, 1 a write or the
    read-back failed, 2 input / gate refused (token, account, a zone outside the account, a paginated or unexpected
    answer). Nothing is written without --execute.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
from datetime import datetime, timezone
import urllib.request
from typing import Any, Callable

CF_API = "https://api.cloudflare.com/client/v4"
ACCOUNT_ID = "6b0991735e0b119bf486ac8a99291402"  # GreenJobs' own Cloudflare account (environments.json, floor walk 1 Dec)
TARGETS = {
    "greenjobs.ie": "greenjobs-ie.pages.dev",
    "greenjobs.co.uk": "greenjobs-uk.pages.dev",
}
WEB_TYPES = ("A", "AAAA", "CNAME")
TOKEN_ENVS = ("CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN", "GREENJOBS_CF_TOKEN_B")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{30,}")

Api = Callable[[str, str, "dict[str, Any] | None"], "dict[str, Any]"]


class Gate(Exception):
    """Input or safety gate: nothing (more) is written; exit 2."""


def token(environ: Any = None) -> str:
    env = os.environ if environ is None else environ
    for name in TOKEN_ENVS:
        v = (env.get(name) or "").strip()
        if v and _TOKEN_RE.search(v):
            print(f"cloudflare token source: {name}", file=sys.stderr)
            return v
    raise Gate(
        "no usable Cloudflare token: "
        + ", ".join(TOKEN_ENVS)
        + " are all unset or placeholders"
    )


def account(environ: Any = None) -> str:
    env = os.environ if environ is None else environ
    acct = (env.get("CLOUDFLARE_ACCOUNT_ID") or "").strip() or ACCOUNT_ID
    if acct != ACCOUNT_ID:
        raise Gate(
            "CLOUDFLARE_ACCOUNT_ID is not GreenJobs' account (" + ACCOUNT_ID + ")"
        )
    return acct


def urllib_api(tok: str) -> Api:
    def call(
        method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {tok}", "User-Agent": "greenjobs-switch/1"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            CF_API + path,
            method=method,
            headers=headers,
            data=None if body is None else json.dumps(body).encode("utf-8"),
        )
        try:
            # host is the fixed CF_API; only the path varies (built from constants and Cloudflare ids)
            with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8"))
            except ValueError:
                return {
                    "success": False,
                    "errors": [{"code": e.code, "message": f"HTTP {e.code}"}],
                }
        except (OSError, ValueError) as e:
            return {
                "success": False,
                "errors": [{"code": 0, "message": type(e).__name__}],
            }

    return call


def errors(r: dict[str, Any]) -> str:
    return (
        "; ".join(f"{e.get('code')}: {e.get('message')}" for e in r.get("errors") or [])
        or "no detail"
    )


def get_all(api: Api, path: str) -> list[dict[str, Any]]:
    """GET every page of a list endpoint (per_page 100); refuses an unsuccessful answer."""
    out: list[dict[str, Any]] = []
    page = 1
    while True:
        sep = "&" if "?" in path else "?"
        r = api("GET", f"{path}{sep}per_page=100&page={page}", None)
        if not r.get("success"):
            raise Gate(f"GET {path.split('?')[0]} refused: {errors(r)}")
        out += r.get("result") or []
        info = r.get("result_info") or {}
        if page >= int(info.get("total_pages") or 1):
            return out
        page += 1


def zone_id(api: Api, zone: str, acct: str) -> str:
    zs = [z for z in get_all(api, f"/zones?name={zone}") if z.get("name") == zone]
    if len(zs) != 1:
        raise Gate(f"{zone}: expected 1 zone, Cloudflare lists {len(zs)}")
    if (zs[0].get("account") or {}).get("id") != acct:
        raise Gate(f"{zone}: the zone is not in GreenJobs' account")
    return zs[0]["id"]


def web_records(api: Api, zid: str, name: str) -> list[dict[str, Any]]:
    recs = [
        r
        for r in get_all(api, f"/zones/{zid}/dns_records?name={name}")
        if r.get("name") == name
    ]
    return [r for r in recs if r.get("type") in WEB_TYPES]


def other_records(api: Api, zid: str, zone: str) -> list[tuple[str, str, str, Any]]:
    """Every record that is NOT an apex/www web record: the set this script must never change."""
    webnames = {zone, f"www.{zone}"}
    return sorted(
        (r["id"], r.get("type", ""), r.get("name", ""), r.get("content"))
        for r in get_all(api, f"/zones/{zid}/dns_records")
        if not (r.get("type") in WEB_TYPES and r.get("name") in webnames)
    )


def desired(name: str, target: str) -> dict[str, Any]:
    return {"type": "CNAME", "name": name, "content": target, "proxied": True, "ttl": 1}


def is_desired(r: dict[str, Any], target: str) -> bool:
    return (
        r.get("type") == "CNAME"
        and r.get("content") == target
        and r.get("proxied") is True
    )


def plan_name(
    recs: list[dict[str, Any]], name: str, target: str
) -> list[tuple[str, str | None, dict[str, Any] | None]]:
    """Writes for one web name: [(method, record id, body)]. Empty when already exactly one proxied CNAME."""
    for (
        r
    ) in (
        recs
    ):  # defence in depth: only web records at this exact name ever reach a write
        if r.get("type") not in WEB_TYPES or r.get("name") != name:
            raise Gate(f"refusing to touch {r.get('type')} {r.get('name')}")
    good = [r for r in recs if is_desired(r, target)]
    keep = good[0] if good else (recs[0] if recs else None)
    ops: list[tuple[str, str | None, dict[str, Any] | None]] = [
        ("DELETE", r["id"], None) for r in recs if keep is None or r["id"] != keep["id"]
    ]
    if keep is None:
        ops.append(("POST", None, desired(name, target)))
    elif not is_desired(keep, target):
        ops.append(("PUT", keep["id"], desired(name, target)))
    return ops


def flip_zone(api: Api, zone: str, acct: str, execute: bool) -> int:
    target = TARGETS[zone]
    zid = zone_id(api, zone, acct)
    before_other = other_records(api, zid, zone)
    planned = 0
    stamped = False
    for name in (f"www.{zone}", zone):
        recs = web_records(api, zid, name)
        print(
            f"{name}: now "
            + (
                ", ".join(
                    f"{r['type']} {r.get('content')} proxied={r.get('proxied')} ttl={r.get('ttl')}"
                    for r in recs
                )
                or "no web record"
            )
        )
        ops = plan_name(recs, name, target)
        planned += len(ops)
        for method, rid, body in ops:
            what = f"{method} {name}" + (
                f" -> CNAME {target} proxied" if body else f" (record {rid})"
            )
            if not execute:
                print(f"  plan: {what}")
                continue
            if not stamped:
                # The flip time, printed just before this zone's first write: runbook row 8b's T7 fallback
                # (`grep -m1 '^flip-time greenjobs.ie' <log>`) when the operator flipped outside the §2 shell.
                print(f"flip-time {zone}: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
                stamped = True
            base = f"/zones/{zid}/dns_records"
            r = api(method, base + (f"/{rid}" if rid else ""), body)
            if not r.get("success") and method == "PUT":
                # Cloudflare refused the in-place type change: delete, then create (about a second at this name)
                print(f"  PUT refused ({errors(r)}): delete + create instead")
                d = api("DELETE", f"{base}/{rid}", None)
                if not d.get("success"):
                    print(f"  FAIL DELETE {name}: {errors(d)}")
                    return 1
                r = api("POST", base, body)
            print(
                f"  {'ok' if r.get('success') else 'FAIL'}: {what}"
                + ("" if r.get("success") else f": {errors(r)}")
            )
            if not r.get("success"):
                return 1
    print(f"{zone}: writes planned: {planned}")
    if not execute or planned == 0:
        return 0
    bad = 0
    for name in (f"www.{zone}", zone):  # read-back
        recs = web_records(api, zid, name)
        ok = len(recs) == 1 and is_desired(recs[0], target)
        print(
            f"  read-back {name}: {'ok' if ok else 'FAIL'} ({len(recs)} web record(s))"
        )
        bad += 0 if ok else 1
    after_other = other_records(api, zid, zone)
    same = after_other == before_other
    print(
        f"  read-back other records (MX/TXT/mail/send/alerts/...): {'unchanged' if same else 'CHANGED'} ({len(after_other)})"
    )
    return 1 if bad or not same else 0


def main(
    argv: list[str] | None = None, api: Api | None = None, environ: Any = None
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--zone",
        action="append",
        choices=list(TARGETS),
        help="default: both, .ie first",
    )
    ap.add_argument(
        "--execute", action="store_true", help="write (else dry run, GET only)"
    )
    a = ap.parse_args(argv)
    try:
        acct = account(environ)
        api = api or urllib_api(token(environ))
        if not a.execute:
            print("DRY RUN: GET only. Add --execute to write.")
        rc = 0
        for z in a.zone or list(TARGETS):
            rc = flip_zone(api, z, acct, a.execute)
            if rc:
                break
    except Gate as e:
        print(f"GATE: {e}", file=sys.stderr)
        rc = 2
    print("spend: 0.00")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
