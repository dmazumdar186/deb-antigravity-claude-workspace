"""Pause a high-bounce Instantly campaign, clean its unsent leads, and resume it.

description: Per campaign: pause, run instantly_guard (bounced domains blocklisted, free-mail
             addresses only), pull every never-contacted lead, verify it with Reoon (shared cache,
             bucket main/catchall/drop, global credit cap), move every non-`main` lead (catchall,
             drop, unverified) out of the campaign into one holding lead list, resume, confirm
             status Active. Already-contacted leads are never touched. Dry run by default.
inputs: --campaign-name NAME (repeatable, exact match) or --campaign-id ID (repeatable);
        --verify (spend Reoon credits only, no Instantly writes); --live (verify + act);
        --reoon-budget N (credits across ALL runs, default 1800; tracked in the state file);
        --list-name; --max-hold-frac (default 0.9: refuse to act above it);
        env INSTANTLY_API_KEY, REOON_API_KEY / REOON_TOKEN (or .env).
outputs: JSON summary per campaign on stdout and .tmp/instantly_bounce_fix/run_<date>.json;
         state .tmp/instantly_bounce_fix/state.json; guard state/logs in the same folder;
         Reoon cache .tmp/reoon/cache.jsonl + ledger row in .tmp/reoon_ledger.jsonl per paid run.
         Live API calls: campaign pause/activate, blocklist entries, lead-list create, lead move
         (or add-to-list then delete-from-campaign, delete only after the add is confirmed).

Usage:
    python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "X"            # dry run
    python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "X" --verify   # Reoon only
    python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "X" --live

Directive: directives/lead_sourcing/instantly_bounce_fix.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from execution.infrastructure import instantly_guard as guard  # noqa: E402
from execution.lead_sourcing import reoon_verify as rv  # noqa: E402

API = "https://api.instantly.ai/api/v2"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) instantly-bounce-fix/1.0"
OUT = ROOT / ".tmp" / "instantly_bounce_fix"
STATE = OUT / "state.json"
DEFAULT_LIST = "Holding - unverified (bounce fix 2026-11-23)"
MOVE_BATCH = 200
DELETE_BATCH = 50  # Instantly bulk DELETE /leads removes at most 50 ids per call
ACTIVE, PAUSED = 1, 2


# --------------------------------------------------------------------------- api


class Api:
    """Instantly v2 over requests (urllib's default UA gets a Cloudflare 403). Never logs the key."""

    def __init__(self, key: str, timeout: int = 60):
        self._key = key
        self.timeout = timeout

    def req(self, method: str, path: str, json_body=None, params=None):
        headers = {
            "Authorization": f"Bearer {self._key}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        for attempt in range(5):
            try:
                # json=None sends no body and no Content-Type (Fastify 400s on an empty JSON body).
                r = requests.request(
                    method,
                    API + path,
                    headers=headers,
                    json=json_body,
                    params=params,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                print(
                    f"network error {method} {path}: {exc.__class__.__name__}; retry",
                    file=sys.stderr,
                )
                time.sleep(2**attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2**attempt * 2)
                continue
            if r.status_code >= 400:
                raise ApiError(
                    r.status_code, f"{method} {path} -> {r.status_code}: {r.text[:300]}"
                )
            return r.json() if r.text.strip() else {}
        raise ApiError(None, f"{method} {path}: gave up after retries")


class ApiError(RuntimeError):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def paginate_leads(api, body: dict) -> list[dict]:
    out: list[dict] = []
    cursor, pages = None, 0
    while True:
        b = dict(body, limit=100)
        if cursor:
            b["starting_after"] = cursor
        page = api.req("POST", "/leads/list", b)
        items = page.get("items", [])
        out.extend(items)
        cursor = page.get("next_starting_after")
        pages += 1
        if not cursor or not items:
            return out
        if pages > 1000:
            raise RuntimeError("pagination guard tripped at 1000 pages")


def never_contacted(api, campaign_id: str) -> list[dict]:
    """FILTER_VAL_NOT_CONTACTED, then drop anything with evidence of contact (defence in depth)."""
    leads = paginate_leads(
        api, {"campaign": campaign_id, "filter": "FILTER_VAL_NOT_CONTACTED"}
    )
    return [lead for lead in leads if is_uncontacted(lead)]


def is_uncontacted(lead: dict) -> bool:
    return (
        lead.get("status") not in (-1, -2, 3)
        and not lead.get("timestamp_last_contact")
        and not lead.get("email_reply_count")
        and lead.get("email")
    )


def find_campaign(api, name: str) -> dict:
    items = api.req("GET", "/campaigns", params={"search": name, "limit": 100}).get(
        "items", []
    )
    exact = [c for c in items if c.get("name") == name]
    if len(exact) != 1:
        raise SystemExit(
            f"FATAL: expected 1 campaign named {name!r}, found {len(exact)}"
        )
    return exact[0]


def find_list(api, name: str) -> str | None:
    cursor = None
    for _ in range(50):
        params = {"limit": 100, "search": name}
        if cursor:
            params["starting_after"] = cursor
        page = api.req("GET", "/lead-lists", params=params)
        for item in page.get("items", []):
            if item.get("name") == name:
                return item["id"]
        cursor = page.get("next_starting_after")
        if not cursor or not page.get("items"):
            return None
    return None


# ------------------------------------------------------------------------ reoon


def email_of(lead: dict) -> str:
    return (lead.get("email") or "").strip().lower()


def classify(leads: list[dict], cache: dict[str, dict]) -> dict[str, list[dict]]:
    """Split leads into main / catchall / drop / unverified using reoon_verify's bucket rule."""
    out: dict[str, list[dict]] = {
        "main": [],
        "catchall": [],
        "drop": [],
        "unverified": [],
    }
    for lead in leads:
        res = cache.get(email_of(lead))
        out[rv.bucket(res) if res else "unverified"].append(lead)
    return out


def reoon_balance(key: str) -> int | None:
    try:
        r = requests.get(
            f"{rv.API}/check-account-balance/", params={"key": key}, timeout=20
        )
        return int(r.json().get("remaining_instant_credits"))
    except (requests.RequestException, ValueError, TypeError) as exc:
        print(
            f"WARN: Reoon balance unavailable ({exc.__class__.__name__})",
            file=sys.stderr,
        )
        return None


def verify_emails(
    emails: list[str], cache: dict[str, dict], key: str, workers: int = 8
) -> int:
    """Verify emails (live, paid), append to the shared cache. Returns the error count."""
    lock = threading.Lock()
    errors = 0
    rv.CACHE.parent.mkdir(parents=True, exist_ok=True)

    def work(email: str) -> None:
        nonlocal errors
        res = rv.verify_one(email, key)
        with lock:
            if res["status"] == "error":
                errors += 1
                return
            cache[email] = res
            with open(rv.CACHE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(res) + "\n")

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, emails))
    finally:
        rv.append_ledger(
            {
                "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "src": "instantly_bounce_fix",
                "n_verified": len(emails),
                "n_errors": errors,
                "credits_est": len(emails) * rv.CREDITS_PER_EMAIL,
            }
        )
    return errors


# ------------------------------------------------------------------------ moves


def wait_job(api, job: dict, timeout: float = 300) -> dict:
    job_id = job.get("id")
    if not job_id:
        return job
    deadline = time.time() + timeout
    while time.time() < deadline:
        cur = api.req("GET", f"/background-jobs/{job_id}")
        if cur.get("status") in ("success", "failed"):
            return cur
        time.sleep(3)
    return {"status": "timeout", "id": job_id}


def list_emails(api, list_id: str) -> set[str]:
    return {email_of(x) for x in paginate_leads(api, {"list_id": list_id})}


def move_via_endpoint(api, campaign_id: str, list_id: str, batch: list[dict]) -> str:
    """POST /leads/move for exactly these ids. limit + filter cap the blast radius if ids were ignored."""
    job = api.req(
        "POST",
        "/leads/move",
        {
            "ids": [lead["id"] for lead in batch],
            "campaign": campaign_id,
            "filter": "FILTER_VAL_NOT_CONTACTED",
            "limit": len(batch),
            "to_list_id": list_id,
        },
    )
    return wait_job(api, job).get("status", "unknown")


def add_then_delete(api, campaign_id: str, list_id: str, batch: list[dict]) -> dict:
    """Fallback: add to the list, confirm each email is in it, delete ONLY the confirmed ones."""
    payload = [
        {
            "email": lead["email"],
            "first_name": lead.get("first_name") or "",
            "last_name": lead.get("last_name") or "",
            "company_name": lead.get("company_name") or "",
            "website": lead.get("website") or "",
            "personalization": lead.get("personalization") or "",
            "custom_variables": {
                k: v
                for k, v in (lead.get("payload") or {}).items()
                if isinstance(v, (str, int, float, bool)) or v is None
            },
        }
        for lead in batch
    ]
    api.req(
        "POST",
        "/leads/add",
        {
            "list_id": list_id,
            "leads": payload,
            "skip_if_in_workspace": False,
            "skip_if_in_list": True,
        },
    )
    in_list = list_emails(api, list_id)
    confirmed = [lead for lead in batch if email_of(lead) in in_list]
    deleted = 0
    for i in range(0, len(confirmed), DELETE_BATCH):
        ids = [lead["id"] for lead in confirmed[i : i + DELETE_BATCH]]
        deleted += int(
            api.req("DELETE", "/leads", {"campaign_id": campaign_id, "ids": ids}).get(
                "count"
            )
            or 0
        )
    return {
        "added_confirmed": len(confirmed),
        "unconfirmed": len(batch) - len(confirmed),
        "deleted": deleted,
    }


def hold_leads(
    api, campaign_id: str, list_id: str, hold: list[dict], log: dict
) -> None:
    """Move `hold` out of the campaign into the list; canary of 1 first; verify after each batch."""
    log.setdefault("method", None)
    batches = [hold[:1]] + [
        hold[1 + i : 1 + i + MOVE_BATCH] for i in range(0, len(hold) - 1, MOVE_BATCH)
    ]
    for batch in [b for b in batches if b]:
        ids = {lead["id"] for lead in batch}
        before = {lead["id"] for lead in paginate_leads(api, {"campaign": campaign_id})}
        status = "skipped"
        if log["method"] in (None, "move"):
            try:
                status = move_via_endpoint(api, campaign_id, list_id, batch)
            except ApiError as exc:
                status = f"error {exc.status}"
        if status == "success":
            after = {
                lead["id"] for lead in paginate_leads(api, {"campaign": campaign_id})
            }
            gone = before - after
            if gone - ids:
                raise SystemExit(
                    f"FATAL: move removed {len(gone - ids)} lead(s) not asked for; "
                    f"they are in list {list_id}. Campaign left paused."
                )
            still = ids & after
            in_list = list_emails(api, list_id)
            missing = [
                lead
                for lead in batch
                if lead["id"] in gone and email_of(lead) not in in_list
            ]
            if missing:
                raise SystemExit(
                    f"FATAL: {len(missing)} moved lead(s) not found in list {list_id}. Campaign left paused."
                )
            log["method"] = "move"
            log["moved"] = log.get("moved", 0) + len(ids & gone)
            if (
                still
            ):  # job reported success but some stayed: finish them with the safe fallback
                rest = [lead for lead in batch if lead["id"] in still]
                res = add_then_delete(api, campaign_id, list_id, rest)
                log["fallback_deleted"] = (
                    log.get("fallback_deleted", 0) + res["deleted"]
                )
                log["unconfirmed"] = log.get("unconfirmed", 0) + res["unconfirmed"]
            continue
        if log["method"] == "move":
            raise SystemExit(
                f"FATAL: move worked earlier but now returned {status}. Campaign left paused."
            )
        log["method"] = "add_then_delete"
        log["move_error"] = status
        res = add_then_delete(api, campaign_id, list_id, batch)
        log["fallback_deleted"] = log.get("fallback_deleted", 0) + res["deleted"]
        log["unconfirmed"] = log.get("unconfirmed", 0) + res["unconfirmed"]


# ------------------------------------------------------------------------- run


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"campaigns": {}, "reoon_spent": 0}


