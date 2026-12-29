#!/usr/bin/env python3
"""Every job count the site shows equals the number of live jobs, and no board is empty while its jobs exist.

description: H30 / GRE-6 guard. On 28 Dec 2026 a ConservationJobs link listed 0 of 169 roles, and the per-sector
  figures in pages read without scripts (search engines, AI assistants) were as old as the last build. For one site
  this reads /api/stats and then, as plain HTML without scripts: the board of every sector, every short or old
  sector name a link may carry, every sector domain, the home tiles, the Sectors page, the salary guide and the
  market pages with their Guides index. Read-only GETs, no login, prints no personal data.
inputs: --site ie|uk|both, --base URL (default: the public www host), --settle SECONDS; --access-from-env with a staging
  --base: env GREENJOBS_SMOKE_ACCESS_CLIENT_ID and GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET (Cloudflare Access service token)
outputs: one line per failed check and a summary; exit 0 all equal, 1 a mismatch, 2 the site could not be read
A mismatch is measured a second time after --settle seconds (pages are cached for up to 5 minutes, so a job that is
published in between shows late); only what is still wrong then is reported.

CLI:
  python3 execution/gtm_client_workflows/greenjobs_redesign/ops/board_counts.py --site both
  python3 execution/gtm_client_workflows/greenjobs_redesign/ops/board_counts.py --site ie --settle 0 \\
    --base https://greenjobs-gj-stg-ie.pages.dev --access-from-env
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

HOSTS = {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}
# names links have carried or people type; each must open a board with roles whenever its sector has any
SHORT_NAMES = {
    "conservation": "Ecology, nature recovery & biodiversity",
    "Conservation, nature recovery & biodiversity": "Ecology, nature recovery & biodiversity",
    "ecology": "Ecology, nature recovery & biodiversity",
    "wind": "Wind energy",
    "solar": "Solar energy",
    "renewable-energy": "Renewable energy & storage",
}
DOMAINS = ("ecologyjobsuk.com", "conservationjobsuk.com", "windjobsuk.com", "waterjobsuk.com", "wastejobsuk.com",
           "solarjobsuk.com", "renewableenergyjobsuk.com", "environmentaljobsuk.com")
SETTLE = 330
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
ENVIRONMENTS = Path(__file__).resolve().parents[1] / "deploy" / "environments.json"
# env var -> header, as deploy/smoke.py sends them
ACCESS = {"GREENJOBS_SMOKE_ACCESS_CLIENT_ID": "CF-Access-Client-Id",
          "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": "CF-Access-Client-Secret"}


def http_get(url: str, urlopen=None) -> tuple[int, str, str]:
    """(status, final url, body); status 0 when no answer came. Tried again after no answer, 429 or 5xx."""
    for wait in (2, 6, 0):
        try:
            with (urlopen or urllib.request.urlopen)(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25) as r:
                return r.status, r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code = e.code
            if code != 429 and code < 500:
                return code, url, ""
        except (OSError, ValueError):
            code = 0
        time.sleep(wait)
    return code, url, ""


def staging_hosts(base: str) -> set[str]:
    """The hosts of the staging environment in environments.json that owns `base`; empty for any other address."""
    envs = json.loads(ENVIRONMENTS.read_text(encoding="utf-8"))["envs"].values()

    def hosts(env):
        urls = [u for v in env.values() if isinstance(v, dict) for u in v.values() if isinstance(u, str)]
        return {urlsplit(u).hostname for u in urls if u.startswith("https://")}
    public = set().union(*(hosts(e) for e in envs if e.get("kind") != "staging"), (urlsplit(u).hostname for u in HOSTS.values()))
    for env in envs:
        mine = hosts(env) - public
        if env.get("kind") == "staging" and is_https_on(base, mine):
            return mine
    return set()


def is_https_on(url: str, hosts: set[str]) -> bool:
    try:
        u = urlsplit(url)
        return u.scheme == "https" and u.hostname in hosts and u.port in (None, 443)
    except ValueError:  # not an address (e.g. a port that is no number)
        return False


def access_get(hosts: set[str], token: dict[str, str]):
    """http_get() that adds the Access headers to a request for one of `hosts`, and to no other.

    The headers are "unredirected": urllib drops them when it follows a redirect, and they are decided anew for the
    address it leads to, so a redirect to a public board or a sign-in page never carries the token.
    """
    def sign(req):
        if is_https_on(req.full_url, hosts):
            for name, value in token.items():
                req.add_unredirected_header(name, value)
        return req

    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            new = super().redirect_request(*a, **kw)
            return new and sign(new)

    opener = urllib.request.build_opener(Redirect)
    return lambda url: http_get(url, lambda req, timeout: opener.open(sign(req), timeout=timeout))


def text_of(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def listed(page: str) -> int | None:
    """The number of roles a board or market page says it lists."""
    m = re.search(r"([\d,]+)\s+(?:live\s+)?roles?\b", text_of(page.split("<main", 1)[-1]))
    return int(m[1].replace(",", "")) if m else None


def sector_links(page: str) -> list[tuple[str, int]]:
    """(sector, number shown) of every tile or row that opens one sector's board."""
    out = []
    for m in re.finditer(r'<a\b[^>]*href="([^"]*[?&](?:amp;)?sector=[^"]*)"[^>]*>(.*?)</a>', page, re.S):
        sector = parse_qs(urlsplit(html.unescape(m[1])).query).get("sector", [""])[0]
        n = re.search(r"(\d+)\s*(?:roles?\b|$)", text_of(re.sub(r'<b class="num">(\d+)</b>.*', r" \1", m[2], flags=re.S)))
        if sector and n:
            out.append((sector, int(n[1])))
    return out


