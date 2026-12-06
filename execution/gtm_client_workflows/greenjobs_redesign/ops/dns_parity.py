"""GreenJobs DNS parity guard: live answers == Cloudflare zone == 26 Nov baseline, per domain, read-only.

description: Run by `dns_watcher.py --parity` (every invocation of the 10-minute schedule).
  For each of the 10 domains, every name/type in LIVE_BASELINE_2026-11-26.json plus every
  Cloudflare record is checked three ways: (1) the Cloudflare record set equals the baseline,
  (2) the live answer from dns.google AND cloudflare-dns.com equals the Cloudflare record set,
  (3) no Cloudflare record is missing from the baseline. Deliberate differences live in
  dns_parity_exclusions.json (each with a reason). Per domain it also checks delegation
  (.com: Verisign RDAP nameservers; .ie/.co.uk: resolver NS + Cloudflare zone status), the
  Cloudflare zone status, https://www.<domain>/ ending on 200 (DRIFT only on 2 consecutive
  failures), and apex MX + SPF equal to the baseline. Apex HTTPS is information only.
  Normalisation: hostnames lowercased without the trailing dot; TXT strings joined
  ('"a" "b"' == 'ab'), TXT kept case-sensitive (DKIM and ACME values are); MX "prio host";
  SRV "prio weight port target" (Cloudflare's priority field + data); CAA "flags tag value";
  a name holding a CNAME answers every other type with the target's records, so those types
  are skipped; *.zone answers a name only when Cloudflare holds no explicit record at it.
  A lookup error (timeout, SERVFAIL, HTTP error) is UNKNOWN, never "missing"; 3 runs in a row
  with unknowns is DRIFT. Cloudflare is read with GET only (any other method raises).
  Proxied records (orange cloud) answer with Cloudflare edge addresses, never their stored
  content: live, a proxied name must answer A with only Cloudflare edge IPs (CF_EDGE_V4), and
  an apex CNAME is flattened, so it does not alias the apex MX/TXT; an SRV whose target is a
  proxied name is published by Cloudflare as `_dc-srv.<hex>.<srv name>` (same prio/weight/port).
  Baseline: LIVE_BASELINE_2026-12-04.json (post-cutover, written by snapshot_baseline via
  `dns_watcher.py --write-baseline`); the pre-cutover 26 Nov file stays as the rollback source.
inputs: GREENJOBS_CF_TOKEN (read-only use; never printed), the baseline, the exclusions file
outputs: .tmp/greenjobs_guard/parity_state.json; one stdout line per domain "<domain>: OK (...)"
  or "<domain>: DRIFT <detail>"; the caller exits 2 on any DRIFT.
"""

from __future__ import annotations

import ipaddress
import json
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import common as C

