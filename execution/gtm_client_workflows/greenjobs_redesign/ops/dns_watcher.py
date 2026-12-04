"""GreenJobs DNS watcher: nameserver move to Cloudflare, with mail records held to the inventory.

description: Each run reads NS, MX and TXT for the 10 domains over public
  DNS-over-HTTPS and compares them with the target state: nameservers on
  Cloudflare (*.ns.cloudflare.com) and MX + SPF identical to the 2026-11-20
  zone inventory. When a domain first reaches the target it drafts one short
  "done, checked" email to Diana (outbox; live only with --send). Any MX or
  SPF difference from the inventory drafts an operator alert and exits 2
  (fail loud); a lookup that fails 6 runs in a row also alerts. Idempotent:
  a domain is announced to Diana once, a given drift once (a new drift alerts
  again), and an unchanged run rewrites nothing but the timestamps.
  --parity (the migration guard, dns_parity.py): every baseline name/type and every
  Cloudflare record, live on dns.google AND cloudflare-dns.com, vs the Cloudflare zone and
  LIVE_BASELINE_2026-12-04.json (post-cutover); delegation, zone status, www 200, MX + SPF. Read-only
  (Cloudflare GET only). --self-test runs the offline fixtures (wrong MX, missing record,
  TXT split, wildcard, exclusion, extra record, mixed NS, www streak) and exits 1 on any miss.
  --write-baseline OUT --reason TEXT: write a fresh parity baseline from the Cloudflare zones
  (GET only) after an approved change (e.g. the 3 Dec cutover); run --parity right after.
  --send is REFUSED (exit 3): operator rule 2026-11-26, nothing is ever sent by code;
  drafts stay in the local outbox and the operator reports in chat.
inputs: [--state-dir DIR] [--baseline JSON] [--domains d1,d2] [--parity [--guard-dir DIR]
  [--exclusions JSON]] [--write-baseline OUT --reason TEXT] [--self-test]; env GREENJOBS_CF_TOKEN (--parity only, never printed)
outputs: <state>/dns_state.json, <state>/outbox.jsonl (local drafts only);
  --parity: .tmp/greenjobs_guard/parity_state.json; stdout one line per domain (OK / DRIFT);
  exit 0 ok, 2 drift (mail drift, parity drift or persistent lookup failure), 3 --send refused
Schedule: every 10 minutes with --parity (SYNTHESIS §3), e.g. a cron on the operator's machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common as C  # noqa: E402
from notify import Notifier  # noqa: E402

CF_NS_SUFFIX = ".ns.cloudflare.com"
LOOKUP_FAIL_ALERT_AFTER = 6  # consecutive failed runs (1 h at a 10-minute cadence)

DIANA_SUBJECT = "{domain}: move done and checked"
DIANA_BODY = """Hi Diana,

{domain} now points to Cloudflare. I checked it from public DNS at {checked} UTC: the email settings (MX and SPF) are the same as before, so mail is unaffected.

Nothing else is needed for this domain.

Debanjan
Founder, ProdCraft
debanjan@prodcraft.fyi
"""
ALERT_SUBJECT = "GreenJobs ALERT: mail records differ on {domain}"
ALERT_BODY = """Mail DNS on {domain} differs from the 2026-11-20 inventory.

MX expected: {mx_want}
MX observed: {mx_got}
SPF expected: {spf_want}
SPF observed: {spf_got}
Nameservers: {ns}
Checked: {checked} UTC

