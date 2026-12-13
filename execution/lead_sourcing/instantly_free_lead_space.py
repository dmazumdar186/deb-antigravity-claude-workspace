"""
description: Free Instantly lead slots in the shared workspace, touching ONLY Debanjan's campaigns (custom tag label
             starting "deb", any case). Backs up every one of those leads (JSONL + re-uploadable CSV), classifies them
             into A (nothing lost), B (never emailed, active campaign) and KEEP, and deletes A+B one by one only with
             --apply. Default is a dry run: reads only, writes the backup and the plan, deletes nothing.
inputs:  env INSTANTLY_API_KEY. Phases (subcommands):
           plan       (default) scope + backup + classification + per-campaign table; writes plan_<date>.json
           apply      --plan PATH --confirm go : DELETE /leads/{id} for every A/B id in the plan, <= --rate leads/s,
                      re-fetching each lead first (campaign must still be one of mine, class must still be A/B)
           readback   --plan PATH : re-count my leads and report before / deleted / after
outputs: <out>/backup_my_leads_<date>.jsonl, backup_my_leads_<date>.csv, plan_<date>.json, deleted_<date>.csv,
         failures_<date>.csv, ledger.jsonl (default out: .tmp/instantly_free_space/, gitignored: holds PII)
usage:
    python3 execution/lead_sourcing/instantly_free_lead_space.py plan
    python3 execution/lead_sourcing/instantly_free_lead_space.py apply --plan <plan.json> --confirm go
    python3 execution/lead_sourcing/instantly_free_lead_space.py readback --plan <plan.json>
Directive: directives/lead_sourcing/instantly_free_lead_space.md

Scope rules (operator 2026-12-13): campaigns are matched by tag id only (GET /campaigns?tag_ids=<id> plus any
campaign whose email_tag_list holds a deb tag id), never by name. STOP (exit 3) if no deb tag exists or a tag filter
returns every campaign in the workspace (filter ignored = whole workspace in scope).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

API = "https://api.instantly.ai/api/v2"
DEFAULT_OUT = ROOT / ".tmp" / "instantly_free_space"
EXPECTED_TOTAL = 4552
STATUS_ACTIVE, STATUS_COMPLETED = 1, 3
STATUS_A_TERMINAL = {-1: "bounced", -2: "unsubscribed", -3: "skipped"}
BASE_CSV = [
    "email",
    "first_name",
    "last_name",
    "company_name",
    "website",
    "campaign_name",
    "status",
    "last_step_id",
]

_session = requests.Session()


class ApiError(RuntimeError):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def req(method: str, path: str, *, tries: int = 6, **kw):
    key = os.environ.get("INSTANTLY_API_KEY", "").strip()
    if not key:
        sys.exit("INSTANTLY_API_KEY not set")
    last = ""
    for a in range(tries):
        try:
            r = _session.request(
                method,
                API + path,
                headers={"Authorization": "Bearer " + key},
                timeout=60,
                **kw,
            )
        except requests.RequestException as exc:
            last = exc.__class__.__name__
            time.sleep(min(2**a, 30))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            last = f"HTTP {r.status_code}"
            wait = float(r.headers.get("Retry-After") or 0) or min(2**a * 2, 60)
            time.sleep(wait)
            continue
        if r.status_code >= 400:
            raise ApiError(
                r.status_code, f"{method} {path} {r.status_code} {r.text[:200]}"
            )
        return r.json() if r.text.strip() else {}
    raise ApiError(0, f"{method} {path}: gave up after {tries} tries ({last})")


def paged_get(path: str, params: dict | None = None) -> list[dict]:
    out, after, seen = [], None, set()
    while True:
        p = dict(params or {}, limit=100)
        if after:
            p["starting_after"] = after
        j = req("GET", path, params=p)
        out += j.get("items", [])
        after = j.get("next_starting_after")
        if not after or after in seen:
            return out
        seen.add(after)


def leads_for_campaign(cid: str) -> list[dict]:
    out, after, seen = [], None, set()
    while True:
        body = {"campaign": cid, "limit": 100}
        if after:
            body["starting_after"] = after
        j = req("POST", "/leads/list", json=body)
        out += j.get("items", [])
        after = j.get("next_starting_after")
        if not after or after in seen:
            return out
        seen.add(after)


# --------------------------------------------------------------------------- scope
def find_my_campaigns() -> tuple[dict[str, str], dict[str, dict], int]:
    """Return (deb tags id->label, my campaigns id->campaign, total workspace campaigns). Exit 3 on a STOP rule."""
    tags = paged_get("/custom-tags")
    deb = {
        t["id"]: t.get("label", "")
        for t in tags
        if str(t.get("label", "")).strip().lower().startswith("deb")
    }
    if not deb:
        print(
            "STOP: no custom tag whose label starts with 'deb' exists in this workspace",
            file=sys.stderr,
        )
        sys.exit(3)
    all_camps = {c["id"]: c for c in paged_get("/campaigns")}
    mine: dict[str, dict] = {}
    for tid, label in deb.items():
        hits = paged_get("/campaigns", {"tag_ids": tid})
        if all_camps and len(hits) >= len(all_camps):
            print(
                f"STOP: tag filter '{label}' returned {len(hits)} campaigns = every campaign in the workspace "
                f"({len(all_camps)}); the filter looks ignored",
                file=sys.stderr,
            )
            sys.exit(3)
        for c in hits:
            mine[c["id"]] = c
    for cid, c in all_camps.items():
        if set(c.get("email_tag_list") or []) & set(deb):
            mine.setdefault(cid, c)
    # The tag filter's hits must be real campaigns of this workspace; refresh each from the full list.
    mine = {cid: all_camps.get(cid, c) for cid, c in mine.items()}
    return deb, mine, len(all_camps)


# --------------------------------------------------------------------------- classification
def last_step(lead: dict):
    s = lead.get("status_summary")
    return s.get("lastStep") if isinstance(s, dict) else None


def has_reply_or_interest(lead: dict) -> bool:
    # lt_interest_status 0 is a real value (out of office): test for None, not truthiness.
    return bool(lead.get("email_reply_count")) or lead.get(
        "lt_interest_status"
    ) not in (None, "")


def stopped_for_company(lead: dict) -> bool:
    return "domain_complete" in json.dumps(lead.get("status_summary") or {})


def classify(lead: dict, my_campaigns: dict[str, dict]) -> tuple[str, str]:
    """Return (class, reason). class in A, B, KEEP."""
    cid = lead.get("campaign")
    if cid not in my_campaigns:
        return "KEEP", "not_my_campaign"
    if has_reply_or_interest(lead):
        return "KEEP", "replied_or_interest"
    st = lead.get("status")
    if st == STATUS_COMPLETED:
        # Lesson 2026-11-10: Completed also covers colleagues of a replier stopped for company, never emailed.
        if not lead.get("timestamp_last_contact") or stopped_for_company(lead):
            return "KEEP", "completed_but_never_sent"
        return "A", "completed"
    if st in STATUS_A_TERMINAL:
        return "A", STATUS_A_TERMINAL[st]
    if st == STATUS_ACTIVE:
        if last_step(lead):
            return "KEEP", "mid_sequence"
        if my_campaigns[cid].get("status") != 1:
            return "KEEP", "never_emailed_campaign_not_active"
        if lead.get("timestamp_last_contact"):
            return "KEEP", "no_laststep_but_contacted"
        return "B", "never_emailed"
    return "KEEP", f"status_{st}"


# --------------------------------------------------------------------------- backup
def csv_cell(v):
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    s = "" if v is None else str(v)
    return (
        "'" + s
        if s[:1] in ("=", "+", "-", "@")
        and not s.lstrip("-").replace(".", "", 1).isdigit()
        else s
    )


def write_backup(
    leads: list[dict], camps: dict[str, dict], out: Path, today: str
) -> tuple[Path, Path]:
    jpath, cpath = (
        out / f"backup_my_leads_{today}.jsonl",
        out / f"backup_my_leads_{today}.csv",
    )
    with open(jpath, "w", encoding="utf-8") as fh:
        for l in leads:
            fh.write(
                json.dumps(
                    dict(l, campaign_name=camps[l["campaign"]].get("name", "")),
                    ensure_ascii=False,
                )
                + "\n"
            )
    pkeys = sorted({k for l in leads for k in (l.get("payload") or {})})
    pcols = [(k, k if k not in BASE_CSV else f"payload_{k}") for k in pkeys]
    with open(cpath, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(BASE_CSV + ["lead_id", "campaign_id"] + [c for _, c in pcols])
        for l in leads:
            ls = last_step(l) or {}
            p = l.get("payload") or {}
            w.writerow(
                [
                    csv_cell(x)
                    for x in (
                        l.get("email"),
                        l.get("first_name"),
                        l.get("last_name"),
                        l.get("company_name"),
                        l.get("website"),
                        camps[l["campaign"]].get("name", ""),
                        l.get("status"),
                        ls.get("stepID"),
                        l.get("id"),
                        l.get("campaign"),
                        *[p.get(k) for k, _ in pcols],
                    )
                ]
            )
    return jpath, cpath


def verify_backup(jpath: Path, cpath: Path, ids: set[str]) -> None:
    jids = [
        json.loads(line)["id"]
        for line in jpath.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with open(cpath, newline="", encoding="utf-8") as fh:
        cids = [r["lead_id"] for r in csv.DictReader(fh)]
    ok = len(jids) == len(cids) == len(ids) and set(jids) == set(cids) == ids
    print(
        f"backup re-read: jsonl {len(jids)} rows, csv {len(cids)} rows, fetched {len(ids)} -> "
        f"{'MATCH' if ok else 'MISMATCH'}"
    )
    if not ok:
        print("STOP: backup does not match the fetched leads", file=sys.stderr)
        sys.exit(4)


# --------------------------------------------------------------------------- phases
def fetch_my_leads(camps: dict[str, dict]) -> list[dict]:
    leads, by_id = [], {}
    for cid in sorted(camps, key=lambda c: camps[c].get("name", "")):
        for l in leads_for_campaign(cid):
            if (
                l.get("campaign") in camps and l.get("id") not in by_id
            ):  # re-check the lead record itself
                by_id[l["id"]] = l
                leads.append(l)
    return leads


def campaign_eligibility(leads, camps, min_reply_rate: float, almost_over: float, exclude_name: str) -> dict:
    """Operator 2026-12-13: clear non-active campaigns; prune an ACTIVE campaign only if it is almost over
    (share of leads still in sequence <= almost_over) or its reply rate (replied / contacted leads) < min_reply_rate.
    Campaigns whose name matches exclude_name (Jacob Tyler / JT) are never pruned (name used only to narrow)."""
    agg: dict[str, Counter] = defaultdict(Counter)
    for l in leads:
        c = agg[l["campaign"]]
        c["n"] += 1
        c["contacted"] += bool(l.get("timestamp_last_contact"))
        c["replied"] += bool(l.get("email_reply_count"))
        c["in_seq"] += l.get("status") == STATUS_ACTIVE
    out = {}
    for cid, camp in camps.items():
        c = agg[cid]
        rate = c["replied"] / c["contacted"] if c["contacted"] else 0.0
        in_seq = c["in_seq"] / c["n"] if c["n"] else 0.0
        if exclude_name and re.search(exclude_name, camp.get("name", ""), re.I):
            prune, why = False, "excluded_by_name"
        elif camp.get("status") != 1:
            prune, why = True, "not_active"
        elif c["contacted"] and rate < min_reply_rate:
            prune, why = True, "active_low_reply"
        elif in_seq <= almost_over:
            prune, why = True, "active_almost_over"
        else:
            prune, why = False, "active_keep"
        out[cid] = {"prune": prune, "why": why, "reply_rate": round(rate, 5), "in_seq": round(in_seq, 4),
                    "contacted": c["contacted"], "replied": c["replied"], "n": c["n"]}
    return out


def cmd_plan(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    deb, camps, n_ws = find_my_campaigns()
    print(
        f"deb tags: {', '.join(sorted(deb.values()))} | my campaigns {len(camps)} of {n_ws} in workspace"
    )
    leads = fetch_my_leads(camps)
    jpath, cpath = write_backup(leads, camps, out, today)
    verify_backup(jpath, cpath, {l["id"] for l in leads})

    elig = campaign_eligibility(leads, camps, a.min_reply_rate, a.almost_over, a.exclude_name)
    rows: dict[str, Counter] = defaultdict(Counter)
    reasons: Counter = Counter()
    plan_ids: list[dict] = []
    for l in leads:
        cls, why = classify(l, camps)
        if cls in ("A", "B") and not elig[l["campaign"]]["prune"]:
            cls, why = "KEEP", "campaign_not_pruned"
        rows[l["campaign"]][cls] += 1
        reasons[f"{cls}:{why}"] += 1
        if cls in ("A", "B"):
            plan_ids.append(
                {"id": l["id"], "campaign": l["campaign"], "class": cls, "reason": why}
            )

    print(
        f"\n{'campaign':60s} {'st':>3s} {'reply%':>6s} {'inseq%':>6s} {'prune':16s} {'A':>6s} {'B':>6s} {'keep':>6s} {'total':>6s}"
    )
    tot = Counter()
    for cid in sorted(camps, key=lambda c: camps[c].get("name", "")):
        r = rows[cid]
        tot.update(r)
        print(
            f"{camps[cid].get('name', '?')[:60]:60s} {camps[cid].get('status', ''):>3} "
            f"{elig[cid]['reply_rate'] * 100:6.2f} {elig[cid]['in_seq'] * 100:6.1f} {elig[cid]['why']:16s} {r['A']:6d} {r['B']:6d} "
            f"{r['KEEP']:6d} {sum(r.values()):6d}"
        )
    print(
        f"{'TOTAL':60s} {'':3s} {'':6s} {'':6s} {'':16s} {tot['A']:6d} {tot['B']:6d} {tot['KEEP']:6d} {sum(tot.values()):6d}"
    )
    print("\nby reason: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())))
    ab = tot["A"] + tot["B"]
    dev = (ab - EXPECTED_TOTAL) / EXPECTED_TOTAL
    print(
        f"\nA+B {ab} vs expected {EXPECTED_TOTAL}: {dev:+.1%}"
        + ("  ** MORE THAN 10% AWAY **" if abs(dev) > 0.10 else "")
    )

    plan = {
        "date": today,
        "deb_tags": deb,
        "campaigns": {c: camps[c].get("name", "") for c in camps},
        "campaign_status": {c: camps[c].get("status") for c in camps},
        "eligibility": elig,
        "rules": {"min_reply_rate": a.min_reply_rate, "almost_over": a.almost_over, "exclude_name": a.exclude_name},
        "before": len(leads),
        "counts": dict(tot),
        "reasons": dict(reasons),
        "delete": plan_ids,
        "backup": [str(jpath), str(cpath)],
    }
    ppath = out / f"plan_{today}.json"
    ppath.write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(f"plan {ppath}\nbackup {jpath}\n       {cpath}")
    _ledger(
        out,
        {
            "phase": "plan",
            "before": len(leads),
            "A": tot["A"],
            "B": tot["B"],
            "keep": tot["KEEP"],
        },
    )
    return 0


class Pacer:
    def __init__(self, per_sec: float):
        self.gap, self.next, self.lock = (
            1.0 / per_sec,
            time.monotonic(),
            threading.Lock(),
        )

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if self.next > now:
                time.sleep(self.next - now)
            self.next = max(self.next, now) + self.gap


def delete_one(item: dict, camps: dict[str, dict]) -> tuple[str, str]:
    """Re-fetch, re-check, delete. Return (outcome, detail)."""
    try:
        lead = req("GET", f"/leads/{item['id']}")
    except ApiError as e:
        if e.status == 404:
            return "already_gone", "404 on re-check"
        return "failed", str(e)[:160]
    if lead.get("campaign") not in camps:
        return "skipped_not_mine", f"campaign now {lead.get('campaign')}"
    cls, why = classify(lead, camps)
    if cls not in ("A", "B"):
        return "skipped_changed", f"now {cls}:{why}"
    try:
        req("DELETE", f"/leads/{item['id']}")
    except ApiError as e:
        if e.status == 404:
            return "already_gone", "404 on delete"
        return "failed", str(e)[:160]
    return "deleted", f"{cls}:{why}"


def cmd_apply(a) -> int:
    if a.confirm != "go":
        sys.exit("apply needs --confirm go (the operator's word)")
    out = Path(a.out)
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    for b in plan["backup"]:
        if not Path(b).is_file() or Path(b).stat().st_size == 0:
            sys.exit(f"STOP: backup missing: {b}")
    # Scope is re-derived live (tags, not the plan file), and must be a subset of the planned campaigns.
    _, live, _ = find_my_campaigns()
    camps = {c: live[c] for c in live if c in plan["campaigns"]}
    items = [i for i in plan["delete"] if i["campaign"] in camps]
    if a.limit:
        items = items[: a.limit]
    today = dt.date.today().isoformat()
    dpath, fpath = out / f"deleted_{today}.csv", out / f"failures_{today}.csv"
    done = set()
    if dpath.exists():  # idempotent re-run: skip ids already logged as deleted/gone
        with open(dpath, newline="", encoding="utf-8") as fh:
            done = {
                r["id"]
                for r in csv.DictReader(fh)
                if r["outcome"] in ("deleted", "already_gone")
            }
    todo = [i for i in items if i["id"] not in done]
    print(f"apply: {len(todo)} to process ({len(done)} already done), rate {a.rate}/s")
    pacer, counts, failures = Pacer(a.rate), Counter(), []
    new = not dpath.exists()
    with open(dpath, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(
                [
                    "ts",
                    "id",
                    "campaign_id",
                    "campaign_name",
                    "class",
                    "outcome",
                    "detail",
                ]
            )
        for n, item in enumerate(todo, 1):
            pacer.wait()
            outcome, detail = delete_one(item, camps)
            counts[outcome] += 1
            w.writerow(
                [
                    dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    item["id"],
                    item["campaign"],
                    plan["campaigns"].get(item["campaign"], ""),
                    item["class"],
                    outcome,
                    detail,
                ]
            )
            fh.flush()
            if outcome == "failed":
                failures.append(item)
            if n % 250 == 0:
                print(f"  {n}/{len(todo)} {dict(counts)}", flush=True)
        if failures:  # one retry each
            print(f"retrying {len(failures)} failures once")
            still = []
            for item in failures:
                pacer.wait()
                outcome, detail = delete_one(item, camps)
                counts[f"retry_{outcome}"] += 1
                w.writerow(
                    [
                        dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                        item["id"],
                        item["campaign"],
                        plan["campaigns"].get(item["campaign"], ""),
                        item["class"],
                        outcome,
                        "retry: " + detail,
                    ]
                )
                if outcome == "failed":
                    still.append((item, detail))
            with open(fpath, "w", newline="", encoding="utf-8") as ff:
                fw = csv.writer(ff)
                fw.writerow(["id", "campaign_id", "class", "error"])
                for item, detail in still:
                    fw.writerow([item["id"], item["campaign"], item["class"], detail])
            print(f"failures after retry: {len(still)} -> {fpath}")
    print(f"apply done: {dict(counts)} | log {dpath}")
    _ledger(out, {"phase": "apply", **counts})
    return 0


def cmd_readback(a) -> int:
    out = Path(a.out)
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    _, live, _ = find_my_campaigns()
    after = len(fetch_my_leads(live))
    deleted = 0
    for p in sorted(out.glob("deleted_*.csv")):
        with open(p, newline="", encoding="utf-8") as fh:
            deleted += sum(1 for r in csv.DictReader(fh) if r["outcome"] == "deleted")
    print(
        f"before {plan['before']} | deleted {deleted} | after {after} | before-deleted {plan['before'] - deleted} "
        f"(difference {after - (plan['before'] - deleted):+d}: leads added/removed by others since the plan)"
    )
    _ledger(
        out,
        {
            "phase": "readback",
            "before": plan["before"],
            "deleted": deleted,
            "after": after,
        },
    )
    return 0


def _ledger(out: Path, row: dict) -> None:
    with open(out / "ledger.jsonl", "a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "ts": dt.datetime.now(dt.timezone.utc).isoformat(
                        timespec="seconds"
                    ),
                    **row,
                }
            )
            + "\n"
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Free lead slots in Debanjan's Instantly campaigns (dry run default)"
    )
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    sub = ap.add_subparsers(dest="cmd")
    pp = sub.add_parser("plan")
    pp.add_argument("--min-reply-rate", type=float, default=0.001, help="active campaigns below this are pruned")
    pp.add_argument("--almost-over", type=float, default=0.25,
                    help="active campaigns with <= this share of leads still in sequence are pruned")
    pp.add_argument("--exclude-name", default=r"jacob|tyler|taylor", help="regex; matching campaigns never pruned")
    pa = sub.add_parser("apply")
    pa.add_argument("--plan", required=True)
    pa.add_argument("--confirm", default="")
    pa.add_argument(
        "--rate",
        type=float,
        default=5.0,
        help="leads per second (each = 1 GET + 1 DELETE)",
    )
    pa.add_argument(
        "--limit", type=int, default=0, help="process only the first N (smoke test)"
    )
    pr = sub.add_parser("readback")
    pr.add_argument("--plan", required=True)
    a = ap.parse_args(argv)
    if a.cmd is None:  # bare call = plan with its defaults
        a = ap.parse_args([*(argv or sys.argv[1:]), "plan"])
    if a.cmd == "apply":
        return cmd_apply(a)
    if a.cmd == "readback":
        return cmd_readback(a)
    return cmd_plan(a)


if __name__ == "__main__":
    sys.exit(main())
