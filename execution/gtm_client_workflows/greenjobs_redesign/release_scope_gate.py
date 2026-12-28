"""GreenJobs release-scoped gate (operator 19 Dec 2026: "build that release-scoped gate").

The blocking verdict of a presentation release: the 7 client deliverables on every one of the 16 sector hosts, plus a
regression floor. The full 97-case acceptance matrix still runs and is reported unchanged; `judge` keeps every
provenance / integrity class of the maintenance gate blocking and lets only its acceptance-case classes be reported.

description: read-only HTTP (GET only, no redirects followed on staging, at most 5 on production) against an
  environment of deploy/environments.json; per host PASS / FAIL / BLOCKED per check; BLOCKED is never PASS.
inputs:
  run   --env staging-gj|production --sha <40-hex> --out <json> [--no-browser] [--console-baseline <json>]
        GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET (staging Access service token, sent only to the staging hosts)
        GJ_MATRIX_STAFF_SESSION_FILE / GJ_MATRIX_NONSTAFF_SESSION_FILE (optional; without them staff/non-staff is BLOCKED)
  judge --release <json> --maintenance <json> --sha <40-hex>
outputs: the JSON verdict file; exit 0 = PASS, 1 = FAIL or BLOCKED, 2 = bad input.
Never prints a secret: headers are not logged, errors carry only the exception type and the host/path.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENVS_PATH = HERE / "deploy" / "environments.json"
FORWARD_MAP = (
    ROOT
    / "deliverables"
    / "greenjobs_migration_2026-11-06"
    / "build"
    / "dns"
    / "network_forward_map.json"
)
CONSOLE_SCRIPT = HERE / "release_scope_console.mjs"
SHA40 = re.compile(r"^[0-9a-f]{40}$")

# The 7 deliverables, verbatim from release/2026-12-19-presentation-fixes (ff206728):
LINKEDIN = (
    "https://www.linkedin.com/company/365837"  # build_site.py:934 LINKEDIN_COMPANY
)
NETWORK_NEW = (
    "The specialist recruitment network dedicated to the environmental, sustainability and renewable "
    "energy sectors since 2008."
)  # _shell.html:88, 404root.html:65
NETWORK_OLD = "The GreenJobs Network of Websites"
BCORP_NOTE_NEW = (
    "B Corp Certification is a globally recognised benchmark for businesses that meet independently "
    "verified standards of social and environmental performance, accountability and transparency."
)  # build_site.py:2589
BCORP_NOTE_OLD = "B Corps are businesses independently certified"
BCORP_URL = "https://www.bcorporation.net/en-us/"  # build_site.py BCORP_URL
BCORP_ALT = "Certified B Corporation"  # build_site.py BCORP_ALT
FOOTER_TRADING = "Gaia Talent Ltd, trading as GreenJobs"  # _shell.html:94/97
FOOTER_COPY = re.compile(
    r"(©|&copy;|&#169;)\s*2008\s*(–|&ndash;|-)\s*20\d\d\s+Gaia Talent Ltd, trading as GreenJobs"
)
FOOTER_CONTACT = "Head Office: Ennis Digital Hub"  # _shell.html:94
NUNITO = re.compile(r"font-family\s*:\s*[\"']?Nunito[\"']?\s*,", re.I)  # styles.css

DELIVERABLE_CHECKS = (
    "linkedin",
    "bcorp_logo",
    "wording_network",
    "footer",
    "typography",
    "board_logo",
)
PASS, FAIL, BLOCKED, NA = "PASS", "FAIL", "BLOCKED", "N/A"
# Operator exception (Debanjan, 19 Dec: "Release the 7 changes without the sign-in tests ... But only and only after
# successful production release" the sign-in work follows). Set per run via the cd-staging `identity_exception` input.
# It applies ONLY to the 2 identity checks, ONLY when their session file is absent (a provided session still runs and
# can FAIL/BLOCK), never reads as PASS, and is listed in the report's `exceptions`.
EXCEPTED = "EXCEPTED"
IDENTITY_EXCEPTION_VAR = "GJ_RELEASE_IDENTITY_EXCEPTION"

# Allowlist (audit 19 Dec): the ONLY non-blocking maintenance problem is an out-of-scope acceptance case that failed
# and is not COVERED_BY_TEST (release_count_gate.py `[failed] <cid> <status> and not COVERED_BY_TEST: ...`). Every
# other class blocks, including `protection`, `unverifiable`, any `required:` / baseline safety case and unknown classes.
ACCEPTANCE_PROBLEM = re.compile(r"^\[failed\] [A-Za-z0-9][\w.-]* [A-Z_]+ and not COVERED_BY_TEST: ")
EXPECTED_HOSTS = 16
MAINT_MAX_AGE_H = 6  # the maintenance report is produced in the same job that judges it


def is_acceptance_problem(p) -> bool:
    return (
        isinstance(p, str)
        and bool(ACCEPTANCE_PROBLEM.match(p))
        and " required: " not in p
        and "baseline safety case" not in p
    )


# Operator exception for ONE release (Debanjan, 20 Dec 2026, twice, on the 10 cases below: "This release only covers
# cosmetic changes, not the above to Approve Staging and move to production"; 19 Dec: the never-built cases, the
# sign-in tests and J2-APPS-002 are fixed "only and only after successful production release"). It applies ONLY to this
# sha, ONLY to these case ids and ONLY while each has exactly the status it had in cd-staging run 50624197496; another
# status, a missing-sites gap or a baseline safety case still blocks. Never read as PASS: the judge prints EXCEPTED.
DEFERRED_SHA = "0257fcc43531ca6bdfcdde117d567376c73e78c5"
DEFERRED_CASES = {
    "J1-SIGNIN-007": "FAIL",
    "J1-SIGNIN-012": "FAIL",
    "J1-ACCOUNTS-007": "FAIL",
    "J1-PERM-001": "FAIL",
    "J2-APPS-002": "FAIL",
    "J1-COMPANY-004": "NOT-BUILT",
    "J1-ACCOUNTS-003": "NOT-BUILT",
    "J1-ACCOUNTS-004": "NOT-BUILT",
    "J1-ACCOUNTS-005": "NOT-BUILT",
    "J1-ACCOUNTS-006": "NOT-BUILT",
}
DEFERRED_PROBLEM = re.compile(r"\[failed\] ([A-Za-z0-9][\w.-]*) required: ([A-Z_-]+)")

# Second operator exception (Debanjan, 22 Dec 2026: "Extend exception"), for the candidate-erase release only. Six of
# the ten cases above were still open in cd-staging run 51011098404 on this sha, each in the status recorded here; the
# release (diff 0257fcc4..3e14b529) touches none of them. Same narrow rule: ONLY this sha, ONLY these six ids, ONLY in
# exactly this status. The other four cases of the first exception are NOT excepted here and block if they fail.
DEFERRED_ERASE_SHA = "3e14b529914f332073870449295acf7aa32cbe7b"
DEFERRED_ERASE_CASES = {
    "J1-SIGNIN-007": "FAIL",
    "J1-COMPANY-004": "NOT-BUILT",
    "J1-ACCOUNTS-003": "NOT-BUILT",
    "J1-ACCOUNTS-004": "NOT-BUILT",
    "J1-ACCOUNTS-005": "NOT-BUILT",
    "J1-ACCOUNTS-006": "NOT-BUILT",
}
DEFERRED_BY_SHA = {
    DEFERRED_SHA: DEFERRED_CASES,
    DEFERRED_ERASE_SHA: DEFERRED_ERASE_CASES,
}


def deferred_case(p, sha: str) -> str | None:
    """Case id when `p` is an operator-deferred case of exactly this sha in its recorded status, else None."""
    cases = DEFERRED_BY_SHA.get(sha) if isinstance(sha, str) else None
    if not cases or not isinstance(p, str):
        return None
    m = DEFERRED_PROBLEM.fullmatch(p)
    return m.group(1) if m and cases.get(m.group(1)) == m.group(2) else None


class Resp:
    def __init__(self, status: int, headers: dict, text: str, url: str = ""):
        self.status, self.headers, self.text, self.url = (
            status,
            {k.lower(): v for k, v in headers.items()},
            text,
            url,
        )


def _requests_get(url: str, headers: dict) -> Resp:
    import requests

    r = requests.get(url, headers=headers, timeout=30, allow_redirects=False)
    ctype = r.headers.get("content-type", "")
    return Resp(
        r.status_code, dict(r.headers), r.text if "image" not in ctype else "", url
    )


class Http:
    """GET-only client. The Access service token goes only to `access_hosts`; errors never carry headers."""

    def __init__(self, access: dict, access_hosts: set, transport=None):
        self.access, self.access_hosts = access, access_hosts
        self.transport = transport or _requests_get
        self.cache: dict[str, Resp] = {}

    def get(self, url: str) -> Resp:
        if url in self.cache:
            return self.cache[url]
        h = {"User-Agent": "greenjobs-release-scope-gate/1"}
        if (urlsplit(url).hostname or "") in self.access_hosts and self.access:
            h.update(self.access)
        try:
            r = self.transport(url, h)
        except Exception as e:  # network failure: BLOCKED upstream, type only
            u = urlsplit(url)
            r = Resp(0, {}, f"{type(e).__name__} on {u.hostname}{u.path}", url)
        self.cache[url] = r
        return r

    def follow(self, url: str, hops: int = 5) -> Resp:
        r = self.get(url)
        while (
            hops and r.status in (301, 302, 303, 307, 308) and r.headers.get("location")
        ):
            r = self.get(urljoin(url, r.headers["location"]))
            url, hops = r.url, hops - 1
        return r


def load_hosts() -> list[dict]:
    """[{host, board, target}] for the 16 sector hosts (8 domains, bare + www)."""
    out = []
    for d in json.loads(FORWARD_MAP.read_text(encoding="utf-8"))["domains"]:
        board = (parse_qs(urlsplit(d["target"]).query).get("board") or [""])[0]
        for h in d["hosts"]:
            out.append({"host": h, "board": board, "target": d["target"]})
    if len(out) != EXPECTED_HOSTS or len({o["host"] for o in out}) != EXPECTED_HOSTS:
        raise ValueError(
            f"forward map has {len(out)} host(s) ({len({o['host'] for o in out})} distinct), expected {EXPECTED_HOSTS}"
        )
    return out


def load_env(name: str) -> dict:
    envs = json.loads(ENVS_PATH.read_text(encoding="utf-8"))["envs"]
    if name not in envs:
        raise ValueError(f"unknown env {name!r}")
    return envs[name]


def res(status: str, detail: str = "") -> dict:
    return {"status": status, "detail": detail[:300]}


# ----------------------------------------------------------------------------------------------- pure checks (offline)


def check_linkedin(html: str) -> dict:
    hits = re.findall(r'href="(https?://(?:www\.)?linkedin\.com/company/[^"]*)"', html)
    ok = any(h.rstrip("/") == LINKEDIN for h in hits)
    return res(PASS if ok else FAIL, f"linkedin hrefs: {hits[:3] or 'none'}")


def check_bcorp_logo(html: str) -> dict:
    m = re.search(
        r'<a[^>]*class="[^"]*hdr__bcorp-link[^"]*"[^>]*>(.*?)</a>', html, re.S
    )
    if not m:
        return res(FAIL, "no header B Corp link (a.hdr__bcorp-link)")
    tag = m.group(0)
    if f'href="{BCORP_URL}"' not in tag:
        return res(FAIL, "B Corp link does not point at " + BCORP_URL)
    if "<img" not in m.group(1) or BCORP_ALT not in tag:
        return res(FAIL, f"B Corp link has no logo image with alt {BCORP_ALT!r}")
    return res(PASS, "header B Corp logo links to " + BCORP_URL)


def check_wording(html: str, new: str, old: str) -> dict:
    if old in html:
        return res(FAIL, f"old wording still present: {old!r}")
    if new not in html:
        return res(FAIL, f"new wording absent: {new[:60]!r}...")
    return res(PASS, "verbatim new wording present, old wording absent")


def check_footer(html: str) -> dict:
    miss = [
        n
        for n, ok in (
            ("copyright", bool(FOOTER_COPY.search(html))),
            ("trading name", FOOTER_TRADING in html),
            ("contacts", FOOTER_CONTACT in html),
        )
        if not ok
    ]
    return res(
        FAIL if miss else PASS,
        (
            f"missing: {miss}"
            if miss
            else "© 2008–<year> Gaia Talent Ltd, trading as GreenJobs + contacts"
        ),
    )


def stylesheets(html: str, base: str) -> list[str]:
    links = re.findall(r'<link[^>]*rel="stylesheet"[^>]*>', html)
    hrefs = [re.search(r'href="([^"]+)"', t) for t in links]
    return [urljoin(base, h.group(1)) for h in hrefs if h]


def check_typography(css_texts: list[str]) -> dict:
    if not css_texts:
        return res(BLOCKED, "no stylesheet fetched")
    ok = any(NUNITO.search(c) for c in css_texts)
    return res(
        PASS if ok else FAIL,
        (
            "font-family Nunito in the site stylesheet"
            if ok
            else "no font-family Nunito rule"
        ),
    )


def board_hash(js: str, board: str) -> str | None:
    m = re.search(
        rf"\b{re.escape(board)}\s*:\s*\[\s*'[^']+'\s*,\s*'([0-9a-f]{{8}})'", js
    )
    return m.group(1) if m else None


def main_js(html: str, base: str) -> str | None:
    m = re.search(r'<script[^>]*src="([^"]*main[^"]*\.js)"', html)
    return urljoin(base, m.group(1)) if m else None


def data_root(html: str) -> str:
    m = re.search(r'<body[^>]*data-root="([^"]*)"', html)
    return m.group(1) if m else "/"


def fingerprint(html: str, base: str) -> str:
    """The shared presentation: stylesheet set + header + footer markup (year and host-relative paths normalised)."""

    def blk(tag):
        m = re.search(rf"<{tag}\b.*?</{tag}>", html, re.S)
        return m.group(0) if m else ""

    css = sorted(urlsplit(u).path for u in stylesheets(html, base))
    raw = blk("header") + blk("footer")
    raw = re.sub(r"20\d\d", "Y", raw)
    raw = re.sub(r'data-board="[^"]*"|src="[^"]*assets/boards/[^"]*"', "", raw)
    return json.dumps([css, re.sub(r"\s+", " ", raw)])


def judge_same_presentation(fps: dict[str, str]) -> dict:
    if not fps:
        return res(BLOCKED, "no host page fetched")
    groups: dict[str, list[str]] = {}
    for h, f in fps.items():
        groups.setdefault(f, []).append(h)
    if len(groups) == 1:
        return res(PASS, f"{len(fps)} hosts render one presentation")
    sizes = sorted((len(v), v[:3]) for v in groups.values())
    return res(FAIL, f"{len(groups)} distinct presentations: {sizes}")


def overall(statuses: list[str]) -> str:
    if FAIL in statuses:
        return FAIL
    if BLOCKED in statuses:
        return BLOCKED
    return PASS


# ----------------------------------------------------------------------------------------------- live run


def host_page_url(env: dict, env_name: str, h: dict) -> str:
    """Staging: the forward target rebased onto the staging UK board. Production: the host itself (redirect followed)."""
    if env_name == "production":
        return f"https://{h['host']}/"
    t = urlsplit(h["target"])
    return (
        env["board_urls"]["uk"].rstrip("/")
        + t.path
        + ("?" + t.query if t.query else "")
    )


def check_host(
    http: Http, env: dict, env_name: str, h: dict
) -> tuple[dict, str | None]:
    url = host_page_url(env, env_name, h)
    r = http.follow(url) if env_name == "production" else http.get(url)
    checks: dict[str, dict] = {}
    if env_name == "production":
        checks["forward"] = res(
            PASS if r.url == h["target"] else FAIL, f"lands on {r.url or '-'}"
        )
    if r.status != 200:
        why = res(
            BLOCKED if r.status in (0, 401, 403) else FAIL,
            f"page HTTP {r.status} {r.text[:80] if r.status == 0 else ''}",
        )
        for c in DELIVERABLE_CHECKS:
            checks[c] = dict(why)
        return checks, None
    base = r.url or url
    html = r.text
    checks["linkedin"] = check_linkedin(html)
    checks["bcorp_logo"] = check_bcorp_logo(html)
    checks["wording_network"] = check_wording(html, NETWORK_NEW, NETWORK_OLD)
    checks["footer"] = check_footer(html)
    css = [
        x.text
        for x in (http.get(u) for u in stylesheets(html, base))
        if x.status == 200
    ]
    checks["typography"] = check_typography(css)
    js_url = main_js(html, base)
    jr = http.get(js_url) if js_url else None
    if not jr or jr.status != 200:
        checks["board_logo"] = res(
            BLOCKED if jr is None or jr.status in (0, 401, 403) else FAIL,
            "main.js not fetched",
        )
    else:
        hsh = board_hash(jr.text, h["board"])
        if not hsh:
            checks["board_logo"] = res(
                FAIL, f"main.js has no BOARDS entry for {h['board']}"
            )
        else:
            img = urljoin(
                base, data_root(html) + f"assets/boards/{h['board']}-{hsh}.jpg"
            )
            ir = http.get(img)
            ok = ir.status == 200 and ir.headers.get("content-type", "").startswith(
                "image/jpeg"
            )
            checks["board_logo"] = res(
                PASS if ok else FAIL,
                f"{urlsplit(img).path} HTTP {ir.status} {ir.headers.get('content-type', '')}",
            )
    return checks, fingerprint(html, base)


def site_checks(http: Http, env: dict) -> dict:
    """Edition-level: the B Corp note wording on each home page, key pages 200, the sign-in page loads."""
    out: dict[str, dict] = {}
    for ed, board in sorted(env["board_urls"].items()):
        b = board.rstrip("/")
        home = http.get(f"{b}/{ed}/")
        out[f"wording_bcorp_note[{ed}]"] = (
            check_wording(home.text, BCORP_NOTE_NEW, BCORP_NOTE_OLD)
            if home.status == 200
            else res(
                BLOCKED if home.status in (0, 401, 403) else FAIL,
                f"home HTTP {home.status}",
            )
        )
        for name, path in (
            ("home", f"/{ed}/"),
            ("jobs", f"/{ed}/jobs/"),
            ("health", "/api/health"),
        ):
            r = http.get(b + path)
            out[f"page_200[{ed}:{name}]"] = res(
                (
                    PASS
                    if r.status == 200
                    else (BLOCKED if r.status in (0, 401, 403) else FAIL)
                ),
                f"{path} HTTP {r.status}",
            )
        s = http.get(f"{b}/{ed}/account/")
        ok = s.status == 200 and 'action="' in s.text and "/account/sign-in" in s.text
        out[f"signin_page[{ed}]"] = res(
            PASS if ok else (BLOCKED if s.status in (0, 401, 403) else FAIL),
            f"/{ed}/account/ HTTP {s.status}{'' if ok else ', no sign-in form'}",
        )
    return out


def identity_checks(env_name: str, env: dict, environ=None) -> dict:
    """Staff 200 / non-staff 403 on the staff-only read, via matrix_signin.Ctx.identity. No session file = BLOCKED."""
    if env_name != "staging-gj":
        return {
            "staff_200": res(NA, "session files are staging-only"),
            "nonstaff_403": res(NA, "session files are staging-only"),
        }
    import matrix_signin as ms

    ident = ms.load_session_inputs(environ)
    out = {}
    for role, name in (("staff", "staff_200"), ("nonstaff", "nonstaff_403")):
        if role not in ident:
            reason = str((environ if environ is not None else os.environ).get(IDENTITY_EXCEPTION_VAR, "")).strip()
            if reason:
                out[name] = res(
                    EXCEPTED,
                    f"NOT RUN: {ms.SESSION_VARS[role]} not provided; operator exception: {reason[:300]}",
                )
            else:
                out[name] = res(BLOCKED, f"{ms.SESSION_VARS[role]} not provided")
            continue
        board = env["board_urls"]["uk"].rstrip("/")
        ctx = ms.Ctx(
            env=env_name,
            site="uk",
            board=board,
            net=ms.Net({}, set(), gap=0.5),
            run_id="release-scope",
            out_dir=Path("."),
            ident=ident,
        )
        try:
            ctx.identity(role)
            out[name] = res(
                PASS,
                "Worker answered "
                + ("200 measures" if role == "staff" else "403 forbidden"),
            )
        except ms.Blocked as e:
            out[name] = res(BLOCKED, ms.scrub(str(e)))
    return out


def norm_console(msg: str) -> str:
    return re.sub(r"https?://[^/\s]+", "", re.sub(r"\d+", "N", msg))[:200]


def judge_console(
    errors: dict[str, list[str]], baseline: dict[str, list[str]] | None
) -> dict:
    """New console errors = errors on a page not seen on the same path in the baseline (production) run."""
    new = {}
    for path, msgs in errors.items():
        seen = {norm_console(m) for m in (baseline or {}).get(path, [])}
        fresh = [m for m in msgs if norm_console(m) not in seen]
        if fresh:
            new[path] = fresh[:3]
    if new:
        return res(
            FAIL,
            f"new console errors{'' if baseline else ' (no baseline: every error counts)'}: {new}",
        )
    return res(PASS, f"no new console errors on {len(errors)} page(s)")


def console_run(
    urls: list[str], access: dict, access_hosts: set
) -> dict[str, list[str]]:
    """{path: [console error text]} via release_scope_console.mjs (Playwright). Raises RuntimeError when it cannot run."""
    spec = {"urls": urls, "access_hosts": sorted(access_hosts)}
    env = dict(os.environ)
    if access:  # handed over in the environment, never on argv or stdout
        env["GJ_RSG_ACCESS"] = json.dumps(access)
    try:
        p = subprocess.run(
            ["node", str(CONSOLE_SCRIPT)],
            input=json.dumps(spec),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(type(e).__name__) from e
    lines = [x for x in p.stdout.splitlines() if x.startswith("{")]
    out = json.loads(lines[-1]) if lines else {}
    if p.returncode != 0 or not isinstance(out.get("pages"), dict):
        raise RuntimeError(str(out.get("error") or f"exit {p.returncode}"))
    return {(urlsplit(u).path or "/") + ("?" + urlsplit(u).query if urlsplit(u).query else ""): v for u, v in out["pages"].items()}


def run(
    env_name: str,
    sha: str,
    http: Http,
    env: dict,
    hosts: list[dict],
    console=None,
    baseline=None,
    environ=None,
) -> dict:
    per_host, fps = {}, {}
    for h in hosts:
        checks, fp = check_host(http, env, env_name, h)
        per_host[h["host"]] = checks
        if fp is not None:
            fps[h["host"]] = fp
    sc = site_checks(http, env)
    deliverables = {"same_presentation": judge_same_presentation(fps)}
    deliverables.update(
        {
            k: v
            for k, v in sc.items()
            if k.startswith("wording_bcorp")
        }
    )
    floor = {
        k: v
        for k, v in sc.items()
        if not k.startswith("wording_bcorp")
    }
    floor.update(identity_checks(env_name, env, environ))
    if console is None:
        floor["console_errors"] = res(BLOCKED, "browser check not run")
    else:
        try:
            floor["console_errors"] = judge_console(console(), baseline)
        except RuntimeError as e:
            floor["console_errors"] = res(BLOCKED, f"browser did not run: {e}")
    statuses = [c["status"] for hc in per_host.values() for c in hc.values()]
    statuses += [c["status"] for c in deliverables.values()] + [
        c["status"] for c in floor.values()
    ]
    counts = {
        s: statuses.count(s) for s in (PASS, FAIL, BLOCKED, NA, EXCEPTED) if statuses.count(s)
    }
    exceptions = [
        {"check": k, "detail": v["detail"]} for k, v in floor.items() if v["status"] == EXCEPTED
    ]
    return {
        "gate": "greenjobs_release_scope",
        "sha": sha,
        "env": env_name,
        "verdict": overall(statuses),
        "counts": counts,
        "hosts": per_host,
        "deliverables": deliverables,
        "regression_floor": floor,
        "exceptions": exceptions,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


SCOPED_CASE_PROBLEM = re.compile(
    r"\[failed\] ([A-Za-z0-9][\w.-]*) required: (?:NOT_RUN|NOT-BUILT|EXPECTED-FAIL)(?: \(baseline safety case\))?"
)
SCOPED_PROTECTION = re.compile(r"\[protection\] ([A-Za-z0-9][\w.-]*) protection missing or not PASS: (\[.*\])")
SCOPED_PROT_ITEM = re.compile(r"staging case ([A-Za-z0-9][\w.-]*)=(?:NOT_RUN|NOT-BUILT|EXPECTED-FAIL|None)")


def _impact_gate():
    import importlib.util

    spec = importlib.util.spec_from_file_location("release_impact_gate", HERE / "release_impact_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def scoped_not_run(p, required: set[str]) -> str | None:
    """Scoped lane (operator 22 Dec 2026): the case id when maintenance problem `p` only says that a case OUTSIDE the
    release's required set was not judged PASS (it did not run), else None. A required case never matches; nor does a
    protection that fails for any reason but its staging case not having run. Printed NOT RUN, never PASS."""
    if not isinstance(p, str):
        return None
    m = SCOPED_CASE_PROBLEM.fullmatch(p)
    if m:
        return m.group(1) if m.group(1) not in required else None
    m = SCOPED_PROTECTION.fullmatch(p)
    if not m or m.group(1) in required:
        return None
    try:
        import ast

        items = ast.literal_eval(m.group(2))
    except (ValueError, SyntaxError):
        return None
    for it in items:
        im = SCOPED_PROT_ITEM.fullmatch(str(it))
        if not im or im.group(1) in required:
            return None
    return m.group(1) if items else None


def scoped_problems(scoped, plan, sha: str) -> tuple[list[str], set[str]]:
    """(why the scoped record cannot vouch for sha, its required ids). `plan` is the required set recomputed by the
    caller from baseline..sha with the pinned tooling; the record's own file list is never trusted over it."""
    try:
        why = _impact_gate().verify_scoped_record(scoped, sha)
    except Exception as e:  # noqa: BLE001 - fail closed on any judge fault
        return [f"scoped judge unavailable: {type(e).__name__}: {e}"], set()
    if not isinstance(plan, dict) or plan.get("gate") != "greenjobs_release_impact_plan" or not plan.get("ok"):
        why.append("no accepted scoped plan recomputed from baseline..sha with the pinned tooling")
    elif isinstance(scoped, dict):
        if sorted(plan.get("files") or []) != sorted(scoped.get("files") or []):
            why.append("record file list differs from the change set recomputed from baseline..sha")
        if sorted(plan.get("required_cases") or []) != sorted(scoped.get("required_cases") or []):
            why.append(f"record required set differs from the recomputed {plan.get('required_cases')}")
    req = set(scoped.get("required_cases") or []) if isinstance(scoped, dict) and not why else set()
    return why, req


