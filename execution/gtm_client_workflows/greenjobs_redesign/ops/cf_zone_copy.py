"""Copy the GreenJobs domains' public DNS into new Cloudflare zones (Free plan, DNS only).

description: Builds a record plan from the 2026-11-20 public zone inventory and, only with
  --live, creates the missing zones on the GreenJobs Cloudflare account and the missing
  records in them (proxied=false). Live DNS is never touched: nameservers are not moved, so
  the new zones stay "pending" until the registrar change. Idempotent: an existing zone is
  reused, an existing identical record is skipped, nothing is ever modified or deleted, and a
  conflicting record set is printed and left alone. Spend is always 0.00 (Free zones).
inputs: [--plan] [--export-plan PATH] [--extra-records PATH] [--no-wildcard]
  [--live --confirm-account-name NAME [--account-id ID]] [--verify] [--self-test]
  env (live/verify only): GREENJOBS_CF_TOKEN (never printed)
outputs: .tmp/cf_zone_copy_plan.json (every mode); .tmp/cf_zone_copy_verify.json (--verify:
  status + the two assigned nameservers per zone); stdout per-zone records and counts;
  live runs append a 0.00 row to .tmp/greenjobs_ops/cost_ledger.jsonl.
  exit 0 ok; 1 verify found a missing zone/record or live left a conflict/error; 2 bad input,
  token, account or confirmation (fail loud, nothing written to Cloudflare).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

API = "https://api.cloudflare.com/client/v4"
TOKEN_ENV = "GREENJOBS_CF_TOKEN"
TMP = C.REPO / ".tmp"
PLAN_OUT = TMP / "cf_zone_copy_plan.json"
VERIFY_OUT = TMP / "cf_zone_copy_verify.json"
LEDGER = C.STATE_DIR / "cost_ledger.jsonl"
COMMENT = "cf_zone_copy: copied from public DNS 2026-11-20"
PROXIABLE = {"A", "AAAA", "CNAME"}
TTL_MIN, TTL_MAX = 60, 86400
MAX_RETRIES = 4
TIMEOUT = 30.0


class CFError(RuntimeError):
    pass


class InputError(ValueError):
    pass


# ---------------------------------------------------------------- extraction (pure, offline)


def _ttl(raw: Any, notes: list[str], where: str) -> int:
    t = int(raw)
    c = min(max(t, TTL_MIN), TTL_MAX)
    if c != t:
        notes.append(
            f"{where}: ttl {t} clamped to {c} (Cloudflare range {TTL_MIN}-{TTL_MAX})"
        )
    return c


def parse_caa(data: str) -> dict[str, Any]:
    m = re.match(r'^\s*(\d+)\s+([A-Za-z0-9]+)\s+"?(.*?)"?\s*$', data)
    if not m:
        raise InputError(f"unparseable CAA {data!r}")
    return {"flags": int(m.group(1)), "tag": m.group(2).lower(), "value": m.group(3)}


def norm_content(rtype: str, content: str) -> str:
    """Comparison form: hosts lowercased without the trailing dot, TXT strings joined."""
    if rtype in ("CNAME", "MX", "NS"):
        return C.norm_host(content)
    if rtype == "TXT":
        return C.txt_join(content)
    if rtype == "CAA":
        d = parse_caa(content)
        return f'{d["flags"]} {d["tag"]} {d["value"]}'
    return content.strip().lower()


def rec_key(r: dict[str, Any]) -> tuple:
    """(type, name, content[, priority]): the upsert identity for plan and Cloudflare records."""
    t = r["type"].upper()
    if t == "CAA" and isinstance(r.get("data"), dict) and r["data"].get("tag"):
        d = r["data"]
        content = (
            f'{int(d.get("flags", 0))} {str(d["tag"]).lower()} {d.get("value", "")}'
        )
    else:
        content = norm_content(t, r.get("content", ""))
    pr = int(r["priority"]) if t == "MX" and r.get("priority") is not None else None
    return (t, C.norm_host(r["name"]), content, pr)


def _record(rtype: str, name: str, data: str, ttl: int) -> dict[str, Any]:
    name = C.norm_host(name)
    if rtype == "MX":
        parts = data.split()
        if len(parts) != 2 or not parts[0].isdigit():
            raise InputError(f"unparseable MX {data!r} at {name}")
        return {
            "type": "MX",
            "name": name,
            "content": C.norm_host(parts[1]),
            "priority": int(parts[0]),
            "ttl": ttl,
        }
    if rtype == "CAA":
        d = parse_caa(data)
        return {
            "type": "CAA",
            "name": name,
            "content": f'{d["flags"]} {d["tag"]} "{d["value"]}"',
            "data": d,
            "ttl": ttl,
        }
    if rtype in ("CNAME", "NS"):
        data = C.norm_host(data)
    elif rtype == "TXT":
        data = data.strip()  # kept exactly (quoted strings), compared via txt_join
    rec = {"type": rtype, "name": name, "content": data, "ttl": ttl}
    if rtype in PROXIABLE:
        rec["proxied"] = False
    return rec


def extract_zone(entry: dict[str, Any], wildcard: bool = True) -> dict[str, Any]:
    """One inventory domain -> {'zone', 'skip_zone', 'records', 'notes'}. Rules in the directive."""
    zone = C.norm_host(entry["domain"])
    dns: dict[str, Any] = entry.get("dns") or {}
    notes: list[str] = []
    apex = [v for k, v in dns.items() if C.norm_host(k.split("|")[0]) == zone]
    if apex and all(v.get("status") == 3 for v in apex):
        return {
            "zone": zone,
            "skip_zone": "apex is NXDOMAIN (name not registered): no zone created",
            "records": [],
            "notes": notes,
        }

    cnames: dict[str, dict[str, Any]] = {}
    aliased: set[str] = set()  # names whose answers start with a CNAME (any query type)
    other: list[dict[str, Any]] = []
    for key, res in dns.items():
        if "|" not in key:
            raise InputError(f"{zone}: bad key {key!r}")
        qname, qtype = key.split("|", 1)
        qname, qtype = C.norm_host(qname), qtype.upper()
        if res.get("status") != 0:
            continue
        answers = res.get("answers") or []
        if any(a.get("type") == "CNAME" for a in answers):
            aliased.add(qname)
        if qtype == "CNAME":
            cn = [a for a in answers if a.get("type") == "CNAME"]
            if len(cn) > 1:
                notes.append(
                    f"{qname} CNAME: {len(cn)} answers, kept the first (rest is the chain)"
                )
            if cn:
                cnames[qname] = _record(
                    "CNAME",
                    qname,
                    cn[0]["data"],
                    _ttl(cn[0]["ttl"], notes, f"{qname} CNAME"),
                )
            continue
        if any(a.get("type") == "CNAME" for a in answers):
            continue  # alias chain: the A/MX/... answers belong to the target, not this name
        if qtype == "SOA" or (qtype == "NS" and qname == zone):
            continue  # Cloudflare owns apex NS and SOA
        for a in answers:
            if a.get("type") != qtype:
                continue
            other.append(
                _record(
                    qtype, qname, a["data"], _ttl(a["ttl"], notes, f"{qname} {qtype}")
                )
            )
    probed_cnames = set(cnames)

    if (
        wildcard
    ):  # several probed names, incl. a DKIM selector, aliasing to one target = a wildcard CNAME
        by_target: dict[str, list[str]] = {}
        for n, r in cnames.items():
            if n not in (zone, f"www.{zone}"):
                by_target.setdefault(r["content"], []).append(n)
        for target, names in by_target.items():
            if len(names) >= 3 and any("._domainkey." in n for n in names):
                ttl = cnames[names[0]]["ttl"]
                for n in names:
                    del cnames[n]
                cnames[f"*.{zone}"] = _record("CNAME", f"*.{zone}", target, ttl)
                notes.append(
                    f"wildcard inferred: {len(names)} probed names (incl. DKIM selectors) all CNAME to {target}; "
                    f"emitted one *.{zone} CNAME instead (--no-wildcard to copy them one by one)"
                )

    for n in sorted(aliased - probed_cnames):
        if f"*.{zone}" in cnames:
            continue  # answered by the inferred wildcard CNAME, which reproduces it
        notes.append(f"{n}: aliased in a non-CNAME answer but no CNAME query result; not copied")

    records = list(cnames.values()) + [r for r in other if r["name"] not in cnames]
    out, seen = [], set()
    for r in records:
        k = rec_key(r)
        if k not in seen:
            seen.add(k)
            out.append(r)
    out.sort(
        key=lambda r: (
            r["name"] != zone,
            r["name"],
            r["type"],
            r.get("priority") or 0,
            r["content"],
        )
    )
    return {"zone": zone, "skip_zone": None, "records": out, "notes": notes}


def load_extras(path: Path, zones: list[str]) -> list[dict[str, Any]]:
    """List of {zone,type,name,content|value,ttl,priority?}, or resend_domains.py's export
    ({"send.<zone>": [{type,name,value,priority}]}). Relative names get '.<zone>' appended.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    if isinstance(raw, dict):
        for dom, recs in raw.items():
            z = next(
                (
                    z
                    for z in zones
                    if C.norm_host(dom) == z or C.norm_host(dom).endswith("." + z)
                ),
                None,
            )
            for r in recs or []:
                rows.append({**r, "zone": z or dom})
    elif isinstance(raw, list):
        rows = raw
    else:
        raise InputError(
            "--extra-records: expected a list or a {domain: [records]} object"
        )
    out = []
    for r in rows:
        zone = C.norm_host(str(r.get("zone", "")))
        if zone not in zones:
            raise InputError(f"--extra-records: zone {zone!r} is not in the plan")
        t = str(r.get("type", "")).upper()
        content = r.get("content", r.get("value"))
        if t not in ("A", "AAAA", "CNAME", "MX", "TXT", "CAA", "NS") or not content:
            raise InputError(f"--extra-records: bad record {r!r}")
        name = C.norm_host(str(r.get("name") or "@"))
        name = (
            zone
            if name in ("@", zone)
            else (name if name.endswith("." + zone) else f"{name}.{zone}")
        )
        ttl = _ttl(r.get("ttl") or 3600, [], name)
        data = f'{r["priority"]} {content}' if t == "MX" else str(content)
        if t == "MX" and r.get("priority") is None:
            raise InputError(f"--extra-records: MX without priority at {name}")
        if t == "TXT" and not data.startswith('"'):
            data = '"' + data.replace('"', '\\"') + '"'
        out.append({**_record(t, name, data, ttl), "zone": zone, "source": "extra"})
    return out


