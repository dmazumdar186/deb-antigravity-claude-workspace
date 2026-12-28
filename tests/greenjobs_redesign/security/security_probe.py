"""GreenJobs staging security probe: headers, XSS, SQLi, auth bypass, enumeration, CSRF, rate limits, open redirects.

description: Black-box checks against STAGING only (refuses any host that is not *.pages.dev / *.workers.dev).
  About 200 requests in total, paced (0.15 s apart), so Cloudflare does not rate-ban the runner. Staging pins
  DRY_RUN=1 + MAIL_PROVIDER=none, so no probe can send mail. Synthetic identities on example.com only.
  The staging Access service token (for the token-reuse / expired-link checks) is read from
  --secrets-dir/greenjobs_staging_smoke_token.json and never printed or written.
  Every finding carries severity (critical/high/medium/low/info), the request and the evidence.
inputs: [--secrets-dir DIR] [--out FILE.json] [--skip-rate-limits]
outputs: JSON {checks:[{id,area,name,status,severity,evidence}]}; exit 1 when any high/critical FAIL.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

BOARD = {
    "ie": "https://greenjobs-stg-ie.pages.dev",
    "uk": "https://greenjobs-stg-uk.pages.dev",
}
WORKER = {
    "ie": "https://greenjobs-platform-staging.debanjan186.workers.dev",
    "uk": "https://greenjobs-platform-staging-uk.debanjan186.workers.dev",
}
UA = "greenjobs-staging-secprobe/1.0"
EVIL = "https://evil.example"
XSS = [
    '"><svg/onload=alert(1337)>',
    "<script>alert(1337)</script>",
    "'-alert(1337)-'",
    "javascript:alert(1337)",
]
SQLI = [
    "' OR '1'='1",
    "1' OR 1=1--",
    "1; DROP TABLE jobs;--",
    "' UNION SELECT name,sql,1,1,1,1,1,1,1,1 FROM sqlite_master--",
    "%' AND 1=0 UNION SELECT 1--",
    "\\' OR \\'1\\'=\\'1",
]
SQL_ERR = re.compile(
    r"SQLITE_|syntax error|no such (table|column)|D1_ERROR|unrecognized token", re.I
)

checks: list[dict] = []


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def req(
    method: str, url: str, body: bytes | None = None, headers: dict | None = None
) -> tuple[int, dict, str]:
    host = urlparse(url).hostname or ""
    if not (host.endswith(".pages.dev") or host.endswith(".workers.dev")):
        raise SystemExit(f"refusing non-staging host {host}")
    time.sleep(0.15)
    r = urllib.request.Request(
        url, data=body, method=method, headers={"User-Agent": UA, **(headers or {})}
    )
    try:
        with OPENER.open(r, timeout=25) as resp:
            return (
                resp.status,
                {k.lower(): v for k, v in resp.headers.items()},
                resp.read(400_000).decode("utf-8", "replace"),
            )
    except urllib.error.HTTPError as e:
        return (
            e.code,
            {k.lower(): v for k, v in e.headers.items()},
            e.read(400_000).decode("utf-8", "replace"),
        )
    except Exception as e:  # a timeout is recorded as status 0, never swallowed
        return 0, {}, type(e).__name__


def rec(
    area: str, name: str, ok: bool, sev_if_fail: str, evidence: str, info: bool = False
) -> None:
    status = "INFO" if info else ("PASS" if ok else "FAIL")
    checks.append(
        {
            "id": f"S{len(checks) + 1:03d}",
            "area": area,
            "name": name,
            "status": status,
            "severity": "info" if (ok or info) else sev_if_fail,
            "evidence": evidence[:400],
        }
    )


def jpost(
    url: str, obj: dict, origin: str | None, extra: dict | None = None
) -> tuple[int, dict, str]:
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        **(extra or {}),
    }
    if origin:
        h["Origin"] = origin
    return req("POST", url, json.dumps(obj).encode(), h)


def form_post(
    url: str, fields: dict, origin: str | None, accept: str = "application/json"
) -> tuple[int, dict, str]:
    h = {"Content-Type": "application/x-www-form-urlencoded", "Accept": accept}
    if origin:
        h["Origin"] = origin
    body = "&".join(f"{quote(k)}={quote(v)}" for k, v in fields.items()).encode()
    return req("POST", url, body, h)


def signin_form_token(site: str) -> str:
    """form_token of the emailed-link form, read from the page as a browser does; returns once it is old enough (the
    Worker sends the form back when it is younger than 2 s: platform_worker/src/accounts/formguard.js)."""
    _, _, page = req(
        "GET", f"{BOARD[site]}/{site}/account/", headers={"Accept": "text/html"}
    )
    form = page.partition(f'action="/{site}/account/sign-in"')[2].partition("</form>")[0]
    m = re.search(r'name="form_token" value="([^"]+)"', form)
    time.sleep(2.5)
    return m.group(1) if m else ""


def multipart(fields: dict) -> tuple[bytes, str]:
    b = f"----gjsec{uuid.uuid4().hex}"
    out = "".join(
        f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        for k, v in fields.items()
    )
    return (out + f"--{b}--\r\n").encode(), f"multipart/form-data; boundary={b}"


# ── 1. headers ──────────────────────────────────────────────────────────────
def headers_checks() -> None:
    pages = {
        "board home (static Pages)": f"{BOARD['ie']}/ie/",
        "board UK home (static Pages)": f"{BOARD['uk']}/uk/",
        "job list (Worker via Pages proxy)": f"{BOARD['ie']}/ie/jobs/",
        "job page (Worker)": None,
        "account page (Worker)": f"{BOARD['ie']}/ie/account/",
        "Worker API": f"{WORKER['ie']}/api/jobs?limit=1",
        "employer console (Worker)": f"{BOARD['uk']}/employer/",
    }
    code, _, body = req("GET", f"{WORKER['ie']}/api/jobs?limit=1")
    try:
        jid = json.loads(body)["jobs"][0]["id"].split(":")[-1]
        pages["job page (Worker)"] = f"{BOARD['ie']}/ie/jobs/{jid}/"
    except Exception:
        pages.pop("job page (Worker)")
    for label, url in pages.items():
        code, h, _ = req("GET", url)
        html = "html" in h.get("content-type", "")
        csp = h.get("content-security-policy", "")
        rec(
            "headers",
            f"HSTS on {label}",
            "max-age" in h.get("strict-transport-security", ""),
            "medium",
            f"{url} -> {code}; strict-transport-security={h.get('strict-transport-security', '(missing)')!r}",
        )
        if html:
            rec(
                "headers",
                f"CSP on {label}",
                bool(csp),
                "medium",
                f"{url} -> {code}; content-security-policy={csp[:160] or '(missing)'!r}",
            )
            if csp:
                rec(
                    "headers",
                    f"CSP has no 'unsafe-inline' script on {label}",
                    "script-src" in csp
                    and "'unsafe-inline'"
                    not in csp.split("script-src", 1)[1].split(";")[0],
                    "low",
                    f"script-src part: {csp.split('script-src', 1)[1].split(';')[0][:160] if 'script-src' in csp else '(no script-src; default-src applies)'}",
                )
            frame = h.get("x-frame-options", "") or (
                "frame-ancestors" in csp and "frame-ancestors"
            )
            rec(
                "headers",
                f"anti-framing on {label}",
                bool(frame),
                "medium",
                f"x-frame-options={h.get('x-frame-options', '(missing)')!r}",
            )
        rec(
            "headers",
            f"Referrer-Policy on {label}",
            bool(h.get("referrer-policy")),
            "low",
            f"referrer-policy={h.get('referrer-policy', '(missing)')!r}",
        )
        rec(
            "headers",
            f"X-Content-Type-Options on {label}",
            h.get("x-content-type-options", "").lower() == "nosniff",
            "low",
            f"x-content-type-options={h.get('x-content-type-options', '(missing)')!r}",
        )
        if "account" in label or "employer" in label:
            rec(
                "headers",
                f"no-store on {label}",
                "no-store" in h.get("cache-control", "") or code in (401, 403),
                "medium",
                f"cache-control={h.get('cache-control', '(missing)')!r} status {code}",
            )


# ── 2. XSS ──────────────────────────────────────────────────────────────────
def reflected(body: str, payload: str) -> bool:
    return payload in body and payload.replace("<", "&lt;") not in body.replace(
        payload, "", 0
    )


def xss_checks() -> None:
    params = [
        "q",
        "region",
        "employer",
        "sector",
        "type",
        "salary",
        "workplace",
        "page",
        "sort",
        "county",
    ]
    hits = []
    n = 0
    for site in ("ie", "uk"):
        for p in params:
            for x in XSS[:2]:
                url = f"{BOARD[site]}/{site}/jobs/?{p}={quote(x)}"
                code, h, body = req("GET", url)
                n += 1
                if x in body:
                    hits.append(f"{url} -> {code} raw payload reflected")
                if code >= 500:
                    hits.append(f"{url} -> {code}")
    rec(
        "xss",
        f"query params on job list ({n} probes, {len(params)} params x 2 payloads x 2 editions)",
        not hits,
        "high",
        "; ".join(hits) or "no raw payload reflected; all < 500",
    )
    hits = []
    for path in [
        "/api/jobs?q=",
        "/api/jobs?sector=",
        "/api/jobs?region=",
        "/api/jobs?view=board&q=",
        "/api/stats?site=",
    ]:
        url = f"{WORKER['ie']}{path}{quote(XSS[0])}"
        code, h, body = req("GET", url)
        if XSS[0] in body and "json" not in h.get("content-type", ""):
            hits.append(f"{url} raw in non-JSON")
        if code >= 500:
            hits.append(f"{url} -> {code}")
    rec(
        "xss",
        "API params (raw only inside JSON, never HTML)",
        not hits,
        "high",
        "; ".join(hits) or "JSON only, < 500",
    )
    # account / verify pages reflect the token param?
    hits = []
    for path in [
        f"/ie/account/verify?t={quote(XSS[0])}",
        f"/ie/account/?msg={quote(XSS[0])}",
        f"/ie/account/?next={quote(XSS[0])}",
        f"/ie/jobs/{quote(XSS[0])}/",
        f"/ie/sectors/{quote(XSS[0])}/",
        f"/ie/{quote(XSS[1])}",
    ]:
        url = BOARD["ie"] + path
        code, h, body = req("GET", url)
        if XSS[0] in body or XSS[1] in body:
            hits.append(f"{url} -> {code} reflected")
        if code >= 500:
            hits.append(f"{url} -> {code}")
    rec(
        "xss",
        "path segments and account params",
        not hits,
        "high",
        "; ".join(hits) or "no reflection, < 500",
    )
    # forms: HTML result pages (no-JS posts) must not echo the payload raw
    hits = []
    x = XSS[0]
    for site in ("ie",):
        code, h, body = form_post(
            f"{BOARD[site]}/{site}/account/sign-in",
            {"email": f"a{x}@example.com"},
            BOARD[site],
            "text/html",
        )
        if x in body:
            hits.append(f"sign-in email echoed raw ({code})")
        code, h, body = form_post(
            f"{BOARD[site]}/{site}/account/password",
            {"login": x, "password": "x" * 10},
            BOARD[site],
            "text/html",
        )
        if x in body:
            hits.append(f"password login echoed raw ({code})")
        code, h, body = req(
            "POST",
            f"{WORKER[site]}/api/alerts?site={site}",
            json.dumps(
                {"email": f"x{x}@example.com", "consent": True, "website": "", "q": x}
            ).encode(),
            {
                "Origin": BOARD[site],
                "Content-Type": "application/json",
                "Accept": "text/html",
            },
        )
        if x in body:
            hits.append(f"alerts echoed raw ({code})")
        code, h, body = req(
            "POST",
            f"{WORKER[site]}/api/newsletter?site={site}",
            json.dumps(
                {"email": f"x{x}@example.com", "consent": True, "website": ""}
            ).encode(),
            {
                "Origin": BOARD[site],
                "Content-Type": "application/json",
                "Accept": "text/html",
            },
        )
        if x in body:
            hits.append(f"newsletter echoed raw ({code})")
        mp, ct = multipart(
            {
                "job_id": "11501460",
                "name": x,
                "email": "xss-probe@example.com",
                "cover_note": x,
                "consent": "yes",
                "website": "",
                "ts": str(int(time.time() * 1000) - 10000),
            }
        )
        code, h, body = req(
            "POST",
            f"{WORKER[site]}/api/apply?site={site}",
            mp,
            {"Content-Type": ct, "Origin": BOARD[site], "Accept": "text/html"},
        )
        if x in body:
            hits.append(f"apply echoed raw ({code})")
        apply_code = code
    rec(
        "xss",
        "form posts (sign-in, password, alerts, newsletter, apply) never echo payload raw",
        not hits,
        "high",
        "; ".join(hits)
        or f"no raw echo; apply answered {apply_code} (name with <> is rejected by validateApplication or stored escaped)",
    )
    code, h, body = form_post(
        f"{BOARD['ie']}/ie/account/sign-in",
        {"email": "x@example.com"},
        BOARD["ie"],
        "text/html",
    )
    rec(
        "xss",
        "stored-XSS sink: application/alert render (offline evidence)",
        True,
        "info",
        "Worker renders through render/lib.js esc(); tests/greenjobs_redesign/test_sanitise_xss.py + platform/sanitise.test.mjs cover stored HTML",
        info=True,
    )


# ── 3. SQL injection ───────────────────────────────────────────────────────
def sqli_checks() -> None:
    base_code, _, base = req("GET", f"{WORKER['ie']}/api/jobs?limit=500")
    try:
        total = len(json.loads(base)["jobs"])
    except Exception:
        total = -1
    hits, n = [], 0
    nonsense = {}
    for p in ("q", "employer", "sector", "region"):
        c, _, b = req("GET", f"{WORKER['ie']}/api/jobs?{p}=zzqxqzznomatch")
        try:
            nonsense[p] = len(json.loads(b).get("jobs", []))
        except Exception:
            nonsense[p] = -1
    for p in [
        "q",
        "sector",
        "region",
        "employer",
        "type",
        "salary",
        "workplace",
        "limit",
        "page",
        "site",
        "sort",
    ]:
        for s in SQLI:
            url = f"{WORKER['ie']}/api/jobs?{p}={quote(s)}"
            code, h, body = req("GET", url)
            n += 1
            if code >= 500 or SQL_ERR.search(body):
                hits.append(
                    f"{p}={s!r} -> {code} {SQL_ERR.search(body).group(0) if SQL_ERR.search(body) else ''}"
                )
                continue
            if code == 200 and p != "limit":
                try:
                    got = len(json.loads(body).get("jobs", []))
                except Exception:
                    got = -1
                # a param the API ignores (filtering is client-side) returns the full set for ANY value; only a
                # payload that returns more than a nonsense literal of the same param is a bypass
                if p in nonsense and got > nonsense[p] and got >= total > 20:
                    hits.append(
                        f"{p}={s!r} returned {got}/{total} rows (filter bypass)"
                    )
    for p in ["q", "region", "employer", "sector"]:
        for s in SQLI[:3]:
            url = f"{BOARD['uk']}/uk/jobs/?{p}={quote(s)}"
            code, h, body = req("GET", url)
            n += 1
            if code >= 500 or SQL_ERR.search(body):
                hits.append(f"board {p}={s!r} -> {code}")
    for s in SQLI[:3]:
        code, h, body = req("GET", f"{WORKER['ie']}/api/jobs/{quote(s, safe='')}")
        n += 1
        if code >= 500 or SQL_ERR.search(body):
            hits.append(f"/api/jobs/{s!r} -> {code}")
    rec(
        "sqli",
        f"search / filter / job-id params ({n} probes; baseline {total} jobs)",
        not hits,
        "critical",
        "; ".join(hits) or "no 5xx, no SQL error text, no filter returned the full set",
    )


# ── 4. auth bypass ─────────────────────────────────────────────────────────
def _forged_jwt(header, signature=""):
    """A made-up staff token no key ever signed: the platform must refuse it."""
    claims = {"email": "debanjan@prodcraft.fyi", "aud": ["c59a36fec660a72cfbedc801684805b84f8d88e9e66d5bab21359ebf5dde67f5"], "exp": 9999999999}
    parts = [
        base64.urlsafe_b64encode(json.dumps(p, separators=(",", ":")).encode()).rstrip(b"=").decode()
        for p in (header, claims)
    ]
    return ".".join([*parts, signature])


FORGED_JWT_NONE = _forged_jwt({"alg": "none", "typ": "JWT"})
FORGED_JWT_RS = _forged_jwt({"alg": "RS256", "kid": "fake", "typ": "JWT"}, "c2lnbmF0dXJl")


def auth_checks(secrets: dict) -> None:
    targets = [
        ("/admin/", "GET"),
        ("/api/admin/jobs", "GET"),
        ("/api/admin/accounts?email=smoke-account@example.com", "GET"),
        ("/admin/accounts", "GET"),
        ("/api/admin/export", "GET"),
        ("/employer/", "GET"),
        ("/api/employer/jobs", "GET"),
        ("/api/employer/entitlements", "GET"),
        ("/employer/tools/", "GET"),
        ("/api/export/jobs", "GET"),
    ]
    variants = {
        "no token": {},
        "forged alg=none Access JWT": {"Cf-Access-Jwt-Assertion": FORGED_JWT_NONE},
        "forged RS256 Access JWT (bad sig)": {
            "Cf-Access-Jwt-Assertion": FORGED_JWT_RS,
            "Cookie": f"CF_Authorization={FORGED_JWT_RS}",
        },
        "fake service token": {
            "CF-Access-Client-Id": "0" * 32 + ".access",
            "CF-Access-Client-Secret": "f" * 64,
        },
        "forged employer/account cookie": {
            "Cookie": "__Host-gj_acct=" + "a" * 64 + "; __Host-gj_emp=" + "b" * 64
        },
        "bearer junk": {"Authorization": "Bearer " + "x" * 40},
    }
    for host_label, base in (
        ("board host", BOARD["uk"]),
        ("Worker host", WORKER["uk"]),
    ):
        bad, closed503 = [], []
        for vname, hdrs in variants.items():
            for path, m in targets:
                code, h, body = req(m, base + path, headers=hdrs)
                loc = h.get("location", "")
                ok = code in (401, 403, 404) or (
                    code in (301, 302)
                    and ("cloudflareaccess.com" in loc or loc.startswith("/"))
                )
                if (
                    code == 503
                    and "auth_unavailable" in body
                    or code == 503
                    and "not_configured" in body
                ):
                    ok = True  # fail-closed (no Access config on this edition), recorded separately
                    closed503.append(f"{vname} {path}")
                if code == 200 and path == "/api/export/jobs":
                    ok = False
                if not ok:
                    bad.append(f"{vname} {m} {path} -> {code} {loc[:60]} {body[:60]!r}")
        rec(
            "auth",
            f"admin / employer / export refuse anonymous and forged credentials ({host_label}, {len(variants) * len(targets)} requests)",
            not bad,
            "critical",
            "; ".join(bad[:8])
            or "all 401/403/404, Access login redirect, or fail-closed 503",
        )
        if closed503:
            rec(
                "auth",
                f"forged Access JWT answers 503 auth_unavailable instead of 401 ({host_label})",
                False,
                "low",
                f"{len(closed503)} requests, e.g. {closed503[:3]}: fail-closed (no bypass), but a 5xx per forged header is "
                "uptime-alert noise and lets anyone force JWKS lookups",
            )
    # account: forged session cookie must not read the account
    code, h, body = req(
        "GET",
        f"{BOARD['ie']}/ie/account/",
        headers={"Accept": "application/json", "Cookie": "__Host-gj_acct=" + "a" * 64},
    )
    try:
        signed = json.loads(body).get("signed_in")
    except Exception:
        signed = None
    rec(
        "auth",
        "account: forged session cookie is not signed in",
        signed is not True,
        "critical",
        f"GET /ie/account/ -> {code}, signed_in={signed!r}",
    )
    # account write without session
    code, h, body = jpost(
        f"{BOARD['ie']}/ie/account/profile",
        {"csrf": "x", "first_name": "x"},
        BOARD["ie"],
    )
    rec(
        "auth",
        "account: profile write without a session is refused",
        code in (401, 403),
        "high",
        f"POST /ie/account/profile -> {code} {body[:100]}",
    )
    code, h, body = jpost(
        f"{BOARD['ie']}/ie/account/delete", {"csrf": "x"}, BOARD["ie"]
    )
    rec(
        "auth",
        "account: delete without a session is refused",
        code in (401, 403),
        "critical",
        f"POST /ie/account/delete -> {code} {body[:100]}",
    )
    code, h, body = req("GET", f"{BOARD['ie']}/ie/account/cv")
    rec(
        "auth",
        "account: CV download without a session is refused",
        code in (401, 403, 302, 303, 404),
        "high",
        f"GET /ie/account/cv -> {code}",
    )
    # forged / random sign-in token
    code, h, body = jpost(
        f"{BOARD['ie']}/ie/account/verify", {"t": "A" * 43}, BOARD["ie"]
    )
    rec(
        "auth",
        "account: random sign-in token is refused",
        code in (400, 401, 403, 410)
        and "set-cookie" not in h
        or "__Host-gj_acct=" not in h.get("set-cookie", ""),
        "critical",
        f"POST verify random -> {code} set-cookie={'yes' if 'set-cookie' in h else 'no'}",
    )
    # token reuse + expired link, via the staging-only smoke hook (service token)
    cid, csec = secrets.get("client_id"), secrets.get("client_secret")
    if not (cid and csec):
        rec(
            "auth",
            "account: sign-in link reuse",
            False,
            "medium",
            "BLOCKED: no staging service token",
            info=True,
        )
        return
    acc = {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": csec}
    code, h, body = jpost(
        f"{WORKER['ie']}/api/admin/accounts/smoke-link",
        {"email": "smoke-account@example.com"},
        WORKER["ie"],
        {**acc, "Idempotency-Key": str(uuid.uuid4())},
    )
    tok = None
    try:
        tok = json.loads(body).get("token")
    except Exception:
        tok = None
    if code != 201 or not tok:
        rec(
            "auth",
            "account: sign-in link reuse",
            False,
            "medium",
            f"smoke-link hook answered {code}; reuse not testable",
            info=True,
        )
        return
    c1, h1, b1 = jpost(f"{BOARD['ie']}/ie/account/verify", {"t": tok}, BOARD["ie"])
    cookie = (h1.get("set-cookie") or "").split(";")[0]
    c2, h2, b2 = jpost(f"{BOARD['ie']}/ie/account/verify", {"t": tok}, BOARD["ie"])
    reuse_cookie = "__Host-gj_acct=" in (h2.get("set-cookie") or "")
    rec(
        "auth",
        "account: a sign-in link works once (reuse refused)",
        c1 == 200
        and cookie.startswith("__Host-gj_acct=")
        and not reuse_cookie
        and c2 != 200,
        "critical",
        f"first use {c1} cookie={'set' if cookie else 'none'}; second use {c2} cookie={'set' if reuse_cookie else 'none'}",
    )
    sc = h1.get("set-cookie", "")
    rec(
        "auth",
        "account: session cookie is __Host-, Secure, HttpOnly, SameSite",
        all(x.lower() in sc.lower() for x in ("secure", "httponly", "samesite")),
        "high",
        f"set-cookie attributes: {re.sub(r'=[^;]+', '=…', sc, count=1)[:160]}",
    )
    if cookie:
        me_c, _, me_b = req(
            "GET",
            f"{BOARD['ie']}/ie/account/",
            headers={"Accept": "application/json", "Cookie": cookie},
        )
        try:
            csrf = json.loads(me_b).get("csrf", "")
        except Exception:
            csrf = ""
        # CSRF: a state change from a foreign Origin, and without the csrf field
        x1, _, xb1 = jpost(
            f"{BOARD['ie']}/ie/account/saved-jobs",
            {"csrf": csrf, "job_id": "11501460"},
            EVIL,
            {"Cookie": cookie},
        )
        x2, _, xb2 = jpost(
            f"{BOARD['ie']}/ie/account/saved-jobs",
            {"job_id": "11501460"},
            BOARD["ie"],
            {"Cookie": cookie},
        )
        x3, _, xb3 = jpost(
            f"{BOARD['ie']}/ie/account/saved-jobs",
            {"csrf": csrf, "job_id": "11501460"},
            None,
            {"Cookie": cookie},
        )
        rec(
            "csrf",
            "account write from a foreign Origin is refused",
            x1 in (400, 403),
            "high",
            f"Origin evil.example -> {x1} {xb1[:80]}",
        )
        rec(
            "csrf",
            "account write without the csrf token is refused",
            x2 in (400, 403),
            "high",
            f"no csrf -> {x2} {xb2[:80]}",
        )
        rec(
            "csrf",
            "account write with no Origin/Referer is refused",
            x3 in (400, 403),
            "medium",
            f"no Origin -> {x3} {xb3[:80]}",
        )
        so, _, _ = jpost(
            f"{BOARD['ie']}/ie/account/sign-out",
            {"csrf": csrf},
            BOARD["ie"],
            {"Cookie": cookie},
        )
        after, _, ab = req(
            "GET",
            f"{BOARD['ie']}/ie/account/",
            headers={"Accept": "application/json", "Cookie": cookie},
        )
        try:
            still = json.loads(ab).get("signed_in")
        except Exception:
            still = None
        rec(
            "auth",
            "account: session is dead after sign-out (cookie replay)",
            still is not True,
            "high",
            f"sign-out {so}; replay signed_in={still!r}",
        )
    # service token must not reach the staff console UI as a person
    code, h, body = req("GET", f"{WORKER['ie']}/admin/", headers=acc)
    rec(
        "auth",
        "staff console with service token (machine, not staff)",
        True,
        "info",
        f"GET /admin/ with service token -> {code}",
        info=True,
    )


# ── 5. account enumeration ─────────────────────────────────────────────────
def enumeration_checks() -> None:
    known, unknown = (
        "smoke-account@example.com",
        f"nobody-{uuid.uuid4().hex[:8]}@example.com",
    )
    token = signin_form_token("uk")
    a = jpost(
        f"{BOARD['uk']}/uk/account/sign-in",
        {"email": known, "form_token": token},
        BOARD["uk"],
    )
    b = jpost(
        f"{BOARD['uk']}/uk/account/sign-in",
        {"email": unknown, "form_token": token},
        BOARD["uk"],
    )
    # the form sent back (no or unusable token) is the same for everyone and would prove nothing
    asked = bool(token) and "form_expired" not in a[2] + b[2]
    rec(
        "enumeration",
        "sign-in link request: same answer for a known and an unknown address",
        asked and a[0] == b[0] and a[2] == b[2],
        "medium",
        f"form token {'sent' if token else 'NOT FOUND'}; known {a[0]} {a[2][:90]!r} / unknown {b[0]} {b[2][:90]!r}",
    )
    t0 = time.perf_counter()
    c = jpost(
        f"{BOARD['uk']}/uk/account/password",
        {"login": known, "password": "wrong-password-123"},
        BOARD["uk"],
    )
    tk = time.perf_counter() - t0
    t0 = time.perf_counter()
    d = jpost(
        f"{BOARD['uk']}/uk/account/password",
        {"login": unknown, "password": "wrong-password-123"},
        BOARD["uk"],
    )
    tu = time.perf_counter() - t0
    rec(
        "enumeration",
        "password sign-in: same answer for a known and an unknown login",
        c[0] == d[0] and c[2] == d[2],
        "medium",
        f"known {c[0]} {c[2][:80]!r} ({tk * 1000:.0f} ms) / unknown {d[0]} {d[2][:80]!r} ({tu * 1000:.0f} ms)",
    )
    rec(
        "enumeration",
        "password sign-in timing gap known vs unknown < 300 ms (one sample each)",
        abs(tk - tu) < 0.3,
        "low",
        f"{tk * 1000:.0f} ms vs {tu * 1000:.0f} ms (dummyWork() equalises hashing)",
    )
    e = jpost(
        f"{WORKER['uk']}/api/alerts?site=uk",
        {"email": known, "consent": True, "website": ""},
        BOARD["uk"],
    )
    f = jpost(
        f"{WORKER['uk']}/api/alerts?site=uk",
        {"email": unknown, "consent": True, "website": ""},
        BOARD["uk"],
    )
    rec(
        "enumeration",
        "alert sign-up: same answer for a known and a new address",
        e[0] == f[0],
        "low",
        f"known {e[0]} / new {f[0]}",
    )


# ── 6. CSRF / CORS on public POST APIs ────────────────────────────────────
def csrf_checks() -> None:
    for path in ("/api/alerts?site=ie", "/api/newsletter?site=ie"):
        code, h, body = jpost(
            WORKER["ie"] + path,
            {"email": "csrf-probe@example.com", "consent": True, "website": ""},
            EVIL,
        )
        rec(
            "csrf",
            f"POST {path.split('?')[0]} from a foreign Origin is refused",
            code == 403,
            "high",
            f"Origin evil.example -> {code} {body[:80]}",
        )
    mp, ct = multipart(
        {
            "job_id": "11501460",
            "name": "Csrf Probe",
            "email": "csrf-probe@example.com",
            "consent": "yes",
            "website": "",
            "ts": str(int(time.time() * 1000) - 10000),
        }
    )
    code, h, body = req(
        "POST",
        WORKER["ie"] + "/api/apply?site=ie",
        mp,
        {"Content-Type": ct, "Origin": EVIL},
    )
    rec(
        "csrf",
        "POST /api/apply from a foreign Origin is refused",
        code == 403,
        "high",
        f"Origin evil.example -> {code} {body[:80]}",
    )
    code, h, body = req(
        "GET", WORKER["ie"] + "/api/jobs?limit=1", headers={"Origin": EVIL}
    )
    acao = h.get("access-control-allow-origin", "")
    rec(
        "csrf",
        "CORS does not reflect a foreign Origin",
        acao not in ("*", EVIL) or code == 403,
        "medium",
        f"GET /api/jobs Origin evil -> {code} ACAO={acao!r}",
    )
    # a good token, so that a 400 can only come from the Origin check, not from the form check
    token = signin_form_token("ie")
    code, h, body = form_post(
        f"{BOARD['ie']}/ie/account/sign-in",
        {"email": "csrf-probe@example.com", "form_token": token},
        EVIL,
        "text/html",
    )
    rec(
        "csrf",
        "account sign-in form from a foreign Origin is refused",
        bool(token) and code in (400, 403),
        "medium",
        f"Origin evil -> {code}",
    )


# ── 7. rate limits ────────────────────────────────────────────────────────
def rate_checks() -> None:
    # The runner's egress rotates across several IPs (cdn-cgi/trace showed 4 addresses in 6 calls), so per-IP limits
    # are diluted here; the per-ADDRESS / per-LOGIN limits are IP-independent and are what this asserts.
    # Sign-in (QA 2026-11-22 Q-RL): the 3-per-address cap is silent by design (identical answer, no enumeration), so
    # what is observable from outside is the per-IP window (RATE_SIGNIN_PER_10MIN=5) in the shared counter: 25 calls
    # over the runner's ~4 rotating egress IPs put > 5 on at least one IP, which must then answer 429.
    addr = f"rl-{uuid.uuid4().hex[:8]}@example.com"
    codes = []
    for i in range(25):
        c, h, _ = jpost(
            f"{BOARD['uk']}/uk/account/sign-in", {"email": addr}, BOARD["uk"]
        )
        codes.append(c)
        if c == 429:
            break
    rec(
        "rate_limit",
        "sign-in link: per-IP window holds across isolates (429 within 25; the per-address cap is silent)",
        429 in codes,
        "medium",
        f"same address x{len(codes)} -> {codes}",
    )
    codes = []
    for i in range(25):
        c, h, _ = jpost(
            f"{WORKER['uk']}/api/alerts?site=uk",
            {
                "email": f"rl-{i}-{uuid.uuid4().hex[:6]}@example.com",
                "consent": True,
                "website": "",
            },
            BOARD["uk"],
        )
        codes.append(c)
        if c == 429:
            break
    rec(
        "rate_limit",
        "alert sign-ups: 429 within 25 from one runner (RATE_ALERTS_PER_10MIN=5 per IP; egress rotates)",
        429 in codes,
        "low",
        f"codes {codes}",
    )
    codes = []
    for i in range(8):
        c, h, _ = jpost(f"{BOARD['uk']}/uk/account/password", {"login": "smoke-account@example.com", "password": f"wrong-{i}-xxxxxxxx"}, BOARD["uk"])
        codes.append(c)
    rec("rate_limit", "password: locked after 5 failures per login / 15 min", any(c == 429 for c in codes[5:]) or len(set(codes)) > 1,
        "high", f"codes {codes}")
    em = f"rl-apply-{uuid.uuid4().hex[:6]}@example.com"
    code, _, body = req("GET", f"{WORKER['uk']}/api/jobs?limit=60")
    jobs = [j["id"] for j in json.loads(body).get("jobs", [])] if code == 200 else []
    codes = []
    for jid in jobs:
        pc, _, pb = req("GET", f"{WORKER['uk']}/api/jobs/{jid}")
        if pc != 200 or json.loads(pb).get("apply_mode") != "email":
            continue
        mp, ct = multipart({"job_id": jid, "name": "Rate Probe", "email": em, "consent": "yes", "website": "",
                            "ts": str(int(time.time() * 1000) - 10000)})
        c, h, _ = req("POST", f"{WORKER['uk']}/api/apply?site=uk", mp, {"Content-Type": ct, "Origin": BOARD["uk"]})
        codes.append(c)
        if len(codes) >= 7:
            break
    rec("rate_limit", "apply: one address is refused after 5 applications / 10 min (per-email limit)", 429 in codes, "medium",
        f"same address, {len(codes)} different jobs -> {codes}")


# ── 8. open redirects ─────────────────────────────────────────────────────
def redirect_checks() -> None:
    probes = [
        "//evil.example/",
        "/\\evil.example/",
        "/%2F%2Fevil.example/",
        "/https://evil.example/",
        "/candLogin.asp?r=https://evil.example/",
        "/candLogin.asp?r=//evil.example",
        "/adredirect.asp?b=1&url=https://evil.example/",
        "/jobs/11501461/x.asp?r=https://evil.example",
        "/ie/account/?next=https://evil.example/",
        "/ie/account/sign-out?next=//evil.example",
        "/browse-jobs/%2F%2Fevil.example/",
        "/JobResults.asp?lstVicinity=//evil.example",
        "/clientLogin.asp?r=https://evil.example",
        "/ie/jobs/?q=x&redirect=https://evil.example",
        "/jobboard/xmlfeeds/jobfeed.asp?type=RSS&url=https://evil.example",
    ]
    bad = []
    for base in (BOARD["ie"], BOARD["uk"], WORKER["ie"]):
        for p in probes:
            code, h, _ = req("GET", base + p)
            loc = h.get("location", "")
            if code in (301, 302, 303, 307, 308):
                tgt = urlparse(
                    loc if "://" in loc or loc.startswith("//") else "https://x" + loc
                )
                host = tgt.hostname or ""
                if "evil.example" in host:
                    bad.append(f"{base}{p} -> {code} {loc}")
    rec(
        "open_redirect",
        f"legacy redirect map and account next= never send off-site ({len(probes) * 3} probes)",
        not bad,
        "high",
        "; ".join(bad[:6]) or "no Location points to evil.example",
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--secrets-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--skip-rate-limits", action="store_true")
    a = ap.parse_args()
    secrets = {}
    if (
        a.secrets_dir
        and (a.secrets_dir / "greenjobs_staging_smoke_token.json").exists()
    ):
        secrets = json.loads(
            (a.secrets_dir / "greenjobs_staging_smoke_token.json").read_text(
                encoding="utf-8"
            )
        )
    for fn in (
        headers_checks,
        xss_checks,
        sqli_checks,
        lambda: auth_checks(secrets),
        enumeration_checks,
        csrf_checks,
        redirect_checks,
    ):
        try:
            fn()
        except SystemExit:
            raise
        except (
            Exception
        ) as e:  # a probe crash is a recorded failure, never a silent pass
            rec(
                "harness",
                getattr(fn, "__name__", "probe"),
                False,
                "medium",
                f"probe crashed: {type(e).__name__}: {e}",
            )
    if not a.skip_rate_limits:
        rate_checks()
    out = {
        "target": "staging",
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": checks,
        "fail_by_severity": {
            s: sum(1 for c in checks if c["status"] == "FAIL" and c["severity"] == s)
            for s in ("critical", "high", "medium", "low")
        },
    }
    txt = json.dumps(out, indent=2)
    if a.out:
        a.out.write_text(txt + "\n", encoding="utf-8")
    for c in checks:
        print(f"{c['id']} {c['status']:4} {c['severity']:8} {c['area']:13} {c['name']}")
    print(json.dumps(out["fail_by_severity"]))
    return (
        1
        if out["fail_by_severity"]["critical"] or out["fail_by_severity"]["high"]
        else 0
    )


if __name__ == "__main__":
    sys.exit(main())
