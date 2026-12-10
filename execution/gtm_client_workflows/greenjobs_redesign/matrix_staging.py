#!/usr/bin/env python3
"""GreenJobs matrix: the staging_write + inbox cases, and the driver for `matrix_run.py --env staging-gj --needs all`.

Every case x site row ends PASS, FAIL or BLOCKED. Nothing here is ever NOT_AUTOMATED and nothing is a PASS without an
executed assertion (run_one refuses a handler that recorded no check).

Rules this module keeps:
  1. staging-gj only. It never sends a request to a production host: every URL is built from the staging-gj block of
     deploy/environments.json, and the Access service token goes only to the two staging board hosts (matrix_signin.Net).
  2. Reuse by import: sessions, network, recorder and row shape come from matrix_signin; the multipart body, the sample
     CV and the job body follow deploy/smoke.py (imported, never copied, never edited).
  3. Evidence carries no address, token, cookie, CV text or secret: synthetic accounts are named by label only.
  4. Rate limits are respected: a 429 on apply / register waits once for the next ten-minute window; the two cases that
     must provoke a 429 run last, in the tail of a window, so the next run from the same address is not locked out.
  5. A case whose main outcome needs something automation does not hold (a staff session, a real mailbox, a seeded
     account state) is BLOCKED with that exact reason and what would unblock it. A case whose main outcome was asserted
     while a variant could not run is PASS with `evidence.partial` and a "NOT RUN:" note.
  6. Jobs the run creates are closed at the end (service-token close, idempotent keys).

description: GreenJobs matrix staging_write + inbox checks and the all-rows driver (staging-gj only).
inputs: called by `matrix_run.py --env staging-gj --needs all`; env GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET.
outputs: one PASS / FAIL / BLOCKED row per case x site (written by matrix_run.py); test jobs on staging, closed at the end.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md (matrix section).
"""

from __future__ import annotations

import json
import re
import sys
import time
import types
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "deploy"))

import matrix_run as mr  # noqa: E402
import matrix_signin as ms  # noqa: E402
import smoke  # noqa: E402  (deploy/smoke.py: SMOKE_PDF, Smoke.multipart)

Blocked, Failed, Rec, idem, emp_email, who = (
    ms.Blocked,
    ms.Failed,
    ms.Rec,
    ms.idem,
    ms.emp_email,
    ms.who,
)

TARGET = ms.RELEASE_TARGET  # "staging-gj"
STAGING_NEEDS = ("staging_write", "inbox")
RATE_CASES = (
    "J5-NEG-006",
    "J6-PERF-002",
)  # provoke a 429: run last, in the tail of a window
WINDOW_S = 600  # ratelimit.js fixed window
MAX_CV = 5 * 1024 * 1024  # wrangler.toml MAX_CV_BYTES
SLEEP = time.sleep  # injectable (tests)
NOW = time.time  # injectable (tests)

STAFF = (
    "needs a signed-in staff session on staging: {what} is staff-only (auth.js SERVICE_SCOPES refuses the service "
    "token) and staff sign-in is Cloudflare Access plus a one-time code mailed to a real staff mailbox that automation "
    "cannot read. Unblock: a staff test identity on staging whose code automation can read"
)
MAILBOX = (
    "needs a real mailbox: {what}. Staging runs DRY_RUN=1 with MAIL_PROVIDER=none, so no mail leaves, and the link "
    "token is stored only as a hash (no route returns it). Unblock: a test mailbox automation can read, on live or on "
    "a staging env with mail on"
)
SEEDED = (
    "needs a seeded account state: {what}. Changing that state is staff-only or needs a completed registration "
    "(mailed link). Unblock: synthetic staging accounts in that state (seed SQL applied by the operator)"
)


# --------------------------------------------------------------------------- helpers


def api(ctx) -> str:
    return ctx.api


def jhdr(ctx, cookie=None, key=None) -> dict:
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Origin": ctx.board,
    }
    if cookie:
        h["Cookie"] = cookie
    if key:
        h["Idempotency-Key"] = idem(f"{ctx.run_id}-{ctx.site}-{key}")
    return h


def jsend(ctx, method, url, body=None, cookie=None, key=None, svc=False):
    return ctx.net.call(
        method,
        url,
        jhdr(ctx, cookie, key),
        None if body is None else json.dumps(body).encode(),
        svc=svc,
    )


def err_of(r) -> str:
    j = r.json()
    if isinstance(j, dict):
        return f"HTTP {r.status} error={j.get('error')!r} fields={j.get('fields') or j.get('field')}"
    return f"HTTP {r.status}"


def fields_of(r) -> set:
    j = r.json() if isinstance(r.json(), dict) else {}
    f = j.get("fields") or ([j["field"]] if j.get("field") else [])
    return set(f)


def wait_next_window(why: str, rec=None) -> None:
    rem = WINDOW_S - NOW() % WINDOW_S
    if rec is not None:
        rec.notes.append(
            f"waited {round(rem) + 3}s for the next rate-limit window ({why})"
        )
    SLEEP(rem + 3)


def windowed(rec, why, fn):
    """Call fn(); on an unexpected 429 wait once for the next ten-minute window and call it again."""
    r = fn()
    if r.status == 429:
        wait_next_window(why, rec)
        r = fn()
    if r.status == 429:
        raise Blocked(
            f"{why}: HTTP 429 rate_limited twice, one full ten-minute window apart; another run is using the same "
            "address budget on staging. Unblock: re-run when no other run is active"
        )
    return r


def tap_tokens(ctx) -> None:
    """Keep (in memory only) the sign-in token each smoke-link call returned, so the reused-link case can replay it."""
    if getattr(ctx, "tokens", None) is not None:
        return
    inner, ctx.tokens = ctx.net.transport, {}

    def tapped(method, url, headers, body):
        r = inner(method, url, headers, body)
        if urlsplit(url).path == "/api/admin/accounts/smoke-link" and r.status == 201:
            try:
                ctx.tokens[json.loads(body)["email"]] = (r.json() or {}).get("token")
            except (ValueError, KeyError, TypeError):
                pass
        return r

    ctx.net.transport = tapped


def setup_ctx(ctx, envs: dict, other=None) -> None:
    e = envs["envs"][TARGET]
    ctx.api = e["worker_urls"][ctx.site].rstrip("/")
    ctx.paths = envs["smoke"]["paths"]
    ctx.other = other
    ctx.jobs = getattr(
        ctx, "jobs", []
    )  # (ctx, job id) created by this run: closed in cleanup
    ctx.memo = getattr(ctx, "memo", {})
    tap_tokens(ctx)