def build_plan(
    inv: dict[str, Any],
    extras: list[dict[str, Any]] | None = None,
    wildcard: bool = True,
) -> dict[str, Any]:
    zones = [extract_zone(d, wildcard) for d in inv.get("domains", [])]
    if not zones:
        raise InputError("inventory has no domains")
    by = {z["zone"]: z for z in zones if not z["skip_zone"]}
    for r in extras or []:
        z = by[r.pop("zone")]
        names_cname = {x["name"] for x in z["records"] if x["type"] == "CNAME"}
        if (r["type"] == "CNAME") != (r["name"] in names_cname) and (
            r["name"] in names_cname
            or any(x["name"] == r["name"] for x in z["records"])
        ):
            raise InputError(
                f"--extra-records: {r['name']} would mix a CNAME with other records"
            )
        if rec_key(r) not in {rec_key(x) for x in z["records"]}:
            z["records"].append(r)
    return {
        "source": str(C.INVENTORY_JSON.relative_to(C.REPO)),
        "proxied": False,
        "zones": zones,
    }


def print_plan(plan: dict[str, Any]) -> None:
    rows = []
    for z in plan["zones"]:
        print(f"\n== {z['zone']}")
        if z["skip_zone"]:
            print(f"   SKIPPED: {z['skip_zone']}")
        for r in z["records"]:
            pr = f" {r['priority']}" if r.get("priority") is not None else ""
            print(
                f"   {r['type']:<5} {r['name']:<45} ttl {r['ttl']:<6}{pr} {r['content'][:90]}"
            )
        for n in z["notes"]:
            print(f"   note: {n}")
        counts: dict[str, int] = {}
        for r in z["records"]:
            counts[r["type"]] = counts.get(r["type"], 0) + 1
        rows.append((z["zone"], counts, len(z["records"]), z["skip_zone"]))
    types = ["A", "AAAA", "CNAME", "MX", "TXT", "CAA", "NS"]
    print("\n" + f"{'zone':<28}" + "".join(f"{t:>6}" for t in types) + f"{'total':>7}")
    for zone, counts, total, skip in rows:
        print(
            f"{zone:<28}"
            + "".join(f"{counts.get(t, 0):>6}" for t in types)
            + f"{total:>7}"
            + ("  (skipped)" if skip else "")
        )
    print(
        f"{'ALL':<28}"
        + "".join(f"{sum(c.get(t, 0) for _, c, _, _ in rows):>6}" for t in types)
        + f"{sum(r[2] for r in rows):>7}"
    )


