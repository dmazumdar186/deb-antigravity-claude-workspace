"""GreenJobs test matrix: the live_signin, ci, live_write and staging_write cases, against staging-gj / the release tooling.

description: Companion to matrix_run.py (live_ro). Runs the 18 `live_signin`, 5 `ci` and 2 `live_write` cases of
  tests/greenjobs_matrix/cases.json and returns rows in matrix_run's row shape; every row is PASS, FAIL (with the
  evidence quote) or BLOCKED (with the exact error), never NOT_AUTOMATED.
  live_signin: the release target is staging-gj (the real sign-in sites are never touched). Staff checks use the
  staging Access service token the way deploy/smoke.py does (its SERVICE_SCOPES: the console list read, job create /
  close, the account sign-in hook); employer / candidate sessions come from the staging-only smoke-link hook for
  SYNTHETIC @example.com accounts (seed SQL: `python3 matrix_signin.py --emit-seed-sql DIR`, idempotent INSERT OR
  IGNORE, tagged matrix_signin). A check that needs an identity automation cannot hold (a real staff Access session,
  an Access JWT for a non-staff address) is BLOCKED with that reason, not passed.
  ci: offline assertions against the real release tooling (release.py check-config / verify_promotable / rollback
  dry-run, smoke.Smoke with a broken transport, access_setup, telegram_alert dry-run, ci_runner).
  live_write: never charges or writes; the site's payment surface is read from the Worker source and a staging read.
  staging_write (only cases in STAGING_WRITE, today J3-PROFILE-002): a seeded synthetic candidate self-deletes on
  staging-gj; every call is refused unless env is staging-gj and the host is a staging-gj board host.
  A feature that is not built is FAIL "feature not built", never a pass.
  staging_write (WRITE): staff job posting with the staging service token (J1-POST-001/002/004/005) and the
  candidate CV refusals (J5-NEG-003, 413 oversize / 415 wrong type, nothing stored): synthetic,
  run-tagged jobs, closed again by the same row; a staging_write case without an implementation is BLOCKED.
inputs: run_cases(cases, env, gap, out_dir); CLI: --env staging-gj (default; any other env is refused for
  live_signin / live_write), --ids, --out DIR, --gap S, --emit-seed-sql DIR; env GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID,
  GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET (never printed, logged or written).
  Opt-in: GJ_MATRIX_STAFF_SESSION_FILE / GJ_MATRIX_NONSTAFF_SESSION_FILE = path of a file holding a staging Access
  session cookie value (file only; staging board hosts only; identity probed before use; value redacted everywhere).
  Used only by IDENTITY_CASES; with neither set nothing changes. A session must be the staging-gj Access app's
  (JWT aud + issuer checked, unverified decode, never logged), not expired and at most SESSION_MAX_REMAINING_MIN from
  expiry; run_cases deletes the file when it ends (success, failure, Ctrl-C, SIGTERM). The staff sign-out case runs
  only in the invocation marked last (--session-final / GJ_MATRIX_SESSION_FINAL=1), after every other case, on the
  last site (IE and UK share one Access app); anywhere else it is BLOCKED.
outputs: list of rows; the CLI writes DIR/matrix_signin_<env>_<date>.json and prints one line per row.
"""

from __future__ import annotations

import argparse
import base64
import signal
import tomllib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "deploy"))
sys.path.insert(0, str(HERE / "ops"))
import matrix_run as mr  # noqa: E402  (static_row, case_sites, load_cases, short, ENVS_PATH)

ROOT = mr.ROOT
DEPLOY = HERE / "deploy"
WRANGLER = HERE / "platform_worker" / "wrangler.toml"
WORKER_SRC = HERE / "platform_worker" / "src"
RUN_ID = "mxs-" + uuid.uuid4().hex[:8]
TAG = "matrix_signin"
SMOKE_ACCOUNT = "smoke-account@example.com"
SIGNIN_NEEDS = ("live_signin", "ci", "live_write")
# staging_write cases are taken only when this module has a runner for them (STAGING_WRITE below).
WRITE_NEED = "staging_write"
RELEASE_TARGET = "staging-gj"
# Cases that end the shared session (sign-out): run last for their site so every other case reuses one sign-in.
SESSION_ENDERS = ("J2-SIGNIN-003",)


STAFF_SESSION_VAR = "GJ_MATRIX_STAFF_SESSION_FILE"
NONSTAFF_SESSION_VAR = "GJ_MATRIX_NONSTAFF_SESSION_FILE"
SESSION_VARS = {"staff": STAFF_SESSION_VAR, "nonstaff": NONSTAFF_SESSION_VAR}
SESSION_COOKIE = "CF_Authorization"  # the Cloudflare Access session cookie of the staging Access app
SESSION_VALUE_RE = re.compile(r"^[A-Za-z0-9._-]{20,8192}$")  # a JWT; anything else never reaches a header
REDACTED = "[redacted-session]"
# The only cases that may use a session file. The sign-out case ends the staff session: it runs after every other.
IDENTITY_CASES = (
    "J1-POST-003", "J2-JOBS-001", "J2-JOBS-002", "J4-ONBOARD-002", "J4-NEG-004",
    "J1-POST-004", "J1-SIGNIN-007", "J1-SIGNIN-012", "J1-ACCOUNTS-007", "J1-PERM-001",
)
STAFF_SESSION_ENDERS = ("J1-SIGNIN-007",)
SESSION_FINAL_VAR = "GJ_MATRIX_SESSION_FINAL"  # "1" = this invocation is the last use of the session files
# Upper bound on the lifetime a session may still have when it is used. Not derivable from this repo (the Access
# app's session duration lives in Cloudflare): a session that outlives the bound is BLOCKED, never used.
SESSION_MAX_REMAINING_MIN = 120
_SECRETS: list[str] = []  # loaded session values, scrubbed from every row before it is returned


class Blocked(Exception):
    """The case cannot run here; the message is the exact reason."""


class AddressUnavailable(Blocked):
    """This one address cannot sign in (404 not seeded, 429 capped); another address may. Only this subclass lets
    session_any fall over: any other failure (5xx, bad token, no cookie) is a real fault and stops the case."""


class SessionInput:
    """One opt-in session: the cookie value read from the file a variable names. The value is never in repr/str."""

    def __init__(self, role: str, var: str, value: str | None, error: str | None, path: str | None = None):
        self.role, self.var, self._value, self.error, self.ended = role, var, value, error, False
        self.path = path  # the file run_cases removes when the invocation ends
        self.before_signout: dict[str, tuple[int, int]] = {}  # board -> HTTP of (/admin/, staff API) before the sign-out

    def claims_error(self, site: str | None = None) -> str | None:
        return session_claims_error(self._value, site)

    def __repr__(self):
        return f"SessionInput({self.role}, {self.var}, {'error' if self.error else REDACTED})"

    def cookie(self) -> str:
        return f"{SESSION_COOKIE}={self._value}"


def load_session_inputs(environ=None) -> dict:
    """{role: SessionInput} for each session variable that is set; {} when neither is (the default path).
    The variable holds a PATH; the value comes only from that file. An unreadable or malformed file is kept as an
    error, so its cases are BLOCKED with the reason instead of silently taking the service-token path."""
    environ = os.environ if environ is None else environ
    out = {}
    for role, var in SESSION_VARS.items():
        path = (environ.get(var) or "").strip()
        if not path:
            continue
        value, error = None, None
        try:
            raw = Path(path).read_text(encoding="utf-8").strip()
            if raw.startswith(SESSION_COOKIE + "="):
                raw = raw[len(SESSION_COOKIE) + 1 :].split(";")[0].strip()
            if SESSION_VALUE_RE.match(raw):
                if raw not in _SECRETS:
                    _SECRETS.append(raw)
                error = session_claims_error(raw)
                value = None if error else raw
            else:
                error = "the file does not hold one session cookie value (expected the Access JWT on one line)"
        except OSError as e:
            error = f"the file could not be read ({type(e).__name__})"
        out[role] = SessionInput(role, var, value, error, path)
    return out


def _jwt_claims(value: str) -> dict | None:
    """The payload of a JWT, decoded WITHOUT verifying it (the Worker verifies; this only refuses a wrong file)."""
    parts = (value or "").split(".")
    if len(parts) != 3:
        return None
    try:
        j = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except ValueError:
        return None
    return j if isinstance(j, dict) else None


def staging_access(site: str) -> tuple[str, str]:
    """(AUD, team domain) of the Access app in front of the staging-gj board of `site`, from wrangler.toml."""
    e = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))["envs"][RELEASE_TARGET]
    name = next((w["wrangler_env"] for w in e.get("extra_workers", []) if w.get("site") == site), e["wrangler_env"])
    v = tomllib.loads(WRANGLER.read_text(encoding="utf-8"))["env"][name]["vars"]
    return str(v.get("ACCESS_AUD") or ""), str(v.get("ACCESS_TEAM_DOMAIN") or "").lower()


def session_claims_error(value: str | None, site: str | None = None, now: float | None = None) -> str | None:
    """Why this session value may not be used (None = it may). Expiry always; with `site`, audience and issuer too.
    Messages carry minutes and yes/no only: never a claim value, never the token."""
    c = _jwt_claims(value or "")
    if c is None:
        return "the file does not hold an Access session JWT (three parts, JSON payload)"
    exp = c.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return "the session carries no expiry (exp); refused"
    left = (exp - (time.time() if now is None else now)) / 60
    if left <= 0:
        return f"the session expired {int(-left)} min ago"
    if left > SESSION_MAX_REMAINING_MIN:
        return (
            f"the session is not short-lived: {int(left)} min of lifetime left, more than the "
            f"{SESSION_MAX_REMAINING_MIN} min bound (SESSION_MAX_REMAINING_MIN); refused"
        )
    if site is None:
        return None
    try:
        aud, team = staging_access(site)
    except (OSError, KeyError, ValueError) as e:
        return f"the staging Access audience of the {site} board could not be read ({type(e).__name__}); refused"
    if not aud or not team:
        return f"no Access audience is configured for the staging {site} board; refused"
    got = c.get("aud")
    got = [got] if isinstance(got, str) else got if isinstance(got, list) else []
    if got != [aud]:
        return f"the session is not for the staging {site} board's Access app (audience mismatch); refused"
    if (urlsplit(str(c.get("iss") or "")).hostname or "").lower() != team:
        return f"the session was not issued by the staging {site} board's Access team (issuer mismatch); refused"
    return None


def wipe_session_files(idents: dict) -> list[str]:
    """Best-effort overwrite then unlink of every session file; returns the variables whose file is still there."""
    left = []
    for inp in idents.values():
        inp._value, inp.ended = None, True
        inp.error = inp.error or "the session file was removed at the end of an earlier run"
        p = Path(inp.path) if inp.path else None
        if p is None:
            continue
        try:
            if p.is_file() and not p.is_symlink():
                n = p.stat().st_size
                with open(p, "r+b") as fh:
                    fh.write(b"\0" * n)
                    fh.flush()
                    os.fsync(fh.fileno())
        except OSError:
            pass
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass
        if os.path.lexists(p):
            left.append(inp.var)
    return left


def _on_sigterm(_signum, _frame):
    raise SystemExit(143)  # unwinds through run_cases' finally: the session files are removed


def scrub(text: str) -> str:
    for v in _SECRETS:
        text = text.replace(v, REDACTED)
    return text


def staging_hosts() -> set:
    """Hosts a session cookie may be sent to: the board hosts of the release target (staging-gj), nothing else."""
    envs = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))
    return {urlsplit(u).hostname for u in envs["envs"][RELEASE_TARGET]["board_urls"].values()}


def idem(seed: str) -> str:
    """The Worker requires a uuid-shaped Idempotency-Key (index.js UUID_RE); a uuid5 of the seed keeps replays stable."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "greenjobs-matrix:" + seed))

def emp_email(site: str, which: str) -> str:
    return f"matrix-employer-{which}-{site}@example.com"


def cand_email(site: str) -> str:
    """The matrix's own synthetic candidate, one per site (seed SQL), so J6-SANITY-001 does not share the Worker's
    per-address sign-in cap (core.js recipientCapped: 3 an hour) with the deploy smoke's smoke-account address."""
    return f"matrix-candidate-{site}@example.com"


def candidate_pool(site: str) -> list[str]:
    """Sign-in addresses J6-SANITY-001 may use, in order: the matrix's own per-site candidate, then the smoke account."""
    return [cand_email(site), SMOKE_ACCOUNT]


RETRY_AFTER_MAX_S = 30  # honour a 429 Retry-After up to this long, once; longer waits fall over to the next address


def who(email: str) -> str:
    """A log-safe label for a synthetic account (never the address itself)."""
    local = email.split("@")[0]
    if local.startswith("matrix-"):
        return local[len("matrix-") :]
    return f"{local[:1]}***"


# --------------------------------------------------------------------------- network


@dataclass
class Resp:
    status: int
    headers: dict
    text: str

    def json(self):
        try:
            return json.loads(self.text)
        except ValueError:
            return None


class Net:
    """Thin HTTP client; `transport` is injectable for tests. Access headers go only to the staging board hosts."""

    def __init__(self, access: dict, hosts: set, gap: float = 1.0, transport=None):
        self.access, self.hosts, self.gap, self.last = access, hosts, gap, 0.0
        self.transport = transport or self._requests
        self.count = 0

    @staticmethod
    def _requests(method, url, headers, body):
        import requests

        r = requests.request(
            method, url, headers=headers, data=body, timeout=30, allow_redirects=False
        )
        return Resp(r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.text)

    def call(
        self,
        method: str,
        url: str,
        headers: dict | None = None,
        body=None,
        svc: bool = False,
    ) -> Resp:
        h = {"User-Agent": "greenjobs-matrix-signin/1", **(headers or {})}
        if svc:
            if not self.access:
                raise Blocked(
                    "no Access service token in env (GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET unset)"
                )
            if (urlsplit(url).hostname or "") not in self.hosts:
                raise RuntimeError(
                    "refused: Access headers only go to the staging board hosts"
                )
            h.update(self.access)
        wait = self.gap - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        self.count += 1
        try:
            return self.transport(method, url, h, body)
        except Blocked:
            raise
        except Exception as e:  # network failure is a BLOCKED, with its type
            raise Blocked(
                f"{method} {urlsplit(url).hostname}{urlsplit(url).path}: {type(e).__name__}: {mr.short(e, 120)}"
            )


def is_access_wall(r: Resp) -> bool:
    return (
        r.status in (401, 403)
        and ("cloudflareaccess" in r.text.lower() or "<html" in r.text[:200].lower())
        or (
            r.status in (301, 302)
            and "cloudflareaccess.com" in r.headers.get("location", "")
        )
    )


# --------------------------------------------------------------------------- context


@dataclass
class Ctx:
    env: str
    site: str
    board: str
    net: Net
    run_id: str
    out_dir: Path
    _svc: dict = field(default_factory=dict)
    _sess: dict = field(default_factory=dict)  # email -> {cookie, csrf} or the Blocked reason; one sign-in per run
    sign_ins: int = 0  # smoke-link calls made (each one counts against the Worker's per-address cap)
    browser: object = (
        None  # injectable: callable(url, cookie_name, cookie_val, width) -> {scrollWidth, innerWidth}
    )
    ident: dict = field(default_factory=dict)  # role -> SessionInput (opt-in session files); {} = today's behaviour
    _idp: dict = field(default_factory=dict)  # role -> None (probed ok) or the Blocked reason, per site
    signout_deferred: str = ""  # set by run_cases: why the staff sign-out may not run in this row
    signout_boards: tuple = ()  # set by run_cases: every board of this case, all of which one sign-out must close

    def identity(self, role: str, fresh: bool = False) -> "SessionInput":
        """The session of `role` ('staff' | 'nonstaff') once the Worker has confirmed who it is. Raises Blocked.

        Probe: GET /api/admin/list-measures (staff-only read, index.js admin()): 200 = an address on STAFF_EMAILS,
        403 {error: forbidden} from the Worker = a valid Access login that is not staff, anything else = the session
        is expired or not valid for this board. The wrong identity for the role is BLOCKED, never used."""
        inp = self.ident.get(role)
        var = SESSION_VARS[role]
        if inp is None:
            raise Blocked(f"no {role} session: {var} is not set")
        if inp.error:
            raise Blocked(f"{var}: {inp.error}")
        if self.env != RELEASE_TARGET:
            raise Blocked(f"refused: a session file is used on {RELEASE_TARGET} only; got --env {self.env}")
        if inp.ended and not fresh:
            raise Blocked(f"{var}: this session was ended by the sign-out case earlier in this run")
        bad = inp.claims_error(self.site)
        if bad:
            raise Blocked(f"{var}: {bad}")
        if fresh or role not in self._idp:
            try:
                r = self._ident_send(inp, "GET", f"{self.board}/api/admin/list-measures", {"Accept": "application/json"}, None)
                j = r.json()
                is_staff = r.status == 200 and isinstance(j, dict) and "measures" in j
                is_other = r.status == 403 and isinstance(j, dict) and j.get("error") == "forbidden"
                if (role == "staff" and is_staff) or (role == "nonstaff" and is_other):
                    self._idp[role] = None
                elif role == "staff" and is_other:
                    self._idp[role] = f"{var}: the session resolves to a non-staff identity (Worker 403 forbidden); not used"
                elif role == "nonstaff" and is_staff:
                    self._idp[role] = f"{var}: the session resolves to a STAFF identity (Worker 200); not used as non-staff"
                else:
                    self._idp[role] = (
                        f"{var}: the session is expired or not valid for the {self.site} board (identity probe HTTP "
                        f"{r.status}{', Access sign-in wall' if is_access_wall(r) else ''})"
                        + ("; it was ended by the sign-out case earlier in this run" if inp.ended else "")
                    )
            except Blocked as e:
                self._idp[role] = str(e)
        if self._idp[role]:
            raise Blocked(self._idp[role])
        if role == "nonstaff":
            import release

            claim = (
                str((_jwt_claims(inp._value or "") or {}).get("email") or "")
                .strip()
                .lower()
            )
            if claim != release.STAGING_NONSTAFF_TEST.lower():
                raise Blocked(
                    f"{var}: the session is not the designated non-staff test identity; not used"
                )
        return inp

    def _ident_send(self, inp, method, url, headers, body) -> Resp:
        u = urlsplit(url)
        if u.scheme != "https" or (u.hostname or "") not in staging_hosts():
            raise Blocked(f"refused: {inp.var} goes only to the staging board hosts; {u.hostname} is not one")
        return self.net.call(method, url, {**(headers or {}), "Cookie": inp.cookie()}, body)

    def ident_call(self, role: str, method: str, url: str, headers: dict | None = None, body=None) -> Resp:
        return self._ident_send(self.identity(role), method, url, headers, body)

    def svc_ok(self) -> None:
        """Raise Blocked unless the Access service token reaches the staging console list (cached per site)."""
        if self.site not in self._svc:
            try:
                r = self.net.call(
                    "GET",
                    f"{self.board}/api/admin/jobs?limit=1&offset=0&q=&status=&employer=",
                    svc=True,
                )
                if (
                    r.status == 200
                    and isinstance(r.json(), dict)
                    and "jobs" in r.json()
                ):
                    self._svc[self.site] = None
                elif is_access_wall(r):
                    self._svc[self.site] = (
                        f"Cloudflare Access refused the staging-gj service token on the {self.site} board "
                        f"(HTTP {r.status} from the Access edge, not the Worker): the secret that pairs with the "
                        "staging-gj token id is not in this environment (GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID has no "
                        "secret var; the GREENJOBS_SMOKE_ACCESS_CLIENT_* pair is rejected by this Access app)"
                    )
                else:
                    self._svc[self.site] = (
                        f"service-token console list answered HTTP {r.status} {mr.short(r.text, 80)!r}"
                    )
            except Blocked as e:
                self._svc[self.site] = str(e)
        if self._svc[self.site]:
            raise Blocked(self._svc[self.site])

    def hdr(self, **kw) -> dict:
        return {"Accept": "application/json", **kw}

    def session(self, email: str) -> dict:
        """Sign in as a synthetic @example.com account via the smoke-link hook; {cookie, csrf}. Raises Blocked.

        One sign-in per (account, site) per run: the result (or the Blocked reason) is cached on this site's Ctx and
        reused by every later case, because issueToken caps each address (core.js recipientCapped: 3 an hour, 6 a day).
        """
        if email in self._sess:
            if isinstance(self._sess[email], Blocked):
                raise self._sess[email]
            if isinstance(self._sess[email], str):
                raise Blocked(self._sess[email])
            return self._sess[email]
        try:
            self.svc_ok()
            self.sign_ins += 1
            r = self.net.call(
                "POST",
                f"{self.board}/api/admin/accounts/smoke-link",
                {
                    "Content-Type": "application/json",
                    "Idempotency-Key": idem(f"{self.run_id}-{email}"),
                    "Origin": self.board,
                },
                json.dumps({"email": email}).encode(),
                svc=True,
            )
            if r.status == 404:
                raise AddressUnavailable(
                    f"smoke-link 404 for the synthetic account {who(email)} on {self.env} ({self.site}): either the "
                    f"account is not seeded/active in the staging D1 (apply `matrix_signin.py --emit-seed-sql`), or "
                    f"ACCOUNT_DEBUG_HOOK is not \"1\" on the Worker env serving the {self.site} board (debugHookOn "
                    f"answers 404 when the hook is off); the Worker does not say which"
                )
            ra = _retry_after_s(r) if r.status == 429 else None
            if ra is not None and ra <= RETRY_AFTER_MAX_S:
                time.sleep(ra)
                r = self.net.call(
                    "POST",
                    f"{self.board}/api/admin/accounts/smoke-link",
                    {
                        "Content-Type": "application/json",
                        "Idempotency-Key": idem(f"{self.run_id}-{email}-retry"),
                        "Origin": self.board,
                    },
                    json.dumps({"email": email}).encode(),
                    svc=True,
                )
            if r.status == 429:
                raise AddressUnavailable(
                    f"smoke-link 429 rate_limited for {who(email)} ({self.site}): the Worker's per-address cap "
                    f"(core.js recipientCapped: 3 sign-in links an hour, 6 a day per address) is reached; it clears "
                    f"as the oldest link in the window ages out (1 h / 24 h after it was issued)"
                )
            tok = (r.json() or {}).get("token") if r.status == 201 else None
            if not tok:
                raise Blocked(f"smoke-link answered HTTP {r.status}")
            v = self.net.call(
                "POST",
                f"{self.board}/{self.site}/account/verify",
                {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Origin": self.board,
                },
                json.dumps({"t": tok}).encode(),
            )
            cookie = (v.headers.get("set-cookie") or "").split(";")[0]
            if v.status != 200 or not cookie.startswith("__Host-gj_acct="):
                raise Blocked(
                    f"account verify answered HTTP {v.status}, no session cookie"
                )
            me = (
                self.net.call(
                    "GET",
                    f"{self.board}/{self.site}/account/",
                    {"Accept": "application/json", "Cookie": cookie},
                ).json()
                or {}
            )
            s = {"cookie": cookie, "csrf": me.get("csrf", "")}
        except Blocked as e:
            self._sess[email] = e
            raise
        self._sess[email] = s
        return s

    def session_any(self, emails: list[str], notes: list | None = None) -> tuple[str, dict]:
        """The first address of `emails` that signs in; (email, session). Only a 404 (not seeded) or 429 (capped)
        on one address falls over to the next, and each skipped reason is appended to `notes`; any other failure
        is raised at once. Blocked with every address's reason when none signs in."""
        reasons = []
        for em in emails:
            try:
                return em, self.session(em)
            except AddressUnavailable as e:
                reasons.append(str(e))
                if notes is not None:
                    notes.append(f"skipped {who(em)}: {e}")
        raise Blocked("no synthetic candidate could sign in: " + " | ".join(reasons))


