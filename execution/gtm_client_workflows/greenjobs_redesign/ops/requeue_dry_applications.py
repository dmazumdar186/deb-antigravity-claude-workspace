"""Switch-day safety net: re-queue applications the production Worker recorded as 'dry_run' so the retry cron mails them.

description: While the production Worker cannot send (DRY_RUN="1", no LIVE_CONFIRM, MAIL_PROVIDER none, or the
  RESEND_API_KEY secret not yet put), src/routes/apply.js deliverApplication() records delivery_status='dry_run',
  and the retry cron (src/index.js scheduled) selects only 'pending'/'failed' rows, so a 'dry_run' row is never
  mailed. This script sets those rows back to 'pending' with the cron's exact selection: source 'apply',
  delivery_status 'dry_run', created_at >= --since and inside the cron's 48 h retry window. updated_at is set to now,
  so the cron's lease (5 min after updated_at) and compare-and-set claim send each one exactly once, with
  idempotency key = application id (no earlier attempt reached Resend: dry runs never call the transport).
  Refuses (exit 2) unless production can actually send: the checkout's [env.production.vars] has DRY_RUN "0",
  LIVE_CONFIRM "send-applications" and MAIL_PROVIDER "resend"; /api/health on both boards serves that checkout's
  commit; and `wrangler secret list` shows the MAIL_KEY_NAME secret. Rows older than the 48 h window are not
  re-queued (the cron would never pick them): listed by count and the run exits 1 (forward them by hand, §4).
  Idempotent: a second run finds 0 rows. Dry run by default (SELECT only).
inputs: --since ISO-8601 UTC (e.g. the row 7 flip time), [--until], [--execute], [--expect-sha SHA (default git
  HEAD)]; env CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID (wrangler; §2 shell block).
outputs: stdout counts per site (no names, emails or ids), including the re-queued rows whose CV was not stored
  (candidate attached one, cv_key NULL: staff ask them for it; the SELECT to list their ids is printed); exit 0 ok / nothing to do, 1 rows outside the retry
  window, 2 refused (production cannot send yet, bad input), 5 wrangler/D1 failure. Spend 0.00 (the cron sends).

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("Switch-day helpers").
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
PW = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WRANGLER = ["npx", "--no-install", f"--prefix={PW}", "wrangler"]
WCFG = ["--config", f"{PW}/wrangler.toml", "--env", "production"]
D1_NAME = "greenjobs"
RETRY_WINDOW = timedelta(
    hours=48
)  # src/index.js scheduled(): a.created_at >= now - 48 h
BOARDS = ("https://www.greenjobs.ie", "https://www.greenjobs.co.uk")
EXIT_OK, EXIT_OUTSIDE, EXIT_REFUSED, EXIT_D1 = 0, 1, 2, 5

# The cron's selection (src/index.js) restricted to what deliverApplication() left terminal.
WHERE = "source = 'apply' AND delivery_status = 'dry_run' AND created_at >= ?1 AND created_at <= ?2"

Runner = Callable[[list[str]], tuple[int, str]]
HttpGet = Callable[[str], dict]


class Refused(Exception):
    pass


class D1Error(Exception):
    pass


def iso(dt: datetime) -> str:
    """The Worker's nowIso(): 2026-12-03T09:30:00Z (no milliseconds); string order = time order."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: str) -> datetime:
    t = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise Refused(f"timestamp {s!r} needs a zone (use ...Z for UTC)")
    return t.astimezone(timezone.utc)


def sql_lit(s: str) -> str:
    if "'" in s:
        raise Refused("timestamp contains a quote")
    return f"'{s}'"


def subprocess_runner(argv: list[str]) -> tuple[int, str]:
    p = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO,
    )
    return p.returncode, p.stdout


def urllib_get(url: str) -> dict:
    req = urllib.request.Request(
        url, headers={"user-agent": "greenjobs-ops/1", "cache-control": "no-cache"}
    )
    with urllib.request.urlopen(
        req, timeout=20
    ) as r:  # noqa: S310 (fixed https board hosts)
        return json.loads(r.read().decode("utf-8"))


