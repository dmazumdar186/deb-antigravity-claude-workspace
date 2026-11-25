"""Build Cloudflare-importable BIND zone files for GreenJobs' 10 domains (read-only on the internet).

description: Source priority per record: (1) the DNS-panel screenshot value when
  fully readable (panel_records_2026-11-25.json, hand-copied from
  evidence/dns_step1_2026-11-25.md); (2) else a public Cloudflare DoH lookup of
  that exact name/type, accepted only if it agrees with every readable part of
  the panel row (prefix of the value, MX priority, SRV numbers); (3) else the
  record is left OUT and listed as UNRESOLVED. greenjobs.co.uk has no panel
  rows (LetsHost ticket 8022211 open), so its zone is public DNS only; the same
  public probe list also runs on greenjobs.ie to catch rows the scroll captures
  may have skipped. SOA and NS are never written (Cloudflare sets them). Panel
  TTLs are kept; DoH-only TTLs are the highest seen today or on 2026-11-20
  (resolver TTLs count down, so this is a floor of the real TTL).
  Read-only: public DoH GETs only; no provider, Cloudflare or wrangler call; spend 0.
inputs: [--out DIR]  (default zones_2026-11-25 next to this file)
outputs: <out>/<domain>.zone (10), <out>/resolution.json (machine ledger),
  <out>/README.md (regenerated; checker block filled by check_zones.py --readme)
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_zones import MARK_BEGIN, MARK_END, doh, norm, txt_join  # noqa: E402

HERE = Path(__file__).resolve().parent
PANEL = HERE / "panel_records_2026-11-25.json"
INVENTORY = HERE / "zone_inventory_2026-11-20.json"
DOMAINS = [
    "greenjobs.ie",
    "greenjobs.co.uk",
    "conservationjobsuk.com",
    "ecologyjobsuk.com",
    "environmentaljobsuk.com",
    "renewableenergyjobsuk.com",
    "solarjobsuk.com",
    "windjobsuk.com",
    "wastejobsuk.com",
    "waterjobsuk.com",
]
PROBE_DOMAINS = (
    "greenjobs.ie",
    "greenjobs.co.uk",
)  # cPanel-hosted zones without a complete panel list
TYPE_ORDER = ["A", "AAAA", "CNAME", "MX", "TXT", "SRV", "CAA"]
PROXY_TAG = "cf_tags=cf-proxied:false"


# ---------------------------------------------------------------- helpers


def il_fold(s: str) -> str:
    return s.replace("I", "l")


def fmt_rdata(rtype: str, value: str) -> str:
    """Zone-file rdata. TXT is quoted and split into <=255-byte strings; host names stay absolute."""
    if rtype == "TXT":
        text = txt_join(value) if value.startswith('"') else value
        esc = text.replace("\\", "\\\\").replace('"', '\\"')
        chunks = [esc[i : i + 255] for i in range(0, len(esc), 255)] or [""]
        return " ".join(f'"{c}"' for c in chunks)
    if rtype in ("CNAME",):
        return value if value.endswith(".") else value + "."
    if rtype == "MX":
        p, h = value.split()
        return f"{p} {h if h.endswith('.') else h + '.'}"
    if rtype == "SRV":
        a, b, c, h = value.split()
        return f"{a} {b} {c} {h if h.endswith('.') else h + '.'}"
    return value


def rec(
    name: str, rtype: str, value: str, ttl: int, source: str, note: str = ""
) -> dict[str, Any]:
    return {
        "name": name,
        "type": rtype,
        "value": value,
        "ttl": int(ttl),
        "source": source,
        "note": note,
    }


# ---------------------------------------------------------------- panel rows


def resolve_row(
    row: dict[str, Any], fetch_cache: dict
) -> tuple[dict | None, dict | None]:
    """(record, None) or (None, unresolved-entry) for one panel row."""
    rtype = row["type"]
    name_full = row.get("name")
    value_full = row.get("value")
    if name_full and value_full and not row.get("value_il_ambiguous"):
        return (
            rec(name_full, rtype, value_full, row["ttl"], "panel", f"row {row['row']}"),
            None,
        )
    shown_name = name_full or (row.get("name_prefix", "") + "[cut off]")
    qname = name_full or row.get("name_candidate")
    base = {
        "row": row["row"],
        "type": rtype,
        "panel_name": shown_name,
        "panel_value": value_full or (row.get("value_prefix", "") + "[cut off]"),
        "ttl": row["ttl"],
    }
    if not qname:
        return None, {
            **base,
            "why": "name cut off in the screenshot (random hash label); "
            "a cut-off name cannot be looked up in public DNS",
        }
    res = fetch_cache.setdefault((qname, rtype), doh(qname, rtype))
    if not res["ok"]:
        return None, {
            **base,
            "why": f"public lookup of {qname} {rtype} failed ({res.get('error')})",
        }
    answers = [a["data"] for a in res["answers"]]
    if not answers:
        why = "NXDOMAIN" if res["status"] == 3 else "no record of this type"
        return None, {**base, "why": f"public lookup of {qname} {rtype}: {why}"}
    if (
        value_full
    ):  # name was cut off or value had I/l ambiguity: public value must equal the panel value
        want = norm(rtype, value_full)
        hits = [a for a in answers if (il_fold(norm(rtype, a)) == il_fold(want))]
    else:
        pre = row["value_prefix"]
        pre_n = pre.lower() if rtype != "TXT" else pre
        hits = [
            a
            for a in answers
            if norm(rtype, a).startswith(pre_n.rstrip(".") if rtype != "TXT" else pre_n)
        ]
    if len(hits) != 1:
        shown = "; ".join(answers)
        return None, {
            **base,
            "why": f"public {qname} {rtype} = {shown!r}: "
            f"{'does not agree with' if not hits else 'several values fit'} the readable panel part "
            "(record changed since the screenshot, or the cut-off name completes differently)",
        }
    note = f"row {row['row']}; value completed from public DNS"
    if not name_full:
        note += f"; name completed from cut-off '{row['name_prefix']}' and confirmed by public DNS"
    return rec(qname, rtype, hits[0], row["ttl"], "doh", note), None


# ---------------------------------------------------------------- public probes


def probe_keys(d: str) -> list[tuple[str, str]]:
    hosts = [
        "www",
        "mail",
        "webmail",
        "ftp",
        "cpanel",
        "whm",
        "webdisk",
        "cpcalendars",
        "cpcontacts",
        "autodiscover",
        "autoconfig",
        "localhost",
        "admin",
        "blog",
        "old",
        "smtp",
        "imap",
        "pop",
        "shop",
        "jobs",
        "dev",
        "staging",
        "test",
        "api",
        "m",
    ]
    sub_hosts = [
        "www",
        "mail",
        "webmail",
        "ftp",
        "cpanel",
        "whm",
        "webdisk",
        "cpcalendars",
        "cpcontacts",
        "autodiscover",
        "autoconfig",
    ]
    apexes = [d, f"blog.{d}", f"old.{d}"]
    names = (
        {d}
        | {f"{h}.{d}" for h in hosts}
        | {f"{h}.{a}" for a in apexes[1:] for h in sub_hosts}
    )
    keys: set[tuple[str, str]] = set()
    for n in names:
        keys |= {(n, "CNAME"), (n, "A"), (n, "AAAA")}
    for a in apexes:
        keys |= {(a, "MX"), (a, "TXT"), (a, "CAA"), (f"_dmarc.{a}", "TXT")}
        for s in ("_autodiscover", "_caldav", "_caldavs", "_carddav", "_carddavs"):
            keys |= {(f"{s}._tcp.{a}", "SRV"), (f"{s}._tcp.{a}", "TXT")}
        for p in ("", "www."):
            keys.add((f"_acme-challenge.{p}{a}", "TXT"))
    for sel in (
        "default",
        "selector1",
        "selector2",
        "google",
        "k1",
        "mail",
        "dkim",
        "s1",
        "s2",
        "x",
    ):
        keys |= {(f"{sel}._domainkey.{d}", "TXT"), (f"{sel}._domainkey.{d}", "CNAME")}
    for s in ("_submission", "_imap", "_imaps", "_pop3", "_pop3s"):
        keys.add((f"{s}._tcp.{d}", "SRV"))
    keys.add((f"_cpanel-dcv-test-record.{d}", "TXT"))
    return sorted(keys)


def run_probes(
    d: str, skip: set[tuple[str, str]], inv_ttl: dict
) -> tuple[list[dict], dict]:
    wild = doh(f"zz-{uuid.uuid4().hex[:10]}.{d}", "A")
    meta = {
        "wildcard_test": (
            "NXDOMAIN"
            if wild.get("status") == 3
            else ("answered" if wild["ok"] else "failed")
        )
    }
    if not wild["ok"] or wild["status"] != 3:
        meta["skipped"] = (
            "wildcard or failed wildcard test: probing would only see synthesized answers"
        )
        return [], meta
    keys = [k for k in probe_keys(d) if k not in skip]
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = dict(zip(keys, ex.map(lambda k: doh(*k), keys)))
    failed = sorted(f"{n} {t}" for (n, t), r in res.items() if not r["ok"])
    meta.update(probed=len(keys), failed=failed)
    cname_names = {
        n for (n, t), r in res.items() if t == "CNAME" and r["ok"] and r["answers"]
    }
    out = []
    for (n, t), r in sorted(res.items()):
        if not r["ok"] or not r["answers"]:
            continue
        if t != "CNAME" and n in cname_names:
            continue  # alias chain, not a record at this name
        for a in r["answers"]:
            ttl = max([x for x in (a.get("ttl"), inv_ttl.get((n, t))) if x] or [3600])
            out.append(
                rec(
                    n,
                    t,
                    a["data"],
                    ttl,
                    "doh",
                    "public probe; not in the panel screenshots",
                )
            )
    return out, meta


# ---------------------------------------------------------------- 20 Nov inventory


def inventory_rrsets() -> (
    tuple[dict[tuple[str, str], list[str]], dict[tuple[str, str], int], dict]
):
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))
    sets, ttls, status = {}, {}, {}
    for dom in inv["domains"]:
        for key, v in dom.get("dns", {}).items():
            name, rtype = key.split("|")
            name = name.lower()
            status[(name, rtype)] = v.get("status")
            ans = v.get("answers", [])
            if rtype != "CNAME" and any(a["type"] == "CNAME" for a in ans):
                continue  # answer came through an alias
            vals = [a["data"] for a in ans if a["type"] == rtype]
            if vals:
                sets[(name, rtype)] = vals
                ttls[(name, rtype)] = max(
                    a.get("ttl") or 0 for a in ans if a["type"] == rtype
                )
    return sets, ttls, status


def diff_vs_inventory(inv_sets: dict, inv_status: dict) -> list[dict[str, Any]]:
    """Re-query every 2026-11-20 key today; report rrsets that changed, disappeared or appeared."""
    keys = sorted(inv_status)
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = dict(zip(keys, ex.map(lambda k: doh(*k), keys)))
    rows = []
    for k in keys:
        r = res[k]
        if not r["ok"]:
            rows.append(
                {
                    "name": k[0],
                    "type": k[1],
                    "change": "lookup failed today",
                    "was": inv_sets.get(k, []),
                    "now": [],
                }
            )
            continue
        if k[1] != "CNAME" and r["cname"]:
            now = []
        else:
            now = [a["data"] for a in r["answers"]]
        was = inv_sets.get(k, [])
        if k[1] == "SOA":
            if was != now:
                rows.append(
                    {
                        "name": k[0],
                        "type": "SOA",
                        "change": "serial/contents changed (zone edited)",
                        "was": was,
                        "now": now,
                    }
                )
            continue
        a, b = {norm(k[1], x) for x in was}, {norm(k[1], x) for x in now}
        if a == b:
            continue
        change = (
            "disappeared" if a and not b else ("appeared" if b and not a else "changed")
        )
        rows.append(
            {"name": k[0], "type": k[1], "change": change, "was": was, "now": now}
        )
    return rows


# ---------------------------------------------------------------- output


def zone_text(d: str, recs: list[dict], unresolved: list[dict], stamp: str) -> str:
    lines = [
        f"; {d} -- import-ready zone (BIND) for Cloudflare 'Import DNS records'",
        f"; Built {stamp} by build_zones.py. SOA and NS deliberately omitted (Cloudflare sets them).",
        "; Every A/AAAA/CNAME carries cf_tags=cf-proxied:false: import as DNS only; proxy nothing on day one.",
        f"; Records: {len(recs)} ({sum(r['source'] == 'panel' for r in recs)} from panel screenshots, "
        f"{sum(r['source'] == 'doh' for r in recs)} from public DNS 2026-11-25). "
        f"UNRESOLVED and left out: {len(unresolved)} (see README.md).",
        f"$ORIGIN {d}.",
        "",
    ]
    order = {t: i for i, t in enumerate(TYPE_ORDER)}

    def owner(n: str) -> str:
        return "@" if n == d else n[: -len(d) - 1]

    def key(r):
        return (order.get(r["type"], 99), r["name"] != d, r["name"], r["value"])

    for r in sorted(recs, key=key):
        line = f"{owner(r['name'])}\t{r['ttl']}\tIN\t{r['type']}\t{fmt_rdata(r['type'], r['value'])}"
        tags = [PROXY_TAG] if r["type"] in ("A", "AAAA", "CNAME") else []
        tags.append(f"src={r['source']}" + (f" ({r['note']})" if r["note"] else ""))
        lines.append(f"{line}\t; {' '.join(tags)}")
    return "\n".join(lines) + "\n"


def cell(v: Any) -> str:
    s = "; ".join(v) if isinstance(v, list) else str(v)
    s = s.replace("|", "\\|")
    return s if len(s) <= 90 else s[:87] + "..."


def readme_text(per: dict, inv_diff: list[dict], stamp: str) -> str:
    L = [
        "# GreenJobs zone files, import-ready (2026-11-25)",
        "",
        f"Internal. Built {stamp} by `../build_zones.py` from the DNS-panel screenshot transcription "
        "(`../../../evidence/dns_step1_2026-11-25.md`, hand-copied into `../panel_records_2026-11-25.json`) and "
        "public Cloudflare DNS-over-HTTPS lookups made today. Nothing was changed at any provider; no Cloudflare or "
        "wrangler call was made. Re-run: `python3 build_zones.py` then `python3 check_zones.py --readme "
        "zones_2026-11-25/README.md` (both in `build/dns/`).",
        "",
        "## How to use",
        "",
        "1. Cloudflare dashboard, zone for the domain, DNS, Records, Import and Export, upload `<domain>.zone`. "
        'Leave "Proxy imported DNS records" unticked; every A/AAAA/CNAME line also carries `cf_tags=cf-proxied:false`.',
        "2. Before the nameserver change, add every UNRESOLVED record below by hand once its full value is known "
        "(from the host's zone export), or confirm it is not needed.",
        "3. Diff the imported zone against the live one (runbook Fri 27 Nov step); `check_zones.py` does the "
        "public half of that.",
        "",
        "Source rules: panel value when fully readable; else a public lookup of that exact name/type, accepted only "
        "when it agrees with every readable part of the panel row; else left out and listed as UNRESOLVED. A cut-off "
        "value is never imported as if complete. TTLs: panel TTL where there is a panel row; for public-only records "
        "the highest TTL seen on 20 or 25 Nov (resolvers count TTLs down, so this can be lower than the real one).",
        "",
        "## Record counts",
        "",
        "| Domain | Panel rows (excl. NS/SOA) | In zone: from panel | In zone: from public DNS | UNRESOLVED (left out) | Zone total |",
        "|---|---|---|---|---|---|",
    ]
    for d in DOMAINS:
        p = per[d]
        L.append(
            f"| {d} | {p['panel_rows']} | {p['n_panel']} | {p['n_doh']} | {len(p['unresolved'])} | {len(p['records'])} |"
        )
    L += [
        "",
        "greenjobs.co.uk: source is public DNS only until LetsHost answers ticket #8022211 (Diana asked for the full "
        "zone file on 25 Nov; the LetsHost DNS Manager list is empty). Public DNS shows only names that are queried, "
        "so records under names nobody guessed (e.g. other DKIM selectors, verification TXT on odd names) can be "
        "missing. Replace this zone with LetsHost's export when it arrives.",
        "",
        'Sector domains (123 Reg): the panel showed every row ("x of 12" / "11 of 11"), all fully readable. Page-1 '
        "images for environmentaljobsuk.com and renewableenergyjobsuk.com are attributed by their public TXT D-values "
        "(evidence section 1). `_domainconnect` and `email` CNAMEs point at GoDaddy/123 Reg services and are kept "
        "as found.",
        "",
        "## UNRESOLVED (left out of the zone files)",
        "",
    ]
    any_u = False
    for d in DOMAINS:
        us = per[d]["unresolved"]
        if not us:
            continue
        any_u = True
        L += [
            f"### {d} ({len(us)})",
            "",
            "| Panel row | Type | Name (as shown) | Value (as shown) | TTL | Why |",
            "|---|---|---|---|---|---|",
        ]
        for u in us:
            L.append(
                f"| {u['row']} | {u['type']} | {cell(u['panel_name'])} | {cell(u['panel_value'])} | {u['ttl']} | {cell(u['why'])} |"
            )
        L.append("")
    if not any_u:
        L += ["None.", ""]
    L += [
        "The `_<hash>` CNAMEs on greenjobs.ie have the pattern of cPanel AutoSSL (Sectigo/Comodo) domain-validation "
        "records. Their full names and targets exist only in the Hosting Ireland zone file; ask for the export. "
        "If they are AutoSSL DCV records they are not needed once certificates come from Cloudflare.",
        "",
    ]
    for d in PROBE_DOMAINS:
        m = per[d].get("probe_meta", {})
        L.append(
            f"Public probe on {d}: {m.get('probed', 0)} name/type queries, wildcard test {m.get('wildcard_test')}, "
            f"{len(m.get('failed', []))} failed lookups{': ' + ', '.join(m['failed']) if m.get('failed') else ''}."
        )
    L += [
        "",
        "## Notes (written 2026-11-25; re-check if this README is regenerated later)",
        "",
        "1. greenjobs.ie rows 54 and 65 (`_autodiscover._tcp` SRV): the transcription read the target as "
        "`cpanelemaildiscovery.cpar...`. The screenshots (A_14, A_17) show the last glyph clipped mid-letter at the "
        "field edge, so only `cpa` is certain; public DNS gives `cpanelemaildiscovery.cpanel.net`, which fits.",
        "2. greenjobs.ie row 17 (`_cpanel-dcv-test-record` TXT) has a different value in public DNS today than in the "
        "screenshot, and the greenjobs.ie SOA serial moved from 2026112002 (20 Nov) to 2026112504 (four edits today). "
        "cPanel AutoSSL rewrites this test record on each run; it is not needed once Cloudflare serves the zone.",
        "3. The two `_acme-challenge` TXT records on greenjobs.ie are leftovers of past certificate issuance; harmless "
        "to import, not needed.",
        "4. `localhost` A 127.0.0.1 exists on greenjobs.ie (panel) and greenjobs.co.uk (public). Kept as found; if "
        "Cloudflare's import refuses a loopback address, drop that one line.",
        "5. greenjobs.co.uk has a `blog` CNAME to `blog-greenjobs-co-uk.cname.strategiesuk.net.` that the 20 Nov "
        "inventory did not query. Like `www`, it points at Strategies and will stop working when their contract ends.",
        "6. waste/waterjobsuk.com have no apex A record (panel and public DNS agree), so the bare domains do not "
        "resolve today; only `www` and the wildcard do.",
        "",
        "## Changes in public DNS since the 20 Nov inventory",
        "",
        "Every name/type queried on 2026-11-20 was queried again today. Only differences are listed.",
        "",
    ]
    if inv_diff:
        L += ["| Name | Type | Change | 20 Nov | 25 Nov |", "|---|---|---|---|---|"]
        for r in inv_diff:
            L.append(
                f"| {r['name']} | {r['type']} | {r['change']} | {cell(r['was']) or '(none)'} | {cell(r['now']) or '(none)'} |"
            )
    else:
        L.append("No differences.")
    L += ["", "## Records in the 20 Nov inventory that are not in the zone files", ""]
    miss = [m for d in DOMAINS for m in per[d]["inv_missing"]]
    wild = [m for m in miss if m["reason"].startswith("covered by the wildcard")]
    miss = [m for m in miss if m not in wild]
    for dom in DOMAINS:
        names = sorted(m["name"] for m in wild if m["name"].endswith("." + dom))
        if names:
            L.append(
                f"- {dom}: {len(names)} names answered on 20 Nov only through the wildcard `*` CNAME, which is in "
                f"the zone (e.g. {', '.join(names[:3])}). Not separate records; nothing lost."
            )
    if wild:
        L.append("")
    if miss:
        L += ["| Name | Type | 20 Nov value | Reason |", "|---|---|---|---|"]
        for m in miss:
            L.append(
                f"| {m['name']} | {m['type']} | {cell(m['was'])} | {m['reason']} |"
            )
    elif not wild:
        L.append(
            "None: every record seen publicly on 20 Nov (excluding NS/SOA and alias-chain answers) is in a zone file."
        )
    L += [
        "",
        "## Checker result (`check_zones.py`)",
        "",
        MARK_BEGIN,
        "(not run yet)",
        MARK_END,
        "",
    ]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=HERE / "zones_2026-11-25")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    panel = json.loads(PANEL.read_text(encoding="utf-8"))
    inv_sets, inv_ttl, inv_status = inventory_rrsets()
    cache: dict = {}
    per: dict[str, dict] = {}
    for d in DOMAINS:
        rows = panel[d]["rows"]
        recs, unres = [], []
        for row in rows:
            r, u = resolve_row(row, cache)
            (recs.append(r) if r else unres.append(u))
        meta = {}
        if d in PROBE_DOMAINS:
            skip = {(r.get("name") or r.get("name_candidate"), r["type"]) for r in rows}
            skip |= {(r.get("name") or r.get("name_candidate"), "CNAME") for r in rows}
            skip |= {
                (r.get("name") or r.get("name_candidate"), t)
                for r in rows
                if r["type"] == "CNAME"
                for t in ("A", "AAAA")
            }
            extra, meta = run_probes(d, skip, inv_ttl)
            have = {(r["name"], r["type"], norm(r["type"], r["value"])) for r in recs}
            recs += [
                e
                for e in extra
                if (e["name"], e["type"], norm(e["type"], e["value"])) not in have
            ]
        # Cloudflare refuses a CNAME next to any other record at the same name
        cn = {r["name"] for r in recs if r["type"] == "CNAME"}
        clash = [r for r in recs if r["name"] in cn and r["type"] != "CNAME"]
        if clash:
            raise SystemExit(
                f"{d}: CNAME clashes with {[(r['name'], r['type']) for r in clash]}"
            )
        unres_keys = {((u.get("panel_name") or ""), u["type"]) for u in unres}
        zone_keys = {(r["name"], r["type"]) for r in recs}
        inv_missing = []
        for (n, t), vals in sorted(inv_sets.items()):
            if t in ("NS", "SOA") or not (n == d or n.endswith("." + d)):
                continue
            if (n, t) in zone_keys:
                got = {
                    norm(t, r["value"])
                    for r in recs
                    if (r["name"], r["type"]) == (n, t)
                }
                lost = [v for v in vals if norm(t, v) not in got]
                if lost:
                    inv_missing.append(
                        {
                            "name": n,
                            "type": t,
                            "was": lost,
                            "reason": "value differs from the zone (see checker / changes table)",
                        }
                    )
                continue
            why = (
                "covered by the wildcard CNAME `*` in the zone"
                if any(r["name"] == "*." + d for r in recs)
                else "not in the panel screenshots and not found publicly today"
            )
            if any(
                n.startswith(p.split("[")[0].rstrip(".")) for p, _ in unres_keys if p
            ):
                why = "matches an UNRESOLVED panel row"
            inv_missing.append({"name": n, "type": t, "was": vals, "reason": why})
        per[d] = {
            "panel_rows": len(rows),
            "records": recs,
            "unresolved": unres,
            "n_panel": sum(r["source"] == "panel" for r in recs),
            "n_doh": sum(r["source"] == "doh" for r in recs),
            "probe_meta": meta,
            "inv_missing": inv_missing,
        }
        (a.out / f"{d}.zone").write_text(
            zone_text(d, recs, unres, stamp), encoding="utf-8"
        )
    inv_diff = diff_vs_inventory(inv_sets, inv_status)
    (a.out / "resolution.json").write_text(
        json.dumps(
            {"built": stamp, "domains": per, "changes_since_2026_11_20": inv_diff},
            indent=1,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    (a.out / "README.md").write_text(
        readme_text(per, inv_diff, stamp), encoding="utf-8"
    )
    for d in DOMAINS:
        p = per[d]
        print(
            f"{d}: panel {p['n_panel']}, doh {p['n_doh']}, unresolved {len(p['unresolved'])}"
        )
    print(f"changes since 2026-11-20: {len(inv_diff)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