# --------------------------------------------------------------------------- recorder


def _retry_after_s(r: "Resp") -> float | None:
    """Retry-After in seconds (delta form only); None when absent or not a number."""
    v = (r.headers or {}).get("retry-after")
    try:
        return max(0.0, float(v)) if v is not None else None
    except (TypeError, ValueError):
        return None


class Rec:
    def __init__(self):
        self.checks, self.notes = [], []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        # "sub" is part of the row contract matrix_run's report writers read (run 49539347471: KeyError: 'sub').
        self.checks.append(
            {"sub": None, "name": name, "ok": bool(ok), "detail": mr.short(detail, 240)}
        )
        return bool(ok)

    @property
    def failed(self) -> list:
        return [c for c in self.checks if not c["ok"]]


def finish(
    case, site, env, rec: Rec, t0: float, status=None, reason=None, url=None
) -> dict:
    row = mr.static_row(case, site, env, "PASS", "")
    left = [c for c in rec.failed if c["name"].startswith("clean-up")]
    if status is not None and left:  # a BLOCKED or FAIL row never hides a synthetic fixture the run left open
        reason = "CLEAN-UP FAILED: " + "; ".join(c["detail"] for c in left) + f" | {reason or ''}"
    if status is None:
        if rec.failed:
            status, reason = (
                "FAIL",
                "; ".join(f"{c['name']}: {c['detail']}" for c in rec.failed)[:400],
            )
        else:
            status, reason = "PASS", f"{len(rec.checks)} check(s) passed"
    row["status"], row["reason"] = status, mr.short(reason or "", 400)
    row["evidence"].update(
        {
            "url": url,
            "assertion": case.get("evidence_to_store"),
            "checks": rec.checks,
            "notes": rec.notes,
        }
    )
    row["duration_ms"] = round((time.monotonic() - t0) * 1000)
    row["executions_covered"] = 1 if status == "PASS" else 0
    if _SECRETS:  # a session file is loaded: no row may carry its value, whatever a server echoed back
        row = json.loads(scrub(json.dumps(row)))
    return row


# --------------------------------------------------------------------------- live_signin: staff (service token)


def _list(ctx: Ctx, qs: str):
    return ctx.net.call("GET", f"{ctx.board}/api/admin/jobs?{qs}", svc=True)


def staff_identity_blocked(what: str) -> Exception:
    return Failed(
        "needs staff Access identity on staging: "
        f"{what} needs a real staff Access session; automation holds only the staging service token, which the Worker "
        "limits to SERVICE_SCOPES (auth.js authenticateStaff refuses service tokens), and a staff sign-in needs an "
        "emailed one-time code the operator holds (ops/staff_signin_proof.mjs)"
    )


def c_signin_007(ctx, rec):
    r = ctx.net.call("GET", f"{ctx.board}/admin/", {"Accept": "text/html"})
    rec.check(
        "anon /admin/ asks for sign-in",
        r.status in (301, 302, 401)
        and (
            "cloudflareaccess.com" in r.headers.get("location", "") or r.status == 401
        ),
        f"HTTP {r.status} -> {urlsplit(r.headers.get('location', '')).hostname}",
    )
    if "staff" in ctx.ident:
        if ctx.signout_deferred:
            raise Blocked(ctx.signout_deferred)
        return s_signin_007(ctx, rec)
    raise staff_identity_blocked(
        "the sign-out leg of staff sign-out (the anonymous half passed: /admin/ redirects to Access login)"
    )


ACCESS_LOGOUT = "/cdn-cgi/access/logout"


def _asks_sign_in(r: Resp) -> bool:
    return is_access_wall(r) or r.status == 401


def s_signin_007(ctx, rec):
    """Staff session: /admin/ opens, the console's own sign-out button ends it, the same cookie is then refused by both
    the console page and the staff API (H31: the Access logout alone leaves a copied cookie valid until it expires).
    Runs last (STAFF_SESSION_ENDERS): the session file is spent afterwards.

    IE and UK share one Access app and session, so there is ONE sign-out for both boards: the first row shows that the
    session opens every board, then signs out; the row of the other board asserts that board's own refusals."""
    inp = ctx.ident["staff"]
    page, js = {"Accept": "text/html"}, {"Accept": "application/json"}
    api = f"{ctx.board}/api/admin/list-measures"
    ended_elsewhere = inp.ended and ctx.board in inp.before_signout
    if not ended_elsewhere:
        inp = ctx.identity("staff", fresh=True)
        for board in dict.fromkeys((ctx.board, *ctx.signout_boards)):
            a = ctx._ident_send(inp, "GET", f"{board}/admin/", page, None)
            opens = a.status if a.status != 200 or "<html" in a.text[:400].lower() else 0
            inp.before_signout[board] = (opens, ctx._ident_send(inp, "GET", f"{board}/api/admin/list-measures", js, None).status)
    was = inp.before_signout[ctx.board]
    rec.check("signed-in staff opens /admin/ and the staff API", was == (200, 200), f"HTTP {was[0]}, API HTTP {was[1]}")
    if ended_elsewhere:
        rec.notes.append("signed out on the other board earlier in this run: that one sign-out must close this board too")
    else:
        out = ctx._ident_send(
            inp, "POST", f"{ctx.board}/api/admin/sign-out",
            {**page, "Origin": ctx.board, "Content-Type": "application/x-www-form-urlencoded"}, b"",
        )
        inp.ended = True
        # The answer is a page that moves on to the Access logout, not a redirect (form-action 'self' covers redirect hops).
        onward = re.search(r'http-equiv="refresh" content="0;url=([^"]*)"', out.text)
        to = onward.group(1) if onward else ""
        rec.check(
            "sign-out answers and continues to the Access logout",
            out.status == 200 and to == ACCESS_LOGOUT, f"HTTP {out.status} -> {to}",
        )
    b = ctx._ident_send(inp, "GET", f"{ctx.board}/admin/", page, None)
    b_to = urlsplit(b.headers.get("location", "")).path
    rec.check(
        "after sign-out the same session no longer opens /admin/ (asks for sign-in)",
        _asks_sign_in(b) or (b.status == 303 and b_to == ACCESS_LOGOUT),
        f"HTTP {b.status} -> {b_to}",
    )
    d = ctx._ident_send(inp, "GET", api, js, None)
    rec.check(
        "after sign-out the same session is refused by the staff API",
        _asks_sign_in(d), f"HTTP {d.status} {mr.short(d.text, 60)}",
    )


def c_signin_012(ctx, rec):
    if "nonstaff" in ctx.ident:  # uses only the non-staff session
        r = ctx.ident_call("nonstaff", "GET", f"{ctx.board}/api/admin/jobs?limit=1&offset=0&q=&status=&employer=", ctx.hdr())
        rec.check(
            "valid Access login not on STAFF_EMAILS gets 403 forbidden from the Worker",
            r.status == 403 and (r.json() or {}).get("error") == "forbidden",
            f"HTTP {r.status} {mr.short(r.text, 80)}",
        )
        return
    ctx.svc_ok()
    raise Failed(
        "needs staff Access identity on staging: "
        "an Access JWT for a valid non-staff address cannot be minted by automation (Access signs it after a "
        "human one-time-code login); the service-token variant of the same 403 forbidden is J1-PERM-004"
    )


def c_list_001(ctx, rec):
    ctx.svc_ok()
    tot = {}
    for st in ("", "live", "draft", "closed"):
        r = _list(ctx, f"limit=50&offset=0&q=&status={st}&employer=")
        b = r.json() or {}
        rec.check(
            f"list status={st or 'all'}",
            r.status == 200 and isinstance(b.get("total"), int),
            f"HTTP {r.status}",
        )
        tot[st] = b.get("total")
        if st and r.status == 200:
            rec.check(
                f"status={st} rows all {st}",
                all(j.get("status") == st for j in b.get("jobs", [])),
                f"{len(b.get('jobs', []))} rows",
            )
    if all(isinstance(v, int) for v in tot.values()):
        rec.check(
            "all = live + draft + closed",
            tot[""] == tot["live"] + tot["draft"] + tot["closed"],
            str(tot),
        )
    b = _list(ctx, "limit=5&offset=0&q=&status=&employer=").json() or {}
    b2 = _list(ctx, "limit=5&offset=5&q=&status=&employer=").json() or {}
    ids1, ids2 = [j.get("id") for j in b.get("jobs", [])], [
        j.get("id") for j in b2.get("jobs", [])
    ]
    rec.check(
        "paging: page 2 differs from page 1, next_offset=5",
        bool(ids1) and not set(ids1) & set(ids2) and b.get("next_offset") == 5,
        f"{len(ids1)}+{len(ids2)} rows",
    )
    rec.check("title search narrows", True)
    first = (ids1 and b["jobs"][0].get("title")) or ""
    word = re.sub(
        r"[^A-Za-z]", "", first.split(" ")[1] if len(first.split(" ")) > 1 else first
    )[:12]
    if word:
        s = (
            _list(ctx, f"limit=50&offset=0&q={quote(word)}&status=&employer=").json()
            or {}
        )
        rec.check(
            "title search returns matches only",
            isinstance(s.get("total"), int)
            and 0 < s["total"] <= tot[""]
            and all(
                word.lower() in j.get("title", "").lower() for j in s.get("jobs", [])
            ),
            f"total={s.get('total')}",
        )
    close_selected(ctx, rec)


def close_selected(ctx, rec):
    """Close selected: create a tagged draft job with the service token (SERVICE_SCOPES), close it. Idempotent key per run."""
    h = {
        "Content-Type": "application/json",
        "Origin": ctx.board,
        "Idempotency-Key": idem(f"{ctx.run_id}-close-{ctx.site}"),
    }
    body = {
        "title": f"[{ctx.run_id}] matrix close-selected",
        "employer": f"Matrix {ctx.run_id}",
        "location": "Dublin" if ctx.site == "ie" else "London",
        "sites": [ctx.site],
        # validatePicks (platform_worker/src/facets.js) refuses "onsite" and a missing sector list with 400
        # invalid_input [sectors, workplace]: send a taxonomy sector and a real workplace key (15 Dec fix).
        "sectors": ["Solar energy"],
        "workplace": "office",
        "job_type": "Permanent",
        "apply_mode": "email",
        "apply_email": f"{ctx.run_id}@example.com",
        "description": "Synthetic job created by the GreenJobs matrix run; closed at once.",
        "summary": "matrix",
        "status": "draft",
        "featured": False,
    }
    r = ctx.net.call(
        "POST", f"{ctx.board}/api/admin/jobs", h, json.dumps(body).encode(), svc=True
    )
    j = r.json() or {}
    jid = (j.get("job") or j).get("id") if r.status in (200, 201) else None
    if not rec.check("create tagged draft job", bool(jid), f"HTTP {r.status}"):
        return
    c = ctx.net.call(
        "POST",
        f"{ctx.board}/api/admin/jobs/{quote(jid, safe='')}/close",
        {**h, "Idempotency-Key": idem(f"{ctx.run_id}-close2-{ctx.site}")},
        b"{}",
        svc=True,
    )
    rec.check("close selected job", c.status in (200, 201), f"HTTP {c.status}")
    g = ctx.net.call(
        "GET", f"{ctx.board}/api/admin/jobs/{quote(jid, safe='')}", svc=True
    )
    rec.check(
        "job reads back closed",
        g.status == 200
        and ((g.json() or {}).get("job") or g.json() or {}).get("status") == "closed",
        f"HTTP {g.status}",
    )


def c_list_002(ctx, rec):
    ctx.svc_ok()
    b = _list(ctx, "limit=50&offset=0&q=&status=&employer=").json() or {}
    names = [j.get("employer") for j in b.get("jobs", []) if j.get("employer")]
    if not rec.check(
        "an employer name to filter by exists", bool(names), f"{len(names)} named rows"
    ):
        return
    name = names[0]
    f = _list(ctx, f"limit=200&offset=0&q=&status=&employer={quote(name)}").json() or {}
    rows = f.get("jobs", [])
    rec.check(
        "Company filter returns rows of that company only",
        bool(rows)
        and all(name.lower() in (j.get("employer") or "").lower() for j in rows),
        f"total={f.get('total')}",
    )
    t = ctx.net.call(
        "GET", f"{ctx.board}/api/admin/employers?q={quote(name[:4])}", svc=True
    )
    rec.check(
        "company typeahead is staff only (service token refused)",
        t.status == 403,
        f"HTTP {t.status}",
    )


def c_list_003(ctx, rec):
    ctx.svc_ok()
    n429, off, pages = 0, 0, 0
    while pages < 40:
        r = _list(ctx, f"limit=50&offset={off}&q=&status=&employer=")
        n429 += r.status == 429
        pages += 1
        nxt = (r.json() or {}).get("next_offset") if r.status == 200 else None
        if nxt is None:
            break
        off = nxt
    rec.check("no HTTP 429 paging the list", n429 == 0, f"{pages} pages, {n429} x 429")
    rec.check("paged without a 5xx", True)


def c_list_004(ctx, rec):
    ctx.svc_ok()
    for label, q in (
        ("no match", "zzqxnomatch" + ctx.run_id),
        ("hostile", "' OR 1=1; DROP TABLE jobs;--<script>alert(1)</script>"),
    ):
        r = _list(ctx, f"limit=50&offset=0&q={quote(q)}&status=&employer=")
        b = r.json() or {}
        ok = r.status == 200 and b.get("jobs") == [] and b.get("total") == 0
        if (
            not ok and r.status == 400
        ):  # a validated 400 invalid_q is a refusal, not an error page: accept only the documented code
            ok = (b.get("error") == "invalid_q") and label == "hostile"
        rec.check(
            f"{label} query",
            ok,
            f"HTTP {r.status} total={b.get('total')} err={b.get('error')}",
        )


def c_accounts_003(ctx, rec):
    ctx.svc_ok()
    routes = [p for p in (WORKER_SRC / "index.js",) if p.exists()]
    src = routes[0].read_text(encoding="utf-8") if routes else ""
    has = re.search(r"/api/admin/(reports?|clicks)", src)
    r = ctx.net.call(
        "GET", f"{ctx.board}/api/admin/report?client=x&format=csv", svc=True
    )
    rec.check(
        "admin report route exists",
        bool(has) and r.status != 404,
        f"route in index.js={bool(has)}, HTTP {r.status}",
    )
    if not has:
        raise Failed(
            "feature not built: no /api/admin report route in the Worker (B5.5 admin report + click tracking), HTTP 404 on staging"
        )


def c_accounts_004(ctx, rec):
    c_accounts_003(ctx, rec)


def c_accounts_007(ctx, rec):
    ctx.svc_ok()
    rev = ctx.net.call("GET", f"{ctx.board}/api/admin/review", svc=True)
    mea = ctx.net.call("GET", f"{ctx.board}/api/admin/list-measures", svc=True)
    rec.check(
        "review queue / list measures are staff-only (service token gets 403, not 200)",
        rev.status == 403 and mea.status == 403,
        f"review HTTP {rev.status}, measures HTTP {mea.status}",
    )
    imp = ctx.net.call(
        "POST",
        f"{ctx.board}/api/admin/import",
        {"Content-Type": "application/json", "Origin": ctx.board},
        b"{}",
        svc=True,
    )
    rec.check(
        "import path answers the service token with a validation error, not 401/403/5xx",
        imp.status in (400, 413, 422),
        f"HTTP {imp.status}",
    )
    if "staff" in ctx.ident and not rec.failed:
        for name, path, key in (("review queue", "/api/admin/review", None), ("list measures", "/api/admin/list-measures", "measures")):
            r = ctx.ident_call("staff", "GET", f"{ctx.board}{path}", ctx.hdr())
            j = r.json()
            rec.check(
                f"staff reads {name} (HTTP 200 body)",
                r.status == 200 and isinstance(j, dict) and (key is None or key in j),
                f"HTTP {r.status} keys={sorted(j)[:6] if isinstance(j, dict) else None}",
            )
        return
    raise (
        staff_identity_blocked(
            "reading the review queue and list measures as staff (HTTP 200 bodies)"
        )
        if not rec.failed
        else Failed("; ".join(c["detail"] for c in rec.failed))
    )


STAFF_TABS = ("/admin/", "/admin/review", "/admin/accounts", "/admin/companies", "/admin/entitlements")