def pay_rows(page: str) -> list[tuple[str, int]]:
    """(sector, live roles) of the salary guide's "By sector" table."""
    m = re.search(r'<tbody data-live-rows="sector_pay">(.*?)</tbody>', page, re.S)
    rows = re.findall(r'<th scope="row">(.*?)</th><td class="num">(\d+)</td>', m[1], re.S) if m else []
    return [(html.unescape(name), int(n)) for name, n in rows]


def region_counts(page: str) -> dict[str, dict[str, int]]:
    """The home map's figures by place: the list beside it, its numerals and the note on roles it cannot place."""
    part = page.split("data-live-map", 1)
    svg = re.findall(r'<g class="gmap__r[^>]*data-region="([^"]*)"[^>]*>.*?<text[^>]*>(\d+)</text>', part[-1], re.S) if len(part) > 1 else []
    listed_ = re.search(r'data-live-rows="regions">(.*?)</div>', page, re.S)
    rows = re.findall(r'<span>([^<]*)</span><b class="num">(\d+)</b>', listed_[1]) if listed_ else []
    note = re.search(r'data-live-rows="off_map">(.*?)</span>', page, re.S)
    off = re.findall(r'>([^<]*) \((\d+)\)</a>', note[1]) if note else []
    return {k: {html.unescape(a): int(b) for a, b in v} for k, v in (("map", svg), ("map list", rows), ("map note", off))}


def guide_counts(page: str) -> dict[str, int]:
    return {s: int(n) for s, n in re.findall(r'data-live-landing="([^"]+)"[^>]*>\D*(\d+) live', page)}


