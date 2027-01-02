"""GreenJobs post-deploy smoke tests against a deployed environment (staging full, production read-only).

description: Black-box checks of a deployed GreenJobs environment over HTTPS. Read checks (both envs):
    health, job list (Worker API + board page), security headers, KPI dashboard, /api/stats parity
    with the paginated job list and every data-stat figure on the home page, dashboard and jobs page (none = fail),
    no rendered page links into the retired platform (.asp / Strategies hosts), and on staging the job-alert
    sign-up answers 2xx on both boards (DRY_RUN: no mail),
    a Worker-rendered job page per site, 20 sampled legacy redirects -> 301 -> 200,
    build-export auth, and REAL-BROWSER checks (browser_smoke.mjs, Playwright Chromium): on staging the on-page
    apply form of one email-apply job per board is filled and submitted and must show the success message from the
    edition's API base; on every env a link-apply button must point at the employer's URL and the boards must not
    overflow at 360-430 px (a browser that cannot start fails the gate). Console-list load (staging `full`, 6 Dec P0
    class): GET /api/admin/jobs with the console's exact query on IE and UK at the same moment, x rounds (default 5)
    concurrently, with the service token; every answer must be 200 and the whole burst must finish inside the budget
    (environments.json smoke.admin_list_concurrency); in full_no_access it is SKIPPED (no token). Erase-route guard (every
    mode): an anonymous preview POST to /api/admin/candidates/erase naming nobody must be refused (401/403/Access login;
    404 = absent), and in `full` the service token must get 403 (staff only); nothing it sends can reach apply. Write checks (staging `full` mode only): create an email-mode and a link-mode job
    through the admin API with the staging Access service token, poll until public (<= 15 min), apply
    in both modes (DRY_RUN, synthetic applicant, no CV), close both, expect the closed status (410).
    Production `read_only` mode writes nothing unless --canary: one hidden draft job, closed at once,
    asserted never public. Staging `full_no_access` mode (a staging target whose account has no Cloudflare Access
    yet, environments.json access = none): every check of `full` except the admin write flow, which is recorded as
    SKIPPED-no-access, plus admin fail-closed probes (anonymous / forged-JWT / service-token admin requests must
    answer 401, 403 or 503 on every Worker host; any other answer fails). promote accepts such a record only with
    --accept-no-access-staging.
inputs: --env <environments.json env>; --mode full|full_no_access|read_only (default from environments.json); --sha (seeds
    idempotency keys and the redirect sample); --canary; --out PATH; env GREENJOBS_SMOKE_ACCESS_CLIENT_ID /
    GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET (Cloudflare Access service token; staging write checks, prod
    canary) and GREENJOBS_SMOKE_BUILD_TOKEN (export check). Values are never printed.
outputs: JSON {env, mode, sha, status, checks:[{name,status,detail}]} to --out and a table to stdout.
    Exit 0 all pass (skips allowed only where listed in ENVIRONMENTS.md), 1 any fail, 2 usage.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import base64
import datetime
import html as html_lib
import http.client
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
# Tooling/payload separation (15 Dec): oracles that come from the release payload (redirect rules, build_site) are read
# from the checkout of the deployed sha when the workflow sets GREENJOBS_PAYLOAD_DIR; this file itself is main's copy.
PAYLOAD = Path(os.environ["GREENJOBS_PAYLOAD_DIR"]).resolve() if os.environ.get("GREENJOBS_PAYLOAD_DIR") else ROOT
# pages whose data-stat figures are compared with /api/stats (home, KPI dashboard, jobs page: intro + quick match)
STAT_PAGES = ("board_home", "board_dashboard", "board_list")
# pages scanned for links into the retired platform (eye review M3), per board, plus a sample of job pages
LINK_PAGES = ("/{ed}/", "/{ed}/jobs/", "/{ed}/employers/", "/{ed}/dashboard/", "/{ed}/insights/", "/{ed}/sectors/")
LINK_JOB_SAMPLE = 5
URL_RE = re.compile(r"""(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}[^\s"'<>)\]]*""")
ALERT_SMOKE_EMAIL = "smoke-alerts@example.com"
# accounts (migration 0006): the synthetic account release.py seed_accounts() imports from
# tests/greenjobs_redesign/fixtures/strategies/accounts_smoke/ (REAL header row, fake person on example.com)
ACCOUNT_SMOKE_EMAIL = "smoke-account@example.com"
ACCOUNT_SMOKE_LINK = "/api/admin/accounts/smoke-link"
# staff-only sign-ups CSV (member data): every smoke credential must be refused, never served
SIGNUPS_EXPORT = "/api/admin/signups.csv"
# staff-only candidate erasure (release 4b26384, platform_worker src/accounts/erase.js): negative probes only. The body
# names nobody (an .invalid address), is a preview and never carries a confirm_token, so the HMAC gate stops it even if
# every auth layer failed open. The anonymous probe also sends no Origin / Idempotency-Key. Never point it at a person.
ERASE_PATH = "/api/admin/candidates/erase"
# 3 Dec client answers (migration 0023): up to 5 sectors, a job reference, click totals and the staff company report
SMOKE_EMPLOYER = "GreenJobs Staging Smoke"  # lower case = report.js SMOKE_COMPANY, the one report a service token may read
SMOKE_SECTORS = ["Environmental science & consulting", "Wind energy", "Solar energy", "Water & flood", "Climate & carbon"]
ONE_SECTOR_TOO_MANY = "Policy, planning & advisory"
COUNT_PATH = "/api/count"
REPORT_API = "/api/admin/report"
COUNT_READS = 6  # the Worker writes a click after its answer: read the report up to 6 times, 2 s apart
# the counter ignores anything that does not call itself a browser
COUNT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
ERASE_PROBE_BODY = {"email": "smoke-nobody@invalid.example", "mode": "preview"}
ERASE_ANON_REFUSED = (401, 403)
ERASE_STAFF_ERROR = "forbidden"  # platform_worker util.js err(code, status) -> {"error": code}; the staff gate's code

# environments.json access kinds without a service token (release.py NO_ACCESS_KINDS): smoke runs full_no_access, whose
# fail-closed probes hit worker_urls only; "board_otp" puts a human-only Access app on the board hosts, never there.
NO_ACCESS_KINDS = ("none", "board_otp")
# access kinds whose service-token Access sits on the BOARD hosts only (release.py SERVICE_TOKEN_KINDS): the write flow's
# admin calls go through the board host there; ProdCraft staging ("prodcraft") keeps them on its Worker host.
BOARD_ACCESS_KINDS = ("board_service_token",)
SMOKE_PDF = b"%PDF-1.4\n% GreenJobs staging smoke CV (synthetic)\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
# real-browser checks (deploy/browser_smoke.mjs, eye review r2 N1): the on-page apply form per edition, a link-apply
# button, phone-width overflow. Fixed applicant per edition: a re-run converges on one application row (DRY_RUN).
BROWSER_SCRIPT = HERE / "browser_smoke.mjs"
BROWSER_APPLY_EMAIL = "smoke-browser-{site}@example.com"
# eye r3 R3-1: one browser apply WITH a small PDF CV per run (IE edition; the per-IP apply limit of 5 / 10 min covers
# 2 browser + 1 CV + 2 API applies). Its applicant is per sha, so each deploy's first run exercises the CV path (201).
BROWSER_CV_EMAIL = "smoke-browser-cv-{site}-{sha}@example.com"
BROWSER_CV_SITE = "ie"
BROWSER_WIDTHS = (360, 375, 390, 414, 430)
BROWSER_LOOKUP_CEILING = 40  # job lookups per edition to find an email-apply and a link-apply page (floor: 1)
BROWSER_TIMEOUT_S = 600


def id_of_slug(site: str, slug: str) -> str:
    """The Worker's idOfSlug: '11502133' -> '<site>:strat:11502133', 'gaia-9360' -> '<site>:gaia:9360'."""
    if ":" in slug:
        return slug
    if slug.isdigit():
        return f"{site}:strat:{slug}"
    src, _, ref = slug.partition("-")
    return f"{site}:{src}:{ref}"


def node_browser_runner(spec: dict[str, Any]) -> dict[str, Any]:
    """Run browser_smoke.mjs with the spec on stdin; its one JSON line back. Raises RuntimeError when it cannot run."""
    try:
        r = subprocess.run(["node", str(BROWSER_SCRIPT)], input=json.dumps(spec), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=BROWSER_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(type(e).__name__) from e
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    try:
        out = json.loads(lines[-1]) if lines else {}
    except ValueError:
        out = {}
    if r.returncode != 0 or not isinstance(out.get("checks"), list):
        raise RuntimeError(str(out.get("error") or f"exit {r.returncode}"))
    return out  # one fixed address: a re-run converges on one pending row (DRY_RUN: no mail)
NS = uuid.UUID(
    "6f1c3a52-7d0e-4f53-9a51-0e5b0c1d2a77"
)  # fixed namespace: same sha -> same idempotency keys


@dataclass
class Resp:
    status: int
    headers: dict[str, str]
    body: bytes = b""

    def json(self) -> Any:
        try:
            return json.loads(self.body.decode("utf-8"))
        except ValueError:
            return None

    @property

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


Transport = Callable[[str, str, dict[str, str], bytes | None], Resp]


def _stat_lookup(stats: Any, path: str) -> tuple[bool, Any]:
    """(found, value) for a dotted /api/stats path; the same rule as build_site.stat_lookup."""
    cur = stats
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


class _NoRedirect(urllib.request.HTTPRedirectHandler):

    def redirect_request(
        self, *a: Any, **k: Any
    ) -> None:  # never follow: redirects are asserted, not trusted
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> Resp:
    if urlsplit(url).scheme != "https":
        raise ValueError(f"smoke only talks https: {url}")
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"User-Agent": "greenjobs-smoke/1", **headers},
    )
    try:
        with _OPENER.open(req, timeout=30) as r:
            return Resp(
                r.status,
                {k.lower(): v for k, v in r.headers.items()},
                r.read(2_000_000),
            )
    except urllib.error.HTTPError as e:
        return Resp(
            e.code,
            {k.lower(): v for k, v in (e.headers or {}).items()},
            e.read(2_000_000) if e.fp else b"",
        )