def job_body(ctx, tag: str, **over) -> dict:
    """The console job body smoke.py's write_flow posts (same required fields), tagged with this run."""
    body = {
        "employer": "GreenJobs Staging Smoke",
        "location": "Dublin" if ctx.site == "ie" else "London",
        "summary": "Automated matrix test job.",
        "description": f"Automated matrix test job {ctx.run_id} {tag}. Safe to ignore; closed by the same run.",
        "status": "live",
        "sectors": ["Environmental science & consulting"],
        "title": f"Matrix test {tag} {ctx.run_id}",
        "apply_mode": "email",
        "apply_email": "staging-smoke@example.com",
    }
    body.update(over)
    return {k: v for k, v in body.items() if v is not None}


def create_job(ctx, tag: str, **over):
    """POST the job with the service token; remembers every created id for cleanup. Returns the response."""
    ctx.svc_ok()
    r = jsend(
        ctx,
        "POST",
        ctx.board + ctx.paths["admin_jobs"],
        job_body(ctx, tag, **over),
        key=f"job-{tag}",
        svc=True,
    )
    j = r.json() if isinstance(r.json(), dict) else {}
    if r.status in (200, 201) and j.get("id"):
        for jid in j.get("ids") or [j["id"]]:
            ctx.jobs.append(jid)
    return r


def close_job(ctx, jid: str):
    owner = ctx if jid.startswith(ctx.site + ":") else (ctx.other or ctx)
    return jsend(
        owner,
        "POST",
        owner.board + owner.paths["admin_close"].format(id=quote(jid, safe="")),
        {},
        key=f"close-{jid}",
        svc=True,
    )


def public_job(ctx, jid: str, want=(200,), tries: int = 8):
    """GET the public job API on this site's Worker; polls a few times until the status is one of `want`."""
    r = None
    for i in range(tries):
        r = ctx.net.call(
            "GET",
            api(ctx)
            + ctx.paths["job_api"].format(id=quote(jid, safe=""))
            + f"?mx={ctx.run_id}{i}",
            {"Origin": ctx.board, "Accept": "application/json"},
        )
        if r.status in want:
            break
        SLEEP(3)
    return r


def job_page_url(ctx, jid: str) -> str:
    p = jid.split(":")
    slug = (p[2] if p[1] == "strat" else f"{p[1]}-{p[2]}") if len(p) == 3 else jid
    return ctx.board + ctx.paths["board_job"].format(ed=ctx.site, slug=slug)


def job_page(ctx, jid: str, tag: str):
    return ctx.net.call(
        "GET",
        f"{job_page_url(ctx, jid)}?mx={ctx.run_id}-{tag}",
        {"Accept": "text/html"},
    )


def fixture_job(ctx) -> str:
    """One live email-apply job per site, shared by the apply cases (created once, closed in cleanup)."""
    if "fixture" not in ctx.memo:
        r = create_job(ctx, "apply-fixture")
        jid = (r.json() or {}).get("id") if r.status in (200, 201) else None
        if not jid:
            ctx.memo["fixture"] = Blocked(
                f"could not create the apply fixture job: {err_of(r)}"
            )
        else:
            p = public_job(ctx, jid)
            ctx.memo["fixture"] = (
                jid
                if p.status == 200
                else Blocked(f"apply fixture job not public: HTTP {p.status}")
            )
    if isinstance(ctx.memo["fixture"], Exception):
        raise ctx.memo["fixture"]
    return ctx.memo["fixture"]


def run_email(ctx, label: str) -> str:
    """A synthetic applicant / registrant address unique to this run (never written to evidence)."""
    return f"matrix-{label}-{ctx.run_id}-{ctx.site}@example.com"


def multipart(ctx, fields: dict, cv: bytes | None):
    return smoke.Smoke.multipart(types.SimpleNamespace(sha=ctx.run_id), fields, cv)


def apply_once(ctx, jid: str, email: str, cv: bytes | None = smoke.SMOKE_PDF, **over):
    fields = {
        "job_id": jid,
        "name": "Matrix Test Applicant",
        "email": email,
        "cover_note": f"Automated matrix test {ctx.run_id}.",
        "consent": "yes",
        "ts": str(
            int(NOW() * 1000) - 5000
        ),  # the form's render stamp (validate.js checkRenderTs)
    }
    fields.update(over)
    body, ct = multipart(ctx, fields, cv)
    return ctx.net.call(
        "POST",
        api(ctx) + ctx.paths["apply_api"],
        {"Origin": ctx.board, "Content-Type": ct},
        body,
    )


def apply(ctx, rec, jid, email, cv=smoke.SMOKE_PDF, **over):
    return windowed(
        rec, "POST /api/apply", lambda: apply_once(ctx, jid, email, cv, **over)
    )


def acct(ctx, sub: str) -> str:
    return f"{ctx.board}/{ctx.site}/account{sub}"


def me(ctx, cookie: str) -> dict:
    j = ctx.net.call(
        "GET", acct(ctx, "/"), {"Accept": "application/json", "Cookie": cookie}
    ).json()
    return j if isinstance(j, dict) else {}


def register(ctx, rec, kind: str, body: dict):
    sub = "/register-company" if kind == "company" else "/register"
    return windowed(
        rec, f"POST account{sub}", lambda: jsend(ctx, "POST", acct(ctx, sub), body)
    )


def employer_post(ctx) -> dict:
    """Employer A posts one job on this board (once per run). {status, error, id, version, before, after}."""
    if "emp_post" in ctx.memo:
        m = ctx.memo["emp_post"]
        if isinstance(m, Exception):
            raise m
        return m
    try:
        s = ctx.session(emp_email(ctx.site, "a"))
    except Blocked as e:
        ctx.memo["emp_post"] = e
        raise
    body = job_body(ctx, "employer-post")
    body.pop("employer", None)
    r = jsend(
        ctx,
        "POST",
        f"{ctx.board}/api/employer/jobs",
        body,
        cookie=s["cookie"],
        key="emp-post",
    )
    j = r.json() if isinstance(r.json(), dict) else {}
    if r.status in (200, 201) and j.get("id"):
        ctx.jobs.append(j["id"])
    ctx.memo["emp_post"] = {
        "status": r.status,
        "error": j.get("error"),
        "fields": j.get("fields"),
        "id": j.get("id"),
        "version": j.get("version"),
        "cookie": s["cookie"],
    }
    return ctx.memo["emp_post"]


