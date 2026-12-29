"""GreenJobs release pipeline: stage, promote, rollback, deploy ledger (dry-run by default).

description: Plans and (only with --execute) runs the GreenJobs Cloudflare release steps for the
    `staging` and `production` environments in environments.json: D1 schema + migrations, Worker
    deploy (plus any extra_workers, e.g. staging-uk), both static boards to Pages (staging: built with the
    deployed Worker's /api/stats figures), a pre-promote D1 Time Travel bookmark (no D1 export on the runner) and previous-version record, and
    rollback to the recorded previous Worker version + Pages deployments. Every run writes a deploy
    record (deploy_record.json) and appends to an append-only ledger (ledger.jsonl). Without
    --execute it prints the exact wrangler / API commands and touches nothing.
    A first production deploy has no previous Worker version (wrangler answers "does not exist", recorded
    as previous.first_deploy); its fallback is `unroute` (takes the Worker routes off both zones, so every path
    falls through to the Pages sites), not `rollback`.
    Deploy origin (operator 7 Dec, widened 8 Dec): stage/promote --execute run only in GitHub Actions on main or
    release/*, OR in a Claude cloud session (CLAUDE_CODE_REMOTE=true) whose --sha equals origin/main (fetched live)
    and equals a clean local HEAD; then the offline config preflight (toml pins, secret names, smoke token suffix).
inputs: subcommand (stage | promote | rollback | unroute | record-smoke | verify-promotable | seed-sql |
    check-config [--golive] | preflight --env | scan-secrets); promote also needs --staging-evidence (release_count_gate.py check-evidence: every pre_deploy case PASS on
    staging for this sha, env and artifact) [--staging-env] [--evidence-max-age-h]; --sha; --ledger-dir; --execute; env
    GREENJOBS_RELEASE_TARGET must equal the environment name for --execute; GITHUB_ACTIONS / GITHUB_REF or CLAUDE_CODE_REMOTE;
    Cloudflare token/account read from the env var names in environments.json (never printed).
outputs: {ledger-dir}/deploy_record.json, {ledger-dir}/ledger.jsonl, {ledger-dir}/summary.md;
    stdout plan. Exit 0 ok, 1 step failed, 2 usage/config, 3 gate refused (promote without a passing
    staging record, destructive migration without backup + --allow-destructive, missing rollback target).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import html
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import tomllib

try:  # optional: local terminal runs read .env; CI passes secrets as env vars
    from dotenv import load_dotenv

    load_dotenv()
except (
    ImportError
):  # dotenv absent in a bare runner: env vars alone are the documented path
    pass

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
CONFIG = HERE / "environments.json"
# pinned in platform_worker/package-lock.json; --no-install never downloads an unpinned copy (run `npm ci` there first)
WRANGLER = ["npx", "--no-install", "--prefix=execution/gtm_client_workflows/greenjobs_redesign/platform_worker", "wrangler"]
CF_API = "https://api.cloudflare.com/client/v4"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
DRY = "<dry-run>"
GATE_EVIDENCE_DIR: Path | None = None  # tests redirect the gate report; default is qa/evidence/
PAYLOAD_ENV = "GREENJOBS_PAYLOAD_DIR"


def payload_root() -> Path:
    """Where the APPLICATION PAYLOAD is read from: the Worker (platform_worker + its lockfile), the D1 schema and
    migrations, the Pages build inputs (build_site.py + modules, page sources, pages_proxy) and the seed sources.
    Tooling/payload separation (15 Dec): the workflows run THIS file (and release_count_gate.py, cases.json,
    environments.json, smoke + matrix runners) from main's checkout and pass --payload-dir <checkout of the release
    sha>. Unset = this file's own repository (local runs, tests, the cloud runner on origin/main's tip)."""
    v = os.environ.get(PAYLOAD_ENV)
    return Path(v).resolve() if v else ROOT


def _app_pkg() -> str:
    return str(payload_root() / "execution" / "gtm_client_workflows" / "greenjobs_redesign")


# Pages builds abort when an edition's live /api/stats count is below this (prod 3 Dec: ie 106, uk 84).
LIVE_JOBS_FLOOR = 50


class GateError(RuntimeError):
    """A release gate refused to continue (exit 3)."""


class StepError(RuntimeError):
    """A command failed (exit 1)."""


# ── config ──────────────────────────────────────────────────────────────────


def load_config(path: Path = CONFIG) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def env_cfg(cfg: dict[str, Any], env: str) -> dict[str, Any]:
    if env not in cfg["envs"]:
        raise GateError(
            f"unknown environment {env!r} (known: {', '.join(cfg['envs'])})"
        )
    return cfg["envs"][env]


def env_kind(ec: dict[str, Any], env: str) -> str:
    """"staging" or "production": what an environment IS, whatever it is called. staging-gj (staging in GreenJobs'
    own account, 2026-11-30) is a second staging target; every staging-only gate keys on the kind, not the name."""
    return str(ec.get("kind") or env)


def staging_envs(cfg: dict[str, Any]) -> list[str]:
    return [e for e, ec in cfg["envs"].items() if env_kind(ec, e) == "staging"]


# Smoke modes a staging record may carry. full_no_access = every full check except the admin write flow, which needs
# Cloudflare Access (not yet enabled on GreenJobs' account); it also requires the admin fail-closed probes to pass.
NO_ACCESS_MODE = "full_no_access"


# Access kinds that smoke in full_no_access (no service token, so the admin write flow cannot run unattended):
# "none" = no Access anywhere, every ACCESS_* var empty, admin fails closed on every host;
# "board_otp" (staging-gj, 2 Dec 2026) = a staging-only Access app (One-time PIN, humans only) on the BOARD hosts'
# /admin* and /api/admin* paths, nothing in front of the workers.dev hosts. The Worker carries the team domain, AUD and
# staff list, so a human passes on the board host while every workers.dev admin request (no / forged JWT, service-token
# headers) is refused by the Worker's own JWT check: the full_no_access fail-closed probes, which run on worker_urls
# only, still hold, and a real staff login is testable by hand.
NO_ACCESS_KINDS = ("none", "board_otp")
# "board_service_token" (staging-gj, 6 Dec 2026) = board_otp's staging-only Access app on the board hosts PLUS a Service
# Auth policy for one staging smoke service token, whose client id the Worker lists in ACCESS_SERVICE_TOKEN_IDS: the
# smoke runs in full mode (admin write flow, account sign-in hook, console-list load check) through the board hosts.
# Staging only: check-config refuses it on a production-kind or live-mail environment.
SERVICE_TOKEN_KINDS = ("board_service_token",)


def access_problems(vars_: dict[str, Any], ec: dict[str, Any], name: str) -> list[str]:
    """An environment without Access (environments.json access = "none") must leave every ACCESS_* var and the staff
    list empty and the smoke sign-in hook off, so /admin and /api/admin fail closed (401 / 503). access = "board_otp"
    must set the team domain, AUD and staff list (the board-host Access app) and still carry no service token and no
    smoke hook. Both smoke in full_no_access mode; an environment with service-token Access never does."""
    out = []
    kind = ec.get("access")
    if kind == "none":
        for k in ("ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "ACCESS_SERVICE_TOKEN_IDS", "STAFF_EMAILS"):
            if str(vars_.get(k) or "").strip():
                out.append(f"env.{name}.vars.{k} must be empty (access = none: admin fails closed)")
    if kind == "board_otp":
        for k in ("ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "STAFF_EMAILS"):
            if not str(vars_.get(k) or "").strip():
                out.append(f"env.{name}.vars.{k} must be set (access = board_otp: the board-host Access app)")
        if str(vars_.get("ACCESS_SERVICE_TOKEN_IDS") or "").strip():
            out.append(f"env.{name}.vars.ACCESS_SERVICE_TOKEN_IDS must be empty (access = board_otp: humans only)")
    if kind in SERVICE_TOKEN_KINDS:
        if ec.get("kind") != "staging" or not ec.get("require_dry_run"):
            out.append(f"access = {kind} is staging only (kind staging + require_dry_run), never production ({name})")
        for k in ("ACCESS_TEAM_DOMAIN", "ACCESS_AUD", "STAFF_EMAILS"):
            if not str(vars_.get(k) or "").strip():
                out.append(f"env.{name}.vars.{k} must be set (access = {kind}: the board-host Access app)")
        ids = [x.strip() for x in str(vars_.get("ACCESS_SERVICE_TOKEN_IDS") or "").split(",") if x.strip()]
        if len(ids) != 1 or not ids[0].endswith(".access"):
            out.append(
                f"env.{name}.vars.ACCESS_SERVICE_TOKEN_IDS must hold exactly the smoke service token's client id "
                f"(<id>.access) (access = {kind})"
            )
    if kind in NO_ACCESS_KINDS and vars_.get("ACCOUNT_DEBUG_HOOK", "0") != "0":
        out.append(f'env.{name}.vars.ACCOUNT_DEBUG_HOOK must be "0" (access = {kind}: no service token)')
    if (ec.get("smoke_mode") == NO_ACCESS_MODE) != (kind in NO_ACCESS_KINDS):
        out.append(f"smoke_mode {NO_ACCESS_MODE} goes with access = none / board_otp and only with them ({name})")
    if kind in SERVICE_TOKEN_KINDS and ec.get("smoke_mode") != "full":
        out.append(f'smoke_mode must be "full" with access = {kind} ({name})')
    return out


def placeholders(ec: dict[str, Any]) -> list[str]:
    """Every URL in the env that still holds a REPLACE_ placeholder."""
    out = []
    for group in ("board_urls", "worker_urls"):
        for site, url in ec[group].items():
            if "REPLACE_" in url:
                out.append(f"{group}.{site}={url}")
    return out


def board_origins(ec: dict[str, Any]) -> set[str]:
    """The browser origins of an environment's boards: board_urls plus, where an apex domain serves the board,
    its www. twin. This set, nothing wider, is the Worker's ALLOWED_ORIGINS (eye review r2 N1)."""
    out = set()
    for url in (ec.get("board_urls") or {}).values():
        u = url.rstrip("/")
        out.add(u)
        host = re.sub(r"^https://", "", u)
        if host.count(".") == 1 or host.endswith(".co.uk") and host.count(".") == 2:
            out.add(f"https://www.{host}")
    return out


def allowed_origins_problems(vars_: dict[str, Any], ec: dict[str, Any], name: str) -> list[str]:
    got = {o.strip() for o in str(vars_.get("ALLOWED_ORIGINS") or "").split(",") if o.strip()}
    want = board_origins(ec)
    if got != want:
        return [f"env.{name}.vars.ALLOWED_ORIGINS must be exactly {sorted(want)} (the environment's board origins), got {sorted(got)}"]
    return []


# Customer-facing feature flags at the switch (operator rulings 2026-11-21/22: nobody loses access, customers see no
# change). Staging runs exactly what production runs (its mail is pinned off by DRY_RUN + MAIL_PROVIDER instead), so a
# smoke PASS on staging covers the production feature set. Every Worker section (primary + extra) is checked.
SWITCH_FLAGS = {
    "ALERTS_ENABLED": "1",
    "NEWSLETTER_ENABLED": "1",
    "EMPLOYER_POSTING_ENABLED": "1",
    "ACCOUNTS_ENABLED": "1",
}


def switch_flag_problems(vars_: dict[str, Any], name: str) -> list[str]:
    return [
        f'env.{name}.vars.{k} must be "{v}" (switch parity: staging = production)'
        for k, v in SWITCH_FLAGS.items()
        if vars_.get(k) != v
    ]


RATE_COUNTER_BINDING = {"name": "RATE_COUNTER", "class_name": "RateCounter"}


def rate_counter_problems(sec: dict[str, Any], name: str) -> list[str]:
    """QA 2026-11-22 Q-RL: every Worker env binds the shared rate-limit Durable Object (src/rate_counter.js) and
    declares its class in a migration; without it every limit silently falls back to a per-isolate Map.
    """
    out = []
    raw = (sec.get("durable_objects") or {}).get("bindings") or []
    binds = [{k: b.get(k) for k in ("name", "class_name")} for b in raw]
    if RATE_COUNTER_BINDING not in binds or any(b.get("script_name") for b in raw):
        out.append(
            f"env.{name}.durable_objects.bindings must bind RATE_COUNTER -> RateCounter (own script; shared rate limits)"
        )
    classes = [
        c
        for m in sec.get("migrations") or []
        for c in (m.get("new_sqlite_classes") or []) + (m.get("new_classes") or [])
    ]
    if "RateCounter" not in classes:
        out.append(
            f"env.{name}.migrations must declare RateCounter (new_sqlite_classes)"
        )
    return out


# UID E3 (QA 2026-11-22): Resend sends ONLY from the dedicated sending subdomains. mail.greenjobs.ie / mail.greenjobs.co.uk
# are the existing mail-server hosts (A 185.43.232.13; mail.greenjobs.co.uk is the .co.uk MX), so DKIM / SPF /
# return-path records there would collide with the mailboxes (build/dns/ZONE_INVENTORY_2026-11-20.md).
RESEND_SENDER_DOMAINS = frozenset({"send.greenjobs.ie", "send.greenjobs.co.uk"})
# Panel 24 Nov (fix 11): the list stream (alerts, newsletter) may also send from its own alerts.* subdomain.
LIST_SENDER_DOMAINS = RESEND_SENDER_DOMAINS | frozenset({"alerts.greenjobs.ie", "alerts.greenjobs.co.uk"})
# MAIL_FROM_IE / MAIL_FROM_UK: per-board transactional senders (the Worker falls back to MAIL_FROM when one is empty).
SENDER_VARS = ("MAIL_FROM", "MAIL_FROM_IE", "MAIL_FROM_UK", "LIST_FROM_IE", "LIST_FROM_UK")
TX_SENDER_VARS = frozenset({"MAIL_FROM", "MAIL_FROM_IE", "MAIL_FROM_UK"})


def _sender_domain(v: str) -> str:
    m = re.search(r"@([A-Za-z0-9.-]+)>?\s*$", v)
    return m.group(1).lower() if m else ""


def sender_problems(vars_: dict[str, Any], name: str) -> list[str]:
    """Every non-empty sender var is on an allowed sending host (empty = never sent live); MAIL_FROM on send.* only.
    The two mail streams never share a sending domain, a provider key or a webhook secret (fix 11)."""
    out = []
    for k in SENDER_VARS:
        v = str(vars_.get(k) or "").strip()
        if not v:
            continue
        dom = _sender_domain(v)
        allowed = RESEND_SENDER_DOMAINS if k in TX_SENDER_VARS else LIST_SENDER_DOMAINS
        if dom not in allowed:
            out.append(
                f"env.{name}.vars.{k} must send from {' or '.join(sorted(allowed))} (got {dom or v!r}; never mail.*: UID E3)"
            )
    # The shared-domain rule guards the list stream's reputation split; it binds once the list stream can send
    # (src/mail.js streamConfig: LIST_MAIL_PROVIDER, else MAIL_PROVIDER). While it is "none" no list mail leaves, so a
    # LIST_FROM_* on send.* (the only Resend-verified hosts, 28 Nov) is inert; flipping the list provider then fails here.
    list_provider = str(vars_.get("LIST_MAIL_PROVIDER") or vars_.get("MAIL_PROVIDER") or "none").strip()
    for site in ("IE", "UK"):
        k = f"LIST_FROM_{site}"
        d = _sender_domain(str(vars_.get(k) or "").strip())
        tx = {
            _sender_domain(str(vars_.get(t) or "").strip()) for t in ("MAIL_FROM", f"MAIL_FROM_{site}")
        } - {""}
        if list_provider != "none" and d and d in tx:
            out.append(f"env.{name}.vars.{k} shares the transactional sending domain {d}: list mail needs its own stream (fix 11)")
    for a, b, what in (
        ("MAIL_KEY_NAME", "LIST_MAIL_KEY_NAME", "provider key"),
        ("MAIL_WEBHOOK_SECRET_NAME", "LIST_MAIL_WEBHOOK_SECRET_NAME", "webhook secret"),
    ):
        va, vb = str(vars_.get(a) or "").strip(), str(vars_.get(b) or "").strip()
        if va and va == vb:
            out.append(f"env.{name}.vars.{a} and {b} name the same {what}: the two mail streams must be separate (fix 11)")
    return out


# check-config --golive (production only): the values a live switch cannot run without. Plain check-config accepts
# them empty (dry-run safe); the go-live check refuses an empty one, and MAIL_PROVIDER "none".
GOLIVE_REQUIRED_VARS = (
    "MAIL_FROM",
    "APPLY_INBOX_IE",
    "APPLY_INBOX_UK",
    "STAFF_EMAILS",
    "ACCESS_AUD",
    "LIST_FROM_IE",
    "LIST_FROM_UK",
)

# The two values the Worker's live-mail gate reads (src/mail.js): both exact, or every mail stays dry.
GOLIVE_EXACT_VARS = {"DRY_RUN": "0", "LIVE_CONFIRM": "send-applications"}


def golive_problems(cfg: dict[str, Any], toml_path: Path | None = None) -> list[str]:
    """Problems that block the production go-live (empty = ready): check_wrangler_toml's plus empty live values."""
    ec = env_cfg(cfg, "production")
    p = toml_path or (payload_root() / cfg["worker_dir"] / "wrangler.toml")
    sec = tomllib.loads(p.read_text(encoding="utf-8")).get("env", {}).get(ec["wrangler_env"])
    if sec is None:
        return [f"wrangler.toml has no [env.{ec['wrangler_env']}] section"]
    vars_ = sec.get("vars") or {}
    name = ec["wrangler_env"]
    out = check_wrangler_toml(cfg, "production", p)
    if str(vars_.get("MAIL_PROVIDER") or "none").strip() == "none":
        out.append(f'go-live: env.{name}.vars.MAIL_PROVIDER is "none" (no mail leaves; the switch sets "resend")')
    out += [
        f"go-live: env.{name}.vars.{k} is empty"
        for k in GOLIVE_REQUIRED_VARS
        if not str(vars_.get(k) or "").strip()
    ]
    # floor walk 1 Dec: a B that flips MAIL_PROVIDER but leaves DRY_RUN "1" (or LIVE_CONFIRM empty) would pass and ship
    # dry mail; the Worker sends only when DRY_RUN = "0" AND LIVE_CONFIRM = "send-applications" (wrangler.toml [vars]).
    for k, want in GOLIVE_EXACT_VARS.items():
        got = str(vars_.get(k) or "").strip()
        if got != want:
            out.append(f'go-live: env.{name}.vars.{k} must be "{want}" (got {got!r}; no mail leaves otherwise)')
    out += golive_list_stream_problems(vars_, name)
    return out


# Operator 1 Dec: job alerts (and the newsletter) go LIVE at the switch on their own stream (alerts.* sending domains,
# key RESEND_ALERTS_API_KEY in the same Resend Pro team). While ALERTS_ENABLED = "1" the go-live check requires the list
# stream to actually send, from alerts.* only (never the transactional send.*).
ALERT_SENDER_DOMAINS = frozenset({"alerts.greenjobs.ie", "alerts.greenjobs.co.uk"})


def golive_list_stream_problems(vars_: dict[str, Any], name: str) -> list[str]:
    if str(vars_.get("ALERTS_ENABLED") or "0").strip() != "1":
        return []
    out = []
    if str(vars_.get("LIST_MAIL_PROVIDER") or "").strip() != "resend":
        out.append(
            f'go-live: env.{name}.vars.LIST_MAIL_PROVIDER must be "resend" while ALERTS_ENABLED = "1" (alerts live at the switch)'
        )
    for k in ("LIST_FROM_IE", "LIST_FROM_UK"):
        v = str(vars_.get(k) or "").strip()
        if not v or _sender_domain(v) not in ALERT_SENDER_DOMAINS:  # empty = list mail from '' (round-2 audit 1 Dec)
            out.append(
                f"go-live: env.{name}.vars.{k} must send from {' or '.join(sorted(ALERT_SENDER_DOMAINS))} while ALERTS_ENABLED = \"1\" (got {_sender_domain(v) or v!r})"
            )
    return out


# Resend Pro (GreenJobs' team): 50,000 emails a month shared by BOTH streams (one team, two domains + keys), overage
# off. A live-mail environment's two daily caps must fit a 31-day month: 31 x (MAIL_DAILY_CAP + LIST_MAIL_DAILY_CAP).
RESEND_MONTHLY_QUOTA = 50_000


def quota_problems(vars_: dict[str, Any], name: str) -> list[str]:
    try:
        tx, lst = int(vars_.get("MAIL_DAILY_CAP") or 200), int(vars_.get("LIST_MAIL_DAILY_CAP") or 100)
    except ValueError:
        return [f"env.{name}.vars.MAIL_DAILY_CAP / LIST_MAIL_DAILY_CAP must be integers"]
    if 31 * (tx + lst) > RESEND_MONTHLY_QUOTA:
        return [
            f"env.{name}.vars: 31 x (MAIL_DAILY_CAP {tx} + LIST_MAIL_DAILY_CAP {lst}) = {31 * (tx + lst):,} > the shared"
            f" Resend Pro quota {RESEND_MONTHLY_QUOTA:,}/month"
        ]
    return []


STAGING_NONSTAFF_TEST = "debolshop@gmail.com"
STAGING_LANE_ALLOWLIST = ("debanjan@prodcraft.fyi", STAGING_NONSTAFF_TEST)


