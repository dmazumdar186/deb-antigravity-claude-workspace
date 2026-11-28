"""GreenJobs Resend sending domains: list, add the missing ones, export their DNS records.

description: Reads the domains in the GreenJobs Resend team and compares them with
  the target set (transactional `send.` subdomains of both boards; `alerts.` ones
  only with --with-alerts, which waits on Keith's email-plan answer, PLAN_CONTINUITY_v2
  C11). Default is a dry run: it prints what it would add and creates nothing.
  With --live it creates each missing domain in region eu-west-1 (Ireland). Either way
  it writes every known domain's DNS records (name, type, value) to --out so they can be
  copied into GreenJobs' Cloudflare zones. Idempotent: an existing domain is never
  re-created; a run with nothing missing is a no-op apart from refreshing --out.
  Sends no email and costs nothing (domains are free on every Resend plan).
inputs: [--live] [--verify] [--with-alerts] [--out PATH]
  --verify (with --live): ask Resend to check the DNS records of every target domain not yet 'verified'
  (POST /domains/{id}/verify; sends no email; idempotent: a verified domain is skipped)
  env: GREENJOBS_RESEND_TOKEN, else RESEND_API_KEY (in the cloud the proxy injects the key; a placeholder works)
outputs: --out JSON (default .tmp/greenjobs_resend_dns.json); stdout one line per domain;
  exit 0 ok, 1 API error (fail loud)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.resend.com"
REGION = "eu-west-1"
SEND_DOMAINS = ["send.greenjobs.ie", "send.greenjobs.co.uk"]
ALERT_DOMAINS = ["alerts.greenjobs.ie", "alerts.greenjobs.co.uk"]
ROOT = Path(__file__).resolve().parents[4]


def call(method: str, path: str, body: dict | None = None) -> dict:
    key = (
        os.environ.get("GREENJOBS_RESEND_TOKEN")
        or os.environ.get("RESEND_API_KEY")
        or "proxy-injected"
    )
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "greenjobs-ops/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise SystemExit(f"resend {method} {path}: HTTP {exc.code} {detail}") from None
    except urllib.error.URLError as exc:
        raise SystemExit(f"resend {method} {path}: {exc.reason}") from None


def list_domains() -> list[dict]:
    # Resend's domain list is small and unpaginated for a team this size; fail loud if that changes.
    out = call("GET", "/domains")
    if out.get("has_more"):
        raise SystemExit(
            "resend /domains returned has_more: pagination needed, refusing to guess"
        )
    return out.get("data", [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--live", action="store_true", help="create missing domains (default: dry run)"
    )
    ap.add_argument(
        "--with-alerts", action="store_true", help="also the alerts.* list-mail domains"
    )
    ap.add_argument(
        "--verify",
        action="store_true",
        help="with --live: trigger Resend's DNS check on unverified domains",
    )
    ap.add_argument("--out", default=str(ROOT / ".tmp" / "greenjobs_resend_dns.json"))
    args = ap.parse_args()

    target = SEND_DOMAINS + (ALERT_DOMAINS if args.with_alerts else [])
    existing = {d["name"]: d for d in list_domains()}

    for name in target:
        if name in existing:
            print(
                f"{name}: exists ({existing[name].get('status')}, {existing[name].get('region')})"
            )
        elif args.live:
            created = call("POST", "/domains", {"name": name, "region": REGION})
            existing[name] = created
            print(f"{name}: created in {REGION}")
        else:
            print(f"{name}: missing (dry run, --live creates it in {REGION})")

    if args.verify:
        for name in target:
            dom = existing.get(name)
            if not dom or dom.get("status") == "verified":
                continue
            if args.live:
                call("POST", f"/domains/{dom['id']}/verify")
                print(f"{name}: DNS check requested")
            else:
                print(
                    f"{name}: {dom.get('status')} (dry run, --live --verify asks Resend to check)"
                )

    records: dict[str, list[dict]] = {}
    for name, dom in sorted(existing.items()):
        detail = call("GET", f"/domains/{dom['id']}")
        records[name] = [
            {
                k: r.get(k)
                for k in ("record", "type", "name", "value", "priority", "status")
            }
            for r in detail.get("records", [])
        ]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"dns records for {len(records)} domain(s) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