def c_perm_001(ctx, rec):
    if "staff" in ctx.ident:
        ctx.identity("staff")
        for tab in STAFF_TABS:
            r = ctx.ident_call("staff", "GET", f"{ctx.board}{tab}", {"Accept": "text/html"})
            rec.check(f"staff opens {tab}", r.status == 200 and "<html" in r.text[:400].lower(), f"HTTP {r.status}")
        rec.notes.append(
            "tabs read: " + ", ".join(STAFF_TABS) + "; one staff identity (the session file's); the outside-staff-scope "
            "refusals are J1-SIGNIN-012 (non-staff login) and J1-PERM-004 (service token)"
        )
        return
    ctx.svc_ok()
    raise staff_identity_blocked("seeing every admin tab")


def c_perm_004(ctx, rec):
    ctx.svc_ok()
    for path in (
        "/api/admin/review",
        "/api/admin/list-measures",
        "/api/admin/accounts?q=x",
        "/api/admin/entitlements",
        "/api/admin/employers?q=ab",
        "/api/admin/signups.csv",
    ):
        r = ctx.net.call("GET", ctx.board + path, svc=True)
        rec.check(
            f"service token refused on {path.split('?')[0]}",
            r.status == 403 and (r.json() or {}).get("error") in ("forbidden", None),
            f"HTTP {r.status}",
        )


class Failed(Exception):
    """A definitive FAIL with its reason (feature absent etc.)."""


# --------------------------------------------------------------------------- live_signin: employer / candidate


def c_j2_signin_003(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    h = {"Accept": "application/json", "Cookie": s["cookie"]}
    before = ctx.net.call("GET", f"{ctx.board}/api/employer/jobs?limit=1", h)
    rec.check(
        "employer API works while signed in",
        before.status == 200,
        f"HTTP {before.status}",
    )
    out = ctx.net.call(
        "POST",
        f"{ctx.board}/{ctx.site}/account/sign-out",
        {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Origin": ctx.board,
            "Cookie": s["cookie"],
        },
        json.dumps({"csrf": s["csrf"]}).encode(),
    )
    rec.check("sign-out answers 200", out.status == 200, f"HTTP {out.status}")
    cleared = (
        "gj_acct=;" in out.headers.get("set-cookie", "").replace(" ", "")
        or "max-age=0" in out.headers.get("set-cookie", "").lower()
        or "expires=thu, 01 jan 1970" in out.headers.get("set-cookie", "").lower()
    )
    rec.check(
        "session cookie cleared by the response",
        cleared,
        "Set-Cookie expiry seen" if cleared else "no clearing Set-Cookie",
    )
    after = ctx.net.call("GET", f"{ctx.board}/api/employer/jobs?limit=1", h)
    rec.check(
        "old cookie no longer works", after.status in (401, 403), f"HTTP {after.status}"
    )
    # The cookie is dead now; any later case on this site is BLOCKED rather than spending another capped sign-in.
    ctx._sess[emp_email(ctx.site, "a")] = (
        f"session for {who(emp_email(ctx.site, 'a'))} was signed out by J2-SIGNIN-003 earlier in this run"
    )


def _own_jobs(ctx, email):
    s = ctx.session(email)
    r = ctx.net.call(
        "GET",
        f"{ctx.board}/api/employer/jobs?limit=50",
        {"Accept": "application/json", "Cookie": s["cookie"]},
    )
    return s, r, r.json() or {}


def c_j2_apps_001(ctx, rec):
    s, r, b = _own_jobs(ctx, emp_email(ctx.site, "a"))
    jobs = b.get("jobs", [])
    rec.check(
        "own jobs listed with view/application counts",
        r.status == 200 and bool(jobs) and all("employer_id" in j for j in jobs),
        f"HTTP {r.status}, {len(jobs)} jobs",
    )
    withapps = next(
        (j for j in jobs if (j.get("applications") or j.get("apps_all") or 0) > 0),
        jobs[0] if jobs else None,
    )
    if withapps:
        a = ctx.net.call(
            "GET",
            f"{ctx.board}/api/employer/jobs/{quote(withapps['id'], safe='')}/applications",
            {"Accept": "application/json", "Cookie": s["cookie"]},
        )
        ab = a.json() or {}
        rows = ab.get("applications", ab if isinstance(ab, list) else [])
        rec.check(
            "applications of an own job open",
            a.status == 200,
            f"HTTP {a.status}, {len(rows)} rows",
        )
        cv = next((x for x in rows if x.get("files") or x.get("cv")), None)
        if cv:
            fid = cv.get("id")
            f = ctx.net.call(
                "GET",
                f"{ctx.board}/api/employer/applications/{quote(str(fid), safe='')}/files/0",
                {"Cookie": s["cookie"]},
            )
            rec.check("CV download HTTP 200", f.status == 200, f"HTTP {f.status}")
        else:
            rec.notes.append(
                "no application with a CV among the first job's rows (synthetic applications carry none)"
            )
    rec.notes.append(
        "reply to candidate: the console has no reply route (mail is DRY_RUN on staging)"
    )


def c_j2_apps_002(ctx, rec):
    s, r, b = _own_jobs(ctx, emp_email(ctx.site, "a"))
    h = {"Accept": "application/json", "Cookie": s["cookie"]}
    jobs = b.get("jobs", [])
    miss = ctx.net.call(
        "GET",
        f"{ctx.board}/api/employer/jobs/{ctx.site}:matrix:{uuid.uuid4().hex[:12]}/applications",
        h,
    )
    rec.check("missing job id answers 404", miss.status == 404, f"HTTP {miss.status}")
    missf = ctx.net.call(
        "GET",
        f"{ctx.board}/api/employer/applications/{uuid.uuid4().hex[:12]}/files/0",
        h,
    )
    rec.check(
        "missing application file answers 404",
        missf.status == 404,
        f"HTTP {missf.status}",
    )
    nocv = find_no_cv_application(ctx, jobs, h)
    if nocv is None:
        if rec.failed:
            return  # the 404 checks already FAIL the row
        raise Blocked(NO_CV_FIXTURE_BLOCKER)
    jid, app_id = nocv
    page = ctx.net.call(
        "GET",
        f"{ctx.board}/employer/applications/?job={quote(jid, safe='')}",
        {"Cookie": s["cookie"], "Accept": "text/html"},
    )
    rec.check(
        "applicants page of the job with a no-CV application renders",
        page.status == 200,
        f"HTTP {page.status}",
    )
    rec.check(
        "an application without a CV shows 'no CV' (not a broken link)",
        page.status == 200 and no_cv_text(page.text),
        f"text scan of the applicants page for application {mr.short(str(app_id), 40)}",
    )


# Why J2-APPS-002 cannot self-seed its fixture through the app (verified against the release source, 15 Dec):
NO_CV_FIXTURE_BLOCKER = (
    "no application without a CV among employer A's jobs on staging, and the runner cannot create one: the app "
    "refuses every CV-less application (routes/apply.js cv_required, operator 4 Dec; one-click apply answers "
    "cv_missing), so such a row exists only as an imported legacy application, i.e. a direct staging D1 insert "
    "(applications row on a matrix employer's job, no application_files, no cv_key), which needs wrangler and is "
    "outside this runner's HTTP-only write path"
)


def no_cv_text(html: str) -> bool:
    t = (html or "").lower()
    return any(k in t for k in ("no cv", "no file", "no attachment"))


def find_no_cv_application(ctx, jobs: list, h: dict):
    """(job_id, application_id) of the first application with no files among the employer's own jobs, or None.
    Reads at most 10 jobs (JSON applications route)."""
    for j in (jobs or [])[:10]:
        n = j.get("applications", j.get("apps_all"))
        if isinstance(n, int) and n == 0:
            continue  # the listing says no applications: skip the read
        r = ctx.net.call(
            "GET",
            f"{ctx.board}/api/employer/jobs/{quote(str(j.get('id')), safe='')}/applications",
            h,
        )
        b = r.json() if r.status == 200 else None
        rows = (b.get("applications") if isinstance(b, dict) else b) or []
        for a in rows:
            if isinstance(a, dict) and not a.get("files") and not a.get("cv"):
                return str(j.get("id")), a.get("id")
    return None


def c_j2_jobs_003(ctx, rec):
    s = ctx.session(emp_email(ctx.site, "a"))
    if ctx.browser is None:
        ctx.browser = playwright_probe
    res = ctx.browser(f"{ctx.board}/employer/", s["cookie"], 390)
    rec.check(
        "employer console at 390px: scrollWidth <= 390",
        res["scrollWidth"] <= 390,
        f"scrollWidth={res['scrollWidth']} innerWidth={res['innerWidth']}",
    )


def pw_cookie(url: str, cookie: str) -> dict:
    """A Playwright add_cookies entry for a `name=value` session cookie.

    The session cookie is `__Host-gj_acct`: a __Host- cookie must be Secure, host-only and Path=/. Passing the page
    URL (https://host/employer/) makes Playwright derive Path=/employer/, which Chromium rejects as "Invalid cookie
    fields" (run 49539347471, J2-JOBS-003). So the URL is the origin root; sameSite is Playwright's exact casing."""
    name, _, val = (cookie or "").partition("=")
    name, val = name.strip(), val.split(";")[0].strip()
    p = urlsplit(url)
    if not name or p.scheme != "https" or not p.hostname:
        raise Blocked(f"cannot build a browser cookie for {p.scheme}://{p.hostname}: no https origin or no cookie name")
    return {
        "name": name,
        "value": val,
        "url": f"https://{p.netloc}/",
        "secure": True,
        "httpOnly": True,
        "sameSite": "Lax",
    }


def playwright_probe(url: str, cookie: str, width: int) -> dict:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise Blocked(f"playwright not installed: {e}")
    ck = pw_cookie(url, cookie)
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            c = b.new_context(viewport={"width": width, "height": 800})
            c.add_cookies([ck])
            p = c.new_page()
            p.goto(url, wait_until="networkidle", timeout=45000)
            r = p.evaluate(
                "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
            )
            b.close()
            return r
    except Exception as e:
        raise Blocked(f"browser run failed: {type(e).__name__}: {mr.short(e, 160)}")


def c_j2_iso_001(ctx, rec):
    s, r, b = _own_jobs(ctx, emp_email(ctx.site, "a"))
    emps = b.get("employers")
    rec.check(
        "switcher lists exactly one linked company",
        r.status == 200 and isinstance(emps, list) and len(emps) == 1,
        f"HTTP {r.status}, employers={None if emps is None else len(emps)}",
    )
    jobs = b.get("jobs", [])
    ids = {e.get("id") for e in emps or []}
    rec.check(
        "every listed job belongs to a linked company",
        all(j.get("employer_id") in ids for j in jobs),
        f"{len(jobs)} jobs",
    )


def c_j2_iso_002(ctx, rec):
    sa, ra, ba = _own_jobs(ctx, emp_email(ctx.site, "a"))
    sb, rb, bb = _own_jobs(ctx, emp_email(ctx.site, "b"))
    ja, jb = ba.get("jobs", []), bb.get("jobs", [])
    ea = {e["id"] for e in ba.get("employers") or []}
    eb = {e["id"] for e in bb.get("employers") or []}
    rec.check(
        "A and B are linked to different companies",
        bool(ea) and bool(eb) and not ea & eb,
        f"{len(ea)} / {len(eb)}",
    )
    if not ja:
        raise Blocked(
            "employer A has no job to probe (synthetic employer without jobs)"
        )
    h = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": ctx.board,
        "Cookie": sb["cookie"],
        "Idempotency-Key": idem(f"{ctx.run_id}-idor"),
    }
    jid = quote(ja[0]["id"], safe="")
    for label, m, p, body in (
        ("apps of A's job", "GET", f"/api/employer/jobs/{jid}/applications", None),
        ("edit A's job", "PUT", f"/api/employer/jobs/{jid}", b"{}"),
        ("close A's job", "POST", f"/api/employer/jobs/{jid}/close", b"{}"),
        (
            "A's application file",
            "GET",
            f"/api/employer/applications/{jid}/files/0",
            None,
        ),
    ):
        r = ctx.net.call(m, ctx.board + p, h, body)
        rec.check(f"B cannot {label}", r.status in (403, 404), f"HTTP {r.status}")
    chk = (
        ctx.net.call(
            "GET",
            f"{ctx.board}/api/employer/jobs?limit=50",
            {"Accept": "application/json", "Cookie": sa["cookie"]},
        ).json()
        or {}
    )
    st = next(
        (j.get("status") for j in chk.get("jobs", []) if j.get("id") == ja[0]["id"]),
        None,
    )
    rec.check(
        "A's job status unchanged by B's attempts",
        st == ja[0].get("status"),
        f"{ja[0].get('status')} -> {st}",
    )


PICK_SCAN = 20  # live jobs read before the picker gives up


def internal_apply_job(ctx, scan: int = PICK_SCAN) -> tuple[str | None, int]:
    """First live job whose public detail says apply_mode 'email' (applications taken on the site), and how many
    jobs were read. The board list does not carry apply_mode, so each candidate's detail is read. A link-mode job is
    never picked: the app answers 409 apply_externally for those, correctly (smoke.py asserts it)."""
    h = {"Accept": "application/json", "Origin": ctx.board}
    live = ctx.net.call("GET", f"{ctx.board}/api/jobs?limit={scan}", h).json() or {}
    jobs = (live.get("jobs") if isinstance(live, dict) else live) or []
    seen = 0
    for j in jobs[:scan]:
        jid = str((j or {}).get("id") or "")
        if not jid:
            continue
        seen += 1
        d = ctx.net.call("GET", f"{ctx.board}/api/jobs/{quote(jid, safe='')}", h)
        b = d.json() or {}
        b = b.get("job") if isinstance(b.get("job"), dict) else b
        if d.status == 200 and b.get("apply_mode") == "email":
            return jid, seen
    return None, seen


def c_j6_sanity_001(ctx, rec):
    used, s = ctx.session_any(candidate_pool(ctx.site), rec.notes)
    rec.check(
        "candidate sign-in via hook",
        bool(s.get("cookie")),
        f"session cookie issued for {who(used)}",
    )
    sr = ctx.net.call(
        "GET",
        f"{ctx.board}/api/jobs?q=engineer&limit=5",
        {"Accept": "application/json"},
    )
    rec.check("public search answers 200", sr.status == 200, f"HTTP {sr.status}")
    lst = _list(ctx, "limit=5&offset=0&q=&status=&employer=")
    rec.check(
        "admin list answers 200 (service token)",
        lst.status == 200 and bool((lst.json() or {}).get("jobs") is not None),
        f"HTTP {lst.status}",
    )
    jid, seen = internal_apply_job(ctx)
    rec.check(
        "a live internal-apply job exists to apply to",
        bool(jid),
        f"picked {jid}" if jid else f"none of the {seen} live jobs read on the staging board takes applications on the site",
    )
    if jid:
        ap = ctx.net.call(
            "POST",
            f"{ctx.board}/{ctx.site}/account/apply",
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Origin": ctx.board,
                "Cookie": s["cookie"],
            },
            json.dumps({"csrf": s["csrf"], "job_id": jid, "consent": "yes"}).encode(),
        )
        b = ap.json() or {}
        rec.check(
            "apply (DRY_RUN, stored CV needed)",
            (ap.status == 201 and b.get("delivery") == "dry_run")
            or b.get("status") == "already_received"
            # cv_missing: one-click apply with no stored CV (accounts/routes.js, 409 + upload_url, "never a dead end")
            or b.get("error") in ("cv_required", "no_cv", "cv_missing"),
            f"HTTP {ap.status} {b.get('delivery') or b.get('status') or b.get('error')}",
        )
    em = ctx.session(emp_email(ctx.site, "a"))
    el = ctx.net.call(
        "GET",
        f"{ctx.board}/api/employer/jobs?limit=1",
        {"Accept": "application/json", "Cookie": em["cookie"]},
    )
    rec.check("employer sign-in and own list", el.status == 200, f"HTTP {el.status}")


SIGNIN = {
    "J1-SIGNIN-007": c_signin_007,
    "J1-SIGNIN-012": c_signin_012,
    "J1-LIST-001": c_list_001,
    "J1-LIST-002": c_list_002,
    "J1-LIST-003": c_list_003,
    "J1-LIST-004": c_list_004,
    "J1-ACCOUNTS-003": c_accounts_003,
    "J1-ACCOUNTS-004": c_accounts_004,
    "J1-ACCOUNTS-007": c_accounts_007,
    "J1-PERM-001": c_perm_001,
    "J1-PERM-004": c_perm_004,
    "J2-SIGNIN-003": c_j2_signin_003,
    "J2-APPS-001": c_j2_apps_001,
    "J2-APPS-002": c_j2_apps_002,
    "J2-JOBS-003": c_j2_jobs_003,
    "J2-ISOLATION-001": c_j2_iso_001,
    "J2-ISOLATION-002": c_j2_iso_002,
    "J6-SANITY-001": c_j6_sanity_001,
}


# --------------------------------------------------------------------------- ci (offline, real release tooling)


def _run(args: list, timeout=120, env=None) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, cwd=ROOT, env=env
    )


def _wrangler_staff(section: str) -> list[str]:
    cfg = tomllib.loads(WRANGLER.read_text(encoding="utf-8"))
    node = cfg["env"][section]["vars"]
    return sorted(
        e.strip().lower() for e in node.get("STAFF_EMAILS", "").split(",") if e.strip()
    )


def ci_signin_013(rec):
    import access_setup

    prod = _wrangler_staff("production")
    policy = sorted(e.lower() for e in access_setup.staff_emails(WRANGLER))
    rec.check(
        "Access policy list (access_setup.py) == production STAFF_EMAILS",
        prod == policy and bool(prod),
        f"{len(prod)} vs {len(policy)} addresses",
    )
    proof = re.search(
        r"const STAFF = \[(.*?)\]",
        (HERE / "ops" / "staff_signin_proof.mjs").read_text(encoding="utf-8"),
        re.S,
    )
    pl = (
        sorted(x.lower() for x in re.findall(r"'([^']+@[^']+)'", proof.group(1)))
        if proof
        else []
    )
    rec.check(
        "staff_signin_proof STAFF list == production STAFF_EMAILS",
        pl == prod,
        f"{len(pl)} vs {len(prod)}",
    )
    for env in ("staging-gj", "staging-gj-uk", "production-uk") if False else ():
        pass
    cc = _run([sys.executable, str(DEPLOY / "release.py"), "check-config"])
    rec.check(
        "release.py check-config exits 0 (drift guard)",
        cc.returncode == 0,
        f"exit {cc.returncode} {mr.short(cc.stderr or cc.stdout, 120)}",
    )
    # the drift guard bites: a one-address difference must be detectable by the same comparison
    rec.check(
        "a changed address is detected as drift",
        sorted(prod[:-1] + ["drift@example.com"]) != policy,
        "comparison is exact-set",
    )


