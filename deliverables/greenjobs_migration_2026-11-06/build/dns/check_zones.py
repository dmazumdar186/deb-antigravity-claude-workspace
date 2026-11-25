"""Check GreenJobs import-ready zone files against public DNS (read-only).

description: Parses every <domain>.zone in the zones folder (the BIND subset
  build_zones.py writes: $ORIGIN, $TTL, one record per line, `;` comments) and
  re-queries Cloudflare DNS-over-HTTPS for every name/type. Prints one line per
  record: MATCH (value is in the public answer set), DIFF (it is not, or the
  lookup failed), plus EXTRA lines for public values of that name/type the zone
  lacks (also a DIFF). TTLs are not compared (resolver TTLs count down).
  Read-only: public DoH GETs only, no credentials, no provider calls, spend 0.
inputs: [--dir DIR] [--domains d1,d2] [--readme README.md]
outputs: stdout MATCH/DIFF lines and a summary; with --readme, the summary is
  written between the CHECKER markers in that README (idempotent rewrite).
  exit 0 all MATCH, 1 any DIFF/EXTRA/lookup failure.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

DOH_URL = "https://cloudflare-dns.com/dns-query"
TYPE_CODES = {
    "A": 1,
    "NS": 2,
    "CNAME": 5,
    "SOA": 6,
    "MX": 15,
    "TXT": 16,
    "AAAA": 28,
    "SRV": 33,
    "CAA": 257,
}
HERE = Path(__file__).resolve().parent
DEFAULT_DIR = HERE / "zones_2026-11-25"
MARK_BEGIN = "<!-- CHECKER:BEGIN -->"
MARK_END = "<!-- CHECKER:END -->"


# ---------------------------------------------------------------- parsing


def _split_tokens(s: str) -> list[str]:
    """Whitespace tokens, keeping "quoted strings" (with \\" escapes) whole; stops at an unquoted ';'."""
    toks, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
        elif c == ";":
            break
        elif c == '"':
            j = i + 1
            while j < n and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            if j >= n:
                raise ValueError(f"unterminated quote: {s!r}")
            toks.append(s[i : j + 1])
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace() and s[j] not in '";':
                j += 1
            toks.append(s[i:j])
            i = j
    return toks


def _abs(name: str, origin: str) -> str:
    if name == "@":
        return origin
    if name.endswith("."):
        return name[:-1].lower()
    return f"{name}.{origin}".lower()


def parse_zone(text: str, origin: str | None = None) -> list[dict[str, Any]]:
    """[{'name','ttl','type','rdata'}] from a one-record-per-line BIND file. name is an FQDN without the dot."""
    recs: list[dict[str, Any]] = []
    default_ttl: int | None = None
    origin = origin.rstrip(".").lower() if origin else None
    for lineno, raw in enumerate(text.splitlines(), 1):
        toks = _split_tokens(raw)
        if not toks:
            continue
        if toks[0].upper() == "$ORIGIN":
            origin = toks[1].rstrip(".").lower()
            continue
        if toks[0].upper() == "$TTL":
            default_ttl = int(toks[1])
            continue
        if raw[:1].isspace():
            raise ValueError(
                f"line {lineno}: owner name required (no blank-owner continuation)"
            )
        if origin is None:
            raise ValueError(f"line {lineno}: no $ORIGIN")
        name, rest = _abs(toks[0], origin), toks[1:]
        ttl = default_ttl
        if rest and rest[0].isdigit():
            ttl, rest = int(rest[0]), rest[1:]
        if rest and rest[0].upper() == "IN":
            rest = rest[1:]
        if len(rest) < 2 or rest[0].upper() not in TYPE_CODES:
            raise ValueError(f"line {lineno}: cannot parse {raw!r}")
        rtype = rest[0].upper()
        rdata = rest[1:]
        if rtype in ("CNAME", "NS"):
            rdata = [_abs(rdata[0], origin) + "."]
        elif rtype == "MX":
            rdata = [rdata[0], _abs(rdata[1], origin) + "."]
        elif rtype == "SRV":
            rdata = rdata[:3] + [_abs(rdata[3], origin) + "."]
        if ttl is None:
            raise ValueError(f"line {lineno}: no TTL and no $TTL")
        recs.append({"name": name, "ttl": ttl, "type": rtype, "rdata": " ".join(rdata)})
    return recs


# ---------------------------------------------------------------- normalising


def txt_join(v: str) -> str:
    """'"a" "b"' -> 'ab'; unescapes \\" and \\\\."""
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', v)
    if not parts:
        return v.strip()
    return "".join(re.sub(r"\\(.)", r"\1", p) for p in parts)


def norm(rtype: str, v: str) -> str:
    """Canonical comparable form of one rdata string (zone or DoH)."""
    v = v.strip()
    if rtype == "TXT":
        return txt_join(v)
    parts = v.split()
    if rtype in ("CNAME", "NS"):
        return parts[0].lower().rstrip(".")
    if rtype == "MX":
        return f"{int(parts[0])} {parts[1].lower().rstrip('.')}"
    if rtype == "SRV":
        return " ".join(
            [str(int(p)) for p in parts[:3]] + [parts[3].lower().rstrip(".")]
        )
    if rtype == "AAAA":
        import ipaddress

        return str(ipaddress.ip_address(parts[0]))
    return v.lower()


# ---------------------------------------------------------------- DoH


def http_get(url: str, timeout: float = 10.0) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url, headers={"Accept": "application/dns-json", "User-Agent": "zone-check/1.0"}
    )
    try:
        with urllib.request.urlopen(
            req, timeout=timeout
        ) as r:  # noqa: S310 (fixed https host)
            return r.status, r.read(1_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""


def doh(name: str, rtype: str, fetch=http_get, tries: int = 3) -> dict[str, Any]:
    """{'ok', 'status', 'answers': [{'name','type','ttl','data'}] at exactly `name` of `rtype`, 'cname': [...] }.
    Never raises. ok=False means unknown (HTTP/timeout/SERVFAIL), never 'empty'."""
    url = f"{DOH_URL}?name={urllib.parse.quote(name)}&type={rtype}"
    err = "no attempt"
    for _ in range(tries):
        try:
            code, body = fetch(url)
            if code != 200:
                err = f"HTTP {code}"
                continue
            js = json.loads(body.decode("utf-8"))
        except Exception as e:  # timeout, TLS, bad JSON
            err = type(e).__name__
            continue
        st = js.get("Status")
        if st not in (0, 3):
            err = f"rcode {st}"
            continue
        want = TYPE_CODES[rtype]
        qn = name.lower().rstrip(".")
        ans = js.get("Answer") or []
        at = [a for a in ans if a.get("name", "").lower().rstrip(".") == qn]
        return {
            "ok": True,
            "status": st,
            "answers": [
                {"ttl": a.get("TTL"), "data": a.get("data", "")}
                for a in at
                if a.get("type") == want
            ],
            "cname": [a.get("data", "") for a in at if a.get("type") == 5],
        }
    return {"ok": False, "status": None, "answers": [], "cname": [], "error": err}


# ---------------------------------------------------------------- check


def check_domain(
    domain: str, recs: list[dict[str, Any]], fetch=http_get
) -> list[tuple[str, str]]:
    """[(verdict, line)] for one zone. verdict in MATCH / DIFF / EXTRA."""
    rrsets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in recs:
        rrsets.setdefault((r["name"], r["type"]), []).append(r)
    keys = sorted(rrsets)
    with ThreadPoolExecutor(max_workers=8) as ex:
        results = dict(zip(keys, ex.map(lambda k: doh(k[0], k[1], fetch), keys)))
    out: list[tuple[str, str]] = []
    for key in keys:
        name, rtype = key
        res = results[key]
        if not res["ok"]:
            for r in rrsets[key]:
                out.append(
                    (
                        "DIFF",
                        f"{name} {rtype} {r['rdata']}  (lookup failed: {res.get('error')})",
                    )
                )
            continue
        pub = {norm(rtype, a["data"]): a["data"] for a in res["answers"]}
        if rtype == "CNAME" and not pub and res["cname"]:
            pub = {norm("CNAME", c): c for c in res["cname"]}
        mine = set()
        for r in rrsets[key]:
            n = norm(rtype, r["rdata"])
            mine.add(n)
            if n in pub:
                out.append(("MATCH", f"{name} {rtype} {r['rdata']}"))
            else:
                shown = "; ".join(pub.values()) or (
                    "NXDOMAIN" if res["status"] == 3 else "no record"
                )
                out.append(("DIFF", f"{name} {rtype} {r['rdata']}  (public: {shown})"))
        for n, raw in pub.items():
            if n not in mine:
                out.append(
                    ("EXTRA", f"{name} {rtype} {raw}  (public value not in zone)")
                )
    return out


def load_zone_file(path: Path) -> list[dict[str, Any]]:
    return parse_zone(path.read_text(encoding="utf-8"), origin=path.stem)


def write_readme_block(readme: Path, block: str) -> None:
    text = readme.read_text(encoding="utf-8")
    if MARK_BEGIN not in text or MARK_END not in text:
        raise SystemExit(f"{readme}: CHECKER markers missing")
    head, rest = text.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    readme.write_text(
        f"{head}{MARK_BEGIN}\n{block}\n{MARK_END}{tail}", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--domains", default="")
    ap.add_argument(
        "--readme",
        type=Path,
        default=None,
        help="write the summary between the CHECKER markers",
    )
    a = ap.parse_args(argv)
    files = sorted(a.dir.glob("*.zone"))
    if a.domains:
        want = {d.strip() for d in a.domains.split(",") if d.strip()}
        files = [f for f in files if f.stem in want]
    if not files:
        print(f"no .zone files in {a.dir}", file=sys.stderr)
        return 1
    summary, diffs, bad = [], [], 0
    for f in files:
        res = check_domain(f.stem, load_zone_file(f))
        c = {v: sum(1 for x, _ in res if x == v) for v in ("MATCH", "DIFF", "EXTRA")}
        for v, line in res:
            print(f"{v:5} {line}")
        summary.append(
            f"| {f.stem} | {c['MATCH'] + c['DIFF']} | {c['MATCH']} | {c['DIFF']} | {c['EXTRA']} |"
        )
        diffs += [f"- {v} {line}" for v, line in res if v != "MATCH"]
        bad += c["DIFF"] + c["EXTRA"]
    total = "PASS (all MATCH)" if not bad else f"FAIL ({bad} DIFF/EXTRA lines)"
    block = "\n".join(
        [
            "| Zone | Records | MATCH | DIFF | EXTRA |",
            "|---|---|---|---|---|",
            *summary,
            "",
            f"Result: {total}.",
        ]
        + (["", "Non-matching lines:", "", *diffs] if diffs else [])
    )
    print("\n" + block)
    if a.readme:
        write_readme_block(a.readme, block)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
