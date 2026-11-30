"""GreenJobs production staff console: create or check the Cloudflare Access app (idempotent).

description: Reads production STAFF_EMAILS from platform_worker/wrangler.toml [env.production.vars] and makes sure
  GreenJobs' Cloudflare account has ONE self-hosted Access app "GreenJobs staff console" covering /admin and
  /api/admin on greenjobs.ie, www.greenjobs.ie, greenjobs.co.uk and www.greenjobs.co.uk, with ONE reusable allow
  policy "GreenJobs staff" = exactly those emails (login: the account's default one-time PIN). Dry run by default:
  reads only and prints what --live would create or change. --live creates/updates (no spend: Zero Trust Free plan,
  up to 50 users). Re-runs converge: an app and policy that already match are left untouched. Prints the values the
  Worker needs: ACCESS_TEAM_DOMAIN (the org's auth_domain) and ACCESS_AUD (the app's aud tag).
  Needs Zero Trust enabled on the account (dashboard onboarding, Free plan) and a token with
  "Access: Organizations, Identity Providers, and Groups" Read and "Access: Apps and Policies" Edit.
inputs: [--live] [--wrangler PATH]; env GREENJOBS_CF_TOKEN (never printed)
outputs: stdout: one line per check/action, then ACCESS_TEAM_DOMAIN=... and ACCESS_AUD=...; exit 0 ok, 1 a change is
  needed (dry run) or failed, 2 Access not enabled / token lacks a permission (message names which)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRANGLER = HERE.parent / "platform_worker" / "wrangler.toml"
API = "https://api.cloudflare.com/client/v4/"
APP_NAME = "GreenJobs staff console"
POLICY_NAME = "GreenJobs staff"
HOSTS = ("greenjobs.ie", "www.greenjobs.ie", "greenjobs.co.uk", "www.greenjobs.co.uk")
PATHS = ("admin", "api/admin")
DESTINATIONS = [f"{h}/{p}" for h in HOSTS for p in PATHS]


class Blocked(Exception):
    """Access is not enabled, or the token lacks a permission: the operator acts in the dashboard."""


def call(token: str, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            errs = json.loads(e.read() or b"{}").get("errors") or []
        except json.JSONDecodeError:
            errs = []
        msg = (
            "; ".join(f"{x.get('code')}: {x.get('message')}" for x in errs)
            or f"HTTP {e.code}"
        )
        if e.code in (401, 403):
            raise Blocked(f"{method} {path.split('?')[0]} refused: {msg}") from e
        raise RuntimeError(f"{method} {path.split('?')[0]} failed: {msg}") from e


def staff_emails(wrangler: Path) -> list[str]:
    cfg = tomllib.loads(wrangler.read_text(encoding="utf-8"))
    raw = cfg["env"]["production"]["vars"].get("STAFF_EMAILS", "")
    emails = sorted({e.strip().lower() for e in raw.split(",") if e.strip()})
    if not emails or not all("@" in e and " " not in e for e in emails):
        raise SystemExit(
            f"STAFF_EMAILS in {wrangler} is empty or malformed; set it first"
        )
    return emails


def want_include(emails: list[str]) -> list[dict]:
    return [{"email": {"email": e}} for e in emails]


def run(live: bool, wrangler: Path) -> int:
    token = os.environ.get("GREENJOBS_CF_TOKEN", "")
    if not token:
        print("GREENJOBS_CF_TOKEN is not set", file=sys.stderr)
        return 2
    emails = staff_emails(wrangler)
    acc = call(token, "GET", "accounts")["result"][0]["id"]
    org = call(token, "GET", f"accounts/{acc}/access/organizations")["result"] or {}
    team = org.get("auth_domain", "")
    print(f"org: {team or 'none'}")
    apps = (
        call(token, "GET", f"accounts/{acc}/access/apps?per_page=100")["result"] or []
    )
    pols = (
        call(token, "GET", f"accounts/{acc}/access/policies?per_page=100")["result"]
        or []
    )
    pol = next((p for p in pols if p.get("name") == POLICY_NAME), None)
    pol_body = {
        "name": POLICY_NAME,
        "decision": "allow",
        "include": want_include(emails),
        "session_duration": "24h",
    }
    have = sorted(
        x.get("email", {}).get("email", "").lower()
        for x in (pol or {}).get("include", [])
    )
    changes = 0
    if pol is None or have != emails:
        changes += 1
        print(
            f"policy '{POLICY_NAME}': {'create' if pol is None else 'update'} -> {len(emails)} staff email(s)"
        )
        if live:
            pol = call(
                token,
                "PUT" if pol else "POST",
                f"accounts/{acc}/access/policies" + (f"/{pol['id']}" if pol else ""),
                pol_body,
            )["result"]
    else:
        print(f"policy '{POLICY_NAME}': ok ({len(emails)} staff email(s))")
    app = next((a for a in apps if a.get("name") == APP_NAME), None)
    dests = [{"type": "public", "uri": d} for d in DESTINATIONS]
    have_d = sorted(d.get("uri", "") for d in (app or {}).get("destinations", []))
    have_p = [p.get("id") for p in (app or {}).get("policies", [])]
    app_body = {
        "name": APP_NAME,
        "type": "self_hosted",
        "domain": DESTINATIONS[0],
        "destinations": dests,
        "session_duration": "24h",
        "app_launcher_visible": False,
        "policies": [{"id": pol["id"], "precedence": 1}] if pol else [],
    }
    if app is None or have_d != sorted(DESTINATIONS) or (pol and have_p != [pol["id"]]):
        changes += 1
        print(
            f"app '{APP_NAME}': {'create' if app is None else 'update'} -> {len(DESTINATIONS)} paths"
        )
        if live:
            if not pol:
                raise RuntimeError("policy missing after create")
            app = call(
                token,
                "PUT" if app else "POST",
                f"accounts/{acc}/access/apps" + (f"/{app['id']}" if app else ""),
                app_body,
            )["result"]
    else:
        print(f"app '{APP_NAME}': ok ({len(DESTINATIONS)} paths)")
    print(f"ACCESS_TEAM_DOMAIN={team}")
    print(f"ACCESS_AUD={(app or {}).get('aud', '')}")
    if changes and not live:
        print(f"dry run: {changes} change(s) needed; re-run with --live")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--live",
        action="store_true",
        help="create/update the Access policy and app (default: dry run)",
    )
    ap.add_argument("--wrangler", type=Path, default=WRANGLER)
    a = ap.parse_args(argv)
    try:
        return run(a.live, a.wrangler)
    except Blocked as e:
        print(
            f"BLOCKED: {e}. Zero Trust must be enabled on the account (Free plan) and the token needs "
            "Access: Organizations Read + Access: Apps and Policies Edit.",
            file=sys.stderr,
        )
        return 2
    except RuntimeError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