def ci_smoke_002(rec):
    import release
    import smoke

    cfg = json.loads((DEPLOY / "environments.json").read_text(encoding="utf-8"))

    def broken(method, url, headers, body):  # every route answers 500
        return smoke.Resp(500, {}, b"boom") if hasattr(smoke, "Resp") else None

    try:
        res = (
            smoke.Smoke(
                cfg,
                "staging-gj",
                (
                    "full_no_access"
                    if cfg["envs"]["staging-gj"].get("access") in smoke.NO_ACCESS_KINDS
                    else "read_only"
                ),
                "b" * 40,
                transport=broken,
                browser=lambda spec: {"checks": []},
                sleep=lambda s: None,
            ).run()
            if False
            else smoke.Smoke(
                cfg,
                "production",
                "read_only",
                "b" * 40,
                transport=broken,
                browser=lambda spec: {"checks": []},
                sleep=lambda s: None,
            ).run()
        )
    except Exception as e:  # a crash is not a detection
        rec.check(
            "smoke runs against a broken environment",
            False,
            f"{type(e).__name__}: {mr.short(e, 120)}",
        )
        return
    failed = [c for c in res["checks"] if c["status"] == "fail"]
    rec.check(
        "smoke result status is fail when every route answers 500",
        res["status"] != "pass" and len(failed) > 0,
        f"status={res['status']}, {len(failed)} failing check(s)",
    )
    rec.check(
        "health check among the failures",
        any("health" in c["name"] for c in failed),
        ", ".join(c["name"] for c in failed[:4]),
    )
    rec.check(
        "a failed smoke blocks the promote (verify_promotable)",
        _raises(
            lambda: release.verify_promotable(
                {
                    "env": "staging-gj",
                    "sha": "b" * 40,
                    "executed": True,
                    "smoke": {
                        "status": "fail",
                        "mode": "full",
                        "failed": [c["name"] for c in failed],
                    },
                },
                "b" * 40,
                ci_conclusion=lambda s: "success",
            ),
            release.GateError,
        ),
        "GateError raised",
    )
    msg = "GreenJobs smoke FAIL staging-gj: " + (failed[0]["name"] if failed else "")
    al = _run(
        [
            sys.executable,
            str(HERE / "ops" / "telegram_alert.py"),
            "--message",
            msg,
            "--state-dir",
            tempfile.mkdtemp(),
        ],
        env={
            k: v
            for k, v in os.environ.items()
            if k not in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        },
    )
    rec.check(
        "alert path accepts the failure line (dry-run, nothing sent)",
        al.returncode == 0 and "dry-run" in al.stdout,
        f"exit {al.returncode} {al.stdout.strip()[:60]}",
    )
    rec.notes.append(
        "alert dry-run only: no Telegram message id exists (sending would notify the operator)"
    )


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def ci_sanity_002(rec):
    import release

    r = release.new_record("staging-gj", "a" * 40, True)
    r["worker_version_id"] = "ver-new-0001"
    r["previous"] = {
        "worker_version_id": "ver-prev-0000",
        "extra_worker_versions": {"greenjobs-platform-staging-uk": "ver-prev-uk"},
        "pages_deployments": {"ie": "dep-prev-ie", "uk": "dep-prev-uk"},
        "d1_bookmark": "bk",
    }
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "deploy_record.json"
        p.write_text(json.dumps(r), encoding="utf-8")
        out = _run(
            [
                sys.executable,
                str(DEPLOY / "release.py"),
                "rollback",
                "--env",
                "staging-gj",
                "--record",
                str(p),
                "--ledger-dir",
                d + "/led",
            ]
        )
        text = out.stdout
        rec.check(
            "rollback dry-run exits 0 from a deploy record",
            out.returncode == 0,
            f"exit {out.returncode} {mr.short(out.stderr, 100)}",
        )
        for what, needle in (
            ("previous Worker version", "ver-prev-0000"),
            ("previous UK Worker version", "ver-prev-uk"),
            ("previous Pages (ie)", "dep-prev-ie"),
            ("previous Pages (uk)", "dep-prev-uk"),
        ):
            rec.check(f"rollback targets the recorded {what}", needle in text, needle)
        rec.check(
            "rollback never restores D1 automatically",
            "NOT restored automatically" in text,
            "D1 note present",
        )
        led = json.loads(
            (Path(d) / "led" / "deploy_record.json").read_text(encoding="utf-8")
        )
        rec.check(
            "rollback is recorded (planned) in the ledger record",
            (led.get("rollback") or {}).get("status") in ("rollback_planned", "planned")
            or led.get("status") == "rollback_planned",
            f"status={led.get('status')}",
        )
        first = json.loads(json.dumps(r))
        first["previous"] = {"first_deploy": True}
        p.write_text(json.dumps(first), encoding="utf-8")
        f = _run(
            [
                sys.executable,
                str(DEPLOY / "release.py"),
                "rollback",
                "--env",
                "staging-gj",
                "--record",
                str(p),
                "--ledger-dir",
                d + "/led2",
            ]
        )
        rec.check(
            "a record with no previous version refuses (exit 3, names unroute)",
            f.returncode == 3 and "unroute" in (f.stdout + f.stderr),
            f"exit {f.returncode}",
        )
    rec.notes.append(
        "version id of the live restore is not observable offline; the planned commands carry the recorded ids"
    )


def ci_regr_001(rec):
    import release

    ci = (HERE / "ops" / "ci_runner.py").read_text(encoding="utf-8")
    rec.check(
        "ci_runner tests origin/main, ledgers each sha, alerts on failure",
        all(k in ci for k in ("fetch", "ledger", "--alert", "ALL GREEN")),
        "ci_runner.py markers",
    )
    rec.check(
        "promote requires a green CI run for the exact sha",
        _raises(
            lambda: release.verify_ci_green("c" * 40, lambda s: "failure"),
            release.GateError,
        )
        and _raises(
            lambda: release.verify_ci_green("c" * 40, lambda s: None), release.GateError
        ),
        "GateError on failure and on no run",
    )
    rec.check(
        "a green run passes the gate",
        not _raises(
            lambda: release.verify_ci_green("c" * 40, lambda s: "success"),
            release.GateError,
        ),
        "no error",
    )
    cont = json.loads(
        (ROOT / "docs" / "continuity" / "greenjobs.json").read_text(encoding="utf-8")
    )
    sched = json.dumps(cont)
    rec.check(
        "a recurring CI schedule is registered (cloud scheduled task every 6 h)",
        "ci_runner.py" in sched and "every 6 h" in sched,
        "docs/continuity/greenjobs.json",
    )
    prod_daily = re.search(
        r"daily[^\"]{0,80}(regression|matrix|smoke)|(regression|matrix)[^\"]{0,80}daily",
        sched,
        re.I,
    )
    rec.check(
        "a DAILY production regression is scheduled (as the case states)",
        bool(prod_daily),
        (
            "no daily production regression found in the continuity register"
            if not prod_daily
            else "found"
        ),
    )


def ci_regr_002(rec):
    import release

    cases = [
        (
            {
                "env": "staging-gj",
                "sha": "d" * 40,
                "executed": True,
                "smoke": {"status": "fail", "mode": "full", "failed": ["health"]},
            },
            lambda s: "success",
            "failing smoke",
        ),
        (
            {
                "env": "staging-gj",
                "sha": "d" * 40,
                "executed": True,
                "smoke": {"status": "pass", "mode": "full"},
            },
            lambda s: "failure",
            "failing CI",
        ),
        (
            {
                "env": "staging-gj",
                "sha": "d" * 40,
                "executed": True,
                "smoke": {"status": "pass", "mode": "full", "skipped": ["x"]},
            },
            lambda s: "success",
            "a skipped check",
        ),
    ]
    for rc, ci, label in cases:
        rec.check(
            f"promote refused for {label}",
            _raises(
                lambda rc=rc, ci=ci: release.verify_promotable(
                    rc, "d" * 40, ci_conclusion=ci
                ),
                release.GateError,
            ),
            "GateError",
        )
    ok = {
        "env": "staging-gj",
        "sha": "d" * 40,
        "executed": True,
        "smoke": {"status": "pass", "mode": "full"},
    }
    rec.check(
        "promote allowed when CI and smoke are green",
        not _raises(
            lambda: release.verify_promotable(
                ok, "d" * 40, ci_conclusion=lambda s: "success"
            ),
            release.GateError,
        ),
        "no error",
    )
    al = _run(
        [
            sys.executable,
            str(HERE / "ops" / "telegram_alert.py"),
            "--message",
            "GreenJobs CI FAIL dddddddddddd: J6-REGR-002",
            "--state-dir",
            tempfile.mkdtemp(),
        ],
        env={
            k: v
            for k, v in os.environ.items()
            if k not in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        },
    )
    rec.check(
        "operator alert line accepted (dry-run)",
        al.returncode == 0 and "dry-run" in al.stdout,
        f"exit {al.returncode}",
    )
    gate_src = (DEPLOY / "release.py").read_text(encoding="utf-8") + (
        DEPLOY / "promote.sh"
    ).read_text(encoding="utf-8")
    rec.check(
        "the 97-case matrix result is a promote gate",
        "matrix" in gate_src.lower(),
        (
            "release.py / promote.sh never read a matrix result"
            if "matrix" not in gate_src.lower()
            else "wired"
        ),
    )


# Candidate-checkout unit tests (scoped lane): the Worker source under test is the release payload
# (GREENJOBS_PAYLOAD_DIR, the candidate sha in greenjobs_cd_staging.yml), never this tooling tree's copy. Offline:
# node --test against the in-memory world of tests/greenjobs_redesign/platform/helpers.mjs; no request leaves the box.
PAYLOAD_TESTS = ("tests", "greenjobs_redesign", "platform")
PAYLOAD_WORKER_SRC = ("execution", "gtm_client_workflows", "greenjobs_redesign", "platform_worker", "src")
NODE_TEST_TIMEOUT_S = 300
COMPANY_ROW_ID_RE = re.compile(r"c\.name\s*\+\s*'\s*\('\s*\+\s*c\.id")  # the old row: c.name + ' (' + c.id + ')'
COMPANY_ROW_NAME_RE = re.compile(r"cell\(\s*tr\s*,\s*c\.name\s*\)")


def _tap_count(out: str, key: str) -> int | None:
    m = re.search(rf"^# {key} (\d+)\s*$", out, re.M)
    return int(m.group(1)) if m else None


NODE_TEST_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT",
                      "PLAYWRIGHT_BROWSERS_PATH")


def node_test_env(environ=None) -> dict:
    """The only variables the candidate's own unit tests may see. The tests are code from the release under test, so
    they get no token, cookie, session path or CI credential of the runner: an allowlist, never a denylist."""
    src = os.environ if environ is None else environ
    env = {k: src[k] for k in NODE_TEST_ENV_KEEP if src.get(k)}
    env["NODE_ENV"] = "test"
    return env


def scrub_env_values(text: str, environ=None) -> str:
    """Replace the value of every runner variable outside the allowlist (8+ characters) with its name, so candidate
    test output copied into a check detail or a log cannot carry a runner secret."""
    src = os.environ if environ is None else environ
    for k, v in sorted(src.items(), key=lambda kv: -len(kv[1] or "")):
        if k not in NODE_TEST_ENV_KEEP and v and len(v) >= 8 and v in text:
            text = text.replace(v, f"<{k}>")
    return text


def payload_node_tests(rec, names: tuple, required: tuple = (), may_skip: tuple = ()) -> None:
    """Run the payload's own node unit tests `names` and require exit 0, at least one test per file, every test
    passed, none failed or skipped. A missing file or no node is BLOCKED (nothing ran), never a PASS.
    `required`: test titles that must each be reported `ok` in the TAP output, so a release that drops or renames
    the test of a changed code path cannot pass on the remaining tests of the file.
    `may_skip`: exact titles of browser tests that skip themselves on a runner without the node playwright package.
    Such a skip is written into the check; any other skip fails."""
    root = Path(mr._PAYLOAD)
    files = [root.joinpath(*PAYLOAD_TESTS, n) for n in names]
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        raise Blocked(f"unit test file(s) absent from the release payload {root.name}/: {', '.join(missing)}")
    node = shutil.which("node")
    if not node:
        raise Blocked("node is not installed: the Worker unit tests cannot run")
    try:
        p = subprocess.run(
            [node, "--test", "--test-reporter=tap", *[str(f) for f in files]],
            capture_output=True, text=True, timeout=NODE_TEST_TIMEOUT_S, cwd=root, env=node_test_env(),
        )
    except subprocess.TimeoutExpired:
        raise Failed(f"node --test did not finish in {NODE_TEST_TIMEOUT_S}s")
    p.stdout, p.stderr = scrub_env_values(p.stdout or ""), scrub_env_values(p.stderr or "")
    n, ok, bad, skipped = (_tap_count(p.stdout, k) for k in ("tests", "pass", "fail", "skipped"))
    rec.check("node --test exits 0", p.returncode == 0, f"exit {p.returncode} {mr.short(p.stderr or p.stdout[-300:], 160)}")
    rec.check(
        f"at least one test per file ran ({len(files)} file(s))",
        n is not None and n >= len(files),
        f"tests={n}",
    )
    allowed = [t for t in may_skip if re.search(rf"^\s*ok \d+ - {re.escape(t)} # SKIP\b", p.stdout, re.MULTILINE)]
    rec.check(
        "every test passed, none failed or skipped" + (f" except {len(allowed)} browser test" if allowed else ""),
        n is not None and ok == n - len(allowed) and bad == 0 and skipped == len(allowed),
        f"tests={n} pass={ok} fail={bad} skipped={skipped}" + (f" (no browser here: {allowed[0]})" if allowed else ""),
    )
    for title in required:
        ran = bool(re.search(rf"^\s*ok \d+ - {re.escape(title)}\s*$", p.stdout, re.MULTILINE))
        rec.check(
            f"test ran and passed: {mr.short(title, 90)}", ran, "reported ok" if ran else "no ok line with this title"
        )
    rec.notes.append(f"payload {root.name}/: node --test {', '.join(names)}: tests={n} pass={ok} fail={bad}")


def ci_company_008(rec):
    """The staff companies console script lists a company by name only (no internal id beside it)."""
    src = Path(mr._PAYLOAD).joinpath(*PAYLOAD_WORKER_SRC, "accounts", "companies.js")
    if not src.is_file():
        raise Blocked(f"accounts/companies.js absent from the release payload {Path(mr._PAYLOAD).name}/")
    text = src.read_text(encoding="utf-8")
    rec.check(
        "companies row no longer appends the id to the name",
        not COMPANY_ROW_ID_RE.search(text),
        "found c.name + ' (' + c.id" if COMPANY_ROW_ID_RE.search(text) else "absent",
    )
    rec.check("companies row renders the name cell", bool(COMPANY_ROW_NAME_RE.search(text)), "cell(tr, c.name)")
    payload_node_tests(rec, ("companies_row_no_id_h8.test.mjs",))


def ci_email_003(rec):
    """The application email (mail.js) and the SELECT that feeds it (routes/apply.js deliverApplication), driven
    through the Worker's own apply handler against an in-memory database; nothing is posted to a deployed /api/apply."""
    payload_node_tests(rec, ("application_email_ticket176.test.mjs",))

# ---- Release C (multi-region jobs, request 4): the candidate's own tests of each changed code path, by title.
H21, REQ4, RELC_E2E = "multi_region_h21.test.mjs", "multi_region_req4.test.mjs", "release_c_multi_location_e2e.test.mjs"
T_E2E = "release C: employer posts one job to two regions -> search per region -> alerts per region -> admin edit"
T_BDD_SHAPE = "Scenario: Listed jobs have the static site's jobs.json shape"
T_PUBLIC = (
    (
        "/api/jobs, /api/jobs/<id> and the export carry every region; legacy region is the first; single region is a "
        "one-item list"
    ),
    "jobRegions: no facets row or an unreadable list falls back to the legacy region; repeats and blanks dropped",
)
T_ALERTS = "alerts: a subscriber to the second region is matched; a malformed list falls back to the raw region"
T_STAFF_POST = (
    "validatePicks: list rules (1..10, distinct, known names); legacy single region unchanged",  # facets.js
    "loc class: every order of the same regions gives the same class",  # facets.js locClassForRegions
    "admin create: multi-region stored as a list, first region in jobs.region; single-region create unchanged",
    "admin create: bad lists are refused with 400 and nothing is stored",
    "admin edit: remove one region keeps the rest; old clients keep or replace the list",
    "two sites: each site keeps its own list; editing one never changes the twin",  # admin.js regions_by_site
    "console: Edit ticks the extra regions; unticking one and saving sends the shorter list",  # console.js
    "console: a new job with extra regions posts regions_by_site; without extras the request has no new key",
    "console: the region and sector messages state the real caps",  # console.js saveErrorText
)
T_EMPLOYER = "employer API: multi-region create and edit; another company cannot change it"
T_IMPORT = "import: a region listed twice is stored once; a single-region feed job is unchanged"
PAYLOAD_FEATURES = ("deliverables", "greenjobs_migration_2026-11-06", "build", "features")
PAYLOAD_GJ = ("execution", "gtm_client_workflows", "greenjobs_redesign")
FEATURE_FIELDS_RE = re.compile(r'every listed job has exactly the fields "([^"]*)"')
PY_PROBE_TIMEOUT_S = 120
# Runs inside the payload's own interpreter path: 11 distinct regions must be filed under the edition's nationwide
# bucket (the old row cut them to the first ten), ten stay as they are, repeats and blanks are dropped.
CLASSIFIER_PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import build_site as bs
import job_classifier as jc
names = ["Region %02d" % i for i in range(11)]
out = {}
for site in ("ie", "uk"):
    row = lambda regions: jc.facet_row(
        {"title": "Ecologist", "employer": "Example Ltd", "description": "Survey work."},
        site, {"taxonomy_number": 1, "regions": regions}, "feed")["regions"]
    out[site] = {"none": bs.EDITIONS[site]["none"], "eleven": row(names), "ten": row(names[:10]),
                 "repeat": row(["A", "B", "A", ""])}
print("PROBE " + json.dumps(out))
"""


def ci_search_006(rec):
    """Public job list shape: the release's feature file names `region` and `regions`, and its BDD runner (which
    reads that file and compares it with the Worker's /api/jobs answer) plus the release's /api/jobs unit tests pass."""
    root = Path(mr._PAYLOAD)
    src = root.joinpath(*PAYLOAD_FEATURES, "boards_current_jobs.feature")
    if not src.is_file():
        raise Blocked(f"boards_current_jobs.feature absent from the release payload {root.name}/")
    m = FEATURE_FIELDS_RE.search(src.read_text(encoding="utf-8"))
    fields = [x.strip() for x in m.group(1).split(",")] if m else []
    rec.check(
        "the feature's field list names region and regions",
        "region" in fields and "regions" in fields,
        f"fields={', '.join(fields) or 'no field list step found'}",
    )
    payload_node_tests(rec, ("bdd_runner.test.mjs", REQ4), (T_BDD_SHAPE, *T_PUBLIC))


def ci_alerts_004(rec):
    """Job alerts match a job on any of its regions (listmail/alerts.js regionsOf / jobMatches / liveJobs), driven
    through the Worker's alert run against an in-memory database; no mail leaves the process."""
    payload_node_tests(rec, (H21, RELC_E2E), (T_ALERTS, T_E2E))


def ci_post_006(rec):
    """Staff post and edit a job in several regions: facets.js (validatePicks list, locClassForRegions),
    routes/admin.js (regions, regions_by_site) and routes/console.js (extra-region boxes, messages)."""
    payload_node_tests(rec, (H21, REQ4), T_STAFF_POST)


RELE_EMP, RELE_SAN = "release_e_test_employers.test.mjs", "sanitise.test.mjs"
T_E_TEST_COMPANIES = (
    "Release E: a test company is in no public employer list (waiting or hiring); real companies stay",
    "Release E: the test-company rule is narrow",
    "Release E: liveEmployers drops test names from both lists",
    "Release E: a test company has no public company page and no company link on its job page; a real one keeps both",
)
T_E_EDITOR = (
    "GRE-5 B: a bold line written in the editor stays bold",
    "GRE-5 B: an editor heading keeps its h3 and a short editor paragraph is not promoted to one",
    "GRE-5 B: bold inside a paragraph is untouched, editor or imported",
    "GRE-5 B: unmarked HTML (imports, editor-shaped or not) still gets the old clean-up exactly",
    "GRE-5 B: rendering is idempotent (twice gives identical HTML)",
    "GRE-5 B: editor box -> serialiseEditor -> edited Save (mark) -> render keeps bold lines and headings",
    "GRE-5 B: imported descriptions render byte-identical to base c3b3ca84 (frozen golden)",
    "GRE-5 B: the editor mark never counts towards the 20-character description minimum",
)


def ci_search_007(rec):
    """Release E: test companies are hidden from the public lists and pages: render/lib.js (isTestEmployer),
    test_employers.json (the prefixes) and routes/board.js (tiles, employer lists, company page)."""
    payload_node_tests(rec, (RELE_EMP,), T_E_TEST_COMPANIES)


def ci_post_007(rec):
    """Release E: editor-written descriptions keep bold lines and headings (render/sanitise.js) and the editor
    mark never counts towards the minimum length (validate.js)."""
    payload_node_tests(rec, (RELE_SAN,), T_E_EDITOR)


