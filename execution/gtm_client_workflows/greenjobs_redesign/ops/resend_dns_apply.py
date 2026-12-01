"""Add a Resend sending domain's DNS records to GreenJobs' Cloudflare zones: create-only, under one subdomain.

description: Reads resend_domains.py's export (.tmp/greenjobs_resend_dns.json) and, for each --domain (default the
  list-mail domains alerts.greenjobs.ie / alerts.greenjobs.co.uk), adds its records (DKIM TXT, SPF MX + TXT, return
  path CNAME) to the parent zone on the GreenJobs Cloudflare account. Scope guard: every record name must be the
  domain itself or end in ".<domain>" (refused otherwise), so existing records (apex, www, mail., send., MX, _dmarc)
  are never touched. Create-only: an identical record is skipped, nothing is modified or deleted, and a different
  record already on the same name/type is printed as a CONFLICT and left alone (exit 1). Default is a dry run (reads
  the zone, prints the plan); --live creates. DNS-only (proxied=false), spend 0.00 (one ledger row per live run).
  Reuses cf_zone_copy.py's Cloudflare client (retries, pagination) and record normalisation.
inputs: [--domain alerts.greenjobs.ie ...] [--records PATH] [--account-id ID] [--live]
  env: GREENJOBS_CF_TOKEN (never printed)
outputs: stdout one line per record; exit 0 ok, 1 conflict / API error, 2 bad input (nothing written)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cf_zone_copy as Z  # noqa: E402
import common as C  # noqa: E402

DEFAULT_DOMAINS = ["alerts.greenjobs.ie", "alerts.greenjobs.co.uk"]
ZONES = ["greenjobs.ie", "greenjobs.co.uk"]
ACCOUNT_ID = (
    "6b0991735e0b119bf486ac8a99291402"  # GreenJobs' Cloudflare account (runbook T-1)
)
COMMENT = "resend_dns_apply: Resend sending domain records"


def planned(records_path: Path, domains: list[str]) -> dict[str, list[dict]]:
    """{zone: [records]} for the chosen domains only; refuses any name outside <domain>."""
    import json

    raw = json.loads(records_path.read_text(encoding="utf-8"))
    missing = [d for d in domains if not raw.get(d)]
    if missing:
        raise Z.InputError(
            f"no records for {', '.join(missing)} in {records_path} (run resend_domains.py --with-alerts --live first)"
        )
    tmp = records_path.parent / ".resend_dns_apply_subset.json"
    tmp.write_text(json.dumps({d: raw[d] for d in domains}), encoding="utf-8")
    try:
        rows = Z.load_extras(tmp, ZONES)
    finally:
        tmp.unlink(missing_ok=True)
    out: dict[str, list[dict]] = {}
    for r in rows:
        name = C.norm_host(r["name"])
        if not any(name == d or name.endswith("." + d) for d in domains):
            raise Z.InputError(
                f"record {r['type']} {name} is outside {domains}: refused (existing records are never touched)"
            )
        out.setdefault(r["zone"], []).append(r)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--domain",
        action="append",
        help="sending domain (repeatable); default the two alerts.* domains",
    )
    ap.add_argument(
        "--records", default=str(C.REPO / ".tmp" / "greenjobs_resend_dns.json")
    )
    ap.add_argument("--account-id", default=ACCOUNT_ID)
    ap.add_argument(
        "--live",
        action="store_true",
        help="create the missing records (default: dry run)",
    )
    args = ap.parse_args(argv)
    domains = [C.norm_host(d) for d in (args.domain or DEFAULT_DOMAINS)]
    try:
        plan = planned(Path(args.records), domains)
    except (Z.InputError, OSError, ValueError) as e:
        print(f"input: {e}", file=sys.stderr)
        return 2
    import os

    try:
        cf = Z.CF(os.environ.get(Z.TOKEN_ENV, ""))
    except Z.CFError as e:
        print(f"cloudflare: {e}", file=sys.stderr)
        return 2
    bad = 0
    for zone_name, recs in sorted(plan.items()):
        try:
            zone = Z.find_zone(cf, zone_name, args.account_id)
            if not zone:
                print(
                    f"{zone_name}: zone not on account {args.account_id}: nothing done"
                )
                bad += 1
                continue
            existing = cf.paged(f"/zones/{zone['id']}/dns_records")
            to_create, conflicts, _, _ = Z.diff_zone(recs, existing)
            for p in to_create:
                if args.live:
                    cf.call(
                        "POST",
                        f"/zones/{zone['id']}/dns_records",
                        {**Z.create_body(p), "comment": COMMENT},
                    )
                    print(f"{zone_name}: + {p['type']} {p['name']} created")
                else:
                    print(
                        f"{zone_name}: + {p['type']} {p['name']} (dry run, --live creates it)"
                    )
            for p, clash in conflicts:
                bad += 1
                print(
                    f"{zone_name}: ! CONFLICT {p['type']} {p['name']}: existing {', '.join(e['type'] for e in clash)} left alone"
                )
            print(
                f"{zone_name}: {len(to_create)} to create, {len(recs) - len(to_create) - len(conflicts)} already present, {len(conflicts)} conflicts"
            )
        except Z.CFError as e:
            bad += 1
            print(f"{zone_name}: ERROR {e}")
    if args.live:
        C.append_jsonl(
            Z.LEDGER,
            {
                "at": C.now_iso(),
                "script": "resend_dns_apply",
                "service": "cloudflare-dns",
                "spend": 0.00,
                "note": "DNS records, Free zones",
            },
        )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