STATS_PARITY_ATTEMPTS = 3  # operator 4 Dec: stats_parity retried, 20 s apart (edge propagation after a Pages deploy)
STATS_PARITY_WAIT_S = 20


def forged_access_jwt() -> str:
    """An unsigned, well-formed JWT (RS256 header, smoke@example.com claim, junk signature) the admin API must refuse.
    Built at run time so no token-shaped literal sits in source (SAST detected-jwt-token)."""
    def seg(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode().rstrip("=")

    return f"{seg({'alg': 'RS256'})}.{seg({'email': 'smoke@example.com'})}.AAAA"


@dataclass
class Smoke:
    cfg: dict[str, Any]
    env: str
    mode: str
    sha: str
    transport: Transport = urllib_transport
    secrets: dict[str, str] = field(default_factory=dict)
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    canary: bool = False
    browser: Callable[[dict[str, Any]], dict[str, Any]] | None = None  # None = node_browser_runner (tests inject)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)  # one run's retries share keys; a new run creates fresh jobs
    checks: list[dict[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.ec = self.cfg["envs"][self.env]
        self.kind = str(self.ec.get("kind") or self.env)
        self.sc = self.cfg["smoke"]
        self.paths = self.sc["paths"]

    # -- helpers

    def rec(self, name: str, ok: bool | None, detail: str = "") -> bool:
        status = "skip" if ok is None else ("pass" if ok else "fail")
        self.checks.append({"name": name, "status": status, "detail": detail[:300]})
        return bool(ok)

    def get(self, url: str, headers: dict[str, str] | None = None) -> Resp:
        try:
            return self.transport("GET", url, headers or {}, None)
        # network error is a failed check, reported with its type only
        except (OSError, ValueError, http.client.HTTPException) as e:
            return Resp(0, {}, f"{type(e).__name__}".encode())

    def send(self, method: str, url: str, headers: dict[str, str], body: bytes) -> Resp:
        try:
            return self.transport(method, url, headers, body)
        except (OSError, ValueError, http.client.HTTPException) as e:  # same: surfaced as status 0 in the check detail
            return Resp(0, {}, f"{type(e).__name__}".encode())

    def get_page(self, url: str) -> tuple[Resp, Resp | None]:
        """GET an HTML page; a 301 from a Worker host to a board host (eye r3 R3-2: workers.dev job pages redirect to
        the board) is followed once. Returns (final response, the redirect response or None)."""
        r = self.get(url)
        loc = r.headers.get("location", "")
        boards = [b for _, b in self.sites("board_urls")]
        if r.status == 301 and any(loc.startswith(b + "/") for b in boards):
            return self.get(loc), r
        return r, None

    def p(self, key: str, **kw: str) -> str:
        return self.paths[key].format(**kw)

    def sites(self, group: str) -> list[tuple[str, str]]:
        # smoke_origins (production, 4 Dec): the apex hosts 301 to www since the cutover, so the smoke probes the
        # origins users land on; board_urls / worker_urls stay the build's canonical config (release.py)
        urls = (self.ec.get("smoke_origins") or {}).get(group) or self.ec[group]
        return [(s, u.rstrip("/")) for s, u in sorted(urls.items())]

    def check_apex_redirect(self) -> None:
        """With smoke_origins: every configured board/worker origin that differs from its smoke origin must answer
        301 to the smoke origin, path kept (apex -> www stays tested, not dropped)."""
        so = self.ec.get("smoke_origins") or {}
        for group in ("board_urls", "worker_urls"):
            for site, cfg_url in sorted((self.ec.get(group) or {}).items()):
                want = ((so.get(group) or {}).get(site) or "").rstrip("/")
                base = cfg_url.rstrip("/")
                if not want or want == base:
                    continue
                path = f"/{site}/"
                r = self.get(base + path)
                loc = r.headers.get("location", "")
                self.rec(
                    f"apex_redirect[{group}:{site}]",
                    r.status == 301 and loc == want + path,
                    f"{base}{path} -> {r.status} {loc or '(no location)'}; want 301 {want}{path}",
                )

    def access_headers(self) -> dict[str, str] | None:
        cid, sec = self.secrets.get("access_client_id"), self.secrets.get(
            "access_client_secret"
        )
        return (
            {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec}
            if cid and sec
            else None
        )

    # -- read checks

    def check_health(self) -> None:
        for site, base in self.sites("worker_urls"):
            if not base:
                self.rec(
                    f"health[{site}]",
                    None,
                    "no Worker host for this site in environments.json",
                )
                continue
            r = self.get(base + self.p("health"))
            body = r.json() or {}
            self.rec(
                f"health[{site}]",
                r.status == 200 and body.get("ok") is not False,
                f"HTTP {r.status}",
            )

    def list_all_jobs(self, base: str, origin: str) -> tuple[int | None, str]:
        n, after, pages = 0, None, 0
        while pages < 50:  # ceiling: 50 x 1000 rows
            q = "?limit=1000" + (f"&after={after}" if after else "")
            r = self.get(base + self.p("jobs_api") + q, {"Origin": origin})
            body = r.json()
            if (
                r.status != 200
                or not isinstance(body, dict)
                or not isinstance(body.get("jobs"), list)
            ):
                return None, f"HTTP {r.status} on page {pages + 1}"
            n += len(body["jobs"])
            pages += 1
            after = body.get("next")
            if not after:
                return n, f"{n} jobs over {pages} page(s)"
        return None, "pagination ceiling hit (50 pages)"

    def check_jobs_and_stats(self) -> None:
        boards = dict(self.sites("board_urls"))
        for site, base in self.sites("worker_urls"):
            if not base:
                self.rec(f"jobs_api[{site}]", None, "no Worker host")
                self.rec(f"stats_parity[{site}]", None, "no Worker host")
                continue
            n, detail = self.list_all_jobs(base, boards[site])
            self.rec(f"jobs_api[{site}]", n is not None, detail)
            # operator 4 Dec: an edge still serving the previous build right after a deploy is retried, not failed at
            # once: up to STATS_PARITY_ATTEMPTS reads, STATS_PARITY_WAIT_S apart, each attempt logged in the detail
            attempts: list[str] = []
            for i in range(STATS_PARITY_ATTEMPTS):
                ok, detail = self.stats_parity_once(base, boards[site], site, n)
                attempts.append(f"attempt {i + 1}: {'pass' if ok else 'differs'}")
                print(f"  stats_parity[{site}] attempt {i + 1}/{STATS_PARITY_ATTEMPTS}: {'pass' if ok else 'differs'}")
                if ok or i == STATS_PARITY_ATTEMPTS - 1:
                    break
                self.sleep(STATS_PARITY_WAIT_S)
            self.rec(f"stats_parity[{site}]", ok, (detail if len(attempts) == 1 else ", ".join(attempts) + f"; {detail}"))

    def stats_parity_once(self, base: str, board: str, site: str, n: int | None) -> tuple[bool, str]:
        """One read of /api/stats against the job list count and every data-stat figure on the board pages."""
        r = self.get(base + self.p("stats_api"), {"Origin": board})
        stats = r.json() if r.status == 200 else None
        live = (
            stats.get(self.sc["stats_live_key"])
            if isinstance(stats, dict)
            else None
        )
        if n is None or not isinstance(live, int):
            return False, f"stats HTTP {r.status}, {self.sc['stats_live_key']}={live!r}, list={n}"
        ok, detail = live == n, f"stats {live} vs list {n}"
        compared, bad = self.compare_figures(board, site, stats)
        if bad:
            ok, detail = False, f"{detail}; {'; '.join(bad[:3])}"
        if not compared:
            ok = False
            detail += "; figures compared: none (no data-stat markers on home, dashboard or jobs page): FAIL"
        else:
            detail += f"; figures compared: {compared} ({len(bad)} differ)"
        return ok, detail

    def compare_figures(self, board: str, site: str, stats: dict[str, Any]) -> tuple[int, list[str]]:
        """Every data-stat figure slot on the board's home page, KPI dashboard and jobs page against /api/stats: the key is a
        dotted path into the stats body (salary.n_jobs, kpis.live; a flat key such as live_jobs works too) and the
        printed text must equal the value as the pages print it (thousands separators and a trailing % ignored,
        null = n/a). A key /api/stats does not have is a difference, not a skip. Returns (compared, differences)."""
        compared, bad = 0, []
        for page in STAT_PAGES:
            r = self.get(board + self.p(page, ed=site))
            if r.status != 200:
                bad.append(f"{self.p(page, ed=site)} HTTP {r.status}")
                continue
            found_on_page = re.findall(self.sc["dashboard_stat_regex"], r.text)
            if page == "board_list" and not found_on_page:
                # the jobs-page intro "N green roles" and the quick-match "N live roles are indexed" (eye review B3)
                bad.append("list: no data-stat figure (intro + quick-match counts)")
            for _tag, key, text in found_on_page:
                compared += 1
                found, want = _stat_lookup(stats, key)
                got = text.strip().replace(",", "")
                if not found or isinstance(want, (dict, list)):
                    bad.append(f"{page[6:]} {key}={text.strip()} vs stats: no such figure")
                elif got.rstrip("%") != ("n/a" if want is None else str(want).replace(",", "")):
                    bad.append(f"{page[6:]} {key}={text.strip()} vs stats {want}")
        return compared, bad

    def check_job_pages(self) -> None:
        """Each Worker host renders a job page of its own site from D1: the first job of /api/jobs?view=board
        answers 200 at /{site}/jobs/<slug>/ with its JobPosting structured data."""
        for site, base in self.sites("worker_urls"):
            if not base:
                self.rec(f"job_page[{site}]", None, "no Worker host")
                continue
            r = self.get(f"{base}/api/jobs?view=board&site={site}&limit=1&text=0")
            body = r.json() if r.status == 200 else None
            jobs = body.get("jobs") if isinstance(body, dict) else None
            slug = str(jobs[0].get("id") or "") if isinstance(jobs, list) and jobs and isinstance(jobs[0], dict) else ""
            if not re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", slug):
                self.rec(f"job_page[{site}]", False, f"board list HTTP {r.status}, no job slug")
                continue
            path = self.p("board_job", ed=site, slug=slug)
            g, hop = self.get_page(base + path)
            board = dict(self.sites("board_urls")).get(site, "")
            # a Worker host that is not the board must 301 to the board's same path (eye r3 R3-2), never render a copy
            hop_ok = (
                hop is None
                if base == board
                else (hop is not None and hop.headers.get("location") == board + path)
            )
            # GAP 1: with a board proxy the board host itself must answer from the Worker (x-gj-render: worker)
            render_ok = (
                not self.proxied(site) or g.headers.get("x-gj-render") == "worker"
            )
            self.rec(
                f"job_page[{site}]",
                hop_ok
                and render_ok
                and g.status == 200
                and "<html" in g.text.lower()
                and '"JobPosting"' in g.text,
                f"{path} {'301 -> board, ' if hop else ''}HTTP {g.status}, x-gj-render={g.headers.get('x-gj-render')!r}"
                + ("" if hop_ok else "; Worker host did not redirect to the board"),
            )

    def proxied(self, site: str) -> bool:
        """True when this environment's board host for `site` routes the production paths to the Worker (board_proxy)."""
        return bool((self.ec.get("board_proxy") or {}).get(site))

    def check_board_job_page(self, site: str, job_id: str, want: int, tag: str) -> None:
        """GAP 1: a job posted through the admin API is served at the BOARD host by the Worker (x-gj-render: worker):
        200 with its JobPosting while live, `want` (410) after close. A per-run query keeps an edge copy out of it.
        """
        parts = job_id.split(
            ":"
        )  # the Worker's slugOf: '<site>:strat:N' -> 'N', '<site>:gj:<uuid>' -> 'gj-<uuid>'
        slug = (
            (parts[2] if parts[1] == "strat" else f"{parts[1]}-{parts[2]}")
            if len(parts) == 3
            else job_id
        )
        board = dict(self.sites("board_urls"))[site]
        path = self.p("board_job", ed=site, slug=slug)
        g = self.get(f"{board}{path}?smoke={self.run_id[:12]}-{tag}")
        body_ok = '"JobPosting"' in g.text if want == 200 else True
        self.rec(
            f"board_job_page[{tag}]",
            g.status == want and g.headers.get("x-gj-render") == "worker" and body_ok,
            f"{board}{path} HTTP {g.status} (want {want}), x-gj-render={g.headers.get('x-gj-render')!r}",
        )

    def check_live_wiring(self) -> None:
        """Each static board reads live data and sign-up flags from its API origin (environments.json api_base;
        "" = the board's own host): /api/config answers the board's Origin with CORS, and the paginated
        /api/jobs?view=board set has exactly /api/stats' live_jobs rows (what the charts and search show).
        An environment without api_base (older config) skips."""
        api = self.ec.get("api_base")
        if not isinstance(api, dict):
            self.rec("live_wiring", None, "no api_base in environments.json")
            return
        for site, board in self.sites("board_urls"):
            base = (api.get(site) or board).rstrip("/")
            h = {"Origin": board}
            c = self.get(f"{base}/api/config?site={site}", h)
            cfg = c.json() if c.status == 200 else None
            cors_ok = base == board or c.headers.get("access-control-allow-origin") == board
            if not (isinstance(cfg, dict) and cfg.get("site") == site and cors_ok):
                self.rec(f"live_wiring[{site}]", False, f"config HTTP {c.status}, CORS {'ok' if cors_ok else 'missing'}")
                continue
            n, after, pages, total = 0, None, 0, None
            while pages < 40:  # ceiling: 40 x 500 rows
                q = f"/api/jobs?view=board&site={site}&limit=500&text=0" + (f"&after={after}" if after else "")
                r = self.get(base + q, h)
                body = r.json() if r.status == 200 else None
                if not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
                    total = None
                    break
                if pages == 0:
                    total = body.get("total")
                n, pages, after = n + len(body["jobs"]), pages + 1, body.get("next")
                if not after:
                    break
            s = self.get(f"{base}{self.p('stats_api')}?site={site}", h)
            live = (s.json() or {}).get(self.sc["stats_live_key"]) if s.status == 200 else None
            self.rec(
                f"live_wiring[{site}]",
                total is not None and not after and n == total == live,
                f"alerts={cfg.get('alerts')}, newsletter={cfg.get('newsletter')}; board set {n} over {pages} page(s), total {total}, stats {live}",
            )

    def check_alert_signup(self) -> None:
        """Staging (require_dry_run): the job-alert sign-up of each board answers 2xx through its API origin, as
        the board's form posts it (api.js: POST /api/alerts?site=, JSON, consent). DRY_RUN keeps the confirmation
        mail unsent; the fixed address converges on one pending row. Production writes nothing: not run there."""
        if not self.ec.get("require_dry_run"):
            return
        api = self.ec.get("api_base") or {}
        for site, board in self.sites("board_urls"):
            base = (api.get(site) or board).rstrip("/")
            body = json.dumps({"email": ALERT_SMOKE_EMAIL, "consent": True, "website": ""}).encode()
            r = self.send("POST", f"{base}/api/alerts?site={site}", {"Origin": board, "Content-Type": "application/json"}, body)
            got = r.json() if isinstance(r.json(), dict) else {}
            self.rec(f"alert_signup[{site}]", 200 <= r.status < 300 and got.get("ok") is True,
                     f"HTTP {r.status} {got.get('error') or got.get('next') or ''}".strip())

    def browser_targets(self, site: str, base: str, board: str) -> tuple[dict[str, str] | None, dict[str, str] | None]:
        """(email-apply job, link-apply job) on this board: {url, ...} from the live board set + each job's public
        apply mode, at most BROWSER_LOOKUP_CEILING lookups."""
        # one page of the board (up to 500 rows, one request); the per-job lookups below stay capped at the ceiling
        r = self.get(
            f"{base}/api/jobs?view=board&site={site}&limit=500&text=0",
            {"Origin": board},
        )
        jobs = (
            (r.json() or {}).get("jobs")
            if r.status == 200 and isinstance(r.json(), dict)
            else None
        )
        email = link = None
        # Round-robin across sources (Strategies ids, gaia-, gj-, ...): the board lists featured roles first (eye r5
        # R5-2), and on staging those are all one source, so a straight first-N scan can miss every link-apply job.
        groups: dict[str, list[Any]] = {}
        for j in jobs or []:
            slug = str((j or {}).get("id") or "")
            groups.setdefault(
                "strat" if slug.isdigit() else slug.split("-", 1)[0], []
            ).append(j)
        mixed = [
            g[i]
            for i in range(max((len(g) for g in groups.values()), default=0))
            for g in groups.values()
            if i < len(g)
        ]
        for j in mixed[:BROWSER_LOOKUP_CEILING]:
            slug = str((j or {}).get("id") or "")
            if not re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", slug):
                continue
            href = str(j.get("href") or "") or self.p("board_job", ed=site, slug=slug)
            if not href.startswith(f"/{site}/jobs/"):
                continue
            g = self.get(base + self.p("job_api", id=id_of_slug(site, slug)), {"Origin": board})
            pub = g.json() if g.status == 200 and isinstance(g.json(), dict) else {}
            if pub.get("apply_mode") == "email" and email is None:
                email = {"url": board + href}
            elif pub.get("apply_mode") == "link" and link is None and str(pub.get("apply_url") or "").startswith("https://"):
                link = {"url": board + href, "expect": pub["apply_url"]}
            if email and link:
                break
        return email, link

    def check_browser(self) -> None:
        """Real Chromium on the deployed boards (eye review r2 N1: the HTTP smoke posted to the API itself and never
        saw a form that posted to the Pages origin). Staging (DRY_RUN pinned): on one email-apply job page per
        edition, fill and submit the ON-PAGE form and require the success message from the edition's API base.
        Every env: a link-apply button points at the employer's URL; no horizontal overflow at 360-430 px. A browser
        that cannot start is a failed check, never a skip."""
        api = self.ec.get("api_base") or {}
        tasks: list[dict[str, Any]] = []
        link_task = None
        for site, board in self.sites("board_urls"):
            base = (api.get(site) or board).rstrip("/")
            email, link = self.browser_targets(site, base, board)
            # GAP 1: with a board proxy the job page is the Worker's, whose form posts same-origin to the board host
            # (as in production, where the board host routes /api/* to the Worker)
            post_base = board if self.proxied(site) else base
            if self.ec.get("require_dry_run"):
                if email:
                    tasks.append({"kind": "apply", "name": f"browser_apply[{site}]", "url": email["url"], "cv": True,
                                  "expect_post": f"{post_base}{self.p('apply_api')}", "email": BROWSER_APPLY_EMAIL.format(site=site)})
                else:
                    self.rec(f"browser_apply[{site}]", False, "no email-apply job found on the board")
                if site == BROWSER_CV_SITE:
                    if email:
                        tasks.append({"kind": "apply", "name": f"browser_apply_cv[{site}]", "url": email["url"], "cv": True,
                                      "expect_post": f"{post_base}{self.p('apply_api')}",
                                      "email": BROWSER_CV_EMAIL.format(site=site, sha=self.sha[:12])})
                    else:
                        self.rec(f"browser_apply_cv[{site}]", False, "no email-apply job found on the board")
                # UX audit 1 Dec B1: a real-browser sign-in submit on the Worker-rendered account page (DRY_RUN: the link
                # mail is never sent; the synthetic example.com address owns no account, the answer is the same)
                if self.proxied(site):
                    tasks.append({"kind": "account_signin", "name": f"browser_account_signin[{site}]",
                                  "url": f"{board}/{site}/account/", "email": BROWSER_APPLY_EMAIL.format(site=site)})
            if link and link_task is None:
                link_task = {"kind": "link", "name": "browser_link_apply", "url": link["url"], "expect": link["expect"]}
            urls = [board + f"/{site}/"] + [t["url"] for t in (email, link) if t]
            tasks.append({"kind": "layout", "name": f"browser_layout[{site}]", "urls": urls, "widths": list(BROWSER_WIDTHS)})
        if link_task:
            tasks.append(link_task)
        else:
            self.rec("browser_link_apply", False, "no link-apply job found on any board")
        runner = self.browser or node_browser_runner
        try:
            out = runner({"tasks": tasks})
        except RuntimeError as e:
            for t in tasks:
                self.rec(t["name"], False, f"browser did not run: {e}")
            return
        got = {c.get("name"): c for c in out.get("checks") or [] if isinstance(c, dict)}
        for t in tasks:
            c = got.get(t["name"])
            self.rec(t["name"], bool(c and c.get("ok") is True), str((c or {}).get("detail") or "no result"))

    def old_platform_links(self, html_text: str) -> list[str]:
        pkg = str(HERE.parent)
        if pkg not in sys.path:
            sys.path.insert(0, pkg)
        import validate_site  # noqa: PLC0415  (the one old-platform rule, shared with build_site and the Worker)

        out = []
        for raw in URL_RE.findall(html_lib.unescape(html_text)):
            u = ("https:" + raw) if raw.startswith("//") else raw
            if validate_site.is_old_platform_url(u.rstrip(".,;")):
                out.append(u)
        return out

    def check_no_old_platform_links(self) -> None:
        """No rendered page links into the retired platform (greenjobs.ie / greenjobs.co.uk *.asp, /browse-jobs/,
        /jobboard/, or a Strategies host): the board's main pages plus LINK_JOB_SAMPLE job pages per site as the
        Worker renders them (eye review M3)."""
        workers = dict(self.sites("worker_urls"))
        for site, board in self.sites("board_urls"):
            urls = [board + p.format(ed=site) for p in LINK_PAGES]
            base = workers.get(site) or board
            r = self.get(f"{base}/api/jobs?view=board&site={site}&limit={LINK_JOB_SAMPLE}&text=0", {"Origin": board})
            jobs = (r.json() or {}).get("jobs") if r.status == 200 and isinstance(r.json(), dict) else None
            ids = [str(j.get("id")) for j in (jobs or []) if isinstance(j, dict) and re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", str(j.get("id") or ""))]
            urls += [base + self.p("board_job", ed=site, slug=i) for i in ids[:LINK_JOB_SAMPLE]]
            hits, errors = [], []
            for url in urls:
                g, _hop = self.get_page(url)
                if g.status != 200:
                    errors.append(f"{urlsplit(url).path} HTTP {g.status}")
                    continue
                hits += [f"{urlsplit(url).path} -> {h}" for h in self.old_platform_links(g.text)]
            ok = not hits and not errors and len(ids) >= min(LINK_JOB_SAMPLE, 1)
            detail = f"{len(urls) - len(errors)}/{len(urls)} pages scanned ({len(ids)} job pages); old-platform links: {len(hits)}"
            if hits:
                detail += f"; first: {hits[0]}"
            if errors:
                detail += f"; {errors[0]}"
            self.rec(f"no_old_platform_links[{site}]", ok, detail)

    def check_boards(self) -> None:
        for site, base in self.sites("board_urls"):
            r = self.get(base + self.p("board_list", ed=site))
            self.rec(
                f"board_list[{site}]",
                r.status == 200 and "<html" in r.text.lower(),
                f"HTTP {r.status}",
            )
            d = self.get(base + self.p("board_dashboard", ed=site))
            self.rec(
                f"dashboard[{site}]",
                d.status == 200 and "<html" in d.text.lower(),
                f"HTTP {d.status}",
            )

    def check_headers(self) -> None:
        targets = [
            ("board", s, b + self.p("board_list", ed=s))
            for s, b in self.sites("board_urls")
        ]
        targets += [
            ("worker", s, b + self.p("jobs_api") + "?limit=1")
            for s, b in self.sites("worker_urls")
            if b
        ]
        for kind, site, url in targets:
            r = self.get(url)
            missing = [
                h for h in self.sc["required_headers"][kind] if h not in r.headers
            ]
            if r.headers.get("x-content-type-options", "nosniff").lower() != "nosniff":
                missing.append("x-content-type-options=nosniff")
            self.rec(
                f"security_headers[{kind}:{site}]",
                r.status == 200 and not missing,
                f"HTTP {r.status}; missing: {', '.join(missing) or 'none'}",
            )

    def check_cache_policy(self) -> None:
        """No HTML response on a board or a Worker is cached for long, and internal pages are gone (2026-11-21).
        A stale edge copy of a deleted page (s-maxage=604800) kept serving 200 for days; closed jobs and corrections
        would have done the same. HTML: no s-maxage > 300 and no max-age > 300. /for-keith/ (bare) and
        /{ed}/for-keith/ answer 404 on every board. A content-hashed asset URL (?v=hash or a hash in the file name)
        must carry long immutable caching; an unversioned asset must NOT (short TTL)."""
        def ages(r: Resp) -> tuple[int, int]:
            cc = r.headers.get("cache-control", "").lower()
            m = {k: int(v) for k, v in re.findall(r"\b(s-maxage|max-age)=(\d+)", cc)}
            return m.get("s-maxage", 0), m.get("max-age", 0)

        workers = dict(self.sites("worker_urls"))
        for site, board in self.sites("board_urls"):
            bad: list[str] = []
            pages = [board + self.p(k, ed=site) for k in ("board_home", "board_list", "board_dashboard")]
            home = self.get(pages[0])
            for url in pages:
                r = home if url == pages[0] else self.get(url)
                s_max, m_age = ages(r)
                if r.status != 200 or s_max > 300 or m_age > 300:
                    bad.append(f"{url.split('//', 1)[-1]} HTTP {r.status} s-maxage={s_max} max-age={m_age}")
            wb = workers.get(site)
            if wb:  # a Worker-rendered job page keeps its <= 300 s policy
                jr = self.get(f"{wb}/api/jobs?view=board&site={site}&limit=1&text=0")
                jobs = (jr.json() or {}).get("jobs") if jr.status == 200 and isinstance(jr.json(), dict) else None
                slug = str(jobs[0].get("id") or "") if isinstance(jobs, list) and jobs and isinstance(jobs[0], dict) else ""
                if re.fullmatch(r"[A-Za-z0-9_:-]{1,120}", slug):
                    g, hop = self.get_page(wb + self.p("board_job", ed=site, slug=slug))
                    for resp, what in ((g, "job page"), *(((hop, "job page redirect"),) if hop else ())):
                        s_max, m_age = ages(resp)
                        if s_max > 300 or m_age > 300:
                            bad.append(f"worker {what} HTTP {resp.status} s-maxage={s_max} max-age={m_age}")
                    if g.status != 200:
                        bad.append(f"worker job page HTTP {g.status}")
                else:
                    bad.append("worker job page: no job slug to probe")
            self.rec(f"html_cache[{site}]", not bad, "; ".join(bad) or "every HTML response <= 300 s")
            gone = {path: self.get(board + path).status for path in ("/for-keith/", f"/{site}/for-keith/")}
            self.rec(f"internal_pages_404[{site}]", all(v == 404 for v in gone.values()),
                     ", ".join(f"{k} -> {v}" for k, v in gone.items()))
            refs = re.findall(r'(?:href|src)="([^"]+\.(?:css|js))(?:\?[^"]*)?"', home.text) if home.status == 200 else []
            hashed = [u for u in re.findall(r'(?:href|src)="([^"]+\.(?:css|js)[^"]*)"', home.text)
                      if re.search(r"[?&]v=[0-9a-f]{6,}|[.-][0-9a-f]{8,}\.(?:css|js)", u)] if home.status == 200 else []
            asset = (hashed or refs or [""])[0]
            if not asset:
                self.rec(f"asset_cache[{site}]", False, "no css/js asset referenced on the home page")
                continue
            a = self.get(urljoin(board + self.p("board_home", ed=site), asset))
            s_max, m_age = ages(a)
            if hashed:
                ok = a.status == 200 and "immutable" in a.headers.get("cache-control", "").lower() and m_age >= 31536000
            else:
                ok = a.status == 200 and s_max <= 300 and m_age <= 300
            self.rec(f"asset_cache[{site}]", ok, f"{asset} HTTP {a.status} {'hashed: long' if hashed else 'unversioned: short'} s-maxage={s_max} max-age={m_age}")

    def redirect_rules(self, site: str) -> list[tuple[str, str]]:
        """(old, target) pairs the board must answer 301 for. With `redirect_source` (the ops Bulk Redirects
        list) these are exactly the rules build_site.py writes to the board's _redirects (one source);
        otherwise the snapshot redirect_map's mapped entries."""
        if self.cfg.get("redirect_source"):
            pkg = str(PAYLOAD / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
            if pkg not in sys.path:
                sys.path.insert(0, pkg)
            import build_site  # noqa: PLC0415  (only for the redirect rules)

            bulk = json.loads((PAYLOAD / self.cfg["redirect_source"]).read_text(encoding="utf-8"))
            return build_site.pages_redirect_rules(bulk, site, self.board_job_ids(site))
        data = json.loads((PAYLOAD / self.cfg["redirect_map"]).read_text(encoding="utf-8"))
        return [
            (e["old"], e["target"])
            for e in data["sites"][site]["entries"]
            if e.get("status") == "mapped"
            and e.get("target")
            and e.get("old") != e.get("target")
        ]

    def board_job_ids(self, site: str) -> set[str] | None:
        """The job ids the deployed board serves (its own /{site}/data/jobs.json), so a legacy job URL is expected
        to land where build_site.py sent it. None (unknown) when the board does not answer."""
        base = dict(self.sites("board_urls")).get(site)
        if not base:
            return None
        if self.ec.get("live_api") and self.ec.get("redirect_ids_from_live_api"):
            # opt-in (environments.json `redirect_ids_from_live_api`): with live_api the Worker serves job pages from D1, so the board serves exactly the LIVE
            # jobs; the static jobs.json is a build-time snapshot that keeps jobs closed since (3 Dec switch:
            # /jobs/11493410/... closed in D1 -> list, correctly; the snapshot still listed it)
            return self.live_job_ids(site)
        r = self.get(f"{base}/{site}/data/jobs.json")
        body = r.json() if r.status == 200 else None
        if not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
            return None
        return {str(j.get("id")) for j in body["jobs"] if isinstance(j, dict)}

    def live_job_ids(self, site: str) -> set[str] | None:
        """Live job ids (numeric part of '<site>:strat:<id>') from the Worker's paginated jobs API; None if unreadable."""
        base = dict(self.sites("worker_urls")).get(site)
        origin = dict(self.sites("board_urls")).get(site)
        if not base:
            return None
        ids: set[str] = set()
        after = None
        for _ in range(50):  # ceiling: 50 x 1000 rows, as list_all_jobs
            q = f"?site={site}&limit=1000" + (f"&after={after}" if after else "")
            r = self.get(base + self.p("jobs_api") + q, {"Origin": origin})
            body = r.json() if r.status == 200 else None
            if not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
                return None
            ids |= {
                str(j.get("id")).rsplit(":", 1)[-1]
                for j in body["jobs"]
                if isinstance(j, dict)
            }
            after = body.get("next")
            if not after:
                return ids
        return None

    def job_redirect_problem(self, site: str, base: str, jid: str, status: int, got: str) -> str:
        """Operator 4 Dec: a legacy job URL passes when it 301s to the job's own /{site}/jobs/<id>/ page and that page
        answers 200 (job live), or to /{site}/jobs/ when the job is not live (its page answers 410, or 404 = no such
        job, or its closing date in the board's jobs.json has passed). Anything else fails. '' = pass."""
        page = f"/{site}/jobs/{jid}/"
        if status != 301:
            return f"want 301, got {status}"
        if got == page:
            st = self.get(base + page).status
            return "" if st == 200 else f"job page answers {st}, want 200"
        if got == f"/{site}/jobs/":
            closing = self.board_closing(site).get(jid, "")
            if closing and closing[:10] < time.strftime("%Y-%m-%d", time.gmtime()):
                return ""
            st = self.get(base + page).status
            return "" if st in (404, 410) else f"job page answers {st}: a live job sent to the list"
        return f"target {got} is neither {page} nor /{site}/jobs/"

    def board_closing(self, site: str) -> dict[str, str]:
        cache = self.__dict__.setdefault("_closing", {})
        if site not in cache:
            base = dict(self.sites("board_urls")).get(site, "")
            r = self.get(f"{base}/{site}/data/jobs.json") if base else Resp(0, {})
            body = r.json() if r.status == 200 else None
            jobs = body.get("jobs") if isinstance(body, dict) else None
            cache[site] = {str(j.get("id")): str(j.get("closing") or "") for j in jobs or [] if isinstance(j, dict)}
        return cache[site]

    def redirect_sample(self, site: str) -> list[tuple[str, str]]:
        entries = self.redirect_rules(site)
        rng = random.Random(
            f"{self.sha}:{site}"
        )  # deterministic per sha: a re-run checks the same 20
        k = min(self.sc["redirect_sample_size"], len(entries))
        return rng.sample(sorted(entries), k)

    def check_redirects(self) -> None:
        for site, base in self.sites("board_urls"):
            sample = self.redirect_sample(site)
            bad = []
            for old, target in sample:
                r = self.get(base + old)
                loc = r.headers.get("location", "")
                got = urlsplit(urljoin(base + old, loc)).path
                jm = re.match(r"^/jobs/(\d+)/", old)
                if jm:  # a legacy job URL is judged by the job's live state, not by a frozen redirect list
                    why = self.job_redirect_problem(site, base, jm.group(1), r.status, got)
                    if why:
                        bad.append(f"{old} -> {r.status} {loc or '-'} ({why})")
                    continue
                if r.status != 301 or got != urlsplit(target).path:
                    bad.append(f"{old} -> {r.status} {loc or '-'}")
                    continue
                t = self.get(urljoin(base + old, loc))
                if t.status != 200:
                    bad.append(f"{old} -> {target} -> {t.status}")
            ok = bool(sample) and not bad
            self.rec(
                f"redirects[{site}]",
                ok,
                f"{len(sample) - len(bad)}/{len(sample)} ok"
                + (f"; first bad: {bad[0]}" if bad else ""),
            )

    def check_export(self) -> None:
        _site, base = next(
            ((s, b) for s, b in self.sites("worker_urls") if b), (None, None)
        )
        if not base:
            self.rec("export_auth", None, "no Worker host")
            return
        anon = self.get(base + self.p("export_api"))
        tok = self.secrets.get("build_token")
        if not tok:
            self.rec(
                "export_auth",
                None if self.mode == "read_only" else False,
                f"anon HTTP {anon.status}; GREENJOBS_SMOKE_BUILD_TOKEN not set",
            )
            return
        authed = self.get(
            base + self.p("export_api"), {"Authorization": f"Bearer {tok}"}
        )
        self.rec(
            "export_auth",
            anon.status == 401 and authed.status == 200,
            f"anon {anon.status}, token {authed.status}",
        )

    # -- write checks

    def admin(
        self, method: str, base: str, path: str, body: dict[str, Any], key: str
    ) -> Resp:
        h = {
            **(self.access_headers() or {}),
            "Origin": base,
            "Content-Type": "application/json",
            "Idempotency-Key": str(uuid.uuid5(NS, f"{self.env}:{self.sha}:{self.run_id}:{key}")),
        }
        return self.send(method, base + path, h, json.dumps(body).encode())

    def poll_public(self, base: str, origin: str, job_id: str) -> tuple[Resp, float]:
        start, timeout = self.clock(), self.sc["job_visible_timeout_s"]
        while True:
            r = self.get(base + self.p("job_api", id=job_id), {"Origin": origin})
            waited = self.clock() - start
            if r.status == 200 or waited >= timeout:
                return r, waited
            self.sleep(self.sc["job_visible_poll_s"])

    def multipart(self, fields: dict[str, str], cv: bytes | None = None) -> tuple[bytes, str]:
        b = f"----greenjobs-smoke-{uuid.uuid5(NS, self.sha).hex}"
        parts = [
            f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
            for k, v in fields.items()
        ]
        body = "".join(parts).encode()
        if cv is not None:  # the on-site form requires a CV (operator 4 Dec)
            body += (f'--{b}\r\nContent-Disposition: form-data; name="cv"; filename="cv.pdf"\r\n'
                     "Content-Type: application/pdf\r\n\r\n").encode() + cv + b"\r\n"
        return body + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"

    def apply(self, base: str, origin: str, job_id: str, cv: bool = True) -> Resp:
        body, ct = self.multipart(
            {
                "job_id": job_id,
                "name": "Staging Smoke Test",
                "email": "smoke-test@example.com",
                "cover_note": f"Automated staging smoke test for {self.sha[:12]}.",
                "consent": "yes",
                # The real form stamps its render time (anti-bot); the Worker rejects
                # submissions under 3 s old or without it (validate.js checkRenderTs).
                "ts": str(int(time.time() * 1000) - 5000),
            },
            SMOKE_PDF if cv else None,
        )
        return self.send(
            "POST",
            base + self.p("apply_api"),
            {"Origin": origin, "Content-Type": ct},
            body,
        )

    def write_flow(self) -> None:
        if self.access_headers() is None:
            self.rec(
                "write_flow",
                False,
                "GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET not set (required for staging full mode)",
            )
            return
        site, base = next(
            ((s, b) for s, b in self.sites("worker_urls") if b), (None, None)
        )
        if not base:
            self.rec("write_flow", False, "no Worker host")
            return
        origin = dict(self.sites("board_urls"))[site]
        # admin calls go where Access is: the board host for access = board_service_token (staging-gj), else the
        # Worker host (ProdCraft staging: Access in front of workers.dev). Public reads and API applies stay on the Worker.
        adm = self.admin_base(site, base)
        # the smoke's service token must NOT reach the staff-only sign-ups export (member data): 403, never a file
        sx = self.get(adm + SIGNUPS_EXPORT, {**(self.access_headers() or {}), "Origin": adm})
        self.rec("signups_export_staff_only", sx.status == 403, f"service token GET {SIGNUPS_EXPORT} -> HTTP {sx.status} (want 403)")
        tag = self.sha[:12]
        common = {
            "employer": SMOKE_EMPLOYER,
            "location": "Dublin",
            "summary": "Automated staging smoke job.",
            "description": f"Automated staging smoke test job for release {tag}. Safe to ignore; closed by the same run.",
            "status": "live",
            "sectors": SMOKE_SECTORS,  # 1..5 taxonomy.json names (console contract)
            "reference": f"SMOKE-{tag}",
        }
        jobs = {
            "email": {
                **common,
                "title": f"Smoke test email-apply {tag}",
                "apply_mode": "email",
                "apply_email": "staging-smoke@example.com",
            },
            "link": {
                **common,
                "title": f"Smoke test link-apply {tag}",
                "apply_mode": "link",
                "apply_url": "https://example.com/apply",
            },
        }
        six = self.admin("POST", adm, self.p("admin_jobs"), {**jobs["link"], "sectors": [*SMOKE_SECTORS, ONE_SECTOR_TOO_MANY]}, "create-6-sectors")
        self.rec("sectors_max_5", six.status == 400 and (six.json() or {}).get("fields") == ["sectors"], f"6 sectors -> HTTP {six.status} (want 400)")
        ids: dict[str, str] = {}
        for mode, body in jobs.items():
            r = self.admin("POST", adm, self.p("admin_jobs"), body, f"create-{mode}")
            jid = (r.json() or {}).get("id") if r.status in (200, 201) else None
            if self.rec(f"admin_create[{mode}]", bool(jid), f"HTTP {r.status}"):
                ids[mode] = jid
        try:
            for mode, jid in ids.items():
                r, waited = self.poll_public(base, origin, jid)
                self.rec(
                    f"job_visible[{mode}]",
                    r.status == 200,
                    f"HTTP {r.status} after {waited:.0f}s (limit {self.sc['job_visible_timeout_s']}s)",
                )
                if self.proxied(site):
                    self.check_board_job_page(site, jid, 200, f"open-{mode}")
                if mode == "link":
                    pub = r.json() or {}
                    self.rec(
                        "job_link_mode_public",
                        pub.get("apply_mode") == "link"
                        and pub.get("apply_url") == "https://example.com/apply",
                        f"apply_mode={pub.get('apply_mode')!r}",
                    )
                    self.check_reference_and_sectors(site, base, adm, jid, f"SMOKE-{tag}")
                    self.check_click_report(site, base, origin, adm, jid)
                    a = self.apply(base, origin, jid)
                    self.rec(
                        "apply[link]",
                        a.status == 409
                        and (a.json() or {}).get("error") == "apply_externally",
                        f"HTTP {a.status}",
                    )
                else:
                    self.account_flow(site, base, jid)
                    n = self.apply(base, origin, jid, cv=False)  # CV required (operator 4 Dec): refused, nothing stored
                    self.rec("apply[no_cv]", n.status == 400 and (n.json() or {}).get("error") == "cv_required",
                             f"HTTP {n.status}, error={(n.json() or {}).get('error')!r}")
                    a = self.apply(base, origin, jid)
                    body = a.json() or {}
                    ok = (a.status == 201 and body.get("delivery") == "dry_run") or (
                        a.status == 200 and body.get("status") == "already_received"
                    )
                    self.rec(
                        "apply[email]",
                        ok,
                        f"HTTP {a.status}, delivery={body.get('delivery')!r}",
                    )
        finally:  # always close what this run opened, even after a failed check
            for mode, jid in ids.items():
                r = self.admin(
                    "POST", adm, self.p("admin_close", id=jid), {}, f"close-{mode}"
                )
                self.rec(
                    f"admin_close[{mode}]",
                    r.status == 200 and (r.json() or {}).get("status") == "closed",
                    f"HTTP {r.status}",
                )
                g = self.get(base + self.p("job_api", id=jid), {"Origin": origin})
                self.rec(
                    f"closed_status[{mode}]",
                    g.status == self.sc["closed_job_status"],
                    f"HTTP {g.status}, want {self.sc['closed_job_status']}",
                )
                if self.proxied(site):
                    self.check_board_job_page(
                        site, jid, self.sc["closed_job_status"], f"closed-{mode}"
                    )

    def check_reference_and_sectors(self, site: str, base: str, adm: str, jid: str, ref: str) -> None:
        """The 5 sectors and the reference the create sent: both read back from the console API, the reference also from
        the public job page."""
        j = self.get(adm + f"{self.p('admin_jobs')}/{quote(jid, safe='')}", {**(self.access_headers() or {}), "Origin": adm})
        got = j.json() or {}
        got = got.get("job", got) if isinstance(got, dict) else {}
        sectors = got.get("sectors") or []
        self.rec("job_sectors_5", sorted(sectors) == sorted(SMOKE_SECTORS), f"HTTP {j.status}, {len(sectors)} sectors stored")
        host = dict(self.sites("board_urls"))[site] if self.proxied(site) else base
        parts = jid.split(":")  # the Worker's slugOf, as in check_board_job_page
        slug = (parts[2] if parts[1] == "strat" else f"{parts[1]}-{parts[2]}") if len(parts) == 3 else jid
        page, _ = self.get_page(f"{host}{self.p('board_job', ed=site, slug=slug)}?smoke={self.run_id[:12]}-ref")
        self.rec("job_reference", got.get("reference") == ref and ref in page.text,
                 f"console {got.get('reference')!r}, job page HTTP {page.status} {'shows' if ref in page.text else 'lacks'} it")

    def check_click_report(self, site: str, base: str, origin: str, adm: str, jid: str) -> None:
        """Clicks and the company report, end to end on staging: the board's main.js sends the count, a click on the
        smoke job's Apply lands in daily_counts and comes back in the report and its CSV, a foreign page is refused, a
        bot is not counted, and a service token gets no other company's report and no report page."""
        board = dict(self.sites("board_urls"))[site]
        home = self.get(f"{board}/{site}/")
        m = re.search(r"""src=["']([^"']*main[^"']*\.js[^"']*)["']""", home.text)
        js = self.get(urljoin(f"{board}/{site}/", m.group(1))) if m else Resp(0, {}, b"")
        has = COUNT_PATH in js.text
        self.rec("click_script", has, f"home HTTP {home.status}, main.js HTTP {js.status}, {'sends' if has else 'lacks'} {COUNT_PATH}")

        def click(ref: str, kind: str = "apply_click", extra: dict[str, str] | None = None) -> int:
            h = {"Origin": origin, "User-Agent": COUNT_UA, "Content-Type": "text/plain;charset=UTF-8", **(extra or {})}
            return self.send("POST", f"{base}{COUNT_PATH}?site={site}", h, json.dumps({"kind": kind, "ref": ref}).encode()).status

        svc = {**(self.access_headers() or {}), "Origin": adm}
        today = datetime.datetime.now(datetime.timezone.utc).date()
        span = f"from={today - datetime.timedelta(days=1)}&to={today + datetime.timedelta(days=1)}"
        own = f"{adm}{REPORT_API}?company={quote(SMOKE_EMPLOYER.lower())}&{span}"

        def clicks() -> tuple[int, int | None]:
            r = self.get(own, svc)
            d = r.json() if r.status == 200 else None
            if not isinstance(d, dict) or d.get("counted") is not True:  # False = migration 0023 is not applied here
                return r.status, None
            return r.status, next((x.get("apply_clicks") for x in d.get("jobs", []) if x.get("id") == jid), None)

        st, before = clicks()
        self.rec("report_read", before is not None, f"HTTP {st}, " + ("smoke job listed" if before is not None else "no numbers: is migration 0023 applied?"))
        evil = click(jid, extra={"Origin": "https://evil.example"})
        bot = click(jid, extra={"User-Agent": "Googlebot/2.1"})
        unknown = click("no-such-advert", "ad_click")
        self.rec("click_refusals", (evil, bot, unknown) == (403, 204, 204), f"foreign page {evil} (want 403), bot {bot}, unknown advert {unknown} (want 204)")
        one = click(jid)
        after = None
        for i in range(COUNT_READS):
            st, after = clicks()
            if before is None or (after or 0) > before:
                break
            if i < COUNT_READS - 1:
                self.sleep(2)
        self.rec("click_counted", one == 204 and before is not None and after == before + 1, f"click HTTP {one}, report {before} -> {after} (want +1)")
        c = self.get(own + "&format=csv", svc)
        self.rec("report_csv", c.status == 200 and c.headers.get("content-type", "").startswith("text/csv") and SMOKE_EMPLOYER in c.text,
                 f"HTTP {c.status} {c.headers.get('content-type')}")
        refused = [self.get(adm + p, svc).status for p in (f"{REPORT_API}?company=mattinson%20partnership&{span}", f"{REPORT_API}/companies?q=a", "/admin/report")]
        self.rec("report_staff_only", refused == [403, 403, 403], f"service token: another company, company list, page -> {refused} (want 403 each)")

    def account_flow(self, site: str, base: str, job_id: str) -> None:
        """Staging: sign in as the synthetic imported account through the staging-only hook (service token), then on
        the board host (Worker-rendered through the Pages proxy): read the account, save the smoke job, store a CV,
        one-click apply with it (DRY_RUN: recorded, never sent), sign out."""
        r = self.admin("POST", self.admin_base(site, base), ACCOUNT_SMOKE_LINK, {"email": ACCOUNT_SMOKE_EMAIL}, "account-link")
        token = (r.json() or {}).get("token") if r.status == 201 else None
        if not self.rec("account_sign_in_link", bool(token), f"HTTP {r.status}"):
            return
        host = dict(self.sites("board_urls"))[site] if self.proxied(site) else base
        acct = f"{host}/{site}/account"

        def call(path: str, body: dict[str, Any] | None = None, cookie: str = "", multipart: tuple[bytes, str] | None = None) -> Resp:
            h = {"Accept": "application/json", "Origin": host}
            if cookie:
                h["Cookie"] = cookie
            if multipart:
                h["Content-Type"] = multipart[1]
                return self.send("POST", acct + path, h, multipart[0])
            if body is None:
                return self.get(acct + path, {k: v for k, v in h.items() if k != "Origin"})
            h["Content-Type"] = "application/json"
            return self.send("POST", acct + path, h, json.dumps(body).encode())

        v = call("/verify", {"t": token})
        cookie = (v.headers.get("set-cookie") or "").split(";")[0]
        if not self.rec("account_sign_in", v.status == 200 and cookie.startswith("__Host-gj_acct="), f"HTTP {v.status} on {urlsplit(host).hostname}"):
            return
        me = call("/", cookie=cookie).json() or {}
        csrf = me.get("csrf", "")
        self.rec("account_page", bool(me.get("signed_in")) and me.get("account", {}).get("email") == ACCOUNT_SMOKE_EMAIL, f"signed_in={me.get('signed_in')}")
        sv = call("/saved-jobs", {"csrf": csrf, "job_id": job_id}, cookie)
        self.rec("account_save_job", sv.status == 200 and (sv.json() or {}).get("saved") is True, f"HTTP {sv.status}")
        b = f"----greenjobs-smoke-cv-{uuid.uuid5(NS, self.sha).hex}"
        mp = (f'--{b}\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n{csrf}\r\n'
              f'--{b}\r\nContent-Disposition: form-data; name="cv"; filename="cv.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode() + SMOKE_PDF + f"\r\n--{b}--\r\n".encode()
        cv = call("/cv", cookie=cookie, multipart=(mp, f"multipart/form-data; boundary={b}"))
        self.rec("account_cv_upload", cv.status == 200 and (cv.json() or {}).get("version", 0) >= 1, f"HTTP {cv.status}")
        ap = call("/apply", {"csrf": csrf, "job_id": job_id, "consent": "yes"}, cookie)
        body = ap.json() or {}
        self.rec("account_apply_stored_cv", (ap.status == 201 and body.get("delivery") == "dry_run") or body.get("status") == "already_received",
                 f"HTTP {ap.status}, delivery={body.get('delivery')!r}")
        out = call("/sign-out", {"csrf": csrf}, cookie)
        self.rec("account_sign_out", out.status == 200, f"HTTP {out.status}")

    def admin_base(self, site: str, worker_base: str, any_access: bool = False) -> str:
        """Host for admin calls on `site`: the board host where it routes to the Worker and Access is there
        (BOARD_ACCESS_KINDS, or any_access for the console-list check, which always reads where staff do), else the
        Worker host."""
        board = dict(self.sites("board_urls")).get(site)
        on_board = any_access or self.ec.get("access") in BOARD_ACCESS_KINDS
        return board if on_board and self.proxied(site) and board else worker_base

    def admin_list_targets(self) -> list[tuple[str, str]]:
        """(site, origin) for the console list: the board host where it routes to the Worker (staff use it), else the
        Worker host."""
        boards = dict(self.sites("board_urls"))
        return [(s, self.admin_base(s, w, any_access=True)) for s, w in self.sites("worker_urls") if w]

    def check_admin_list_concurrency(self) -> None:
        """6 Dec P0 class (two consoles at once -> D1 queued -> /api/admin/jobs 500): the console's list query on every
        site at the same moment, `rounds` times over, all in flight together, with the service token. Pass = every
        answer 200 with a jobs array AND the burst inside budget_s."""
        cfg = self.sc.get("admin_list_concurrency") or {}
        rounds, budget = int(cfg.get("rounds", 5)), float(cfg.get("budget_s", 15))
        path = cfg.get("path", "/api/admin/jobs?limit=50&offset=0&q=&status=&employer=")
        if self.access_headers() is None:
            self.rec("admin_list_concurrency", False, "GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET not set (required in full mode)")
            return
        targets = self.admin_list_targets()
        calls = [(site, base) for _ in range(rounds) for site, base in targets]

        def one(site_base: tuple[str, str]) -> tuple[str, int, int | None, float]:
            site, base = site_base
            t0 = self.clock()
            r = self.get(base + path, {**(self.access_headers() or {}), "Origin": base, "Accept": "application/json"})
            body = r.json() if r.status == 200 else None
            n = len(body["jobs"]) if isinstance(body, dict) and isinstance(body.get("jobs"), list) else None
            return site, r.status, n, self.clock() - t0

        t0 = self.clock()
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(calls) or 1) as ex:
            res = list(ex.map(one, calls))
        took = self.clock() - t0
        bad = [f"{s}:{st}" for s, st, n, _ in res if st != 200 or n is None]
        slow = max((d for *_, d in res), default=0.0)
        self.rec(
            "admin_list_concurrency",
            bool(calls) and not bad and took <= budget,
            f"{len(calls)} concurrent GET {path.split('?')[0]} ({', '.join(s for s, _ in targets)} x{rounds}): "
            f"{len(calls) - len(bad)}/{len(calls)} 200, burst {took:.1f}s, slowest {slow:.1f}s (budget {budget:.0f}s)"
            + (f"; not 200: {', '.join(bad[:10])}" if bad else ""),
        )

    def check_erase_route_guarded(self) -> None:
        """Negative security probes for POST /api/admin/candidates/erase (staff only). Per site:
        erase_refused_unauthenticated: no credentials, on the Worker host and the admin host (where they differ): 401/403
        or a 302/303 to the Cloudflare Access login = refused; 404 = route absent (safe, detail "absent"); 2xx, other 3xx,
        5xx or a network error fails. Every mode: it never authenticates, so it cannot write (read_only included).
        erase_refused_service_token (mode full only): with a same-origin Origin and a fresh Idempotency-Key (so the CSRF
        and idempotency gates pass), the smoke service token must get 403 {"error": "forbidden"} (the staff gate) or 404
        if absent; 403 with any other code (e.g. csrf) = "staff check not reached", fail; anything else fails.
        Header values are never logged."""
        body = json.dumps(ERASE_PROBE_BODY).encode()
        base_h = {"Content-Type": "application/json", "Accept": "application/json"}
        for site, worker in self.sites("worker_urls"):
            if not worker:
                self.rec(f"erase_refused_unauthenticated[{site}]", False, "no Worker host")
                continue
            hosts = list(dict.fromkeys([worker, self.admin_base(site, worker)]))
            outcomes = []
            for host in hosts:
                r = self.send("POST", host + ERASE_PATH, dict(base_h), body)
                loc = r.headers.get("location", "")
                if r.status in ERASE_ANON_REFUSED:
                    outcomes.append(("refused", f"{urlsplit(host).hostname} -> HTTP {r.status}"))
                elif r.status in (302, 303) and "cloudflareaccess" in (urlsplit(loc).hostname or ""):
                    outcomes.append(("refused", f"{urlsplit(host).hostname} -> HTTP {r.status} Access login"))
                elif r.status == 404:
                    outcomes.append(("absent", f"{urlsplit(host).hostname} -> HTTP 404 absent"))
                else:
                    outcomes.append(("bad", f"{urlsplit(host).hostname} -> HTTP {r.status}"))
            ok = all(o != "bad" for o, _ in outcomes)
            absent = all(o == "absent" for o, _ in outcomes)
            self.rec(
                f"erase_refused_unauthenticated[{site}]",
                ok,
                ("absent: " if ok and absent else "")
                + f"anonymous POST {ERASE_PATH}: " + "; ".join(d for _, d in outcomes)
                + ("" if ok else " (want 401/403/Access login/404)"),
            )
            if self.mode != "full":
                continue
            svc = self.access_headers()
            if svc is None:
                self.rec(f"erase_refused_service_token[{site}]", False, "GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET not set (required in full mode)")
                continue
            adm = self.admin_base(site, worker)
            # pass the CSRF and idempotency gates (same-origin Origin, a fresh UUID per call) so a 403 can only come from
            # the staff gate: auth.js refuses a service token off SERVICE_SCOPES and index.js admin() refuses
            # auth.kind != 'staff', both as err('forbidden', 403) = {"error": "forbidden"}. Still no confirm_token.
            h = {**svc, **base_h, "Origin": adm, "Idempotency-Key": str(uuid.uuid4())}
            r = self.send("POST", adm + ERASE_PATH, h, body)
            code = (r.json() or {}).get("error") if r.status == 403 and isinstance(r.json(), dict) else None
            where = f"service token POST {ERASE_PATH} on {urlsplit(adm).hostname} -> HTTP {r.status}"
            if r.status == 404:
                ok, detail = True, f"absent: {where}"
            elif r.status == 403 and code == ERASE_STAFF_ERROR:
                ok, detail = True, f"{where} error={code!r} (staff check)"
            elif r.status == 403:
                ok, detail = False, f"staff check not reached: {where} error={code!r} (want {ERASE_STAFF_ERROR!r})"
            else:
                ok, detail = False, f"{where} (want 403 error={ERASE_STAFF_ERROR!r}, or 404 absent)"
            self.rec(f"erase_refused_service_token[{site}]", ok, detail)

    # admin requests a Worker without Access must refuse: (name, method, path key, extra headers)
    FAIL_CLOSED_PROBES = (
        ("anon_console", "GET", "/admin/", {}),
        ("anon_api", "GET", "/api/admin/jobs", {}),
        ("forged_jwt", "GET", "/api/admin/jobs", {"Cf-Access-Jwt-Assertion": forged_access_jwt()}),
        ("anon_write", "POST", "/api/admin/jobs", {"Content-Type": "application/json"}),
        ("anon_smoke_hook", "POST", ACCOUNT_SMOKE_LINK, {"Content-Type": "application/json"}),
        ("anon_signups_export", "GET", SIGNUPS_EXPORT, {}),
    )
    FAIL_CLOSED_STATUSES = (401, 403, 503)

    def no_access_flow(self) -> None:
        """full_no_access: the admin write flow needs Cloudflare Access, which this environment's account does not
        have yet. It is recorded as SKIPPED (never passed), and every Worker host must refuse admin requests: no
        credential, a forged Access JWT, and service-token headers (dummy values), which without Access reach the
        Worker as plain headers and must not authenticate. A 2xx/3xx/404 or a network error fails the run.
        """

        self.rec(
            "write_flow",
            None,
            "SKIPPED-no-access: no Cloudflare Access on this account; admin create/close, job visibility, the API "
            "applies and the account sign-in flow did not run (promote needs --accept-no-access-staging)",
        )
        # a dummy service-token pair: the real one (another account's) is never sent to a host without Access
        svc = {
            "CF-Access-Client-Id": "smoke-probe.access",
            "CF-Access-Client-Secret": "not-a-secret",
        }
        for site, base in self.sites("worker_urls"):
            if not base:
                self.rec(f"admin_fail_closed[{site}]", False, "no Worker host")
                continue
            for name, method, path, extra in (*self.FAIL_CLOSED_PROBES, ("service_token", "GET", "/api/admin/jobs", svc)):
                h = {"Origin": base, **extra}
                r = self.get(base + path, h) if method == "GET" else self.send(method, base + path, h, b"{}")
                self.rec(
                    f"admin_fail_closed[{site}:{name}]",
                    r.status in self.FAIL_CLOSED_STATUSES,
                    f"{method} {path} -> HTTP {r.status} (want 401/403/503)",
                )

    def canary_flow(self) -> None:
        if self.access_headers() is None:
            self.rec(
                "canary",
                False,
                "--canary needs GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET",
            )
            return
        site, base = next(
            ((s, b) for s, b in self.sites("worker_urls") if b), (None, None)
        )
        origin = dict(self.sites("board_urls"))[site]
        body = {
            "title": f"[canary] release {self.sha[:12]}",
            "employer": "GreenJobs release canary",
            "location": "Dublin",
            "description": "Hidden release canary (draft, never public); closed by the same run.",
            "status": "draft",
            "apply_mode": "link",
            "apply_url": "https://example.com/canary",
            "sectors": ["Environmental science & consulting"],  # 1..5 taxonomy.json names (console contract)
        }
        r = self.admin("POST", base, self.p("admin_jobs"), body, "canary-create")
        jid = (r.json() or {}).get("id") if r.status in (200, 201) else None
        if not self.rec("canary_create", bool(jid), f"HTTP {r.status}"):
            return
        try:
            g = self.get(base + self.p("job_api", id=jid), {"Origin": origin})
            self.rec(
                "canary_hidden",
                g.status in (404, self.sc["closed_job_status"]),
                f"public HTTP {g.status}",
            )
        finally:
            c = self.admin(
                "POST", base, self.p("admin_close", id=jid), {}, "canary-close"
            )
            self.rec("canary_close", c.status == 200, f"HTTP {c.status}")

    # -- run

    def run(self) -> dict[str, Any]:
        if self.mode in ("full", "full_no_access") and self.kind == "production":
            raise ValueError(f"{self.mode} mode never runs against production")
        if self.mode == "full_no_access" and self.ec.get("access") not in NO_ACCESS_KINDS:
            raise ValueError(
                "full_no_access is only for an environment without Access (environments.json access = none / board_otp)"
            )
        self.check_health()
        self.check_apex_redirect()
        self.check_boards()
        self.check_headers()
        self.check_cache_policy()
        self.check_jobs_and_stats()
        self.check_job_pages()
        self.check_live_wiring()
        self.check_no_old_platform_links()
        self.check_alert_signup()
        self.check_browser()  # before write_flow: the per-IP apply limit (5 / 10 min) covers 2 browser + 1 CV + 2 API applies
        self.check_redirects()
        self.check_export()
        self.check_erase_route_guarded()  # negative only: anonymous every mode, service token in full
        if self.mode == "full":
            self.check_admin_list_concurrency()
            self.write_flow()
        elif self.mode == "full_no_access":
            self.rec("admin_list_concurrency", None, "SKIPPED-no-access: needs the Access service token (full mode)")
            self.no_access_flow()
        elif self.canary:
            self.canary_flow()
        failed = [c for c in self.checks if c["status"] == "fail"]
        # Hard gate (operator 7 Dec, failure c): in mode full a SKIP is a check that did not run, so the suite did
        # not pass. Only full_no_access (explicit operator approval at promote) and read_only may carry skips.
        skipped = [c for c in self.checks if c["status"] == "skip"]
        if self.mode == "full" and skipped:
            failed = failed + skipped
        return {
            "env": self.env,
            "mode": self.mode,
            "sha": self.sha,
            "status": "fail" if failed else "pass",
            "skipped": [c["name"] for c in skipped],
            "canary": self.canary,
            "checks": self.checks,
        }


def main(argv: list[str] | None = None) -> int:
    import os

    ap = argparse.ArgumentParser(description="GreenJobs post-deploy smoke tests")
    ap.add_argument("--env", required=True)
    ap.add_argument("--mode", choices=["full", "full_no_access", "read_only"], default=None)
    ap.add_argument("--sha", required=True)
    ap.add_argument(
        "--canary",
        action="store_true",
        help="production only: hidden draft job, closed at once",
    )
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--config", type=Path, default=HERE / "environments.json")
    args = ap.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    if args.env not in cfg["envs"]:
        print(f"unknown --env {args.env!r} (known: {', '.join(cfg['envs'])})", file=sys.stderr)
        return 2
    ec = cfg["envs"][args.env]
    mode = args.mode or ec["smoke_mode"]
    if str(ec.get("kind") or args.env) == "production" and mode != "read_only":
        print(
            "refusing: production smoke is read_only (use --canary for the hidden canary)",
            file=sys.stderr,
        )
        return 2
    if mode == "full_no_access" and ec.get("access") not in NO_ACCESS_KINDS:
        print(f"refusing: {args.env} has Access; full_no_access would skip checks it can run", file=sys.stderr)
        return 2
    secrets = {
        "access_client_id": os.environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", ""),
        "access_client_secret": os.environ.get(
            "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", ""
        ),
        "build_token": os.environ.get("GREENJOBS_SMOKE_BUILD_TOKEN", ""),
    }
    result = Smoke(
        cfg, args.env, mode, args.sha, secrets=secrets, canary=args.canary
    ).run()
    for c in result["checks"]:
        print(f"{c['status'].upper():4}  {c['name']:34} {c['detail']}")
    print(f"\nsmoke {args.env} ({mode}): {result['status'].upper()}")
    if mode == "full" and result.get("skipped"):
        print(f"FAIL: {len(result['skipped'])} SKIP(s) in mode full: {', '.join(result['skipped'])}", file=sys.stderr)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