def is_credit_refusal(m: dict) -> bool:
    return (
        m["status"] in (402, 403, 409) and "credit" in str(m.get("error") or "").lower()
    )


def partial(rec, note: str) -> None:
    rec.partial = (getattr(rec, "partial", None) or []) + [note]


# --------------------------------------------------------------------------- J1 staff posting (service token)


def c_post_001(ctx, rec):
    desc = (
        f"Matrix formatting check {ctx.run_id}.\n\nSecond paragraph with a link https://example.com/apply and "
        "a list:\n- first point\n- second point\n\nThird paragraph, ends here."
    )
    r = create_job(ctx, "both-boards", sites=["ie", "uk"], description=desc)
    j = r.json() if isinstance(r.json(), dict) else {}
    ids = j.get("ids") or []
    if not rec.check(
        "create on both boards",
        r.status in (200, 201) and len(ids) == 2,
        f"{err_of(r)} ids={len(ids)}",
    ):
        return
    for jid in ids:
        c = ctx if jid.startswith(ctx.site + ":") else ctx.other
        if c is None:
            rec.check(f"public job {jid[:2]}", False, "no context for the other board")
            continue
        p = public_job(c, jid)
        rec.check(
            f"public API {c.site}", p.status == 200, f"GET job -> HTTP {p.status}"
        )
        g = job_page(c, jid, "post001")
        rec.check(
            f"job page {c.site} renders the text",
            g.status == 200
            and "Third paragraph, ends here." in g.text
            and f"Matrix test both-boards {ctx.run_id}" in g.text,
            f"{urlsplit(job_page_url(c, jid)).path} -> HTTP {g.status}, title+body present="
            f"{'Third paragraph, ends here.' in g.text}",
        )
        if c is ctx:
            rec.check(
                "paragraphs rendered as HTML",
                bool(re.search(r"<p[^>]*>\s*Matrix formatting check", g.text)),
                "the description's first paragraph sits in its own <p>",
            )
    partial(
        rec,
        "bold / italic / link markup from the staff console editor (needs a staff session; the API takes plain text)",
    )


def c_post_002(ctx, rec):
    r = create_job(ctx, f"one-board-{ctx.site}")
    j = r.json() if isinstance(r.json(), dict) else {}
    jid = j.get("id")
    if not rec.check(
        "create on one board",
        r.status in (200, 201) and bool(jid) and len(j.get("ids") or [jid]) == 1,
        err_of(r),
    ):
        return
    p = public_job(ctx, jid)
    rec.check("public on its own board", p.status == 200, f"HTTP {p.status}")
    o = ctx.other
    if o is None:
        raise Blocked(
            "the other board was not selected (--sites), so its absence cannot be asserted"
        )
    twin = o.site + jid[len(ctx.site) :]
    q = public_job(o, twin, want=(404, 410), tries=1)
    rec.check(
        "absent on the other board (job API)",
        q.status in (404, 400),
        f"GET {o.site} job -> HTTP {q.status}",
    )
    lst = o.net.call(
        "GET",
        api(o) + o.paths["jobs_api"] + "?limit=100",
        {"Origin": o.board, "Accept": "application/json"},
    )
    titles = (
        [x.get("title") for x in (lst.json() or {}).get("jobs", [])]
        if lst.status == 200
        else None
    )
    rec.check(
        "absent from the other board's newest jobs",
        titles is not None and f"Matrix test one-board-{ctx.site} {ctx.run_id}" not in titles,
        (
            f"HTTP {lst.status}, {len(titles or [])} newest jobs scanned, 0 with this title"
            if titles is not None
            else f"HTTP {lst.status}"
        ),
    )


def c_post_004(ctx, rec):
    r = create_job(ctx, "close")
    jid = (r.json() or {}).get("id") if r.status in (200, 201) else None
    if not rec.check("create", bool(jid), err_of(r)):
        return
    rec.check("public while live", public_job(ctx, jid).status == 200, "GET job -> 200")
    c = close_job(ctx, jid)
    rec.check(
        "close",
        c.status == 200 and (c.json() or {}).get("status") == "closed",
        err_of(c),
    )
    p = public_job(ctx, jid, want=(404, 410))
    rec.check(
        "closed job not public (API)",
        p.status in (404, 410),
        f"GET job -> HTTP {p.status}",
    )
    g = job_page(ctx, jid, "post004")
    rec.check(
        "closed job not public (page)",
        g.status in (404, 410),
        f"job page -> HTTP {g.status}",
    )
    partial(
        rec,
        "reopen and delete (staff-only: the service token may create and close only)",
    )


def c_post_005(ctx, rec):
    ctx.svc_ok()
    r = create_job(ctx, "no-title", title=None, description=None)
    rec.check(
        "missing required fields refused",
        r.status == 400 and {"title", "description"} <= fields_of(r),
        err_of(r),
    )
    r = create_job(ctx, "long-title", title="M" * 161)
    rec.check(
        "over-long title refused",
        r.status == 400 and "title" in fields_of(r),
        err_of(r),
    )
    r = create_job(ctx, "long-desc", description="d" * 20001)
    rec.check(
        "over-long description refused",
        r.status == 400 and "description" in fields_of(r),
        err_of(r),
    )
    hostile = (
        f"Matrix hostile check {ctx.run_id}. <script>alert('mx-{ctx.run_id}')</script> "
        "<img src=x onerror=alert(1)> <b>bold</b> end of text."
    )
    r = create_job(ctx, "hostile", description=hostile)
    jid = (r.json() or {}).get("id") if r.status in (200, 201) else None
    if r.status == 400:
        rec.check("hostile HTML refused", True, err_of(r))
        return
    if not rec.check(
        "hostile HTML job accepted or refused cleanly", bool(jid), err_of(r)
    ):
        return
    public_job(ctx, jid)
    g = job_page(ctx, jid, "post005")
    raw = f"<script>alert('mx-{ctx.run_id}')" in g.text or "<img src=x" in g.text
    rec.check(
        "hostile HTML not rendered raw",
        g.status == 200 and not raw,
        f"job page HTTP {g.status}; raw <script>/<img> from the description present={raw}",
    )