def judge(
    release: dict, maintenance: dict, sha: str, gate_rc: int | None = None, scoped=None, scoped_plan=None,
    lane: str = "full",
) -> tuple[bool, list[str]]:
    """Blocking verdict: release-scope PASS for this sha AND no non-acceptance class in the maintenance report.

    lane "scoped": the scoped release-impact record (PASS, this sha, required set equal to the recomputed plan)
    replaces the release-scope report, and a maintenance problem that only says a case outside the required set did
    not run is not blocking. Every other class blocks exactly as in the full lane; a missing / failed / other-sha
    record blocks."""
    why = []
    required: set[str] = set()
    if lane == "scoped":
        sw, required = scoped_problems(scoped, scoped_plan, sha)
        why += [f"[scoped] {w}" for w in sw]
    elif lane != "full" or scoped is not None or scoped_plan is not None:
        why.append(f"[scoped] lane {lane!r} with a scoped record: refused")
    if lane == "scoped":
        pass
    elif (
        not isinstance(release, dict)
        or release.get("gate") != "greenjobs_release_scope"
    ):
        why.append("[missing] no release-scope gate report")
    else:
        if release.get("sha") != sha:
            why.append(
                f"[sha] release-scope report is for {str(release.get('sha'))[:12]!r}, not {sha[:12]}"
            )
        if release.get("verdict") != PASS:
            why.append(
                f"[release-scope] verdict {release.get('verdict')!r} (counts {release.get('counts')})"
            )
    if not isinstance(maintenance, dict) or not isinstance(
        maintenance.get("problems"), list
    ):
        why.append("[missing] no maintenance gate report")
    else:
        if maintenance.get("gate") != "staging_evidence_maintenance":
            why.append(f"[maintenance] report gate is {maintenance.get('gate')!r}")
        if maintenance.get("sha") != sha:
            why.append(
                f"[sha] maintenance report is for {str(maintenance.get('sha'))[:12]!r}, not {sha[:12]} (stale or other sha)"
            )
        try:
            ev = dt.datetime.fromisoformat(str(maintenance.get("evaluated_at")))
            if ev.tzinfo is None:
                raise ValueError
            age_h = (dt.datetime.now(dt.timezone.utc) - ev).total_seconds() / 3600
            if not -0.1 <= age_h <= MAINT_MAX_AGE_H:
                why.append(f"[stale] maintenance report evaluated {age_h:.1f}h ago (max {MAINT_MAX_AGE_H}h)")
        except ValueError:
            why.append("[stale] maintenance report has no parseable evaluated_at")
        problems = maintenance["problems"]
        if gate_rc not in (None, 0) and not problems:
            why.append(
                f"[maintenance:crash] maintenance gate exited {gate_rc} with no problems in its report"
            )
        for p in problems:
            if is_acceptance_problem(p) or deferred_case(p, sha):
                continue
            if lane == "scoped" and not why and scoped_not_run(p, required):
                continue
            why.append(_maintenance_reason(p))
    return not why, why