# ---------------------------------------------------------------- Cloudflare API

Transport = Callable[
    [str, str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]
]


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(
            req, timeout=timeout
        ) as r:  # noqa: S310 (fixed https host)
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b""


class CF:
    def __init__(
        self,
        token: str,
        transport: Transport = urllib_transport,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not token:
            raise CFError(f"{TOKEN_ENV} is not set")
        self._token, self._t, self._sleep = token, transport, sleep

    def call(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        query: dict | None = None,
    ) -> dict[str, Any]:
        url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "User-Agent": "GreenJobsOps/1.0",
        }
        for attempt in range(MAX_RETRIES + 1):
            try:
                code, hdrs, raw = self._t(method, url, headers, data, TIMEOUT)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt == MAX_RETRIES:
                    raise CFError(f"{method} {path}: {type(e).__name__}") from e
                self._sleep(2**attempt)
                continue
            if code == 429 or code >= 500:
                if attempt == MAX_RETRIES:
                    raise CFError(
                        f"{method} {path}: HTTP {code} after {MAX_RETRIES} retries"
                    )
                ra = {k.lower(): v for k, v in hdrs.items()}.get("retry-after", "")
                self._sleep(
                    min(float(ra), 120.0)
                    if ra.replace(".", "", 1).isdigit()
                    else 2**attempt
                )
                continue
            try:
                js = json.loads(raw.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise CFError(f"{method} {path}: HTTP {code}, non-JSON body") from None
            if code >= 400 or not js.get("success", False):
                errs = (
                    "; ".join(
                        f"{e.get('code')} {e.get('message')}"
                        for e in js.get("errors") or []
                    )
                    or "no detail"
                )
                raise CFError(f"{method} {path}: HTTP {code}: {errs}")
            return js
        raise CFError(f"{method} {path}: retries exhausted")  # unreachable

    def paged(self, path: str, query: dict | None = None) -> list[dict[str, Any]]:
        out, page = [], 1
        while True:
            js = self.call(
                "GET", path, query={**(query or {}), "per_page": 100, "page": page}
            )
            out.extend(js.get("result") or [])
            total = int((js.get("result_info") or {}).get("total_pages") or 1)
            if page >= total or not js.get("result"):
                return out
            page += 1


def resolve_account(
    cf: CF, token: str, account_id: str | None, confirm: str | None, need_confirm: bool
) -> dict[str, Any]:
    """Token active -> exactly one account (or --account-id) -> name equals --confirm-account-name."""
    if token.startswith("cfat_"):
        accts = cf.paged("/accounts")
        aid = account_id or (accts[0]["id"] if len(accts) == 1 else None)
        if not aid:
            raise CFError(
                f"account token sees {len(accts)} accounts: pass --account-id"
            )
        status = cf.call("GET", f"/accounts/{aid}/tokens/verify")["result"].get(
            "status"
        )
    else:
        status = cf.call("GET", "/user/tokens/verify")["result"].get("status")
        accts = cf.paged("/accounts")
    if status != "active":
        raise CFError(f"token status is {status!r}, not active")
    if account_id:
        accts = [a for a in accts if a.get("id") == account_id]
        if not accts:
            raise CFError("--account-id is not visible to this token")
    if len(accts) != 1:
        raise CFError(f"token sees {len(accts)} accounts: pass --account-id")
    acct = accts[0]
    if (
        need_confirm
        and (confirm or "").strip().casefold()
        != str(acct.get("name", "")).strip().casefold()
    ):
        raise CFError(
            f"--confirm-account-name does not match the token's account {acct.get('name')!r}"
        )
    return acct


def find_zone(cf: CF, name: str, account_id: str) -> dict[str, Any] | None:
    zs = cf.call("GET", "/zones", query={"name": name}).get("result") or []
    for z in zs:
        if (z.get("account") or {}).get("id") != account_id:
            raise CFError(
                f"{name}: zone exists on another account ({(z.get('account') or {}).get('name')!r}); left alone"
            )
        return z
    return None


def create_body(r: dict[str, Any]) -> dict[str, Any]:
    b = {"type": r["type"], "name": r["name"], "ttl": r["ttl"], "comment": COMMENT}
    if r["type"] == "CAA":
        b["data"] = r["data"]
    else:
        b["content"] = r["content"]
    if r.get("priority") is not None:
        b["priority"] = r["priority"]
    if r["type"] in PROXIABLE:
        b["proxied"] = False
    return b


def diff_zone(planned: list[dict[str, Any]], existing: list[dict[str, Any]]):
    """-> (to_create, conflicts, missing, extra). A (type,name) group with any existing record not in
    the plan is a conflict: printed, none of it created. A CNAME never shares a name."""
    have = {rec_key(e) for e in existing}
    want = {rec_key(p) for p in planned}
    missing = [p for p in planned if rec_key(p) not in have]
    extra = [e for e in existing if rec_key(e) not in want]
    to_create, conflicts = [], []
    for p in missing:
        name = C.norm_host(p["name"])
        clash = [
            e
            for e in extra
            if C.norm_host(e["name"]) == name
            and (e["type"] == p["type"] or "CNAME" in (e["type"], p["type"]))
        ]
        (conflicts if clash else to_create).append((p, clash) if clash else p)
    return to_create, conflicts, missing, extra


def run_live(cf: CF, plan: dict[str, Any], acct: dict[str, Any]) -> int:
    bad = 0
    for z in plan["zones"]:
        if z["skip_zone"]:
            print(f"{z['zone']}: skipped ({z['skip_zone']})")
            continue
        try:
            zone = find_zone(cf, z["zone"], acct["id"])
            if zone:
                print(f"{z['zone']}: zone exists ({zone.get('status')}), reused")
            else:
                zone = cf.call(
                    "POST",
                    "/zones",
                    {
                        "name": z["zone"],
                        "account": {"id": acct["id"]},
                        "type": "full",
                        "jump_start": False,
                    },
                )["result"]
                print(f"{z['zone']}: zone created ({zone.get('status')})")
            plan_id = (
                (zone.get("plan") or {}).get("legacy_id")
                or (zone.get("plan") or {}).get("name")
                or ""
            ).lower()
            if plan_id and "free" not in plan_id:
                print(
                    f"{z['zone']}: WARNING plan is {plan_id!r}, not Free; plan left unchanged"
                )
            existing = cf.paged(f"/zones/{zone['id']}/dns_records")
            to_create, conflicts, _, _ = diff_zone(z["records"], existing)
            for p in to_create:
                cf.call("POST", f"/zones/{zone['id']}/dns_records", create_body(p))
                print(f"   + {p['type']} {p['name']} {p['content'][:70]}")
            for p, clash in conflicts:
                bad += 1
                print(
                    f"   ! CONFLICT {p['type']} {p['name']}: planned {p['content'][:60]!r}; existing "
                    + ", ".join(
                        f"{e['type']} {e.get('content', '')[:60]!r}" for e in clash
                    )
                    + " (left alone)"
                )
            print(
                f"   {len(to_create)} created, {len(z['records']) - len(to_create) - len(conflicts)} already present, {len(conflicts)} conflicts"
            )
        except CFError as e:
            bad += 1
            print(f"{z['zone']}: ERROR {e}")
    C.append_jsonl(
        LEDGER,
        {
            "at": C.now_iso(),
            "script": "cf_zone_copy",
            "service": "cloudflare-dns",
            "spend": 0.00,
            "note": "Free zones",
        },
    )
    return 1 if bad else 0


def run_verify(cf: CF, plan: dict[str, Any], acct: dict[str, Any]) -> int:
    report, bad = {
        "checked_at": C.now_iso(),
        "account": acct.get("name"),
        "zones": {},
    }, 0
    for z in plan["zones"]:
        if z["skip_zone"]:
            continue
        try:
            zone = find_zone(cf, z["zone"], acct["id"])
        except CFError as e:
            zone, err = None, str(e)
        else:
            err = None if zone else "zone missing"
        if not zone:
            bad += 1
            report["zones"][z["zone"]] = {
                "status": None,
                "name_servers": [],
                "error": err,
                "expected": len(z["records"]),
            }
            print(f"{z['zone']}: MISSING ZONE ({err})")
            continue
        existing = cf.paged(f"/zones/{zone['id']}/dns_records")
        _, _, missing, extra = diff_zone(z["records"], existing)
        bad += bool(missing)
        ns = zone.get("name_servers") or []
        report["zones"][z["zone"]] = {
            "status": zone.get("status"),
            "name_servers": ns,
            "expected": len(z["records"]),
            "found": len(z["records"]) - len(missing),
            "missing": [f"{m['type']} {m['name']} {m['content']}" for m in missing],
            "extra": [f"{e['type']} {e['name']} {e.get('content', '')}" for e in extra],
        }
        print(
            f"{z['zone']}: {zone.get('status')} ns={','.join(ns)} expected {len(z['records'])} found "
            f"{len(z['records']) - len(missing)} missing {len(missing)} extra {len(extra)}"
        )
        for m in missing:
            print(f"   - missing {m['type']} {m['name']} {m['content'][:70]}")
    C.write_json(VERIFY_OUT, report)
    print(f"verify -> {VERIFY_OUT.relative_to(C.REPO)}")
    return 1 if bad else 0


# ---------------------------------------------------------------- self-test (offline)


def self_test() -> int:
    global LEDGER
    import tempfile

    LEDGER = Path(tempfile.mkdtemp(prefix="cf_zone_copy_selftest_")) / "cost_ledger.jsonl"  # never the real ledger
    ans = lambda t, ttl, d: {"type": t, "ttl": ttl, "data": d}  # noqa: E731
    inv = {
        "domains": [
            {
                "domain": "ex.test",
                "dns": {
                    "ex.test|NS": {
                        "status": 0,
                        "answers": [
                            ans("NS", 3600, "ns1.old.test."),
                            ans("NS", 3600, "ns2.old.test."),
                        ],
                    },
                    "ex.test|SOA": {
                        "status": 0,
                        "answers": [ans("SOA", 3600, "ns1.old.test. h. 1 2 3 4 5")],
                    },
                    "ex.test|A": {"status": 0, "answers": [ans("A", 30, "192.0.2.1")]},
                    "ex.test|MX": {
                        "status": 0,
                        "answers": [
                            ans("MX", 3600, "10 mx1.ex.test."),
                            ans("MX", 3600, "10 mx1.ex.test."),
                        ],
                    },
                    "ex.test|TXT": {
                        "status": 0,
                        "answers": [ans("TXT", 3600, '"v=spf1 a" " -all"')],
                    },
                    "ex.test|CAA": {
                        "status": 0,
                        "answers": [ans("CAA", 3600, '0 issue "letsencrypt.org"')],
                    },
                    "www.ex.test|A": {
                        "status": 0,
                        "answers": [
                            ans("CNAME", 3600, "edge.cdn.test."),
                            ans("A", 300, "198.51.100.7"),
                        ],
                    },
                    "www.ex.test|NS": {
                        "status": 0,
                        "answers": [ans("CNAME", 3600, "edge.cdn.test.")],
                    },
                    "www.ex.test|CNAME": {
                        "status": 0,
                        "answers": [ans("CNAME", 3600, "edge.cdn.test.")],
                    },
                    "sub.ex.test|NS": {
                        "status": 0,
                        "answers": [ans("NS", 3600, "ns.sub-host.test.")],
                    },
                    "gone.ex.test|A": {"status": 3, "answers": []},
                    "alias.ex.test|A": {
                        "status": 0,
                        "answers": [ans("CNAME", 3600, "far.cdn.test."), ans("A", 300, "198.51.100.8")],
                    },
                },
            },
            {
                "domain": "nx.test",
                "dns": {
                    "nx.test|NS": {"status": 3, "answers": []},
                    "nx.test|A": {"status": 3, "answers": []},
                },
            },
        ]
    }
    plan = build_plan(inv)
    z = plan["zones"][0]
    keys = {
        (r["type"], r["name"], r["content"], r.get("priority")) for r in z["records"]
    }
    assert (
        "CNAME",
        "www.ex.test",
        "edge.cdn.test",
        None,
    ) in keys, "CNAME kept at its name"
    assert not any(
        r["name"] == "www.ex.test" and r["type"] != "CNAME" for r in z["records"]
    ), "no A beside a CNAME"
    assert not any(
        r["name"] == "alias.ex.test" for r in z["records"]
    ), "A under a CNAME chain (no CNAME query) not copied"
    assert any("alias.ex.test" in n for n in z["notes"]), "uncopied alias is noted"
    assert "198.51.100.7" not in {
        r["content"] for r in z["records"]
    }, "chain-tail A dropped"
    assert not any(
        r["type"] in ("NS", "SOA") and r["name"] == "ex.test" for r in z["records"]
    ), "apex NS/SOA skipped"
    assert (
        "NS",
        "sub.ex.test",
        "ns.sub-host.test",
        None,
    ) in keys, "subdomain delegation kept"
    mx = [r for r in z["records"] if r["type"] == "MX"]
    assert (
        len(mx) == 1 and mx[0]["priority"] == 10 and mx[0]["content"] == "mx1.ex.test"
    ), "MX split, dot stripped, deduped"
    txt = [r for r in z["records"] if r["type"] == "TXT"][0]
    assert (
        txt["content"] == '"v=spf1 a" " -all"' and rec_key(txt)[2] == "v=spf1 a -all"
    ), "TXT kept exactly, joined for compare"
    caa = [r for r in z["records"] if r["type"] == "CAA"][0]
    assert caa["data"] == {
        "flags": 0,
        "tag": "issue",
        "value": "letsencrypt.org",
    }, "CAA parsed"
    assert [r for r in z["records"] if r["type"] == "A"][0][
        "ttl"
    ] == 60, "ttl clamped to 60"
    assert all(
        r.get("proxied") is False for r in z["records"] if r["type"] in PROXIABLE
    ), "DNS only"
    assert plan["zones"][1]["skip_zone"], "NXDOMAIN zone skipped"
    assert len(z["records"]) == 6, f"6 records expected, got {len(z['records'])}"

    # Live path against a fake API: pagination, 429 retry, reuse, idempotent re-run, conflict left alone.
    state = {
        "zones": [
            {
                "id": "z1",
                "name": "ex.test",
                "status": "pending",
                "account": {"id": "a1"},
                "plan": {"legacy_id": "free"},
                "name_servers": ["x.ns.cloudflare.com", "y.ns.cloudflare.com"],
            }
        ],
        "records": [
            {
                "id": f"r{i}",
                "type": "TXT",
                "name": f"pad{i}.ex.test",
                "content": '"pad"',
            }
            for i in range(150)
        ]
        + [
            {
                "id": "c1",
                "type": "CNAME",
                "name": "www.ex.test",
                "content": "someone-else.test",
            }
        ],
        "posts": 0,
        "hits429": 0,
    }

    def fake(method, url, headers, body, timeout):
        assert "Bearer t0k" in headers["Authorization"]
        u = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        ok = lambda res, info=None: (
            200,
            {},
            json.dumps(
                {"success": True, "result": res, "result_info": info or {}}
            ).encode(),
        )  # noqa: E731
        if u.path.endswith("/user/tokens/verify"):
            if not state["hits429"]:
                state["hits429"] += 1
                return 429, {"Retry-After": "1"}, b""
            return ok({"status": "active"})
        if u.path.endswith("/accounts"):
            return ok([{"id": "a1", "name": "Acme's Account"}], {"total_pages": 1})
        if u.path.endswith("/zones") and method == "GET":
            return ok([z for z in state["zones"] if z["name"] == q.get("name")])
        if u.path.endswith("/zones") and method == "POST":
            b = json.loads(body)
            assert b["jump_start"] is False and b["type"] == "full" and "plan" not in b
            nz = {
                "id": "z2",
                "name": b["name"],
                "status": "pending",
                "account": {"id": "a1"},
                "plan": {"legacy_id": "free"},
            }
            state["zones"].append(nz)
            return ok(nz)
        if u.path.endswith("/dns_records") and method == "GET":
            p, per = int(q["page"]), int(q["per_page"])
            return ok(
                state["records"][(p - 1) * per : p * per],
                {"total_pages": -(-len(state["records"]) // per)},
            )
        if u.path.endswith("/dns_records") and method == "POST":
            b = json.loads(body)
            assert b.get("proxied", False) is False
            state["posts"] += 1
            state["records"].append(
                {**b, "id": f"n{state['posts']}", "content": b.get("content") or ""}
            )
            return ok(b)
        return (
            404,
            {},
            b'{"success":false,"errors":[{"code":7003,"message":"no route"}]}',
        )

    slept: list[float] = []
    cf = CF("t0k", fake, slept.append)
    acct = resolve_account(cf, "t0k", None, "acme's account", True)
    assert slept == [1.0], "Retry-After honoured"
    try:
        resolve_account(cf, "t0k", None, "Wrong Name", True)
        raise AssertionError("name mismatch must fail")
    except CFError:
        pass
    small = {"zones": [z]}
    rc1 = run_live(cf, small, acct)
    assert rc1 == 1, "www conflict reported"
    assert state["posts"] == 5, f"5 records created, got {state['posts']}"
    assert any(
        r["id"] == "c1" and r["content"] == "someone-else.test"
        for r in state["records"]
    ), "conflict left alone"
    rc2 = run_live(cf, small, acct)
    assert state["posts"] == 5, "re-run creates nothing"
    assert rc2 == 1
    print(
        "self-test: PASS (extraction rules, NXDOMAIN skip, pagination, 429 retry, account check, idempotent re-run, conflict)"
    )
    return 0


# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="offline plan (default)")
    mode.add_argument(
        "--live", action="store_true", help="create missing zones/records"
    )
    mode.add_argument(
        "--verify", action="store_true", help="read-only compare + nameservers"
    )
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--inventory", default=str(C.INVENTORY_JSON))
    ap.add_argument("--export-plan", metavar="PATH")
    ap.add_argument("--extra-records", metavar="PATH")
    ap.add_argument(
        "--no-wildcard",
        action="store_true",
        help="copy wildcard-answered names one by one",
    )
    ap.add_argument("--confirm-account-name")
    ap.add_argument("--account-id")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.live and not a.confirm_account_name:
        ap.error("--live requires --confirm-account-name")
    try:
        inv = json.loads(Path(a.inventory).read_text(encoding="utf-8"))
        zones = [C.norm_host(d["domain"]) for d in inv.get("domains", [])]
        extras = load_extras(Path(a.extra_records), zones) if a.extra_records else []
        plan = build_plan(inv, extras, wildcard=not a.no_wildcard)
    except (OSError, json.JSONDecodeError, KeyError, InputError) as e:
        print(f"ERROR input: {e}", file=sys.stderr)
        return 2
    C.write_json(PLAN_OUT, plan)
    if a.export_plan:
        C.write_json(Path(a.export_plan), plan)
    rc = 0
    if not (a.live or a.verify):
        print_plan(plan)
        print(f"\nplan -> {PLAN_OUT.relative_to(C.REPO)} (offline, nothing sent)")
    else:
        token = os.environ.get(TOKEN_ENV, "")
        try:
            cf = CF(token)
            acct = resolve_account(
                cf, token, a.account_id, a.confirm_account_name, need_confirm=a.live
            )
            print(f"account: {acct.get('name')}")
            rc = run_live(cf, plan, acct) if a.live else run_verify(cf, plan, acct)
        except CFError as e:
            print(f"ERROR cloudflare: {e}", file=sys.stderr)
            rc = 2
    print("spend: 0.00")
    return rc


if __name__ == "__main__":
    sys.exit(main())
