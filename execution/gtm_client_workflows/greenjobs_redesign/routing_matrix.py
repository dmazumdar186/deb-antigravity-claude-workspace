"""GreenJobs routing matrix: read-only HTTP probes of both board hosts (P0 14 Dec 2026, sign-in 405).

description: Read-only routing matrix (own/other edition x method, switch links, form actions, apex) for both board hosts.
inputs: --env live|staging-gj, --live | --fixtures PATH, --record PATH, --out PATH, --cases IDS, --gap SECONDS;
        deploy/environments.json (hosts); tests/greenjobs_matrix/routing_cases.json (cases). No secrets used.
outputs: result JSON (default .tmp/greenjobs_routing/), optional fixture recording, one summary line on stdout;
         exit 0 pass / 1 any FAIL or ERROR, or 0 probes passed (empty selection, all SKIP). Plan mode sends nothing.

What it proves, per site (ie, uk) and method (GET, HEAD, POST, OPTIONS):
  1. Own-edition pages (/{seg}/account/, register, no-slash, a deep link, the root) answer 200 with this
     edition's markers (html lang + body data-edition), never 404/405/5xx where a page is expected.
  2. The other edition's paths on this host (www.greenjobs.ie/uk/..., www.greenjobs.co.uk/ie/...) answer 301
     (GET/HEAD) to the same path on that edition's own host, or 303 (any other method) to its account page / root.
  3. The sign-in page's country-switch links sit on the right host, and its post forms reach a Worker endpoint
     that does not answer 405.
  4. Apex -> www (production only; staging has one host per site).

Cases: tests/greenjobs_matrix/routing_cases.json (sibling of the 97-case cases.json).

Safety: POST probes send an EMPTY body, no Origin, no Referer, no cookies and no credentials, so the account
Worker refuses them at its same-origin check (403) before reading anything: no sign-in mail, no account. Budget:
>= 1 s between requests (matrix_run.Pacer), hard cap 149 requests per run, 20 s timeout, one retry on a network
error or 5xx. A form action whose host is not one of this env's board hosts is never sent (FAIL "form action
points off-board"). Default is a dry plan (no network); --live sends requests; --fixtures replays a recording offline.

Usage:
  python3 routing_matrix.py                         # plan only, no network
  python3 routing_matrix.py --live --env live       # production
  python3 routing_matrix.py --live --env staging-gj # staging (release target)
  python3 routing_matrix.py --fixtures rec.json     # offline replay of a --record file
Exit: 0 all pass (>= 1 PASS), 1 any FAIL/ERROR or 0 probes passed, 2 bad usage.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import matrix_run as mr

CASES_PATH = mr.ROOT / "tests" / "greenjobs_matrix" / "routing_cases.json"
OUT_DIR = mr.ROOT / ".tmp" / "greenjobs_routing"
MAX_REQUESTS = 149  # brief: total < 150 per run
TIMEOUT = 20.0
METHODS = ("GET", "HEAD", "POST", "OPTIONS")
KEEP_HEADERS = (
    "location",
    "content-type",
    "x-gj-render",
    "access-control-allow-origin",
)
LANG = {"ie": "en-IE", "uk": "en-GB"}
REDIRECTS = {301, 302, 303, 307, 308}
ENVS = ("live", "staging-gj")


class CapReached(Exception):
    pass


@dataclass
class Resp:
    status: int | None = None
    headers: dict = field(default_factory=dict)
    body: str = ""
    error: str | None = None

    def to_json(self) -> dict:
        return {
            "status": self.status,
            "headers": self.headers,
            "body": self.body,
            "error": self.error,
        }

    @classmethod
    def from_json(cls, d: dict) -> Resp:
        return cls(
            d.get("status"),
            dict(d.get("headers") or {}),
            d.get("body") or "",
            d.get("error"),
        )


# --------------------------------------------------------------------------- HTML (only the tags we assert on)


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.html: dict | None = None
        self.body: dict | None = None
        self.forms: list[dict] = []
        self.switch: list[dict] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "html" and self.html is None:
            self.html = a
        elif tag == "body" and self.body is None:
            self.body = a
        elif tag == "form":
            self.forms.append(a)
        elif tag == "a" and "data-edswitch" in a:
            self.switch.append(a)


def parse(text: str) -> _Tags:
    p = _Tags()
    p.feed(
        text or ""
    )  # HTMLParser is lenient: it never raises on malformed markup, it skips it
    p.close()
    return p


def reduce_html(text: str) -> str:
    """Keep only html lang, body edition/page, form method/action and switch links: small, no personal data."""
    t = parse(text)

    def tag(name, a, keys, close=""):
        kv = "".join(
            f' {k}="{html.escape(a[k], quote=True)}"' for k in keys if a and k in a
        )
        return f"<{name}{kv}>{close}"

    parts = [
        tag("html", t.html or {}, ("lang",)),
        tag("body", t.body or {}, ("data-edition", "data-page")),
    ]
    parts += [tag("form", f, ("method", "action"), "</form>") for f in t.forms]
    parts += [
        tag("a", s, ("data-edswitch", "hreflang", "href"), "</a>") for s in t.switch
    ]
    return "\n".join(parts)


# --------------------------------------------------------------------------- transports


def request_spec(method: str) -> tuple[dict, bytes]:
    """Headers and body for every probe. No Origin/Referer/Cookie/Authorization, empty body: never a real submit."""
    if method not in METHODS:
        raise ValueError(f"refused: {method} is not a probe method")
    h = {"User-Agent": mr.UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    if method == "POST":
        h["Content-Type"] = "application/x-www-form-urlencoded"
    return h, b""


class LiveTransport:
    def __init__(self):
        import requests  # lazy: plan mode and unit tests need no network stack

        self.s = requests.Session()

    def send(self, method: str, url: str) -> Resp:
        headers, body = request_spec(method)
        self.s.cookies.clear()
        r = self.s.request(
            method,
            url,
            headers=headers,
            data=body,
            allow_redirects=False,
            timeout=TIMEOUT,
        )
        self.s.cookies.clear()
        hd = {k: r.headers[k] for k in KEEP_HEADERS if k in r.headers}
        ct = hd.get("content-type", "")
        text = "" if method == "HEAD" else r.text
        if "html" in ct:
            text = reduce_html(text)
        elif "json" in ct:
            text = mr.short(text, 200)
        else:
            text = ""
        return Resp(r.status_code, hd, text)


class FixtureTransport:
    """Replays a --record file: {"responses": {"METHOD url": Resp-json}}. No network."""

    def __init__(self, path_or_dict):
        d = (
            path_or_dict
            if isinstance(path_or_dict, dict)
            else json.loads(Path(path_or_dict).read_text("utf-8"))
        )
        self.responses = d.get("responses", d)

    def send(self, method: str, url: str) -> Resp:
        r = self.responses.get(f"{method} {url}")
        if r is None:
            raise LookupError(f"no fixture for {method} {url}")
        return Resp.from_json(r)


class Client:
    """Cap, pacing, one retry, GET cache, optional recording. Every probe request goes through here."""

    def __init__(
        self, transport, cap: int = MAX_REQUESTS, pacer=None, record: dict | None = None
    ):
        self.t, self.cap, self.pacer, self.record = transport, cap, pacer, record
        self.count = 0
        self.cache: dict = {}

    def _send(self, method: str, url: str) -> Resp:
        if self.count >= self.cap:
            raise CapReached(f"request cap {self.cap} reached")
        if self.pacer:
            self.pacer.wait()
        self.count += 1
        try:
            return self.t.send(method, url)
        except (
            OSError,
            LookupError,
        ) as e:  # network error / timeout (requests errors are OSError) / no fixture
            return Resp(error=mr.short(e, 160))

    def fetch(self, method: str, url: str) -> Resp:
        if method == "GET" and url in self.cache:
            return self.cache[url]
        r = self._send(method, url)
        if r.error or (r.status or 0) >= 500:
            r = self._send(method, url)
        if method == "GET":
            self.cache[url] = r
        if self.record is not None:
            self.record[f"{method} {url}"] = r.to_json()
        return r


# --------------------------------------------------------------------------- probes


@dataclass
class Probe:
    id: str
    case: dict
    site: str
    method: str
    kind: str
    url: str
    seg: str
    base: str
    own_www: str
    seg_www: str
    skip: str | None = None


def other(site: str) -> str:
    return "uk" if site == "ie" else "ie"


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    return json.loads(Path(path).read_text("utf-8"))["cases"]


def expand(cases: list[dict], cfgs: dict) -> list[Probe]:
    out = []
    for c in cases:
        for site in c["sites"]:
            cfg = cfgs[site]
            seg = site if c["edition"] == "own" else other(site)
            base = cfg.apex if c["host"] == "apex" else cfg.www
            for method, kind in c["expect"].items():
                pid = f"{c['id']}/{site}/{method}"
                url = (base or "") + c["path"].format(seg=seg)
                skip = None if base else "no apex host in this environment"
                out.append(
                    Probe(
                        pid,
                        c,
                        site,
                        method,
                        kind,
                        url,
                        seg,
                        base or "",
                        cfg.www,
                        cfgs[seg].www,
                        skip,
                    )
                )
    return out


def host(u: str) -> str:
    return (urlsplit(u).hostname or "").lower()


def norm(u: str) -> tuple:
    p = urlsplit(u)
    return (p.scheme.lower(), (p.hostname or "").lower(), p.path or "/", p.query)


def loc_of(r: Resp, req_url: str) -> str | None:
    loc = r.headers.get("location")
    return urljoin(req_url, loc) if loc else None


def responder(r: Resp) -> str:
    if r.headers.get("x-gj-render"):
        return "worker-render"
    if r.headers.get("access-control-allow-origin") == "*":
        return "pages"
    if "json" in r.headers.get("content-type", ""):
        return "worker-json"
    return "-"


class Run:
    def __init__(self, client: Client, cfgs: dict):
        self.c, self.cfgs = client, cfgs
        self.all_hosts = set().union(*(c.hosts for c in cfgs.values()))

    def hit(self, ev: list, method: str, url: str) -> Resp:
        r = self.c.fetch(method, url)
        ev.append(
            {
                "method": method,
                "url": mr.clean_url(url),
                "status": r.status,
                "location": mr.clean_url(r.headers.get("location")),
                "responder": responder(r),
                **({"error": r.error} if r.error else {}),
            }
        )
        return r

    def follow(
        self, ev: list, url: str, allowed: set, hops: int = 5
    ) -> tuple[Resp, str]:
        cur = url
        for _ in range(hops):
            r = self.hit(ev, "GET", cur)
            nxt = loc_of(r, cur) if r.status in REDIRECTS else None
            if not nxt or host(nxt) not in allowed:
                return r, cur
            cur = nxt
        return r, cur

    @staticmethod
    def markers(r: Resp, seg: str) -> str | None:
        t = parse(r.body)
        lang = (t.html or {}).get("lang")
        ed = (t.body or {}).get("data-edition")
        if lang is None and ed is None:
            return "no edition marker (html lang / body data-edition)"
        if ed is not None and ed != seg:
            return f"body data-edition={ed!r}, expected {seg!r}"
        if lang is not None and lang.lower() != LANG[seg].lower():
            return f"html lang={lang!r}, expected {LANG[seg]!r}"
        return None

    def first_ok(self, p: Probe, r: Resp) -> str | None:
        f = p.case.get("first")
        if not f:
            return None if r.status == 200 else f"status {r.status}, expected 200"
        want = p.base + f["path"].format(seg=p.seg)
        got = loc_of(r, p.url)
        if r.status != f["status"] or not got or norm(got) != norm(want):
            return f"status {r.status} -> {mr.clean_url(got)}, expected {f['status']} -> {want}"
        return None

    # ---- checks: each returns a failure reason or None (PASS)

    def k_page(self, p: Probe, ev: list) -> str | None:
        if p.case.get("first"):
            bad = self.first_ok(p, self.hit(ev, "GET", p.url))
            if bad:
                return bad
        r, final = self.follow(ev, p.url, {host(p.base)})
        if r.status != 200:
            return f"final status {r.status} at {mr.clean_url(final)}, expected 200"
        return self.markers(r, p.seg)

    def k_ok(self, p: Probe, ev: list) -> str | None:
        return self.first_ok(p, self.hit(ev, p.method, p.url))

    @staticmethod
    def _endpoint(r: Resp) -> str | None:
        if r.status is None:
            return f"no response ({r.error})"
        if r.status in (404, 405) or r.status >= 500:
            return f"status {r.status} ({responder(r)}): form endpoint missing or refusing the method"
        return None

    def k_endpoint(self, p: Probe, ev: list) -> str | None:
        return self._endpoint(self.hit(ev, p.method, p.url))

    def k_method_guard(self, p: Probe, ev: list) -> str | None:
        r = self.hit(ev, p.method, p.url)
        if r.status is None or r.status == 404 or r.status >= 500:
            return f"status {r.status}"
        if r.status == 405 and "method_not_allowed" not in r.body:
            return f"405 not from the account Worker ({responder(r)}): the path is not routed to it"
        return None

    def k_tolerant(self, p: Probe, ev: list) -> str | None:
        """A write method on a GET-only page (no form posts there): any refusal (404 or 405) is fine, 5xx is not.
        The Worker answers its JSON 404 here on both production and staging (seen 14 Dec 2026)."""
        r = self.hit(ev, p.method, p.url)
        if r.status is None or r.status >= 500:
            return f"status {r.status}"
        return None

    def _redirect(self, p: Probe, ev: list, status: int, want: str) -> str | None:
        r = self.hit(ev, p.method, p.url)
        got = loc_of(r, p.url)
        if r.status != status or not got or norm(got) != norm(want):
            return (
                f"status {r.status} -> {mr.clean_url(got)}, expected {status} -> {want}"
            )
        return None

    def k_moved(self, p: Probe, ev: list) -> str | None:
        sp = urlsplit(p.url)
        return self._redirect(
            p, ev, 301, p.seg_www + sp.path + (f"?{sp.query}" if sp.query else "")
        )

    def k_see_other(self, p: Probe, ev: list) -> str | None:
        return self._redirect(
            p, ev, 303, p.seg_www + p.case["see_other"].format(seg=p.seg)
        )

    def k_apex_moved(self, p: Probe, ev: list) -> str | None:
        return self._redirect(p, ev, 301, p.own_www + urlsplit(p.url).path)

    def k_apex_permanent(self, p: Probe, ev: list) -> str | None:
        return self._redirect(p, ev, 308, p.own_www + urlsplit(p.url).path)

    def k_lands_other(self, p: Probe, ev: list) -> str | None:
        r, final = self.follow(ev, p.url, self.all_hosts)
        if host(final) != host(p.seg_www) or r.status != 200:
            return f"ends {r.status} at {mr.clean_url(final)}, expected 200 on {host(p.seg_www)}"
        return None

    def k_switch_links(self, p: Probe, ev: list) -> str | None:
        r = self.hit(ev, "GET", p.url)
        if r.status != 200:
            return f"sign-in page status {r.status}"
        links: dict[str, list[str]] = {}
        for a in parse(
            r.body
        ).switch:  # header, footer and menu each carry a pair: check every one
            u = urljoin(p.url, a.get("href", ""))
            if u not in links.setdefault(a.get("data-edswitch", ""), []):
                links[a.get("data-edswitch", "")].append(u)
        o = other(p.seg)
        bad = []
        for own in links.get(p.seg, []):
            if host(own) != host(p.own_www):
                bad.append(f"{p.seg} link {mr.clean_url(own)} leaves this host")
        targets = links.get(o, [])
        if not targets:
            return "; ".join(bad + [f"no data-edswitch={o!r} link"])
        want_host = host(self.cfgs[o].www)
        for tgt in targets[
            :3
        ]:  # distinct targets only; bounded so a noisy page cannot eat the budget
            if host(tgt) != want_host or not urlsplit(tgt).path.startswith(f"/{o}/"):
                bad.append(f"{o} link {mr.clean_url(tgt)} is not on {want_host}/{o}/")
            r2, final = self.follow(ev, tgt, self.all_hosts)
            if r2.status != 200:
                bad.append(f"{o} link ends {r2.status} at {mr.clean_url(final)}")
            elif host(final) != want_host:
                bad.append(f"{o} link ends on {host(final)}, expected {want_host}")
            else:
                m = self.markers(r2, o)
                if m:
                    bad.append(f"{o} link page: {m}")
        return "; ".join(bad) or None

    def k_form_actions(self, p: Probe, ev: list) -> str | None:
        r = self.hit(ev, "GET", p.url)
        if p.case["edition"] == "other" and r.status in REDIRECTS:
            return None  # nothing served here, nothing to post (RT-06 asserts the redirect itself)
        if r.status != 200:
            return f"page status {r.status}"
        forms = [
            f for f in parse(r.body).forms if f.get("method", "").lower() == "post"
        ]
        if not forms:
            return (
                None
                if p.case["edition"] == "other"
                else "no method=post form on the sign-in page"
            )
        want_host = host(self.cfgs[p.seg].www)
        bad = []
        for f in forms:
            act = urljoin(p.url, f.get("action", ""))
            if host(act) not in self.all_hosts:
                # never POST to a host the parsed page names unless it is one of this env's board hosts
                bad.append(f"form action points off-board: {host(act) or '(no host)'}")
                continue
            if host(act) != want_host or not urlsplit(act).path.startswith(
                f"/{p.seg}/account/"
            ):
                bad.append(
                    f"action {f.get('action')!r} -> {mr.clean_url(act)} is not {want_host}/{p.seg}/account/..."
                )
            e = self._endpoint(self.hit(ev, "POST", act))
            if e:
                bad.append(f"POST {mr.clean_url(act)}: {e}")
        return "; ".join(bad) or None

    def run(self, p: Probe) -> dict:
        ev: list = []
        row = {
            "id": p.id,
            "case_id": p.case["id"],
            "priority": p.case["priority"],
            "site": p.site,
            "method": p.method,
            "kind": p.kind,
            "url": mr.clean_url(p.url) if p.url else None,
            "expected": p.case["expected"],
        }
        if p.skip:
            return {**row, "status": "SKIP", "reason": p.skip, "hops": ev}
        try:
            bad = CHECKS[p.kind](self, p, ev)
            err = next(
                (h["error"] for h in ev if h.get("error") and h["status"] is None), None
            )
            if bad and err:
                return {
                    **row,
                    "status": "ERROR",
                    "reason": f"{bad} [{err}]",
                    "hops": ev,
                }
            return {
                **row,
                "status": "FAIL" if bad else "PASS",
                "reason": bad or "ok",
                "hops": ev,
            }
        except CapReached as e:
            return {**row, "status": "ERROR", "reason": str(e), "hops": ev}


CHECKS = {
    "page": Run.k_page,
    "ok": Run.k_ok,
    "endpoint": Run.k_endpoint,
    "method_guard": Run.k_method_guard,
    "tolerant": Run.k_tolerant,
    "moved": Run.k_moved,
    "see_other": Run.k_see_other,
    "lands_other": Run.k_lands_other,
    "switch_links": Run.k_switch_links,
    "form_actions": Run.k_form_actions,
    "apex_moved": Run.k_apex_moved,
    "apex_permanent": Run.k_apex_permanent,
}


def env_cfgs(env: str) -> dict:
    envs = json.loads(Path(mr.ENVS_PATH).read_text("utf-8"))
    return mr.site_cfgs(env, envs, ["ie", "uk"])


def execute(
    env: str,
    transport,
    cases: list[dict] | None = None,
    cap: int = MAX_REQUESTS,
    pacer=None,
    record: dict | None = None,
    cfgs: dict | None = None,
) -> dict:
    cfgs = cfgs or env_cfgs(env)
    client = Client(transport, cap=cap, pacer=pacer, record=record)
    run = Run(client, cfgs)
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    rows = [
        run.run(p) for p in expand(cases if cases is not None else load_cases(), cfgs)
    ]
    counts = {
        s: sum(r["status"] == s for r in rows)
        for s in ("PASS", "FAIL", "ERROR", "SKIP")
    }
    failing = [r["id"] for r in rows if r["status"] in ("FAIL", "ERROR")]
    verdict, reason = run_verdict(counts, failing)
    return {
        "env": env,
        "verdict": verdict,
        "verdict_reason": reason,
        "started_at": started,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "hosts": {s: {"www": c.www, "apex": c.apex} for s, c in cfgs.items()},
        "requests": client.count,
        "cap": cap,
        "counts": counts,
        "failing": failing,
        "probes": rows,
    }


def run_verdict(counts: dict, failing: list) -> tuple[str, str | None]:
    """FAIL if any probe failed or errored; ERROR if nothing passed (empty selection or all SKIP: no false
    green); PASS otherwise."""
    if failing:
        return "FAIL", None
    if counts["PASS"] == 0:
        return "ERROR", f"0 probes passed: {counts['SKIP']} skipped"
    return "PASS", None


def summary_line(res: dict, out: str | None = None) -> str:
    c = res["counts"]
    verdict, reason = run_verdict(c, res["failing"])
    s = (
        f"routing_matrix {verdict} env={res['env']} probes={len(res['probes'])} pass={c['PASS']} "
        f"fail={c['FAIL']} error={c['ERROR']} skip={c['SKIP']} requests={res['requests']}/{res['cap']}"
    )
    if res["failing"]:
        s += " failing=" + ",".join(res["failing"])
    if reason:
        s += f" reason={reason!r}"
    return s + (f" -> {out}" if out else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", choices=ENVS, default="live")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--live",
        action="store_true",
        help="send the probes (read-only, empty-body POSTs)",
    )
    mode.add_argument("--fixtures", help="replay a --record JSON offline")
    ap.add_argument(
        "--record",
        help="with --live: save every response (reduced HTML, no cookies) as a fixture",
    )
    ap.add_argument(
        "--out",
        help="result JSON path (default .tmp/greenjobs_routing/routing_<env>_<utc>.json)",
    )
    ap.add_argument("--cases", help="comma-separated case ids (default: all)")
    ap.add_argument(
        "--gap",
        type=float,
        default=mr.MIN_GAP,
        help="seconds between requests (min 1.0)",
    )
    a = ap.parse_args(argv)

    cases = load_cases()
    if a.cases:
        want = {x.strip() for x in a.cases.split(",") if x.strip()}
        cases = [c for c in cases if c["id"] in want]
        if not cases:
            ap.error(f"no case matches {a.cases}")
    if a.record and not a.live:
        ap.error("--record needs --live")

    if not a.live and not a.fixtures:
        probes = expand(cases, env_cfgs(a.env))
        for p in probes:
            print(f"{p.id:<22} {p.kind:<14} {'SKIP ' + p.skip if p.skip else p.url}")
        live = [p for p in probes if not p.skip]
        print(
            f"plan: {len(probes)} probes, {len(live)} to run (>= {len(live)} requests, cap {MAX_REQUESTS}); "
            f"no network sent. Add --live to run."
        )
        return 0

    record: dict | None = {} if a.record else None
    if a.live:
        res = execute(
            a.env, LiveTransport(), cases, pacer=mr.Pacer(a.gap), record=record
        )
    else:
        res = execute(a.env, FixtureTransport(a.fixtures), cases)
    res["mode"] = "live" if a.live else "fixtures"

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(a.out) if a.out else OUT_DIR / f"routing_{a.env}_{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2) + "\n", "utf-8")
    if record is not None:
        rp = Path(a.record)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(
            json.dumps(
                {"env": a.env, "recorded_at": res["started_at"], "responses": record},
                indent=1,
            )
            + "\n",
            "utf-8",
        )
    print(summary_line(res, str(out)))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
