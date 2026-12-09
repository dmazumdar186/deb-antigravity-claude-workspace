"""GreenJobs go-live monitor: read-only D1 checks, heartbeat and dead-man for the 3 Dec switch.

description: Closes go-live guardrail gaps 2, 3, 5, 9, 11 and 12
  (GO_LIVE_GUARDRAILS_2026-11-26.md section 2). Runs read-only checks
  against production D1 (Cloudflare D1 HTTP query API, or a local SQLite file
  with --d1-sqlite): failed_deliveries (applications.delivery_status='failed',
  updated in the last 2 h), dry_run_after_switch (applications created as
  'dry_run' after --switch-at), mail_caps (audit_log 'delivery.failed' rows with
  reason daily_cap in the last 2 h, plus mail_suppression growth vs the previous
  run), cert_expiry (TLS notAfter on each --cert-hosts host; alert under
  --cert-min-days or on a certificate that fails verification; when the TLS is
  intercepted (cloud sessions) the expiry comes from the zone's active Cloudflare edge certificate packs for a
  proxied host, else from the CT log (crt.sh, then Cert Spotter)), no_applications (after the switch, zero
  applications with source 'apply' over the last --quiet-hours of Dublin daytime, checked 07:00-22:00 Europe/Dublin
  only), signin_links (after the switch, sign_in tokens in account_login_tokens issued vs used in the last 6 h: alert at
  >= 10 issued and < 20% used), employer_scope_gap (accounts that signed in on site S since the last run, at most
  24 h back, with no active employer scope on S but an active employer_accounts link on the other site or a company
  email domain matching an employers row on S; ids only, at most 200 rows read), cf_token_expiry (Cloudflare /user/tokens/verify expires_on under --token-min-days;
  D1 HTTP mode only), and a heartbeat ("monitor alive" once every --heartbeat-hours). Each
  check returns ok / alert / unknown / note with a counts-only message, never
  row contents. A check that cannot run twice in a row raises "monitor blind".
  Names in --known-failures downgrade that check's own alert to a note. Only
  SELECT statements are ever sent (asserted). Alerts go out through
  telegram_alert.py only with --send; otherwise the line is printed.
inputs: [--d1-id ID | --d1-sqlite PATH] [--state-dir DIR] [--known-failures FILE]
  [--switch-at ISO] [--heartbeat-hours N] [--window-hours N] [--suppression-jump N]
  [--cert-hosts H,H:PORT,...] [--cert-min-days N] [--quiet-hours N] [--token-min-days N] [--state-r2 BUCKET/KEY]
  [--now ISO] [--timeout S] [--send];
  env GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID, first usable of GREENJOBS_CF_TOKEN / CLOUDFLARE_API_TOKEN /
  GREENJOBS_CF_TOKEN_B (common.cf_token; placeholders skipped) (D1 HTTP mode, R2 state)
outputs: one JSON summary on stdout (counts only); state in <state-dir>/go_live_monitor_state.json, or with
  --state-r2 in that R2 object (Cloudflare R2 object API GET/PUT); exit 0 no alert, 1 any alert (or an
  alert/heartbeat send failed, or the state could not be loaded/saved), 2 usage error
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402  (cf_token: placeholder-safe Cloudflare token resolution)
ROOT = HERE.parents[3]
TELEGRAM = HERE / "telegram_alert.py"

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # cloud has env vars only; .env is optional
    pass

DEFAULT_D1_ID = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
DEFAULT_STATE = ROOT / ".tmp" / "greenjobs_guard"
DEFAULT_KNOWN = HERE / "monitor_known_failures.json"
DEFAULT_SWITCH = "2026-12-03T09:00:00Z"
STATE_NAME = "go_live_monitor_state.json"
API = "https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{db}/query"
OK, ALERT, UNKNOWN, NOTE = "ok", "alert", "unknown", "note"
CHECKS = (
    "failed_deliveries",
    "dry_run_after_switch",
    "mail_caps",
    "cert_expiry",
    "no_applications",
    "signin_links",
    "cf_token_expiry",
    "employer_scope_gap",
)
DB_CHECKS = (
    "failed_deliveries", "dry_run_after_switch", "mail_caps", "no_applications", "signin_links", "employer_scope_gap",
)
TOKEN_VERIFY_URL = "https://api.cloudflare.com/client/v4/user/tokens/verify"
DUBLIN = "Europe/Dublin"
ACTIVE_FROM, ACTIVE_TO = 7, 22  # local hours [07:00, 22:00) in which "no applications" is checked
SIGNIN_WINDOW_H = 6.0
SIGNIN_MIN_ISSUED = 10
SIGNIN_MIN_USED_SHARE = 0.20
# mail.greenjobs.ie was dropped 4 Dec: DNS-only A record to the old cPanel host (185.43.232.13), whose last logged
# certificate expired 2024-01-01, so no source could ever grade it and the check read "monitor blind" every run.
DEFAULT_CERT_HOSTS = "greenjobs.ie,www.greenjobs.ie,greenjobs.co.uk,www.greenjobs.co.uk"
CERT_TIMEOUT = 10.0
# Issuers a real GreenJobs certificate can come from (Cloudflare Universal SSL issues via these too). Anything else
# means the TLS is intercepted and the certificate dates are the proxy's, not the site's.
PUBLIC_CA_ORGS = frozenset(
    {
        "Let's Encrypt",
        "Google Trust Services",
        "Google Trust Services LLC",
        "Cloudflare, Inc.",
        "Sectigo Limited",
        "DigiCert Inc",
        "SSL Corporation",
        "GoDaddy.com, Inc.",
    }
)
ID_RE = re.compile(r"[0-9A-Za-z-]{1,64}")
BLIND_AFTER = 2  # consecutive unknown runs of one check -> "monitor blind"

Query = Callable[[str, list[Any]], list[dict[str, Any]]]


class CheckError(Exception):
    """The check could not run (transport, auth, timeout, SQL error)."""


class TLSIntercepted(CheckError):
    """The TLS answer was re-signed by a proxy: its certificate dates are not the site's."""


