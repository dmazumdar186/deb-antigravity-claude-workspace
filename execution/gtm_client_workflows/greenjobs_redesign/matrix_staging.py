"""GreenJobs 97-case matrix: the staging_write and inbox cases, run against staging-gj.

description: Executes the 59 `staging_write` (40) and `inbox` (19) cases of tests/greenjobs_matrix/cases.json on the
  staging-gj boards and returns result rows in the exact shape matrix_run.py emits (it reuses matrix_run.CaseRun).
  Three kinds of access: (1) the public Worker and board-host routes (apply, alerts, account register / sign-in /
  profile / CV / delete, company registration, employer console gate) which need no Access; (2) a real inbox read over
  IMAP for sign-in and confirmation mail sent to plus-aliases `<user>+gjtest-<runid>-<tag>@<domain>` (only messages
  addressed to such an alias are fetched; bodies, links, codes and addresses are never printed or stored: evidence
  holds a hash of the message id, a mail kind and sizes); (3) the staff routes (/api/admin/*) that need Cloudflare
  Access: reached with the smoke service token only where the Worker allows a service token (SERVICE_SCOPES); every
  staff-only route (approve, credits, edit, banners, import) is reported BLOCKED with the exact refusal, never faked.
  Staging only: refuses any env but staging-gj, and the admin/write helpers refuse a live host. Test data carries the
  run id (company names, aliases); candidate accounts are deleted at the end of the run (J3-PROFILE-002), applications
  and pending companies cannot be deleted without staff and stay tagged.
inputs: run_cases(cases, env, gap, out_dir); env GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET (optional, admin routes),
  GMAIL_SMTP_USER / GMAIL_SMTP_APP_PASSWORD (inbox cases). Secrets only from the environment.
outputs: list of rows (matrix_run row shape); per-case JSON evidence is written by matrix_run (no files here).
Directive: directives/gtm_client_workflows/greenjobs_test_matrix.md
"""

from __future__ import annotations

import datetime as dt
import email
import hashlib
import imaplib
import json
import os
import re
import sys
import threading
import time
import uuid
from email import policy
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

STAGING_ENV = "staging-gj"
MAX_CV = 5 * 1024 * 1024
PDF_HEAD = b"%PDF-1.4\n% GreenJobs matrix test CV (synthetic)\n"
LINK_RE = re.compile(r"https?://[^\s<>\"')]+", re.I)


class Blocked(Exception):
    """A case (or part of it) cannot complete here; the message is the exact reason."""


def _mr():
    """matrix_run (CaseRun, short, case_sites, ENVS_PATH). Imported lazily so the unit tests can stub it."""
    import matrix_run  # noqa: WPS433

    return matrix_run


def mask(s: str) -> str:
    """Hide anything address-, token- or link-like before it reaches an error string."""
    s = re.sub(r"[\w.+-]+@[\w.-]+", "<addr>", str(s))
    s = re.sub(r"https?://\S+", "<url>", s)
    return re.sub(r"\b[A-Za-z0-9_\-]{28,}\b", "<tok>", s)


# --------------------------------------------------------------------------- pacing


class Window:
    """At most `limit` hits per `secs` (sliding): wait() sleeps until the next hit is allowed."""

    def __init__(self, limit: int, secs: float, clock=time.monotonic, sleep=time.sleep):
        self.limit, self.secs, self.clock, self.sleep, self.hits = (
            limit,
            secs,
            clock,
            sleep,
            [],
        )

    def wait(self):
        now = self.clock()
        self.hits = [h for h in self.hits if now - h < self.secs]
        if len(self.hits) >= self.limit:
            self.sleep(self.secs - (now - self.hits[0]) + 2)
            now = self.clock()
            self.hits = [h for h in self.hits if now - h < self.secs]
        self.hits.append(self.clock())


# --------------------------------------------------------------------------- inbox (IMAP, alias-only)


class Mail:
    """Read-only IMAP access to messages addressed to a given plus-alias; never exposes bodies."""

    def __init__(
        self,
        user: str | None,
        password: str | None,
        host="imap.gmail.com",
        imap_cls=imaplib.IMAP4_SSL,
    ):
        self.user, self.password, self.host, self.cls = user, password, host, imap_cls

    @property
    def ready(self) -> bool:
        return bool(self.user and self.password and "@" in (self.user or ""))

    def alias(self, run_id: str, tag: str) -> str:
        local, dom = self.user.split("@", 1)
        return f"{local.split('+')[0]}+gjtest-{run_id}-{tag}@{dom}"

    def _fetch(self, alias: str) -> list[dict]:
        if not alias.lower().split("@")[0].count("+gjtest-"):
            raise Blocked("refusing to read a message not addressed to a gjtest alias")
        out = []
        try:
            c = self.cls(self.host)
        except OSError as e:
            raise Blocked(
                f"IMAP {self.host}:993 unreachable from this environment: {type(e).__name__} {e.args[0] if e.args else ''}"
            ) from None
        try:
            c.login(self.user, self.password)
            for box in ("INBOX", '"[Gmail]/Spam"'):
                if c.select(box, readonly=True)[0] != "OK":
                    continue
                typ, data = c.search(None, "HEADER", "TO", f'"{alias}"')
                for num in (data[0] or b"").split():
                    typ, parts = c.fetch(num, "(RFC822)")
                    raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
                    m = email.message_from_bytes(raw, policy=policy.default)
                    if (
                        alias.lower()
                        not in str(m.get("To", "")).lower()
                        + str(m.get("Delivered-To", "")).lower()
                    ):
                        continue  # only mail addressed to the alias
                    out.append(self._digest(m, box))
        finally:
            try:
                c.logout()
            except Exception:  # noqa: BLE001
                pass
        return out

    @staticmethod
    def _digest(m, box) -> dict:
        body, atts = "", []
        for part in m.walk():
            ct = part.get_content_type()
            if part.get_filename():
                atts.append(
                    {
                        "name_len": len(part.get_filename()),
                        "bytes": len(part.get_payload(decode=True) or b""),
                    }
                )
            elif ct in ("text/plain", "text/html"):
                try:
                    body += part.get_content()
                except Exception:  # noqa: BLE001
                    pass
        subj = str(m.get("Subject", ""))
        links = LINK_RE.findall(body)
        return {
            "id": hashlib.sha256(str(m.get("Message-ID", subj)).encode()).hexdigest()[
                :12
            ],
            "box": box,
            "subject": subj,
            "links": links,
            "attachments": atts,
            "date": str(m.get("Date", "")),
        }

    def wait(
        self,
        alias: str,
        match=None,
        timeout=120,
        poll=8,
        clock=time.monotonic,
        sleep=time.sleep,
    ) -> dict | None:
        end = clock() + timeout
        while True:
            for msg in self._fetch(alias):
                if match is None or match(msg):
                    return msg
            if clock() >= end:
                return None
            sleep(poll)

    def count(self, alias: str) -> int:
        return len(self._fetch(alias))