def production_vars(toml_path: Path) -> dict:
    return tomllib.loads(toml_path.read_text(encoding="utf-8"))["env"]["production"][
        "vars"
    ]


def gate(vars_: dict, expect_sha: str, runner: Runner, http_get: HttpGet) -> list[str]:
    """Every reason production cannot send right now (empty = it can): src/mail.js isLive()."""
    bad = []
    if vars_.get("DRY_RUN") != "0":
        bad.append(
            f"production DRY_RUN is {vars_.get('DRY_RUN')!r}, not \"0\" (commit B not checked out / not promoted)"
        )
    if vars_.get("LIVE_CONFIRM") != "send-applications":
        bad.append('production LIVE_CONFIRM is not "send-applications"')
    if vars_.get("MAIL_PROVIDER") != "resend":
        bad.append(f"production MAIL_PROVIDER is {vars_.get('MAIL_PROVIDER')!r}, not \"resend\"")
    if len(expect_sha) < 7:
        bad.append("no commit to compare /api/health with (--expect-sha)")
    for b in BOARDS:
        try:
            rel = ((http_get(f"{b}/api/health") or {}).get("version") or {}).get("release") or ""
        except Exception as e:  # noqa: BLE001 (reported as a refusal line, never swallowed)
            bad.append(f"{b}/api/health unreadable ({type(e).__name__})")
            continue
        if not (len(rel) >= 7 and (expect_sha.startswith(rel) or rel.startswith(expect_sha))):
            bad.append(f"{b}/api/health serves release {rel or 'none'}, not {expect_sha[:12]} (promote B first)")
    key = vars_.get("MAIL_KEY_NAME") or "RESEND_API_KEY"
    rc, out = runner([*WRANGLER, "secret", "list", "--format", "json", *WCFG])
    if rc != 0:
        bad.append(f"`wrangler secret list` failed (exit {rc})")
    else:
        try:
            names = {s.get("name") for s in json.loads(out[out.index("[") :])}
        except (ValueError, AttributeError):
            names = set()
        if key not in names:
            bad.append(
                f"Worker secret {key} is not set (put it: ops/resend_worker_keys.py --live --env production)"
            )
    return bad


def d1(runner: Runner, sql: str) -> list[dict]:
    rc, out = runner(
        [
            *WRANGLER,
            "d1",
            "execute",
            D1_NAME,
            "--remote",
            "--json",
            "--command",
            sql,
            *WCFG,
        ]
    )
    if rc != 0:
        raise D1Error(f"wrangler d1 execute failed (exit {rc})")
    try:
        data = json.loads(out[out.index("[") :])
        return [row for part in data for row in (part.get("results") or [])]
    except (ValueError, AttributeError, TypeError) as e:
        raise D1Error(f"unreadable wrangler JSON ({type(e).__name__})") from None


def counts(runner: Runner, lo: str, hi: str) -> dict[str, int]:
    q = (
        f"SELECT site, COUNT(*) AS n FROM applications WHERE "
        + WHERE.replace("?1", sql_lit(lo)).replace("?2", sql_lit(hi))
        + " GROUP BY site ORDER BY site"
    )
    return {r["site"]: int(r["n"]) for r in d1(runner, q)}


# A re-queued row whose candidate DID attach a CV (audit_log application.create fields carry "cv") but whose CV was
# never stored (cv_key NULL: CV_STORAGE "attach" keeps it only in the request; a one-click apply's account CV is not
# re-read by the cron either): the cron mails it with "No CV uploaded.", so staff ask the candidate for the CV.
CV_NOT_STORED = (
    "cv_key IS NULL AND EXISTS (SELECT 1 FROM audit_log l WHERE l.action = 'application.create'"
    " AND l.entity_id = applications.id AND EXISTS (SELECT 1 FROM json_each(l.detail_json, '$.fields') f"
    " WHERE f.value = 'cv'))"
)


def cv_not_stored(runner: Runner, lo: str, hi: str) -> dict[str, int]:
    q = (
        "SELECT site, COUNT(*) AS n FROM applications WHERE "
        + WHERE.replace("?1", sql_lit(lo)).replace("?2", sql_lit(hi))
        + " AND "
        + CV_NOT_STORED
        + " GROUP BY site ORDER BY site"
    )
    return {r["site"]: int(r["n"]) for r in d1(runner, q)}