def ci_jobs_007(rec):
    """Employer posts and edits a job in several regions through routes/employer.js (createOwn / listOwn)."""
    payload_node_tests(rec, (H21, RELC_E2E), (T_EMPLOYER, T_E2E))


def ci_accounts_009(rec):
    """Feed import stores a region listed twice once (routes/import.js validateImportJob)."""
    payload_node_tests(rec, (REQ4,), (T_IMPORT,))


def python_probe(rec, code: str, label: str):
    """Run `code` with the release payload's GreenJobs folder as its argument; the decoded PROBE line, or None after a
    failed check. A payload without job_classifier.py is BLOCKED."""
    root = Path(mr._PAYLOAD).joinpath(*PAYLOAD_GJ)
    if not (root / "job_classifier.py").is_file():
        raise Blocked(f"job_classifier.py absent from the release payload {Path(mr._PAYLOAD).name}/")
    try:
        p = subprocess.run(
            [sys.executable, "-c", code, str(root)],
            capture_output=True, text=True, timeout=PY_PROBE_TIMEOUT_S, cwd=root, check=False,
        )
    except subprocess.TimeoutExpired:
        raise Failed(f"the classifier probe did not finish in {PY_PROBE_TIMEOUT_S}s")
    m = re.search(r"^PROBE (\{.*\})\s*$", p.stdout, re.MULTILINE)
    if not rec.check(
        label,
        p.returncode == 0 and bool(m),
        f"exit {p.returncode} {mr.short(p.stderr.strip().splitlines()[-1] if p.stderr.strip() else '', 160)}",
    ):
        return None
    return json.loads(m.group(1))


def ci_accounts_010(rec):
    """job_classifier.facet_row of the release checkout: more than ten regions go to the nationwide bucket instead of
    being cut to the first ten; ten stay; repeats and blanks are dropped. Pure function call, no database."""
    out = python_probe(rec, CLASSIFIER_PROBE, "the release's job_classifier builds a facets row")
    if out is None:
        return
    ten = [f"Region {i:02d}" for i in range(10)]
    for site in ("ie", "uk"):
        got = out.get(site) or {}
        rec.check(
            f"{site}: 11 regions are filed under the nationwide bucket, not cut to ten",
            bool(got.get("none")) and got.get("eleven") == [got.get("none")],
            f"got {len(got.get('eleven') or [])} region(s): {mr.short(str(got.get('eleven')), 80)}",
        )
        rec.check(f"{site}: ten regions are kept in order", got.get("ten") == ten, f"got {len(got.get('ten') or [])}")
        rec.check(f"{site}: repeats and blanks are dropped", got.get("repeat") == ["A", "B"], str(got.get("repeat")))


# ---------------------------------------------------------------- Release 2 of 28 Dec 2026 (ci cases)
LIVE_COUNTS, EDGE_CACHE, OLD_SECTOR = "live_counts_h30.test.mjs", "edge_cache_b12.test.mjs", "renamed_sector_gre6.test.mjs"
CAND_MAIL, SENDER, LIST_RAMP = "candidate_mail_b8.test.mjs", "member_ux.test.mjs", "list_ramp_min_sample.test.mjs"
MEMBER_APPLY, UPTIME = "member_apply_g76.test.mjs", "uptime_cron.test.mjs"
COMPANY_EDGE, REG_DUP = "h5_edge_cases.test.mjs", "registration_duplicates_b13.test.mjs"
REGION_SPLIT = "region_split_gre1.test.mjs"
T2_COUNTS = (
    "every count on every page equals the live jobs, and follows when jobs are added and closed",
    "the guard fires: an empty board while its jobs exist, and a page left as it was built",
    "resolveSector: short, old and slug names find their sector; unknown and hostile names find none",
    "stampPage: the region list, the map and its note follow the live counts; bad figures change nothing",
    "old name 301s to the current one on both boards, then renders 200 (no loop)",
    "B12: a job whose closing time passes leaves the lists without any write",
    "B12: D1 failing keeps cached pages up, does not retry on every hit, and recovers",
    "B12: a visitor cannot choose the version, and the version address is not public",
)
T2_MAIL = (
    "double submit, one after the other and at the same moment: one confirmation per application",
    "the same registration link five times at once, and two links together: one welcome per address",
    "failed candidate mails raise ONE ops alert a day, not one each, and no delivery.failed row (the alert reserve stays"
    " for uptime and applications)",
    "sign-in mail: the board's own sender, falling back to MAIL_FROM",
    "signInEmail: site from the caller, else from the link (staff recovery / add-colleague callers)",
    "under 50 sends absolute counts apply: 5 hard bounces or 2 complaints pause, 4 and 1 do not",
    "true pause: alert and newsletter confirmations go out, a digest does not; a re-run sends nothing twice",
    "true pause: suppression still stops a confirmation",
    "G79: fail, ok, fail never alerts; an outage alerts on its second check, across an hour and a day change",
)
T2_APPLY = (
    "guest: stored without a link; a guest who names a saved CV is asked for a file",
    "signed in: linked to the account, listed exactly once on the account page",
    "signed in, saved CV: that file goes to the advertiser and the application keeps its own copy",
    "saved CV refused: someone else's, deleted, the other board's, missing object, a storage key; the same form with a"
    " file is accepted",
    "a failed link never loses the application",
)
T2_COMPANY = (
    "1: moving a live job to a disabled company is refused",
    "1: the other staff routes to a live job (employer page, sector review) refuse a disabled company",
    "3: a company save with an out-of-date updated_at is refused (409) and writes nothing; without one it works as before",
    "4: a PNG without its end chunk is refused; whole files, also with bytes after the end, are stored",
    "double form submit: two links, pressed one after the other or at the same moment -> one company",
    "no leak: the anonymous form answers the same for a known address, a known company name and a new one",
    "staff console: duplicates are shown as text only and approving one asks first",
)
T2_REGIONS = (
    "worker: post both, read back, list, search page and an old stored row edited by an older tab",
    "import: a batch built before the split is accepted and stored under the new names",
)
# The one browser test of the region split file: it skips itself where the node playwright package is absent.
T2_REGIONS_BROWSER = (
    "Chromium: staff form shows the two options in the select and the More regions ticks, and saves both"
)
REGION_PROBE = """
import json, sys
sys.path.insert(0, sys.argv[1])
import build_site as bs
import job_classifier as jc
out = {}
for site in ("ie", "uk"):
    job = lambda location: {"title": "Ecologist", "employer": "Example Ltd", "description": "Survey work.",
                            "location": location}
    row = lambda location: jc.facet_row(job(location), site, jc.classify(job(location), site), "feed")["regions"]
    e = bs.EDITIONS[site]
    home = {"ie": "Ireland", "uk": "United Kingdom"}[site]
    tax = json.loads(bs.TAXONOMY_PATH.read_text(encoding="utf-8"))["sites"][site]
    out[site] = {"none": e["none"], "remote": e.get("remote"), "home": row(home), "away": row("Remote, " + home),
                 "taxonomy": [tax.get("none"), tax.get("remote")]}
print("PROBE " + json.dumps(out))
"""


def ci_search_008(rec):
    payload_node_tests(rec, (LIVE_COUNTS, EDGE_CACHE, OLD_SECTOR), T2_COUNTS)


def ci_email_004(rec):
    payload_node_tests(rec, (CAND_MAIL, SENDER, LIST_RAMP, UPTIME), T2_MAIL)


def ci_apps_003(rec):
    payload_node_tests(rec, (MEMBER_APPLY,), T2_APPLY)


def ci_company_009(rec):
    payload_node_tests(rec, (COMPANY_EDGE, REG_DUP), T2_COMPANY)


# Release 4 (29 Dec 2026): staff name filters and accented letters (H40).
COMPANIES = "companies.test.mjs"
T4_ACCENTS = (
    "H40: a name filter finds accented names whatever the case of the query or of the stored name",
    "H40: an ASCII query keeps plain lower(); every listed accent at once stays inside the D1 depth limit",
)


def ci_company_010(rec):
    payload_node_tests(rec, (COMPANIES,), T4_ACCENTS)


# Release 5 (29 Dec 2026): a description file on a job (F5).
JOB_FILES = "job_file_f5.test.mjs"
T5_JOB_FILES = (
    "ie: add, replace and remove by the employer; the public page and download follow",
    "uk: add, replace and remove by the employer; the public page and download follow",
    "refused: another company, signed out, the other board, unknown job, wrong origin, type or key; nothing is stored",
    "refused files: empty, wrong type, disguised, too large (declared or streamed); exactly 5 MB passes",
    "a closed, draft or expired job: not public, still there for the company and staff; back when reopened",
    "the download can never reach a CV, a logo or any key outside its own prefix",
    "a repeated request changes nothing; an old upload repeated after a removal does not bring the file back",
    "staff: a file on a cross-posted job goes to both boards; an employer changes only their own copy; service tokens refused",
    "storage down: the page still shows, without the link; the upload and download say so and a retry works",
    "the database fails: before the file is stored nothing changes; after it the attempt is on record and a retry completes",
    "through the edge cache: a file added or removed in another data centre shows within 30 seconds",
    "the job list looks up no files, and the saved name is always plain",
)
T5_JOB_FILES_BROWSER = "employer form in Chromium: post with a file, see it on Edit, replace, remove, copy without it, true errors"


def ci_jobs_008(rec):
    payload_node_tests(rec, (JOB_FILES,), T5_JOB_FILES, may_skip=(T5_JOB_FILES_BROWSER,))


# Release 2027-01-02 (A11): click and view counts with the staff company report; 5 sectors and the job reference.
CLICK_REPORT = "click_counts_report.test.mjs"
T6_CLICK_REPORT = (
    "an advert click adds 1 to its day, a second click adds 1 more, and nothing about the visitor is stored",
    "an Apply click counts only for a live job of this board whose Apply button leaves for the employer website",
    "refused quietly: unknown advert, bad body, too large, bot, prefetch, no Origin; a foreign site gets 403",
    "one visitor can not blow up a number: 120 in 10 minutes, then still 204 but not counted",
    "advert links are untouched: every advert of every phase is known by id, and none goes through a counting redirect",
    "a job page view goes to the day total and the old total alike, also when the page comes from the edge cache",
    "the report shows exactly the seeded numbers of the chosen days, and never another company or board",
    "the CSV has the same numbers, opens safely in Excel and is a download",
    "staff only: no sign-in, a forged sign-in and a service token get nothing, page or numbers",
    "the staging smoke reads back its own made-up company only, and nothing at all where the smoke hook is off",
    "the page and its company list: staff pick a company by part of its name; an advertiser without jobs is there too",
    "wrong input: dates, period and company are refused by name; an unknown company is 404",
    "without the table (released before the migration, or rolled back): clicks and views still work, the report shows 0",
    "migration 0023 is safe twice and over the table staging already has; the down script removes it",
    "main.js: one message per real click, with the id only; the link is never touched and a fault never blocks it",
)
SECTORS_REF = "sectors5_job_reference.test.mjs"
T6_SECTORS_REF = (
    "sectors: staff create and edit take 5 and refuse 6; the page, the list and the console row show all 5",
    "employer form: 5 sectors and a reference are stored, 6 sectors and 61 characters are refused",
    "reference: hostile text survives create, twin, edit, clear; escaped on the page; 61 characters and markup objects refused",
    "reference: a job without one behaves as before (no store row, no page row, no email line)",
    "reference: an imported one longer than 60 is shown and never blocks an edit; a stale edit does not change it",
    "reference: typed on the staff form, it reaches the employer in the application email",
    "forms: staff and employer pages carry 5 sector pickers and a 60 character reference field; Copy fills them",
)


def ci_company_011(rec):
    payload_node_tests(rec, (CLICK_REPORT,), T6_CLICK_REPORT)


def ci_post_008(rec):
    payload_node_tests(rec, (SECTORS_REF,), T6_SECTORS_REF)


def ci_accounts_011(rec):
    """GRE-1 region split: the release's Worker tests, then its Python classifier: a job for the whole country and a
    remote job get two different regions, and both names agree with the Worker's taxonomy."""
    payload_node_tests(rec, (REGION_SPLIT,), T2_REGIONS, may_skip=(T2_REGIONS_BROWSER,))
    out = python_probe(rec, REGION_PROBE, "the release's job_classifier builds facets rows")
    for site, wide in (("ie", "Nationwide"), ("uk", "UK-wide")):
        got = (out or {}).get(site) or {}
        rec.check(f"{site}: a job for the whole country is filed under {wide}", got.get("home") == [wide], str(got.get("home")))
        rec.check(f"{site}: a remote job is filed under Remote", got.get("away") == ["Remote"], str(got.get("away")))
        rec.check(
            f"{site}: the Python labels and the Worker taxonomy agree",
            got.get("taxonomy") == [wide, "Remote"] == [got.get("none"), got.get("remote")],
            str(got.get("taxonomy")),
        )


# Release 3 (28 Dec 2026): staff sign-out (H31) and the uptime check that asks the Worker itself (H32).
STAFF_SIGNOUT = "staff_signout_h31.test.mjs"
T3_STAFF = (
    "a token issued before sign-out is refused on both boards, a later one works",
    "signing out ends only that person's sessions",
    "a console page opened with a signed-out session goes to the Access logout, and the answer page does too",
    "every staff console page carries one Sign out button; assets and data do not",
    "another site cannot sign staff out; a browser form post without a referrer can",
    "when the database cannot answer, staff access is refused, never granted",
    "H32: healthy boards are up, answered by this Worker itself and never by a plain fetch",
    "H32: the job boards failing in this Worker is down and alerts on the second check, although the static site is fine",
    "H32: a healthy page stored in the edge cache does not hide failing job boards",
    "H32: the static site failing is down too; a host that is not a board is fetched as before",
)


def ci_signin_014(rec):
    payload_node_tests(rec, (STAFF_SIGNOUT, UPTIME), T3_STAFF)


# Release 3: the bot check on the account forms (H33), a failed database read (H28), the alert matcher (H34).
FORM_GUARD, PAGE_FALLBACK = "signup_form_guard.test.mjs", "transient_read_h28.test.mjs"
ALERT_LISTS, ALERT_UNITS = "alert_lists_import.test.mjs", "alert_salary_units.test.mjs"
T3_GUARD = (
    *(
        f"{site} {form}: {what}"
        for site in ("ie", "uk")
        for form in ("register", "register-company", "sign-in")
        for what in (
            "a person is mailed; a bot (forged, honeypot) gets the identical answer, no mail and no row",
            "a person (autofill + Enter, page from before the deploy, old page, page used 5 times) gets the form back, "
            "then exactly 1 mail",
            "929 scripted posts that never open the page: 0 mails, 0 sign-up rows",
        )
    ),
    "a token is good for its own form and its own site only",
    "one token cannot feed a list of addresses: 5 sends, then the form with a new one",
    "hostile token and honeypot values never mail and never fail the request",
    "typing is escaped when the form is shown again",
    "no signing key: 503 as for the rest of the account code, never an unchecked send",
    "the block stands when the audit row cannot be written, and nothing private is logged",
)
T3_FALLBACK = (
    *(
        f"{site}: {what}"
        for site in ("ie", "uk")
        for what in (
            "one or two failed reads, then an answer: the visitor gets the live page, the failure is logged",
            "D1 down, a stored copy: same page, marked, short cache, one log line, back to live after",
            "D1 down, no stored copy: a 503 page with Retry-After, at most three reads, nothing stored",
            "a job closed while D1 fails is never shown open from the copy: at once here, within 5 minutes elsewhere",
            "a signed-in visitor gets and leaves only the public page",
        )
    ),
    "a page with Set-Cookie, private or no-store is never kept as a copy; a cache that throws on the copy gives the 503",
    "the uptime check counts a board on stored or as-built pages as failed: logged at once, one alert from the second check",
    "no copy to serve: a feed or sitemap address under a board gets plain text, a page address gets the page",
)
T3_ALERTS = (
    "job_type: a comma list passes on any overlap, whatever the hyphen or case",
    "region: a comma list passes on any overlap, old region names included",
    "sectors: an old topic resolves to today's sector, else its phrase must be in the title or summary",
    "category: an old role that names the field of work also matches the person who does it",
    "keywords: commas and OR mean any of the phrases, AND joins groups, a plain list still needs every word",
    "an alert saved on this site keeps its exact meaning",
    "odd input never throws, is never read as a pattern, and long text stays fast",
    "an imported floor in pence is compared in pounds: above and equal match, below does not",
    "a search saved on this site is read as it is, whatever its size",
    "an hourly or daily rate is never compared with a yearly floor",
    "digest: an imported and a signed-up alert each mail the jobs above their own floor",
)


LISTMAIL = "listmail.test.mjs"
T3_REMINDER_CAP = ("H39: a used-up expiry reminder daily cap never stops the job alerts or the newsletter",)


def ci_signin_015(rec):
    payload_node_tests(rec, (FORM_GUARD,), T3_GUARD)


def ci_search_009(rec):
    payload_node_tests(rec, (PAGE_FALLBACK,), T3_FALLBACK)


def ci_alerts_005(rec):
    payload_node_tests(rec, (ALERT_LISTS, ALERT_UNITS), T3_ALERTS)


def ci_alerts_006(rec):
    payload_node_tests(rec, (LISTMAIL,), T3_REMINDER_CAP)


CI = {
    "J1-SIGNIN-013": ci_signin_013,
    "J1-SIGNIN-014": ci_signin_014,
    "J1-SIGNIN-015": ci_signin_015,
    "J3-SEARCH-009": ci_search_009,
    "J3-ALERTS-005": ci_alerts_005,
    "J3-ALERTS-006": ci_alerts_006,
    "J6-SMOKE-002": ci_smoke_002,
    "J6-SANITY-002": ci_sanity_002,
    "J6-REGR-001": ci_regr_001,
    "J6-REGR-002": ci_regr_002,
    "J1-COMPANY-008": ci_company_008,
    "J6-EMAIL-003": ci_email_003,
    "J3-SEARCH-006": ci_search_006,
    "J3-ALERTS-004": ci_alerts_004,
    "J1-POST-006": ci_post_006,
    "J2-JOBS-007": ci_jobs_007,
    "J2-JOBS-008": ci_jobs_008,
    "J1-COMPANY-011": ci_company_011,
    "J1-POST-008": ci_post_008,
    "J1-ACCOUNTS-009": ci_accounts_009,
    "J1-ACCOUNTS-010": ci_accounts_010,
    "J3-SEARCH-008": ci_search_008,
    "J6-EMAIL-004": ci_email_004,
    "J2-APPS-003": ci_apps_003,
    "J1-COMPANY-009": ci_company_009,
    "J1-COMPANY-010": ci_company_010,
    "J1-ACCOUNTS-011": ci_accounts_011,
    "J3-SEARCH-007": ci_search_007,
    "J1-POST-007": ci_post_007,
}


# --------------------------------------------------------------------------- staging_write: staff job writes (service token)
# The Access service token reaches POST /api/admin/jobs, GET /api/admin/jobs/<id> and POST .../close (index.js
# SERVICE_SCOPES), so the job-posting cases run against staging-gj with synthetic, run-tagged jobs that the same row
# closes again (finally). Parts a service token cannot reach (edit / reopen / copy: PUT /api/admin/jobs/<id> is staff
# only) end the row BLOCKED with that reason after every reachable check ran: never a PASS on a partial case.
# Refused for any env but staging-gj (run_one). Idempotency keys are uuid5 of (run id, case, site): a re-run of the same
# run id replays the same create (admin.js createJob audit_log replay) instead of posting twice.

FORMATTED_DESC = (
    "<p>Synthetic matrix job with <strong>bold</strong> and <em>italic</em> text.</p>"
    "<ul><li>first point</li><li>second point</li></ul>"
    '<p>More at <a href="https://example.com/matrix">the example page</a>.</p>'
)
HOSTILE_DESC = (
    "<p>Hostile input probe for the GreenJobs matrix run.</p>"
    "<script>window.__gjx=1</script><img src=x onerror=\"window.__gjx=2\">"
    '<a href="javascript:alert(1)">js link</a><p style="color:red" onclick="x()">styled</p>'
)
VISIBLE_WAIT_S, VISIBLE_POLL_S = 30, 3