def token_of(link: str) -> str | None:
    q = parse_qs(urlsplit(link).query)
    v = q.get("t")
    return v[0] if v else None


def link_with(msg: dict, needle: str) -> str | None:
    return next((x for x in msg["links"] if needle in x), None)


def pdf_of(n: int) -> bytes:
    return PDF_HEAD + b"0" * max(0, n - len(PDF_HEAD))


def docx_of(n: int) -> bytes:
    head = b"PK\x03\x04" + b"\x00" * 26 + b"word/document.xml"
    return head + b"0" * max(0, n - len(head))


def doc_of(n: int) -> bytes:
    head = bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1])
    return head + b"0" * max(0, n - len(head))


# --------------------------------------------------------------------------- the staging client


class Stage:
    """One staging-gj site: HTTP with pacing, rate-window budgets, fixtures shared between cases."""

    def __init__(
        self,
        site: str,
        cfg: dict,
        mail: Mail,
        run_id: str,
        gap: float,
        http=None,
        access=None,
        sleep=time.sleep,
    ):
        import requests

        self.site, self.mail, self.run_id, self.sleep = site, mail, run_id, sleep
        self.worker = cfg["worker_urls"][site].rstrip("/")
        self.board = cfg["board_urls"][site].rstrip("/")
        for h in (self.worker, self.board):
            if "greenjobs.ie" in h or "greenjobs.co.uk" in h:
                raise RuntimeError("refused: live host in a staging run")
        self.s = http or requests.Session()
        self.gap = max(1.0, gap)
        self.last = 0.0
        self.access = access if access is not None else self._access_headers()
        self.reg_win = Window(5, 600, sleep=sleep)  # RATE_REGISTER_PER_10MIN
        self.apply_win = Window(5, 600, sleep=sleep)  # RATE_APPLY_PER_10MIN
        self.signin_win = Window(5, 600, sleep=sleep)
        self.fx: dict = {}
        self.seen_mail_kinds: set = set()
        self._access_state: tuple | None = None

    @staticmethod
    def _access_headers():
        cid, sec = os.environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID"), os.environ.get(
            "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"
        )
        return (
            {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec}
            if cid and sec
            else {}
        )

    def req(self, method: str, url: str, headers=None, pace=True, **kw):
        if pace:
            d = self.last + self.gap - time.monotonic()
            if d > 0:
                self.sleep(d)
            self.last = time.monotonic()
        h = {"User-Agent": "GreenJobsMatrixBot/1.0 (staging)", **(headers or {})}
        kw.setdefault("timeout", 40)
        kw.setdefault("allow_redirects", False)
        return self.s.request(method, url, headers=h, **kw)

    # -- public / board routes
    def acct(self, path: str = "/") -> str:
        return f"{self.board}/{self.site}/account{path}"

    def post_form(self, url: str, data: dict, cookie: str = "", files=None):
        h = {"Origin": self.board, "Accept": "application/json"}
        if cookie:
            h["Cookie"] = cookie
        return self.req("POST", url, h, data=data, files=files)

    def register(self, kind: str, data: dict):
        self.reg_win.wait()
        path = "/register" if kind == "candidate" else "/register-company"
        return self.post_form(self.acct(path), data)

    def verify_signup(self, token: str):
        return self.post_form(self.acct("/register/verify"), {"t": token})

    @staticmethod
    def cookie_of(r) -> str:
        return (r.headers.get("set-cookie") or "").split(";")[0]

    def home(self, cookie: str):
        r = self.req(
            "GET", self.acct("/"), {"Accept": "application/json", "Cookie": cookie}
        )
        try:
            return r, r.json()
        except ValueError:
            return r, {}

    # -- worker api
    def worker_origin(self) -> dict:
        return {"Origin": self.board}

    def email_job(self) -> str:
        if "job" not in self.fx:
            r = self.req(
                "GET", f"{self.worker}/api/jobs?limit=60", self.worker_origin()
            )
            jobs = (r.json() or {}).get("jobs", []) if r.status_code == 200 else []
            for j in jobs:
                g = self.req(
                    "GET", f"{self.worker}/api/jobs/{j['id']}", self.worker_origin()
                )
                if g.status_code == 200 and g.json().get("apply_mode") == "email":
                    self.fx["job"] = j["id"]
                    break
            else:
                raise Blocked(
                    f"no live email-apply job on {self.site} staging (HTTP {r.status_code}, {len(jobs)} jobs listed)"
                )
        return self.fx["job"]

    def apply(
        self,
        job_id: str,
        email_addr: str,
        cv: bytes | None,
        fname="cv.pdf",
        ctype="application/pdf",
        name="Matrix Test",
        note="matrix test",
        extra=None,
    ):
        self.apply_win.wait()
        fields = {
            "job_id": job_id,
            "name": name,
            "email": email_addr,
            "cover_note": note,
            "consent": "yes",
            "ts": str(int(time.time() * 1000) - 5000),
            **(extra or {}),
        }
        files = {"cv": (fname, cv, ctype)} if cv is not None else None
        r = self.req(
            "POST",
            f"{self.worker}/api/apply",
            self.worker_origin(),
            data=fields,
            files=files,
        )
        try:
            return r, r.json()
        except ValueError:
            return r, {}

    # -- staff routes
    def admin_probe(self):
        """(ok, detail): can the service token reach the staff console on the board host."""
        if self._access_state is None:
            if not self.access:
                self._access_state = (
                    False,
                    "GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET not set",
                )
            else:
                r = self.req("GET", f"{self.board}/api/admin/jobs?limit=1", self.access)
                ok = r.status_code == 200
                self._access_state = (
                    ok,
                    f"HTTP {r.status_code} from {urlsplit(self.board).hostname}/api/admin/jobs"
                    + ("" if ok else " (Cloudflare Access rejected the service token)"),
                )
        return self._access_state

    def admin(self, method: str, path: str, body: dict | None, key: str):
        h = {
            **self.access,
            "Origin": self.board,
            "Content-Type": "application/json",
            "Idempotency-Key": str(
                uuid.uuid5(uuid.NAMESPACE_URL, f"{self.run_id}:{key}")
            ),
        }
        return self.req(method, self.board + path, h, data=json.dumps(body or {}))


def need_admin(S: Stage):
    ok, detail = S.admin_probe()
    if not ok:
        raise Blocked("staff console unreachable for the service token: " + detail)


STAFF_ONLY = "staff-only route (Access staff identity: people approve, set credits, edit; index.js admin() refuses a service token with 403)"


def staff_only(S: Stage, what: str):
    ok, detail = S.admin_probe()
    raise Blocked(
        f"{what} needs a staff Access identity: {STAFF_ONLY}; service-token probe: {detail}"
    )


# --------------------------------------------------------------------------- fixtures