def run(
    since: datetime,
    until: datetime | None,
    execute: bool,
    expect_sha: str,
    vars_: dict,
    runner: Runner = subprocess_runner,
    http_get: HttpGet = urllib_get,
    now: datetime | None = None,
    say=print,
) -> int:
    now = now or datetime.now(timezone.utc)
    until = min(until or now, now)
    if since > until:
        raise Refused("--since is after --until/now")
    window_lo = (
        now - RETRY_WINDOW + timedelta(minutes=5)
    )  # margin: the cron must still see the row after the lease
    lo, hi = iso(max(since, window_lo)), iso(until)
    outside = counts(runner, iso(since), iso(window_lo)) if since < window_lo else {}
    todo = counts(runner, lo, hi)
    say(
        f"dry_run applications created {iso(since)} .. {hi}: "
        + (", ".join(f"{s} {n}" for s, n in todo.items()) or "none")
        + (
            f"; OUTSIDE the cron's 48 h window (not re-queued, forward by hand): {sum(outside.values())}"
            if outside
            else ""
        )
    )
    bad = gate(vars_, expect_sha, runner, http_get)
    for b in bad:
        say(f"REFUSED: {b}")
    if bad:
        return EXIT_REFUSED
    total = sum(todo.values())
    nocv = cv_not_stored(runner, lo, hi) if total else {}
    nocv_sql = (
        "SELECT id, site FROM applications WHERE "
        + WHERE.replace("?1", sql_lit(lo)).replace("?2", sql_lit(hi))
        + " AND "
        + CV_NOT_STORED
    )
    upd = (
        "UPDATE applications SET delivery_status = 'pending', updated_at = "
        + sql_lit(iso(now))
        + " WHERE "
        + WHERE.replace("?1", sql_lit(lo)).replace("?2", sql_lit(hi))
    )
    cv_line = (
        f"CV not stored (the mail goes out with 'No CV uploaded.'; staff ask these candidates for their CV): "
        + (", ".join(f"{s} {n}" for s, n in nocv.items()) or "none")
        + f" (total {sum(nocv.values())})"
        + (f"; list ids in the D1 console: {nocv_sql}" if nocv else "")
    )
    if not execute:
        say(cv_line.replace("CV not stored", "would re-queue with CV not stored", 1))
        say(f"dry run: would re-queue {total}; SQL: {upd}")
        return EXIT_OUTSIDE if outside else EXIT_OK
    if total:
        d1(runner, upd)
    left = sum(counts(runner, lo, hi).values())
    say("re-queued with " + cv_line)
    say(
        f"re-queued {total - left} of {total} (left dry_run: {left}); the retry cron mails them within ~7 min"
        " (lease 5 min + 2 min settle); check: delivery_status 'sent'"
    )
    if left:
        return EXIT_D1
    return EXIT_OUTSIDE if outside else EXIT_OK


def git_head() -> str:
    p = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO,
    )
    return p.stdout.strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--since",
        required=True,
        help="ISO-8601 UTC, e.g. 2026-12-03T09:30:00Z (the row 7 flip)",
    )
    ap.add_argument("--until", help="ISO-8601 UTC (default now)")
    ap.add_argument(
        "--execute", action="store_true", help="UPDATE (default: SELECT counts only)"
    )
    ap.add_argument(
        "--expect-sha",
        help="commit the live Worker must serve (default: git HEAD = commit B)",
    )
    a = ap.parse_args(argv)
    try:
        since = parse_ts(a.since)
        until = parse_ts(a.until) if a.until else None
        vars_ = production_vars(REPO / PW / "wrangler.toml")
        return run(
            since,
            until,
            a.execute,
            a.expect_sha or git_head(),
            vars_,
            http_get=urllib_get,
        )
    except (Refused, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except D1Error as e:
        print(f"D1: {e}", file=sys.stderr)
        return EXIT_D1


if __name__ == "__main__":
    sys.exit(main())