def save_state(state: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def run_guard(campaign_id: str, live: bool) -> dict:
    argv = [
        campaign_id,
        "--api-key-env",
        "INSTANTLY_API_KEY",
        "--state-file",
        str(OUT / "guard_state.json"),
        "--log-dir",
        str(OUT / "logs"),
    ]
    if live:
        argv.append("--no-dry-run")
    s = guard.run(guard.build_parser().parse_args(argv))
    return {
        k: s.get(k)
        for k in (
            "bounced_total",
            "bounced_new",
            "domains_to_blocklist",
            "emails_to_blocklist",
            "shared_domains_skipped",
            "blocklisted",
            "would_blocklist",
            "dead_leads",
            "deleted",
            "would_delete",
        )
    }


def set_status(api, campaign_id: str, action: str, want: int) -> int:
    api.req("POST", f"/campaigns/{campaign_id}/{action}")
    status = None
    for _ in range(10):
        status = api.req("GET", f"/campaigns/{campaign_id}").get("status")
        if status == want:
            return status
        time.sleep(2)
    return status


def plan_campaign(api, campaign: dict, cache: dict) -> dict:
    leads = never_contacted(api, campaign["id"])
    buckets = classify(leads, cache)
    hold = buckets["catchall"] + buckets["drop"] + buckets["unverified"]
    return {"leads": leads, "buckets": buckets, "hold": hold}


def process(
    api,
    campaign: dict,
    mode: str,
    state: dict,
    cache: dict,
    list_name: str,
    max_hold_frac: float,
) -> dict:
    """mode: dry | verify | live. Verification already happened before this is called."""
    cid = campaign["id"]
    cst = state["campaigns"].setdefault(cid, {"name": campaign["name"]})
    plan = plan_campaign(api, campaign, cache)
    b = plan["buckets"]
    summary = {
        "campaign": campaign["name"],
        "id": cid,
        "status_before": campaign.get("status"),
        "never_contacted": len(plan["leads"]),
        "verified": len(plan["leads"]) - len(b["unverified"]),
        "kept_main": len(b["main"]),
        "held_catchall": len(b["catchall"]),
        "held_drop": len(b["drop"]),
        "held_unverified": len(b["unverified"]),
        "sample_hold": [
            f"{email_of(x)} [{k}]"
            for k in ("catchall", "drop", "unverified")
            for x in b[k][:3]
        ],
        "sample_keep": [email_of(x) for x in b["main"][:3]],
    }
    guard_plan = run_guard(cid, live=False)
    summary["guard_plan"] = guard_plan
    guard_work = (guard_plan.get("would_blocklist") or 0) + (
        guard_plan.get("would_delete") or 0
    )
    frac = len(plan["hold"]) / len(plan["leads"]) if plan["leads"] else 0.0
    summary["hold_fraction"] = round(frac, 3)
    pending_resume = cst.get("paused_by_us") and not cst.get("resumed_at")
    if not plan["hold"] and not guard_work and not pending_resume:
        summary["action"] = "noop"
        summary["status_after"] = campaign.get("status")
        return summary
    if frac > max_hold_frac:
        summary["action"] = (
            f"refused: would hold {frac:.0%} > {max_hold_frac:.0%} of never-contacted leads"
        )
        return summary
    if mode != "live":
        summary["action"] = (
            f"{mode}: would pause, guard, hold {len(plan['hold'])}, resume"
        )
        return summary

    # ---- live ----
    if campaign.get("status") == ACTIVE and not cst.get("paused_by_us"):
        cst.update(
            orig_status=ACTIVE,
            paused_by_us=True,
            resumed_at=None,
            paused_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        )
        save_state(state)
        summary["status_paused"] = set_status(api, cid, "pause", PAUSED)
    summary["guard"] = run_guard(cid, live=True) if guard_work else guard_plan
    # Re-plan after pausing: nothing can have been contacted since, and the guard may have deleted leads.
    plan = plan_campaign(api, campaign, cache)
    if plan["hold"]:
        list_id = state.get("list_id") or find_list(api, list_name)
        if not list_id:
            list_id = api.req("POST", "/lead-lists", {"name": list_name})["id"]
        state["list_id"] = list_id
        save_state(state)
        move_log: dict = {}
        hold_leads(api, cid, list_id, plan["hold"], move_log)
        summary["hold_result"] = move_log
        if move_log.get("unconfirmed"):
            save_state(state)
            raise SystemExit(f"FATAL: {move_log['unconfirmed']} lead(s) could not be confirmed in the holding "
                             f"list, so they were left in {campaign['name']}; campaign left PAUSED. Re-run.")
        cst.setdefault("held_emails", [])
        cst["held_emails"] = sorted(
            set(cst["held_emails"]) | {email_of(x) for x in plan["hold"]}
        )
    if cst.get("paused_by_us") and cst.get("orig_status") == ACTIVE:
        summary["status_after"] = set_status(api, cid, "activate", ACTIVE)
        if summary["status_after"] != ACTIVE:
            raise SystemExit(
                f"FATAL: {campaign['name']} did not return to Active "
                f"(status {summary['status_after']})"
            )
        cst.update(
            paused_by_us=False,
            resumed_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        )
    else:
        summary["status_after"] = api.req("GET", f"/campaigns/{cid}").get("status")
    save_state(state)
    summary["action"] = "fixed"
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Pause, clean unsent leads, resume. Dry run by default."
    )
    ap.add_argument("--campaign-name", action="append", default=[])
    ap.add_argument("--campaign-id", action="append", default=[])
    g = ap.add_mutually_exclusive_group()
    g.add_argument(
        "--verify", action="store_true", help="spend Reoon credits; no Instantly writes"
    )
    g.add_argument("--live", action="store_true", help="verify and act on Instantly")
    ap.add_argument(
        "--reoon-budget",
        type=int,
        default=1800,
        help="credits across all runs (state file)",
    )
    ap.add_argument("--list-name", default=DEFAULT_LIST)
    ap.add_argument("--max-hold-frac", type=float, default=0.9)
    a = ap.parse_args(argv)
    if not a.campaign_name and not a.campaign_id:
        ap.error("give --campaign-name or --campaign-id")
    mode = "live" if a.live else "verify" if a.verify else "dry"
    key = os.environ.get("INSTANTLY_API_KEY", "").strip()
    if not key:
        sys.exit("INSTANTLY_API_KEY not set")
    api = Api(key)
    state = load_state()
    campaigns = [find_campaign(api, n) for n in a.campaign_name]
    campaigns += [api.req("GET", f"/campaigns/{cid}") for cid in a.campaign_id]

    # Reoon: verify every uncached never-contacted email, in campaign order, under the global budget.
    cache = rv.load_cache()
    uncached: list[str] = []
    for c in campaigns:
        for lead in never_contacted(api, c["id"]):
            e = email_of(lead)
            if e not in cache and e not in uncached:
                uncached.append(e)
    remaining_budget = max(0, a.reoon_budget - int(state.get("reoon_spent", 0)))
    todo = uncached[:remaining_budget]
    reoon = {
        "uncached": len(uncached),
        "budget_left_before": remaining_budget,
        "to_verify": len(todo),
    }
    if mode in ("verify", "live") and todo:
        rkey = rv.api_key()
        reoon["balance_before"] = reoon_balance(rkey)
        state["reoon_spent"] = int(state.get("reoon_spent", 0)) + len(todo)
        save_state(
            state
        )  # count the spend before making it: a crash never re-spends the budget
        reoon["errors"] = verify_emails(todo, cache, rkey)
        reoon["balance_after"] = reoon_balance(rkey)
        print(
            f"Reoon instant credits: before {reoon['balance_before']}, after {reoon['balance_after']}",
            file=sys.stderr,
        )
    else:
        reoon["spent"] = 0

    results = [
        process(api, c, mode, state, cache, a.list_name, a.max_hold_frac)
        for c in campaigns
    ]
    report = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "mode": mode,
        "reoon": reoon,
        "reoon_spent_total": state.get("reoon_spent", 0),
        "campaigns": results,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"run_{dt.date.today().isoformat()}.json"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(report) + "\n")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