def _candidate(S: Stage, run):
    """One registered candidate (alias inbox, verified, signed in). Shared by the account cases."""
    if "cand" in S.fx:
        return S.fx["cand"]
    if not S.mail.ready:
        raise Blocked(
            "GMAIL_SMTP_USER / GMAIL_SMTP_APP_PASSWORD not set: no inbox to receive the sign-up link"
        )
    alias = S.mail.alias(S.run_id, f"cand-{S.site}")
    r = S.register(
        "candidate",
        {"name": f"Matrix Test {S.run_id}", "email": alias, "privacy": "yes"},
    )
    fx = {"alias": alias, "reg_status": r.status_code, "reg_text": r.text[:200]}
    run.check("register_accepted", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise Blocked(f"candidate register HTTP {r.status_code}: {mask(r.text[:120])}")
    m = S.mail.wait(alias, lambda x: link_with(x, "register/verify"))
    if not m:
        raise Blocked(
            "no sign-up mail reached the alias inbox within 120 s (staging mail may be dry-run or suppressed)"
        )
    S.seen_mail_kinds.add("signup_confirm")
    fx.update(
        mail_id=m["id"],
        received=m["date"],
        token=token_of(link_with(m, "register/verify")),
    )
    v = S.verify_signup(fx["token"])
    fx["cookie"] = Stage.cookie_of(v)
    fx["verify_status"] = v.status_code
    S.fx["cand"] = fx
    return fx


def _company(S: Stage, run):
    if "comp" in S.fx:
        return S.fx["comp"]
    if not S.mail.ready:
        raise Blocked(
            "GMAIL_SMTP_USER / GMAIL_SMTP_APP_PASSWORD not set: no inbox to receive the company confirmation"
        )
    alias = S.mail.alias(S.run_id, f"comp-{S.site}")
    name = f"GJTEST Co. & Sons (R&D) {S.run_id}"
    data = {
        "company_name": name,
        "contact_name": f"Matrix Test {S.run_id}",
        "email": alias,
        "phone": "+353 1 555 0100",
        "website": "https://example.com",
        "sites": S.site,
        "privacy": "yes",
    }
    r = S.register("company", data)
    fx = {"alias": alias, "name": name, "reg_status": r.status_code}
    run.check("register_accepted", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise Blocked(f"company register HTTP {r.status_code}: {mask(r.text[:120])}")
    m = S.mail.wait(alias, lambda x: link_with(x, "register/verify"))
    if not m:
        raise Blocked(
            "no company confirmation mail reached the alias inbox within 120 s"
        )
    S.seen_mail_kinds.add("company_confirm")
    fx.update(mail_id=m["id"], token=token_of(link_with(m, "register/verify")))
    v = S.verify_signup(fx["token"])
    fx.update(verify_status=v.status_code, cookie=Stage.cookie_of(v))
    S.fx["comp"] = fx
    return fx


# --------------------------------------------------------------------------- cases


def sub_blocked(run, name, fn):
    with run.sub(name):
        fn()


def c_signin_staff(S, run):
    """J1-SIGNIN-001..006, 009, 010: the Access one-time PIN goes to a staff address; the matrix inbox is not one."""
    with run.sub("access_otp"):
        raise Blocked(
            "the Cloudflare Access one-time PIN is emailed only to an Access-listed staff address (redacted, operator-held); "
            "the test inbox's plus-aliases are not Access-allowed identities, and only mail to a gjtest alias may be read"
        )


def c_signin_008(S, run):
    """Unlisted email refused: no mail reaches the unlisted alias, /admin stays behind Access."""
    with run.sub("unlisted_alias"):
        if not S.mail.ready:
            raise Blocked("inbox credentials not set")
        r = S.req("GET", f"{S.board}/admin/")
        run.check(
            "admin_behind_access",
            r.status_code in (302, 401, 403),
            f"HTTP {r.status_code} without credentials",
            S.board + "/admin/",
        )
        loc = r.headers.get("location", "")
        run.check(
            "redirect_is_access_login",
            r.status_code != 302 or "cloudflareaccess.com" in loc,
            "redirect host " + (urlsplit(loc).hostname or "-"),
        )
        alias = S.mail.alias(S.run_id, f"unlisted-{S.site}")
        n = S.mail.count(alias)
        run.check(
            "no_mail_to_unlisted_alias",
            n == 0,
            f"{n} messages for the alias (no Access login was requested for it)",
        )
        run.note(
            "the Access login form was not driven for the alias: it is not an allowed identity, so the refusal is Access's by policy"
        )


def c_post_blocked(S, run):
    with run.sub("staff_job_console"):
        need_admin(S)
        raise Blocked("job console flow not reachable: " + STAFF_ONLY)


def c_post_005(S, run):
    with run.sub("job_post_refusals"):
        need_admin(S)
        bad = S.admin("POST", "/api/admin/jobs", {"title": ""}, "post-missing")
        run.check(
            "missing_fields_400", bad.status_code == 400, f"HTTP {bad.status_code}"
        )
        hostile = {
            "title": f"GJTEST hostile {S.run_id}",
            "employer": "GreenJobs Matrix",
            "location": "Dublin",
            "summary": "x",
            "description": "<script>alert(1)</script><b>ok</b>",
            "status": "draft",
            "sectors": ["Environmental science & consulting"],
            "apply_mode": "email",
            "apply_email": "matrix@example.com",
        }
        r = S.admin("POST", "/api/admin/jobs", hostile, "post-hostile")
        run.check(
            "hostile_html_accepted_or_refused_not_5xx",
            r.status_code < 500,
            f"HTTP {r.status_code}",
        )
        jid = (r.json() or {}).get("id") if r.status_code in (200, 201) else None
        if jid:
            g = S.admin("GET", f"/api/admin/jobs/{jid}", None, "post-hostile-get")
            run.check(
                "script_stripped",
                "<script" not in g.text.lower(),
                "stored description has no <script",
            )
            S.admin("POST", f"/api/admin/jobs/{jid}/close", {}, "post-hostile-close")
        big = S.admin(
            "POST", "/api/admin/jobs", {**hostile, "title": "x" * 5000}, "post-long"
        )
        run.check(
            "overlong_refused", big.status_code in (400, 413), f"HTTP {big.status_code}"
        )


def c_company_logo(S, run):
    with run.sub("logo_upload"):
        staff_only(
            S,
            "company logo upload (no route in the Worker for a service token or an unauthenticated caller; staff console)",
        )


def c_register_neg(S, run, cid):
    """J4-NEG-003 / J5-NEG-002: bad input refused with field errors (JSON)."""
    if cid == "J5-NEG-002":
        with run.sub("bad_email"):
            for bad in ("not-an-email", "a@b", "x" * 300 + "@example.com"):
                r = S.register(
                    "candidate", {"name": "Matrix Test", "email": bad, "privacy": "yes"}
                )
                j = _json(r)
                run.check(
                    f"bad_email_{len(bad)}",
                    r.status_code == 400
                    and j.get("error") == "invalid_input"
                    and "email" in j.get("fields", []),
                    f"HTTP {r.status_code} fields={j.get('fields')}",
                )
        return
    base = {
        "company_name": f"GJTEST Bad {S.run_id}",
        "contact_name": "Matrix Test",
        "email": "bad-input@example.com",
        "phone": "+353 1 555 0100",
        "website": "https://example.com",
        "sites": S.site,
        "privacy": "yes",
    }
    for name, patch, field in (
        ("email", {"email": "nope"}, "email"),
        ("phone", {"phone": "abc"}, "phone"),
        ("website", {"website": "javascript:alert(1)"}, "website"),
        ("length", {"company_name": "x" * 400}, "company_name"),
    ):
        with run.sub(f"bad_{name}"):
            r = S.register("company", {**base, **patch})
            j = _json(r)
            run.check(
                f"refused_{name}",
                r.status_code == 400 and field in j.get("fields", []),
                f"HTTP {r.status_code} fields={j.get('fields')}",
            )


def _json(r):
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def c_neg_001_company(S, run):
    with run.sub("company_edge_input"):
        c = company(S, run)
        run.check(
            "register_accepted",
            c["reg_status"] == 200,
            f"HTTP {c['reg_status']}; name has punctuation (& . ( )), alias is a plus-address",
        )
        run.check(
            "confirm_link_works",
            c["verify_status"] == 200,
            f"HTTP {c['verify_status']}",
        )
        run.check(
            "session_issued",
            c["cookie"].startswith("__Host-"),
            "session cookie set after confirm",
        )


def c_neg_002_company(S, run):
    with run.sub("duplicate_company"):
        c = company(S, run)
        alias = S.mail.alias(S.run_id, f"comp2-{S.site}")
        r = S.register(
            "company",
            {
                "company_name": c["name"],
                "contact_name": "Matrix Dup",
                "email": alias,
                "phone": "+353 1 555 0100",
                "sites": S.site,
                "privacy": "yes",
            },
        )
        run.check(
            "second_request_answered", r.status_code == 200, f"HTTP {r.status_code}"
        )
        m = S.mail.wait(alias, lambda x: link_with(x, "register/verify"))
        if not m:
            raise Blocked("no confirmation mail for the duplicate-name registration")
        v = S.verify_signup(token_of(link_with(m, "register/verify")))
        j = _json(v)
        refused = (
            v.status_code in (409,)
            or "duplicate" in json.dumps(j).lower()
            or "near" in json.dumps(j).lower()
        )
        run.check(
            "duplicate_refused_or_flagged",
            refused,
            f"HTTP {v.status_code} body keys={sorted(j)[:6]} (409 or a near-match flag expected)",
        )


def c_onboard_001(S, run):
    with run.sub("register_and_pending"):
        c = company(S, run)
        run.check(
            "confirm_mail_received", bool(c["mail_id"]), f"message {c['mail_id']}"
        )
        r, j = S.home(c["cookie"])
        run.check(
            "pending_state_shown",
            r.status_code == 200,
            f"HTTP {r.status_code} account home after confirm",
        )
    with run.sub("staff_approve"):
        staff_only(
            S,
            "approve and the 'approved' email (POST /api/admin/registrations/:id/approve)",
        )


def c_onboard_004(S, run):
    with run.sub("pending_cannot_post"):
        c = company(S, run)
        g = S.req(
            "GET",
            f"{S.board}/api/employer/jobs",
            {"Cookie": c["cookie"], "Accept": "application/json"},
        )
        run.check(
            "pending_console_refused",
            g.status_code in (403, 404)
            and (g.status_code == 404 or _json(g).get("error") == "pending_approval"),
            f"HTTP {g.status_code} error={_json(g).get('error')}",
        )
        p = S.req(
            "POST",
            f"{S.board}/api/employer/jobs",
            {
                "Cookie": c["cookie"],
                "Origin": S.board,
                "Content-Type": "application/json",
            },
            data=json.dumps({"title": "x"}),
        )
        run.check(
            "pending_post_refused",
            p.status_code in (402, 403, 404),
            f"HTTP {p.status_code} error={_json(p).get('error')}",
        )
    with run.sub("no_approval_mail_before_approval"):
        c = company(S, run)
        a = S.mail.alias(S.run_id, f"comp-{S.site}")
        bad = [m for m in S.mail._fetch(a) if re.search(r"approv", m["subject"], re.I)]
        run.check(
            "no_approval_mail",
            not bad,
            f"{len(bad)} approval-subject messages for the alias",
        )
    with run.sub("tampered_link_refused"):
        v = S.verify_signup("x" * 40)
        run.check("bad_link_400", v.status_code == 400, f"HTTP {v.status_code}")
    with run.sub("reused_link_refused"):
        c = company(S, run)
        v = S.verify_signup(c["token"])
        run.check(
            "reused_link_400",
            v.status_code == 400
            and _json(v).get("reason") in ("used", "invalid", "expired"),
            f"HTTP {v.status_code} reason={_json(v).get('reason')}",
        )


def c_neg_004(S, run):
    with run.sub("post_before_approval"):
        c = company(S, run)
        p = S.req(
            "POST",
            f"{S.board}/api/employer/jobs",
            {
                "Cookie": c["cookie"],
                "Origin": S.board,
                "Content-Type": "application/json",
            },
            data=json.dumps({"title": "x"}),
        )
        run.check(
            "refused_403_402",
            p.status_code in (402, 403),
            f"HTTP {p.status_code} error={_json(p).get('error')}",
        )


def c_register_001(S, run):
    with run.sub("register_signin"):
        c = candidate(S, run)
        run.check(
            "mail_received",
            bool(c["mail_id"]),
            f"message {c['mail_id']} received {c['received'][:31]}",
        )
        run.check(
            "confirm_link_ok",
            c["verify_status"] == 200 and c["cookie"].startswith("__Host-"),
            f"HTTP {c['verify_status']}",
        )
        r, j = S.home(c["cookie"])
        run.check(
            "profile_page",
            r.status_code == 200 and bool(j.get("signed_in")),
            f"HTTP {r.status_code} signed_in={j.get('signed_in')}",
        )
        run.check(
            "profile_has_name",
            bool(((j.get("account") or {}).get("first_name") or "")),
            "first name stored",
        )


def c_register_003(S, run):
    with run.sub("reused_link"):
        c = candidate(S, run)
        v = S.verify_signup(c["token"])
        run.check("reused_link_refused", v.status_code == 400, f"HTTP {v.status_code}")
    with run.sub("existing_address_no_enumeration"):
        c = candidate(S, run)
        before = S.mail.count(c["alias"])
        r = S.register(
            "candidate",
            {"name": f"Matrix Test {S.run_id}", "email": c["alias"], "privacy": "yes"},
        )
        run.check(
            "answer_same_200",
            r.status_code == 200,
            f"HTTP {r.status_code} (same 200 answer as a new address)",
        )
        m = S.mail.wait(
            c["alias"],
            lambda x: x["id"] != c["mail_id"] and bool(x["links"]),
            timeout=120,
        )
        run.check(
            "sign_in_mail_instead",
            m is not None,
            f"{'second mail received' if m else 'no second mail'} (had {before})",
        )
        if m:
            S.seen_mail_kinds.add("existing_account_signin")
            run.check(
                "not_a_second_signup_link",
                link_with(m, "register/verify") is None
                or token_of(link_with(m, "register/verify")) != c["token"],
                "link is a fresh sign-in/verify link, not the used sign-up one",
            )


def c_register_002(S, run):
    c = candidate(S, run)
    r, j = S.home(c["cookie"])
    csrf = j.get("csrf", "")
    job = S.email_job()
    for ext, ctype, mk in (
        ("pdf", "application/pdf", pdf_of),
        ("doc", "application/msword", doc_of),
        (
            "docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            docx_of,
        ),
    ):
        with run.sub(f"cv_{ext}"):
            up = S.req(
                "POST",
                S.acct("/cv"),
                {
                    "Origin": S.board,
                    "Accept": "application/json",
                    "Cookie": c["cookie"],
                },
                data={"csrf": csrf},
                files={"cv": (f"cv.{ext}", mk(MAX_CV), ctype)},
            )
            run.check(
                f"upload_{ext}_at_5mb",
                up.status_code == 200 and _json(up).get("version", 0) >= 1,
                f"HTTP {up.status_code} version={_json(up).get('version')}",
            )
            alias = S.mail.alias(S.run_id, f"apply-{ext}-{S.site}")
            ar, aj = S.apply(job, alias, mk(MAX_CV), f"cv.{ext}", ctype)
            run.check(
                f"apply_{ext}",
                ar.status_code in (200, 201),
                f"HTTP {ar.status_code} delivery={aj.get('delivery')}",
            )
    with run.sub("alerts_receipt"):
        raise Blocked(
            "'receive alerts': the daily alert digest is sent by the scheduled cron, which a test cannot trigger; sign-up mail is covered by J3-ALERTS-001"
        )


def c_neg_001_apply(S, run):
    with run.sub("edge_apply"):
        job = S.email_job()
        alias = S.mail.alias(S.run_id, f"edge-{S.site}")
        r, j = S.apply(job, alias, pdf_of(MAX_CV))
        run.check(
            "plus_address_cv_5mb_accepted",
            r.status_code in (200, 201),
            f"HTTP {r.status_code} delivery={j.get('delivery')}",
        )
        S.fx["edge_alias"] = alias
        r2, j2 = S.apply(job, alias, pdf_of(2000))
        run.check(
            "apply_once_one_row",
            r2.status_code == 200 and j2.get("status") == "already_received",
            f"second HTTP {r2.status_code} status={j2.get('status')}",
        )


def c_neg_003(S, run):
    job = S.email_job()
    with run.sub("oversize"):
        r, j = S.apply(
            job, S.mail.alias(S.run_id, f"big-{S.site}"), pdf_of(MAX_CV + 400 * 1024)
        )
        run.check(
            "oversize_413",
            r.status_code == 413,
            f"HTTP {r.status_code} error={j.get('error')}",
        )
    with run.sub("wrong_type"):
        r, j = S.apply(
            job,
            S.mail.alias(S.run_id, f"txt-{S.site}"),
            b"just text, not a CV" * 20,
            "cv.txt",
            "text/plain",
        )
        run.check(
            "wrong_type_415_or_400",
            r.status_code in (400, 415),
            f"HTTP {r.status_code} error={j.get('error')}",
        )


def c_neg_004(S, run):  # double apply
    with run.sub("double_apply"):
        job = S.email_job()
        alias = S.mail.alias(S.run_id, f"dbl-{S.site}")
        a, aj = S.apply(job, alias, pdf_of(3000))
        b, bj = S.apply(job, alias.upper().replace("+GJTEST", "+gjtest"), pdf_of(3000))
        run.check(
            "first_accepted", a.status_code in (200, 201), f"HTTP {a.status_code}"
        )
        run.check(
            "second_deduplicated",
            b.status_code == 200 and bj.get("status") == "already_received",
            f"HTTP {b.status_code} status={bj.get('status')}",
        )


def c_neg_005(S, run):
    with run.sub("hostile_fields"):
        job = S.email_job()
        probes = [
            ("script", "<script>alert(1)</script>", "nm"),
            ("sql", "x'); DROP TABLE applications;--", "nm"),
            ("crlf_name", "Matrix\r\nBcc: attacker@example.com", "nm"),
            ("note_script", "ok", "<img src=x onerror=alert(1)>"),
        ]
        for tag, name, note in probes:
            r, j = S.apply(
                job,
                S.mail.alias(S.run_id, f"h{tag}-{S.site}"),
                pdf_of(2000),
                name=name if tag != "note_script" else "Matrix Test",
                note=note if tag == "note_script" else "n",
            )
            body = r.text
            run.check(f"{tag}_not_5xx", r.status_code < 500, f"HTTP {r.status_code}")
            run.check(
                f"{tag}_not_reflected_raw",
                "<script>" not in body and "onerror=" not in body,
                "response carries no raw markup",
            )
            if tag == "crlf_name":
                run.check(
                    "crlf_refused",
                    r.status_code in (400, 422),
                    f"HTTP {r.status_code} (header injection refused)",
                )


def c_neg_006(S, run):
    with run.sub("apply_rate_limit"):
        job = S.email_job()
        codes = []
        # past the per-IP window: ignore our own pacing window here, the point is to cross the limit
        S.apply_win.hits = []
        for i in range(8):
            S.apply_win.hits = []
            r, _ = S.apply(job, S.mail.alias(S.run_id, f"rl{i}-{S.site}"), pdf_of(1500))
            codes.append(r.status_code)
            if r.status_code == 429:
                break
        run.check("429_past_limit", 429 in codes, f"status sequence {codes}")
        run.check("never_5xx", all(c < 500 for c in codes), f"max {max(codes)}")
        S.fx["rate_limited_at"] = time.monotonic()


def c_perf_002(S, run):
    with run.sub("burst"):
        out, lock = [], threading.Lock()

        def hit():
            try:
                r = S.req(
                    "POST",
                    f"{S.worker}/api/alerts",
                    {**S.worker_origin(), "Content-Type": "application/json"},
                    pace=False,
                    data=json.dumps({"email": "nope", "consent": False}),
                )
                code = r.status_code
            except Exception as e:  # noqa: BLE001
                code = f"ERR {type(e).__name__}"
            with lock:
                out.append(code)

        ts = [threading.Thread(target=hit) for _ in range(40)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        n5 = sum(1 for c in out if isinstance(c, int) and c >= 500)
        n429 = sum(1 for c in out if c == 429)
        nerr = sum(1 for c in out if isinstance(c, str))
        run.check("no_5xx", n5 == 0, f"{n5} of {len(out)} responses were 5xx")
        run.check("limit_returns_429", n429 > 0, f"{n429} x HTTP 429 of {len(out)}")
        run.check("no_transport_errors", nerr == 0, f"{nerr} transport errors")


def c_alerts_001(S, run):
    with run.sub("signup_confirm_unsubscribe"):
        if not S.mail.ready:
            raise Blocked("inbox credentials not set")
        alias = S.mail.alias(S.run_id, f"alert-{S.site}")
        r = S.req(
            "POST",
            f"{S.worker}/api/alerts",
            {**S.worker_origin(), "Content-Type": "application/json"},
            data=json.dumps({"email": alias, "keywords": "engineer", "consent": True}),
        )
        first = r.status_code
        if first >= 500:  # one retry: tells a transient 5xx from a standing defect
            S.sleep(20)
            r = S.req(
                "POST",
                f"{S.worker}/api/alerts",
                {**S.worker_origin(), "Content-Type": "application/json"},
                data=json.dumps(
                    {"email": alias, "keywords": "engineer", "consent": True}
                ),
            )
        run.check(
            "signup_202",
            r.status_code == 202,
            f"HTTP {r.status_code}"
            + (f" (first try {first})" if first != r.status_code else ""),
        )
        m = S.mail.wait(alias, lambda x: any("/api/alerts/" in l for l in x["links"]))
        if not m:
            raise Blocked("no alert confirmation mail reached the alias within 120 s")
        S.seen_mail_kinds.add("alert_confirm")
        run.check("confirm_mail_received", True, f"message {m['id']}")
        conf = link_with(m, "/api/alerts/confirm")
        t = token_of(conf) if conf else None
        c = S.req(
            "POST",
            f"{S.worker}/api/alerts/confirm",
            S.worker_origin(),
            data={"t": t or ""},
        )
        run.check("confirm_ok", c.status_code == 200, f"HTTP {c.status_code}")
        un = link_with(m, "/api/alerts/unsubscribe")
        if un:
            u = S.req(
                "POST",
                f"{S.worker}/api/alerts/unsubscribe?t={token_of(un)}",
                S.worker_origin(),
            )
            run.check("unsubscribe_ok", u.status_code == 200, f"HTTP {u.status_code}")
            S.seen_mail_kinds.add("unsubscribe")
        else:
            run.check(
                "unsubscribe_link_in_mail",
                False,
                "no unsubscribe link in the confirmation mail",
            )
    with run.sub("alert_digest_mail"):
        raise Blocked(
            "the alert digest mail is produced by the scheduled cron tick; no endpoint triggers it for a test alias, so 'receive alert in real inbox' is not observable"
        )


def c_alerts_003(S, run):
    with run.sub("tampered_unsubscribe"):
        r = S.req(
            "POST",
            f"{S.worker}/api/alerts/unsubscribe?t=" + "A" * 60,
            S.worker_origin(),
        )
        run.check("tampered_400", r.status_code == 400, f"HTTP {r.status_code}")
        r2 = S.req(
            "POST",
            f"{S.worker}/api/alerts/confirm",
            S.worker_origin(),
            data={"t": "A" * 60},
        )
        run.check(
            "tampered_confirm_400", r2.status_code == 400, f"HTTP {r2.status_code}"
        )
    with run.sub("ledger"):
        raise Blocked(
            "'no list_mail_ledger row' / 'no alert after unsubscribe' are D1 facts; no endpoint exposes the ledger and the service token has no D1 read"
        )


def c_alerts_002(S, run):
    with run.sub("employer_application_mail"):
        job = S.email_job()
        r, j = S.apply(job, S.mail.alias(S.run_id, f"app-{S.site}"), pdf_of(4000))
        run.check(
            "apply_recorded",
            r.status_code in (200, 201),
            f"HTTP {r.status_code} delivery={j.get('delivery')}",
        )
        if j.get("delivery") == "dry_run":
            raise Blocked(
                "staging delivers applications DRY_RUN (delivery=dry_run): the employer mail with the CV is never sent, so no attachment can arrive"
            )


def c_signin_004(S, run):
    with run.sub("no_enumeration"):
        c = candidate(S, run)
        known = S.signin_post(c["alias"])
        unknown = S.signin_post(S.mail.alias(S.run_id, f"nobody-{S.site}"))
        run.check(
            "same_status",
            known.status_code == unknown.status_code == 200,
            f"known {known.status_code} unknown {unknown.status_code}",
        )
        run.check(
            "same_body",
            _norm(known) == _norm(unknown),
            "identical response (message key and shape)",
        )
    with run.sub("bad_links"):
        v = S.post_form(S.acct("/verify"), {"t": "A" * 60})
        run.check("tampered_link_400", v.status_code == 400, f"HTTP {v.status_code}")
    with run.sub("employer_states"):
        raise Blocked(
            "disabled login / needs_recovery / rejected-registration sign-in need a staff-created or staff-rejected account (staff-only route); only unknown-address and bad-link are reachable"
        )


def _norm(r):
    j = _json(r)
    return (
        json.dumps({k: v for k, v in j.items() if k not in ("csrf",)}, sort_keys=True)
        if j
        else re.sub(r"\s+", " ", r.text)[:200]
    )


def c_profile_002(S, run):
    c = candidate(S, run)
    r, j = S.home(c["cookie"])
    csrf = j.get("csrf", "")
    with run.sub("edit_profile"):
        e = S.post_form(
            S.acct("/profile"),
            {
                "csrf": csrf,
                "first_name": "Matrix",
                "last_name": f"Edit{S.run_id[:4]}",
                "headline": "GJTEST headline",
            },
            c["cookie"],
        )
        run.check("edit_ok", e.status_code == 200, f"HTTP {e.status_code}")
        _, j2 = S.home(c["cookie"])
        run.check(
            "edit_visible",
            (j2.get("account") or {}).get("headline") == "GJTEST headline"
            or "GJTEST headline" in json.dumps(j2),
            "headline readable after edit",
        )
    with run.sub("cv_upload_replace"):
        v = []
        for n in (3000, 4000):
            up = S.req(
                "POST",
                S.acct("/cv"),
                {
                    "Origin": S.board,
                    "Accept": "application/json",
                    "Cookie": c["cookie"],
                },
                data={"csrf": csrf},
                files={"cv": ("cv.pdf", pdf_of(n), "application/pdf")},
            )
            v.append(_json(up).get("version"))
            run.check(f"cv_upload_{n}", up.status_code == 200, f"HTTP {up.status_code}")
        run.check(
            "cv_version_increments",
            all(isinstance(x, int) for x in v) and v[1] > v[0],
            f"versions {v}",
        )
    # deletion happens in the shared cleanup (cleanup_candidate): J3-PROFILE-003 needs the live account first.
    with run.sub("delete_account"):
        d = S.post_form(
            S.acct("/delete"), {"csrf": csrf, "confirm": "delete"}, c["cookie"]
        )
        run.check("delete_ok", d.status_code == 200, f"HTTP {d.status_code}")
        S.fx["cand_deleted"] = d.status_code == 200
        _, j3 = S.home(c["cookie"])
        run.check(
            "session_ends", not j3.get("signed_in"), "no longer signed in after delete"
        )


def c_profile_003(S, run):
    with run.sub("deleted_account_signin"):
        c = candidate(S, run)
        if not S.fx.get("cand_deleted"):
            raise Blocked(
                "deleted-account precondition missing (J3-PROFILE-002 did not delete)"
            )
        r = S.signin_post(c["alias"])
        run.check("answer_same_200", r.status_code == 200, f"HTTP {r.status_code}")
        v = S.post_form(S.acct("/verify"), {"t": c["token"]})
        run.check("old_link_refused", v.status_code == 400, f"HTTP {v.status_code}")
    with run.sub("expired_link"):
        v = S.post_form(S.acct("/verify"), {"t": "A" * 60})
        run.check("garbage_link_400", v.status_code == 400, f"HTTP {v.status_code}")
    with run.sub("needs_recovery"):
        raise Blocked(
            "a needs_recovery account exists only from an import flagged by staff; none can be created from outside"
        )


def c_profile_004(S, run):
    with run.sub("hostile_profile"):
        c = candidate(S, run)
        if S.fx.get("cand_deleted"):
            raise Blocked("candidate fixture already deleted by J3-PROFILE-002")
        r, j = S.home(c["cookie"])
        csrf = j.get("csrf", "")
        before = (j.get("account") or {}).get("headline")
        for tag, data in (
            ("long", {"headline": "x" * 500}),
            ("markup", {"headline": "<script>alert(1)</script>"}),
            ("phone", {"phone": "abc;drop"}),
        ):
            e = S.post_form(S.acct("/profile"), {"csrf": csrf, **data}, c["cookie"])
            run.check(
                f"{tag}_400",
                e.status_code == 400,
                f"HTTP {e.status_code} fields={_json(e).get('fields')}",
            )
        _, j2 = S.home(c["cookie"])
        run.check(
            "stored_unchanged",
            (j2.get("account") or {}).get("headline") == before,
            "headline unchanged after refused edits",
        )


def c_email_001(S, run):
    want = {
        "staff_code",
        "signin_link",
        "approval",
        "application_cv",
        "alert",
        "confirm",
        "unsubscribe_confirm",
        "ops_alert",
    }
    got = {
        "signup_confirm": "confirm",
        "company_confirm": "confirm",
        "alert_confirm": "alert",
        "existing_account_signin": "signin_link",
    }
    seen = {got[k] for k in S.seen_mail_kinds if k in got}
    if not seen:
        with run.sub("types_received"):
            raise Blocked(
                "no mail type was observable this run: the inbox was unreachable (IMAP imap.gmail.com:993 connection refused from this environment) "
                "or no mail arrived; staff code, approval, application+CV, unsubscribe confirm and ops alert also have no external trigger"
            )
        return
    with run.sub("types_received"):
        run.check(
            "confirm_received",
            "confirm" in seen,
            "sign-up / company confirmation mail received",
        )
        run.check(
            "alert_mail_received", "alert" in seen, "alert confirmation mail received"
        )
        missing = sorted(want - seen)
        raise Blocked(
            f"types not observable: {', '.join(missing)} (staff code: Access to staff only; approval: staff-only route; application+CV: DRY_RUN; "
            "unsubscribe confirm / ops alert: no trigger without staff/cron). Received this run: "
            + ", ".join(sorted(seen))
        )


def c_email_002(S, run):
    with run.sub("suppression_cap"):
        raise Blocked(
            "bounce/suppression, the daily cap and the retry cron are D1 + scheduler facts (mail_events); no external trigger or read exists. Suppressed-address re-send is unit-tested in the Worker repo"
        )


def c_staff(what):
    def h(S, run):
        with run.sub("staff_flow"):
            need_admin(S)
            staff_only(S, what)

    return h


def c_employer_blocked(what):
    def h(S, run):
        with run.sub("employer_flow"):
            raise Blocked(
                f"{what}: needs an approved employer with credits; approval and credits are staff-only (index.js admin(): service token refused), so no employer console session can be created from outside"
            )

    return h


def c_signin_employer(S, run):
    with run.sub("employer_signin_link"):
        raise Blocked(
            "existing migrated employer logins are redacted, operator-held addresses; the matrix inbox cannot receive their links, and a new employer cannot be approved without staff"
        )


def c_profile_001(S, run):
    with run.sub("imported_candidate"):
        raise Blocked(
            "an imported candidate with migrated data lives under its own (redacted) address; the test alias has no imported account and importing is staff-only (POST /api/admin/import)"
        )


# --------------------------------------------------------------------------- dispatch

SIGNIN_STAFF = (
    "J1-SIGNIN-001",
    "J1-SIGNIN-002",
    "J1-SIGNIN-003",
    "J1-SIGNIN-004",
    "J1-SIGNIN-005",
    "J1-SIGNIN-006",
    "J1-SIGNIN-009",
    "J1-SIGNIN-010",
)

HANDLERS = {
    **{i: c_signin_staff for i in SIGNIN_STAFF},
    "J1-SIGNIN-008": c_signin_008,
    "J1-POST-001": c_post_blocked,
    "J1-POST-002": c_post_blocked,
    "J1-POST-003": c_post_blocked,
    "J1-POST-004": c_post_blocked,
    "J1-POST-005": c_post_005,
    "J1-COMPANY-001": c_staff("approve/reject pending companies"),
    "J1-COMPANY-002": c_staff("set credits"),
    "J1-COMPANY-003": c_staff("set credits (range, stale version)"),
    "J1-COMPANY-004": c_staff("staff create company + login"),
    "J1-COMPANY-005": c_staff("staff duplicate company create"),
    "J1-COMPANY-006": c_company_logo,
    "J1-COMPANY-007": c_company_logo,
    "J1-ACCOUNTS-001": c_staff(
        "accounts console: add colleague, recover, sign-in link"
    ),
    "J1-ACCOUNTS-002": c_staff("recover / add-colleague refusals"),
    "J1-ACCOUNTS-005": c_staff("advert/banner management"),
    "J1-ACCOUNTS-006": c_staff("banner refusal for non-ad_access employer"),
    "J1-ACCOUNTS-008": c_staff(
        "feed import (POST /api/admin/import, FEED_IMPORT_ENABLED)"
    ),
    "J2-SIGNIN-001": c_signin_employer,
    "J2-SIGNIN-002": c_signin_employer,
    "J2-SIGNIN-004": c_signin_004,
    "J2-JOBS-001": c_employer_blocked("post, edit, close, reopen with credit use"),
    "J2-JOBS-002": c_employer_blocked("post refused at 0 / NULL credits"),
    "J2-JOBS-004": c_employer_blocked("documents / reference field"),
    "J2-JOBS-005": c_employer_blocked("multi-region post"),
    "J3-PROFILE-001": c_profile_001,
    "J3-PROFILE-002": c_profile_002,
    "J3-PROFILE-003": c_profile_003,
    "J3-PROFILE-004": c_profile_004,
    "J3-ALERTS-001": c_alerts_001,
    "J3-ALERTS-002": c_alerts_002,
    "J3-ALERTS-003": c_alerts_003,
    "J4-ONBOARD-001": c_onboard_001,
    "J4-ONBOARD-002": c_employer_blocked("receive credits from staff, post first job"),
    "J4-ONBOARD-004": c_onboard_004,
    "J4-NEG-001": c_neg_001_company,
    "J4-NEG-002": c_neg_002_company,
    "J4-NEG-003": lambda S, r: c_register_neg(S, r, "J4-NEG-003"),
    "J4-NEG-004": c_neg_004,
    "J5-REGISTER-001": c_register_001,
    "J5-REGISTER-002": c_register_002,
    "J5-REGISTER-003": c_register_003,
    "J5-NEG-001": c_neg_001_apply,
    "J5-NEG-002": lambda S, r: c_register_neg(S, r, "J5-NEG-002"),
    "J5-NEG-003": c_neg_003,
    "J5-NEG-004": c_neg_004,
    "J5-NEG-005": c_neg_005,
    "J5-NEG-006": c_neg_006,
    "J6-EMAIL-001": c_email_001,
    "J6-EMAIL-002": c_email_002,
    "J6-PERF-002": c_perf_002,
}
# J4-NEG-004 and J5-NEG-004 share a name above: keep the right one for each id.
HANDLERS["J4-NEG-004"] = c_neg_004
HANDLERS["J5-NEG-004"] = c_neg_004  # replaced below by the apply version
HANDLERS["J4-NEG-004"] = None  # set after definitions


def _post_before_approval(S, run):
    with run.sub("post_before_approval"):
        c = company(S, run)
        p = S.req(
            "POST",
            f"{S.board}/api/employer/jobs",
            {
                "Cookie": c["cookie"],
                "Origin": S.board,
                "Content-Type": "application/json",
            },
            data=json.dumps({"title": "x"}),
        )
        run.check(
            "refused_403_402",
            p.status_code in (402, 403),
            f"HTTP {p.status_code} error={_json(p).get('error')}",
        )


def _double_apply(S, run):
    with run.sub("double_apply"):
        job = S.email_job()
        alias = S.mail.alias(S.run_id, f"dbl-{S.site}")
        a, aj = S.apply(job, alias, pdf_of(3000))
        b, bj = S.apply(job, alias, pdf_of(3000))
        run.check(
            "first_accepted", a.status_code in (200, 201), f"HTTP {a.status_code}"
        )
        run.check(
            "second_deduplicated",
            b.status_code == 200 and bj.get("status") == "already_received",
            f"HTTP {b.status_code} status={bj.get('status')}",
        )


HANDLERS["J4-NEG-004"] = _post_before_approval
HANDLERS["J5-NEG-004"] = _double_apply

# fixed order: shared fixtures first, deletion before the checks that need it, rate-limit crossers last
ORDER = [
    "J5-REGISTER-001",
    "J5-REGISTER-003",
    "J5-REGISTER-002",
    "J5-NEG-002",
    "J2-SIGNIN-004",
    "J3-PROFILE-004",
    "J3-PROFILE-002",
    "J3-PROFILE-003",
    "J3-PROFILE-001",
    "J4-NEG-001",
    "J4-ONBOARD-001",
    "J4-ONBOARD-004",
    "J4-NEG-004",
    "J4-NEG-002",
    "J4-NEG-003",
    "J4-ONBOARD-002",
    "J3-ALERTS-001",
    "J3-ALERTS-003",
    "J3-ALERTS-002",
    "J5-NEG-001",
    "J5-NEG-003",
    "J5-NEG-004",
    "J5-NEG-005",
    "J1-SIGNIN-008",
    "J6-PERF-002",
    "J5-NEG-006",
    "J6-EMAIL-002",
    "J6-EMAIL-001",
]


def _signin_post(self, alias):
    self.signin_win.wait()
    return self.post_form(self.acct("/sign-in"), {"email": alias})


Stage.signin_post = _signin_post


def order_cases(cases: list[dict]) -> list[dict]:
    pos = {c: i for i, c in enumerate(ORDER)}
    return sorted(cases, key=lambda c: (pos.get(c["id"], len(ORDER)), c["id"]))


def _stage_cfg(env: str) -> dict:
    if env != STAGING_ENV:
        raise ValueError(
            f"matrix_staging runs only on {STAGING_ENV} (got {env!r}); writes never go to live"
        )
    envs = json.loads(Path(_mr().ENVS_PATH).read_text(encoding="utf-8"))
    return envs["envs"][STAGING_ENV]


def run_cases(
    cases: list[dict],
    env: str,
    gap: float,
    out_dir=None,
    sites=("ie", "uk"),
    mail: Mail | None = None,
    stage_factory=None,
    run_id: str | None = None,
) -> list[dict]:
    """One row per (case, site). Every case gets PASS / FAIL / BLOCKED, never NOT_AUTOMATED."""
    mr = _mr()
    cfg = _stage_cfg(env)
    run_id = run_id or dt.datetime.now(dt.timezone.utc).strftime("%m%d%H%M")
    mail = mail or Mail(
        os.environ.get("GMAIL_SMTP_USER"), os.environ.get("GMAIL_SMTP_APP_PASSWORD")
    )
    stages: dict[str, Stage] = {}
    rows = []
    for case in order_cases(
        [c for c in cases if c["needs"] in ("staging_write", "inbox")]
    ):
        for site in mr.case_sites(case, list(sites)):
            skey = "ie" if site == "-" else site  # site-less cases run on the ie staging board
            run = mr.CaseRun(case, site, env)
            try:
                S = stages.get(skey)
                if S is None:
                    S = stages[skey] = (stage_factory or Stage)(
                        skey, cfg, mail, run_id, gap
                    )
            except Exception as e:  # noqa: BLE001  recorded on the row
                run.error(mask(f"stage setup: {type(e).__name__}: {e}"))
                rows.append(run.row())
                continue
            h = HANDLERS.get(case["id"])
            try:
                if h is None:
                    with run.sub("unmapped"):
                        raise Blocked("no handler registered for this case id")
                else:
                    h(S, run)
            except Blocked as e:
                run.error(mask(str(e)))
            except Exception as e:  # noqa: BLE001  recorded, never swallowed
                run.error(mask(f"{type(e).__name__}: {e}"))
            row = run.row()
            row["evidence"]["run_id"] = run_id
            rows.append(row)
            print(f"{case['id']:<16} {site} {row['status']}", flush=True)
    return rows


def _cached(key, fn):
    """Run a fixture once per site; a failure is remembered so later cases do not re-spend mail budget."""

    def w(S, run):
        if key + "_err" in S.fx:
            raise Blocked(S.fx[key + "_err"])
        try:
            return fn(S, run)
        except Blocked as e:
            S.fx[key + "_err"] = str(e)
            raise

    return w


candidate = _cached("cand", _candidate)
company = _cached("comp", _company)