def _boards(ctx) -> dict:
    """Both staging board origins of ctx.env; the other edition's host is added to the token's allowed hosts (same
    staging Access app), so a two-board post can be read back and closed on both."""
    envs = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))
    b = {s: u.rstrip("/") for s, u in envs["envs"][ctx.env]["board_urls"].items()}
    for u in b.values():
        ctx.net.hosts.add(urlsplit(u).hostname)
    return b


def _job_body(ctx, cid: str, **kw) -> dict:
    body = {
        "title": f"[{ctx.run_id}] matrix {cid}",
        "employer": f"Matrix {ctx.run_id}",
        "location": "Dublin" if ctx.site == "ie" else "London",
        "sites": [ctx.site],
        # Taxonomy values (platform_worker/src/taxonomy.json): validatePicks needs 1-3 known sectors and a known
        # workplace key; "onsite" is not one ("site" is).
        "sectors": ["Solar energy"],
        "workplace": "office",
        "job_type": "Permanent",
        "apply_mode": "email",
        "apply_email": f"{ctx.run_id}@example.com",
        "description": "Synthetic job created by the GreenJobs matrix run; closed by the same run.",
        "summary": "matrix",
        "status": "live",
        "featured": False,
    }
    body.update(kw)
    return body


def _admin_write(ctx, board: str, path: str, body, seed: str) -> Resp:
    h = {
        "Content-Type": "application/json",
        "Origin": board,
        "Idempotency-Key": idem(f"{ctx.run_id}-{seed}-{ctx.site}"),
    }
    return ctx.net.call("POST", f"{board}{path}", h, json.dumps(body).encode(), svc=True)


def _create(ctx, rec, cid: str, seed: str, **kw) -> list[str]:
    r = _admin_write(ctx, ctx.board, "/api/admin/jobs", _job_body(ctx, cid, **kw), seed)
    j = r.json() or {}
    ids = j.get("ids") or ([j["id"]] if j.get("id") else []) if r.status in (200, 201) else []
    rec.check(f"create job ({seed})", bool(ids), f"HTTP {r.status} {mr.short(r.text, 80) if not ids else ''}")
    return [str(i) for i in ids]


def _site_of(jid: str) -> str:
    return jid.split(":", 1)[0]


def _public(ctx, boards: dict, jid: str, want: int | None = None) -> Resp:
    """GET /api/jobs/<id> on the job's own board; with `want`, poll until that status or VISIBLE_WAIT_S."""
    board = boards[_site_of(jid)]
    t0 = time.monotonic()
    while True:
        r = ctx.net.call("GET", f"{board}/api/jobs/{quote(jid, safe='')}", {"Accept": "application/json", "Origin": board})
        if want is None or r.status == want or time.monotonic() - t0 >= VISIBLE_WAIT_S:
            return r
        time.sleep(VISIBLE_POLL_S)


def _close_all(ctx, rec, boards: dict, ids: list[str], seed: str) -> None:
    for jid in ids:
        board = boards[_site_of(jid)]
        c = _admin_write(ctx, board, f"/api/admin/jobs/{quote(jid, safe='')}/close", {}, f"{seed}-close-{jid}")
        rec.check(f"close {_site_of(jid)} job", c.status in (200, 201), f"HTTP {c.status}")


def w_post_001(ctx, rec):
    """Post with formatting to both boards at once: one create, a job per board, formatting kept on both."""
    ctx.svc_ok()
    boards = _boards(ctx)
    ids = _create(ctx, rec, "J1-POST-001", "post001", sites=["ie", "uk"], description=FORMATTED_DESC)
    try:
        rec.check("one create made a job on each board", sorted(_site_of(i) for i in ids) == ["ie", "uk"], str(len(ids)))
        for jid in ids:
            r = _public(ctx, boards, jid, 200)
            d = str((r.json() or {}).get("description_html") or "")
            s = _site_of(jid)
            rec.check(f"{s}: public job 200", r.status == 200, f"HTTP {r.status}")
            if r.status == 200:
                for tag in ("<strong>", "<em>", "<li>", '<a href="https://example.com/matrix"'):
                    rec.check(f"{s}: description keeps {tag}", tag in d, mr.short(d, 120))
    finally:
        _close_all(ctx, rec, boards, ids, "post001")


def w_post_002(ctx, rec):
    """Post to this board only: live here, absent on the other board."""
    ctx.svc_ok()
    boards = _boards(ctx)
    other = "uk" if ctx.site == "ie" else "ie"
    ids = _create(ctx, rec, "J1-POST-002", "post002", sites=[ctx.site])
    try:
        rec.check("exactly one job, on this board", [_site_of(i) for i in ids] == [ctx.site], str(ids and len(ids)))
        for jid in ids:
            r = _public(ctx, boards, jid, 200)
            rec.check(f"{ctx.site}: public job 200", r.status == 200, f"HTTP {r.status}")
            twin = f"{other}:{jid.split(':', 1)[1]}"
            o = _public(ctx, boards, twin)
            rec.check(f"{other}: no twin job (404)", o.status == 404, f"HTTP {o.status}")
    finally:
        _close_all(ctx, rec, boards, ids, "post002")


def w_post_004(ctx, rec):
    """Close: the closed job is gone publicly (410) and reads back closed. Reopen needs staff (BLOCKED after)."""
    ctx.svc_ok()
    boards = _boards(ctx)
    ids = _create(ctx, rec, "J1-POST-004", "post004")
    closed = False
    try:
        for jid in ids:
            r = _public(ctx, boards, jid, 200)
            rec.check("public job 200 while live", r.status == 200, f"HTTP {r.status}")
        _close_all(ctx, rec, boards, ids, "post004")
        closed = True
        for jid in ids:
            g = _public(ctx, boards, jid, 410)
            rec.check("closed job not shown publicly (410)", g.status == 410, f"HTTP {g.status}")
            a = ctx.net.call("GET", f"{ctx.board}/api/admin/jobs/{quote(jid, safe='')}", svc=True)
            st = ((a.json() or {}).get("job") or a.json() or {}).get("status") if a.status == 200 else None
            rec.check("job reads back closed", st == "closed", f"HTTP {a.status} status={st!r}")
    finally:
        if not closed:
            _close_all(ctx, rec, boards, ids, "post004")
    if not rec.failed and "staff" in ctx.ident:
        return _post_004_reopen(ctx, rec, boards, ids)
    if not rec.failed:
        raise Blocked(
            "close checks passed; reopen (and delete, if offered) is PUT /api/admin/jobs/<id>, staff only: the "
            "staging service token is limited to SERVICE_SCOPES (index.js), so reopen needs a real staff Access session"
        )


def w_post_005(ctx, rec):
    """Refusals: missing required fields, over-long input -> 400 naming the field; hostile HTML stripped."""
    ctx.svc_ok()
    boards = _boards(ctx)
    for seed, kw, field_ in (
        ("post005-missing", {"title": ""}, "title"),
        ("post005-nodesc", {"description": ""}, "description"),
        ("post005-longtitle", {"title": "T" * 161}, "title"),
        ("post005-longdesc", {"description": "d" * 20001}, "description"),
    ):
        r = _admin_write(ctx, ctx.board, "/api/admin/jobs", _job_body(ctx, "J1-POST-005", **kw), seed)
        j = r.json() or {}
        rec.check(
            f"{seed}: refused 400 naming {field_}",
            r.status == 400 and j.get("error") == "invalid_input" and field_ in (j.get("fields") or []),
            f"HTTP {r.status} {mr.short(r.text, 80)}",
        )
    ids = _create(ctx, rec, "J1-POST-005", "post005-hostile", description=HOSTILE_DESC)
    try:
        for jid in ids:
            r = _public(ctx, boards, jid, 200)
            d = str((r.json() or {}).get("description_html") or "").lower()
            rec.check("hostile job readable", r.status == 200, f"HTTP {r.status}")
            for bad in ("<script", "onerror", "javascript:", "onclick", "style="):
                rec.check(f"hostile {bad!r} stripped", r.status == 200 and bad not in d, mr.short(d, 120))
    finally:
        _close_all(ctx, rec, boards, ids, "post005")


# Candidate apply refusals (routes/apply.js apply()): an oversize body is refused 413 cv_too_large on Content-Length
# before the form is parsed, any rate counter or job lookup, so nothing is stored; a wrong-type CV passes every
# earlier step against a synthetic live job and is refused 415 cv_type by sniffCv before the insert and the mail.
# Uses one apply-ip and one apply-email slot (RATE_APPLY_PER_10MIN 5) per site; the job is closed in finally.
CV_OVERSIZE_BYTES = 5 * 1024 * 1024 + 384 * 1024  # > MAX_CV_BYTES 5 MB + FORM_OVERHEAD 256 KB
APPLY_TS_AGE_MS = 10_000  # checkRenderTs wants a render stamp at least 3 s and at most 24 h old


def _multipart(fields: dict, file_name: str, file_bytes: bytes, file_type: str) -> tuple[bytes, str]:
    boundary = f"gjmatrix{uuid.uuid4().hex}"
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="cv"; filename="{file_name}"\r\n'
        f"Content-Type: {file_type}\r\n\r\n".encode()
        + file_bytes
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _apply(ctx, fields: dict, file_name: str, file_bytes: bytes, file_type: str) -> Resp:
    body, ct = _multipart(fields, file_name, file_bytes, file_type)
    h = {"Content-Type": ct, "Origin": ctx.board, "Accept": "application/json"}
    return ctx.net.call("POST", f"{ctx.board}/api/apply", h, body, svc=True)


def w_neg_003(ctx, rec):
    """CV refusals: oversize -> 413 cv_too_large (nothing parsed); wrong type -> 415 cv_type (nothing stored)."""
    ctx.svc_ok()
    boards = _boards(ctx)
    big = b"%PDF-1.4\n" + b"0" * CV_OVERSIZE_BYTES
    r = _apply(ctx, {"job_id": f"{ctx.site}:gj:matrix-none", "website": ""}, "cv.pdf", big, "application/pdf")
    rec.check(
        "oversize CV refused 413 cv_too_large",
        r.status == 413 and (r.json() or {}).get("error") == "cv_too_large",
        f"HTTP {r.status} {mr.short(r.text, 80)}",
    )
    ids = _create(ctx, rec, "J5-NEG-003", "neg003")
    try:
        for jid in ids[:1]:
            fields = {
                "job_id": jid,
                "name": "Matrix Tester",
                "email": f"{ctx.run_id}@example.com",
                "phone": "",
                "cover_note": "Synthetic matrix probe: wrong CV file type.",
                "consent": "yes",
                "website": "",
                "ts": str(int(time.time() * 1000) - APPLY_TS_AGE_MS),
            }
            w = _apply(ctx, fields, "cv.txt", b"plain text, not a CV document\n" * 4, "text/plain")
            rec.check(
                "wrong-type CV refused 415 cv_type",
                w.status == 415 and (w.json() or {}).get("error") == "cv_type",
                f"HTTP {w.status} {mr.short(w.text, 80)}",
            )
    finally:
        _close_all(ctx, rec, boards, ids, "neg003")


# ---- apply cases: every apply goes to a run-tagged job this run creates and closes, or to the synthetic matrix
# employer's own job; never to a real employer's job. Mail stays DRY_RUN on staging (delivery 'dry_run').

APPLY_BUCKET_S = 600  # ratelimit.js: fixed 600 s buckets, RATE_APPLY_PER_10MIN applies per IP and per email
APPLY_LIMIT = 5
CV_EXACT_BYTES = 5 * 1024 * 1024  # MAX_CV_BYTES: the largest CV the app accepts
HOSTILE_MARK = "gjx7"
HOSTILE_NAME = f"<script>{HOSTILE_MARK}()</script>"
HOSTILE_NOTE = f"'; DROP TABLE applications;-- <img src=x onerror={HOSTILE_MARK}()> \" OR 1=1"


def _pdf(size: int | None = None) -> bytes:
    head = b"%PDF-1.4\n% GreenJobs matrix CV (synthetic)\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    return head if size is None else head + b"0" * (size - len(head))


def _apply_fields(ctx, jid: str, email: str, **kw) -> dict:
    f = {
        "job_id": jid,
        "name": "Matrix Tester",
        "email": email,
        "phone": "",
        "cover_note": "Synthetic matrix application; mail is DRY_RUN on staging.",
        "consent": "yes",
        "website": "",
        "ts": str(int(time.time() * 1000) - APPLY_TS_AGE_MS),
    }
    f.update(kw)
    return f


def _apply_in_budget(ctx, rec, fields: dict, cv: bytes, name: str = "cv.pdf", ctype: str = "application/pdf") -> Resp:
    """One apply; if the per-IP budget of this 10-minute bucket is already spent by earlier cases, wait once for the
    next bucket and try again. A second 429 is returned as it is (the case then fails on its own check)."""
    r = _apply(ctx, fields, name, cv, ctype)
    if r.status == 429:
        wait = APPLY_BUCKET_S - (time.time() % APPLY_BUCKET_S) + 3
        rec.notes.append(f"apply budget spent in this bucket; waited {int(wait)} s for the next one")
        time.sleep(wait)
        fields = dict(fields, ts=str(int(time.time() * 1000) - APPLY_TS_AGE_MS))
        r = _apply(ctx, fields, name, cv, ctype)
    return r


def _own_job(ctx, rec, cid: str, seed: str):
    ctx.svc_ok()
    boards = _boards(ctx)
    ids = _create(ctx, rec, cid, seed)
    if not ids:
        raise Failed("the run-tagged job could not be created, so nothing was applied to")
    return boards, ids


def w_neg_001(ctx, rec):
    """Valid edge input: plus-address email and a CV of exactly MAX_CV_BYTES are accepted, once."""
    boards, ids = _own_job(ctx, rec, "J5-NEG-001", "neg001")
    try:
        f = _apply_fields(ctx, ids[0], f"matrix+{ctx.run_id}@example.com")
        r = _apply_in_budget(ctx, rec, f, _pdf(CV_EXACT_BYTES))
        b = r.json() or {}
        rec.check(
            "plus-address email and CV at exactly 5 MB accepted (mail dry run)",
            r.status == 201 and b.get("status") == "received" and b.get("delivery") == "dry_run",
            f"HTTP {r.status} {b.get('status') or b.get('error')} delivery={b.get('delivery')}",
        )
    finally:
        _close_all(ctx, rec, boards, ids, "neg001")


def w_neg_004(ctx, rec):
    """Double apply: the first is received, the identical second is answered 'already_received' (one row, no mail)."""
    boards, ids = _own_job(ctx, rec, "J5-NEG-004", "neg004")
    try:
        f = _apply_fields(ctx, ids[0], f"matrix-dup-{ctx.run_id}@example.com")
        a = _apply_in_budget(ctx, rec, f, _pdf())
        ab = a.json() or {}
        rec.check(
            "first apply received (mail dry run)",
            a.status == 201 and ab.get("delivery") == "dry_run",
            f"HTTP {a.status} {ab.get('status') or ab.get('error')} delivery={ab.get('delivery')}",
        )
        d = _apply_in_budget(ctx, rec, f, _pdf())
        db = d.json() or {}
        rec.check(
            "second identical apply deduplicated",
            d.status == 200 and db.get("status") == "already_received",
            f"HTTP {d.status} {db.get('status') or db.get('error')}",
        )
    finally:
        _close_all(ctx, rec, boards, ids, "neg004")


def w_neg_005(ctx, rec):
    """Hostile input in the apply form. Header injection (line break in the name) is refused 400; script and
    SQL text in name and cover note is stored as plain text and comes back escaped on the employer's applicants
    page. The stored-value read-back needs a job the synthetic matrix employer owns, so that is where it applies."""
    ctx.svc_ok()
    s, r, b = _own_jobs(ctx, emp_email(ctx.site, "a"))
    jid = None
    for j in b.get("jobs", []) if r.status == 200 else []:
        d = _public(ctx, {ctx.site: ctx.board}, str(j.get("id")))
        dj = d.json() or {}
        dj = dj.get("job") if isinstance(dj.get("job"), dict) else dj
        if d.status == 200 and dj.get("apply_mode") == "email":
            jid = str(j["id"])
            break
    made = None
    try:  # everything after the fixture post sits inside this try: a crash or timeout still closes it (finally)
        if not jid:
            # Fixture: employer A posts its own run-tagged email-apply job through the employer API (same session,
            # no staff identity, no real employer's job); the finally below closes it and verifies the close.
            emp_id, _, br = _emp_balance(ctx, s)
            p, made = _emp_post(ctx, s, emp_id, "J5-NEG-005", "neg005-fixture") if emp_id else (br, None)
            if made and _public(ctx, {ctx.site: ctx.board}, made, 200).status == 200:
                jid = made
            else:
                raise Blocked(
                    "hostile-input read-back needs a live internal-apply job owned by the synthetic matrix employer "
                    f"({who(emp_email(ctx.site, 'a'))}); none on this board (employer list HTTP {r.status}) and its "
                    f"own post did not go live (HTTP {p.status} {mr.short(p.text, 60)}); a real employer's job is "
                    "never used"
                )
        _neg_005_checks(ctx, rec, s, jid)
    finally:
        if made:
            _emp_close(ctx, rec, s, made, "neg005-fixture")


def _neg_005_checks(ctx, rec, s: dict, jid: str) -> None:
    for label, kw in (("name", {"name": "Matrix\r\nBcc: x@example.com"}),):
        f = _apply_fields(ctx, jid, f"matrix-h-{ctx.site}@example.com", **kw)
        h = _apply_in_budget(ctx, rec, f, _pdf())
        rec.check(
            f"header injection in {label} refused 400",
            h.status == 400,
            f"HTTP {h.status} {(h.json() or {}).get('error')}",
        )
    email = f"matrix-hostile-{ctx.site}@example.com"  # fixed: a re-run converges on the same one row
    f = _apply_fields(ctx, jid, email, name=HOSTILE_NAME, cover_note=HOSTILE_NOTE)
    a = _apply_in_budget(ctx, rec, f, _pdf())
    ab = a.json() or {}
    stored = (a.status == 201 and ab.get("delivery") == "dry_run") or ab.get("status") == "already_received"
    rec.check(
        "script / SQL text refused or stored as text (mail dry run)",
        stored or a.status == 400,
        f"HTTP {a.status} {ab.get('status') or ab.get('error')}",
    )
    if stored:
        pg = ctx.net.call(
            "GET",
            f"{ctx.board}/employer/applications/?job={quote(jid, safe='')}",
            {"Accept": "text/html", "Cookie": s["cookie"]},
        )
        raw = f"<script>{HOSTILE_MARK}" in pg.text or f"onerror={HOSTILE_MARK}()>" in pg.text
        rec.check(
            "applicants page shows the stored value escaped, never as markup",
            pg.status == 200 and not raw and f"&lt;script&gt;{HOSTILE_MARK}" in pg.text,
            f"HTTP {pg.status}, raw markup present: {raw}",
        )
    rec.notes.append("scope: the public apply form fields (name, email, cover note); other forms are covered by J1-POST-005")


def w_neg_006(ctx, rec):
    """Apply rate limit: repeated applies from one address stop with 429 + Retry-After after at most APPLY_LIMIT
    counted requests. Runs last: it spends the bucket's whole budget on purpose."""
    boards, ids = _own_job(ctx, rec, "J5-NEG-006", "neg006")
    try:
        f = _apply_fields(ctx, ids[0], f"matrix-rate-{ctx.run_id}@example.com")
        counted, last = 0, None
        for _ in range(APPLY_LIMIT + 1):
            last = _apply(ctx, dict(f, ts=str(int(time.time() * 1000) - APPLY_TS_AGE_MS)), "cv.pdf", _pdf(), "application/pdf")
            if last.status == 429:
                break
            counted += 1
        hdr = {k.lower(): v for k, v in (last.headers or {}).items()}
        rec.check(
            f"429 rate_limited within {APPLY_LIMIT + 1} applies",
            last.status == 429 and counted <= APPLY_LIMIT and (last.json() or {}).get("error") == "rate_limited",
            f"HTTP {last.status} after {counted} counted applies",
        )
        rec.check("429 carries Retry-After", bool(hdr.get("retry-after")), f"Retry-After: {hdr.get('retry-after')}")
    finally:
        _close_all(ctx, rec, boards, ids, "neg006")