def measure(site: str, base: str, get=http_get, domains=DOMAINS) -> list[tuple[str, bool, str, str]]:
    """[(check, ok, detail, url)] for one site. Raises RuntimeError when /api/stats cannot be read."""
    api = f"{base}/api/stats?site={site}"
    status, _, body = get(api)
    try:
        stats = json.loads(body) if status == 200 else None
        want = {s["name"]: int(s["n"]) for s in stats["sectors"]}
        total = int(stats["live_jobs"])
    except (ValueError, TypeError, KeyError) as e:
        raise RuntimeError(f"/api/stats answered HTTP {status}, not usable ({type(e).__name__})") from e
    landings = {x["slug"]: int(x["n"]) for x in stats.get("landings") or []}
    board = f"{base}/{site}/jobs/"
    urls = {("board", "all jobs"): (board, total)}
    for name, n in want.items():
        urls[("board", name)] = (f"{board}?sector={quote(name)}", n)
    for short, name in SHORT_NAMES.items():
        urls[("link", short)] = (f"{board}?sector={quote(short)}", want.get(name, 0))
    for slug, n in landings.items():
        if n:  # the site takes a market page down (404) while no job fits it
            urls[("market page", slug)] = (f"{base}/{site}/{slug}/", n)
    if site == "uk":
        for d in domains:
            urls[("domain", d)] = (f"https://{d}/", None)
    pages = {"home": f"{base}/{site}/", "sectors": f"{base}/{site}/sectors/", "guides": f"{base}/{site}/guides/",
             "salary guide": f"{base}/{site}/guides/salary-guide/"}
    with ThreadPoolExecutor(4) as ex:  # gentle on the live site
        lists = dict(zip(urls, ex.map(lambda v: get(v[0]), urls.values())))
        static = dict(zip(pages, ex.map(get, pages.values())))
    out = [("the site has live jobs", total > 0, f"{total} live", api)]

    def add(check, shown, expected, url, code=200):
        ok = code == 200 and shown is not None and shown == expected
        out.append((check, ok, f"shows {shown}, live {expected}" + ("" if code == 200 else f", HTTP {code}"), url))

    for (kind, name), (url, n) in urls.items():
        code, final, page = lists[(kind, name)]
        if kind == "domain":
            sector = parse_qs(urlsplit(final).query).get("sector", [""])[0]
            n = want.get(sector)
            if not n:  # a sector that is really empty is not a fault; a name the board does not know is
                out.append((f"{name} opens a known sector", n == 0, f"sector {sector[:60]!r}, live {n}", url))
                continue
        add(f"{kind}: {name}", listed(page), n, url, code)
    for key, read in (("home", sector_links), ("sectors", sector_links), ("salary guide", pay_rows)):
        code, _, page = static[key]
        rows = read(page)
        out.append((f"{key}: sector counts found", code == 200 and bool(rows), f"{len(rows)} counts, HTTP {code}", pages[key]))
        for name, shown in rows:
            add(f"{key}: {name}", shown, want.get(name), pages[key], code)
    if site == "uk":  # the map is on the UK home only
        by_place = region_counts(static["home"][2])
        regions = stats.get("regions") or []
        on_map = {r["name"]: int(r["n"]) for r in regions if r.get("on_map")}
        off_map = {r["name"]: int(r["n"]) for r in regions if not r.get("on_map") and r["n"]}
        for part, expected in (("map", on_map), ("map list", on_map), ("map note", off_map)):
            shown = by_place[part]
            diff = [f"{k[:40]} shows {shown.get(k)}, live {expected.get(k)}" for k in {**expected, **shown} if shown.get(k) != expected.get(k)]
            out.append((f"home: {part}", bool(on_map) and not diff, "; ".join(diff[:4]) or f"{len(shown)} places", pages["home"]))
    shown_guides = guide_counts(static["guides"][2])
    out.append(("guides: every market page has its count", set(shown_guides) == set(landings) and bool(landings),
                f"{len(shown_guides)} shown, {len(landings)} known", pages["guides"]))
    for slug, n in shown_guides.items():
        add(f"guides: {slug}", n, landings.get(slug), pages["guides"], static["guides"][0])
    return out


def check(site: str, base: str | None = None, get=http_get, settle: float = SETTLE, sleep=time.sleep,
          domains=DOMAINS) -> list[tuple[str, bool, str, str]]:
    """measure(), repeated once after the cache time when something differs or the live counts could not be read."""
    base = (base or HOSTS[site]).rstrip("/")
    try:
        rows = measure(site, base, get, domains)
        if not settle or all(r[1] for r in rows):
            return rows
    except RuntimeError:
        if not settle:
            raise
    sleep(settle)
    return measure(site, base, get, domains)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--site", choices=("ie", "uk", "both"), default="both")
    ap.add_argument("--base", help="another origin to read, one site only (e.g. a staging board)")
    ap.add_argument("--settle", type=float, default=SETTLE)
    ap.add_argument("--access-from-env", action="store_true",
                    help="send the Cloudflare Access service token of the environment; only with a staging --base")
    a = ap.parse_args(argv)
    if a.base and a.site == "both":
        ap.error("--base needs --site ie or --site uk")
    extra = {}
    if a.access_from_env:
        hosts = staging_hosts(a.base or "")
        if not hosts:
            ap.error("--access-from-env needs --base https://<a staging host listed in deploy/environments.json>")
        missing = [k for k in ACCESS if not os.environ.get(k, "").strip()]
        if missing:
            ap.error(f"--access-from-env: not set in the environment: {', '.join(missing)}")
        extra["get"] = access_get(hosts, {header: os.environ[k].strip() for k, header in ACCESS.items()})
    rc = 0
    for site in ("ie", "uk") if a.site == "both" else (a.site,):
        try:
            rows = check(site, a.base, settle=a.settle, domains=() if a.base else DOMAINS, **extra)
        except RuntimeError as e:
            print(f"BLOCKED {site}: {e}")
            rc = 2
            continue
        bad = [r for r in rows if not r[1]]
        for name, _, detail, url in bad:
            print(f"FAIL {site} | {name} | {detail} | {url}")
        print(f"{'FAIL' if bad else 'PASS'} {site}: {len(rows) - len(bad)} of {len(rows)} counts equal the live jobs")
        rc = rc or (1 if bad else 0)
    return rc


if __name__ == "__main__":
    sys.exit(main())