def c_accounts_008(ctx, rec):
    ctx.svc_ok()
    tax = json.loads((ms.WORKER_SRC / "taxonomy.json").read_text(encoding="utf-8"))
    body = {
        "source": "gaia",
        "site": ctx.site,
        "dry_run": False,
        "close_missing": False,
        "jobs": [],
        "links": [],
        "taxonomy": {
            "version": f"frozen-{tax['version']}",
            "sectors": [s["name"] for s in tax["sectors"]],
        },
    }  # empty and close_missing=false: a no-op even if the switch were on
    r = jsend(
        ctx, "POST", f"{ctx.board}/api/admin/import", body, key="import-off", svc=True
    )
    rec.check(
        "import refused while FEED_IMPORT_ENABLED=0",
        r.status == 403 and (r.json() or {}).get("error") == "import_disabled",
        err_of(r),
    )
    partial(
        rec,
        "the >50% mass-close refusal (409): unreachable while the import switch is off on staging",
    )


def c_jobs_004(ctx, rec):
    ctx.svc_ok()
    r = create_job(ctx, "reference", reference="MX-1")
    refused = r.status == 400 and (r.json() or {}).get("error") == "unknown_field"
    rec.check("reference field probe answered", r.status in (400, 200, 201), err_of(r))
    if refused:
        raise Blocked(
            "feature not built: the job API refuses a `reference` field (HTTP 400 unknown_field) and has no documents "
            "field or upload route (routes/admin.js CREATABLE). Unblock: build B5.5 documents + reference"
        )
    raise Failed(
        f"the matrix marks documents/reference NOT-BUILT but the API answered {err_of(r)}: re-specify the case"
    )


def banners_not_built(ctx, rec):
    hits = sorted(
        p.name
        for p in (ms.WORKER_SRC / "routes").glob("*.js")
        if re.search(
            r"/api/[a-z/]*(banner|advert)", p.read_text(encoding="utf-8"), re.I
        )
    )
    rec.check(
        "source scanned for a banner/advert route",
        True,
        f"routes/*.js with a banner or advert API path: {hits or 'none'}",
    )
    if hits:
        raise Failed(
            f"the matrix marks banners NOT-BUILT but {hits} has a banner/advert route: write this case's check"
        )
    raise Blocked(
        "feature not built: no banner / advert management route exists in the Worker (platform_worker/src/routes). "
        "Unblock: build B5.5 banners"
    )


# --------------------------------------------------------------------------- J2 employer


def c_signin_004(ctx, rec):
    known = emp_email(ctx.site, "b")
    try:
        ctx.session(
            known
        )  # one link for employer B, reused below (per-address cap: 3 an hour)
    except Blocked:
        pass
    bodies = {}
    for label, em in (("unknown", run_email(ctx, "nobody")), ("known", known)):
        r = jsend(ctx, "POST", acct(ctx, "/sign-in"), {"email": em})
        bodies[label] = (r.status, r.text.strip())
    if (
        "throttl" in bodies["known"][1]
        or bodies["known"][0] == 429
        or bodies["unknown"][0] == 429
    ):
        raise Blocked(
            "sign-in answered throttled / 429: the per-address cap (3 links an hour, 6 a day) or the sign-in window is "
            "used up by earlier runs. Unblock: re-run after the hour"
        )
    rec.check(
        "unknown and known address get the identical answer",
        bodies["unknown"] == bodies["known"] and bodies["known"][0] == 200,
        f"unknown -> HTTP {bodies['unknown'][0]}, known ({who(known)}) -> HTTP {bodies['known'][0]}, "
        f"bodies identical={bodies['unknown'][1] == bodies['known'][1]}",
    )
    r = jsend(ctx, "POST", acct(ctx, "/verify"), {"t": "mx." + uuid.uuid4().hex})
    rec.check(
        "tampered link refused",
        r.status == 400 and (r.json() or {}).get("error") == "link_invalid",
        f"{err_of(r)} reason={(r.json() or {}).get('reason')!r}",
    )
    tok = ctx.tokens.get(known)
    if tok:
        r = jsend(ctx, "POST", acct(ctx, "/verify"), {"t": tok})
        rec.check(
            "reused link refused",
            r.status in (400, 410)
            and (r.json() or {}).get("reason") == "used"
            and "set-cookie" not in r.headers,
            f"{err_of(r)} reason={(r.json() or {}).get('reason')!r}",
        )
    else:
        partial(rec, "reused link (no sign-in link for employer B this run)")
    partial(
        rec,
        "expired link, disabled login and needs_recovery (need aged / seeded account states)",
    )


def c_jobs_001(ctx, rec):
    m = employer_post(ctx)
    if is_credit_refusal(m):
        raise Blocked(
            f"the synthetic employer has no job credits on staging (HTTP {m['status']} {m['error']}), so it cannot "
            "post; adding credits is staff-only. Unblock: staff add credits to the synthetic matrix employer"
        )
    if m["status"] in (401, 403):
        raise Blocked(
            f"employer A may not post on staging: HTTP {m['status']} {m['error']} (account not linked to an approved company)"
        )
    if not rec.check(
        "employer posts a job",
        m["status"] in (200, 201) and bool(m["id"]),
        f"HTTP {m['status']} error={m['error']!r} fields={m['fields']}",
    ):
        return
    jid, ck = m["id"], m["cookie"]
    rec.check(
        "job page live", public_job(ctx, jid).status == 200, "public job API -> 200"
    )
    url = f"{ctx.board}/api/employer/jobs/{quote(jid, safe='')}"
    lst = (
        ctx.net.call(
            "GET",
            f"{ctx.board}/api/employer/jobs?limit=50",
            {"Accept": "application/json", "Cookie": ck},
        ).json()
        or {}
    )
    cur = next((x for x in lst.get("jobs", []) if x.get("id") == jid), {})
    ver = cur.get("version") or m["version"] or 1
    new_title = f"Matrix test employer-post edited {ctx.run_id}"
    e = jsend(
        ctx, "PUT", url, {"version": ver, "title": new_title}, cookie=ck, key="emp-edit"
    )
    rec.check("edit", e.status == 200, err_of(e))
    p = public_job(ctx, jid)
    rec.check(
        "edited title is public",
        p.status == 200 and (p.json() or {}).get("title") == new_title,
        f"HTTP {p.status}",
    )
    c = jsend(ctx, "POST", url + "/close", {}, cookie=ck, key="emp-close")
    rec.check(
        "close",
        c.status == 200 and (c.json() or {}).get("status") == "closed",
        err_of(c),
    )
    rec.check(
        "closed job not public",
        public_job(ctx, jid, want=(404, 410)).status in (404, 410),
        "public job API -> 404/410",
    )
    v2 = (c.json() or {}).get("version") or ver + 2
    o = jsend(
        ctx, "PUT", url, {"version": v2, "status": "live"}, cookie=ck, key="emp-reopen"
    )
    rec.check("reopen", o.status == 200, err_of(o))
    rec.check(
        "reopened job public again",
        public_job(ctx, jid).status == 200,
        "public job API -> 200",
    )
    partial(
        rec,
        "credit before/after (the synthetic employer's balance is not exposed to automation) and the logo",
    )