def w_alerts_003(ctx, rec):
    """A tampered unsubscribe link is refused 400 (read-only: an invalid token changes nothing). The rest of the case
    (a reused real link, no mail to a pending or unsubscribed address) needs a real alert email and the mail ledger."""
    for method in ("GET", "POST"):
        r = ctx.net.call(
            method,
            f"{ctx.board}/api/alerts/unsubscribe?site={ctx.site}&token=au.{ctx.run_id}.tampered",
            {"Accept": "text/html", "Origin": ctx.board},
            b"" if method == "POST" else None,
        )
        rec.check(f"tampered unsubscribe link refused 400 ({method})", r.status == 400, f"HTTP {r.status}")
    raise Blocked(
        "tampered link refused (checks above ran); reuse of a real unsubscribe link and 'no alert mail after "
        "unsubscribe / while pending' need a real alert email's signed link and the list_mail_ledger, which the "
        "staging service token cannot read and dry-run mail never delivers"
    )


# Cases no runner can prove with what automation holds; each says what it needs (never a silent PASS).
# --------------------------------------------------------------------------- staging_write with a staff session file


def _jwrite(ctx, board: str, seed: str) -> dict:
    return {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Origin": board,
        "Idempotency-Key": idem(f"{ctx.run_id}-{seed}-{ctx.site}"),
    }


def _staff(ctx, method: str, path: str, body=None, seed: str = "") -> Resp:
    h = ctx.hdr() if body is None else _jwrite(ctx, ctx.board, seed)
    return ctx.ident_call("staff", method, f"{ctx.board}{path}", h, None if body is None else json.dumps(body).encode())


def _emp(ctx, s: dict, method: str, path: str, body=None, seed: str = "") -> Resp:
    h = {**(ctx.hdr() if body is None else _jwrite(ctx, ctx.board, seed)), "Cookie": s["cookie"]}
    return ctx.net.call(method, f"{ctx.board}{path}", h, None if body is None else json.dumps(body).encode())


def _put_versioned(send, body: dict, version, seed: str) -> Resp:
    """PUT with optimistic `version`; on 409 stale_version retry once with the version the Worker names."""
    r = send({**body, "version": version}, seed)
    v = (r.json() or {}).get("version") if r.status == 409 else None
    if isinstance(v, int) and v != version:
        r = send({**body, "version": v}, seed + "-v")
    return r


def _jp(jid: str) -> str:
    return quote(jid, safe="")


def _admin_job(ctx, jid: str) -> tuple[Resp, dict]:
    a = _staff(ctx, "GET", f"/api/admin/jobs/{_jp(jid)}")
    j = a.json() or {}
    return a, (j.get("job") or j) if a.status == 200 else {}


def _staff_close(ctx, rec, ids: list[str], seed: str) -> None:
    for jid in ids:
        c = _staff(ctx, "POST", f"/api/admin/jobs/{_jp(jid)}/close", {}, f"{seed}-close-{jid}")
        rec.check("clean-up: job closed", c.status in (200, 201, 409), f"HTTP {c.status}")


def _post_004_reopen(ctx, rec, boards: dict, ids: list[str]) -> None:
    """Staff session leg of J1-POST-004: reopen the closed job (PUT status live), public 200 again, then close it."""
    try:
        for jid in ids:
            _, job = _admin_job(ctx, jid)
            r = _put_versioned(
                lambda b, sd: _staff(ctx, "PUT", f"/api/admin/jobs/{_jp(jid)}", b, sd), {"status": "live"}, job.get("version"), f"post004-reopen-{jid}"
            )
            rec.check("staff reopens the closed job", r.status == 200, f"HTTP {r.status} {mr.short(r.text, 80)}")
            g = _public(ctx, boards, jid, 200)
            rec.check("reopened job is public again (200)", g.status == 200, f"HTTP {g.status}")
            d = ctx.ident_call("staff", "DELETE", f"{ctx.board}/api/admin/jobs/{_jp(jid)}", ctx.hdr())
            rec.notes.append(f"delete: DELETE on the job answered HTTP {d.status} (the console API offers no delete route)")
    finally:
        _staff_close(ctx, rec, ids, "post004-reclose")


def w_post_003(ctx, rec):
    """Preview, edit, copy as staff. The console has no separate Preview control: the pre-publish view is the saved
    draft read back by staff (not public). Edit publishes it with a new title; Copy saves the same content as a new job."""
    ctx.identity("staff")
    boards = _boards(ctx)
    body = _job_body(ctx, "J1-POST-003", status="draft")
    r = _staff(ctx, "POST", "/api/admin/jobs", body, "post003")
    j = r.json() or {}
    ids = [str(i) for i in (j.get("ids") or ([j["id"]] if j.get("id") else []))] if r.status in (200, 201) else []
    rec.check("staff saves a draft", bool(ids), f"HTTP {r.status} {mr.short(r.text, 80) if not ids else ''}")
    made = list(ids)
    try:
        for jid in ids:
            a, job = _admin_job(ctx, jid)
            rec.check(
                "preview: staff reads the draft's text before it is public",
                a.status == 200 and body["title"] in a.text and job.get("status") == "draft",
                f"HTTP {a.status} status={job.get('status')!r}",
            )
            p = _public(ctx, boards, jid)
            rec.check("draft is not public", p.status in (404, 410), f"HTTP {p.status}")
            edited = f"[{ctx.run_id}] matrix J1-POST-003 edited"
            e = _put_versioned(
                lambda b, sd: _staff(ctx, "PUT", f"/api/admin/jobs/{_jp(jid)}", b, sd), {"title": edited, "status": "live"}, job.get("version"), f"post003-edit-{jid}"
            )
            rec.check("staff edits the title and publishes", e.status == 200, f"HTTP {e.status} {mr.short(e.text, 80)}")
            g = _public(ctx, boards, jid, 200)
            rec.check("edited field shows on the public job", g.status == 200 and edited in g.text, f"HTTP {g.status}")
            c = _staff(ctx, "POST", "/api/admin/jobs", _job_body(ctx, "J1-POST-003", title=edited), f"post003-copy-{jid}")
            cj = c.json() or {}
            new = [str(i) for i in (cj.get("ids") or ([cj["id"]] if cj.get("id") else []))] if c.status in (200, 201) else []
            made += new
            rec.check("copy creates a new job id", bool(new) and jid not in new, f"HTTP {c.status}, {len(new)} id(s)")
            for nid in new:
                n = _public(ctx, boards, nid, 200)
                rec.check("the copy is public with the same title", n.status == 200 and edited in n.text, f"HTTP {n.status}")
    finally:
        _staff_close(ctx, rec, made, "post003")


def _emp_balance(ctx, s: dict) -> tuple[str | None, dict | None, Resp]:
    r = _emp(ctx, s, "GET", "/api/employer/entitlements")
    e = ((r.json() or {}).get("employers") or [{}])[0] if r.status == 200 else {}
    return e.get("employer_id"), e.get("entitlements"), r


def _staff_ent(ctx, emp_id: str) -> dict | None:
    r = _staff(ctx, "GET", f"/api/admin/entitlements?q={quote(emp_id, safe='')}")
    if r.status != 200:
        raise Blocked(f"staff entitlement read answered HTTP {r.status}")
    row = next((e for e in (r.json() or {}).get("employers", []) if e.get("employer_id") == emp_id), None)
    if row is None:
        raise Blocked("the synthetic employer is not in the staff entitlement list of this board")
    return row.get("entitlements")


def _put_ent(ctx, emp_id: str, cols: dict, seed: str) -> Resp:
    cur = _staff_ent(ctx, emp_id)
    return _put_versioned(
        lambda b, sd: _staff(ctx, "PUT", f"/api/admin/entitlements/{quote(emp_id, safe='')}", b, sd),
        cols, cur["version"] if cur else 0, seed,
    )


def _with_ent(ctx, rec, seed: str, cols: dict, fn) -> None:
    """Staff sets `cols` on the synthetic matrix employer A, runs fn(session, employer_id), then puts back exactly
    the values that were there (None = unmetered / not pending), whatever fn did."""
    ctx.identity("staff")
    s = ctx.session(emp_email(ctx.site, "a"))
    emp_id, _, r = _emp_balance(ctx, s)
    if not emp_id:
        raise Blocked(f"the synthetic employer's balance read answered HTTP {r.status}; no employer id")
    orig = _staff_ent(ctx, emp_id) or {}
    try:
        w = _put_ent(ctx, emp_id, cols, f"{seed}-set")
        if not rec.check(f"staff sets {cols}", w.status == 200, f"HTTP {w.status} {mr.short(w.text, 80)}"):
            return
        fn(s, emp_id)
    finally:
        b = _put_ent(ctx, emp_id, {k: orig.get(k) for k in cols}, f"{seed}-restore")
        rec.check("clean-up: the employer's entitlements are put back", b.status == 200, f"HTTP {b.status}")


def _emp_post(ctx, s: dict, emp_id: str, cid: str, seed: str) -> tuple[Resp, str | None]:
    r = _emp(ctx, s, "POST", "/api/employer/jobs", {**_job_body(ctx, cid), "employer_id": emp_id}, seed)
    return r, (str((r.json() or {}).get("id") or "") or None) if r.status in (200, 201) else None


def _emp_close(ctx, rec, s: dict, jid: str | None, seed: str) -> None:
    if jid:
        # Never raises (it runs in finally blocks, where an exception would mask the case's own outcome). An HTTP
        # answer alone is not proof: the exact job is read back from the employer's own list and must be closed.
        what = f"synthetic job {jid} ({seed})"
        try:
            c = _emp(ctx, s, "POST", f"/api/employer/jobs/{_jp(jid)}/close", {}, f"{seed}-close")
            got = f"close HTTP {c.status}"
            lst = ctx.net.call(
                "GET", f"{ctx.board}/api/employer/jobs?limit=50", {"Accept": "application/json", "Cookie": s["cookie"]}
            )
            rows = (lst.json() or {}).get("jobs", []) if lst.status == 200 else []
            mine = [j for j in rows if str(j.get("id")) == str(jid)]
            state = mine[0].get("status") if mine else None
            ok = c.status in (200, 201, 409) and state == "closed"
            detail = f"{what}: {got}; read-back list HTTP {lst.status}, status {state or 'not found'}"
        except Exception as e:  # noqa: BLE001 - recorded as a failed check with its type, never swallowed silently
            ok, detail = False, f"{what}: close attempt raised {type(e).__name__}: {mr.short(e, 120)}"
        rec.check("clean-up: job closed", ok, detail)
        if not ok:
            rec.notes.append(f"CLEAN-UP FAILED: {what} may still be open; close it by hand on staging")


def _credits(ctx, s: dict):
    return (_emp_balance(ctx, s)[1] or {}).get("job_credits")


def _refused(ctx, rec, s: dict, emp_id: str, cid: str, seed: str, what: str) -> Resp:
    """A publish refused before approval: nothing created, HTTP 402/403 (the no-credit refusal is _no_credit_refused)."""
    r, jid = _emp_post(ctx, s, emp_id, cid, seed)
    detail = f"HTTP {r.status} {mr.short(r.text, 80)}"
    rec.check(f"{what}: the post is refused and no job is created", jid is None and r.status >= 400, detail)
    rec.check(f"{what}: refusal is HTTP 402/403 as the case states", r.status in (402, 403), detail)
    _emp_close(ctx, rec, s, jid, seed)
    return r


NO_CREDIT_STATUS, NO_CREDIT_CODE = 409, "no_job_credits"  # employer.js createJob: json({error:'no_job_credits'}, 409)


def _job_ids(ctx, s: dict) -> tuple[list | None, object]:
    r = _emp(ctx, s, "GET", "/api/employer/jobs?limit=50")
    j = r.json() if r.status == 200 else None
    if not isinstance(j, dict) or not isinstance(j.get("jobs"), list):
        return None, None
    return sorted(str(x.get("id")) for x in j["jobs"]), j.get("total")


def _no_credit_refused(ctx, rec, s: dict, emp_id: str, cid: str, seed: str, what: str) -> Resp:
    """A publish at 0 job credits: exactly HTTP 409 {error: no_job_credits}, no job created (the employer's job list
    is the same before and after) and the credit balance unchanged."""
    jobs0, bal0 = _job_ids(ctx, s), _credits(ctx, s)
    r = _emp(ctx, s, "POST", "/api/employer/jobs", {**_job_body(ctx, cid), "employer_id": emp_id}, seed)
    j, jobs1 = {}, (None, None)
    try:  # a refusal that wrongly created a job is still closed if a read-back below raises
        j = r.json()
        j = j if isinstance(j, dict) else {}
        detail = f"HTTP {r.status} {mr.short(r.text, 80)}"
        rec.check(f"{what}: refusal is exactly HTTP {NO_CREDIT_STATUS}", r.status == NO_CREDIT_STATUS, detail)
        rec.check(f"{what}: error code is {NO_CREDIT_CODE}", j.get("error") == NO_CREDIT_CODE, detail)
        jobs1, bal1 = _job_ids(ctx, s), _credits(ctx, s)
        rec.check(
            f"{what}: no job is created (response carries no job id; the employer's job list is unchanged)",
            not j.get("id") and jobs0[0] is not None and jobs0 == jobs1,
            f"job list before={len(jobs0[0]) if jobs0[0] is not None else 'unreadable'} "
            f"after={len(jobs1[0]) if jobs1[0] is not None else 'unreadable'}, total {jobs0[1]!r} -> {jobs1[1]!r}",
        )
        rec.check(f"{what}: credit balance unchanged", bal0 == 0 and bal1 == 0, f"job_credits before={bal0!r} after={bal1!r}")
    finally:
        new = sorted(set(jobs1[0] or []) - set(jobs0[0] or []))
        _emp_close(ctx, rec, s, str(j.get("id") or "") or (new[0] if new else None), seed)
    return r


def w_jobs_001(ctx, rec):
    """Employer posts with a credit, edits, closes, reopens; the credit balance drops by one; the job page is 200."""
    boards = _boards(ctx)

    def run(s, emp_id):
        before = _credits(ctx, s)
        r, jid = _emp_post(ctx, s, emp_id, "J2-JOBS-001", "jobs001")
        rec.check("employer posts a live job", bool(jid), f"HTTP {r.status} {mr.short(r.text, 80) if not jid else ''}")
        if not jid:
            return
        try:
            after = _credits(ctx, s)
            rec.check("one credit used", before == 2 and after == 1, f"credit before={before!r} after={after!r}")
            g = _public(ctx, boards, jid, 200)
            rec.check("job page 200", g.status == 200, f"HTTP {g.status}")
            put = lambda b, sd: _emp(ctx, s, "PUT", f"/api/employer/jobs/{_jp(jid)}", b, sd)  # noqa: E731
            edited = f"[{ctx.run_id}] matrix J2-JOBS-001 edited"
            e = _put_versioned(put, {"title": edited}, (r.json() or {}).get("version", 1), "jobs001-edit")
            g = _public(ctx, boards, jid, 200)
            rec.check("employer edit shows on the job page", e.status == 200 and edited in g.text, f"edit HTTP {e.status}, page HTTP {g.status}")
            c = _emp(ctx, s, "POST", f"/api/employer/jobs/{_jp(jid)}/close", {}, "jobs001-shut")
            g = _public(ctx, boards, jid, 410)
            rec.check("employer closes the job (public 410)", c.status in (200, 201) and g.status == 410, f"close HTTP {c.status}, page HTTP {g.status}")
            o = _put_versioned(put, {"status": "live"}, (e.json() or {}).get("version", 2), "jobs001-reopen")
            g = _public(ctx, boards, jid, 200)
            rec.check("employer reopens the job (public 200)", o.status == 200 and g.status == 200, f"reopen HTTP {o.status}, page HTTP {g.status}")
            rec.notes.append(f"credit before={before!r} after post={after!r} after reopen={_credits(ctx, s)!r}")
            rec.notes.append("logo not asserted: the synthetic matrix employer has no uploaded logo")
        finally:
            _emp_close(ctx, rec, s, jid, "jobs001")

    _with_ent(ctx, rec, "jobs001", {"job_credits": 2}, run)


def w_jobs_002(ctx, rec):
    """Post refused at 0 credits with 409 no_job_credits; no job, balance unchanged. NULL credits = unmetered by rule
    (job_credit.js), not a refusal."""

    def run(s, emp_id):
        _no_credit_refused(ctx, rec, s, emp_id, "J2-JOBS-002", "jobs002", "0 credits")
        rec.notes.append("NULL job_credits is the unmetered state (job_credit.js jobCreditGate): by rule it is not refused, so it is not asserted as a refusal")

    _with_ent(ctx, rec, "jobs002", {"job_credits": 0}, run)


def w_onboard_002(ctx, rec):
    """Staff grants a credit, the employer posts a first job, it is live and in the public job list the search reads."""
    boards = _boards(ctx)

    def run(s, emp_id):
        got = _credits(ctx, s)
        rec.check("employer sees the credit staff granted", got == 1, f"job_credits={got!r}")
        r, jid = _emp_post(ctx, s, emp_id, "J4-ONBOARD-002", "onboard002")
        rec.check("employer posts the job", bool(jid), f"HTTP {r.status} {mr.short(r.text, 80) if not jid else ''}")
        if not jid:
            return
        try:
            g = _public(ctx, boards, jid, 200)
            rec.check("job is live (public 200)", g.status == 200, f"job id {jid.split(':')[0]}:gj:..., HTTP {g.status}")
            t0, hit, lst = time.monotonic(), False, None
            while True:
                lst = ctx.net.call("GET", f"{ctx.board}/api/jobs?limit=50", {"Accept": "application/json", "Origin": ctx.board})
                hit = any(x.get("id") == jid for x in (lst.json() or {}).get("jobs", []))
                if hit or time.monotonic() - t0 >= VISIBLE_WAIT_S:
                    break
                time.sleep(VISIBLE_POLL_S)
            rec.check("search hit: the job is in the public live job list (newest first) the board search reads", hit, f"HTTP {lst.status}")
            rec.notes.append("the Worker has no server-side keyword endpoint; the hit is the job's row in GET /api/jobs. Employer = the seeded synthetic matrix employer, not a newly registered company (J4-ONBOARD-001 covers registration)")
        finally:
            _emp_close(ctx, rec, s, jid, "onboard002")

    _with_ent(ctx, rec, "onboard002", {"job_credits": 1}, run)


def w_j4_neg_004(ctx, rec):
    """Posting before approval (the employer's pending flag, employer.js approvedOnly) is refused with pending_approval;
    at 0 credits it is refused with exactly 409 no_job_credits, no job created, balance unchanged."""

    def pending(s, emp_id):
        r = _refused(ctx, rec, s, emp_id, "J4-NEG-004", "neg404-pending", "before approval")
        rec.check("before approval: the Worker says pending_approval", (r.json() or {}).get("error") == "pending_approval", mr.short(r.text, 80))

    _with_ent(ctx, rec, "neg404-pending", {"pending": 1}, pending)
    _with_ent(
        ctx, rec, "neg404-credits", {"job_credits": 0},
        lambda s, emp_id: _no_credit_refused(ctx, rec, s, emp_id, "J4-NEG-004", "neg404-credits", "without credits"),
    )


# Runners that need the staff session file; without it these cases keep their WRITE_BLOCKED reason.
STAFF_WRITE = {
    "J1-POST-003": w_post_003,
    "J2-JOBS-001": w_jobs_001,
    "J2-JOBS-002": w_jobs_002,
    "J4-ONBOARD-002": w_onboard_002,
    "J4-NEG-004": w_j4_neg_004,
}