class StateError(Exception):
    """The monitor state could not be loaded or saved."""


class MissingTable(CheckError):
    """The table the check reads does not exist in this database."""


def iso(dt: datetime) -> str:
    return (
        dt.astimezone(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def parse_iso(s: str) -> datetime:
    d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def assert_select(sql: str) -> str:
    """The write guard: one statement, and it must be a SELECT."""
    s = sql.strip().rstrip(";").strip()
    if not s.upper().startswith("SELECT") or ";" in s:
        raise ValueError("go_live_monitor sends SELECT statements only")
    return s


def _missing_table(msg: str) -> bool:
    return "no such table" in msg.lower()


def sqlite_query(path: Path) -> Query:
    def q(sql: str, params: list[Any]) -> list[dict[str, Any]]:
        s = assert_select(sql)
        if not path.is_file():
            raise CheckError("sqlite file not found")
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            raise CheckError(f"sqlite open failed: {type(exc).__name__}") from exc
        try:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute(s, params).fetchall()]
        except sqlite3.Error as exc:
            if _missing_table(str(exc)):
                raise MissingTable(str(exc)) from exc
            raise CheckError(f"sqlite error: {type(exc).__name__}") from exc
        finally:
            con.close()

    return q


def d1_query(account: str, db: str, token: str, timeout: float) -> Query:
    if not ID_RE.fullmatch(account) or not ID_RE.fullmatch(db):
        raise ValueError("account and database ids must be hex/uuid")
    url = API.format(account=account, db=db)
    assert url.startswith("https://api.cloudflare.com/")  # nosec B101: scheme guard

    def q(sql: str, params: list[Any]) -> list[dict[str, Any]]:
        s = assert_select(sql)
        body = json.dumps({"sql": s, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(  # nosemgrep: dynamic-urllib-use-detected
                req, timeout=timeout
            ) as r:  # nosec B310: fixed https host, ids validated in d1_query
                payload = json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                errs = (
                    json.loads(exc.read().decode("utf-8", errors="replace")).get(
                        "errors"
                    )
                    or []
                )
                detail = " ".join(str(e.get("message", "")) for e in errs)
            except (ValueError, AttributeError):
                detail = ""
            if _missing_table(detail):
                raise MissingTable(detail) from exc
            raise CheckError(f"HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise CheckError(f"D1 request failed: {type(exc).__name__}") from exc
        if not payload.get("success"):
            msg = " ".join(
                str(e.get("message", "")) for e in payload.get("errors") or []
            )
            if _missing_table(msg):
                raise MissingTable(msg)
            raise CheckError("D1 query not successful")
        res = payload.get("result") or []
        if not res or not isinstance(res[0].get("results"), list):
            raise CheckError("D1 answer had no results")
        return res[0]["results"]

    return q


def _count(q: Query, sql: str, params: list[Any]) -> int:
    rows = q(sql, params)
    if not rows or "n" not in rows[0]:
        raise CheckError("count query returned no row")
    return int(rows[0]["n"] or 0)


def check_failed_deliveries(q: Query, now: datetime, window_h: float) -> dict[str, Any]:
    # updated_at, not created_at: the Worker bumps updated_at when a deferred/retried delivery ends in 'failed'.
    n = _count(
        q,
        "SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'failed' "
        "AND julianday(updated_at) >= julianday(?)",
        [iso(now - timedelta(hours=window_h))],
    )
    return {
        "status": ALERT if n > 0 else OK,
        "count": n,
        "message": f"{n} failed application deliveries in the last {window_h:g} h",
    }


def check_dry_run_after_switch(
    q: Query, now: datetime, switch_at: datetime
) -> dict[str, Any]:
    if now < switch_at:
        return {
            "status": OK,
            "count": 0,
            "message": f"before the live switch ({iso(switch_at)}): not checked",
        }
    n = _count(
        q,
        "SELECT COUNT(*) AS n FROM applications WHERE delivery_status = 'dry_run' "
        "AND julianday(created_at) >= julianday(?)",
        [iso(switch_at)],
    )
    return {
        "status": ALERT if n > 0 else OK,
        "count": n,
        "message": f"{n} applications stored as dry_run since the live switch",
    }


def check_mail_caps(
    q: Query, now: datetime, window_h: float, prev_supp: int | None, jump: int
) -> dict[str, Any]:
    caps = _count(
        q,
        "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'delivery.failed' "
        "AND json_extract(detail_json, '$.reason') = 'daily_cap' AND julianday(at) >= julianday(?)",
        [iso(now - timedelta(hours=window_h))],
    )
    supp = _count(q, "SELECT COUNT(*) AS n FROM mail_suppression", [])
    growth = None if prev_supp is None else supp - prev_supp
    bad = caps > 0 or (growth is not None and growth >= jump)
    g = "first run, baseline taken" if growth is None else f"{growth:+d} since last run"
    return {
        "status": ALERT if bad else OK,
        "count": caps,
        "suppression_total": supp,
        "suppression_growth": growth,
        "message": f"{caps} daily_cap delivery failures in the last {window_h:g} h; "
        f"mail_suppression {supp} rows ({g}; alert at +{jump})",
    }


def _dublin() -> ZoneInfo:
    try:
        return ZoneInfo(DUBLIN)
    except ZoneInfoNotFoundError as exc:  # Windows without the tzdata package
        raise CheckError("time zone Europe/Dublin not available (install tzdata)") from exc


def _active(dt: datetime, tz: ZoneInfo) -> bool:
    return ACTIVE_FROM <= dt.astimezone(tz).hour < ACTIVE_TO


def active_window_start(now: datetime, active_h: float, tz: ZoneInfo, step_min: int = 5) -> datetime:
    """The start of the span ending at `now` that holds `active_h` hours of Dublin daytime (07:00-22:00): night
    hours do not count, so at 07:30 the window reaches back into the previous evening instead of grading the night."""
    need = timedelta(hours=active_h)
    step = timedelta(minutes=step_min)
    t, got = now, timedelta(0)
    limit = now - timedelta(hours=active_h * 3 + 48)
    while got < need and t > limit:
        t -= step
        if _active(t, tz):
            got += step
    return t


def check_no_applications(
    q: Query, now: datetime, switch_at: datetime, quiet_h: float
) -> dict[str, Any]:
    if now < switch_at:
        return {"status": OK, "count": 0, "message": f"before the live switch ({iso(switch_at)}): not checked"}
    tz = _dublin()
    if not _active(now, tz):
        return {"status": OK, "count": 0, "message": "quiet hours (22:00-07:00 Europe/Dublin): not checked"}
    start = active_window_start(now, quiet_h, tz)
    if start < switch_at:
        return {
            "status": OK,
            "count": 0,
            "message": f"fewer than {quiet_h:g} daytime h since the live switch: not checked",
        }
    n = _count(
        q,
        "SELECT COUNT(*) AS n FROM applications WHERE source = 'apply' "
        "AND julianday(created_at) >= julianday(?) AND julianday(created_at) <= julianday(?)",
        [iso(start), iso(now)],
    )
    return {
        "status": ALERT if n == 0 else OK,
        "count": n,
        "message": f"{n} applications made on the new site in the last {quiet_h:g} daytime h",
    }


def check_signin_links(q: Query, now: datetime, switch_at: datetime) -> dict[str, Any]:
    if now < switch_at:
        return {"status": OK, "count": 0, "message": f"before the live switch ({iso(switch_at)}): not checked"}
    start = max(switch_at, now - timedelta(hours=SIGNIN_WINDOW_H))
    rows = q(
        "SELECT COUNT(*) AS issued, COALESCE(SUM(used_at IS NOT NULL), 0) AS used FROM account_login_tokens "
        "WHERE purpose = 'sign_in' AND julianday(created_at) >= julianday(?) AND julianday(created_at) <= julianday(?)",
        [iso(start), iso(now)],
    )
    if not rows or "issued" not in rows[0] or "used" not in rows[0]:
        raise CheckError("count query returned no row")
    issued, used = int(rows[0]["issued"] or 0), int(rows[0]["used"] or 0)
    bad = issued >= SIGNIN_MIN_ISSUED and used < SIGNIN_MIN_USED_SHARE * issued
    return {
        "status": ALERT if bad else OK,
        "count": issued,
        "issued": issued,
        "used": used,
        "message": f"{issued} sign-in links issued, {used} used in the last {SIGNIN_WINDOW_H:g} h"
        f" (alert at >= {SIGNIN_MIN_ISSUED} issued and < {SIGNIN_MIN_USED_SHARE:.0%} used)",
    }


# employer_scope_gap (9 Dec 2026: an employer's login was linked only to their greenjobs.ie employers row, they signed
# in on greenjobs.co.uk, and the Worker's EMPLOYER_SCOPE (platform_worker/src/sql_0003.js) silently gave them the
# candidate page). Public webmail and GreenJobs' own domains never count as a company-domain match (staff accounts
# sign in on both sites; the schema has no test/staff employer flag, so staff linked on one site can still fire the
# other-site rule).
SCOPE_LOOKBACK_H = 24.0  # first run, and the furthest back a window reaches after a gap
SCOPE_MAX_ROWS = 200
SCOPE_LIST_MAX = 10  # account ids named in one alert line
WEBMAIL_DOMAINS = (
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "outlook.ie",
    "hotmail.com",
    "hotmail.co.uk",
    "icloud.com",
    "me.com",
    "mac.com",
    "aol.com",
    "msn.com",
    "eircom.net",
    "proton.me",
    "protonmail.com",
    "gmx.com",
    "mail.com",
    "greenjobs.ie",
    "greenjobs.co.uk",
)
WEBMAIL_PREFIXES = ("yahoo.", "ymail.", "live.", "hotmail.", "outlook.", "btinternet.")


def employer_scope_sql() -> tuple[str, int]:
    """The SELECT (D1/SQLite compatible) and the number of its first parameter after ?1 start, ?2 now, ?3 limit.
    EMPLOYER_SCOPE semantics exactly: ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > now_iso)
    AND e.site = the sign-in site (a plain text comparison, as the Worker binds nowIso).
    """
    n = 4
    names = ", ".join(f"?{n + i}" for i in range(len(WEBMAIL_DOMAINS)))
    p = n + len(WEBMAIL_DOMAINS)
    prefixes = " AND ".join(
        f"c.dom NOT LIKE ?{p + i}" for i in range(len(WEBMAIL_PREFIXES))
    )
    sql = (
        "SELECT account_id, site, other_site, same_domain FROM ("
        " SELECT c.account_id AS account_id, c.site AS site,"
        " (SELECT group_concat(ea.employer_id) FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id"
        " WHERE ea.email_norm = c.email_norm AND ea.status = 'active'"
        " AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site <> c.site) AS other_site,"
        " (SELECT group_concat(e.id) FROM employers e WHERE e.site = c.site AND e.contact_email IS NOT NULL"
        " AND lower(trim(substr(e.contact_email, instr(e.contact_email, '@') + 1))) = c.dom"
        f" AND c.dom NOT IN ({names}) AND {prefixes}) AS same_domain"
        " FROM (SELECT s.account_id AS account_id, s.site AS site, a.email_norm AS email_norm,"
        " substr(a.email_norm, instr(a.email_norm, '@') + 1) AS dom"
        " FROM (SELECT account_id, site FROM account_sessions"
        " WHERE julianday(created_at) >= julianday(?1) AND julianday(created_at) <= julianday(?2)"
        " UNION SELECT account_id, site FROM account_login_tokens"
        " WHERE purpose = 'sign_in' AND used_at IS NOT NULL AND account_id IS NOT NULL"
        " AND julianday(used_at) >= julianday(?1) AND julianday(used_at) <= julianday(?2)) s"
        " JOIN accounts a ON a.id = s.account_id"
        " WHERE a.email_norm IS NOT NULL AND a.status = 'active'"
        " AND NOT EXISTS (SELECT 1 FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id"
        " WHERE ea.email_norm = a.email_norm AND ea.status = 'active'"
        " AND (ea.expires_at IS NULL OR ea.expires_at > ?2) AND e.site = s.site)) c)"
        " WHERE other_site IS NOT NULL OR same_domain IS NOT NULL"
        " ORDER BY account_id, site LIMIT ?3"
    )
    return sql, n


def employer_scope_rows(
    q: Query, start: datetime, now: datetime, limit: int
) -> list[dict[str, Any]]:
    """Accounts that signed in on site S in [start, now] with no active employer scope on S, but an active
    employer_accounts link on the other site or a company-domain match to an employers row on S. Ids only.
    """
    sql, _ = employer_scope_sql()
    params: list[Any] = [
        iso(start),
        iso(now),
        int(limit),
        *WEBMAIL_DOMAINS,
        *(p + "%" for p in WEBMAIL_PREFIXES),
    ]
    return q(sql, params)


def check_employer_scope_gap(
    q: Query, now: datetime, since: datetime | None
) -> dict[str, Any]:
    floor = now - timedelta(hours=SCOPE_LOOKBACK_H)
    start = floor if since is None or since < floor or since > now else since
    rows = employer_scope_rows(q, start, now, SCOPE_MAX_ROWS + 1)
    if any(
        not isinstance(r, dict)
        or not r.get("account_id")
        or r.get("site") not in ("ie", "uk")
        for r in rows
    ):
        raise CheckError("employer scope query returned rows without account_id/site")
    capped = len(rows) > SCOPE_MAX_ROWS
    rows = rows[:SCOPE_MAX_ROWS]
    other = sum(1 for r in rows if r.get("other_site"))
    dom = sum(1 for r in rows if r.get("same_domain"))
    span = f"since {iso(start)}"
    if not rows:
        return {
            "status": OK,
            "count": 0,
            "message": f"0 sign-ins without employer scope on a likely employer ({span})",
        }

    def ids(v: Any) -> str:
        return "+".join(sorted({x for x in str(v or "").split(",") if x})) or "-"

    named = [
        f"{r['account_id']}@{r['site']} (other-site {ids(r.get('other_site'))}; same-domain {ids(r.get('same_domain'))})"
        for r in rows[:SCOPE_LIST_MAX]
    ]
    more = f" +{len(rows) - SCOPE_LIST_MAX} more" if len(rows) > SCOPE_LIST_MAX else ""
    cap = f" (capped at {SCOPE_MAX_ROWS} rows read)" if capped else ""
    return {
        "status": ALERT,
        "count": len(rows),
        "message": f"{len(rows)} sign-ins got the candidate page but look like an employer{cap} ({span}): "
        f"{other} linked only on the other site, {dom} company-domain match: {', '.join(named)}{more}",
    }


def cf_token_expires_on(token: str, timeout: float) -> datetime | None:
    """expires_on of the API token itself (None: the token has no expiry). CheckError on any failure."""
    assert TOKEN_VERIFY_URL.startswith("https://api.cloudflare.com/")  # nosec B101: scheme guard
    req = urllib.request.Request(TOKEN_VERIFY_URL, method="GET", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
            payload = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise CheckError(f"token verify HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CheckError(f"token verify failed: {type(exc).__name__}") from exc
    res = payload.get("result") if isinstance(payload, dict) else None
    if not payload.get("success") or not isinstance(res, dict):
        raise CheckError("token verify not successful")
    if res.get("status") not in (None, "active"):
        raise CheckError(f"token status {str(res.get('status'))[:20]!r}")
    exp = res.get("expires_on")
    if exp in (None, ""):
        return None
    try:
        return parse_iso(str(exp))
    except ValueError as exc:
        raise CheckError("token expires_on is not an ISO date") from exc


def check_cf_token_expiry(expires_on: datetime | None, now: datetime, min_days: float) -> dict[str, Any]:
    if expires_on is None:
        return {"status": OK, "count": 0, "message": "Cloudflare API token has no expiry date"}
    left = (expires_on - now).total_seconds() / 86400
    return {
        "status": ALERT if left < min_days else OK,
        "count": 1 if left < min_days else 0,
        "days_left": int(left),
        "message": f"Cloudflare API token expires {iso(expires_on)}, {int(left)} d left (alert under {min_days:g} d)",
    }


def parse_hosts(spec: str) -> list[tuple[str, int]]:
    out = []
    for item in (x.strip() for x in spec.split(",")):
        if not item:
            continue
        host, _, port = item.partition(":")
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host) or (port and not port.isdigit()):
            raise ValueError(f"bad --cert-hosts entry: {item!r}")
        out.append((host.lower(), int(port or 443)))
    return out


def cert_not_after(host: str, port: int, timeout: float = CERT_TIMEOUT) -> datetime:
    """notAfter of the verified certificate the host serves. ssl.SSLCertVerificationError if it does not verify."""
    ctx = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=timeout) as raw,
        ctx.wrap_socket(raw, server_hostname=host) as tls,
    ):
        cert = tls.getpeercert() or {}
    if "notAfter" not in cert:
        raise CheckError("certificate had no notAfter")
    issuer_org = dict(x[0] for x in cert.get("issuer", ()) if x).get(
        "organizationName", ""
    )
    if issuer_org not in PUBLIC_CA_ORGS:
        # an intercepting proxy (e.g. this cloud sandbox) re-signs every site: its dates say nothing about the real
        # certificate, so the check cannot see the host (28 Nov: every host read "Anthropic", 30 d)
        raise TLSIntercepted(
            f"TLS intercepted (issuer {issuer_org[:30]!r} is not a public CA)"
        )
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc)


CT_URL = "https://crt.sh/?q={host}&output=json&exclude=expired"
CT_TIMEOUT = 30.0


def ct_not_after(host: str, timeout: float = CT_TIMEOUT) -> datetime:
    """Latest not_after in the crt.sh CT log for a certificate naming host exactly or as *.<parent>."""
    url = CT_URL.format(host=urllib.parse.quote(host, safe=""))
    assert url.startswith("https://crt.sh/")  # nosec B101: scheme guard
    req = urllib.request.Request(url, headers={"User-Agent": "greenjobs-ops/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
            rows = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise CheckError(f"crt.sh HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CheckError(f"crt.sh failed: {type(exc).__name__}") from exc
    if not isinstance(rows, list):
        raise CheckError("crt.sh answer was not a list")
    names = {host}
    if "." in host:
        names.add("*." + host.split(".", 1)[1])
    best: datetime | None = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        listed = {n.strip().lower() for n in str(row.get("name_value", "")).split("\n")}
        if not listed & names:
            continue
        try:
            na = datetime.fromisoformat(str(row.get("not_after", ""))).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if best is None or na > best:
            best = na
    if best is None:
        raise CheckError("no matching certificate in the CT log")
    return best


CF_API = "https://api.cloudflare.com/client/v4"


def _cf_get(path: str, token: str, timeout: float) -> dict[str, Any]:
    url = CF_API + path
    assert url.startswith("https://api.cloudflare.com/")  # nosec B101: scheme guard
    req = urllib.request.Request(url, method="GET", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
            payload = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise CheckError(f"Cloudflare API HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CheckError(f"Cloudflare API failed: {type(exc).__name__}") from exc
    if not isinstance(payload, dict) or not payload.get("success"):
        raise CheckError("Cloudflare API answer not successful")
    return payload


def _cf_all(path: str, token: str, timeout: float) -> list[dict[str, Any]]:
    """Every row of a paginated Cloudflare list endpoint (path already carries its query string)."""
    out: list[dict[str, Any]] = []
    page = 1
    while page <= 20:
        p = _cf_get(f"{path}&page={page}&per_page=50", token, timeout)
        res = p.get("result")
        if not isinstance(res, list):
            raise CheckError("Cloudflare API result was not a list")
        out.extend(x for x in res if isinstance(x, dict))
        info = p.get("result_info") or {}
        if page >= int(info.get("total_pages") or 1):
            break
        page += 1
    return out


def _covers(names: Any, host: str) -> bool:
    listed = {str(n).strip().lower() for n in (names or [])}
    return host in listed or ("." in host and "*." + host.split(".", 1)[1] in listed)


def cf_edge_not_after(host: str, token: str, timeout: float = CT_TIMEOUT) -> datetime:
    """Earliest expires_on among the active Cloudflare edge certificates covering a proxied host (the certificate the
    edge serves). CheckError when the host is not on a zone this token sees, is not proxied, or no pack covers it."""
    labels = host.split(".")
    zone = None
    for i in range(len(labels) - 1):
        cand = ".".join(labels[i:])
        rows = _cf_all(f"/zones?name={urllib.parse.quote(cand, safe='')}", token, timeout)
        if rows:
            zone = str(rows[0].get("id", ""))
            break
    if not zone or not ID_RE.fullmatch(zone):
        raise CheckError("no Cloudflare zone for the host")
    recs = _cf_all(f"/zones/{zone}/dns_records?name={urllib.parse.quote(host, safe='')}", token, timeout)
    if not any(r.get("proxied") is True for r in recs):
        raise CheckError("host is not proxied by Cloudflare")
    best: datetime | None = None
    for pack in _cf_all(f"/zones/{zone}/ssl/certificate_packs?status=all", token, timeout):
        if pack.get("status") != "active":
            continue
        for cert in pack.get("certificates") or []:
            if not isinstance(cert, dict) or cert.get("status") != "active" or not _covers(cert.get("hosts"), host):
                continue
            try:
                na = parse_iso(str(cert.get("expires_on", "")))
            except ValueError:
                continue
            if best is None or na < best:
                best = na
    if best is None:
        raise CheckError("no active Cloudflare edge certificate covers the host")
    return best


CERTSPOTTER_URL = "https://api.certspotter.com/v1/issuances?domain={host}&expand=dns_names"


def certspotter_not_after(host: str, timeout: float = CT_TIMEOUT) -> datetime:
    """Latest not_after in Cert Spotter's CT index for a certificate naming host exactly or as *.<parent>."""
    url = CERTSPOTTER_URL.format(host=urllib.parse.quote(host, safe=""))
    assert url.startswith("https://api.certspotter.com/")  # nosec B101: scheme guard
    req = urllib.request.Request(url, headers={"User-Agent": "greenjobs-ops/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
            rows = json.loads(r.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise CheckError(f"certspotter HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise CheckError(f"certspotter failed: {type(exc).__name__}") from exc
    if not isinstance(rows, list):
        raise CheckError("certspotter answer was not a list")
    best: datetime | None = None
    for row in rows:
        if not isinstance(row, dict) or not _covers(row.get("dns_names"), host):
            continue
        try:
            na = parse_iso(str(row.get("not_after", "")))
        except ValueError:
            continue
        if best is None or na > best:
            best = na
    if best is None:
        raise CheckError("certspotter: no matching certificate")
    return best


def intercepted_not_after(
    host: str, cf_lookup: Callable[[str], datetime] | None
) -> tuple[datetime, str]:
    """Expiry when direct TLS is intercepted: Cloudflare edge packs first (exact), then the CT log (crt.sh is often
    429/502 from the cloud, Cert Spotter second). Returns (not_after, source label); CheckError naming every miss."""
    errors: list[str] = []
    sources: list[tuple[str, Callable[[str], datetime]]] = []
    if cf_lookup:
        sources.append(("Cloudflare edge", cf_lookup))
    sources += [("CT log", ct_not_after), ("CT log", certspotter_not_after)]
    for label, fn in sources:
        try:
            return fn(host), label
        except CheckError as exc:
            errors.append(f"{label}: {exc}")
    raise CheckError("; ".join(errors))


def check_cert_expiry(
    hosts: list[tuple[str, int]],
    now: datetime,
    min_days: float,
    cf_lookup: Callable[[str], datetime] | None = None,
) -> dict[str, Any]:
    low: list[str] = []
    invalid: list[str] = []
    unreachable: list[str] = []
    days_left: list[float] = []
    ct_graded: list[str] = []
    cf_graded: list[str] = []
    for host, port in hosts:
        label = host if port == 443 else f"{host}:{port}"
        try:
            try:
                left = (cert_not_after(host, port) - now).total_seconds() / 86400
            except TLSIntercepted as tls_exc:
                try:
                    na, source = intercepted_not_after(host, cf_lookup)
                except CheckError as fb_exc:
                    raise CheckError(f"{tls_exc}; {fb_exc}") from fb_exc
                left = (na - now).total_seconds() / 86400
                label += f" ({source})"
                (cf_graded if source == "Cloudflare edge" else ct_graded).append(label)
        except ssl.SSLCertVerificationError:
            invalid.append(label)  # expired or wrong certificate: verification itself failed
            continue
        except (OSError, ssl.SSLError, CheckError, ValueError) as exc:
            unreachable.append(
                f"{label} ({exc if isinstance(exc, CheckError) else type(exc).__name__})"
            )
            continue
        days_left.append(left)
        if left < min_days:
            low.append(f"{label} {int(left)} d")
    parts = [f"{len(hosts)} hosts", f"min {int(min(days_left))} d left" if days_left else "no certificate read"]
    if ct_graded:
        parts.append(f"graded from CT log: {', '.join(x.removesuffix(' (CT log)') for x in ct_graded)}")
    if cf_graded:
        parts.append(
            f"graded from Cloudflare edge certificates: {', '.join(x.removesuffix(' (Cloudflare edge)') for x in cf_graded)}"
        )
    if low:
        parts.append(f"under {min_days:g} d: {', '.join(low)}")
    if invalid:
        parts.append(f"failed verification: {', '.join(invalid)}")
    if unreachable:
        parts.append(f"unreachable: {', '.join(unreachable)}")
    status = ALERT if low or invalid else UNKNOWN if unreachable else OK
    return {"status": status, "count": len(low) + len(invalid), "message": "; ".join(parts)}


def load_known(path: Path, now: datetime | None = None) -> set[str]:
    """A JSON list of check names, or of {"check", "until" (ISO UTC), "why"} objects: a dated entry stops
    downgrading at `until`, so a known, documented risk cannot silence its check forever.
    """
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("known-failures file must be a JSON list")
    now = now or datetime.now(timezone.utc)
    names: set[str] = set()
    for x in data:
        if isinstance(x, str):
            names.add(x)
        elif (
            isinstance(x, dict)
            and isinstance(x.get("check"), str)
            and isinstance(x.get("until"), str)
        ):
            until = datetime.fromisoformat(x["until"].replace("Z", "+00:00"))
            if now < until:
                names.add(x["check"])
        else:
            raise ValueError(
                "known-failures entries must be a check name or {check, until, why}"
            )
    unknown = names - set(CHECKS)
    if unknown:
        raise ValueError(f"unknown check names in known-failures: {sorted(unknown)}")
    return names


R2_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/r2/buckets/{bucket}/objects/{key}"
BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")


class LocalStore:
    kind = "local"

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, Any]:
        return load_state(self.path)

    def save(self, state: dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            raise StateError(f"local state save failed: {type(exc).__name__}") from exc


def parse_r2(spec: str) -> tuple[str, str]:
    bucket, _, key = spec.strip().partition("/")
    if not BUCKET_RE.fullmatch(bucket) or not key or ".." in key.split("/") or key.startswith("/"):
        raise ValueError(f"bad --state-r2 (want BUCKET/KEY): {spec!r}")
    return bucket, key


class R2Store:
    """State as one R2 object via the Cloudflare R2 object API, so a fresh session keeps the dead-man memory."""

    kind = "r2"

    def __init__(self, account: str, bucket: str, key: str, token: str, timeout: float):
        if not ID_RE.fullmatch(account):
            raise ValueError("account id must be hex/uuid")
        self.url = R2_URL.format(account=account, bucket=bucket, key=urllib.parse.quote(key, safe="/"))
        assert self.url.startswith("https://api.cloudflare.com/")  # nosec B101: scheme guard
        self.token, self.timeout = token, timeout

    def _req(self, method: str, body: bytes | None = None) -> urllib.request.Request:
        h = {"Authorization": f"Bearer {self.token}"}
        if body is not None:
            h["Content-Type"] = "application/json"
        return urllib.request.Request(self.url, data=body, method=method, headers=h)

    def load(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self._req("GET"), timeout=self.timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
                raw = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return {}
            raise StateError(f"R2 state load HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise StateError(f"R2 state load failed: {type(exc).__name__}") from exc
        try:
            s = json.loads(raw)
        except ValueError:
            print("warning: R2 state unreadable (not JSON); starting fresh", file=sys.stderr)
            return {}
        return s if isinstance(s, dict) else {}

    def save(self, state: dict[str, Any]) -> None:
        body = json.dumps(state, indent=1).encode("utf-8")
        try:
            with urllib.request.urlopen(self._req("PUT", body), timeout=self.timeout) as r:  # nosemgrep: dynamic-urllib-use-detected
                r.read()
        except urllib.error.HTTPError as exc:
            raise StateError(f"R2 state save HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise StateError(f"R2 state save failed: {type(exc).__name__}") from exc


def load_state(path: Path) -> dict[str, Any]:
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        print(
            f"warning: state file unreadable ({type(exc).__name__}); starting fresh",
            file=sys.stderr,
        )
        return {}
    return s if isinstance(s, dict) else {}


def telegram(message: str, state_dir: Path) -> bool:
    try:
        r = subprocess.run(
            [
                sys.executable,
                str(TELEGRAM),
                "--message",
                message,
                "--send",
                "--state-dir",
                str(state_dir),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"telegram_alert failed to run: {type(exc).__name__}", file=sys.stderr)
        return False
    if r.returncode != 0:
        print(
            f"telegram_alert exit {r.returncode}: {(r.stderr or '').strip()[:200]}",
            file=sys.stderr,
        )
        return False
    return True


def run(
    q: Query | None,
    setup_error: str | None,
    now: datetime,
    state_dir: Path,
    known: set[str],
    switch_at: datetime,
    heartbeat_h: float,
    window_h: float,
    jump: int,
    send: bool,
    cert_hosts: list[tuple[str, int]] | None = None,
    cert_min_days: float = 21.0,
    store: LocalStore | R2Store | None = None,
    quiet_h: float = 6.0,
    token_min_days: float = 14.0,
    token_expiry: Callable[[], datetime | None] | None = None,
    cert_cf_lookup: Callable[[str], datetime] | None = None,
) -> tuple[dict[str, Any], int]:
    store = store or LocalStore(state_dir / STATE_NAME)
    state_error: str | None = None
    try:
        state = store.load()
    except StateError as exc:
        # Unknown previous state: run the checks, but never overwrite the stored state with a blank one.
        state, state_error = {}, str(exc)
    streak: dict[str, int] = dict(state.get("unknown_streak") or {})
    prev_supp = state.get("suppression_total")
    prev_supp = prev_supp if isinstance(prev_supp, int) else None
    scope_since: datetime | None = None
    if isinstance(state.get("employer_scope_to"), str):
        try:
            scope_since = parse_iso(state["employer_scope_to"])
        except ValueError:
            scope_since = None  # unreadable mark: the check falls back to its 24 h lookback

    runners: dict[str, Callable[[], dict[str, Any]]] = {
        "failed_deliveries": lambda: check_failed_deliveries(q, now, window_h),
        "dry_run_after_switch": lambda: check_dry_run_after_switch(q, now, switch_at),
        "mail_caps": lambda: check_mail_caps(q, now, window_h, prev_supp, jump),
        "cert_expiry": lambda: check_cert_expiry(cert_hosts or [], now, cert_min_days, cert_cf_lookup),
        "no_applications": lambda: check_no_applications(q, now, switch_at, quiet_h),
        "signin_links": lambda: check_signin_links(q, now, switch_at),
        "employer_scope_gap": lambda: check_employer_scope_gap(q, now, scope_since),
        "cf_token_expiry": lambda: (
            check_cf_token_expiry(token_expiry(), now, token_min_days)
            if token_expiry
            else {"status": OK, "count": 0, "message": "not checked: --d1-sqlite mode has no D1 token"}
        ),
    }
    results: dict[str, dict[str, Any]] = {}
    for name in CHECKS:
        counts_to_blind = True
        if q is None and name in DB_CHECKS:
            r = {"status": UNKNOWN, "message": f"cannot run: {setup_error}"}
        else:
            try:
                r = runners[name]()
            except MissingTable:
                # A schema gap, not a transport failure: unknown, and not counted towards "blind".
                r = {
                    "status": UNKNOWN,
                    "message": "a table this check reads does not exist in this database",
                }
                counts_to_blind = False
            except CheckError as exc:
                r = {"status": UNKNOWN, "message": f"cannot run: {exc}"}
        if r["status"] == UNKNOWN and counts_to_blind:
            streak[name] = streak.get(name, 0) + 1
        else:
            streak[name] = 0
        if r["status"] == UNKNOWN and streak[name] >= BLIND_AFTER:
            r = {
                **r,
                "status": ALERT,
                "blind": True,
                "message": f"monitor blind: {name} ({streak[name]} runs could not check)",
            }
        elif r["status"] == ALERT and name in known:
            r = {
                **r,
                "status": NOTE,
                "message": r["message"] + " (known failure, downgraded)",
            }
        results[name] = r

    alerts = [n for n, r in results.items() if r["status"] == ALERT]
    sent_ok = True
    alert_line = None
    if alerts:
        alert_line = "GreenJobs monitor ALERT: " + "; ".join(
            (
                f"monitor blind: {n}"
                if results[n].get("blind")
                else f"{n}: {results[n]['message']}"
            )
            for n in alerts
        )

    last_hb = state.get("last_heartbeat")
    hb_due = not last_hb or now - parse_iso(last_hb) >= timedelta(hours=heartbeat_h)
    ok_n = sum(r["status"] in (OK, NOTE) for r in results.values())
    hb_line = f"GreenJobs monitor alive: {ok_n}/{len(CHECKS)} checks ok at {iso(now)}"
    heartbeat = "not_due"
    new_hb = last_hb

    if alert_line:
        if send:
            sent_ok = telegram(alert_line, state_dir)
            if sent_ok:
                new_hb, heartbeat = iso(now), "covered_by_alert"
        else:
            print(f"would send: {alert_line}", file=sys.stderr)
    elif hb_due:
        if send:
            sent_ok = telegram(hb_line, state_dir)
            heartbeat = "sent" if sent_ok else "send_failed"
            if sent_ok:
                new_hb = iso(now)
        else:
            heartbeat = "due_dry_run"
            print(f"would send: {hb_line}", file=sys.stderr)

    mc = results.get("mail_caps", {})
    # employer_scope_gap reads "since the last run": the window only moves on once its answer was seen (ok, a
    # downgraded note, or an alert delivered with --send), so a dry run or a failed send re-reports it next run.
    es = results.get("employer_scope_gap", {})
    scope_to = state.get("employer_scope_to")
    if es.get("status") in (OK, NOTE) or (es.get("status") == ALERT and not es.get("blind") and send and sent_ok):
        scope_to = iso(now)
    new_state = {
        "last_run": iso(now),
        "last_heartbeat": new_hb,
        "unknown_streak": streak,
        "suppression_total": mc.get("suppression_total", prev_supp),
        "employer_scope_to": scope_to,
    }
    state_saved = False
    if state_error is None:
        try:
            store.save(new_state)
            state_saved = True
        except StateError as exc:
            state_error = str(exc)
    if state_error:
        print(f"state error: {state_error}", file=sys.stderr)

    summary = {
        "at": iso(now),
        "checks": {
            n: {
                k: v
                for k, v in r.items()
                if k
                in (
                    "status",
                    "message",
                    "count",
                    "suppression_total",
                    "suppression_growth",
                    "issued",
                    "used",
                    "days_left",
                )
            }
            for n, r in results.items()
        },
        "alerts": len(alerts),
        "heartbeat": heartbeat,
        "send": send,
        "delivered": (
            sent_ok
            if send and (alert_line or heartbeat in ("sent", "send_failed"))
            else None
        ),
        "state": store.kind,
        "state_saved": state_saved,
    }
    if state_error:
        summary["state_error"] = state_error
    return summary, 1 if alerts or not sent_ok or state_error else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--d1-id", default=DEFAULT_D1_ID, help="production D1 database id")
    src.add_argument(
        "--d1-sqlite",
        type=Path,
        help="run the same SQL against a local SQLite file (tests)",
    )
    ap.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--known-failures", type=Path, default=DEFAULT_KNOWN)
    ap.add_argument(
        "--switch-at", default=DEFAULT_SWITCH, help="live-vars flip time (ISO)"
    )
    ap.add_argument("--heartbeat-hours", type=float, default=24.0)
    ap.add_argument("--window-hours", type=float, default=2.0)
    ap.add_argument(
        "--suppression-jump",
        type=int,
        default=5,
        help="alert when mail_suppression grows by >= N",
    )
    ap.add_argument("--cert-hosts", default=DEFAULT_CERT_HOSTS, help="comma list, host or host:port")
    ap.add_argument("--cert-min-days", type=float, default=21.0)
    ap.add_argument("--quiet-hours", type=float, default=6.0,
                    help="alert when no applications in this many Dublin daytime hours")
    ap.add_argument("--token-min-days", type=float, default=14.0,
                    help="alert when the Cloudflare API token expires within N days")
    ap.add_argument("--state-r2", help="BUCKET/KEY: keep the state in R2 instead of --state-dir")
    ap.add_argument("--now", help="ISO time to evaluate at (tests, replays)")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument(
        "--send",
        action="store_true",
        help="send alert / heartbeat via telegram_alert.py",
    )
    a = ap.parse_args(argv)

    try:
        switch_at = parse_iso(a.switch_at)
        now = parse_iso(a.now) if a.now else datetime.now(timezone.utc)
        known = load_known(a.known_failures, now)
        cert_hosts = parse_hosts(a.cert_hosts)
        r2 = parse_r2(a.state_r2) if a.state_r2 else None
    except (ValueError, OSError) as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    if (
        a.heartbeat_hours <= 0
        or a.window_hours <= 0
        or a.suppression_jump < 1
        or a.cert_min_days < 0
        or a.quiet_hours <= 0
        or a.token_min_days < 0
    ):
        print(
            "usage error: --heartbeat-hours, --window-hours, --quiet-hours must be > 0, --suppression-jump >= 1,"
            " --cert-min-days and --token-min-days >= 0",
            file=sys.stderr,
        )
        return 2

    account = os.environ.get("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "").strip()
    try:
        token = C.cf_token(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
    except C.CfTokenError:
        token = ""
    store: LocalStore | R2Store = LocalStore(a.state_dir / STATE_NAME)
    if r2:
        if not account or not token:
            print("usage error: --state-r2 needs GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID and a Cloudflare token",
                  file=sys.stderr)
            return 2
        try:
            store = R2Store(account, r2[0], r2[1], token, a.timeout)
        except ValueError as exc:
            print(f"usage error: {exc}", file=sys.stderr)
            return 2

    q: Query | None = None
    setup_error: str | None = None
    token_expiry: Callable[[], datetime | None] | None = None
    if not a.d1_sqlite:
        def token_expiry() -> datetime | None:
            if not token:
                raise CheckError("GREENJOBS_CF_TOKEN / CLOUDFLARE_API_TOKEN not set")
            return cf_token_expires_on(token, a.timeout)

    if a.d1_sqlite:
        q = sqlite_query(a.d1_sqlite)
    else:
        if not account:
            setup_error = "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID not set"
        elif not token:
            setup_error = "GREENJOBS_CF_TOKEN / CLOUDFLARE_API_TOKEN not set"
        else:
            try:
                q = d1_query(account, a.d1_id, token, a.timeout)
            except ValueError as exc:
                setup_error = str(exc)

    summary, code = run(
        q,
        setup_error,
        now,
        a.state_dir,
        known,
        switch_at,
        a.heartbeat_hours,
        a.window_hours,
        a.suppression_jump,
        a.send,
        cert_hosts,
        a.cert_min_days,
        store,
        a.quiet_hours,
        a.token_min_days,
        token_expiry,
        (lambda host: cf_edge_not_after(host, token, a.timeout)) if token else None,
    )
    print(json.dumps(summary, indent=1))
    return code


if __name__ == "__main__":
    sys.exit(main())