Runbook: deliverables/greenjobs_migration_2026-11-06/ROLLBACK_RUNBOOK.md (and build/CUTOVER_RUNBOOK.md).
"""
LOOKUP_SUBJECT = "GreenJobs ALERT: DNS lookups failing for {domain}"
LOOKUP_BODY = "Public DNS lookups for {domain} have failed {n} runs in a row (last error: {err}). Checked: {checked} UTC.\n"


def check_domain(
    dom: str, base: dict[str, list[str]], fetch: C.Fetch
) -> dict[str, Any]:
    ns, mx, txt = (C.doh(dom, t, fetch) for t in ("NS", "MX", "TXT"))
    if not (ns["ok"] and mx["ok"] and txt["ok"]):
        err = next(r.get("error") for r in (ns, mx, txt) if not r["ok"])
        return {"lookup_ok": False, "error": err}
    got_ns = sorted(C.norm_host(x) for x in ns["data"])
    got_mx, got_spf = C.norm_mx(mx["data"]), C.spf_of(txt["data"])
    return {
        "lookup_ok": True,
        "ns": got_ns,
        "mx": got_mx,
        "spf": got_spf,
        "on_cloudflare": bool(got_ns) and all(n.endswith(CF_NS_SUFFIX) for n in got_ns),
        "mx_ok": got_mx == base["mx"],
        "spf_ok": got_spf == base["spf"],
    }


def run(
    state_dir: Path,
    fetch: C.Fetch | None = None,
    send: bool = False,
    baseline: dict[str, Any] | None = None,
    domains: list[str] | None = None,
    notifier: Notifier | None = None,
) -> dict[str, Any]:
    base = baseline or C.inventory_baseline()
    nt = notifier or Notifier(state_dir, send=send)
    path = Path(state_dir) / "dns_state.json"
    state = C.read_json(path, {}) or {}
    doms = state.setdefault("domains", {})
    checked = C.now_iso()
    events: list[str] = []
    loud = False
    for dom in domains or C.DOMAINS:
        st = doms.setdefault(
            dom,
            {
                "status": "pending",
                "notified_at": None,
                "fail_streak": 0,
                "last_drift": None,
            },
        )
        r = check_domain(dom, base[dom], fetch or C.http_get)
        st["last_checked"] = checked
        if not r["lookup_ok"]:
            st["fail_streak"] = st.get("fail_streak", 0) + 1
            st["last_error"] = r["error"]
            if st["fail_streak"] >= LOOKUP_FAIL_ALERT_AFTER:
                loud = True
                st["fail_since"] = st.get("fail_since") or checked
                key = f"lookup-fail:{dom}:{st['fail_since']}"
                nt.queue(
                    key,
                    "OPS_ALERT_EMAIL",
                    LOOKUP_SUBJECT.format(domain=dom),
                    LOOKUP_BODY.format(
                        domain=dom, n=st["fail_streak"], err=r["error"], checked=checked
                    ),
                    "ops_alert",
                    LOOKUP_BODY,
                )
            events.append(
                f"{dom}: lookup failed ({r['error']}), streak {st['fail_streak']}"
            )
            continue
        st.update(
            {
                "fail_streak": 0,
                "fail_since": None,
                "ns": r["ns"],
                "mx_ok": r["mx_ok"],
                "spf_ok": r["spf_ok"],
                "on_cloudflare": r["on_cloudflare"],
            }
        )
        if not (r["mx_ok"] and r["spf_ok"]):
            loud = True
            fp = hashlib.sha256(json.dumps([r["mx"], r["spf"]]).encode()).hexdigest()[
                :16
            ]
            res = nt.queue(
                f"mail-drift:{dom}:{fp}",
                "OPS_ALERT_EMAIL",
                ALERT_SUBJECT.format(domain=dom),
                ALERT_BODY.format(
                    domain=dom,
                    mx_want=base[dom]["mx"],
                    mx_got=r["mx"],
                    spf_want=base[dom]["spf"],
                    spf_got=r["spf"],
                    ns=r["ns"],
                    checked=checked,
                ),
                "ops_alert",
                ALERT_BODY,
            )
            st["last_drift"] = fp
            events.append(
                f"{dom}: MAIL DRIFT mx_ok={r['mx_ok']} spf_ok={r['spf_ok']} (alert {res})"
            )
            continue
        st["last_drift"] = None
        if r["on_cloudflare"]:
            if st["status"] != "moved":
                st["status"], st["moved_at"] = "moved", checked
            done = st.get("notified_mode") == "sent" or (not nt.send and st.get("notified_at"))
            if not done:
                res = nt.queue(
                    f"dns-done:{dom}",
                    "DIANA_EMAIL",
                    DIANA_SUBJECT.format(domain=dom),
                    DIANA_BODY.format(
                        domain=dom, checked=checked.replace("T", " ").rstrip("Z")
                    ),
                    "diana_dns_done",
                    DIANA_BODY,
                )
                if res in ("drafted", "sent", "duplicate"):
                    st["notified_at"] = checked
                    st["notified_mode"] = "sent" if (nt.send and res == "duplicate") else (res if res != "duplicate" else st.get("notified_mode") or "drafted")
                events.append(f"{dom}: moved, mail intact (Diana email {res})")
            else:
                events.append(f"{dom}: moved, mail intact (already notified)")
        else:
            events.append(f"{dom}: pending (ns {', '.join(r['ns'])})")
    state["last_run"] = checked
    C.write_json(path, state)
    return {"events": events, "loud": loud, "state": state}


def parity_main(
    domains: list[str] | None,
    guard_dir: Path | None,
    exclusions: Path | None,
    baseline: Path | None,
) -> int:
    import os

    import dns_parity as P
    from uptime_probe import _live_get

    try:
        token = C.cf_token(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
    except C.CfTokenError as e:
        print(f"parity: DRIFT {e}; cannot read the Cloudflare zones", file=sys.stderr)
        return 2
    try:
        cfz = P.load_cf_zones(token, domains)
    except Exception as e:  # API down / bad token: the guard cannot vouch for anything -> fail loud
        print(f"parity: DRIFT Cloudflare API read failed: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    base = C.read_json(baseline or P.BASELINE)
    ex = P.load_exclusions(exclusions or P.EXCLUSIONS)
    gd = guard_dir or P.GUARD_DIR
    out = P.run_parity(base, cfz, C.http_get, _live_get, ex, gd / "parity_state.json", domains)
    print("\n".join(out["lines"]))
    print(f"parity: {'DRIFT' if out['drift'] else 'OK'}; state {gd / 'parity_state.json'}")
    return 2 if out["drift"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state-dir", type=Path, default=C.STATE_DIR)
    ap.add_argument(
        "--send",
        action="store_true",
        help="DISABLED (operator rule 2026-11-26): exits 3, nothing is sent",
    )
    ap.add_argument("--parity", action="store_true", help="run the read-only migration parity guard")
    ap.add_argument("--guard-dir", type=Path, help="parity state dir (default .tmp/greenjobs_guard)")
    ap.add_argument("--exclusions", type=Path, help="parity exclusions JSON (default ops/dns_parity_exclusions.json)")
    ap.add_argument("--write-baseline", type=Path, help="write a fresh parity baseline from Cloudflare to this path")
    ap.add_argument("--reason", help="why the baseline is refreshed (required with --write-baseline)")
    ap.add_argument("--self-test", action="store_true", help="offline parity fixtures; exit 1 on any miss")
    ap.add_argument(
        "--baseline",
        type=Path,
        help="JSON {domain: {mx, spf}} replacing the inventory (an approved mail change)",
    )
    ap.add_argument("--domains", help="comma list (default: all 10)")
    a = ap.parse_args(argv)
    if a.send:
        from notify import refuse_send

        return refuse_send("dns_watcher.py")
    doms = a.domains.split(",") if a.domains else None
    if a.self_test:
        import tempfile

        import dns_parity as P

        with tempfile.TemporaryDirectory() as td:
            return P.self_test(Path(td))
    if a.write_baseline:
        if not a.reason:
            print("--write-baseline needs --reason (recorded in the baseline)", file=sys.stderr)
            return 3
        import dns_parity as P

        token = C.cf_token(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
        snap = P.snapshot_baseline(P.load_cf_zones(token, doms), C.http_get, a.reason, doms)
        C.write_json(a.write_baseline, snap)
        print(f"baseline written: {a.write_baseline} ({sum(len(d['answers']) for d in snap['domains'].values())} name/types)")
        return 0
    if a.parity:
        return parity_main(doms, a.guard_dir, a.exclusions, a.baseline)
    base = C.read_json(a.baseline) if a.baseline else None
    out = run(a.state_dir, baseline=base, domains=doms)
    print("\n".join(out["events"]))
    return 2 if out["loud"] else 0


if __name__ == "__main__":
    sys.exit(main())