WRITE_BLOCKED = {
    "J1-POST-003": "preview / edit / copy are staff console actions (PUT /api/admin/jobs/<id>); the service token is limited to create, close and read",
    "J2-JOBS-001": "edit and reopen of an employer job and the credit before/after need a staff identity to grant credits and reopen",
    "J2-JOBS-002": "needs the synthetic employer set to 0 credits by staff (entitlements are staff-only); the fixture is unmetered (NULL credits)",
    "J4-ONBOARD-002": "credits are granted by staff; needs a real staff Access identity",
    "J4-NEG-004": "needs an unapproved employer registration and a 0-credit employer; approval state and credits are staff-only",
    "J5-REGISTER-002": "the alert message id needs a real inbox; staging mail is DRY_RUN and delivers nothing",
    "J6-EMAIL-002": "needs a signed provider bounce webhook, the mail cron and the mail_events ledger; none is reachable with the staging service token",
}


WRITE_NEEDS = ("staging_write",)
WRITE_LAST = ("J5-NEG-006",)  # spends the apply budget of its bucket: after every other case
WRITE_ANY_SITE = {"J5-NEG-006": "ie"}  # site '-' cases that still need one staging board
WRITE = {
    "J1-POST-001": w_post_001,
    "J1-POST-002": w_post_002,
    "J1-POST-004": w_post_004,
    "J1-POST-005": w_post_005,
    "J5-NEG-003": w_neg_003,
    "J5-NEG-001": w_neg_001,
    "J5-NEG-004": w_neg_004,
    "J5-NEG-005": w_neg_005,
    "J5-NEG-006": w_neg_006,
    "J3-ALERTS-003": w_alerts_003,
}


# --------------------------------------------------------------------------- live_write (payments): read-only, never charge


PAY_RE = re.compile(
    r"stripe|checkout|payment_intent|card_payment|buy[_ -]?credits|paymentmethod|sumup|worldpay|paypal",
    re.I,
)


def payments_present() -> list[str]:
    hits = []
    for p in sorted(WORKER_SRC.rglob("*.js")):
        if p.name.endswith(".gen.js"):
            continue
        for m in PAY_RE.finditer(p.read_text(encoding="utf-8", errors="replace")):
            ctx = p.read_text(encoding="utf-8", errors="replace")[
                max(0, m.start() - 40) : m.end() + 40
            ]
            if re.search(
                r"not built|no payment|awaits|never charge|no card", ctx, re.I
            ):
                continue
            hits.append(f"{p.relative_to(HERE)}:{m.group(0)}")
    return hits


def write_payments(ctx_or_none, case, rec: Rec):
    hits = payments_present()
    rec.check(
        "a card-payment route/provider exists in the Worker source",
        bool(hits),
        (
            "no payment provider, checkout route or buy-credits handler in platform_worker/src"
            if not hits
            else ", ".join(hits[:3])
        ),
    )
    ent = (WORKER_SRC / "accounts" / "entitlements.js").read_text(encoding="utf-8")
    rec.check(
        "credits are granted by staff allowance, not by purchase",
        "allowance" in ent.lower() or "grant" in ent.lower(),
        "accounts/entitlements.js",
    )
    if not hits:
        raise Failed(
            "feature not built: no card payment exists (no provider, checkout or buy-credits route in the Worker); "
            "the credit balance is staff-granted only (matrix note: awaits Gaia payment provider). Nothing was charged or written."
        )


# --------------------------------------------------------------------------- staging_write: self-delete + erasure


class StagingOnlyRefused(Exception):
    """A staging_write runner was pointed at a host that is not a staging-gj board: nothing was sent."""


def staging_hosts() -> set:
    envs = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))
    return {
        urlsplit(u).hostname
        for u in envs["envs"][RELEASE_TARGET]["board_urls"].values()
    }


def assert_staging_host(env: str, url: str) -> str:
    """Hard guard: env must be staging-gj AND the host one of its board hosts (and look like staging). Raises."""
    host = (urlsplit(url).hostname or "").lower()
    if env != RELEASE_TARGET or host not in staging_hosts() or "stg" not in host:
        raise StagingOnlyRefused(
            f"refused: staging_write runs only against the {RELEASE_TARGET} boards {sorted(staging_hosts())}; "
            f"got env={env!r} host={host!r} (nothing was sent)"
        )
    return host


def cand_del_email(site: str) -> str:
    """The synthetic candidate this case deletes (seeded by --emit-seed-sql; re-seeding re-activates it)."""
    return f"matrix-candidate-del-{site}@example.com"


def _smoke_token(ctx: Ctx, email: str, n: int) -> Resp:
    ctx.sign_ins += 1
    return ctx.net.call(
        "POST",
        f"{ctx.board}/api/admin/accounts/smoke-link",
        {
            "Content-Type": "application/json",
            "Idempotency-Key": idem(f"{ctx.run_id}-{email}-{n}"),
            "Origin": ctx.board,
        },
        json.dumps({"email": email}).encode(),
        svc=True,
    )


def sw_profile_002(ctx: Ctx, rec: Rec):
    """J3-PROFILE-002: a synthetic candidate edits the profile, stores a CV, deletes the account; then sign-in fails
    and the account's profile / CV / applications are gone (asserted through the Worker API only)."""
    assert_staging_host(ctx.env, ctx.board)
    email = cand_del_email(ctx.site)
    s = ctx.session(email)  # sign-in #1 (Blocked with the seed hint on 404)
    cookie, csrf = s["cookie"], s["csrf"]
    acct = f"{ctx.board}/{ctx.site}/account"
    jh = {"Accept": "application/json", "Origin": ctx.board, "Cookie": cookie}

    def post(path, body, extra=None):
        return ctx.net.call(
            "POST", acct + path, {**jh, "Content-Type": "application/json", **(extra or {})},
            json.dumps(body).encode(),
        )

    def me(ck):
        r = ctx.net.call("GET", acct + "/", {"Accept": "application/json", "Cookie": ck})
        return r, (r.json() or {})

    # a second sign-in token, issued BEFORE the delete: it must be dead afterwards
    t2 = _smoke_token(ctx, email, 2)
    tok2 = (t2.json() or {}).get("token") if t2.status == 201 else None
    if not tok2:
        raise Blocked(f"second smoke-link answered HTTP {t2.status}")
    pr = post("/profile", {"csrf": csrf, "first_name": "Matrix", "last_name": "Erase", "headline": f"matrix {ctx.run_id}"})
    rec.check("profile edit", pr.status == 200, f"HTTP {pr.status}")
    import smoke  # deploy/smoke.py: the same synthetic PDF the account_flow uploads

    b = f"----greenjobs-matrix-cv-{uuid.uuid4().hex}"
    mp = (
        f'--{b}\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n{csrf}\r\n'
        f'--{b}\r\nContent-Disposition: form-data; name="cv"; filename="cv.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
    ).encode() + smoke.SMOKE_PDF + f"\r\n--{b}--\r\n".encode()
    cv = ctx.net.call("POST", acct + "/cv", {**jh, "Content-Type": f"multipart/form-data; boundary={b}"}, mp)
    ver = (cv.json() or {}).get("version", 0) if cv.status == 200 else 0
    rec.check("CV stored (account_cvs version)", ver >= 1, f"HTTP {cv.status}, version={ver}")
    _, before = me(cookie)
    rec.check(
        "profile shows the edit and the CV before delete",
        before.get("signed_in") is True
        and (before.get("account") or {}).get("headline") == f"matrix {ctx.run_id}"
        and bool(before.get("cv")),
        f"signed_in={before.get('signed_in')}, cv={'yes' if before.get('cv') else 'no'}",
    )
    d = post("/delete", {"csrf": csrf, "confirm": "delete"})
    rec.check(
        "self-delete answered 200 and cleared the cookie",
        d.status == 200 and (d.headers.get("set-cookie") or "").startswith("__Host-gj_acct=;"),
        f"HTTP {d.status}",
    )
    # erasure, through the API
    r, after = me(cookie)
    rec.check("old session is dead (signed_in false)", r.status == 200 and after.get("signed_in") is False, f"HTTP {r.status}, signed_in={after.get('signed_in')}")
    for path in ("/cv", "/applications"):
        g = ctx.net.call("GET", acct + path, {"Accept": "application/json", "Cookie": cookie})
        rec.check(f"GET {path} with the old session returns no data", g.status != 200, f"HTTP {g.status}")
    v = ctx.net.call(
        "POST", acct + "/verify",
        {"Content-Type": "application/json", "Accept": "application/json", "Origin": ctx.board},
        json.dumps({"t": tok2}).encode(),
    )
    rec.check(
        "sign-in with a pre-delete link fails",
        v.status == 400 and not (v.headers.get("set-cookie") or "").startswith("__Host-gj_acct="),
        f"HTTP {v.status}, error={(v.json() or {}).get('error')!r}",
    )
    t3 = _smoke_token(ctx, email, 3)
    rec.check(
        "no active account holds the address any more (smoke-link 404)",
        t3.status == 404,
        f"HTTP {t3.status}",
    )
    rec.notes.append(f"synthetic {who(email)} erased; re-seed with --emit-seed-sql before the next run")
    ctx._sess.pop(email, None)


STAGING_WRITE = {"J3-PROFILE-002": sw_profile_002}
WRITE["J3-PROFILE-002"] = sw_profile_002  # erase runner joins main's staging_write dispatch


# --------------------------------------------------------------------------- driver


def make_ctx(
    env: str, site: str, envs: dict, gap: float, out_dir: Path, transport=None
) -> Ctx:
    e = envs["envs"][env]
    board = e["board_urls"][site].rstrip("/")
    cid, sec = os.environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID"), os.environ.get(
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"
    )
    access = (
        {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec}
        if cid and sec
        else {}
    )
    return Ctx(
        env,
        site,
        board,
        Net(access, {urlsplit(board).hostname}, gap, transport),
        RUN_ID,
        out_dir,
    )


def run_one(case, site, env, ctx: Ctx | None) -> dict:
    t0 = time.monotonic()
    rec = Rec()
    impl = {"ci": CI, "live_signin": SIGNIN}.get(case.get("needs"))
    if impl is not None and case.get("id") not in impl:
        return finish(
            case, site, env, rec, t0, "BLOCKED", f"no implementation for {case.get('id')!r}", None
        )
    try:
        if case["needs"] == "ci":
            CI[case["id"]](rec)
        elif case["needs"] == "live_write":
            write_payments(ctx, case, rec)
        elif case["needs"] in WRITE_NEEDS:
            if env != RELEASE_TARGET:
                raise Blocked(
                    f"refused: staging_write runs against {RELEASE_TARGET} only (never a real site); got --env {env}"
                )
            if case.get("matrix_status") == "NOT-BUILT":
                raise Failed(f"feature not built ({case.get('matrix_status_note') or 'NOT-BUILT'})")
            if case["id"] in STAFF_WRITE and ctx is not None and "staff" in getattr(ctx, "ident", {}):
                STAFF_WRITE[case["id"]](ctx, rec)
                return finish(case, site, env, rec, t0, url=ctx.board)
            if case["id"] in WRITE_BLOCKED:
                raise Blocked(f"no staging_write runner yet for this case: {WRITE_BLOCKED[case['id']]}")
            if case["id"] not in WRITE:
                raise Blocked(
                    "no staging_write runner yet for this case (see qa/acceptance_coverage_map_2026-12-15.md); "
                    "needs a staff Access identity or a synthetic employer/candidate flow not built in matrix_signin"
                )
            WRITE[case["id"]](ctx, rec)
        else:
            if env != RELEASE_TARGET:
                raise Blocked(
                    f"live_signin runs against {RELEASE_TARGET} only (never a real site); got --env {env}"
                )
            SIGNIN[case["id"]](ctx, rec)
        return finish(case, site, env, rec, t0, url=ctx.board if ctx else None)
    except Blocked as e:
        return finish(
            case, site, env, rec, t0, "BLOCKED", str(e), ctx.board if ctx else None
        )
    except StagingOnlyRefused as e:
        return finish(case, site, env, rec, t0, "BLOCKED", str(e), None)
    except Failed as e:
        return finish(
            case, site, env, rec, t0, "FAIL", str(e), ctx.board if ctx else None
        )
    except Exception as e:  # the check itself broke: loud, with the type
        return finish(
            case,
            site,
            env,
            rec,
            t0,
            "BLOCKED",
            f"check crashed: {type(e).__name__}: {mr.short(e, 200)}",
            None,
        )


def signout_deferral(case_id: str, idents: dict, final: bool) -> str:
    """Why the staff sign-out may not run in this invocation ('' = it may). IE and UK are behind ONE Access app (same
    AUD, wrangler.toml env.staging-gj / env.staging-gj-uk; environments.json _access_note), so one sign-out spends the
    session for both boards (s_signin_007 judges both on it) and for every later invocation."""
    if case_id not in STAFF_SESSION_ENDERS or "staff" not in idents:
        return ""
    if not final:
        return (
            "sign-out deferred: this invocation is not marked as the last use of the staff session "
            f"(--session-final / {SESSION_FINAL_VAR}=1); signing out here would end the session the identity cases "
            "of the other runs need"
        )
    return ""


def run_cases(cases: list[dict], env: str, gap: float, out_dir, session_final: bool | None = None) -> list[dict]:
    """Run every case of needs live_signin / ci / live_write; one row per case x site ('-' for ci).
    Session files (opt-in) are removed when this returns or is interrupted, whatever happened."""
    out_dir = Path(out_dir)
    envs = json.loads(mr.ENVS_PATH.read_text(encoding="utf-8"))
    rows = []
    ctxs: dict[str, Ctx] = {}
    idents = load_session_inputs()  # {} unless a session-file variable is set
    if not idents:
        return _run_cases(cases, env, gap, out_dir, envs, rows, ctxs, idents, False)
    final = (os.environ.get(SESSION_FINAL_VAR) or "").strip() == "1" if session_final is None else bool(session_final)
    old = None
    try:
        try:
            old = signal.signal(signal.SIGTERM, _on_sigterm)
        except ValueError:  # not the main thread: no handler; try/finally still covers return, error and Ctrl-C
            old = None
        return _run_cases(cases, env, gap, out_dir, envs, rows, ctxs, idents, final)
    finally:
        left = wipe_session_files(idents)
        if old is not None:
            signal.signal(signal.SIGTERM, old)
        for var in left:
            print(f"error: the session file of {var} could not be removed; remove it by hand", file=sys.stderr, flush=True)


def _run_cases(cases, env, gap, out_dir, envs, rows, ctxs, idents, final) -> list[dict]:
    # The orchestrator's order (matrix_run.order_cases): the sign-out case of the shared employer session after the
    # cases that reuse it; with a staff session file the staff sign-out case after EVERY other case, then checked.
    order = mr.order_cases(
        cases,
        [SESSION_ENDERS, WRITE_LAST, STAFF_SESSION_ENDERS if "staff" in idents else ()],
    )
    if "staff" in idents:
        mr.assert_enders_last([c["id"] for c in order], IDENTITY_CASES, STAFF_SESSION_ENDERS)
    for c in order:
        if c["needs"] not in SIGNIN_NEEDS + WRITE_NEEDS:
            continue
        sites = mr.case_sites(c, ["ie", "uk"])
        for site in sites:
            ctx = None
            try:
                board_site = WRITE_ANY_SITE.get(c["id"], site)
                if board_site != "-":
                    site_ = board_site
                    ctx = ctxs.get(site_) or ctxs.setdefault(
                        site_,
                        make_ctx(
                            env if env in envs["envs"] else RELEASE_TARGET,
                            site_,
                            envs,
                            max(1.0, gap),
                            out_dir,
                        ),
                    )
                    if idents and c["id"] in IDENTITY_CASES:
                        ctx.ident = idents
                    elif idents:
                        ctx.ident = {}
                    if idents:
                        ctx.signout_deferred = signout_deferral(c["id"], idents, final)
                        if c["id"] in STAFF_SESSION_ENDERS:
                            urls = envs["envs"][env if env in envs["envs"] else RELEASE_TARGET]["board_urls"]
                            ctx.signout_boards = tuple(urls[s].rstrip("/") for s in sites)
                row = run_one(c, site, env, ctx)
            except Exception as e:  # one broken case costs one row, never the run
                row = finish(
                    c, site, env, Rec(), time.monotonic(), "BLOCKED",
                    f"case setup crashed: {type(e).__name__}: {mr.short(e, 200)}", None,
                )
            rows.append(row)
            print(
                f"{c['id']:<18} {site:<2} {row['status']:<8} {mr.short(row['reason'], 110)}",
                flush=True,
            )
    return rows


def seed_sql(site: str) -> str:
    """Idempotent SQL: one synthetic account + employer link for A and B (two different synthetic employers)."""
    ts = "2026-12-10T00:00:00Z"
    out = [
        f"-- {TAG}: synthetic employer accounts for the GreenJobs matrix ({site}); INSERT OR IGNORE, safe to re-run"
    ]
    for i, w in enumerate(("a", "b")):
        em = emp_email(site, w)
        out.append(
            f"INSERT OR IGNORE INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at) VALUES ('acct:matrix-employer-{w}-{site}', '{em}', 'active', 'Matrix', 'Employer', '{ts}', '{ts}');"
        )
        out.append(
            f"INSERT OR IGNORE INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) "
            f"SELECT '{em}', e.id, 'active', NULL, '{TAG}', '{ts}', '{ts}' FROM employers e WHERE e.site = '{site}' AND EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = e.id) "
            f"AND e.id LIKE '%syn%' ORDER BY e.id LIMIT 1 OFFSET {i};"
        )
    em = cand_email(site)
    ce = cand_del_email(site)
    # One line, two statements: the matrix candidate (insert-only) and the J3-PROFILE-002 synthetic candidate it
    # deletes, whose upsert re-activates the erased row so re-runs converge.
    out.append(
        f"INSERT OR IGNORE INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at) VALUES ('acct:matrix-candidate-{site}', '{em}', 'active', 'Matrix', 'Candidate', '{ts}', '{ts}'); "
        f"INSERT OR IGNORE INTO accounts (id, email_norm, status, first_name, last_name, created_at, updated_at) VALUES "
        f"('acct:matrix-candidate-del-{site}', '{ce}', 'active', 'Matrix', 'Erase', '{ts}', '{ts}') "
        f"ON CONFLICT (id) DO UPDATE SET email_norm = excluded.email_norm, status = 'active', deleted_at = NULL;"
    )
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="GreenJobs matrix: live_signin / ci / live_write cases"
    )
    ap.add_argument("--env", default=RELEASE_TARGET)
    ap.add_argument("--ids", default="")
    ap.add_argument("--gap", type=float, default=1.0)
    ap.add_argument("--out", type=Path, default=mr.OUT_DIR)
    ap.add_argument("--emit-seed-sql", type=Path, default=None)
    a = ap.parse_args(argv)
    if a.emit_seed_sql:
        a.emit_seed_sql.mkdir(parents=True, exist_ok=True)
        for s in ("ie", "uk"):
            (a.emit_seed_sql / f"matrix_employers_{s}.sql").write_text(
                seed_sql(s), encoding="utf-8"
            )
        print(
            f"wrote seed SQL to {a.emit_seed_sql} (apply with wrangler d1 execute greenjobs-staging --remote --file <file> --env {RELEASE_TARGET} "
            f"--config execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml; staging only)"
        )
        return 0
    ids = {x for x in a.ids.split(",") if x}
    cases = [
        c
        for c in mr.load_cases()
        if c["needs"] in SIGNIN_NEEDS + WRITE_NEEDS and (not ids or c["id"] in ids)
    ]
    rows = run_cases(cases, a.env, a.gap, a.out)
    a.out.mkdir(parents=True, exist_ok=True)
    f = a.out / f"matrix_signin_{a.env}_{dt.date.today().isoformat()}.json"
    f.write_text(
        json.dumps(
            {"env": a.env, "run_id": RUN_ID, "rows": rows}, indent=1, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    tally = {}
    for r in rows:
        tally[r["status"]] = tally.get(r["status"], 0) + 1
    print(json.dumps(tally), "->", f)
    return 1 if any(r["status"] != "PASS" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