# src/mail.js refusedRecipients (2 Dec, kept from main at the 6 Dec merge): production never sets the guard
def recipient_guard_problems(vars_: dict[str, Any], kind: str, name: str) -> list[str]:
    raw = str(vars_.get("MAIL_RECIPIENT_ALLOWLIST") or "").strip()
    lane = str(vars_.get("MAIL_ALLOWLIST_LIVE") or "").strip() not in ("", "0")
    if kind == "production":
        out = (
            [
                f"env.{name}.vars.MAIL_RECIPIENT_ALLOWLIST must be empty on production (members get their mail)"
            ]
            if raw
            else []
        )
        return out + (
            [f"env.{name}.vars.MAIL_ALLOWLIST_LIVE must be off on production"]
            if lane
            else []
        )
    live = "resend" in (
        vars_.get("MAIL_PROVIDER"),
        vars_.get("LIST_MAIL_PROVIDER"),
        vars_.get("STAFF_IDP_MAIL_PROVIDER"),
    )
    entries = [e.strip() for e in raw.split(",") if e.strip()]
    if (live or lane) and not entries:
        return [
            f'env.{name}.vars.MAIL_RECIPIENT_ALLOWLIST must be set on staging while a mail provider is "resend"'
        ]
    if lane:
        # operator 19 Dec 2026: the staging lane may reach exactly these two inboxes, and the test member stays non-staff
        if sorted(e.lower() for e in entries) != sorted(STAGING_LANE_ALLOWLIST):
            return [
                f"env.{name}.vars.MAIL_RECIPIENT_ALLOWLIST must be exactly {','.join(STAGING_LANE_ALLOWLIST)} while MAIL_ALLOWLIST_LIVE is on"
            ]
        staff = {
            s.strip().lower() for s in str(vars_.get("STAFF_EMAILS") or "").split(",")
        }
        if STAGING_NONSTAFF_TEST in staff:
            return [
                f"env.{name}.vars.STAFF_EMAILS must never contain the non-staff test identity"
            ]
    bad = [e for e in entries if not re.fullmatch(r"[^@\s,<>]+@[^@\s,<>]+\.[A-Za-z]{2,}", e)]
    return [f"env.{name}.vars.MAIL_RECIPIENT_ALLOWLIST has {len(bad)} entr(y/ies) that are not plain addresses"] if bad else []


def check_wrangler_toml(
    cfg: dict[str, Any], env: str, toml_path: Path | None = None
) -> list[str]:
    """Problems with the [env.<env>] section of wrangler.toml against environments.json (empty = ok)."""
    ec = env_cfg(cfg, env)
    p = toml_path or (payload_root() / cfg["worker_dir"] / "wrangler.toml")
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    sec = data.get("env", {}).get(ec["wrangler_env"])
    if sec is None:
        return [f"wrangler.toml has no [env.{ec['wrangler_env']}] section"]
    problems = []
    if sec.get("name") != ec["worker"]:
        problems.append(
            f"env.{env}.name is {sec.get('name')!r}, expected {ec['worker']!r}"
        )
    d1 = sec.get("d1_databases") or []
    if [d.get("database_name") for d in d1] != [ec["d1"]]:
        problems.append(f"env.{env}.d1_databases must be exactly [{ec['d1']!r}]")
    elif not d1[0].get("migrations_dir"):
        problems.append(f"env.{env}.d1_databases[0].migrations_dir is missing")
    problems += d1_id_problems(sec, ec, ec["wrangler_env"])
    r2 = sec.get("r2_buckets") or []
    want_r2 = [ec["r2"]] if ec.get("r2") else []  # "" = no CV bucket (staging until R2 is enabled on the account)
    if [b.get("bucket_name") for b in r2] != want_r2:
        problems.append(f"env.{env}.r2_buckets must be exactly {want_r2!r}")
    vars_ = sec.get("vars") or {}
    if ec.get("require_dry_run") and (
        vars_.get("DRY_RUN") != "1" or vars_.get("LIVE_CONFIRM")
    ):
        problems.append(
            f'env.{env}.vars must pin DRY_RUN="1" and an empty LIVE_CONFIRM'
        )
    if ec.get("require_dry_run") and vars_.get("MAIL_PROVIDER", "none") != "none":
        problems.append(f'env.{env}.vars.MAIL_PROVIDER must be "none"')
    if ec.get("require_dry_run") and vars_.get("LIST_MAIL_PROVIDER", "none") != "none":
        problems.append(f'env.{env}.vars.LIST_MAIL_PROVIDER must be "none"')
    problems += allowed_origins_problems(vars_, ec, ec["wrangler_env"])
    problems += switch_flag_problems(vars_, ec["wrangler_env"])
    problems += rate_counter_problems(sec, ec["wrangler_env"])
    problems += sender_problems(vars_, ec["wrangler_env"])
    problems += access_problems(vars_, ec, ec["wrangler_env"])
    problems += recipient_guard_problems(vars_, env_kind(ec, env), ec["wrangler_env"])
    # the top-level [vars] are what a deploy without --env ships: their senders obey UID E3 too
    problems += sender_problems(data.get("vars") or {}, "(top-level)")
    # accounts (migration 0006): the smoke sign-in hook and the D1 CV store are staging-only; a live-mail environment
    # keeps CVs in R2 and never has the hook (src/accounts/admin.js debugHookOn also needs the dry-run pins)
    if not ec.get("require_dry_run"):
        problems += quota_problems(vars_, ec["wrangler_env"])
        if vars_.get("ACCOUNT_DEBUG_HOOK", "0") != "0":
            problems.append(
                f'env.{env}.vars.ACCOUNT_DEBUG_HOOK must be "0" (staging-only smoke hook)'
            )
        # panel 24 Nov: production signs in by emailed link only; a password form with no accepted legacy scheme
        # would promise a sign-in that cannot work (and contradicts the notices)
        if vars_.get("PASSWORD_SIGNIN_ENABLED", "0") == "1" and not str(vars_.get("LEGACY_PASSWORD_SCHEMES") or "").strip():
            problems.append(
                f'env.{env}.vars.PASSWORD_SIGNIN_ENABLED must be "0" while LEGACY_PASSWORD_SCHEMES is empty (email-link sign-in only)'
            )
        if vars_.get("ACCOUNT_CV_STORE", "r2") != "r2":
            problems.append(
                f'env.{env}.vars.ACCOUNT_CV_STORE must be "r2" (the D1 CV store is staging-only)'
            )
    top_vars = set((data.get("vars") or {}).keys())
    missing = sorted(top_vars - set(vars_))
    if (
        missing
    ):  # vars are not inherited by wrangler envs: a missing one silently becomes undefined
        problems.append(f"env.{env}.vars is missing {', '.join(missing)}")
    for xw in ec.get("extra_workers") or []:
        problems += _check_extra_worker(data, sec, ec, env, xw)
    return problems


def d1_id_problems(sec: dict[str, Any], ec: dict[str, Any], section: str) -> list[str]:
    """Every D1 a Worker binds must be the database pinned as d1_id in the TOOLING's environments.json (28 Dec: the
    account holds two databases named greenjobs-staging, so the name check passed a release bound to the old one).
    The payload's own environments.json is not read: older release branches do not have the field.
    """
    want = ec.get("d1_id")
    if not want:
        return [f"env.{section}: environments.json pins no d1_id for this environment"]
    return [
        f"env.{section}.d1_databases: database_id is {d.get('database_id')!r}, expected {want!r} (environments.json d1_id)"
        for d in sec.get("d1_databases") or []
        if d.get("database_id") != want
    ]


def _check_extra_worker(
    data: dict[str, Any],
    primary: dict[str, Any],
    ec: dict[str, Any],
    env: str,
    xw: dict[str, Any],
) -> list[str]:
    """A second Worker deployment of the same code for one site (staging-uk: its own workers.dev host, the same D1).
    It must share the primary's D1 binding exactly, carry every var with the same mail pins, map ONLY its own
    host to its site, and run no cron (the primary's */10 cron already drains the shared D1; two would race)."""
    name = xw.get("wrangler_env", "")
    sec = data.get("env", {}).get(name)
    if sec is None:
        return [f"wrangler.toml has no [env.{name}] section (extra Worker of {env})"]
    out = []
    if sec.get("name") != xw.get("worker"):
        out.append(f"env.{name}.name is {sec.get('name')!r}, expected {xw.get('worker')!r}")
    if sec.get("workers_dev") is not True:
        out.append(f"env.{name}.workers_dev must be true")

    def strip(ds: Any) -> list[dict[str, Any]]:
        return [{k: d.get(k) for k in ("binding", "database_name", "database_id")} for d in ds or []]

    if strip(sec.get("d1_databases")) != strip(primary.get("d1_databases")):
        out.append(
            f"env.{name}.d1_databases must equal env.{ec['wrangler_env']}'s (one D1 per environment)"
        )
    out += d1_id_problems(sec, ec, name)
    if [b.get("bucket_name") for b in sec.get("r2_buckets") or []] != [
        b.get("bucket_name") for b in primary.get("r2_buckets") or []
    ]:
        out.append(f"env.{name}.r2_buckets must equal env.{ec['wrangler_env']}'s")
    if (sec.get("triggers") or {}).get("crons") != []:
        out.append(f"env.{name}.triggers.crons must be [] (the primary Worker's cron already serves the shared D1)")
    vars_ = sec.get("vars") or {}
    if ec.get("require_dry_run") and (vars_.get("DRY_RUN") != "1" or vars_.get("LIVE_CONFIRM") or vars_.get("MAIL_PROVIDER", "none") != "none"):
        out.append(f'env.{name}.vars must pin DRY_RUN="1", an empty LIVE_CONFIRM and MAIL_PROVIDER="none"')
    missing = sorted(set((data.get("vars") or {}).keys()) - set(vars_))
    if missing:
        out.append(f"env.{name}.vars is missing {', '.join(missing)}")
    out += allowed_origins_problems(vars_, ec, name)
    out += switch_flag_problems(vars_, name)
    out += rate_counter_problems(sec, name)
    out += sender_problems(vars_, name)
    out += [x for x in access_problems(vars_, ec, name) if "smoke_mode" not in x]
    site, url = xw.get("site"), (ec.get("worker_urls") or {}).get(xw.get("site"), "")
    host = re.sub(r"^https://", "", url).split("/")[0]
    try:
        hmap = json.loads(vars_.get("HOST_SITE_MAP") or "{}")
    except ValueError:
        hmap = None
    want = {host: site}
    if (ec.get("board_proxy") or {}).get(
        site
    ):  # GAP 1: the board host reaches this Worker through the Pages binding
        want[re.sub(r"^https://", "", ec["board_urls"][site]).split("/")[0]] = site
    if hmap != want:
        out.append(
            f"env.{name}.vars.HOST_SITE_MAP must be exactly {want!r} (worker_urls.{site} + board_proxy)"
        )
    return out


# ── environment parity (C2, 28 Dec) ─────────────────────────────────────────
# Every setting that differs between [env.production] and a staging section of wrangler.toml is on the documented list
# deploy/env_exceptions.json, or check-config fails. The list describes the wrangler.toml beside it, so it is read from
# the PAYLOAD tree. Only names are ever printed, never values. check-config only: not part of preflight or promote.
ENV_EXCEPTIONS = "deploy/env_exceptions.json"
UNEXPLAINED = "UNEXPLAINED"
PARITY_KINDS = ("var", "binding", "setting")


def _bindings(key: str, node: Any) -> dict[tuple[str, str], Any]:
    """Bindings of one top-level key: a table (or list of tables) with `binding`, or durable_objects.bindings."""
    rows = node if isinstance(node, list) else [node]
    if rows and all(isinstance(r, dict) and "binding" in r for r in rows):
        return {("binding", str(r["binding"])): (key, r) for r in rows}
    if isinstance(node, dict) and isinstance(node.get("bindings"), list):
        return {("binding", str(r.get("name"))): (key, r) for r in node["bindings"]}
    return {}


def _env_settings(
    data: dict[str, Any], sec: dict[str, Any]
) -> dict[tuple[str, str], Any]:
    """(kind, name) -> effective value in one [env.*] section. wrangler does not inherit vars and bindings; every other
    top-level key it does."""
    out: dict[tuple[str, str], Any] = {
        ("var", k): v for k, v in (sec.get("vars") or {}).items()
    }
    for k in (set(data) | set(sec)) - {"vars", "env"}:
        if k in sec:
            out |= _bindings(k, sec[k]) or {("setting", k): sec[k]}
        elif not _bindings(k, data[k]):
            out[("setting", k)] = data[k]
    return out


def env_differences(
    data: dict[str, Any], envs: list[str] | None = None
) -> set[tuple[str, str, str]]:
    """{(kind, name, wrangler env)}: on one side only, or a different value, against [env.production]."""
    secs = data.get("env") or {}
    prod = _env_settings(data, secs.get("production") or {})
    out: set[tuple[str, str, str]] = set()
    for env, sec in secs.items():
        if env == "production" or (envs is not None and env not in envs):
            continue
        mine = _env_settings(data, sec)
        out |= {
            (*key, env)
            for key in set(prod) | set(mine)
            if (key in prod) != (key in mine) or prod.get(key) != mine.get(key)
        }
    return out


def env_parity(
    cfg: dict[str, Any],
    env: str | None = None,
    toml_path: Path | None = None,
    exceptions_path: Path | None = None,
) -> tuple[list[str], list[str], str]:
    """(problems, warnings, notice). Problems: a difference that is not listed, a listed one that no longer exists
    (stale), an entry with no reason or source. UNEXPLAINED entries only warn. A release sha older than the list has no
    file: in a payload checkout that is a notice, in this file's own repository it is a problem.
    """
    toml_path = toml_path or payload_root() / cfg["worker_dir"] / "wrangler.toml"
    path = exceptions_path or Path(_app_pkg()) / ENV_EXCEPTIONS
    if not path.is_file():
        if payload_root() != ROOT:
            return (
                [],
                [],
                f"skipped, the payload tree has no {ENV_EXCEPTIONS} (a sha older than the list)",
            )
        return [f"{ENV_EXCEPTIONS} is missing"], [], ""
    data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    try:
        rows = [
            (
                e["kind"],
                e["name"],
                list(e["envs"]),
                str(e.get("reason") or "").strip(),
                str(e.get("source") or "").strip(),
            )
            for e in json.loads(path.read_text(encoding="utf-8"))["exceptions"]
        ]
    except (ValueError, KeyError, TypeError) as exc:
        return [f"{ENV_EXCEPTIONS} is unreadable ({type(exc).__name__})"], [], ""
    envs = None
    if env and env_kind(env_cfg(cfg, env), env) != "production":
        ec = env_cfg(cfg, env)
        envs = [
            ec["wrangler_env"],
            *(x.get("wrangler_env", "") for x in ec.get("extra_workers") or []),
        ]
    diffs = env_differences(data, envs)
    problems: list[str] = []
    warnings: list[str] = []
    listed: set[tuple[str, str, str]] = set()
    for kind, name, on, reason, source in rows:
        if kind not in PARITY_KINDS or not on:
            problems.append(
                f"entry {name}: kind must be one of {', '.join(PARITY_KINDS)} and envs not empty"
            )
        if not reason or not source:
            problems.append(
                f"entry {kind} {name} has no {'source' if reason else 'reason'}"
            )
        keys = {(kind, name, e) for e in on if envs is None or e in envs}
        problems += [
            f"{k} {n} is listed twice for {e}" for k, n, e in sorted(keys & listed)
        ]
        listed |= keys
        if reason == UNEXPLAINED and keys:
            warnings.append(
                f"{UNEXPLAINED} {kind} {name} ({', '.join(sorted(k[2] for k in keys))})"
            )
    problems += [
        f"unlisted difference: {k} {n} ({e} vs production)"
        for k, n, e in sorted(diffs - listed)
    ]
    problems += [
        f"stale entry: {k} {n} no longer differs on {e}"
        for k, n, e in sorted(listed - diffs)
    ]
    return problems, warnings, ""


# ── Staging board proxy (GAP 1): Pages sends exactly the production-routed paths to the staging Worker ──────

PAGES_PROXY_REL = "execution/gtm_client_workflows/greenjobs_redesign/deploy/pages_proxy/_worker.js"  # payload (artifact input)
PAGES_PROXY_BINDING = "GJ_WORKER"


def production_route_paths(data: dict[str, Any], site: str) -> list[str]:
    """Path parts of [env.production] routes on `site`'s hosts (HOST_SITE_MAP), in file order, without the apex
    catch-all "/*" (that one only redirects to the canonical host). The staging Pages proxy routes exactly these.
    """
    prod = (data.get("env") or {}).get("production") or {}
    hmap = json.loads((prod.get("vars") or {}).get("HOST_SITE_MAP") or "{}")
    paths: list[str] = []
    for r in prod.get("routes") or []:
        host, _, rest = str(r.get("pattern", "")).partition("/")
        p = "/" + rest
        if hmap.get(host) == site and p != "/*" and p not in paths:
            paths.append(p)
    return paths


def pages_routes_json(data: dict[str, Any], site: str) -> dict[str, Any]:
    """Pages _routes.json: include = the production-routed paths. Nothing is excluded: the Worker's own request for a
    static page (x-gj-fallback) is answered by the proxy from the project's static files (pages_proxy/_worker.js),
    as the Pages origin answers it in production, so the static overviews no longer loop.
    """
    inc = production_route_paths(data, site)
    # Pages refuses overlapping rules: a path already covered by a broader splat (/ie/* covers /ie/jobs*) is dropped
    inc = [
        p
        for p in inc
        if not any(q != p and q.endswith("*") and p.startswith(q[:-1]) for q in inc)
    ]
    if not inc or len(inc) > 90:  # floor and ceiling (Pages allows 100 rules in all)
        raise GateError(
            f"board proxy {site}: {len(inc)} production route paths (want 1..90)"
        )
    return {
        "version": 1,
        "include": inc,
        "exclude": [],
    }


# ── SQL and migrations ─────────────────────────────────────────────────────

_DESTRUCTIVE = re.compile(
    r"\b(DROP\s+(TABLE|INDEX|VIEW|TRIGGER)|DELETE\s+FROM|TRUNCATE|ALTER\s+TABLE\s+\S+\s+(DROP|RENAME))\b",
    re.IGNORECASE,
)


def strip_sql_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", sql)


def destructive_statements(sql: str) -> list[str]:
    """Statements that can lose data (drop, delete, truncate, rename). Comments are ignored."""
    stmts = [s.strip() for s in strip_sql_comments(sql).split(";") if s.strip()]
    return [" ".join(s.split())[:120] for s in stmts if _DESTRUCTIVE.search(s)]


def migration_files(mdir: Path) -> list[str]:
    return sorted(p.name for p in Path(mdir).glob("*.sql"))


def migration_level(mdir: Path) -> str:
    files = migration_files(mdir)
    return files[-1] if files else "none"


def pending_from_list_output(output: str, files: list[str]) -> list[str]:
    """`wrangler d1 migrations list` prints only unapplied migrations; match them to repo files."""
    if re.search(r"no migrations to apply", output, re.IGNORECASE):
        return []
    return [f for f in files if f in output]


# ── wrangler output parsing ─────────────────────────────────────────────────


def parse_worker_version(output: str) -> str | None:
    m = re.search(r"Version ID:\s*(" + UUID + ")", output, re.IGNORECASE)
    return m.group(1) if m else None


def parse_deployment_status(output: str) -> str | None:
    """Version serving 100% from the wrangler "deployments status" output."""

    m = re.search(r"\(100%\)\s*(" + UUID + ")", output)
    if m:
        return m.group(1)
    ids = re.findall(UUID, output)
    return ids[0] if len(set(ids)) == 1 else None


# The CLI's `deployments status` on a Worker that does not exist yet (first production release) exits non-zero with the
# Cloudflare API error 10007 (workers.api.error.script_not_found), printed by wrangler 3/4 as
#   "This Worker does not exist on your account. [code: 10007]"
# Matched (case-insensitive): "[code: 10007]", "This Worker does not exist on your account",
# "workers.api.error.script_not_found". Any OTHER "[code: N]" in the same output (10000 auth, 9109 token, 971 rate
# limit, ...) means it is not a clean not-found, so the step still fails.
WORKER_NOT_FOUND = re.compile(
    r"\[code:\s*10007\]|this worker does not exist on your account|workers\.api\.error\.script_not_found",
    re.IGNORECASE,
)


def worker_not_found(output: str) -> bool:
    if not WORKER_NOT_FOUND.search(output or ""):
        return False
    return set(re.findall(r"\[code:\s*(\d+)\]", output)) <= {"10007"}


def parse_time_travel_bookmark(output: str) -> str | None:
    try:
        b = json.loads(output).get("bookmark")
        return b if isinstance(b, str) and b else None
    except (ValueError, AttributeError):
        m = re.search(r"bookmark[\"':\s]+([0-9a-f-]{20,})", output, re.IGNORECASE)
        return m.group(1) if m else None


# ── staging seed (public job data only) ────────────────────────────────────

SEED_TABLES = ("employers", "jobs", "job_facets")  # legacy INSERT OR IGNORE form; staging_seed.SEED_TABLES adds job_flags
_TAG = re.compile(r"<[^>]+>")


def _q(v: Any) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    # One statement per line is a seed invariant (assert_seed_safe parses by line): fold newlines.
    return "'" + " ".join(str(v).split()).replace("'", "''") + "'"