HERE = Path(__file__).resolve().parent
BASELINE = C.MIGRATION / "dns" / "LIVE_BASELINE_2026-12-04.json"  # post-cutover (3 Dec); see its header
BASELINE_PRE_CUTOVER = C.MIGRATION / "dns" / "LIVE_BASELINE_2026-11-26.json"  # rollback restore source, never compared
# Cloudflare's published IPv4 edge ranges (https://www.cloudflare.com/ips-v4/); a proxied name answers only these.
CF_EDGE_V4 = [
    ipaddress.ip_network(n)
    for n in (
        "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22", "141.101.64.0/18",
        "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20", "197.234.240.0/22", "198.41.128.0/17",
        "162.158.0.0/15", "104.16.0.0/13", "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    )
]


def dc_srv_unmask(live: str, name: str, want: set[str], proxied_names: set[str]) -> str:
    """Map Cloudflare's '_dc-srv.<hex>.<name>' SRV target back to the stored proxied target."""
    p = live.split()
    if len(p) != 4 or not re.fullmatch(r"_dc-srv\.[0-9a-f]+\." + re.escape(name), p[3]):
        return live
    for w in want:
        q = w.split()
        if len(q) == 4 and q[:3] == p[:3] and q[3] in proxied_names:
            return w
    return live


def on_cf_edge(values: list[str]) -> bool:
    """True when every answer is a Cloudflare edge IPv4 address (and there is at least one)."""
    try:
        return bool(values) and all(
            any(ipaddress.ip_address(v) in n for n in CF_EDGE_V4) for v in values
        )
    except ValueError:
        return False
EXCLUSIONS = HERE / "dns_parity_exclusions.json"
GUARD_DIR = C.REPO / ".tmp" / "greenjobs_guard"
RESOLVERS = {
    "google": "https://dns.google/resolve",
    "cloudflare": "https://cloudflare-dns.com/dns-query",
}
RDAP_COM = "https://rdap.verisign.com/com/v1/domain/{}"
SKIP_TYPES = {"NS", "SOA"}  # apex NS/SOA belong to the delegation check
WWW_FAIL_DRIFT_AFTER = 2
UNKNOWN_DRIFT_AFTER = 3
NEW_RECORD_CEILING_H = 48  # a new Cloudflare record still empty at a resolver: note, DRIFT after this (NS/SOA TTL 86400)
WORKERS = 5  # dns.google throttles bursts
# Old nameservers from the client guides' undo sections (hosting_ireland.md:101-105,
# letshost.md:100-103, 123reg.md:104-112); also Cloudflare's original_name_servers.
OLD_NS = {
    "greenjobs.ie": [
        "ns1.webhostingireland.ie",
        "ns2.webhostingireland.ie",
        "ns3.webhostingireland.ie",
        "ns4.webhostingireland.eu",
    ],
    "greenjobs.co.uk": [
        "ns5.dnsireland.com",
        "ns6.dnsireland.com",
        "ns7.dnsireland.ie",
    ],
    "conservationjobsuk.com": ["ns31.domaincontrol.com", "ns32.domaincontrol.com"],
    "ecologyjobsuk.com": ["ns15.domaincontrol.com", "ns16.domaincontrol.com"],
    "environmentaljobsuk.com": ["ns09.domaincontrol.com", "ns10.domaincontrol.com"],
    "renewableenergyjobsuk.com": ["ns67.domaincontrol.com", "ns68.domaincontrol.com"],
    "solarjobsuk.com": ["ns67.domaincontrol.com", "ns68.domaincontrol.com"],
    "windjobsuk.com": ["ns07.domaincontrol.com", "ns08.domaincontrol.com"],
    "wastejobsuk.com": ["ns31.domaincontrol.com", "ns32.domaincontrol.com"],
    "waterjobsuk.com": ["ns45.domaincontrol.com", "ns46.domaincontrol.com"],
}
# www names that already failed before the move: noted on every run, never an alert.
WWW_PRE_EXISTING = {
    "conservationjobsuk.com": "certificate name mismatch since at least 20 Nov (ZONE_INVENTORY_2026-11-20.md:233, :505)",
}
APEX_PRE_EXISTING = {
    "greenjobs.ie",
    "greenjobs.co.uk",
}  # bare https already reset before the move
NO_APEX_A = {"wastejobsuk.com", "waterjobsuk.com"}  # by design (wildcard only)

Get = Callable[
    [str, float], tuple[int, "str | None"]
]  # uptime_probe-style GET without redirects


# ------------------------------------------------------------------ normalisation (pure)


def norm_value(rtype: str, v: str) -> str:
    """Comparison form of one DoH answer string."""
    t = rtype.upper()
    v = v.strip()
    if t in ("CNAME", "NS"):
        return C.norm_host(v)
    if t == "MX":
        p = v.split()
        return (
            f"{int(p[0])} {C.norm_host(p[1])}"
            if len(p) == 2 and p[0].isdigit()
            else v.lower()
        )
    if t == "SRV":
        p = v.split()
        if len(p) == 4 and all(x.isdigit() for x in p[:3]):
            return f"{int(p[0])} {int(p[1])} {int(p[2])} {C.norm_host(p[3])}"
        return v.lower()
    if t == "TXT":
        return C.txt_join(v)  # case-sensitive on purpose
    if t == "CAA":
        m = re.match(r'^\s*(\d+)\s+([A-Za-z0-9]+)\s+"?(.*?)"?\s*$', v)
        return f"{int(m.group(1))} {m.group(2).lower()} {m.group(3)}" if m else v
    if t in ("A", "AAAA"):
        try:
            return str(ipaddress.ip_address(v))
        except ValueError:
            return v.lower()
    return v.lower()


def cf_value(r: dict[str, Any]) -> str:
    """Comparison form of one Cloudflare API record."""
    t = r["type"].upper()
    d = r.get("data") or {}
    if t == "MX":
        return f"{int(r.get('priority') or 0)} {C.norm_host(r['content'])}"
    if t == "SRV":
        if d.get("target") is not None:
            return f"{int(d.get('priority', 0))} {int(d.get('weight', 0))} {int(d.get('port', 0))} {C.norm_host(d['target'])}"
        return norm_value("SRV", f"{int(r.get('priority') or 0)} {r['content']}")
    if t == "CAA" and d.get("tag"):
        return f"{int(d.get('flags', 0))} {str(d['tag']).lower()} {d.get('value', '')}"
    return norm_value(t, r["content"])


# ------------------------------------------------------------------ exclusions


def load_exclusions(path: Path = EXCLUSIONS) -> list[dict[str, Any]]:
    js = C.read_json(path, {}) or {}
    rows = js.get("exclusions", js if isinstance(js, list) else [])
    for e in rows:
        if not str(e.get("reason", "")).strip():
            raise ValueError(f"exclusion without a reason: {e}")
        if e.get("scope") not in ("missing_in_cf", "extra_in_cf", "values"):
            raise ValueError(f"exclusion with unknown scope: {e}")
        e["_re"] = re.compile(e["name_regex"])
    return rows


def excluded(
    ex: list[dict[str, Any]], dom: str, name: str, rtype: str, scope: str
) -> str | None:
    for e in ex:
        if (
            e["scope"] == scope
            and e["domain"] == dom
            and e.get("type", "*") in ("*", rtype)
            and e["_re"].search(name)
        ):
            return e["reason"]
    return None


# ------------------------------------------------------------------ zone model


class Zone:
    """Cloudflare record sets with CNAME and wildcard semantics."""

    def __init__(self, domain: str, records: list[dict[str, Any]]):
        self.domain = domain
        self.sets: dict[tuple[str, str], set[str]] = {}
        self.proxied: set[tuple[str, str]] = set()
        for r in records:
            if r["type"].upper() in SKIP_TYPES:
                continue
            k = (C.norm_host(r["name"]), r["type"].upper())
            self.sets.setdefault(k, set()).add(cf_value(r))
            if r.get("proxied"):
                self.proxied.add(k)
        self.names = {n for n, _ in self.sets}

    def _exists(self, name: str) -> bool:
        """Name holds a record or is an empty non-terminal (has a descendant)."""
        return name in self.names or any(n.endswith("." + name) for n in self.names)

    def source(self, name: str) -> str | None:
        """The owner name that answers `name`: itself, a wildcard, or None (NXDOMAIN)."""
        if name in self.names:
            return name
        node = name
        while node != self.domain and "." in node:
            parent = node.split(".", 1)[1]
            if parent == self.domain or self._exists(parent):
                w = "*." + parent
                return w if w in self.names else None
            node = parent
        return None

    def expected(self, name: str, rtype: str) -> tuple[str, set[str]] | None:
        """('record'|'wildcard', values) or None when the name is an alias (CNAME) for rtype."""
        src = self.source(name)
        if src is None:
            return ("record", set())
        how = "record" if src == name else "wildcard"
        if rtype != "CNAME" and (src, "CNAME") in self.sets and src != self.domain:
            return None  # an apex CNAME is flattened by Cloudflare: apex MX/TXT still answer

        return (how, set(self.sets.get((src, rtype), set())))


# ------------------------------------------------------------------ live lookups


def lookup(fetch: C.Fetch, resolver: str, name: str, rtype: str) -> dict[str, Any]:
    r = C.doh(name, rtype, fetch, endpoint=RESOLVERS[resolver])
    if not r["ok"]:
        return {"ok": False, "error": r.get("error")}
    return {"ok": True, "values": sorted({norm_value(rtype, x) for x in r["data"]})}


def rdap_ns(fetch: C.Fetch, dom: str) -> dict[str, Any]:
    try:
        code, body = fetch(
            RDAP_COM.format(urllib.parse.quote(dom)),
            {"Accept": "application/rdap+json"},
            15.0,
        )
        if code != 200:
            return {"ok": False, "error": f"HTTP {code}"}
        js = json.loads(body.decode("utf-8"))
        return {
            "ok": True,
            "ns": sorted(
                C.norm_host(n.get("ldhName", "")) for n in js.get("nameservers") or []
            ),
        }
    except Exception as e:  # network / JSON: unknown, never "moved"
        return {"ok": False, "error": type(e).__name__}


def classify_ns(got: list[str], old: list[str], cf: list[str]) -> str:
    g = sorted(C.norm_host(x) for x in got)
    if g and g == sorted(C.norm_host(x) for x in cf):
        return "cloudflare"
    if g and g == sorted(C.norm_host(x) for x in old):
        return "old"
    return "mixed" if g else "none"


def https_final(get: Get, url: str, timeout: float = 15.0) -> dict[str, Any]:
    from uptime_probe import follow

    return follow(url, get, timeout)


# ------------------------------------------------------------------ the check


def baseline_sets(answers: dict[str, list[str]]) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = {}
    for key, vals in answers.items():
        name, rtype = key.rsplit(" ", 1)
        out[(C.norm_host(name), rtype.upper())] = {norm_value(rtype, v) for v in vals}
    return out


def check_domain(
    dom: str,
    base: dict[str, Any],
    cfz: dict[str, Any],
    fetch: C.Fetch,
    get: Get,
    ex: list[dict[str, Any]],
    prev: dict[str, Any],
    now: str | None = None,
) -> dict[str, Any]:
    now = now or C.now_iso()
    unseen_prev = prev.get("unseen_since") or {}
    unseen: dict[str, str] = {}
    zone = Zone(dom, cfz.get("records") or [])
    bsets = baseline_sets(base.get("answers") or {})
    bcname = {n for n, t in bsets if t == "CNAME"}
    drift: list[str] = []
    notes: list[str] = []
    unknown: list[str] = []
    excl_hits: list[str] = []

    # --- which keys to check
    keys: dict[tuple[str, str], None] = {}
    for k in list(bsets) + list(zone.sets):
        if k[1] not in SKIP_TYPES:
            keys[k] = None

    # --- (1) Cloudflare vs baseline, (3) extras; build the live-query plan
    plan: list[tuple[str, str, set[str]]] = []
    for name, rtype in keys:
        if (
            (name, rtype) in bsets
            and excluded(ex, dom, name, rtype, "missing_in_cf")
            and (name, rtype) not in zone.sets
        ):
            excl_hits.append(f"{name} {rtype} (missing_in_cf)")
            continue
        exp = zone.expected(name, rtype)
        if exp is None:  # alias in Cloudflare
            if (name, rtype) in bsets and name not in bcname:
                src = zone.source(name)
                drift.append(
                    f"{name} {rtype}: missing in Cloudflare (wildcard {src} answers it with a CNAME; baseline {sorted(bsets[(name, rtype)])})"
                    if src != name
                    else f"{name} {rtype}: Cloudflare has a CNAME here, baseline had a plain {rtype}"
                )
            continue
        how, want = exp
        if (name, rtype) in bsets:
            if rtype != "CNAME" and name in bcname:
                continue  # baseline answer came through the CNAME chain
            have = bsets[(name, rtype)]
            if have != want:
                if not want:
                    drift.append(
                        f"{name} {rtype}: missing in Cloudflare (baseline {sorted(have)})"
                    )
                    continue
                if excluded(ex, dom, name, rtype, "values"):
                    excl_hits.append(f"{name} {rtype} (values)")
                else:
                    drift.append(
                        f"{name} {rtype}: Cloudflare {sorted(want)} != baseline {sorted(have)}"
                    )
        elif (name, rtype) in zone.sets and not name.startswith("*."):
            if excluded(ex, dom, name, rtype, "extra_in_cf"):
                excl_hits.append(f"{name} {rtype} (extra_in_cf)")
            else:
                drift.append(
                    f"{name} {rtype}: in Cloudflare but not in the baseline {sorted(want)}"
                )
        elif name.startswith("*."):
            enc = name[2:]
            probes = [
                k
                for k in bsets
                if k[1] == rtype
                and k[0].endswith("." + enc)
                and zone.source(k[0]) == name
            ]
            if not probes and not excluded(ex, dom, name, rtype, "extra_in_cf"):
                drift.append(
                    f"{name} {rtype}: wildcard in Cloudflare answers no baseline name"
                )
            for pk in probes:
                if bsets[pk] != want:
                    drift.append(
                        f"{pk[0]} {rtype}: wildcard {name} gives {sorted(want)} != baseline {sorted(bsets[pk])}"
                    )
        plan.append((name, rtype, want))

    # --- (2) live vs Cloudflare on both resolvers
    jobs = [(n, t, w, res) for n, t, w in plan for res in RESOLVERS]

    def qtype(name: str, rtype: str) -> str:
        return "A" if (name, rtype) in zone.proxied else rtype  # proxied: the edge answers A

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda j: lookup(fetch, j[3], j[0], qtype(j[0], j[1])), jobs))
    live_ok = 0
    for (name, rtype, want, res), r in zip(jobs, results):
        if not r["ok"]:
            unknown.append(f"{res} {name} {rtype}: {r['error']}")
            continue
        if (name, rtype) in zone.proxied:
            if on_cf_edge(r["values"]):
                live_ok += 1
            else:
                drift.append(f"{name} {rtype} (proxied) live@{res} A {r['values']} is not Cloudflare's edge")
            continue
        if not r["values"] and want and (name, rtype) not in bsets and excluded(ex, dom, name, rtype, "extra_in_cf"):
            k = f"{name} {rtype} @{res}"
            since = unseen[k] = unseen_prev.get(k, now)
            age_h = (C.parse_iso(now) - C.parse_iso(since)).total_seconds() / 3600
            if age_h >= NEW_RECORD_CEILING_H:
                drift.append(f"new record {name} {rtype} still not visible at {res} after {age_h:.0f} h (since {since})")
            else:
                notes.append(f"new record {name} {rtype} not yet visible at {res} (negative cache, since {since})")
            continue
        if rtype == "SRV":  # Cloudflare hides a proxied SRV target behind _dc-srv.<hex>.<name>
            prox_names = {n for n, t in zone.proxied}
            r = dict(r, values=sorted(dc_srv_unmask(v, name, want, prox_names) for v in r["values"]))
        if set(r["values"]) != want:
            drift.append(
                f"{name} {rtype} live@{res} {r['values']} != Cloudflare {sorted(want)}"
            )
        else:
            live_ok += 1

    # --- MX + SPF at the apex vs baseline
    b_mx = sorted(bsets.get((dom, "MX"), set()))
    b_spf = C.spf_of(sorted(bsets.get((dom, "TXT"), set())))
    for res in RESOLVERS:
        mx, txt = lookup(fetch, res, dom, "MX"), lookup(fetch, res, dom, "TXT")
        if not (mx["ok"] and txt["ok"]):
            unknown.append(f"{res} {dom} MX/TXT")
            continue
        if mx["values"] != b_mx:
            drift.append(f"MX@{res} {mx['values']} != baseline {b_mx}")
        if C.spf_of(txt["values"]) != b_spf:
            drift.append(f"SPF@{res} {C.spf_of(txt['values'])} != baseline {b_spf}")

    # --- delegation
    cf_ns = cfz.get("name_servers") or base.get("cloudflare_ns") or []
    old = OLD_NS.get(dom, [])
    deleg: dict[str, str] = {}
    if dom.endswith(".com"):
        rd = rdap_ns(fetch, dom)
        if rd["ok"]:
            deleg["registry"] = classify_ns(rd["ns"], old, cf_ns)
            if deleg["registry"] in ("mixed", "none"):
                drift.append(
                    f"registry NS {rd['ns']} is neither the old set nor Cloudflare {sorted(cf_ns)}"
                )
        else:
            unknown.append(f"rdap: {rd['error']}")
    for res in RESOLVERS:
        r = lookup(fetch, res, dom, "NS")
        if not r["ok"]:
            unknown.append(f"{res} {dom} NS")
            continue
        deleg[res] = classify_ns(r["values"], old, cf_ns)
        if deleg[res] in ("mixed", "none"):
            drift.append(
                f"NS@{res} {r['values']} is neither the old set nor Cloudflare"
            )
    if prev.get("registry_seen_cf") and deleg.get("registry") == "old":
        drift.append("registry nameservers went back to the old set after Cloudflare (rollback or registrar change)")
    states = set(deleg.values())
    on_cf = "cloudflare" in states and states <= {"cloudflare"}
    if (
        prev.get("seen_on_cf")
        and "registry" not in deleg  # .com: the registry check above is authoritative; caches vary per node
        and states
        and "cloudflare" not in states
        and "old" in states
    ):
        drift.append(
            "delegation went back to the old nameservers (rollback or registrar change)"
        )

    # --- Cloudflare zone status
    status = cfz.get("status")
    if status not in ("active", "pending"):
        drift.append(f"Cloudflare zone status {status!r}")
    elif on_cf and status == "pending":
        notes.append("CF zone pending (Cloudflare has not re-checked yet)")

    # --- www HTTPS
    w = https_final(get, f"https://www.{dom}/")
    www_ok = w["status"] == 200
    www_streak = 0 if www_ok else int(prev.get("www_fail_streak", 0)) + 1
    if not www_ok and dom in WWW_PRE_EXISTING:
        notes.append(f"www {w['status'] or w['error']}: pre-existing, not an alert ({WWW_PRE_EXISTING[dom]})")
    elif not www_ok:
        msg = f"www {w['status'] or w['error']} at {w['final']}"
        (drift if www_streak >= WWW_FAIL_DRIFT_AFTER else notes).append(
            msg
            + (
                f" ({www_streak} runs)"
                if www_streak >= WWW_FAIL_DRIFT_AFTER
                else " (1st run, alerts on the 2nd)"
            )
        )
    if dom in NO_APEX_A:
        apex = "no apex A by design"
    else:
        a = https_final(get, f"https://{dom}/")
        apex = "200" if a["status"] == 200 else f"{a['status'] or a['error']}"
        if a["status"] != 200 and dom in APEX_PRE_EXISTING:
            apex += " (pre-existing, not an alert)"

    unknown_streak = int(prev.get("unknown_streak", 0)) + 1 if unknown else 0
    if unknown_streak >= UNKNOWN_DRIFT_AFTER:
        drift.append(f"lookups unknown {unknown_streak} runs in a row: {unknown[:3]}")
    return {
        "ok": not drift,
        "drift": drift,
        "notes": notes,
        "unknown": unknown,
        "excluded": excl_hits,
        "delegation": deleg,
        "on_cloudflare": on_cf,
        "seen_on_cf": bool(prev.get("seen_on_cf") or on_cf),
        "registry_seen_cf": bool(prev.get("registry_seen_cf") or deleg.get("registry") == "cloudflare"),
        "unseen_since": unseen,
        "cf_status": status,
        "keys_checked": len(plan),
        "live_answers_ok": live_ok,
        "www": {"status": w["status"], "final": w["final"], "error": w["error"]},
        "www_fail_streak": www_streak,
        "apex_https": apex,
        "unknown_streak": unknown_streak,
    }