def _maintenance_reason(p) -> str:
    """judge()'s reason line for one maintenance problem."""
    p = str(p)
    cls = p[1 : p.index("]")] if p.startswith("[") and "]" in p else "unknown"
    return f"[maintenance:{cls}] {p.split('] ', 1)[-1]}"


def tolerated_reasons(plan, maintenance) -> set[str]:
    """Print labels only (28 Dec): judge()'s reason lines of a FAILED scoped judgement that a good record would have
    tolerated, i.e. a case outside the recomputed plan's required set that did not run. judge() still counts them and
    its verdict never reads this. Without an accepted plan the required set is unknown: nothing is labelled."""
    if not isinstance(plan, dict) or plan.get("gate") != "greenjobs_release_impact_plan" or not plan.get("ok"):
        return set()
    req = {str(c) for c in plan.get("required_cases") or []}
    problems = maintenance.get("problems") if isinstance(maintenance, dict) else None
    return {_maintenance_reason(p) for p in problems or [] if scoped_not_run(p, req)}


def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--env", required=True, choices=["staging-gj", "production"])
    r.add_argument("--sha", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--no-browser", action="store_true")
    r.add_argument(
        "--console-baseline",
        help="console_pages JSON of a production run ({path: [errors]})",
    )
    j = sub.add_parser("judge")
    j.add_argument("--release", default=None)
    j.add_argument("--lane", choices=["full", "scoped"], default="full")
    j.add_argument("--scoped", help="scoped lane: the release-impact record of this sha (replaces --release)")
    j.add_argument("--scoped-plan", help="scoped lane: the plan recomputed from baseline..sha with the pinned tooling")
    j.add_argument("--maintenance", required=True)
    j.add_argument("--sha", required=True)
    j.add_argument(
        "--maintenance-rc",
        type=int,
        default=None,
        help="exit code of the maintenance gate; non-zero with an empty problem list blocks (crash)",
    )
    a = ap.parse_args(argv)
    if not SHA40.match(a.sha):
        print("--sha must be a 40-hex commit", file=sys.stderr)
        return 2
    if a.cmd == "judge":

        def load(p):
            try:
                return json.loads(Path(p).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None

        if a.lane == "full" and not a.release:
            print("--release is required", file=sys.stderr)
            return 2
        sc = (load(a.scoped) if a.scoped else None, load(a.scoped_plan) if a.scoped_plan else None)
        ok, why = judge(
            load(a.release) if a.release else None,
            load(a.maintenance),
            a.sha,
            a.maintenance_rc,
            scoped=sc[0],
            scoped_plan=sc[1],
            lane=a.lane,
        )
        tolerated = tolerated_reasons(sc[1], load(a.maintenance)) if a.lane == "scoped" and not ok else set()
        for w in why:
            print(f"::warning::[tolerated] {w}" if w in tolerated else f"::error::{w}")
        if a.lane == "scoped" and ok:
            req = set(sc[0]["required_cases"])
            mm = load(a.maintenance)
            skipped = sorted({c for c in (scoped_not_run(p, req) for p in mm.get("problems") or []) if c})
            print(f"::warning::[NOT RUN, scoped lane, not passed] {len(skipped)} case(s) outside the required set: {skipped}")
            print(f"scoped lane: required and PASS {sorted(req)}")
        rel = load(a.release) if a.release else None
        for x in (rel or {}).get("exceptions", []) if isinstance(rel, dict) else []:
            print(f"::warning::[EXCEPTED, not run] {x.get('check')}: {x.get('detail')}")
        mnt = load(a.maintenance)
        for p in (mnt.get("problems") or []) if isinstance(mnt, dict) else []:
            if deferred_case(p, a.sha):
                print(f"::warning::[EXCEPTED, operator-deferred for {a.sha[:12]} only, not passed] {p}")
        print("release-scope judge:", "PASS" if ok else f"FAIL ({len(why)} blocking)")
        return 0 if ok else 1
    env = load_env(a.env)
    access_hosts = (
        {urlsplit(u).hostname for u in env["board_urls"].values()}
        if a.env == "staging-gj"
        else set()
    )
    cid, sec = os.environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", ""), os.environ.get(
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", ""
    )
    access = (
        {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec}
        if cid and sec and access_hosts
        else {}
    )
    http = Http(access, access_hosts)
    try:
        hosts = load_hosts()
    except (OSError, ValueError, KeyError) as e:
        print(f"::error::[hosts] BLOCKED: {e}")
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(
            json.dumps({"gate": "greenjobs_release_scope", "sha": a.sha, "env": a.env,
                        "verdict": BLOCKED, "detail": f"hosts: {e}"}) + "\n",
            encoding="utf-8",
        )
        return 1
    baseline = None
    if a.console_baseline:
        try:
            baseline = json.loads(
                Path(a.console_baseline).read_text(encoding="utf-8")
            ).get("console_pages")
        except (OSError, ValueError, AttributeError):
            baseline = None
    pages = sorted(
        {host_page_url(env, a.env, h) for h in hosts}
        | {
            f"{b.rstrip('/')}/{ed}/{p}"
            for ed, b in env["board_urls"].items()
            for p in ("", "jobs/", "account/")
        }
    )
    captured: dict = {}

    def console():
        captured.update(console_run(pages, access, access_hosts))
        return captured

    rep = run(
        a.env, a.sha, http, env, hosts, None if a.no_browser else console, baseline
    )
    rep["console_pages"] = captured
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(f"release-scope {a.env} {a.sha[:12]}: {rep['verdict']} {rep['counts']}")
    for host, checks in rep["hosts"].items():
        for name, c in checks.items():
            if c["status"] != PASS:
                print(f"  {host} {name}: {c['status']} {c['detail']}")
    for name, c in {**rep["deliverables"], **rep["regression_floor"]}.items():
        if c["status"] not in (PASS, NA):
            print(f"  {name}: {c['status']} {c['detail']}")
    return 0 if rep["verdict"] == PASS else 1


if __name__ == "__main__":
    sys.exit(_cli())