def _text(raw: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", raw or "")).split())


def _norm(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    s = re.sub(r"\b(ltd|limited|plc)\b", " ", s)
    return " ".join(s.split())


def build_seed_sql(env: str, sources: dict[str, Path], as_of: str) -> tuple[str, int]:
    """INSERT OR IGNORE rows for public jobs + employer names. Staging only; no contact or candidate fields.

    Every job is link-mode to its public listing URL, so no apply email is ever stored; timestamps are
    the fixed --as-of so a re-run produces byte-identical SQL (idempotent). Ids are the Strategies ids an
    import would write ('{site}:strat:<id>'), so the Worker serves them at /{site}/jobs/<id>/ like the static
    board; the advert's closing date is kept, so a closed advert is not live. Each job gets its job_facets row
    from job_classifier (taxonomy.json), exactly as strategies_import.py writes it (set_by 'import')."""
    if env != "staging":
        raise GateError(
            "seed-sql is staging-only: production data never comes from a seed"
        )
    lines = [
        "-- GreenJobs staging seed: public job data only (no candidates, applications or contacts)."
    ]
    pkg = _app_pkg()
    if pkg not in sys.path:
        sys.path.insert(0, pkg)
    import job_classifier as jc  # noqa: PLC0415  (build_site + taxonomy.json; staging seed only)

    tax = jc.canonical_taxonomy()
    jc.assert_canonical(tax)
    n = 0
    for site, path in sorted(sources.items()):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        fetched = jc.bs.parse_date(data.get("fetched")) or as_of[:10]
        cur_ok = {"ie": "EUR", "uk": "GBP"}[site]
        for j in data.get("jobs", []):
            title, loc = (
                str(j.get("title") or "").strip(),
                str(j.get("location") or "").strip(),
            )
            desc = _text(j.get("description_html") or j.get("summary") or "")[:20000]
            url = str(j.get("url") or "")
            jid = re.sub(r"[^A-Za-z0-9_-]", "", str(j.get("id") or ""))
            if not (
                jid
                and 3 <= len(title) <= 160
                and 1 <= len(loc) <= 120
                and len(desc) >= 20
                and url.startswith("https://")
            ):
                continue
            emp = str(j.get("employer") or "").strip()[:200]
            emp_id = (
                f"{site}:seed-emp-{_norm(emp).replace(' ', '-')[:80]}" if emp else None
            )
            if emp_id:
                lines.append(
                    "INSERT OR IGNORE INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) "
                    f"VALUES ({_q(emp_id)}, {_q(site)}, 'feed', {_q('seed-emp:' + _norm(emp))}, {_q(emp)}, {_q(_norm(emp))}, {_q(as_of)}, {_q(as_of)});"
                )
            smin, smax = j.get("salary_min"), j.get("salary_max")
            smin = smin if isinstance(smin, int) and smin >= 0 else None
            smax = smax if isinstance(smax, int) and smax >= 0 else None
            if smin is not None and smax is not None and smin > smax:
                smin = smax = None
            period = (
                j.get("period")
                if j.get("period") in ("year", "day", "hour", "month")
                else None
            )
            # The seed is the static board's snapshot (build_site normalise() today = the dataset's fetched date):
            # an advert already closed at the snapshot is not seeded; the rest stay open on staging, exactly as the
            # static board shows them (closing_at NULL; the snapshot's real closing dates are all in the past now).
            closing = jc.bs.parse_date(j.get("closing"))  # the data says dd/mm/yyyy; build_site's own parser
            if closing and closing < fetched:
                continue
            closing_at = None
            job_id = f"{site}:strat:{jid}" if jid.isdigit() else f"{site}:seed:{jid}"
            lines.append(
                "INSERT OR IGNORE INTO jobs (id, site, source, source_id, employer_id, title, location, region, job_type, "
                "sal_min, sal_max, currency, period, sal_text, sectors_json, summary, description, apply_mode, apply_email, "
                "apply_url, status, posted_at, closing_at, created_by, created_at, updated_at) VALUES ("
                f"{_q(job_id)}, {_q(site)}, 'feed', {_q('seed:' + jid)}, {_q(emp_id)}, {_q(title)}, {_q(loc)}, "
                f"{_q(j.get('region') or None)}, {_q(j.get('type') or None)}, {_q(smin)}, {_q(smax)}, "
                f"{_q(cur_ok if j.get('currency') == cur_ok else None)}, {_q(period)}, {_q(j.get('salary_text') or None)}, "
                f"{_q(json.dumps(j.get('sectors') or [], ensure_ascii=False))}, {_q(_text(j.get('summary') or '')[:300] or None)}, "
                f"{_q(desc)}, 'link', NULL, {_q(url[:2000])}, 'live', {_q(as_of)}, {_q(closing_at)}, 'staging-seed', {_q(as_of)}, {_q(as_of)});"
            )
            cls_in = {"title": title, "employer": emp, "location": loc, "region": j.get("region") or "",
                      "country": j.get("country") or "", "summary": j.get("summary") or "",
                      "description_html": j.get("description_html") or "", "job_type": j.get("type") or "",
                      "source_sectors": [str(x) for x in (j.get("sectors") or [])]}
            labels = [tax.canon(x) for x in cls_in["source_sectors"] if tax.canon(x)]
            hint = {"sectors": labels, "confidence": 1.0, "method": "source"} if labels else None
            c = jc.classify(cls_in, site, tax, hint=hint, require_frozen=False)
            f = jc.facet_row({**cls_in, "sal_min": smin, "sal_max": smax, "currency": cur_ok if j.get("currency") == cur_ok else None,
                              "period": period, "sal_text": j.get("salary_text") or ""}, site, c, "import")
            cols = ("job_id, sectors_json, regions_json, job_type, workplace, contract_json, loc_class, level, is_agency, "
                    "salary_display, unverified_cur, taxonomy_version, set_by, updated_at, search_text, source_sectors_json, "
                    "sector_confidence, sector_method")
            vals = ", ".join(_q(v) if not isinstance(v, float) else repr(v) for v in jc.facet_params(job_id, f, as_of))
            lines.append(f"INSERT OR IGNORE INTO job_facets ({cols}) VALUES ({vals});")
            n += 1
    sql = "\n".join(lines) + "\n"
    assert_seed_safe(sql)
    return sql, n


def _staging_seed_module() -> Any:
    pkg = _app_pkg()
    if pkg not in sys.path:
        sys.path.insert(0, pkg)
    import staging_seed  # noqa: PLC0415  (staging only: the seed file's own gate)

    return staging_seed


def _seed_job_apply(stmt: str) -> tuple[Any, Any, Any]:
    """(apply_mode, apply_email, apply_url) of one staging_seed.py jobs upsert, read by SQLite itself."""
    import sqlite3  # noqa: PLC0415

    m = re.match(r"INSERT INTO jobs \(([^)]*)\)", stmt)
    cols = [c.strip() for c in m.group(1).split(",")] if m else []
    if not {"id", "apply_mode", "apply_email", "apply_url"} <= set(cols):
        raise GateError("seed job row lacks its apply columns")
    c = sqlite3.connect(":memory:")
    try:
        # in-memory scratch table; cols come from our own seed file's INSERT header, checked above (no user input)
        c.execute(f"CREATE TABLE jobs ({', '.join(cols)}, UNIQUE (id))")  # nosemgrep
        c.execute(stmt)
        return c.execute("SELECT apply_mode, apply_email, apply_url FROM jobs").fetchone()
    except sqlite3.Error as e:
        raise GateError(f"seed job statement does not parse: {type(e).__name__}") from e
    finally:
        c.close()


def assert_seed_safe(sql: str) -> None:
    """Fail closed. Two seed forms are accepted, one statement per line ("--" lines are comments):
    - the legacy build_seed_sql file: INSERT OR IGNORE into the public tables, link-mode jobs, no apply_email;
    - the staging_seed.py file (what `stage` seeds since the 2026-11-20 eye review): upserts
      (INSERT ... ON CONFLICT DO UPDATE) into the public tables plus the one close scoped to earlier seed rows,
      checked by staging_seed.assert_seed_safe, and every job row stores no apply email and never links into the
      retired platform."""
    for stmt in (
        s.strip() for s in sql.splitlines() if s.strip() and not s.startswith("--")
    ):
        if not stmt.startswith("INSERT OR IGNORE INTO "):
            ss = _staging_seed_module()
            try:
                ss.assert_seed_safe(stmt + "\n")
            except ss.SeedError as e:
                raise GateError(str(e)) from e
            if stmt.startswith("INSERT INTO jobs "):
                mode, email, url = _seed_job_apply(stmt)
                if email is not None or mode not in ("link", "email"):
                    raise GateError("seed job must store no apply_email (link or email mode)")
                if mode == "link" and (not str(url or "").startswith("https://") or ss.bs.is_old_platform_url(url)):
                    raise GateError("seed job links into the retired platform or not https")
            continue
        m = re.match(r"INSERT OR IGNORE INTO (\w+) \(([^)]*)\) VALUES \(", stmt)
        if not m or m.group(1) not in SEED_TABLES or not stmt.endswith(");"):
            raise GateError(f"seed statement not allowed: {stmt[:80]}")
        if re.search(
            r"\b(contact_email|contact_name|phone|candidate\w*|application\w*)\b",
            m.group(2),
        ):
            raise GateError("seed touches a personal-data column")
        if m.group(1) == "jobs" and ", 'link', NULL, 'https://" not in stmt:
            raise GateError("seed job must be link-mode with no apply_email")


# ── ledger ───────────────────────────────────────────────────────────────────


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_record(env: str, sha: str, executed: bool) -> dict[str, Any]:
    return {
        "env": env,
        "sha": sha,
        "executed": executed,
        "started_at": utc_now(),
        "finished_at": None,
        "worker_version_id": None,
        "pages_deployments": {},
        "d1_migration_level": None,
        "previous": {
            "worker_version_id": None,
            "pages_deployments": {},
            "d1_bookmark": None,
        },
        "backup": None,
        "pending_migrations": [],
        "destructive_migrations": [],
        "smoke": {"status": "not_run"},
        "rollback": None,
        "status": "started",
        "run_url": os.environ.get("GITHUB_RUN_URL") or "",
    }


def append_ledger(ledger_dir: Path, event: str, record: dict[str, Any]) -> None:
    ledger_dir.mkdir(parents=True, exist_ok=True)
    row = {"event": event, "at": utc_now(), **record}
    with (ledger_dir / "ledger.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    tmp = ledger_dir / "deploy_record.json.tmp"
    tmp.write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    tmp.replace(ledger_dir / "deploy_record.json")
    (ledger_dir / "summary.md").write_text(summary_md(record), encoding="utf-8")


def append_ledger_row(ledger_dir: Path, event: str, fields: dict[str, Any]) -> None:
    """Append one row to ledger.jsonl only (no deploy_record rewrite). Used for the LKG ledger position (R3)."""
    ledger_dir.mkdir(parents=True, exist_ok=True)
    row = {"event": event, "at": utc_now(), **fields}
    with (ledger_dir / "ledger.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def read_ledger(ledger_dir: Path) -> list[dict[str, Any]]:
    p = ledger_dir / "ledger.jsonl"
    if not p.exists():
        return []
    return [
        json.loads(line)
        for line in p.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def last_good(rows: list[dict[str, Any]], env: str) -> dict[str, Any] | None:
    """Most recent executed deploy on env whose smoke passed and that was not rolled back."""
    for r in reversed(rows):
        if (
            r.get("env") == env
            and r.get("executed")
            and r.get("smoke", {}).get("status") == "pass"
            and not r.get("rollback")
            and not r.get("unroute")
        ):
            return r
    return None


def summary_md(r: dict[str, Any]) -> str:
    pages = (
        ", ".join(f"{k}={v}" for k, v in sorted(r.get("pages_deployments", {}).items()))
        or "-"
    )
    prev = r.get("previous") or {}
    prev_pages = (
        ", ".join(
            f"{k}={v}" for k, v in sorted((prev.get("pages_deployments") or {}).items())
        )
        or "-"
    )
    return (
        f"### GreenJobs deploy: {r.get('env')}\n\n| field | value |\n|---|---|\n"
        f"| sha | `{r.get('sha')}` |\n| executed | {r.get('executed')} |\n| status | {r.get('status')} |\n"
        f"| Worker version | {r.get('worker_version_id') or '-'} |\n| Pages deployments | {pages} |\n"
        f"| D1 migration level | {r.get('d1_migration_level') or '-'} |\n| smoke | {(r.get('smoke') or {}).get('status', 'not_run')} |\n"
        f"| previous Worker | {prev.get('worker_version_id') or '-'} |\n| previous Pages | {prev_pages} |\n"
        f"| backup | {(r.get('backup') or {}).get('object') or '-'} |\n| rollback | {(r.get('rollback') or {}).get('status') or '-'} |\n"
        + (
            f"| Gaia feed | {gf['source']} (generated {gf.get('generated')}"
            + (f", {gf['age_h']} h old, maximum {gf.get('max_age_h')} h" if gf.get("age_h") is not None else "")
            + ")"
            + (f": {gf['reason']}" if gf.get("reason") else "")
            + " |\n"
            if (gf := r.get("gaia_feed"))
            else ""
        )
        + (
            f"| extra Workers | {', '.join(f'{k}={v}' for k, v in sorted(xw.items()))} |\n"
            if (xw := r.get("extra_worker_versions"))
            else ""
        )
        + (
            f"| previous extra Workers | {', '.join(f'{k}={v}' for k, v in sorted(pxw.items()))} |\n"
            if (pxw := prev.get("extra_worker_versions"))
            else ""
        )
        + f"| started / finished | {r.get('started_at') or '-'} / {r.get('finished_at') or '-'} |\n"
    )


CI_WORKFLOW = "greenjobs_ci.yml"
CI_REPO_DEFAULT = "dmazumdar186/deb-antigravity-claude-workspace"


def github_ci_conclusion(sha: str) -> str | None:
    """Conclusion of the newest COMPLETED greenjobs-ci run for exactly `sha` (GitHub REST, read-only), or None when
    there is no such run. Needs GH_TOKEN or GITHUB_TOKEN (actions: read); a missing token or API error is a GateError."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        raise GateError("CI gate: GH_TOKEN/GITHUB_TOKEN is not set; cannot prove greenjobs-ci passed for this sha")
    repo = os.environ.get("GITHUB_REPOSITORY") or CI_REPO_DEFAULT
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/{CI_WORKFLOW}/runs"
        f"?head_sha={urllib.parse.quote(sha)}&status=completed&per_page=20"
    )
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "greenjobs-release/1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep: fixed api.github.com https URL
            runs = json.loads(resp.read().decode("utf-8")).get("workflow_runs") or []
    except Exception as exc:  # noqa: BLE001 - any failure to read CI is a refusal, never a pass
        raise GateError(f"CI gate: GitHub API read failed ({type(exc).__name__})") from exc
    runs = [r for r in runs if r.get("head_sha") == sha]
    if not runs:
        return None
    return max(runs, key=lambda r: r.get("created_at") or "").get("conclusion")


def verify_ci_green(sha: str, ci_conclusion: Callable[[str], str | None] | None = None) -> None:
    """C4 6 Dec: a direct check that greenjobs-ci concluded success for exactly this sha (not only transitively via
    cd-staging). The newest completed run decides, so a later failing re-run blocks the promote."""
    got = (ci_conclusion or github_ci_conclusion)(sha)
    if got != "success":
        raise GateError(f"CI gate: greenjobs-ci for {sha} is {got!r}; a successful run for this exact sha is required")


def verify_promotable(
    staging_record: dict[str, Any],
    sha: str,
    cfg: dict[str, Any] | None = None,
    accept_no_access: bool = False,
    operator_approval: str = "",
    ci_conclusion: Callable[[str], str | None] | None = None,
) -> None:
    """The exact sha must have a successful greenjobs-ci run and have been executed on a staging target with a passing
    smoke run: mode full, or full_no_access whose admin fail-closed probes passed, only with accept_no_access
    (--accept-no-access-staging) AND a named operator approval (--operator-approval), which the promote records."""
    cfg = cfg or load_config()
    verify_ci_green(sha, ci_conclusion)
    if staging_record.get("env") not in staging_envs(cfg):
        raise GateError("record is not a staging record")
    if staging_record.get("sha") != sha:
        raise GateError(f"staging record is for {staging_record.get('sha')}, not {sha}")
    if not staging_record.get("executed"):
        raise GateError("staging record is a dry run")
    smoke = staging_record.get("smoke") or {}
    if smoke.get("status") == "pass" and smoke.get("mode") == NO_ACCESS_MODE:
        if not accept_no_access:
            raise GateError(
                f"staging smoke for {sha} ran without Cloudflare Access ({NO_ACCESS_MODE}): the admin write flow was "
                "SKIPPED, not passed; promote it only with --accept-no-access-staging"
            )
        if not operator_approval.strip():
            raise GateError(
                f"staging smoke for {sha} ran in {NO_ACCESS_MODE}: --accept-no-access-staging also needs "
                "--operator-approval '<who: why>' (recorded in the production deploy record)"
            )
        if smoke.get("admin_fail_closed") != "pass":
            raise GateError(
                f"staging smoke for {sha} ({NO_ACCESS_MODE}) has no passing admin fail-closed probe "
                f"(admin_fail_closed={smoke.get('admin_fail_closed')!r})"
            )
        return
    if smoke.get("status") != "pass" or smoke.get("mode") != "full":
        raise GateError(
            f"staging smoke for {sha} is {smoke.get('status')!r} (mode {smoke.get('mode')!r}); a full pass is required"
        )
    if smoke.get("failed") or smoke.get("skipped"):
        raise GateError(
            f"staging smoke for {sha} has {len(smoke.get('failed') or [])} FAIL / {len(smoke.get('skipped') or [])} SKIP; "
            "a full pass needs 0 FAIL and 0 SKIP"
        )


# ── CI-only deploys + config preflight (operator 7 Dec) ─────────────────────

CI_REFS = re.compile(r"^refs/heads/(main|release/[A-Za-z0-9._/-]+)$")


def ci_deploy_problem(
    environ: dict[str, str] | Any,
    sha: str | None = None,
    main_sha: str | None = None,
    head_sha: str | None = None,
    clean: bool | None = None,
) -> str | None:
    """None when this process may run stage/promote --execute.

    Route 1: GitHub Actions (GITHUB_ACTIONS=true) on main or a release/* branch.
    Route 2 (operator 8 Dec, "option 2"): a Claude cloud session (CLAUDE_CODE_REMOTE=true), where the Cloudflare keys
    live, only for the exact commit at the tip of origin/main: --sha == origin/main (read live) == local HEAD, with no
    tracked-file edits. That keeps failure (a) of 7 Dec (a stale branch's sha deployed by hand) impossible.
    Anything else (a laptop terminal, another branch, a dirty tree, an old sha) is refused."""
    # A Claude cloud session always takes route 2, even if GITHUB_ACTIONS=true is set in its shell (audit 8 Dec:
    # otherwise exporting GITHUB_ACTIONS/GITHUB_REF would skip the origin/main checks).
    if (environ.get("GITHUB_ACTIONS") or "") == "true" and (environ.get("CLAUDE_CODE_REMOTE") or "") != "true":
        ref = environ.get("GITHUB_REF") or ""
        if not CI_REFS.match(ref):
            return f"--execute runs only from main or a release/* branch (GITHUB_REF={ref or '<unset>'})"
        return None
    if (environ.get("CLAUDE_CODE_REMOTE") or "") == "true":
        if not sha or not main_sha:
            return "cloud deploy needs --sha and a live read of origin/main (git ls-remote failed?)"
        if sha != main_sha:
            return f"cloud deploy only ships the tip of origin/main ({main_sha[:12]}), not {sha[:12]}"
        if head_sha != main_sha:
            return f"local HEAD ({(head_sha or '<unknown>')[:12]}) is not origin/main ({main_sha[:12]}): pull first"
        if clean is not True:
            return "cloud deploy refused: tracked files have uncommitted edits"
        return None
    return (
        "--execute runs only in GitHub Actions (main or release/*) or a Claude cloud session on origin/main's tip. "
        "Drop --execute for a local dry run."
    )


def _cloud_origin_facts() -> tuple[str | None, str | None, bool | None]:
    """(origin/main sha read live, local HEAD sha, tracked tree clean). Any git failure gives None (fails closed)."""
    def run(*cmd: str) -> str | None:
        try:
            r = subprocess.run(
                ["git", *cmd], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60
            )
        except (OSError, subprocess.SubprocessError) as e:
            print(f"git {cmd[0]} failed: {e}", file=sys.stderr)
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    remote = run("ls-remote", "origin", "refs/heads/main")
    main_sha = remote.split()[0] if remote else None
    head = run("rev-parse", "HEAD")
    status = run("status", "--porcelain", "--untracked-files=no")
    return main_sha, head, (status == "" if status is not None else None)


def _token_ids(raw: Any) -> list[str]:
    return [x.strip() for x in str(raw or "").split(",") if x.strip()]


def _suffix(client_id: str) -> str:
    """Last 7 chars of a client id (before .access): enough to tell tokens apart, never the whole id."""
    return "…" + client_id.removesuffix(".access")[-7:]


def required_secret_names(ec: dict[str, Any], env: str, canary: bool = False) -> list[str]:
    """Env var NAMES a --execute deploy + its smoke need for this environment (values are never read here)."""
    names = [ec["api_token_env"], ec["account_id_env"]]
    if env_kind(ec, env) == "staging" and ec.get("smoke_mode") == "full":
        names += ["GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", "GREENJOBS_SMOKE_BUILD_TOKEN"]
    elif env_kind(ec, env) == "staging":
        names += ["GREENJOBS_SMOKE_BUILD_TOKEN"]
    elif canary:
        names += ["GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"]
    return names


def config_preflight(
    cfg: dict[str, Any],
    env: str,
    environ: dict[str, str] | Any,
    toml_path: Path | None = None,
    canary: bool = False,
) -> list[str]:
    """Offline checks before any deploy (failure (e) of 7 Dec: the smoke's Access token did not match the staging-gj
    Access policy and nothing checked it). Reads only repo config and env var presence; prints no value:
    1. wrangler.toml [env.<env>] vs environments.json (check_wrangler_toml);
    2. every required secret name is set (names only);
    3. where the Worker lists ACCESS_SERVICE_TOKEN_IDS and the smoke uses a service token, the smoke's client id is
       one of them (compared whole, reported by its last 7 chars)."""
    ec = env_cfg(cfg, env)
    probs = [f"wrangler.toml: {p}" for p in check_wrangler_toml(cfg, env, toml_path)]
    missing = [n for n in required_secret_names(ec, env, canary) if not str(environ.get(n) or "").strip()]
    if missing:
        probs.append("required secrets not set (names): " + ", ".join(missing))
    p = toml_path or (payload_root() / cfg["worker_dir"] / "wrangler.toml")
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    uses_token = (env_kind(ec, env) == "staging" and ec.get("smoke_mode") == "full") or canary
    cid = str(environ.get("GREENJOBS_SMOKE_ACCESS_CLIENT_ID") or "").strip()
    if uses_token and cid:
        want = cid if cid.endswith(".access") else cid + ".access"
        wenvs = [ec["wrangler_env"]] + [xw["wrangler_env"] for xw in ec.get("extra_workers") or []]
        for we in wenvs:
            ids = _token_ids(((data.get("env", {}).get(we) or {}).get("vars") or {}).get("ACCESS_SERVICE_TOKEN_IDS"))
            if not ids:
                continue  # e.g. staging-uk: no Access in front of it; the primary carries the token
            if want not in ids:
                probs.append(
                    f"smoke Access client id {_suffix(want)} (GREENJOBS_SMOKE_ACCESS_CLIENT_ID) is not in "
                    f"[env.{we}] ACCESS_SERVICE_TOKEN_IDS ({', '.join(_suffix(i) for i in ids)}): the Access policy "
                    "would refuse the smoke; set the secret for this environment's service token"
                )
    return probs


# ── runner ──────────────────────────────────────────────────────────────────

Runner = Callable[[list[str], dict[str, str]], tuple[int, str]]


BUILD_ID_FILE = "gj-build.txt"  # build_site.BUILD_ID_FILE
SERVE_WAIT_S = 180
SERVE_POLL_S = 5

# rule A: the Worker's LIVE_SQL columns (platform_worker/src/routes/public.js) and liveWhere (src/live.js), read-only
LIVE_PAGE = 500
LIVE_MAX_PAGES = 40
LIVE_COLUMNS = (
    "j.id, j.title, e.name AS employer, j.location, j.region, j.job_type, j.sal_min, j.sal_max, j.currency, j.period, "
    "j.sal_text, j.sectors_json, j.posted_at, j.closing_at, j.created_at, j.summary, j.description, j.apply_mode, "
    "j.apply_url, COALESCE(pr.hide_contact, 0) AS hide_contact, f.regions_json AS regions_json, "
    "f.workplace AS f_workplace, f.loc_class AS f_loc"
)


def live_jobs_sql(site: str, at: str, after: str | None) -> str:
    """One page of the live set for `site` at instant `at` (ISO), ids after `after`. SELECT only."""
    if site not in ("ie", "uk"):
        raise GateError(f"live_jobs_sql: bad site {site!r}")
    p = _q(at)
    live = (
        f"j.status = 'live' AND (j.closing_at IS NULL OR CASE WHEN length(j.closing_at) <= 10 OR length({p}) <= 10 "
        f"THEN substr(j.closing_at, 1, 10) >= substr({p}, 1, 10) ELSE j.closing_at > {p} END)"
    )
    return (
        f"SELECT {LIVE_COLUMNS} FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id "
        f"LEFT JOIN job_promotions pr ON pr.job_id = j.id LEFT JOIN job_facets f ON f.job_id = j.id WHERE j.site = {_q(site)} AND {live}"
        + (f" AND j.id > {_q(after)}" if after else "")
        + f" ORDER BY j.id LIMIT {LIVE_PAGE}"
    )


def parse_d1_rows(output: str) -> list[dict[str, Any]] | None:
    """Rows of a `wrangler d1 execute --json` run (a list of {results, success}); None when unreadable."""
    m = re.search(r"^\[", output, re.M)  # the JSON array starts a line; wrangler ANSI warning lines start with ESC
    try:
        data = json.JSONDecoder().raw_decode(output[m.start():])[0] if m else None  # stderr may follow the array
    except ValueError:
        return None
    if not isinstance(data, list) or not data or not all(isinstance(x, dict) and x.get("success") is not False for x in data):
        return None
    rows = [r for x in data for r in (x.get("results") or []) if isinstance(r, dict)]
    return rows


def _build_site_module() -> Any:
    pkg = _app_pkg()
    if pkg not in sys.path:
        sys.path.insert(0, pkg)
    import build_site  # noqa: PLC0415  (rule A dataset conversion, one code path with the build)

    return build_site


def subprocess_runner(argv: list[str], env: dict[str, str]) -> tuple[int, str]:
    p = subprocess.run(
        argv,
        cwd=payload_root(),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    out = (p.stdout or "") + (p.stderr or "")
    for secret in (env.get("CLOUDFLARE_API_TOKEN"),):
        if secret:
            out = out.replace(secret, "***")
    sys.stdout.write(out[-4000:])
    return p.returncode, out


ApiCall = Callable[[str, str, str, str], dict[str, Any]]
HttpGet = Callable[[str], tuple[int, bytes]]


def urllib_get(url: str) -> tuple[int, bytes]:
    """Public GET (the deployed Worker's /api/stats): status and body; a network error is a step failure."""
    req = urllib.request.Request(url, headers={"User-Agent": "greenjobs-release/1"})
    try:
        # url = environments.json worker_urls (https, our config), never request input
        with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep
            return resp.status, resp.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (OSError, ValueError) as e:
        raise StepError(f"GET {url} failed: {type(e).__name__}") from e


def api_url(path: str, account: str) -> str:
    """Zone endpoints (/zones...) are not account-scoped; everything else lives under /accounts/{account}."""
    return f"{CF_API}{path}" if path.startswith("/zones") else f"{CF_API}/accounts/{account}{path}"


def urllib_api(
    method: str, path: str, token: str, account: str, body: dict[str, Any] | None = None
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        api_url(path, account),
        method=method,
        headers=headers,
        data=None if body is None else json.dumps(body).encode("utf-8"),
    )
    try:
        # host is the fixed CF_API (https://api.cloudflare.com); only the path varies
        with urllib.request.urlopen(req, timeout=30) as resp:  # nosemgrep
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:  # surfaced as a step failure, never swallowed
        raise StepError(
            f"Cloudflare API {method} {path} failed: {type(e).__name__}"
        ) from e


def _rel(p: Path) -> str:
    root = payload_root()
    return str(p.relative_to(root) if p.is_relative_to(root) else p)


GAIA_LAST_GOOD = "gaia_feed_last_good.json"
# A stored snapshot older than this no longer stands in for the feed: the stage step fails (28 Dec 2026).
GAIA_LAST_GOOD_MAX_AGE_H = 7 * 24


def gaia_feed_generated(path: Path) -> str | None:
    """The feed's 'generated' stamp when the file is a Gaia feed with at least one job, else None."""
    try:
        feed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(feed, dict) or not isinstance(feed.get("jobs"), list) or not feed["jobs"]:
        return None
    return str(feed.get("generated") or "unknown")


def gaia_snapshot_age_h(path: Path, now: dt.datetime | None = None) -> float | None:
    """Hours since the snapshot was FETCHED ('generated' is only the newest job's change date); None when it carries no
    readable fetched_at or one more than 5 minutes in the future."""
    try:
        at = dt.datetime.fromisoformat(str(json.loads(path.read_text(encoding="utf-8")).get("fetched_at")).replace("Z", "+00:00"))
        age = ((now or dt.datetime.now(dt.timezone.utc)) - at).total_seconds() / 3600
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return max(age, 0.0) if age >= -1 / 12 else None


# DECISION 4 (2026-12-11): files in the ledger dir that make a promotion recoverable.
INTENT_FILE = "promotion_intent.json"  # written before the first mutation; stage advances after each step
LKG_FILE = "lkg.json"  # the last-known-good release; written only on a verified commit
LOCK_FILE = "promote.lock.json"  # owner token + lease; one promote or recover at a time
LEASE_S = 1800
# "rolled_back": the automatic rollback restored the intent's exact LKG and reconciled lkg.json (D1/D2 fix, 15 Dec)
DONE_STAGES = ("committed", "recovered", "rolled_back")
# R7: commands that change production when run with --execute
PROD_MUTATING_CMDS = ("promote", "recover", "rollback", "bootstrap")


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json_file(path: Path) -> dict[str, Any] | None:
    """None when absent. An unreadable file is loud (GateError), never treated as absent."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GateError(
            f"{path.name} is unreadable ({exc}); inspect it by hand before any promote or recover"
        ) from exc
    if not isinstance(data, dict):
        raise GateError(
            f"{path.name} is not a JSON object; inspect it by hand before any promote or recover"
        )
    return data


def restore_bytes(path: Path, before: bytes | None) -> None:
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(before)


def lkg_targets(worker: Any, pages: Any, extra: Any) -> dict[str, Any]:
    """The live state an LKG names: what a rollback must restore."""
    return {
        "worker_version_id": worker,
        "pages_deployments": dict(pages or {}),
        "extra_worker_versions": dict(extra or {}),
    }


class Release:
    """One release run. dry-run prints every command; --execute runs them in order and stops at the first failure."""

    def __init__(
        self,
        cfg: dict[str, Any],
        env: str,
        sha: str,
        ledger_dir: Path,
        execute: bool,
        runner: Runner = subprocess_runner,
        api: ApiCall = urllib_api,
        workdir: Path | None = None,
        http_get: HttpGet = urllib_get,
        environ: dict[str, str] | None = None,
        run_id: str = "",
    ) -> None:
        self.cfg, self.env, self.sha, self.execute = cfg, env, sha, execute
        self.run_id = run_id or uuid.uuid4().hex
        self.intent: dict[str, Any] | None = None
        self.ec = env_cfg(cfg, env)
        self.kind = env_kind(self.ec, env)
        self.ledger_dir = ledger_dir
        self.runner, self.api, self.http_get = runner, api, http_get
        # Scratch for payload scripts (gaia feed, staging seed, site builds) lives under the PAYLOAD checkout: those
        # scripts confine --out to their own repo's .tmp/deliverables (15 Dec staging run 49531838124 refused _gate/.tmp).
        self.workdir = workdir or (payload_root() / ".tmp" / "greenjobs_release" / env)
        self.environ = dict(os.environ) if environ is None else dict(environ)
        # H14: taken out of the environment every child process gets; only deploy_worker hands it to wrangler
        self.new_build_token = self.environ.pop("GREENJOBS_NEW_BUILD_TOKEN", "")
        if (
            environ is None
        ):  # a real run: helpers started with os.environ (the ledger CLI, git) must not get it either
            os.environ.pop("GREENJOBS_NEW_BUILD_TOKEN", None)
        self.record = new_record(env, sha, execute)
        self.log: list[str] = []
        self.sleep: Callable[[float], None] = (
            time.sleep
        )  # tests inject a fake clock (wait_served)
        self.lock_token: str | None = (
            None  # set while this run holds the promote lock (R2 fencing)
        )
        self.lock_generation = 0

    # -- plumbing
    def _child_env(self) -> dict[str, str]:
        e = dict(self.environ)
        token = e.get(self.ec["api_token_env"], "")
        account = e.get(self.ec["account_id_env"], "")
        if token:
            e["CLOUDFLARE_API_TOKEN"] = token
        if account:
            e["CLOUDFLARE_ACCOUNT_ID"] = account
        return e

    def preflight(self) -> None:
        problems = check_wrangler_toml(self.cfg, self.env)
        if problems:
            raise GateError("wrangler.toml: " + "; ".join(problems))
        if self.new_build_token and self.kind != "production":
            raise GateError(
                "GREENJOBS_NEW_BUILD_TOKEN is for production only; staging keeps its known BUILD_TOKEN"
            )
        if self.new_build_token and not re.fullmatch(
            r"[A-Za-z0-9_-]{32,128}", self.new_build_token
        ):
            raise GateError(
                "GREENJOBS_NEW_BUILD_TOKEN must be 32 to 128 letters, digits, - or _ (value not shown)"
            )
        if not self.execute:
            return
        if self.environ.get("GREENJOBS_RELEASE_TARGET") != self.env:
            raise GateError(
                f"--execute needs GREENJOBS_RELEASE_TARGET={self.env} (guard against a live run by accident)"
            )
        ph = placeholders(self.ec)
        toml = tomllib.loads(
            (payload_root() / self.cfg["worker_dir"] / "wrangler.toml").read_text(
                encoding="utf-8"
            )
        )
        for d in [d for e in self.wrangler_envs() for d in toml["env"][e].get("d1_databases", [])]:
            if "REPLACE_" in str(d.get("database_id", "")):
                ph.append(
                    f"wrangler.toml env.{self.env} database_id={d.get('database_id')}"
                )
        if ph:
            raise GateError("unresolved placeholders: " + ", ".join(ph))
        for var in (self.ec["api_token_env"], self.ec["account_id_env"]):
            if not self.environ.get(var):
                raise GateError(f"{var} is not set")
        pin = self.ec.get("account_id")
        if pin and self.environ.get(self.ec["account_id_env"]) != pin:
            raise GateError(
                f"{self.ec['account_id_env']} is not the account {self.env} is pinned to (environments.json account_id)"
            )

    def run_status(self, desc: str, argv: list[str]) -> tuple[int, str]:
        """Print and (with --execute) run argv; the caller judges the exit code."""
        line = " ".join(shlex.quote(a) for a in argv)
        self.log.append(line)
        print(f"[{self.env}] {desc}\n  $ {line}")
        if not self.execute:
            return 0, DRY
        return self.runner(argv, self._child_env())

    def run(self, desc: str, argv: list[str]) -> str:
        code, out = self.run_status(desc, argv)
        if code != 0:
            raise StepError(f"{desc} failed (exit {code})")
        return out

    def previous_version(self, desc: str, wrangler_env: str | None = None) -> tuple[str | None, bool]:
        """(version serving 100%, first_deploy). A Worker that does not exist yet is (None, True); any other
        failure of the deployments-status call stops the run."""
        code, out = self.run_status(desc, self.wr("deployments", "status", wrangler_env=wrangler_env))
        if not self.execute:
            return DRY, False
        if code == 0:
            return parse_deployment_status(out), False
        if worker_not_found(out):
            print(f"[{self.env}] {desc}: the Worker does not exist yet -> first deploy, no previous version")
            return None, True
        raise StepError(f"{desc} failed (exit {code})")

    def call_api(
        self, desc: str, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        tok, acct = f"${self.ec['api_token_env']}", f"${self.ec['account_id_env']}"
        data = (
            ""
            if body is None
            else f" -H 'Content-Type: application/json' -d {shlex.quote(json.dumps(body))}"
        )
        line = f'curl -fsS -X {method} -H "Authorization: Bearer {tok}"{data} {api_url(path, acct)}'
        self.log.append(line)
        print(f"[{self.env}] {desc}\n  $ {line}")
        if not self.execute:
            return {
                "success": True,
                "result": [{"id": DRY}] if method == "GET" else {"id": DRY},
            }
        creds = (
            self.environ.get(self.ec["api_token_env"], ""),
            self.environ.get(self.ec["account_id_env"], ""),
        )
        res = (
            self.api(method, path, *creds)
            if body is None
            else self.api(method, path, *creds, body)
        )
        if not res.get("success"):
            raise StepError(f"{desc}: API answered success=false")
        return res

    def wr(self, *args: str, wrangler_env: str | None = None) -> list[str]:
        return [
            *WRANGLER,
            *args,
            "--config",
            f"{self.cfg['worker_dir']}/wrangler.toml",
            "--env",
            wrangler_env or self.ec["wrangler_env"],
        ]

    def wrangler_envs(self) -> list[str]:
        return [self.ec["wrangler_env"], *(x["wrangler_env"] for x in self.ec.get("extra_workers") or [])]

    def serving_pages_deployment(self, project: str) -> str | None:
        """The deployment the production domain SERVES (the project's canonical_deployment). P0 4 Dec: after a
        rollback the newest deployment is not the serving one, so a rollback target is never read from the newest."""
        res = self.call_api(f"serving (canonical) deployment of {project}", "GET", f"/pages/projects/{project}")
        if not self.execute:
            return DRY
        dep = (res.get("result") or {}).get("canonical_deployment") or {}
        return dep.get("id") if isinstance(dep, dict) else None

    # -- steps
    def apply_schema_and_migrations(self) -> None:
        mdir = payload_root() / self.cfg["migrations_dir"]
        self.run(
            "D1 schema (idempotent CREATE IF NOT EXISTS)",
            self.wr(
                "d1", "execute", self.ec["d1"], "--remote", "--file", self.cfg["schema"]
            ),
        )
        self.run(
            "D1 migrations (wrangler tracks applied files; each file is idempotent)",
            self.wr("d1", "migrations", "apply", self.ec["d1"], "--remote"),
        )
        self.record["d1_migration_level"] = migration_level(mdir)

    def seed(self) -> None:
        """Staging only: the current public Gaia jobs (gaia_feed_sync --no-jev: public read, no Jev, no spend) plus
        the re-based September test data, normalised ONCE by staging_seed.py into seed.sql (D1) and data/{ie,uk}.json
        (the static boards; deploy_boards passes --data-dir + --today), so D1 and the boards hold the same set
        (eye review 2026-11-20 B1-B3, M1, M4, M6; STAGING_FLAGS_NOTE.md section 2). Never seed without rebuilding."""
        if not self.ec.get("seed_public_jobs"):
            return
        if self.kind != "staging":
            raise GateError("the seed is staging-only: production data never comes from a seed")
        tool = "execution/gtm_client_workflows/greenjobs_redesign"
        feed_dir, seed_dir = self.workdir / "gaia_feed", self.workdir / "staging_seed"
        self.seed_date = self.environ.get("GREENJOBS_SEED_DATE") or utc_now()[:10]
        dt.date.fromisoformat(self.seed_date)  # a bad override fails here, before anything runs
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.fetch_gaia_feed(tool, feed_dir)
        self.run(
            f"staging seed set for {self.seed_date}: seed.sql + data/{{ie,uk}}.json from one normalised set",
            ["python3", f"{tool}/staging_seed.py", "--env", "staging", "--seed-date", self.seed_date,
             "--gaia-feed", _rel(feed_dir / "feed.json"), "--out", _rel(seed_dir)],
        )
        f = seed_dir / "seed.sql"
        self.seed_data_dir = seed_dir / "data"
        if self.execute:
            if not f.is_file() or not all((self.seed_data_dir / f"{s}.json").is_file() for s in ("ie", "uk")):
                raise StepError("staging_seed.py wrote no seed.sql / data/{ie,uk}.json")
            assert_seed_safe(f.read_text(encoding="utf-8"))
            try:
                manifest = json.loads((seed_dir / "manifest.json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise StepError(f"staging_seed manifest unreadable: {type(e).__name__}") from e
            if manifest.get("env") != "staging" or manifest.get("seed_date") != self.seed_date:
                raise StepError("staging_seed manifest is not this run's staging seed")
            self.record["seed"] = {"seed_date": self.seed_date, "counts": manifest.get("counts")}
        self.run(
            "D1 staging seed (upserts; closes earlier seed rows no longer in the set)",
            self.wr("d1", "execute", self.ec["d1"], "--remote", "--file", _rel(f)),
        )

    ACCOUNT_SMOKE_FIXTURE = "tests/greenjobs_redesign/fixtures/strategies/accounts_smoke/ie_registration.csv"

    def seed_accounts(self) -> None:
        """Staging only: the synthetic smoke account (one fake candidate on example.com, REAL registration header row)
        through the REAL accounts importer (accounts_import.py) into the staging D1, so the smoke signs in, saves a job
        and applies with a stored CV exactly as an imported holder will. Never real candidate data: the fixture is in
        tests/**/fixtures/ and every address in the emitted SQL must be @example.com (else the step stops)."""
        if not self.ec.get("seed_public_jobs"):
            return
        if self.kind != "staging":
            raise GateError("the account smoke fixture is staging-only")
        sys.path.insert(0, str(payload_root() / "execution/gtm_client_workflows/greenjobs_redesign"))
        import accounts_import  # noqa: PLC0415

        self.workdir.mkdir(parents=True, exist_ok=True)
        out = self.workdir / "accounts_smoke.sql"
        code, summary = accounts_import.run(["--site", "ie", "--registration-csv", str(payload_root() / self.ACCOUNT_SMOKE_FIXTURE), "--emit-sql", str(out)])
        if code != 0 or not out.is_file():
            raise StepError(f"accounts smoke fixture import failed (exit {code})")
        emails = set(re.findall(r"'([^'\s]+@[^'\s]+)'", out.read_text(encoding="utf-8")))
        if not emails or any(not e.endswith("@example.com") for e in emails):
            raise StepError("accounts smoke fixture holds a non-synthetic address: refusing to seed staging")
        self.record["account_smoke_fixture"] = {"accounts": summary.get("accounts")}
        self.run(
            "D1 staging: synthetic smoke account via the accounts importer (idempotent)",
            self.wr("d1", "execute", self.ec["d1"], "--remote", "--file", _rel(out)),
        )

    def fetch_gaia_feed(self, tool: str, feed_dir: Path) -> None:
        """The current Gaia feed, or the LAST GOOD snapshot when the fetch fails (e.g. gaiatalent.com answering 522):
        the staging seed does not stop on a third party's outage, and never pretends either. Each good fetch is stored in
        {ledger_dir}/gaia_feed_last_good.json with its env and fetched_at; greenjobs_cd_staging.yml keeps that file in R2
        between runs (a CI runner starts empty). A fallback states its age in the log, in record["gaia_feed"] and in
        summary.md. No snapshot, one without a fetch time, or one older than GAIA_LAST_GOOD_MAX_AGE_H: fails loud."""
        feed_json, last_good = feed_dir / "feed.json", self.ledger_dir / GAIA_LAST_GOOD
        desc = "current public Gaia Talent jobs (public read; no Jev, no spend)"
        try:
            self.run(desc, ["python3", f"{tool}/gaia_feed_sync.py", "--no-jev", "--out", _rel(feed_dir)])
            if self.execute:
                gen = gaia_feed_generated(feed_json)
                if gen is None:
                    raise StepError("gaia_feed_sync wrote no jobs to feed.json")
                self.ledger_dir.mkdir(parents=True, exist_ok=True)
                snap = {**json.loads(feed_json.read_text(encoding="utf-8")), "env": self.env, "fetched_at": utc_now()}
                last_good.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
                self.record["gaia_feed"] = {"source": "live", "generated": gen}
        except StepError as e:
            if not self.execute:
                raise
            gen = gaia_feed_generated(last_good)
            if gen is None:
                raise StepError(f"{e}; and no last good Gaia feed snapshot at {_rel(last_good)}") from e
            age = gaia_snapshot_age_h(last_good)
            if age is None:
                raise StepError(f"{e}; and the last good Gaia feed snapshot has no usable fetch time: not used") from e
            if age > GAIA_LAST_GOOD_MAX_AGE_H:
                raise StepError(f"{e}; and the last good Gaia feed snapshot is {age:.1f} h old (maximum "
                                f"{GAIA_LAST_GOOD_MAX_AGE_H} h): not used") from e
            snap = json.loads(last_good.read_text(encoding="utf-8"))
            fetched = snap.pop("fetched_at")
            snap.pop("env", None)
            feed_dir.mkdir(parents=True, exist_ok=True)
            feed_json.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
            self.record["gaia_feed"] = {"source": "last_good_snapshot", "generated": gen, "fetched_at": fetched,
                                        "age_h": round(age, 1), "max_age_h": GAIA_LAST_GOOD_MAX_AGE_H, "reason": str(e)[:200]}
            print(f"[{self.env}] WARNING Gaia feed fetch failed ({e}); seeding from the last good snapshot, "
                  f"{age:.1f} h old (fetched {fetched}, generated {gen}, maximum {GAIA_LAST_GOOD_MAX_AGE_H} h)")

    @contextlib.contextmanager
    def build_token_args(self) -> Iterator[list[str]]:
        """H14: wrangler arguments that put the new BUILD_TOKEN into the very version this deploy makes. A separate
        `secret put` would make a second version that lkg.json does not name (R4 then refuses the next promote).
        Secrets the file does not name are kept. The value goes through a 0600 file, never argv, log or record.
        """
        if not self.new_build_token:
            yield []
            return
        print(
            f"[{self.env}] this deploy replaces the Worker secret BUILD_TOKEN (value not shown)"
        )
        if not self.execute:
            yield ["--secrets-file", "<temporary 0600 file>"]
            return
        fd, name = tempfile.mkstemp(
            prefix="gj-secrets-", suffix=".json"
        )  # mkstemp: 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"BUILD_TOKEN": self.new_build_token}, fh)
            yield ["--secrets-file", name]
        finally:
            Path(name).unlink(missing_ok=True)

    def deploy_worker(self) -> None:
        # RELEASE_SHA: GET /api/health reports which commit is serving (smoke and humans compare it to the sha)
        with self.build_token_args() as secret_args:
            out = self.run(
                f"Worker deploy -> {self.ec['worker']}",
                self.wr("deploy", "--var", f"RELEASE_SHA:{self.sha}", *secret_args),
            )
        vid = DRY if not self.execute else parse_worker_version(out)
        if not vid:
            raise StepError(
                "could not read the new Worker version id from wrangler output"
            )
        self.record["worker_version_id"] = vid
        for xw in self.ec.get("extra_workers") or []:
            out = self.run(
                f"Worker deploy -> {xw['worker']} (site {xw['site']}, same D1)",
                self.wr("deploy", "--var", f"RELEASE_SHA:{self.sha}", wrangler_env=xw["wrangler_env"]),
            )
            xid = DRY if not self.execute else parse_worker_version(out)
            if not xid:
                raise StepError(f"could not read the {xw['worker']} version id from wrangler output")
            self.record.setdefault("extra_worker_versions", {})[xw["worker"]] = xid

    def fetch_board_stats(self) -> dict[str, Path]:
        """Staging (board_stats_from_api): GET each edition's /api/stats from the just-deployed Worker, so the
        board build writes its data-stat figure slots with the values the live scripts would show (the static
        board's own dataset is a snapshot; D1 is the truth). The smoke then compares every marked figure with
        /api/stats again. Returns {edition: stats file}; {} when the environment does not opt in."""
        if not self.ec.get("board_stats_from_api"):
            return {}
        self.workdir.mkdir(parents=True, exist_ok=True)
        files: dict[str, Path] = {}
        for site in sorted(self.ec["pages"]):
            # B5.3: production reads its own public origin (stats_base: www, where /api/* is routed to the Worker),
            # so the static <title> and figure slots never keep a build-time count (raw HTML said 168 live, list 106).
            base = ((self.ec.get("stats_base") or {}).get(site) or (self.ec.get("api_base") or {}).get(site)
                    or self.ec["worker_urls"].get(site) or "").rstrip("/")
            if not base.startswith("https://"):
                raise GateError(f"board_stats_from_api: no https Worker origin for {site}")
            url = f"{base}/api/stats?site={site}"
            f = self.workdir / f"stats-{site}.json"
            print(f"[{self.env}] live figures for the {site} board build\n  $ GET {url} -> {f.name}")
            self.log.append(f"GET {url}")
            files[site] = f
            if not self.execute:
                continue
            status, body = self.http_get(url)
            try:
                stats = json.loads(body.decode("utf-8")) if status == 200 else None
            except ValueError:
                stats = None
            if not (isinstance(stats, dict) and stats.get("site") == site and isinstance(stats.get("live_jobs"), int)
                    and isinstance(stats.get("kpis"), dict) and isinstance(stats.get("salary"), dict)):
                raise StepError(f"/api/stats?site={site} answered HTTP {status} without a usable stats body")
            # B5.4 review (3 Dec): a 0 / tiny count would be baked into the static <title> ("0 live"). Floor it.
            floor = int(self.ec.get("live_jobs_floor", LIVE_JOBS_FLOOR))
            live = stats["live_jobs"]
            if isinstance(live, bool) or live < floor:
                raise GateError(f"/api/stats?site={site} live_jobs={live!r} is below the floor {floor}: board build aborted")
            f.write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")
        return files

    def fetch_board_latest(self) -> dict[str, Path]:
        """Rule A (client 3 Dec: a closed job never shows): GET each edition's /api/jobs?site=ED&limit=8 (the live
        export, newest first) from the same origin as the stats, so the home "Latest roles" are live jobs, never the
        board's snapshot. Fails loud (no usable body = no board build). {} when the env does not opt in."""
        if not self.ec.get("board_stats_from_api"):
            return {}
        self.workdir.mkdir(parents=True, exist_ok=True)
        files: dict[str, Path] = {}
        for site in sorted(self.ec["pages"]):
            base = ((self.ec.get("stats_base") or {}).get(site) or (self.ec.get("api_base") or {}).get(site)
                    or self.ec["worker_urls"].get(site) or "").rstrip("/")
            if not base.startswith("https://"):
                raise GateError(f"board_latest_from_api: no https Worker origin for {site}")
            url = f"{base}/api/jobs?site={site}&limit=8"
            f = self.workdir / f"latest-{site}.json"
            print(f"[{self.env}] live latest roles for the {site} home\n  $ GET {url} -> {f.name}")
            self.log.append(f"GET {url}")
            files[site] = f
            if not self.execute:
                continue
            status, body = self.http_get(url)
            try:
                data = json.loads(body.decode("utf-8")) if status == 200 else None
            except ValueError:
                data = None
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not (isinstance(jobs, list) and jobs and all(isinstance(j, dict) and str(j.get("id", "")).startswith(f"{site}:") for j in jobs)):
                raise StepError(f"/api/jobs?site={site}&limit=8 answered HTTP {status} without a usable jobs list")
            f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return files

    def fetch_live_dataset(self, stats: dict[str, Path]) -> Path:
        """Rule A (operator 4 Dec): the board build's ONLY job source is the live D1 set the Worker serves. Read-only
        SELECT with the Worker's LIVE_SQL columns and live predicate (routes/public.js, live.js liveWhere), keyset-paged
        by id (LIVE_PAGE rows, ceiling LIVE_MAX_PAGES). Writes {workdir}/live_data/{ie,uk}.json (build_site.d1_dataset:
        live rows + the snapshot's non-job metadata). Fails loud on a failed read, 0 rows or < 50% of /api/stats."""
        bs = _build_site_module()
        out_dir = self.workdir / "live_data"
        self.live_today = utc_now()[:10]
        at = utc_now()
        for site in ("ie", "uk"):
            rows: list[dict[str, Any]] = []
            after: str | None = None
            for _page in range(LIVE_MAX_PAGES):
                sql = live_jobs_sql(site, at, after)
                code, out = self.run_status(
                    f"live D1 jobs for {site} (read-only SELECT, page {_page + 1})",
                    self.wr("d1", "execute", self.ec["d1"], "--remote", "--json", "--command", sql),
                )
                if not self.execute:
                    break
                if code != 0:
                    raise StepError(f"live D1 read for {site} failed (exit {code})")
                batch = parse_d1_rows(out)
                if batch is None:
                    raise StepError(f"live D1 read for {site}: unreadable wrangler output")
                rows += batch
                if len(batch) < LIVE_PAGE:
                    break
                after = str(batch[-1]["id"])
            else:
                raise StepError(
                    f"live D1 read for {site}: more than {LIVE_MAX_PAGES * LIVE_PAGE} rows (ceiling)"
                )
            if not self.execute:
                continue
            st = json.loads(stats[site].read_text(encoding="utf-8")) if site in stats else None
            problem = bs.live_floor_problem(site, len(rows), st)
            if problem:
                raise StepError(problem)
            meta = json.loads((payload_root() / "deliverables" / bs.PROJECT / "src" / "data" / f"{site}.json").read_text(encoding="utf-8"))
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{site}.json").write_text(
                json.dumps(bs.d1_dataset(rows, site, meta, self.live_today), ensure_ascii=False), encoding="utf-8"
            )
            self.record.setdefault("live_jobs", {})[site] = len(rows)
            print(f"[{self.env}] live D1 jobs {site}: {len(rows)}")
        return out_dir

    def served_origin(self, site: str) -> str:
        """The origin visitors reach for this board (production: www, smoke_origins; else board_urls)."""
        so = ((self.ec.get("smoke_origins") or {}).get("board_urls") or {}).get(site)
        return str(so or self.ec["board_urls"][site]).rstrip("/")

    def wait_served(self, site: str, build_id: str) -> None:
        """Operator 4 Dec: after a Pages deploy, wait (up to SERVE_WAIT_S) until the domain serves THIS build's
        /gj-build.txt id before anything (the smoke) reads it; still the old build after that = a failed step."""
        url = f"{self.served_origin(site)}/{BUILD_ID_FILE}"
        print(f"[{self.env}] wait until {url} serves {build_id} (up to {SERVE_WAIT_S}s)")
        self.log.append(f"WAIT {url} == {build_id}")
        if not self.execute:
            return
        waited, seen = 0, ""
        while True:
            try:
                status, body = self.http_get(f"{url}?b={build_id}")
                seen = body.decode("utf-8", "replace").strip()[:120] if status == 200 else f"HTTP {status}"
            except StepError as e:
                seen = str(e)
            if seen == build_id:
                print(f"[{self.env}] {site}: new build served after {waited}s")
                self.record.setdefault("served_after_s", {})[site] = waited
                return
            if waited >= SERVE_WAIT_S:
                raise StepError(f"{site}: {url} still serves {seen!r} after {SERVE_WAIT_S}s, not {build_id}")
            self.sleep(SERVE_POLL_S)
            waited += SERVE_POLL_S

    def board_proxy_overlay(self, site: str, project: str) -> Path | None:
        """Staging only (environments.json board_proxy, GAP 1): bind the Pages project to the edition's staging Worker
        (service binding GJ_WORKER; idempotent PATCH, it applies from the next deployment) and write the overlay that
        deploy_cloudflare.sh copies into the upload: pages_proxy/_worker.js + a _routes.json listing exactly the
        production-routed paths. Requests then reach the Worker with the board host intact, as on the production zone.
        None when the environment has no board proxy."""
        worker = (self.ec.get("board_proxy") or {}).get(site)
        if not worker:
            return None
        if self.kind != "staging":
            raise GateError(
                "board_proxy is staging-only: production routes the board paths on the zone"
            )
        data = tomllib.loads(
            (payload_root() / self.cfg["worker_dir"] / "wrangler.toml").read_text(
                encoding="utf-8"
            )
        )
        routes = pages_routes_json(data, site)
        out = self.workdir / f"pages-proxy-{site}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "_worker.js").write_text(
            (payload_root() / PAGES_PROXY_REL).read_text(encoding="utf-8"), encoding="utf-8"
        )
        (out / "_routes.json").write_text(
            json.dumps(routes, indent=2) + "\n", encoding="utf-8"
        )
        body = {
            "deployment_configs": {
                "production": {
                    "services": {
                        PAGES_PROXY_BINDING: {
                            "service": worker,
                            "environment": "production",
                        }
                    }
                }
            }
        }
        self.call_api(
            f"bind Pages {project} -> Worker {worker} ({PAGES_PROXY_BINDING})",
            "PATCH",
            f"/pages/projects/{project}",
            body,
        )
        return out

    def deploy_boards(self) -> None:
        build = "execution/gtm_client_workflows/greenjobs_redesign/build_site.py"
        deploy = (
            "execution/gtm_client_workflows/greenjobs_redesign/deploy_cloudflare.sh"
        )
        stats = self.fetch_board_stats()
        latest = self.fetch_board_latest()
        # rule A (operator 4 Dec): jobs come only from the live D1 set; the seed / snapshot is never a board job source
        data_dir = self.fetch_live_dataset(stats)
        seed_args = ["--data-dir", _rel(data_dir), "--today", self.live_today]
        stat_args = [a for ed, f in sorted(stats.items()) for a in ("--stats-json", f"{ed}={_rel(f)}")]
        stat_args += [a for ed, f in sorted(latest.items()) for a in ("--latest-json", f"{ed}={_rel(f)}")]
        build_tag = f"{self.sha[:12]}-{utc_now().replace(':', '').replace('-', '')}"
        for site, project in sorted(self.ec["pages"].items()):
            out_dir = self.workdir / f"site-{site}"
            build_id = f"{build_tag}-{site}"
            rel = _rel(out_dir)
            self.run(
                f"build board {site} (both editions, canonical {self.served_origin(site)})",
                [
                    "python3",
                    build,
                    "--edition",
                    "both",
                    "--out",
                    rel,
                    "--site-base",
                    # F28: the address that answers (production: www), not the bare domain that only redirects to it
                    self.served_origin(site).rstrip("/") + "/",
                    "--board-site",
                    site,
                    # eye r3 R3-6: the IE/UK switch goes to the other edition's board in THIS environment
                    *[
                        a
                        for ed in sorted(self.ec["board_urls"])
                        for a in ("--edition-origin", f"{ed}={self.served_origin(ed)}")
                    ],
                    *(["--robots-index"] if self.ec.get("robots_index") else []),
                    *(["--live-api"] if self.ec.get("live_api") else []),
                    # staging: the Worker is on its own origin (workers.dev); production: same host, no flag
                    *(
                        ["--api-base", self.ec["api_base"][site]]
                        if (self.ec.get("api_base") or {}).get(site)
                        else []
                    ),
                    # GA4 only in production builds; staging stays analytics-free
                    "--analytics",
                    "production" if self.ec.get("analytics") == "production" else "off",
                    *stat_args,
                    *seed_args,
                    "--build-id",
                    build_id,
                ],
            )
            overlay = self.board_proxy_overlay(site, project)
            self.run(
                f"Pages deploy {site} -> {project}",
                ["bash", deploy, rel, project, *([_rel(overlay)] if overlay else [])],
            )
            self.record["pages_deployments"][site] = self.serving_pages_deployment(project)
            self.record.setdefault("build_ids", {})[site] = build_id
            self.wait_served(site, build_id)

    def record_previous(self) -> None:
        prev, first = self.previous_version("record previous Worker version")
        self.record["previous"]["worker_version_id"] = prev
        # first deploy: nothing to roll back to; the fallback is `release.py unroute` (rollback refuses and says so)
        self.record["previous"]["first_deploy"] = first
        # QA 2026-11-22 RB-1: every extra Worker (staging-uk) gets its own previous version, so rollback restores it too
        for xw in self.ec.get("extra_workers") or []:
            xv, _ = self.previous_version(
                f"record previous {xw['worker']} version", wrangler_env=xw["wrangler_env"]
            )
            self.record["previous"].setdefault("extra_worker_versions", {})[xw["worker"]] = xv
        for site, project in sorted(self.ec["pages"].items()):
            self.record["previous"]["pages_deployments"][site] = (
                self.serving_pages_deployment(project)
            )
        out = self.run(
            "record D1 Time Travel bookmark",
            self.wr("d1", "time-travel", "info", self.ec["d1"], "--json"),
        )
        self.record["previous"]["d1_bookmark"] = (
            DRY if not self.execute else parse_time_travel_bookmark(out)
        )

    def backup_d1(self) -> None:
        """Restore point before any migration: the D1 Time Travel bookmark taken in record_previous (DPA 2026-11-24).
        No `d1 export` runs here: a full export would put member data on the GitHub runner, and GitHub is not a
        sub-processor. Rollback restores D1 with `d1 time-travel restore --bookmark` (inside Cloudflare); the daily
        R2 backups are ops/d1_backup.py's job, not the promote runner's."""
        bm = self.record["previous"].get("d1_bookmark")
        if self.execute and not bm:
            raise GateError(
                "no D1 Time Travel bookmark was recorded; a promote never migrates without a restore point"
            )
        self.record["backup"] = {"kind": "d1_time_travel_bookmark", "bookmark": bm, "verified": self.execute}

    def gate_migrations(self, allow_destructive: bool) -> None:
        mdir = payload_root() / self.cfg["migrations_dir"]
        files = migration_files(mdir)
        out = self.run(
            "list pending D1 migrations",
            self.wr("d1", "migrations", "list", self.ec["d1"], "--remote"),
        )
        pending = files if out == DRY else pending_from_list_output(out, files)
        destructive = {
            f: destructive_statements((mdir / f).read_text(encoding="utf-8"))
            for f in pending
        }
        destructive = {f: s for f, s in destructive.items() if s}
        self.record["pending_migrations"] = pending
        self.record["destructive_migrations"] = sorted(destructive)
        if destructive and not (self.record.get("backup") or {}).get("bookmark"):
            raise GateError("destructive migration pending and no D1 restore point (Time Travel bookmark) recorded")
        if destructive and not allow_destructive:
            msg = "; ".join(f"{f}: {s[0]}" for f, s in destructive.items())
            if self.execute:
                raise GateError(
                    f"destructive migration(s) pending ({msg}); re-run with --allow-destructive after reading the backup line"
                )
            print(
                f"[{self.env}] GATE (would refuse on --execute): destructive migration(s) pending: {msg}"
            )

    # -- flows
    def finish(self, event: str, status: str) -> dict[str, Any]:
        self.record["status"] = status
        self.record["finished_at"] = utc_now()
        append_ledger(self.ledger_dir, event, self.record)
        return self.record

    def stage(self) -> dict[str, Any]:
        if self.kind != "staging":
            raise GateError(
                "stage targets staging only; production goes through promote"
            )
        self.preflight()
        try:
            # QA 2026-11-22 RB-3: a staging record carries its rollback target too (it was all null before)
            self.record_previous()
            self.apply_schema_and_migrations()
            self.seed()
            self.seed_accounts()
            self.deploy_worker()
            self.deploy_boards()
        except (StepError, GateError):
            self.finish("deploy", "failed")
            raise
        return self.finish("deploy", "deployed" if self.execute else "planned")

    # -- DECISION 4: durable intent, stage tracking, LKG commit, lock, recovery
    def checkpoint(self, stage: str) -> None:
        """Seam after each durable stage. A no-op in production; fault-injection tests raise here."""
        return None

    def persist(self, name: str) -> None:
        """Make ledger file `name` durable off this machine before the next mutation. A no-op here; the CLI
        pushes the file to R2 for a production --execute, and a failure there raises StepError.
        """
        return None

    # -- R1/R2: owner-token lock with a lease and a generation. Mutations are fenced on the lock they hold.
    def _lock_body(self, token: str, generation: int, now: float) -> dict[str, Any]:
        return {
            "owner": token,
            "run_id": self.run_id,
            "generation": generation,
            "acquired_at": now,
            "lease_until": now + LEASE_S,
        }

    @staticmethod
    def _publish_lock(path: Path, body: dict[str, Any]) -> None:
        """Create the lock with its full body in one step: os.link fails if the lock already exists, so no
        reader ever sees an empty or half-written lock file. The temp name is removed on every path.
        """
        tmp = path.with_name(f"{path.name}.{body['owner']}.new")
        tmp.write_text(
            json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        try:
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def acquire_lock(self) -> str:
        """Take the promote lock. A live lease refuses; an expired lease is taken over atomically (see _take_over).
        A local lock only: the R2 ledger has no compare-and-swap, so it is not a cross-machine mutex. The GitHub
        `concurrency` group is the cross-run serialiser.
        """
        path = self.ledger_dir / LOCK_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex
        now = time.time()
        try:
            self._publish_lock(path, self._lock_body(token, 1, now))
        except FileExistsError:
            return self._take_over(path, token, now)
        self.lock_token, self.lock_generation = token, 1
        return token

    def _take_over(self, path: Path, token: str, now: float) -> str:
        """Replace an EXPIRED lock. The expired lock is first moved aside with one rename; only if the moved file is
        byte-for-byte the lock that was judged expired is it discarded. Anything else (a renewal, another taker)
        is put back, and the taker is refused."""
        snapshot = read_json_file(path)
        if snapshot is None:
            raise GateError("promote lock is busy (released mid-check); retry")
        lease = snapshot.get("lease_until")
        if not isinstance(lease, (int, float)) or lease > now:
            raise GateError(
                f"promote lock held by run {snapshot.get('run_id') or snapshot.get('owner')} until its lease ends; "
                "refusing a concurrent promote or recover (delete promote.lock.json by hand only if that run is dead)"
            )
        tomb = path.with_name(f"{path.name}.takeover-{token}")
        try:
            os.rename(path, tomb)
        except FileNotFoundError:
            raise GateError(
                "promote lock was released during takeover; retry"
            ) from None
        if read_json_file(tomb) != snapshot:
            try:
                os.link(
                    tomb, path
                )  # put the moved lock back, unless a new one has appeared meanwhile
            except FileExistsError:
                raise GateError(
                    f"promote lock changed during takeover and a new lock exists; the moved lock is kept at {tomb.name} "
                    "for inspection"
                ) from None
            tomb.unlink(missing_ok=True)
            raise GateError(
                "promote lock changed between the check and the takeover (lost a race); refusing"
            )
        tomb.unlink(missing_ok=True)
        prev_gen = snapshot.get("generation")
        generation = (prev_gen if isinstance(prev_gen, int) else 0) + 1
        try:
            self._publish_lock(path, self._lock_body(token, generation, now))
        except FileExistsError:
            raise GateError(
                "promote lock takeover lost a race to a new lock; refusing"
            ) from None
        self.lock_token, self.lock_generation = token, generation
        return token

    def renew_lock(self, token: str | None = None) -> None:
        """R2: extend the lease of the lock this run owns. Refused once another run owns the lock."""
        tok = token or self.lock_token
        path = self.ledger_dir / LOCK_FILE
        held = read_json_file(path)
        if not tok or held is None or held.get("owner") != tok:
            raise GateError(
                "this run no longer holds the promote lock (superseded or released); refusing to renew"
            )
        held["lease_until"] = time.time() + LEASE_S
        write_json_atomic(path, held)

    def fence(self, token: str | None = None) -> None:
        """R2: a production mutation proceeds only while this run owns the lock and its lease has not expired."""
        tok = token or self.lock_token
        held = read_json_file(self.ledger_dir / LOCK_FILE)
        if not tok or held is None or held.get("owner") != tok:
            raise GateError(
                "this run no longer holds the promote lock (another run took over); refusing to mutate production"
            )
        lease = held.get("lease_until")
        if not isinstance(lease, (int, float)) or lease <= time.time():
            raise GateError(
                "the promote lock lease expired before this step; refusing to mutate production (run `release.py recover`)"
            )

    def _guard(self) -> None:
        """Before each durable write: fence, then renew. A run that holds no lock (a dry run, or a unit test
        driving one stage directly) has nothing to fence."""
        if self.lock_token is None:
            return
        self.fence()
        self.renew_lock()

    def release_lock(self, token: str) -> None:
        path = self.ledger_dir / LOCK_FILE
        held = read_json_file(path)
        if held is not None and held.get("owner") == token:
            path.unlink(missing_ok=True)
        if self.lock_token == token:
            self.lock_token = None

    def _write_intent(self) -> None:
        self._guard()
        path = self.ledger_dir / INTENT_FILE
        before = path.read_bytes() if path.exists() else None
        try:
            write_json_atomic(path, self.intent or {})
            self.persist(INTENT_FILE)
        except BaseException:
            # the previous durable state stays authoritative; nothing new may be acted on
            restore_bytes(path, before)
            raise

    @staticmethod
    def _live_targets(prev: dict[str, Any]) -> dict[str, Any]:
        return lkg_targets(
            prev.get("worker_version_id"),
            prev.get("pages_deployments"),
            prev.get("extra_worker_versions"),
        )

    def stored_lkg_or_refuse(self, prev: dict[str, Any]) -> dict[str, Any]:
        """R4: the LKG that a promote would restore. Refuses (before any mutation) when lkg.json is missing or when
        live production differs from it. Returns the exact identity (release id, Worker version, Pages deployments).
        """
        live = self._live_targets(prev)
        stored = read_json_file(self.ledger_dir / LKG_FILE)
        if stored is None:
            raise GateError(
                "no stored LKG (lkg.json) for production: refusing to promote without a known rollback target. "
                "For the first deploy run `release.py bootstrap --execute --authorised-by <who>` (R6)"
            )
        stored_t = lkg_targets(
            stored.get("worker_version_id"),
            stored.get("pages_deployments"),
            stored.get("extra_worker_versions"),
        )
        if stored_t != live:
            raise GateError(
                f"live production {live} differs from the stored LKG {stored.get('sha')} {stored_t}; "
                "reconcile lkg.json by hand before promoting (refusing to guess which one to restore)"
            )
        return {
            "sha": stored.get("sha"),
            "run_id": stored.get("run_id"),
            "release_id": stored.get("release_id"),
            **stored_t,
        }

    def check_stored_lkg(self) -> None:
        """R4 gate in promote, before D1 backup and any mutation. Dry run reports what --execute would refuse."""
        try:
            self.stored_lkg_or_refuse(self.record["previous"])
        except GateError as e:
            if self.execute:
                raise
            print(f"[{self.env}] GATE (would refuse on --execute): {e}")

    def _append_lkg_row(self, event: str) -> int:
        """R3: append a ledger row and return its 1-based position, so the LKG can name the exact ledger entry."""
        self._guard()
        append_ledger_row(
            self.ledger_dir,
            event,
            {"run_id": self.run_id, "sha": self.sha, "env": self.env},
        )
        return len(read_ledger(self.ledger_dir))

    def bootstrap(self, authorised_by: str = "") -> dict[str, Any]:
        """R6: the explicit first LKG. Writes lkg.json from LIVE production, once. Refused when lkg.json exists.
        Production only; dry run by default; --execute needs --authorised-by (the operator who accepted live as LKG).
        """
        if self.env != "production":
            raise GateError("bootstrap targets production only")
        if self.execute and not authorised_by.strip():
            raise GateError(
                "bootstrap --execute needs --authorised-by <who accepted the live release as the LKG>"
            )
        path = self.ledger_dir / LKG_FILE
        if read_json_file(path) is not None:
            raise GateError(
                "lkg.json already exists; bootstrap is for the first LKG only and will not overwrite it "
                "(to change the LKG, reconcile lkg.json by hand)"
            )
        token = self.acquire_lock() if self.execute else None
        try:
            if read_json_file(path) is not None:  # re-check under the lock
                raise GateError(
                    "lkg.json was written by another run during bootstrap; refusing to overwrite it"
                )
            self.preflight()
            self.record_previous()
            if not self.execute:
                # a dry run reads nothing live (the reads return placeholders), so it only states what --execute does
                print(
                    f"[{self.env}] DRY-RUN: would write lkg.json from the live production Worker version and Pages "
                    "deployments (read on --execute). Re-run with --execute --authorised-by <who>."
                )
                return {"status": "dry_run"}
            live = self._live_targets(self.record["previous"])
            if (
                not live["worker_version_id"]
                or live["worker_version_id"] == DRY
                or not live["pages_deployments"]
            ):
                raise GateError(
                    "live production has no Worker version or Pages deployments to record as the LKG"
                )
            self._guard()
            lkg = {
                "env": self.env,
                "sha": None,
                "run_id": self.run_id,
                "release_id": "bootstrap",
                "authorised_by": authorised_by.strip(),
                "ledger_position": self._append_lkg_row("bootstrap_lkg"),
                "committed_at": utc_now(),
                **live,
            }
            write_json_atomic(path, lkg)
            self.persist(LKG_FILE)
            return {"status": "bootstrapped", "lkg": lkg}
        finally:
            if token is not None:
                self.release_lock(token)

    def begin_intent(self) -> None:
        """Durable promotion intent before the first mutation: run id, target sha, the exact LKG to restore."""
        lkg = self.stored_lkg_or_refuse(self.record["previous"])
        prev = self.record["previous"]
        self.intent = {
            "run_id": self.run_id,
            "env": self.env,
            "target_sha": self.sha,
            "stage": "intent",
            "lkg": lkg,
            "d1_bookmark": prev.get("d1_bookmark"),
            "started_at": utc_now(),
        }
        # the record names its run, so a later `rollback` of this record can find (and reconcile) this intent
        self.record["run_id"] = self.run_id
        try:
            self._write_intent()
        except BaseException:
            self.intent = None
            raise
        self.checkpoint("intent")

    def mark(self, stage: str) -> None:
        """Advance the durable stage. A dry run has no intent and nothing to advance."""
        if self.intent is None:
            return
        prev = self.intent["stage"]
        self.intent["stage"] = stage
        try:
            self._write_intent()
        except BaseException:
            self.intent["stage"] = prev
            raise
        self.checkpoint(stage)

    def verify_serving(self) -> None:
        """Post-deploy check: every recorded target is set, and each Pages domain serves its recorded deployment.
        UNVERIFIED against real Cloudflare: the Worker version is the id wrangler returned, not a re-read.
        """
        if not self.execute:
            return
        if (
            not self.record.get("worker_version_id")
            or self.record["worker_version_id"] == DRY
        ):
            raise StepError(
                "Worker deploy recorded no version id; cannot verify the release"
            )
        for xw in self.ec.get("extra_workers") or []:
            if not (self.record.get("extra_worker_versions") or {}).get(xw["worker"]):
                raise StepError(
                    f"{xw['worker']}: no version recorded; cannot verify the release"
                )
        for site, project in sorted(self.ec["pages"].items()):
            dep = (self.record.get("pages_deployments") or {}).get(site)
            if not dep or dep == DRY:
                raise StepError(
                    f"Pages {site}: no deployment recorded; cannot verify the release"
                )
            serving = self.serving_pages_deployment(project)
            if serving != dep:
                raise StepError(f"Pages {site}: serving {serving}, expected {dep}")

    def commit_lkg(self) -> None:
        """The LKG changes only here, after verification. lkg.json is written, then the intent is marked committed."""
        if not self.execute:
            return
        path = self.ledger_dir / LKG_FILE
        before = path.read_bytes() if path.exists() else None
        lkg = {
            "env": self.env,
            "sha": self.sha,
            "run_id": self.run_id,
            "release_id": self.run_id,  # R3: the release that became the LKG
            "ledger_position": self._append_lkg_row("lkg_committed"),
            "committed_at": utc_now(),
            **lkg_targets(
                self.record.get("worker_version_id"),
                self.record.get("pages_deployments"),
                self.record.get("extra_worker_versions"),
            ),
        }
        self._guard()
        try:
            write_json_atomic(path, lkg)
            self.persist(LKG_FILE)
        except BaseException:
            restore_bytes(path, before)
            raise
        self.checkpoint("lkg_written")
        self.mark("committed")

    def refuse_if_incomplete(self) -> None:
        stored = read_json_file(self.ledger_dir / INTENT_FILE)
        if stored is None or stored.get("stage") in DONE_STAGES:
            return
        raise GateError(
            f"promotion run {stored.get('run_id')} is incomplete at stage {stored.get('stage')!r}; "
            "run `release.py recover` (dry-run first, then --execute) before any promote"
        )

    def recover(self, execute: bool) -> dict[str, Any]:
        """Restore the EXACT stored LKG after an incomplete promote. Dry-run unless execute. Idempotent."""
        self.execute = execute
        stored = read_json_file(self.ledger_dir / INTENT_FILE)
        if stored is None or stored.get("stage") in DONE_STAGES:
            print(f"[{self.env}] nothing to recover")
            return {"status": "nothing_to_recover"}
        if not execute:
            lkg = stored.get("lkg") or {}
            print(
                f"[{self.env}] DRY-RUN: run {stored.get('run_id')} is incomplete at stage {stored.get('stage')!r}. "
                f"Would restore LKG {lkg.get('sha')} (Worker {lkg.get('worker_version_id')}, "
                f"Pages {lkg.get('pages_deployments')}). Re-run with --execute."
            )
            return {"status": "dry_run", "stage": stored.get("stage"), "lkg": lkg}
        token = self.acquire_lock()
        try:
            stored = read_json_file(
                self.ledger_dir / INTENT_FILE
            )  # re-read under the lock
            if stored is None or stored.get("stage") in DONE_STAGES:
                return {"status": "nothing_to_recover"}
            self.intent = stored
            lkg_file = read_json_file(self.ledger_dir / LKG_FILE)
            if lkg_file is not None and lkg_file.get("run_id") == stored.get("run_id"):
                # the new release was verified and written to the LKG; only the stage mark is missing
                self.mark("committed")
                return {"status": "finalized", "run_id": stored.get("run_id")}
            lkg = stored.get("lkg") or {}
            if not lkg.get("worker_version_id") or not lkg.get("pages_deployments"):
                raise GateError(
                    "the intent holds no restorable LKG (first deploy, or no stored LKG); "
                    "recover by hand: release.py unroute, or restore the Worker and Pages by hand"
                )
            rec = new_record(self.env, stored["target_sha"], True)
            rec["recovery_of"] = stored.get("run_id")
            rec["previous"] = {
                "worker_version_id": lkg["worker_version_id"],
                "first_deploy": False,
                "pages_deployments": dict(lkg["pages_deployments"]),
                "extra_worker_versions": dict(lkg.get("extra_worker_versions") or {}),
                "d1_bookmark": stored.get("d1_bookmark"),
            }
            result = self.rollback(rec, skip_serving=True)
            self.mark("recovered")
            return {
                "status": "recovered",
                "run_id": stored.get("run_id"),
                "record": result,
            }
        finally:
            self.release_lock(token)

    def promote(
        self,
        staging_record: dict[str, Any] | None,
        allow_destructive: bool,
        accept_no_access: bool = False,
        operator_approval: str = "",
        ci_conclusion: Callable[[str], str | None] | None = None,
    ) -> dict[str, Any]:
        if self.env != "production":
            raise GateError("promote targets production only")
        if staging_record is None:
            if self.execute:
                raise GateError(
                    "promote needs --staging-record (the staging deploy_record.json for this sha)"
                )
            print(
                "[production] GATE (would refuse on --execute): no --staging-record given"
            )
        else:
            verify_promotable(staging_record, self.sha, self.cfg, accept_no_access, operator_approval, ci_conclusion)
            sm = staging_record.get("smoke") or {}
            # the production record says which staging target and smoke mode it was promoted on
            self.record["staging"] = {
                "env": staging_record.get("env"),
                "smoke_mode": sm.get("mode"),
                "admin_checks": "skipped_no_access" if sm.get("mode") == NO_ACCESS_MODE else "pass",
                "ci": "success",
            }
            if sm.get("mode") == NO_ACCESS_MODE:
                self.record["staging"]["no_access_operator_approval"] = operator_approval.strip()
        # DECISION 4: one promote or recover at a time (lock), refused while an earlier run is incomplete.
        token = self.acquire_lock() if self.execute else None
        try:
            self.refuse_if_incomplete()  # R10: dry run refuses too
            self.preflight()
            try:
                self.record_previous()
                self.check_stored_lkg()  # R4: refuse before any mutation (D1 backup included)
                self.backup_d1()
                self.gate_migrations(allow_destructive)
                if self.execute:
                    self.begin_intent()  # durable before the first mutation
                self.apply_schema_and_migrations()
                self.mark("migrated")
                self.deploy_worker()
                self.mark("worker_promoted")
                self.deploy_boards()
                self.mark("pages_deployed")
                self.verify_serving()
                self.mark("verified")
                self.commit_lkg()
            except (StepError, GateError):
                self.finish("deploy", "failed")
                raise
            except BaseException:
                # unexpected failure: the intent stays on disk so `release.py recover` can restore the exact LKG
                self.finish("deploy", "incomplete")
                raise
            return self.finish("deploy", "deployed" if self.execute else "planned")
        finally:
            if token is not None:
                self.release_lock(token)

    def already_serving(
        self, name: str, target: str, read: Callable[[], str | None]
    ) -> bool:
        """True only when `read` shows that `target` serves now. An unreadable answer is False: roll it back."""
        try:
            now = read()
        except (StepError, GateError) as e:
            print(
                f"[{self.env}] {name}: serving version unreadable ({e}); rolling back to {target}"
            )
            return False
        if not self.execute or now != target:
            return False
        print(f"[{self.env}] {name}: already serving {target}; no rollback needed")
        return True

    def confirm_worker(self, name: str, target: str, wrangler_env: str | None = None) -> None:
        """Stop unless Cloudflare reports that `target` serves all traffic: `wrangler rollback` exiting 0 is no proof."""
        now, _ = self.previous_version(f"{name} version after rollback", wrangler_env=wrangler_env)
        if self.execute and now != target:
            raise StepError(f"{name}: serving {now} after rollback, recorded target {target}")

    def rollback(
        self, record: dict[str, Any], skip_serving: bool = False
    ) -> dict[str, Any]:
        """Restore the recorded previous Worker version and Pages deployments of `record`. skip_serving (recover only):
        leave alone a target that already serves its recorded version; Cloudflare may refuse a Pages rollback onto
        the deployment in service, which would keep the intent open for ever. The Pages re-read covers them too.
        """
        self.record = record
        prev = record.get("previous") or {}
        wv, pages = prev.get("worker_version_id"), prev.get("pages_deployments") or {}
        extra = prev.get("extra_worker_versions") or {}
        wants_extra = [xw["worker"] for xw in self.ec.get("extra_workers") or []]
        if prev.get("first_deploy"):
            record["rollback"] = {
                "status": "impossible",
                "reason": "first_deploy: no previous Worker version exists; use release.py unroute",
            }
            record["rolled_back"] = False
            record.pop("rollback_pending", None)
            self.finish("rollback", "rollback_impossible")
            raise GateError(
                "first deploy: no previous Worker version to roll back to. Take the routes off instead: "
                f"release.py unroute --env {self.env} --record <this record> --execute"
            )
        if (
            not wv
            or wv == DRY
            or not pages
            or any(not v or v == DRY for v in pages.values())
            # RB-1: every extra Worker this env deploys needs its own recorded target, else the rollback is partial
            or any(not extra.get(w) or extra.get(w) == DRY for w in wants_extra)
        ):
            record["rollback"] = {
                "status": "impossible",
                "reason": "no recorded previous Worker version / Pages deployment / extra Worker version",
            }
            record["rolled_back"] = False
            record.pop("rollback_pending", None)
            self.finish("rollback", "rollback_impossible")
            raise GateError(
                "rollback target missing from the record (first deploy?); restore by hand"
            )
        self.preflight()
        done: list[str] = []
        kept: list[str] = (
            []
        )  # targets left alone because they already serve the recorded version (recover only)

        def already(name: str, target: str, read: Callable[[], str | None]) -> bool:
            if not skip_serving or not self.already_serving(name, target, read):
                return False
            kept.append(name)
            return True

        try:
            if not already(
                "worker",
                wv,
                lambda: self.previous_version("Worker version serving now")[0],
            ):
                self.run(
                    f"Worker rollback -> {wv}",
                    self.wr(
                        "rollback",
                        wv,
                        "--message",
                        f"auto-rollback of {record['sha'][:12]}",
                        "--yes",
                    ),
                )
                done.append("worker")
            for xw in self.ec.get("extra_workers") or []:
                xv, xenv = extra[xw["worker"]], xw["wrangler_env"]
                if already(
                    f"worker:{xw['worker']}",
                    xv,
                    lambda w=xw["worker"], e=xenv: self.previous_version(
                        f"{w} version serving now", wrangler_env=e
                    )[0],
                ):
                    continue
                self.run(
                    f"Worker rollback {xw['worker']} -> {xv}",
                    self.wr(
                        "rollback",
                        xv,
                        "--message",
                        f"auto-rollback of {record['sha'][:12]}",
                        "--yes",
                        wrangler_env=xenv,
                    ),
                )
                done.append(f"worker:{xw['worker']}")
            for site, dep in sorted(pages.items()):
                if already(
                    f"pages:{site}",
                    dep,
                    lambda s=site: self.serving_pages_deployment(self.ec["pages"][s]),
                ):
                    continue
                self.call_api(
                    f"Pages rollback {site} -> {dep}",
                    "POST",
                    f"/pages/projects/{self.ec['pages'][site]}/deployments/{dep}/rollback",
                )
                done.append(f"pages:{site}")
            # after every target was rolled back, so an unreadable answer here never keeps a site on the bad release
            self.confirm_worker("worker", wv)
            for xw in self.ec.get("extra_workers") or []:
                self.confirm_worker(f"worker:{xw['worker']}", extra[xw["worker"]], xw["wrangler_env"])
            for site, dep in sorted(pages.items()):
                serving = self.serving_pages_deployment(self.ec["pages"][site])
                if self.execute and serving != dep:  # the domain must now serve exactly the recorded deployment
                    raise StepError(f"Pages {site}: serving {serving} after rollback, recorded target {dep}")
        except (StepError, GateError):
            record["rollback"] = {"status": "partial", "done": done}
            if skip_serving:
                record["rollback"]["already_serving"] = kept
            record["rolled_back"] = False
            record.pop("rollback_pending", None)
            # lkg.json and the intent stay untouched: the intent is incomplete, so `release.py recover` is the path
            self.finish("rollback", "rollback_failed")
            raise
        bm = prev.get("d1_bookmark")
        manual = None
        if bm:
            manual = " ".join(
                self.wr("d1", "time-travel", "restore", self.ec["d1"], "--bookmark", bm)
            )
            print(
                f"[{self.env}] D1 is NOT restored automatically (it would discard writes since the deploy). If the schema change caused the failure:\n  $ {manual}"
            )
        record["rollback"] = {
            "status": "done" if self.execute else "planned",
            "done": done,
            "d1_manual_restore": manual,
        }
        if skip_serving:
            record["rollback"]["already_serving"] = kept
        if self.execute:
            record["rolled_back"] = True
            record.pop("rollback_pending", None)
            try:
                record["ledger_reconcile"] = self.reconcile_ledger_after_rollback(
                    record, lkg_targets(wv, pages, extra)
                )
            except (StepError, GateError) as e:
                # code IS restored; the ledger is not durable/consistent: say so and fail loud
                record["ledger_reconcile"] = f"failed: {e}"
                self.finish("rollback", "rolled_back")
                raise StepError(
                    f"code rolled back, but lkg.json / promotion_intent.json were not reconciled: {e}"
                ) from e
        return self.finish(
            "rollback", "rolled_back" if self.execute else "rollback_planned"
        )

    def reconcile_ledger_after_rollback(
        self, record: dict[str, Any], restored: dict[str, Any]
    ) -> str:
        """D1/D2 (15 Dec): after a SUCCESSFUL code rollback of the promote that wrote promotion_intent.json, put the
        ledger back in step with production. lkg.json is rewritten from intent["lkg"] (the exact previous LKG) when
        this run had already committed itself as the LKG, and the intent is marked "rolled_back" (a done stage), so
        the next promote is neither refused as incomplete nor as "differs from the stored LKG". Only when the intent
        is this record's run AND its LKG is exactly what the rollback restored; anything else leaves both files as
        they are (then `release.py recover` / a by-hand reconcile is the path). lkg.json first, then the intent: a
        failure between the two leaves an incomplete-or-committed intent that recover/the R4 gate still catch.
        """
        run_id = record.get("run_id")
        intent = read_json_file(self.ledger_dir / INTENT_FILE)
        if not run_id or intent is None or intent.get("run_id") != run_id:
            return "skipped: no promotion intent for this record's run"
        if intent.get("stage") == "rolled_back":
            return "already reconciled"
        prev_lkg = intent.get("lkg") or {}
        prev_t = lkg_targets(
            prev_lkg.get("worker_version_id"),
            prev_lkg.get("pages_deployments"),
            prev_lkg.get("extra_worker_versions"),
        )
        if not prev_t["worker_version_id"] or not prev_t["pages_deployments"] or prev_t != restored:
            print(
                f"[{self.env}] WARNING: the intent's LKG {prev_t} is not what the rollback restored {restored}; "
                "lkg.json and promotion_intent.json left as they are (reconcile by hand)"
            )
            return "skipped: intent LKG differs from the restored targets"
        lkg_path = self.ledger_dir / LKG_FILE
        current = read_json_file(lkg_path)
        reverted = False
        if current is not None and current.get("run_id") == run_id:
            self._guard()
            before = lkg_path.read_bytes()
            append_ledger_row(
                self.ledger_dir,
                "lkg_reverted",
                {"run_id": run_id, "sha": record.get("sha"), "env": self.env},
            )
            lkg = {
                "env": self.env,
                "sha": prev_lkg.get("sha"),
                "run_id": prev_lkg.get("run_id"),
                "release_id": prev_lkg.get("release_id"),
                "ledger_position": len(read_ledger(self.ledger_dir)),
                "committed_at": utc_now(),
                "reverted_from_run_id": run_id,
                **prev_t,
            }
            try:
                write_json_atomic(lkg_path, lkg)
                self.persist(LKG_FILE)
            except BaseException:
                restore_bytes(lkg_path, before)
                raise
            reverted = True
        self.intent = intent
        self.mark("rolled_back")
        return "lkg reverted, intent rolled_back" if reverted else "intent rolled_back (lkg.json unchanged)"

    def unroute(self, record: dict[str, Any] | None) -> dict[str, Any]:
        """Fallback for a bad FIRST production deploy (no previous version): delete every Worker route of this
        env's Worker on each zone of [env.production].routes, so www/apex requests fall through to the Pages custom
        domains. Cloudflare API (the token promote already needs: Zone read + Workers Routes edit):
          GET /zones?name=<zone>, GET /zones/<id>/workers/routes, DELETE /zones/<id>/workers/routes/<route id>.
        Only routes whose script is this Worker are touched. Idempotent: a re-run with no routes left is a no-op.
        The Worker, its secrets, crons and D1 stay as they are; re-routing = `release.py promote` of a fixed commit."""
        if self.env != "production":
            raise GateError("unroute targets production only (staging has no zone routes)")
        if record is not None:
            self.record = record
        self.preflight()
        toml = tomllib.loads((payload_root() / self.cfg["worker_dir"] / "wrangler.toml").read_text(encoding="utf-8"))
        routes = (toml.get("env", {}).get(self.ec["wrangler_env"]) or {}).get("routes") or []
        zones = sorted({r["zone_name"] for r in routes if r.get("zone_name")})
        if not zones:
            raise GateError(f"wrangler.toml [env.{self.ec['wrangler_env']}] lists no routes with a zone_name")
        worker, removed = self.ec["worker"], []
        try:
            for zone in zones:
                res = self.call_api(f"zone id of {zone}", "GET", f"/zones?name={zone}")
                if not self.execute:
                    zid = f"<{zone}-zone-id>"
                else:
                    items = res.get("result") or []
                    if len(items) != 1 or not items[0].get("id"):
                        raise StepError(f"zone {zone}: expected exactly one zone for this token, got {len(items)}")
                    acct = (items[0].get("account") or {}).get("id")
                    if acct != self.environ.get(self.ec["account_id_env"]):
                        raise GateError(f"zone {zone} is not in the configured production account")
                    zid = items[0]["id"]
                res = self.call_api(f"Worker routes on {zone}", "GET", f"/zones/{zid}/workers/routes")
                if not self.execute:
                    print(f"  then DELETE /zones/{zid}/workers/routes/<id> for each route whose script is {worker}")
                    continue
                info = res.get("result_info") or {}
                if int(info.get("total_pages") or 1) > 1:
                    raise StepError(f"Worker routes on {zone} came back paginated; nothing removed past page 1")
                ours = [r for r in res.get("result") or [] if r.get("script") == worker]
                if not ours:
                    print(f"[{self.env}] {zone}: no route points at {worker} (already unrouted)")
                for r in ours:
                    self.call_api(
                        f"remove route {r.get('pattern')} ({zone})",
                        "DELETE",
                        f"/zones/{zid}/workers/routes/{r['id']}",
                    )
                    removed.append(str(r.get("pattern")))
        except (StepError, GateError):
            self.record["unroute"] = {"status": "partial", "removed": removed, "zones": zones}
            self.finish("unroute", "unroute_failed")
            raise
        self.record["unroute"] = {
            "status": "done" if self.execute else "planned",
            "removed": removed,
            "zones": zones,
            "at": utc_now(),
        }
        print(
            f"[{self.env}] {len(removed)} route(s) removed"
            if self.execute
            else f"[{self.env}] planned: remove every {worker} route on {', '.join(zones)}"
        )
        return self.finish("unroute", "unrouted" if self.execute else "unroute_planned")


# ── secret scan (CI, changed files) ────────────────────────────────────────

_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(
        r"\b(CLOUDFLARE_API_TOKEN|RESEND_API_KEY|BUILD_TOKEN|CLIENT_SECRET)\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{20,}"
    ),
    re.compile(r"\bre_[A-Za-z0-9]{24,}\b"),  # Resend key shape
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),  # GitHub token shape
    re.compile(r"\bsk-[A-Za-z0-9_-]{30,}\b"),  # generic sk- API key shape
]


_DUMMY_WORDS = ("dummy", "test", "example", "fake", "placeholder", "replace")


def scan_secrets(paths: list[Path]) -> list[str]:
    hits = []
    for p in paths:
        if not p.is_file() or p.suffix in {
            ".png",
            ".jpg",
            ".webp",
            ".mp4",
            ".woff2",
            ".pdf",
        }:
            continue
        for i, line in enumerate(
            p.read_text(encoding="utf-8", errors="replace").splitlines(), 1
        ):
            for rx in _SECRET_PATTERNS:
                m = rx.search(line)
                # obvious test values ("dummy-not-a-real-key", "build-token-for-tests-only") are not secrets
                if m and not any(w in m.group(0).lower() for w in _DUMMY_WORDS):
                    hits.append(f"{p}:{i}")
                    break
    return hits


# ── CLI ─────────────────────────────────────────────────────────────────────


def git_sha() -> str:
    p = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=payload_root(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return p.stdout.strip() or "unknown"


def live_baseline_for_bootstrap_lkg(
    lkg: dict[str, Any], env_name: str, http_get: HttpGet
) -> str:
    """Baseline sha for a bootstrap last-known-good record (sha None): the release live production reports on
    /api/health. Fails closed ([baseline]) unless the record names a Worker version, every production origin answers
    200 ok with a 40-hex release, all origins report the same release, and each reports the stored Worker version.
    """

    def refuse(why: str) -> GateError:
        return GateError(
            f"staging evidence maintenance gate FAIL [baseline]: bootstrap last-known-good has no sha "
            f"and the live baseline was not accepted: {why}"
        )

    stored = lkg.get("worker_version_id")
    if not isinstance(stored, str) or not stored.strip():
        raise refuse("the stored record names no worker_version_id")
    try:
        ec = load_config()["envs"][env_name]
        urls = (ec.get("smoke_origins") or {}).get("worker_urls") or ec["worker_urls"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise refuse(f"no worker_urls for {env_name!r} ({type(e).__name__})") from e
    if not isinstance(urls, dict) or not urls:
        raise refuse(f"no worker_urls for {env_name!r}")
    seen: dict[str, str] = {}
    for site, base in sorted(urls.items()):
        if not isinstance(base, str) or not base.startswith("https://"):
            raise refuse(f"{site}: origin is not https")
        try:
            status, body = http_get(base.rstrip("/") + "/api/health")
            doc = json.loads(body.decode("utf-8")) if status == 200 else None
        except (StepError, ValueError, UnicodeDecodeError, AttributeError) as e:
            raise refuse(f"{site}: health unreadable ({type(e).__name__})") from e
        if status != 200 or not isinstance(doc, dict) or doc.get("ok") is not True:
            raise refuse(f"{site}: health HTTP {status}, not ok")
        ver = doc.get("version")
        ver = ver if isinstance(ver, dict) else {}
        rel, wv = ver.get("release"), ver.get("worker_version")
        if not isinstance(rel, str) or not re.fullmatch(r"[0-9a-f]{40}", rel):
            raise refuse(
                f"{site}: live release is not a 40-hex sha ({str(rel)[:12]!r})"
            )
        if wv != stored:
            raise refuse(
                f"{site}: live worker_version {str(wv)[:12]!r} != stored {stored[:12]!r}"
            )
        seen[site] = rel
    if len(set(seen.values())) != 1:
        raise refuse(
            f"origins report different releases ({ {s: r[:12] for s, r in seen.items()} })"
        )
    sha = next(iter(seen.values()))
    print(
        f"[{env_name}] GATE: bootstrap last-known-good has no sha; baseline {sha[:12]} read from live /api/health "
        f"on {len(seen)} origins, Worker version {stored[:12]} matches the stored record"
    )
    return sha


def _same_inputs_as_workflow_gate(args: argparse.Namespace) -> dict:
    """Trusted-CI evidence, tooling sha / checkout and run prefix, when promote was given them, so this gate
    evaluates the evidence with the same inputs as the workflow's evidence step. None given: unchanged behaviour.
    """
    kw: dict = {}
    if getattr(args, "trusted_ci", None):
        kw["trusted_path"] = Path(args.trusted_ci)
    if getattr(args, "tooling_sha", None):
        kw["tooling_sha"] = str(args.tooling_sha)
    if getattr(args, "tooling_repo", None):
        kw["tooling_repo"] = Path(args.tooling_repo)
    if getattr(args, "run_prefix", None):
        kw["run_prefix"] = str(args.run_prefix)
    return kw


def _release_scope_judge(
    report_path: Path, maintenance: dict, sha: str, scoped_record=None, scoped_plan=None
) -> tuple[bool, list[str]]:
    """Apply release_scope_gate.judge to this maintenance report. Fail closed: an unreadable report or judge blocks."""
    import importlib.util

    src = HERE.parent / "release_scope_gate.py"
    try:
        spec = importlib.util.spec_from_file_location("release_scope_gate", src)
        mod = importlib.util.module_from_spec(spec)
        sys.modules.setdefault("release_scope_gate", mod)
        spec.loader.exec_module(mod)
        if scoped_record or scoped_plan:
            # scoped lane (operator 22 Dec 2026): the scoped release-impact record of this sha replaces the
            # release-scope report; an unreadable record or plan blocks (the judge refuses a non-dict).
            rec = json.loads(Path(scoped_record).read_text(encoding="utf-8"))
            pl = json.loads(Path(scoped_plan).read_text(encoding="utf-8"))
            return mod.judge(
                None,
                maintenance,
                sha,
                gate_rc=1,
                scoped=rec,
                scoped_plan=pl,
                lane="scoped",
            )
        release = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, ValueError, AttributeError, ImportError, TypeError) as e:
        return False, [
            f"[release-scope] judge or report unreadable ({scoped_record or report_path}): {e}"
        ]
    if not isinstance(release, dict):
        return False, [f"[release-scope] report {report_path} is not an object"]
    ok, why = mod.judge(release, maintenance, sha, gate_rc=1)
    if ok:
        for p in maintenance.get("problems") or []:
            if mod.deferred_case(p, sha):
                print(
                    f"::warning::[EXCEPTED, operator-deferred for {sha[:12]} only, not passed] {p}"
                )
    return ok, why


def enforce_release_gate(args: argparse.Namespace) -> None:
    """Blocking staging-evidence gate before any promote (operator 15 Dec: the 97 cases split into pre_deploy, which
    must all PASS on production-equivalent staging, and production_only, verified right after deploy). Rejects
    missing / failed / incomplete / stale / sha / env / artifact / unverifiable evidence, naming the class. Dry-run
    runs it too: evidence given and failing -> refuse; evidence absent -> printed 'would refuse'. The staging smoke
    (full, 0 FAIL / 0 SKIP) stays enforced through --staging-record (verify_promotable)."""
    import importlib.util  # noqa: PLC0415

    gate = sys.modules.get("release_count_gate")
    if gate is None or Path(getattr(gate, "__file__", "")).resolve() != (HERE / "release_count_gate.py").resolve():
        spec = importlib.util.spec_from_file_location("release_count_gate", HERE / "release_count_gate.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
    override = bool(getattr(args, "gate_override", None))
    if override:
        # Audit trail only (PR 63 review): an override is validated and recorded, then the staging-evidence check
        # below runs exactly as without it. No override input can skip or soften the evidence check.
        apply_gate_override(args)
    env = args.staging_env or os.environ.get("GREENJOBS_STAGING_ENV") or "staging"
    if not args.staging_evidence:
        msg = "staging evidence gate FAIL [missing]: promote needs --staging-evidence (every pre_deploy case PASS on staging)"
        if args.execute or override:
            raise GateError(msg)
        print(f"[production] GATE (would refuse on --execute): {msg}")
        return
    if getattr(args, "gate_mode", "strict") == "maintenance":
        # Maintenance gate (release_impact.json): the evidence must be measured from the stored last-known-good
        # release, so lkg.json must exist and name a sha; bootstrap writes sha None, which fails closed here.
        ledger_dir = getattr(args, "ledger_dir", None) or (ROOT / ".tmp" / "greenjobs_release" / args.env)
        lkg = read_json_file(Path(ledger_dir) / LKG_FILE)
        lkg_sha = (lkg or {}).get("sha")
        if (
            isinstance(lkg, dict)
            and lkg.get("sha") is None
            and lkg.get("release_id") == "bootstrap"
        ):
            # Operator 20 Dec ("read the sha from live production"): a bootstrap record names the live targets but
            # no sha, so the baseline is what live production reports, accepted only when it is that same Worker.
            lkg_sha = live_baseline_for_bootstrap_lkg(
                lkg, args.env, getattr(args, "http_get", None) or urllib_get
            )
        if not lkg_sha or not re.fullmatch(r"[0-9a-f]{40}", str(lkg_sha)):
            raise GateError(f"staging evidence maintenance gate FAIL [baseline]: {ledger_dir}/{LKG_FILE} has no 40-hex sha "
                            f"({lkg_sha!r}); a maintenance release needs a known last-known-good baseline")
        try:
            ev_base = json.loads(Path(args.staging_evidence).read_text(encoding="utf-8")).get("baseline_sha")
        except (OSError, ValueError, AttributeError) as e:
            raise GateError(f"staging evidence maintenance gate FAIL [missing]: evidence unreadable ({e})") from e
        if ev_base != lkg_sha:
            raise GateError(f"staging evidence maintenance gate FAIL [baseline]: evidence baseline_sha "
                            f"{str(ev_base)[:12]!r} != last-known-good {str(lkg_sha)[:12]!r}")
        rep = gate.run_check_maintenance(
            args.staging_evidence,
            str(args.sha or git_sha()),
            env,
            args.evidence_max_age_h,
            **({"evidence_dir": GATE_EVIDENCE_DIR} if GATE_EVIDENCE_DIR else {}),
            repo=payload_root(),
            gh_repo=os.environ.get("GITHUB_REPOSITORY"),
            baseline=lkg_sha,
            **_same_inputs_as_workflow_gate(args),
        )
        scoped_args = (
            getattr(args, "scoped_record", None),
            getattr(args, "scoped_plan", None),
        )
        if rep["verdict"] != "PASS" and (
            getattr(args, "release_scope_report", None) or any(scoped_args)
        ):
            # Same blocking verdict as the workflow's evidence step: the release-scope judge decides by class. Every
            # provenance / integrity class still blocks; a sha-bound operator-deferred case prints EXCEPTED, never PASS.
            ok, why = _release_scope_judge(
                args.release_scope_report, rep, str(args.sha or git_sha()), *scoped_args
            )
            if not ok:
                raise GateError(
                    f"staging evidence maintenance gate FAIL {rep['classes']}: "
                    + "; ".join(why)
                )
            print(
                f"release-scope judge: maintenance gate not PASS ({rep['classes']}), no blocking problem: "
                f"run {rep['run_id']}, env {env}, baseline {lkg_sha[:12]}"
            )
            return
        if rep["verdict"] != "PASS":
            raise GateError(
                f"staging evidence maintenance gate FAIL {rep['classes']}: "
                + "; ".join(rep["problems"])
            )
        print(f"staging evidence maintenance gate PASS: {rep['counts']} of {rep['cases_total']} cases, "
              f"run {rep['run_id']}, env {env}, baseline {lkg_sha[:12]}")
        return
    rep = gate.run_check_evidence(
        args.staging_evidence, str(args.sha or git_sha()), env, args.evidence_max_age_h,
        **({"evidence_dir": GATE_EVIDENCE_DIR} if GATE_EVIDENCE_DIR else {}), repo=payload_root(),
    )
    if rep["verdict"] != "PASS":
        raise GateError(f"staging evidence gate FAIL {rep['classes']}: " + "; ".join(rep["problems"]))
    print(f"staging evidence gate PASS: {rep['pre_deploy_pass']}/{rep['phase_counts']['pre_deploy']} pre_deploy cases, "
          f"run {rep['run_id']}, env {env}")


def apply_gate_override(args: argparse.Namespace, now: dt.datetime | None = None) -> dict:
    """One-time, operator-approved waiver of the 97/97 matrix count (operator 10 Dec: "yes approve the override").
    Refuses unless: the override file is valid and unexpired; --sha descends from its base_sha and changes only
    allowed_paths_after_base since then; --smoke-result is status pass with checks and 0 SKIP. Writes evidence."""
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        ov = json.loads(Path(args.gate_override).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GateError(f"gate override unreadable: {e}") from e
    need = ("kind", "base_sha", "allowed_paths_after_base", "expires_utc", "approved_by", "operator_quote")
    if not isinstance(ov, dict) or any(not ov.get(k) for k in need) or ov["kind"] != "one_time_release_gate_override":
        raise GateError(f"gate override must carry {need} and kind one_time_release_gate_override")
    exp = dt.datetime.fromisoformat(str(ov["expires_utc"]).replace("Z", "+00:00"))
    if now >= exp:
        raise GateError(f"gate override expired at {ov['expires_utc']}")
    base, sha = str(ov["base_sha"]), str(args.sha or "")
    if not re.fullmatch(r"[0-9a-f]{40}", base) or not re.fullmatch(r"[0-9a-f]{7,40}", sha):
        raise GateError("gate override needs a full base_sha and a --sha")
    anc = subprocess.run(["git", "merge-base", "--is-ancestor", base, sha], cwd=ROOT, capture_output=True)
    if anc.returncode != 0:
        raise GateError(f"gate override: {sha} does not descend from base {base[:12]}")
    diff = subprocess.run(["git", "diff", "--name-only", f"{base}..{sha}"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if diff.returncode != 0:
        raise GateError("gate override: git diff failed")
    allowed = [str(a) for a in ov["allowed_paths_after_base"]]
    stray = [f for f in diff.stdout.split() if not any(f.startswith(a) for a in allowed)]
    if stray:
        raise GateError(f"gate override: files changed since base outside {allowed}: {stray}")
    if not args.smoke_result:
        raise GateError("gate override still needs --smoke-result (staging smoke, pass, 0 SKIP)")
    try:
        smoke = json.loads(Path(args.smoke_result).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise GateError(f"gate override: smoke result unreadable: {e}") from e
    checks = smoke.get("checks") if isinstance(smoke, dict) and isinstance(smoke.get("checks"), list) else []
    skips = [c.get("name") for c in checks if str(c.get("status")).lower() == "skip"] + list(smoke.get("skipped") or [])
    if not checks or skips or smoke.get("status") != "pass":
        raise GateError(f"gate override: smoke must pass with checks and 0 SKIP (status {smoke.get('status')!r}, checks {len(checks)}, skips {skips})")
    rep = {"verdict": "OVERRIDE", "sha": sha, "base_sha": base, "files_since_base": diff.stdout.split(),
           "smoke_checks": len(checks), "smoke_skips": 0, "evaluated_at": now.isoformat(timespec="seconds"),
           "override": ov}
    ev = GATE_EVIDENCE_DIR or (ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa" / "evidence")
    ev.mkdir(parents=True, exist_ok=True)
    (ev / f"release_gate_override_{sha[:12]}.json").write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(f"release count gate OVERRIDE (operator, one-time, expires {ov['expires_utc']}): smoke {len(checks)} checks, 0 SKIP")
    return rep


R2_LEDGER_CLI = Path(__file__).resolve().parent / "release_ledger_r2.py"


def r2_persist(ledger_dir: Path, env: str) -> Callable[[str], None]:
    """DECISION 4: a production --execute pushes the intent / LKG file to R2 before the next mutation. A failed push
    is a StepError, so no production mutation runs while the intent exists only on this machine.
    """

    def persist(name: str) -> None:
        cmd = [
            sys.executable,
            str(R2_LEDGER_CLI),
            "push",
            "--env",
            env,
            "--names",
            name,
            "--local-dir",
            # absolute: the CLI runs with cwd=ROOT (main's _gate checkout in CI) while ledger_dir is relative to the
            # caller's cwd (15 Dec bootstrap run 49583769650: lkg.json was written, the push looked under _gate/)
            str(Path(ledger_dir).resolve()),
            "--execute",
        ]
        rc = subprocess.run(cmd, cwd=ROOT, env=dict(os.environ), check=False).returncode
        if rc:
            raise StepError(
                f"persisting {name} to R2 failed (rc {rc}); refusing to mutate production without a durable copy"
            )

    return persist


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="GreenJobs release pipeline (dry-run unless --execute)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    env_names = list(load_config()["envs"])

    def common(p: argparse.ArgumentParser, env_default: str | None) -> None:
        p.add_argument(
            "--env",
            default=env_default,
            choices=env_names,
            required=env_default is None,
        )
        p.add_argument(
            "--sha", default=None, help="git sha being released (default: HEAD)"
        )
        p.add_argument("--ledger-dir", type=Path, default=None)
        p.add_argument(
            "--payload-dir", type=Path, default=None,
            help="checkout of the release sha to build/deploy (tooling stays this file's tree; default: this tree)",
        )
        p.add_argument(
            "--execute",
            action="store_true",
            help="run the commands (needs GREENJOBS_RELEASE_TARGET=<env>)",
        )

    common(sub.add_parser("stage"), "staging")
    authorised_help = "R7: the operator who authorised this production --execute (recorded in the run); required with --execute"

    def authorised(p: argparse.ArgumentParser) -> None:
        p.add_argument("--authorised-by", default="", help=authorised_help)

    no_access_help = (
        "accept a staging record whose smoke ran in full_no_access mode (no Cloudflare Access on that account: "
        "admin write flow SKIPPED, admin fail-closed probes passed); the production record notes it"
    )
    pp = sub.add_parser("promote")
    common(pp, "production")
    pp.add_argument(
        "--staging-record",
        type=Path,
        help="deploy_record.json from the staging run of this sha",
    )
    pp.add_argument("--allow-destructive", action="store_true")
    pp.add_argument("--staging-evidence", type=Path, default=None, help="release_count_gate.py build-evidence JSON from cd-staging of this sha (every pre_deploy case PASS)")
    pp.add_argument("--staging-env", default=None, help="staging env the evidence must come from (default $GREENJOBS_STAGING_ENV or staging)")
    pp.add_argument("--gate-mode", choices=("strict", "maintenance"), default="strict", help="strict: every pre_deploy case PASS; maintenance: baseline safety + change-impacted cases under deploy/release_impact.json, baseline = lkg.json sha")
    pp.add_argument("--evidence-max-age-h", type=float, default=24, help="reject evidence older than this many hours (default 24, bounded 1..168)")
    pp.add_argument("--smoke-result", type=Path, default=None, help="smoke.py --out JSON of this release (0 SKIP); used by --gate-override")
    pp.add_argument("--gate-override", type=Path, default=None, help="one-time operator override JSON: validated and recorded for audit only; never skips the staging-evidence check")
    pp.add_argument(
        "--trusted-ci",
        type=Path,
        default=None,
        help="maintenance: trusted-CI evidence (trusted_ci.py), as the workflow evidence step passes it",
    )
    pp.add_argument(
        "--tooling-sha",
        default=None,
        help="maintenance: tooling sha the trusted-CI evidence is verified against",
    )
    pp.add_argument(
        "--tooling-repo",
        type=Path,
        default=None,
        help="maintenance: pinned tooling checkout",
    )
    pp.add_argument(
        "--run-prefix",
        default=None,
        help="maintenance: evidence run_id must start with this",
    )
    pp.add_argument(
        "--scoped-record",
        type=Path,
        default=None,
        help="scoped lane: the staging run's scoped release-impact record of this sha (replaces the release-scope report)",
    )
    pp.add_argument(
        "--scoped-plan",
        type=Path,
        default=None,
        help="scoped lane: the plan recomputed from lkg..sha with the pinned tooling",
    )
    pp.add_argument(
        "--release-scope-report",
        type=Path,
        default=None,
        help="maintenance: staging release-scope report; when given, release_scope_gate.judge is the blocking verdict by class",
    )
    pp.add_argument(
        "--accept-no-access-staging", action="store_true", help=no_access_help
    )
    pp.add_argument(
        "--operator-approval",
        default="",
        help="who approved a no-Access promote, and why",
    )
    authorised(pp)
    rp = sub.add_parser("rollback")
    common(rp, "production")
    authorised(rp)
    rp.add_argument(
        "--record",
        type=Path,
        required=True,
        help="deploy_record.json of the deploy to undo",
    )
    rc_ = sub.add_parser(
        "recover",
        help="after an incomplete promote: restore the exact stored LKG (dry-run unless --execute)",
    )
    common(rc_, "production")
    authorised(rc_)
    bp = sub.add_parser(
        "bootstrap",
        help="R6: write the first LKG from live production (once; refused when lkg.json exists; dry-run unless --execute)",
    )
    common(bp, "production")
    authorised(bp)
    up = sub.add_parser(
        "unroute",
        help="bad FIRST deploy: remove the Worker routes on both zones (traffic falls to Pages)",
    )
    common(up, "production")
    up.add_argument(
        "--record",
        type=Path,
        default=None,
        help="deploy_record.json to annotate (default: <ledger-dir>/deploy_record.json if present)",
    )
    sp = sub.add_parser("record-smoke")
    sp.add_argument("--ledger-dir", type=Path, required=True)
    sp.add_argument("--smoke", type=Path, required=True)
    sp.add_argument(
        "--post-deploy-gate",
        type=Path,
        default=None,
        help="release_count_gate.py post-deploy JSON; anything but verdict PASS for this sha records fail + rollback_pending (rolled_back null until rollback runs)",
    )
    sp.add_argument(
        "--promote-outcome",
        choices=("success", "failure", "cancelled"),
        default="success",
        help="outcome of the promote step (15 Dec): anything but success records smoke fail + promote_failed, and "
        "partial = something reached production before the failure",
    )
    sp.add_argument("--sha", default=None, help="with no deploy_record.json (promote refused before it wrote one): the sha")
    sp.add_argument("--env", default=None, choices=env_names, help="with no deploy_record.json: the env")
    vp = sub.add_parser("verify-promotable")
    vp.add_argument("--record", type=Path, required=True)
    vp.add_argument("--sha", required=True)
    vp.add_argument("--accept-no-access-staging", action="store_true", help=no_access_help)
    vp.add_argument("--operator-approval", default="", help="who approved a no-Access promote, and why")
    sq = sub.add_parser("seed-sql")
    sq.add_argument("--out", type=Path, required=True)
    sq.add_argument("--as-of", default="2026-11-20T00:00:00Z")
    cc = sub.add_parser("check-config")
    cc.add_argument("--env", choices=env_names, default=None)
    cc.add_argument(
        "--golive",
        action="store_true",
        help="production go-live: also refuse MAIL_PROVIDER none and empty live values",
    )
    pf = sub.add_parser(
        "preflight",
        help="offline config preflight before a deploy: toml pins, required secret NAMES, smoke Access token suffix",
    )
    pf.add_argument("--env", choices=env_names, required=True)
    pf.add_argument("--canary", action="store_true", help="production canary: also needs the Access service token")
    ss = sub.add_parser("scan-secrets")
    ss.add_argument("files", nargs="*", type=Path)
    args = ap.parse_args(argv)
    if getattr(args, "payload_dir", None):
        pd = Path(args.payload_dir).resolve()
        if not (pd / "execution" / "gtm_client_workflows" / "greenjobs_redesign").is_dir():
            print(f"--payload-dir {pd} is not a checkout of this repository", file=sys.stderr)
            return 2
        os.environ[PAYLOAD_ENV] = str(pd)
    cfg = load_config()

    try:
        if args.cmd == "check-config" and args.golive:
            if args.env not in (None, "production"):
                print("check-config --golive checks production only", file=sys.stderr)
                return 2
            probs = golive_problems(cfg)
            print(f"production (go-live): {'ok' if not probs else '; '.join(probs)}")
            return 2 if probs else 0
        if args.cmd == "check-config":
            bad = {
                e: check_wrangler_toml(cfg, e)
                for e in ([args.env] if args.env else cfg["envs"])
            }
            for e, probs in bad.items():
                print(f"{e}: {'ok' if not probs else '; '.join(probs)}")
                for ph in placeholders(env_cfg(cfg, e)):
                    print(f"{e}: placeholder (blocks --execute) {ph}")
            probs, warns, notice = env_parity(cfg, args.env)
            for w in warns:
                print(f"env parity: WARNING {w}")
            for p in probs:
                print(f"env parity: {p}")
            print(f"env parity: {'FAIL' if probs else notice or 'ok'}")
            return 2 if probs or any(bad.values()) else 0
        if args.cmd == "preflight":
            probs = config_preflight(cfg, args.env, os.environ, canary=args.canary)
            for p in probs:
                print(f"PREFLIGHT {args.env}: {p}", file=sys.stderr)
            print(f"preflight {args.env}: {'ok' if not probs else 'FAIL'}")
            return 3 if probs else 0
        if args.cmd == "scan-secrets":
            hits = scan_secrets(args.files)
            for h in hits:
                print(f"possible secret: {h}")
            return 1 if hits else 0
        if args.cmd == "seed-sql":
            sql, n = build_seed_sql(
                "staging",
                {k: payload_root() / v for k, v in cfg["seed_sources"].items()},
                args.as_of,
            )
            args.out.write_text(sql, encoding="utf-8")
            print(f"{n} public jobs -> {args.out}")
            return 0
        if args.cmd == "verify-promotable":
            verify_promotable(
                json.loads(args.record.read_text(encoding="utf-8")),
                args.sha,
                cfg,
                args.accept_no_access_staging,
                args.operator_approval,
            )
            print(f"promotable: {args.sha}")
            return 0
        if args.cmd == "record-smoke":
            rec_path = args.ledger_dir / "deploy_record.json"
            if rec_path.exists():
                rec = json.loads(rec_path.read_text(encoding="utf-8"))
            elif args.promote_outcome != "success" and args.sha and args.env:
                # 15 Dec: a promote refused before it wrote a record (staging-evidence gate, verify_promotable, lock)
                # is still recorded, so every attempt past preflight leaves a durable fail row.
                rec = {"env": args.env, "sha": args.sha, "executed": False, "status": "refused", "at": utc_now()}
            else:
                print(f"no {rec_path}: nothing to record (pass --promote-outcome failure --sha --env for a refused promote)",
                      file=sys.stderr)
                return 2
            sm = json.loads(args.smoke.read_text(encoding="utf-8"))
            failed = [c["name"] for c in sm.get("checks", []) if c.get("status") == "fail"]
            skipped = [c["name"] for c in sm.get("checks", []) if c.get("status") == "skip"]
            status = sm.get("status")
            # failure (c) 7 Dec: a smoke with no checks, a FAIL, or (mode full) a SKIP is never recorded as a pass
            if status == "pass" and (not sm.get("checks") or failed or (sm.get("mode") == "full" and skipped)):
                status = "fail"
            if sm.get("sha") and rec.get("sha") and sm.get("sha") != rec.get("sha"):
                status = "fail"
                print(f"smoke.json is for {sm.get('sha')}, the record for {rec.get('sha')}", file=sys.stderr)
            post_problem = None
            if args.post_deploy_gate is not None:
                # PR 63 review: a failed production_only post-deploy check rolls the release back, so the smoke must
                # never be recorded as a pass for that sha. Missing / unreadable / foreign-sha gate files fail closed.
                try:
                    pdg = json.loads(args.post_deploy_gate.read_text(encoding="utf-8"))
                except (OSError, ValueError) as e:
                    pdg, post_problem = None, f"post-deploy gate unreadable: {e}"
                if post_problem is None:
                    if not isinstance(pdg, dict) or pdg.get("verdict") != "PASS":
                        post_problem = f"post-deploy gate verdict {(pdg or {}).get('verdict') if isinstance(pdg, dict) else None!r}"
                    elif pdg.get("sha") and rec.get("sha") and pdg.get("sha") != rec.get("sha"):
                        post_problem = f"post-deploy gate is for {pdg.get('sha')}, the record for {rec.get('sha')}"
                if post_problem:
                    status = "fail"
                    print(post_problem, file=sys.stderr)
            if args.promote_outcome != "success":
                status = "fail"
                failed = ["promote_failed", *failed]
                rec["promote_outcome"] = args.promote_outcome
                pd = rec.get("pages_deployments") or {}
                rec["partial"] = bool(
                    (rec.get("worker_version_id") and rec.get("worker_version_id") != DRY)
                    or any(v and v != DRY for v in pd.values())
                )
                rec.setdefault("rolled_back", False)  # rollback() sets the truth once it has run
            rec["smoke"] = {
                "status": status,
                "mode": sm.get("mode"),
                "failed": failed,
                "skipped": skipped,
                "at": utc_now(),
            }
            if args.post_deploy_gate is not None:
                rec["smoke"]["post_deploy_gate"] = "fail" if post_problem else "pass"
                if post_problem:
                    rec["smoke"]["post_deploy_problem"] = post_problem
            if args.promote_outcome == "success" and rec["smoke"]["status"] != "pass":
                # D3 (15 Dec): the workflow's rollback step runs AFTER this; only rollback() records true/false
                rec["rolled_back"] = None
                rec["rollback_pending"] = True
            if sm.get("mode") == NO_ACCESS_MODE:
                probes = [c for c in sm.get("checks", []) if c.get("name", "").startswith("admin_fail_closed[")]
                rec["smoke"]["admin_fail_closed"] = (
                    "pass" if probes and all(c.get("status") == "pass" for c in probes) else "fail"
                )
            append_ledger(args.ledger_dir, "smoke", rec)
            print(f"smoke {rec['smoke']['status']} recorded for {rec['sha']} (deploy status {rec.get('status')}, "
                  f"partial {rec.get('partial', False)}, rolled_back {rec.get('rolled_back', False)})")
            # non-zero unless the smoke passed, so no chain that ends here can report success over a failed smoke
            return 0 if rec["smoke"]["status"] == "pass" else 1

        if args.execute and args.env == "production" and args.cmd in PROD_MUTATING_CMDS:
            # R7: production mutations only from the GitHub 'production' environment and with a named operator.
            # GITHUB_ENVIRONMENT is self-asserted by the workflow; the real gate is the environment's protection rules.
            if os.environ.get("GITHUB_ENVIRONMENT") != "production":
                raise GateError(
                    f"{args.cmd} --execute on production runs only in GitHub Actions, in the 'production' "
                    "environment (GITHUB_ENVIRONMENT=production); dry run is allowed anywhere"
                )
            if not (getattr(args, "authorised_by", "") or "").strip():
                raise GateError(
                    f"{args.cmd} --execute on production needs --authorised-by <operator who authorised it>"
                )
        if args.cmd in ("stage", "promote", "recover") and args.execute:
            cloud = (
                os.environ.get("GITHUB_ACTIONS") or ""
            ) != "true" and os.environ.get("CLAUDE_CODE_REMOTE") == "true"
            main_sha, head_sha, clean = (
                _cloud_origin_facts() if cloud else (None, None, None)
            )
            guard_sha = args.sha or (git_sha() if args.cmd == "recover" else None)
            why = ci_deploy_problem(os.environ, guard_sha, main_sha, head_sha, clean)
            if why:
                raise GateError(why)
            probs = config_preflight(cfg, args.env, os.environ)
            if probs:
                raise GateError("config preflight: " + "; ".join(probs))
        if args.cmd == "promote":
            # add-only: after the origin/CI and config refusals (their order and exit code unchanged), before Release
            enforce_release_gate(args)
        sha = args.sha or git_sha()
        ledger_dir = args.ledger_dir or (ROOT / ".tmp" / "greenjobs_release" / args.env)
        rel = Release(cfg, args.env, sha, ledger_dir, args.execute)
        if (
            args.execute
            and args.env == "production"
            and args.cmd in ("promote", "recover", "bootstrap", "rollback")
        ):
            rel.persist = r2_persist(ledger_dir, args.env)
        if not args.execute:
            print(
                "DRY RUN: nothing is called. Add --execute (and GREENJOBS_RELEASE_TARGET) to run.\n"
            )
        if args.cmd == "stage":
            if args.execute and git_sha() != sha:
                raise GateError(
                    f"checked-out HEAD {git_sha()} is not the staged sha {sha}"
                )
            rel.stage()
        elif args.cmd == "promote":
            srec = (
                json.loads(args.staging_record.read_text(encoding="utf-8"))
                if args.staging_record
                else None
            )
            if args.execute and git_sha() != sha:
                raise GateError(
                    f"checked-out HEAD {git_sha()} is not the promoted sha {sha}"
                )
            rel.promote(srec, args.allow_destructive, args.accept_no_access_staging, args.operator_approval)
        elif args.cmd == "rollback":
            rel.rollback(json.loads(args.record.read_text(encoding="utf-8")))
        elif args.cmd == "recover":
            rel.recover(args.execute)
        elif args.cmd == "bootstrap":
            print(
                json.dumps(
                    rel.bootstrap(args.authorised_by),
                    indent=2,
                    sort_keys=True,
                    default=str,
                )
            )
        elif args.cmd == "unroute":
            rp_ = args.record or (ledger_dir / "deploy_record.json")
            rel.unroute(json.loads(rp_.read_text(encoding="utf-8")) if rp_.is_file() else None)
        print(f"\nrecord: {ledger_dir / 'deploy_record.json'}")
        return 0
    except GateError as e:
        print(f"GATE: {e}", file=sys.stderr)
        return 3
    except StepError as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