def line(dom: str, r: dict[str, Any]) -> str:
    if r["drift"]:
        return (
            f"{dom}: DRIFT "
            + "; ".join(r["drift"][:6])
            + (f" (+{len(r['drift']) - 6} more)" if len(r["drift"]) > 6 else "")
        )
    d = r["delegation"]
    where = ("Cloudflare " if r["on_cloudflare"] else "") + ", ".join(f"{k}={v}" for k, v in d.items())
    parts = [
        f"delegation {where}",
        f"CF {r['cf_status']}",
        f"{r['keys_checked']} name/types parity ok ({r['live_answers_ok']} live answers)",
        f"www {r['www']['status'] or r['www']['error']}",
        f"apex {r['apex_https']}",
        "MX+SPF = baseline",
    ]
    if r["excluded"]:
        parts.append(f"{len(r['excluded'])} excluded by reason")
    if r["unknown"]:
        parts.append(f"{len(r['unknown'])} lookups unknown")
    parts += r["notes"]
    return f"{dom}: OK (" + "; ".join(parts) + ")"


def run_parity(
    baseline: dict[str, Any],
    cf_zones: dict[str, dict[str, Any]],
    fetch: C.Fetch,
    get: Get,
    exclusions: list[dict[str, Any]],
    state_path: Path,
    domains: list[str] | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    state = C.read_json(state_path, {}) or {}
    prev_all = state.get("domains", {})
    out: dict[str, Any] = {}
    lines = []
    for dom in domains or C.DOMAINS:
        if dom not in cf_zones:
            r = {"ok": False, "drift": ["no Cloudflare zone visible to the token"]}
        else:
            r = check_domain(
                dom,
                baseline["domains"][dom],
                cf_zones[dom],
                fetch,
                get,
                exclusions,
                prev_all.get(dom, {}),
                now,
            )
        out[dom] = r
        lines.append(
            line(dom, r)
            if "delegation" in r
            else f"{dom}: DRIFT " + "; ".join(r["drift"])
        )
    new_state = {
        "last_run": C.now_iso(),
        "drift": any(not r["ok"] for r in out.values()),
        "domains": {**prev_all, **out},  # a partial (--domains) run keeps the others' streaks
        "lines": lines,
    }
    C.write_json(state_path, new_state)
    return {"lines": lines, "drift": new_state["drift"], "state": new_state}


# ------------------------------------------------------------------ Cloudflare (GET only)


class ReadOnlyCF:
    """Wraps cf_zone_copy.CF; any non-GET call raises, so the guard can never write DNS."""

    def __init__(self, token: str):
        from cf_zone_copy import CF

        self._cf = CF(token)

    def get(self, path: str, query: dict | None = None) -> dict[str, Any]:
        return self._cf.call("GET", path, query=query)

    def paged(self, path: str) -> list[dict[str, Any]]:
        return self._cf.paged(path)

    def call(self, method: str, *a: Any, **k: Any) -> Any:
        if method.upper() != "GET":
            raise PermissionError(f"dns_parity is read-only: {method} refused")
        return self._cf.call(method, *a, **k)


def load_cf_zones(
    token: str, domains: list[str] | None = None
) -> dict[str, dict[str, Any]]:
    cf = ReadOnlyCF(token)
    want = set(domains or C.DOMAINS)
    out = {}
    for z in cf.paged("/zones"):
        if z["name"] in want:
            out[z["name"]] = {
                "status": z.get("status"),
                "name_servers": z.get("name_servers") or [],
                "original_name_servers": z.get("original_name_servers") or [],
                "records": cf.paged(f"/zones/{z['id']}/dns_records"),
            }
    return out


# ------------------------------------------------------------------ baseline refresh


def snapshot_baseline(
    cf_zones: dict[str, dict[str, Any]], fetch: C.Fetch, reason: str, domains: list[str] | None = None
) -> dict[str, Any]:
    """A new baseline in the LIVE_BASELINE format from the Cloudflare zones (GET only) plus live NS.

    Values are Cloudflare's stored content in comparison form (proxied records keep their stored
    value, e.g. A 192.0.2.1, and are listed under "proxied"); NS/SOA are left to the delegation
    check. Run the parity guard right after: it proves live == Cloudflare == this snapshot."""
    out: dict[str, Any] = {}
    for dom in domains or C.DOMAINS:
        z = cf_zones[dom]  # KeyError = a zone the token cannot see: refuse to write a partial baseline
        ans: dict[str, list[str]] = {}
        prox: set[str] = set()
        for r in z.get("records") or []:
            t = r["type"].upper()
            if t in SKIP_TYPES:
                continue
            key = f"{C.norm_host(r['name'])} {t}"
            ans.setdefault(key, [])
            v = cf_value(r)
            if v not in ans[key]:
                ans[key].append(v)
            if r.get("proxied"):
                prox.add(key)
        ns = lookup(fetch, "google", dom, "NS")
        out[dom] = {
            "resolver_ns": ns.get("values", []),
            "cloudflare_status": z.get("status"),
            "cloudflare_ns": sorted(z.get("name_servers") or []),
            "proxied": sorted(prox),
            "answers": {k: sorted(v) for k, v in sorted(ans.items())},
        }
    return {
        "taken_at": C.now_iso(),
        "method": "Cloudflare zone records (API GET) in dns_parity comparison form; resolver_ns from dns.google; "
        "verified by a dns_watcher.py --parity run (live dns.google + cloudflare-dns.com == Cloudflare == this file)",
        "reason": reason,
        "supersedes": BASELINE_PRE_CUTOVER.name,
        "domains": out,
    }


# ------------------------------------------------------------------ offline self-test fixtures

FIX_DOM = "examplejobsuk.com"
FIX_CF_NS = ["brenda.ns.cloudflare.com", "lex.ns.cloudflare.com"]
FIX_OLD_NS = ["ns31.domaincontrol.com", "ns32.domaincontrol.com"]


def fixture(**over: Any) -> dict[str, Any]:
    """A synthetic domain: baseline answers, Cloudflare records and the live DNS table.

    Live answers deliberately use each resolver's own TXT form: dns.google joined,
    cloudflare-dns.com quoted chunks."""
    base = {
        f"{FIX_DOM} MX": ["0 smtp.secureserver.net.", "10 mailstore1.secureserver.net."],
        f"{FIX_DOM} TXT": ["v=spf1 mx a include:secureserver.net -all"],
        f"{FIX_DOM} NS": [n + "." for n in FIX_OLD_NS],
        f"www.{FIX_DOM} CNAME": ["www-greenjobs-co-uk.cname.strategiesuk.net."],
        f"www.{FIX_DOM} A": ["64.253.47.65"],
        f"ftp.{FIX_DOM} A": ["64.253.47.65"],
        f"zz-wildcard-probe.{FIX_DOM} CNAME": ["www-greenjobs-co-uk.cname.strategiesuk.net."],
        f"zz-wildcard-probe.{FIX_DOM} A": ["64.253.47.65"],
        f"localhost.{FIX_DOM} A": ["127.0.0.1"],
        f"default._domainkey.{FIX_DOM} TXT": ["v=DKIM1; k=rsa; p=AAAABBBBCCCC"],
    }
    cf = [
        {"type": "MX", "name": FIX_DOM, "content": "smtp.secureserver.net", "priority": 0},
        {"type": "MX", "name": FIX_DOM, "content": "mailstore1.secureserver.net", "priority": 10},
        {"type": "TXT", "name": FIX_DOM, "content": '"v=spf1 mx a include:secureserver.net -all"'},
        {"type": "CNAME", "name": f"www.{FIX_DOM}", "content": "www-greenjobs-co-uk.cname.strategiesuk.net"},
        {"type": "A", "name": f"ftp.{FIX_DOM}", "content": "64.253.47.65"},
        {"type": "CNAME", "name": f"*.{FIX_DOM}", "content": "www-greenjobs-co-uk.cname.strategiesuk.net"},
        {"type": "TXT", "name": f"default._domainkey.{FIX_DOM}", "content": '"v=DKIM1; k=rsa; p=AAAA" "BBBBCCCC"'},
    ]
    live = {
        (FIX_DOM, "MX"): ["0 smtp.secureserver.net.", "10 mailstore1.secureserver.net."],
        (FIX_DOM, "TXT"): ["v=spf1 mx a include:secureserver.net -all"],
        (FIX_DOM, "NS"): [n + "." for n in FIX_CF_NS],
        (f"www.{FIX_DOM}", "CNAME"): ["www-greenjobs-co-uk.cname.strategiesuk.net."],
        (f"ftp.{FIX_DOM}", "A"): ["64.253.47.65"],
        (f"zz-wildcard-probe.{FIX_DOM}", "CNAME"): ["WWW-greenjobs-co-uk.cname.strategiesuk.net."],
        (f"*.{FIX_DOM}", "CNAME"): ["www-greenjobs-co-uk.cname.strategiesuk.net."],
        (f"default._domainkey.{FIX_DOM}", "TXT"): ["v=DKIM1; k=rsa; p=AAAABBBBCCCC"],
    }
    fx = {"base": base, "cf": cf, "live": live, "rdap": FIX_CF_NS, "www": 200, "status": "active", "fail": set()}
    fx.update(over)
    return fx


def fixture_io(fx: dict[str, Any]) -> tuple[C.Fetch, Get]:
    def fetch(url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
        u = urllib.parse.urlsplit(url)
        if u.netloc == "rdap.verisign.com":
            return 200, json.dumps({"nameservers": [{"ldhName": n.upper()} for n in fx["rdap"]]}).encode()
        q = urllib.parse.parse_qs(u.query)
        name, rtype = C.norm_host(q["name"][0]), q["type"][0]
        if (name, rtype) in fx["fail"]:
            raise TimeoutError("fixture timeout")
        vals = fx["live"].get((name, rtype), [])
        if rtype == "TXT" and u.netloc == "cloudflare-dns.com":  # quoted 255-byte chunks, as Cloudflare answers
            vals = [" ".join(f'"{v[i:i + 20]}"' for i in range(0, len(v), 20)) for v in vals]
        ans = [{"type": C.DOH_TYPES[rtype], "data": v} for v in vals]
        return 200, json.dumps({"Status": 0, "Answer": ans}).encode()

    def get(url: str, timeout: float) -> tuple[int, str | None]:
        return (fx["www"], None) if "://www." in url else (200, None)

    return fetch, get


FIX_EXCLUSIONS = [
    {"domain": FIX_DOM, "name_regex": r"^localhost\.", "type": "A", "scope": "missing_in_cf", "reason": "fixture: no function"},
]


def run_fixture(fx: dict[str, Any], state: Path, now: str | None = None) -> dict[str, Any]:
    fetch, get = fixture_io(fx)
    ex = [dict(e, _re=re.compile(e["name_regex"])) for e in FIX_EXCLUSIONS]
    old = OLD_NS.get(FIX_DOM)
    OLD_NS[FIX_DOM] = FIX_OLD_NS
    try:
        base = {"domains": {FIX_DOM: {"answers": fx["base"], "cloudflare_ns": FIX_CF_NS}}}
        cfz = {FIX_DOM: {"status": fx["status"], "name_servers": FIX_CF_NS, "records": fx["cf"]}}
        return run_parity(base, cfz, fetch, get, ex, state, [FIX_DOM], now)
    finally:
        if old is None:
            OLD_NS.pop(FIX_DOM, None)


def scenarios() -> list[tuple[str, dict[str, Any], bool, str]]:
    """(label, fixture, must_drift, substring the drift must contain)."""
    f = fixture
    wrong_mx = f()
    wrong_mx["live"][(FIX_DOM, "MX")] = ["10 evil.example.net."]
    missing = f()
    missing["cf"] = [r for r in missing["cf"] if r["name"] != f"ftp.{FIX_DOM}"]
    txt_diff = f()
    txt_diff["live"][(f"default._domainkey.{FIX_DOM}", "TXT")] = ["v=DKIM1; k=rsa; p=ZZZZ"]
    wc_diff = f()
    wc_diff["live"][(f"zz-wildcard-probe.{FIX_DOM}", "CNAME")] = ["attacker.example.net."]
    extra = f()
    extra["cf"] = extra["cf"] + [{"type": "A", "name": f"new.{FIX_DOM}", "content": "203.0.113.9"}]
    mixed = f(rdap=["brenda.ns.cloudflare.com", "ns31.domaincontrol.com"])
    red = f"red.{FIX_DOM}"
    proxied = f()
    proxied["base"][f"{red} A"] = ["192.0.2.1"]
    proxied["cf"] = proxied["cf"] + [{"type": "A", "name": red, "content": "192.0.2.1", "proxied": True}]
    proxied["live"][(red, "A")] = ["104.21.7.192", "172.67.187.250"]
    proxied["base"][f"_caldav._tcp.{FIX_DOM} SRV"] = [f"0 0 2079 {red}."]
    proxied["cf"] = proxied["cf"] + [{"type": "SRV", "name": f"_caldav._tcp.{FIX_DOM}", "content": f"0 2079 {red}", "priority": 0, "data": {"priority": 0, "weight": 0, "port": 2079, "target": red}}]
    proxied["live"][(f"_caldav._tcp.{FIX_DOM}", "SRV")] = [f"0 0 2079 _dc-srv.498a0aa9ca96._caldav._tcp.{FIX_DOM}."]
    proxied_off = f()
    proxied_off["base"] = proxied["base"]
    proxied_off["cf"] = proxied["cf"]
    proxied_off["live"][(red, "A")] = ["203.0.113.9"]
    return [
        ("(a) wrong MX live alerts", wrong_mx, True, "MX"),
        ("(b) record missing in Cloudflare alerts", missing, True, f"ftp.{FIX_DOM} A: missing in Cloudflare"),
        ("(c) TXT split into quoted chunks does NOT alert", f(), False, ""),
        ("(c') a genuinely different TXT alerts", txt_diff, True, "default._domainkey"),
        ("(d) wildcard-answered name does NOT alert", f(), False, ""),
        ("(d') wildcard name with a different target alerts", wc_diff, True, "zz-wildcard-probe"),
        ("(e) localhost exclusion suppresses its record", f(), False, ""),
        ("(f) unexpected extra Cloudflare record alerts", extra, True, f"new.{FIX_DOM} A"),
        ("(g) half-old half-Cloudflare registry NS alerts", mixed, True, "registry NS"),
        ("(i) proxied placeholder answered by Cloudflare's edge does NOT alert", proxied, False, ""),
        ("(i') proxied name answering a non-Cloudflare IP alerts", proxied_off, True, "(proxied)"),
    ]


def self_test(tmp: Path) -> int:
    fails = 0
    for i, (label, fx, must, needle) in enumerate(scenarios()):
        out = run_fixture(fx, tmp / f"st_{i}.json")
        r = out["state"]["domains"][FIX_DOM]
        text = "; ".join(r["drift"])
        good = (out["drift"] == must) and (needle in text)
        if label.startswith("(e)"):
            good = good and any("localhost" in x for x in r["excluded"])
        fails += not good
        print(f"{'PASS' if good else 'FAIL'} {label}: {out['lines'][0]}")
    # www: one failure is a note, the second consecutive is DRIFT
    st = tmp / "st_www.json"
    first = run_fixture(fixture(www=503), st)["drift"]
    second = run_fixture(fixture(www=503), st)["drift"]
    good = (not first) and second
    fails += not good
    print(f"{'PASS' if good else 'FAIL'} (h) www not 200: run 1 no alert, run 2 alert")
    print(f"self-test: {'all passed' if not fails else f'{fails} FAILED'}")
    return 1 if fails else 0