def c_jobs_002(ctx, rec):
    m = employer_post(ctx)
    rec.check(
        "employer post attempted", True, f"HTTP {m['status']} error={m['error']!r}"
    )
    if is_credit_refusal(m):
        rec.check("post refused at 0 credits", True, f"HTTP {m['status']} {m['error']}")
        partial(rec, "the NULL-credits rule (needs a second seeded employer)")
        return
    raise Blocked(
        SEEDED.format(
            what="an employer with 0 (and one with NULL) job credits; this run's synthetic employer could post "
            f"(HTTP {m['status']})"
        )
    )


def c_jobs_005(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    body = job_body(ctx, "multi", sites=["ie", "uk"])
    body.pop("employer", None)
    r = jsend(
        ctx,
        "POST",
        f"{ctx.board}/api/employer/jobs",
        body,
        cookie=s["cookie"],
        key="emp-multi",
    )
    j = r.json() if isinstance(r.json(), dict) else {}
    if r.status in (200, 201) and j.get("id"):
        ctx.jobs.append(j["id"])
        raise Failed(
            f"the matrix marks multi-region NOT-BUILT but the employer API accepted sites [ie, uk] (HTTP {r.status}): write this case's check"
        )
    rec.check(
        "multi-board post by an employer probed", r.status in (400, 403, 409), err_of(r)
    )
    raise Blocked(
        f"feature not built: an employer cannot post to more than its own board ({err_of(r)}; routes/employer.js "
        "createOwn). Unblock: build B5.5 multi-region"
    )


# --------------------------------------------------------------------------- J3 candidate (synthetic account A)


def c_profile_002(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    ck, tag = s["cookie"], f"matrix {ctx.run_id}"
    r = jsend(
        ctx,
        "POST",
        acct(ctx, "/profile"),
        {
            "csrf": s["csrf"],
            "first_name": "Matrix",
            "last_name": "Employer",
            "headline": tag,
            "location": "Dublin",
            "phone": "",
        },
        cookie=ck,
    )
    rec.check("profile edit accepted", r.status == 200, err_of(r))
    rec.check(
        "edited value is stored",
        tag in json.dumps(me(ctx, ck)),
        "the account page JSON carries the new headline",
    )
    vers = []
    for n in (1, 2):
        body, ct = multipart(
            ctx, {"csrf": s["csrf"]}, smoke.SMOKE_PDF + f"\n%matrix {n}\n".encode()
        )
        u = ctx.net.call(
            "POST",
            acct(ctx, "/cv"),
            {
                "Origin": ctx.board,
                "Accept": "application/json",
                "Cookie": ck,
                "Content-Type": ct,
            },
            body,
        )
        v = (u.json() or {}).get("version") if u.status in (200, 201) else None
        rec.check(f"CV upload {n}", v is not None, f"HTTP {u.status} version={v}")
        vers.append(v)
    if all(isinstance(v, int) for v in vers):
        rec.check(
            "replace makes a new CV version",
            vers[1] > vers[0],
            f"version {vers[0]} -> {vers[1]}",
        )
    partial(
        rec,
        "delete account (the synthetic account is shared with the release gate's sign-in cases)",
    )


def c_profile_004(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    ck = s["cookie"]
    before = me(ctx, ck)
    for name, body, field in (
        ("over-long headline refused", {"headline": "h" * 201}, "headline"),
        (
            "hostile first name refused",
            {"first_name": "<script>alert(1)</script>"},
            "first_name",
        ),
        ("over-long location refused", {"location": "l" * 121}, "location"),
    ):
        r = jsend(
            ctx,
            "POST",
            acct(ctx, "/profile"),
            {
                "csrf": s["csrf"],
                "first_name": "Matrix",
                "last_name": "Employer",
                **body,
            },
            cookie=ck,
        )
        rec.check(name, r.status == 400 and field in fields_of(r), err_of(r))
    after = me(ctx, ck)
    strip = lambda d: {k: v for k, v in d.items() if k != "csrf"}  # noqa: E731
    rec.check(
        "stored profile unchanged",
        bool(before.get("signed_in")) and strip(before) == strip(after),
        "account page JSON identical before and after",
    )


def c_alerts_003(ctx, rec):
    for name, method, path in (
        (
            "tampered unsubscribe link refused (GET)",
            "GET",
            "/api/alerts/unsubscribe?t=mx.tampered." + uuid.uuid4().hex,
        ),
        (
            "tampered unsubscribe link refused (POST)",
            "POST",
            "/api/alerts/unsubscribe?t=mx.tampered." + uuid.uuid4().hex,
        ),
        (
            "tampered confirm link refused",
            "GET",
            "/api/alerts/confirm?t=mx.tampered." + uuid.uuid4().hex,
        ),
    ):
        r = ctx.net.call(method, api(ctx) + path, {"Origin": ctx.board})
        rec.check(name, r.status == 400, f"HTTP {r.status}")
    partial(
        rec,
        "reused link, pending alert not mailed, no alert after unsubscribe (the real link exists only in a mailed alert)",
    )


# --------------------------------------------------------------------------- J4 company registration


def c_j4_neg_001(ctx, rec):
    body = {
        "email": f"matrix-co+{ctx.run_id}-{ctx.site}@example.com",
        "company_name": f"O'Brien & Sons (Matrix {ctx.run_id}), Ltd.",
        "contact_name": "Matrix Tester",
        "phone": "+353 (1) 555-0100",
        "website": "example.ie",
        "sites": ctx.site,
        "privacy": "yes",
    }
    r = register(ctx, rec, "company", body)
    rec.check(
        "punctuated company name + plus-address accepted",
        r.status == 200 and (r.json() or {}).get("ok") is True,
        f"HTTP {r.status} message={(r.json() or {}).get('message')!r}",
    )
    partial(
        rec,
        "the registration row and the near-match flag (the row is written when the mailed link is opened; staff-only view)",
    )


def c_j4_neg_003(ctx, rec):
    body = {
        "email": "not-an-email",
        "company_name": "C" * 201,
        "contact_name": "Matrix Tester",
        "phone": "abc",
        "website": "ht!tp://bad host",
        "sites": ctx.site,
        "privacy": "yes",
    }
    r = register(ctx, rec, "company", body)
    want = {"email", "company_name", "phone", "website"}
    rec.check(
        "bad email, phone, website and over-long name refused",
        r.status == 400 and want <= fields_of(r),
        err_of(r),
    )


def c_j4_neg_004(ctx, rec):
    r = jsend(
        ctx,
        "POST",
        f"{ctx.board}/api/employer/jobs",
        job_body(ctx, "anon"),
        key="anon-post",
    )
    rec.check("signed-out post refused", r.status == 401, err_of(r))
    try:
        m = employer_post(ctx)
    except Blocked:
        m = None
    if m and is_credit_refusal(m):
        rec.check(
            "post without credits refused", True, f"HTTP {m['status']} {m['error']}"
        )
        partial(rec, "posting before approval (needs a pending company account)")
        return
    raise Blocked(
        SEEDED.format(
            what="a pending (not yet approved) company account and a company with 0 credits; only the "
            "signed-out refusal (401) could be asserted"
        )
    )


# --------------------------------------------------------------------------- J5 candidate registration + apply


def c_register_002(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    ck = s["cookie"]
    kinds = {
        "pdf": smoke.SMOKE_PDF,
        "doc": bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]) + b"\0" * 512,
        "docx": b"PK\x03\x04" + b"\0" * 26 + b"word/document.xml" + b"\0" * 64,
    }
    for kind, data in kinds.items():
        body, ct = multipart(ctx, {"csrf": s["csrf"]}, data)
        u = ctx.net.call(
            "POST",
            acct(ctx, "/cv"),
            {
                "Origin": ctx.board,
                "Accept": "application/json",
                "Cookie": ck,
                "Content-Type": ct,
            },
            body,
        )
        rec.check(
            f"{kind} CV accepted",
            u.status in (200, 201) and (u.json() or {}).get("version") is not None,
            err_of(u),
        )
    jid = fixture_job(ctx)
    a = windowed(
        rec,
        "POST account/apply",
        lambda: jsend(
            ctx,
            "POST",
            acct(ctx, "/apply"),
            {"csrf": s["csrf"], "job_id": jid, "consent": "yes"},
            cookie=ck,
        ),
    )
    j = a.json() if isinstance(a.json(), dict) else {}
    rec.check(
        "apply with the stored CV",
        a.status in (200, 201) and j.get("status") in ("received", "already_received"),
        f"HTTP {a.status} status={j.get('status')!r} delivery={j.get('delivery')!r} application id present={bool(j.get('application_id'))}",
    )
    partial(
        rec,
        "the alert email (needs a real mailbox); the 5 MB size limit is asserted by J5-NEG-001 and J5-NEG-003",
    )


def c_j5_neg_001(ctx, rec):
    r = register(
        ctx,
        rec,
        "candidate",
        {
            "email": f"matrix-cand+{ctx.run_id}-{ctx.site}@example.com",
            "name": "Matrix Candidate",
            "consent": "yes",
            "privacy": "yes",
        },
    )
    rec.check(
        "plus-address registration accepted",
        r.status == 200 and (r.json() or {}).get("ok") is True,
        f"HTTP {r.status} message={(r.json() or {}).get('message')!r}",
    )
    cv = smoke.SMOKE_PDF + b"\n%" + b"m" * (MAX_CV - len(smoke.SMOKE_PDF) - 2)
    a = apply(ctx, rec, fixture_job(ctx), run_email(ctx, "exact5mb"), cv)
    rec.check(
        "CV of exactly 5 MB accepted, application received",
        len(cv) == MAX_CV
        and a.status == 201
        and (a.json() or {}).get("status") == "received",
        f"{len(cv)} bytes -> HTTP {a.status} status={(a.json() or {}).get('status')!r}",
    )


def c_j5_neg_002(ctx, rec):
    r = register(
        ctx,
        rec,
        "candidate",
        {
            "email": "bad@@example",
            "name": "Matrix Candidate",
            "consent": "yes",
            "privacy": "yes",
        },
    )
    rec.check(
        "bad email refused", r.status == 400 and "email" in fields_of(r), err_of(r)
    )


def c_j5_neg_003(ctx, rec):
    jid = fixture_job(ctx)
    big = smoke.SMOKE_PDF + b"\n%" + b"m" * (MAX_CV - len(smoke.SMOKE_PDF) - 1)
    a = apply(ctx, rec, jid, run_email(ctx, "big"), big)
    rec.check(
        "CV one byte over 5 MB refused",
        len(big) == MAX_CV + 1 and a.status == 413,
        f"{len(big)} bytes -> {err_of(a)}",
    )
    a = apply(ctx, rec, jid, run_email(ctx, "gif"), b"GIF89a" + b"\0" * 200)
    rec.check(
        "wrong file type refused",
        a.status == 415 and (a.json() or {}).get("error") == "cv_type",
        err_of(a),
    )


def c_j5_neg_004(ctx, rec):
    jid, em = fixture_job(ctx), run_email(ctx, "twice")
    a = apply(ctx, rec, jid, em)
    rec.check(
        "first application received",
        a.status in (200, 201)
        and (a.json() or {}).get("status") in ("received", "already_received"),
        f"HTTP {a.status} status={(a.json() or {}).get('status')!r}",
    )
    b = apply(ctx, rec, jid, em)
    rec.check(
        "second application deduplicated",
        b.status == 200 and (b.json() or {}).get("status") == "already_received",
        f"HTTP {b.status} status={(b.json() or {}).get('status')!r}",
    )


def c_j5_neg_005(ctx, rec):
    jid = fixture_job(ctx)
    marker = f"mx{ctx.run_id.replace('-', '')}"
    a = apply(
        ctx,
        rec,
        jid,
        run_email(ctx, "hostile"),
        name=f"<script>alert('{marker}')</script>",
        cover_note=f"'; DROP TABLE applications;-- <img src=x onerror=alert('{marker}')>",
    )
    rec.check(
        "hostile apply answered without a server error", a.status < 500, err_of(a)
    )
    rec.check(
        "answer does not echo the markup",
        f"<script>alert('{marker}')" not in a.text,
        "response body free of the raw script tag",
    )
    h = apply(ctx, rec, jid, "a@example.com\r\nBcc: mx@example.com")
    rec.check(
        "header-injection email refused",
        h.status == 400,
        err_of(h),
    )
    al = jsend(
        ctx,
        "POST",
        api(ctx) + "/api/alerts",
        {
            "email": "<script>@example.com",
            "consent": True,
            "q": "<script>alert(1)</script>",
        },
    )
    rec.check("hostile alert sign-up refused", al.status == 400, err_of(al))
    rec.check(
        "job still served after the hostile input",
        public_job(ctx, jid).status == 200,
        "public job API -> 200 (the applications table statement did not run)",
    )
    if a.status != 400:
        raise Blocked(
            f"the hostile name / cover note was accepted (HTTP {a.status}); whether it is stored escaped is visible only "
            "in the staff / employer applicant view of a staff-owned job. "
            + STAFF.format(what="reading that application")
        )


def honeypot_burst(ctx, rec, n: int) -> list:
    jid = fixture_job(ctx)
    rem = WINDOW_S - NOW() % WINDOW_S
    if rem < 16:
        SLEEP(rem + 1)
        rem = WINDOW_S
    if rem > 50:
        SLEEP(
            rem - 50
        )  # burst in the last 50 s of the window: the 429 state then clears within a minute
    out = []
    for i in range(n):
        r = apply_once(
            ctx, jid, run_email(ctx, f"bot{i}"), website="https://spam.example"
        )
        out.append(r)
        if r.status == 429:
            break
    return out


def rate_checks(ctx, rec, n: int):
    rs = honeypot_burst(ctx, rec, n)
    codes = [r.status for r in rs]
    last = rs[-1]
    rec.check(
        "429 past the limit",
        last.status == 429 and (last.json() or {}).get("error") == "rate_limited",
        f"statuses {codes}",
    )
    rec.check(
        "429 carries Retry-After",
        last.status == 429 and bool(last.headers.get("retry-after")),
        f"Retry-After={last.headers.get('retry-after')!r}",
    )
    rec.check(
        "at most 5 requests answered before the 429",
        len(codes) <= 6,
        f"{len(codes) - 1} answered before the 429 (limit 5 per ten minutes)",
    )
    rec.check(
        "no 5xx under the burst", all(c < 500 for c in codes), f"statuses {codes}"
    )


def c_j5_neg_006(ctx, rec):
    rate_checks(ctx, rec, 8)


def c_perf_002(ctx, rec):
    rate_checks(ctx, rec, 8)
    partial(
        rec,
        "sustained load / concurrency beyond one address (a load test against staging was not in scope)",
    )


# --------------------------------------------------------------------------- blocked-by-design cases


def blocked(reason: str, side=None):
    def fn(ctx, rec):
        if side:
            try:
                side(ctx, rec)
            except Blocked as e:
                rec.notes.append(f"side check not run: {mr.short(e, 160)}")
        raise Blocked(reason)

    return fn


def side_bad_register_token(ctx, rec):
    r = jsend(
        ctx,
        "POST",
        acct(ctx, "/register/verify"),
        {"t": "mx.tampered." + uuid.uuid4().hex},
    )
    rec.check("side: tampered confirmation link refused", r.status == 400, err_of(r))


def side_bad_signin_token(ctx, rec):
    r = jsend(
        ctx, "POST", acct(ctx, "/verify"), {"t": "mx.tampered." + uuid.uuid4().hex}
    )
    rec.check("side: tampered sign-in link refused", r.status == 400, err_of(r))


_STAFF_CODE = MAILBOX.format(
    what="the staff one-time code goes to a real staff mailbox (Cloudflare Access + staff IdP)"
)
HANDLERS = {
    **{f"J1-SIGNIN-00{n}": blocked(_STAFF_CODE) for n in (1, 2, 3, 4, 5, 6, 8, 9)},
    "J1-SIGNIN-010": blocked(_STAFF_CODE),
    "J1-POST-001": c_post_001,
    "J1-POST-002": c_post_002,
    "J1-POST-003": blocked(
        STAFF.format(what="preview / edit / copy of a job in the staff console")
    ),
    "J1-POST-004": c_post_004,
    "J1-POST-005": c_post_005,
    "J1-COMPANY-001": blocked(
        STAFF.format(what="approving / rejecting a company")
        + "; the approval email also needs a real mailbox"
    ),
    "J1-COMPANY-002": blocked(STAFF.format(what="setting a company's credits")),
    "J1-COMPANY-003": blocked(
        STAFF.format(
            what="setting a company's credits (the refusals sit behind the same staff check)"
        )
    ),
    "J1-COMPANY-004": blocked(STAFF.format(what="creating a company and its login")),
    "J1-COMPANY-005": blocked(
        STAFF.format(
            what="creating a company (the duplicate refusal sits behind the same staff check)"
        )
    ),
    "J1-COMPANY-006": blocked(STAFF.format(what="uploading a company logo")),
    "J1-COMPANY-007": blocked(
        STAFF.format(
            what="uploading a company logo (the refusals sit behind the same staff check)"
        )
    ),
    "J1-ACCOUNTS-001": blocked(
        STAFF.format(what="accounts and members (find, add colleague, recover)")
    ),
    "J1-ACCOUNTS-002": blocked(
        STAFF.format(
            what="recover / add colleague (the refusals sit behind the same staff check)"
        )
    ),
    "J1-ACCOUNTS-005": banners_not_built,
    "J1-ACCOUNTS-006": banners_not_built,
    "J1-ACCOUNTS-008": c_accounts_008,
    "J2-SIGNIN-001": blocked(
        MAILBOX.format(what="an existing employer's emailed sign-in link")
    ),
    "J2-SIGNIN-002": blocked(
        MAILBOX.format(
            what="one emailed sign-in link per old-site employer pattern, each to a real employer mailbox"
        )
    ),
    "J2-SIGNIN-004": c_signin_004,
    "J2-JOBS-001": c_jobs_001,
    "J2-JOBS-002": c_jobs_002,
    "J2-JOBS-004": c_jobs_004,
    "J2-JOBS-005": c_jobs_005,
    "J3-PROFILE-001": blocked(
        MAILBOX.format(what="an imported candidate's emailed sign-in link")
    ),
    "J3-PROFILE-002": c_profile_002,
    "J3-PROFILE-003": blocked(
        SEEDED.format(
            what="a needs_recovery account, a deleted account and an aged (expired) link"
        ),
        side_bad_signin_token,
    ),
    "J3-PROFILE-004": c_profile_004,
    "J3-ALERTS-001": blocked(
        MAILBOX.format(what="the job alert email and its unsubscribe link")
    ),
    "J3-ALERTS-002": blocked(
        MAILBOX.format(
            what="the application email with the CV attached, in the employer's mailbox"
        )
    ),
    "J3-ALERTS-003": c_alerts_003,
    "J4-ONBOARD-001": blocked(
        MAILBOX.format(what="the company registration link and the approval email")
        + "; approval is also staff-only"
    ),
    "J4-ONBOARD-002": blocked(STAFF.format(what="giving a new company its credits")),
    "J4-ONBOARD-004": blocked(
        SEEDED.format(what="a pending (registered, not yet approved) company account")
    ),
    "J4-NEG-001": c_j4_neg_001,
    "J4-NEG-002": blocked(
        SEEDED.format(
            what="an existing registered company to collide with; the duplicate check runs when the mailed link is opened and the flag shows only to staff"
        )
    ),
    "J4-NEG-003": c_j4_neg_003,
    "J4-NEG-004": c_j4_neg_004,
    "J5-REGISTER-001": blocked(MAILBOX.format(what="the candidate registration link")),
    "J5-REGISTER-002": c_register_002,
    "J5-REGISTER-003": blocked(
        MAILBOX.format(
            what="a real confirmation link to expire / reuse, and the mail an existing address gets"
        ),
        side_bad_register_token,
    ),
    "J5-NEG-001": c_j5_neg_001,
    "J5-NEG-002": c_j5_neg_002,
    "J5-NEG-003": c_j5_neg_003,
    "J5-NEG-004": c_j5_neg_004,
    "J5-NEG-005": c_j5_neg_005,
    "J5-NEG-006": c_j5_neg_006,
    "J6-EMAIL-001": blocked(
        MAILBOX.format(what="every outbound email type delivered to an inbox")
    ),
    "J6-EMAIL-002": blocked(
        MAILBOX.format(
            what="a real bounce / suppression and a real send to hit the daily cap"
        )
    ),
    "J6-PERF-002": c_perf_002,
}


# --------------------------------------------------------------------------- driver


def run_one(case, site, env, ctx) -> dict:
    """One staging_write / inbox row: PASS, FAIL or BLOCKED. A handler that asserted nothing is never a PASS."""
    t0, rec = time.monotonic(), Rec()
    url = ctx.board if ctx else None
    try:
        if env != TARGET:
            raise Blocked(
                f"{case['needs']} cases run against {TARGET} only (never a real site); got --env {env}"
            )
        fn = HANDLERS.get(case["id"])
        if fn is None:
            raise Blocked(f"no automated check is implemented for {case['id']}")
        if ctx is None:
            raise Blocked("no staging context for this row")
        fn(ctx, rec)
        if not rec.checks:
            raise Blocked("the check asserted nothing, so it cannot be a pass")
        row = ms.finish(case, site, env, rec, t0, url=url)
    except Blocked as e:
        if rec.failed:  # an executed assertion failed before the block: the failure wins, never hidden
            row = ms.finish(case, site, env, rec, t0, url=url)
            rec.notes.append(f"also blocked: {mr.short(e, 300)}")
        else:
            row = ms.finish(case, site, env, rec, t0, "BLOCKED", str(e), url)
    except Failed as e:
        row = ms.finish(case, site, env, rec, t0, "FAIL", str(e), url)
    except Exception as e:  # the check itself broke: loud, with the type
        row = ms.finish(
            case,
            site,
            env,
            rec,
            t0,
            "BLOCKED",
            f"check crashed: {type(e).__name__}: {mr.short(e, 200)}",
            url,
        )
    notes = getattr(rec, "partial", None)
    if notes:
        row["evidence"]["partial"] = notes
        if row["status"] == "PASS":
            row["reason"] = mr.short(
                f"PARTIAL: {len(rec.checks)} check(s) passed; NOT RUN: "
                + "; ".join(notes),
                400,
            )
    return row


def cleanup(ctxs: dict) -> dict:
    """Close every job this run created (idempotent). {closed, failed} counts; failures are never silent."""
    out = {"closed": 0, "failed": 0}
    for ctx in ctxs.values():
        for jid in dict.fromkeys(ctx.jobs):
            try:
                r = close_job(ctx, jid)
                out["closed" if r.status == 200 else "failed"] += 1
            except Exception:
                out["failed"] += 1
    return out


def order(tasks: list) -> list:
    """Stable: ordinary cases, then the sign-out case (it ends a shared session), then the rate-limit cases."""
    rank = lambda t: (
        2 if t[0]["id"] in RATE_CASES else 1 if t[0]["id"] in ms.SESSION_ENDERS else 0
    )  # noqa: E731
    return sorted(tasks, key=rank)


def run_all(
    cases: list, sites: list, env: str, gap: float, out_dir, transport=None, log=print
) -> tuple[list, dict]:
    """Every non-live_ro case x site: one row each, none dropped. Returns (rows, info)."""
    envs = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))
    ctxs: dict = {}
    if env == TARGET:
        for s in ("ie", "uk"):
            ctxs[s] = ms.make_ctx(
                TARGET,
                s,
                envs,
                max(1.0, gap) if transport is None else gap,
                Path(out_dir),
                transport,
            )
        for s, c in ctxs.items():
            setup_ctx(c, envs, ctxs["uk" if s == "ie" else "ie"])
    tasks = [
        (c, s)
        for c in cases
        if c["needs"] != "live_ro"
        for s in mr.case_sites(c, sites)
    ]
    rows = []
    try:
        for c, s in order(tasks):
            ctx = ctxs.get("ie" if s == "-" else s)
            if c["needs"] in STAGING_NEEDS:
                row = run_one(c, s, env, ctx)
            else:
                row = ms.run_one(
                    c, s, env, None if s == "-" else ctx
                )
            if row["status"] not in ("PASS", "FAIL", "BLOCKED"):
                row["status"], row["reason"] = (
                    "BLOCKED",
                    f"unexpected status from the check: {row['status']}",
                )
            rows.append(row)
            log(
                f"{c['id']:<18} {s:<2} {row['status']:<8} {mr.short(row['reason'], 110)}",
                flush=True,
            )
    finally:
        info = {
            "cleanup": cleanup(ctxs),
            "requests": sum(c.net.count for c in ctxs.values()),
            "sign_ins": sum(c.sign_ins for c in ctxs.values()),
        }
    assert len(rows) == len(tasks), "row accounting: a case x site row was dropped"
    return rows, info
