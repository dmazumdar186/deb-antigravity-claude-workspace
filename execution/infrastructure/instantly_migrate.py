"""
description: Move the operator's Instantly data to another workspace. export = read-only pull of one owner's campaigns, leads, emails, inbox settings, lists, tags, labels, blocklist, webhooks and analytics to resumable JSONL; verify = second independent pull, ID-set diff and source-count check; pack = checksummed archive parts; check-archive = prove the parts hold the export; by-campaign = one readable folder per campaign with its leads, email copies and settings; restore = rebuild in the new workspace, with follow-up drafts for people partway through an active campaign (dry run unless --apply; leaves every campaign a draft). Cutover, each a dry run unless --apply: pause = check the new account, record which campaigns are active, pause them; release = delete the moved inboxes from the source, which Instantly requires before they can be connected elsewhere; go-live = switch on what was active, follow-up drafts 3 days after the pause.
inputs: env INSTANTLY_API_KEY (source; written to only by pause and release); env INSTANTLY_NEW_API_KEY (target: pause, restore, release, go-live); --dir
outputs: <dir>/data/** JSONL, <dir>/verify_report.json, <dir>/parts/** + SHA256SUMS, <dir>/by_campaign/<campaign>/{leads.csv,email_copies.html,campaign_settings.json}, <dir>/restore_state.json
usage:
    python3 execution/infrastructure/instantly_migrate.py export
    python3 execution/infrastructure/instantly_migrate.py verify
    python3 execution/infrastructure/instantly_migrate.py pack
    python3 execution/infrastructure/instantly_migrate.py check-archive --parts <downloaded dir>
    python3 execution/infrastructure/instantly_migrate.py by-campaign
    python3 execution/infrastructure/instantly_migrate.py restore            # dry run
    python3 execution/infrastructure/instantly_migrate.py restore --apply
    python3 execution/infrastructure/instantly_migrate.py pause|release|go-live --dir <final export> [--apply]
Directive: directives/infrastructure/instantly_migrate.md
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import sys
import tarfile
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.instantly.ai/api/v2/"
DEFAULT_DIR = ROOT / ".tmp" / "instantly_export"
# Ownership in the shared workspace: tag first (campaignFilter.ts, 2026-11-10), then the untagged JT campaigns.
MINE_TAG = re.compile(r"^(Deb|JT$)")
MINE_NAME = re.compile(r"^(JT - |DM_Jacob Tyler)")
OTHER_TAG = re.compile(r"^(Siva|EM$)")
R_CAMPAIGN = 2
IDLE = (0, 2, 3)  # draft, paused, completed: every other campaign status sends or can start again by itself
FOLLOWUP_DAYS = 3
PART_BYTES = 5_000_000
CAMPAIGN_FIELDS = ("name pl_value is_evergreen campaign_schedule sequences email_gap random_wait_max text_only "
                   "first_email_text_only daily_limit stop_on_reply link_tracking open_tracking stop_on_auto_reply "
                   "daily_max_leads prioritize_new_leads auto_variant_select match_lead_esp stop_for_company "
                   "insert_unsubscribe_header same_domain_sender_failover allow_risky_contacts disable_bounce_protect "
                   "limit_emails_per_company_override cc_list bcc_list provider_routing_rules").split()
SUB_FIELDS = ("name conditions subsequence_schedule sequences auto_variant_select daily_limit_mode daily_limit "
              "ignore_account_daily_limit").split()
ACCOUNT_FIELDS = ("first_name last_name warmup daily_limit enable_slow_ramp inbox_placement_test_limit sending_gap "
                  "signature reply_to").split()
# "the message below" points at a quoted thread, which a new email does not have.
BELOW = re.compile(r"(\{\{\s*RANDOM\s*\|[^{}]*\}\}|message|email|note)(?:\s|&nbsp;)+below\b", re.I)
STD_PAYLOAD = {"email", "firstName", "lastName", "companyName", "jobTitle", "website", "phone", "personalization"}


class Client:
    def __init__(self, env: str):
        key = os.environ.get(env, "").strip()
        if not key:
            sys.exit(f"{env} is not set")
        self.s = requests.Session()
        self.s.headers["Authorization"] = "Bearer " + key
        self.mail_lock, self.mail_next = threading.Lock(), 0.0

    def call(self, method: str, path: str, **kw):
        fails = 0
        while True:
            if path == "emails" or path.startswith("emails/"):  # 20 requests/minute on this family
                with self.mail_lock:
                    time.sleep(max(0.0, self.mail_next - time.monotonic()))
                    self.mail_next = time.monotonic() + 3.1
            try:
                r = self.s.request(method, API + path, timeout=90, **kw)
            except requests.RequestException as exc:
                r, why = None, exc.__class__.__name__
            if r is not None and r.status_code < 400:
                return r.json() if r.text else {}
            if r is not None:
                why = f"{r.status_code} {r.text[:200]}"
                if r.status_code != 429 and r.status_code < 500:
                    raise RuntimeError(f"{method} {path} {why}")
            fails += 1
            # A failed write may have landed: never blind-retry a POST that creates, except on 429 (rejected).
            creates = method == "POST" and path not in ("leads/list", "accounts/warmup-analytics") \
                and "idempotency_key" not in (kw.get("json") or {})
            if fails > 12 or (creates and not (r is not None and r.status_code == 429)):
                raise RuntimeError(f"{method} {path} gave up: {why}")
            ra = r.headers.get("Retry-After", "") if r is not None else ""
            wait = min(int(ra), 3600) + 1 if ra.isdigit() else min(2 ** fails, 60)
            print(f"  wait {wait}s: {path} {why[:90]}", file=sys.stderr, flush=True)
            time.sleep(wait)

    def pages(self, path: str, query: dict, limit: int = 100, cursor: str | None = None):
        """Yield (items, next_cursor). leads/list takes its query in the body."""
        while True:
            q = {**query, "limit": limit, **({"starting_after": cursor} if cursor else {})}
            d = self.call("POST", path, json=q) if path == "leads/list" else self.call("GET", path, params=q)
            nxt = d.get("next_starting_after")
            if nxt and nxt == cursor:
                raise RuntimeError(f"{path}: cursor did not advance")
            yield d["items"], nxt
            if not nxt or not d["items"]:
                return
            cursor = nxt

    def all(self, path: str, limit: int = 100, **query) -> list[dict]:
        out = {}
        for items, _ in self.pages(path, query, limit):
            for x in items:
                out[x.get("id") or x.get("email")] = x
        return list(out.values())


def read(p: Path) -> list[dict]:
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln] if p.exists() else []


def write(p: Path, rows: list) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(p)


def pull(c: Client, p: Path, path: str, query: dict) -> int:
    """Resumable paged pull into p; a finished file is not pulled again."""
    if p.exists():
        return len(read(p))
    p.parent.mkdir(parents=True, exist_ok=True)
    part, cur = p.with_suffix(".part"), p.with_suffix(".cursor")
    cursor = cur.read_text() if cur.exists() and part.exists() else None
    if cursor is None:
        part.write_text("")
    for items, nxt in c.pages(path, query, cursor=cursor):
        with part.open("a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in items)
        if nxt:
            cur.write_text(nxt)
    rows = {x["id"]: x for x in read(part)}  # a crash between append and cursor repeats a page
    write(p, list(rows.values()))
    part.unlink()
    cur.unlink(missing_ok=True)
    return len(rows)


def tag_links(c: Client, tags: list) -> list[dict]:
    """Every tag link. The custom-tag-mappings list skips links that share a creation time across a page break
    (2026-12-29: 598 of 607), so each tag's own inbox and campaign filters say what must be there."""
    key = lambda m: (m["tag_id"], m["resource_type"], m["resource_id"])  # noqa: E731
    got = {key(m): m for m in c.all("custom-tag-mappings")}
    for t in tags:
        want = {(t["id"], 1, a["email"]) for a in c.all("accounts", tag_ids=t["id"])} \
            | {(t["id"], R_CAMPAIGN, x["id"]) for x in c.all("campaigns", tag_ids=t["id"])}
        for k in sorted(want - set(got)):
            got.update({key(m): m for m in c.all("custom-tag-mappings", resource_ids=k[2]) if m["resource_id"] == k[2]})
            if k not in got:
                raise RuntimeError(f"tag link {k} exists but cannot be read")
    return list(got.values())


def scope(c: Client) -> dict:
    """Split the shared workspace by owner. Anything not provably the operator's is listed, never pulled."""
    tags = c.all("custom-tags")
    label = {t["id"]: t["label"] for t in tags}
    maps = tag_links(c, tags)
    on = defaultdict(set)
    for m in maps:
        on[(m["resource_type"] == R_CAMPAIGN, m["resource_id"])].add(label.get(m["tag_id"], "?"))
    mine, rest = [], []
    for x in c.all("campaigns"):
        t = on[(True, x["id"])]
        own = any(MINE_TAG.match(v) for v in t) or bool(MINE_NAME.match(x["name"]))
        other = any(OTHER_TAG.match(v) for v in t)
        (mine if own and not other else rest).append(
            {"id": x["id"], "name": x["name"], "status": x["status"], "tags": sorted(t),
             "owner": "conflict" if own and other else "operator" if own else "other" if other else "unlabelled"})
    acc = c.all("accounts")
    amine = [a for a in acc if any(MINE_TAG.match(v) for v in on[(False, a["email"])])]
    ids = {x["id"] for x in mine} | {a["email"] for a in amine}
    kept = [m for m in maps if m["resource_id"] in ids]
    return {"campaigns": mine, "other_campaigns": rest, "accounts": amine, "accounts_total": len(acc),
            "tags": [t for t in tags if t["id"] in {m["tag_id"] for m in kept}], "mappings": kept}


def windows(start: str, days: int = 30):
    d, end = date.fromisoformat(start[:10]), datetime.now(timezone.utc).date()
    while d <= end:
        e = min(d + timedelta(days=days), end)
        yield d.isoformat(), e.isoformat()
        d = e + timedelta(days=1)


def cmd_export(a) -> int:
    c, D = Client("INSTANTLY_API_KEY"), a.dir / "data"
    D.mkdir(parents=True, exist_ok=True)
    meta = D / "meta.json"
    if not meta.exists():
        sc = scope(c)
        ws = c.call("GET", "workspaces/current")
        sc["workspace"] = {k: ws.get(k) for k in ("id", "name", "timestamp_created")}
        sc["started"] = datetime.now(timezone.utc).isoformat()
        meta.write_text(json.dumps(sc, ensure_ascii=False, indent=1))
    sc = json.loads(meta.read_text())
    ids, mails = [x["id"] for x in sc["campaigns"]], [x["email"] for x in sc["accounts"]]
    print(f"scope: {len(ids)} campaigns, {len(mails)} inboxes; left out: {len(sc['other_campaigns'])} campaigns, "
          f"{sc['accounts_total'] - len(mails)} inboxes", flush=True)

    def once(name: str, fn) -> None:
        if not (D / name).exists():
            write(D / name, fn())
        print(f"{name}: {len(read(D / name))}", flush=True)

    with ThreadPoolExecutor(6) as ex:
        def each(fn, xs):
            return list(ex.map(fn, xs))
        once("campaigns.jsonl", lambda: each(lambda i: c.call("GET", f"campaigns/{i}"), ids))
        once("subsequences.jsonl", lambda: [s for r in each(lambda i: c.all("subsequences", parent_campaign=i), ids) for s in r])
        once("accounts.jsonl", lambda: each(lambda e: c.call("GET", f"accounts/{e}"), mails))
        once("tags.jsonl", lambda: sc["tags"])
        once("tag_mappings.jsonl", lambda: sc["mappings"])
        once("lead_lists.jsonl", lambda: c.all("lead-lists"))
        once("lead_labels.jsonl", lambda: c.all("lead-labels"))
        once("blocklist.jsonl", lambda: c.all("block-lists-entries"))
        # Header values are write-only in the API, so secrets never reach the archive.
        once("webhooks.jsonl", lambda: [w for w in c.all("webhooks") if "debanjan" in f"{w.get('name')}{w.get('target_hook_url')}".lower()])
        once("analytics.jsonl", lambda: [x for x in c.call("GET", "campaigns/analytics") if x["campaign_id"] in set(ids)])
        once("analytics_steps.jsonl", lambda: [{"campaign_id": i, "steps": s} for i, s in zip(ids, each(
            lambda i: c.call("GET", "campaigns/analytics/steps", params={"campaign_id": i, "include_opportunities_count": "true"}), ids))])
        first = {x["id"]: x["timestamp_created"] for x in read(D / "campaigns.jsonl")}
        today = datetime.now(timezone.utc).date().isoformat()
        once("analytics_daily.jsonl", lambda: [{"campaign_id": i, "days": s} for i, s in zip(ids, each(
            lambda i: c.call("GET", "campaigns/analytics/daily", params={"campaign_id": i, "start_date": first[i][:10], "end_date": today}), ids))])
        born = min((x["timestamp_created"] for x in read(D / "accounts.jsonl")), default=today)
        once("account_daily.jsonl", lambda: list({json.dumps(x, sort_keys=True): x for s, e in windows(born) for x in  # the API repeats window edges
                                                  c.call("GET", "accounts/analytics/daily", params={"start_date": s, "end_date": e, "emails": ",".join(mails)})}.values()))
        once("account_warmup.jsonl", lambda: [c.call("POST", "accounts/warmup-analytics", json={"emails": mails[i:i + 100]})
                                              for i in range(0, len(mails), 100)])
        subs = [s["id"] for s in read(D / "subsequences.jsonl")]
        jobs = [(D / "leads" / f"{i}.jsonl", {"campaign": i}) for i in ids + subs]
        jobs += [(D / "list_leads" / f"{x['id']}.jsonl", {"list_id": x["id"]}) for x in read(D / "lead_lists.jsonl")]
        print("leads:", sum(each(lambda j: pull(c, j[0], "leads/list", j[1]), jobs)), flush=True)
    n = 0
    for i in ids:
        n += pull(c, D / "emails" / f"{i}.jsonl", "emails", {"campaign_id": i, "preview_only": "false"})
        print(f"emails by campaign: {n}", flush=True)
    for e in mails:
        n = pull(c, D / "inbox_emails" / f"{e}.jsonl", "emails", {"eaccount": e, "preview_only": "false"})
        print(f"emails in {e}: {n}", flush=True)
    full = D / "email_bodies.jsonl"
    if not full.exists():  # long bodies come back as an excerpt; fetch each in full
        cut = sorted({m["id"] for f in D.glob("*emails/*.jsonl") for m in read(f) if m.get("body_fallback_reason")})
        write(full, [c.call("GET", f"emails/{i}") for i in cut])
        print(f"long emails fetched in full: {len(cut)}", flush=True)
    print("export complete", flush=True)
    return 0


def cmd_verify(a) -> int:
    c, D = Client("INSTANTLY_API_KEY"), a.dir / "data"
    sc, rep = json.loads((D / "meta.json").read_text()), {"checked": datetime.now(timezone.utc).isoformat(), "problems": []}
    ids, mails = [x["id"] for x in sc["campaigns"]], [x["email"] for x in sc["accounts"]]
    now = scope(c)
    for k, key in (("campaigns", "id"), ("accounts", "email"), ("tags", "id"), ("mappings", "id")):
        old, new = {x[key] for x in sc[k]}, {x[key] for x in now[k]}
        rep[k] = {"exported": len(old), "source_now": len(new)}
        if new - old:
            rep["problems"].append(f"{k}: {len(new - old)} at source, not in export: {sorted(new - old)[:5]}")
    for f, path in (("lead_lists", "lead-lists"), ("lead_labels", "lead-labels"), ("blocklist", "block-lists-entries")):
        miss = {x["id"] for x in c.all(path, limit=37)} - {x["id"] for x in read(D / f"{f}.jsonl")}
        rep[f] = {"exported": len(read(D / f"{f}.jsonl")), "missing": len(miss)}
        if miss:
            rep["problems"].append(f"{f}: missing {len(miss)}")

    def same(x: dict) -> str:
        """Content that must not differ between the two pulls; counters and status move while campaigns run."""
        keep = [x.get(k) for k in ("email", "payload", "subject", "body", "from_address_email", "to_address_email_list", "timestamp_email")]
        return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()

    def diff(kind: str, folder: str, key: str, path: str, query: dict) -> tuple:
        # Second pull uses another page size (and order for emails), so a paging fault cannot repeat itself.
        have = {x["id"]: same(x) for x in read(D / folder / f"{key}.jsonl")}
        seen = {x["id"]: x for x in c.all(path, limit=100 if path == "emails" else 83, **query)}
        changed = sum(have[i] != same(x) for i, x in seen.items() if i in have)
        miss = [x for i, x in seen.items() if i not in have]
        late = [x for x in miss if (x.get("timestamp_created") or "") >= sc["started"]]
        return kind, key, len(have), len(seen), len(miss) - len(late), len(late), len(set(have) - set(seen)), changed

    jobs = [("leads", "leads", i, "leads/list", {"campaign": i})
            for i in ids + [s["id"] for s in read(D / "subsequences.jsonl")]]
    jobs += [("list_leads", "list_leads", x["id"], "leads/list", {"list_id": x["id"]})
             for x in read(D / "lead_lists.jsonl")]
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(lambda j: diff(*j), jobs))
    q = {"sort_order": "asc", "preview_only": "false"}
    rows += [diff("emails", "emails", i, "emails", {"campaign_id": i, **q}) for i in ids]
    rows += [diff("inbox_emails", "inbox_emails", e, "emails", {"eaccount": e, **q}) for e in mails]
    for kind in ("leads", "list_leads", "emails", "inbox_emails"):
        s = [r for r in rows if r[0] == kind]
        rep[kind] = dict(zip(("exported", "second_pull", "missing", "new_since_export", "gone_since_export", "content_differs"), (sum(r[n] for r in s) for n in range(2, 8))))
        for r in s:
            if r[4] or r[7]:
                rep["problems"].append(f"{kind} {r[1]}: {r[4]} missing, {r[7]} with other content")
    cut = {m["id"] for f in D.glob("*emails/*.jsonl") for m in read(f) if m.get("body_fallback_reason")}
    if cut - {x["id"] for x in read(D / "email_bodies.jsonl")}:
        rep["problems"].append("some long emails were not fetched in full")
    # Instantly's own counters, which come from neither pull. Sent mail is counted over both routes (campaign and inbox).
    sent = defaultdict(set)
    for f in D.glob("*emails/*.jsonl"):
        for m in read(f):
            if m.get("ue_type") == 1:
                sent[m.get("campaign_id")].add(m["id"])
    an = {x["campaign_id"]: x for x in c.call("GET", "campaigns/analytics")}
    rep["below_instantly_counter"] = []
    for x in sc["campaigns"]:
        n, w = len(read(D / "leads" / f"{x['id']}.jsonl")), an.get(x["id"], {})  # drafts have no counter row
        if n < w.get("leads_count", 0) or len(sent[x["id"]]) < w.get("emails_sent_count", 0):
            rep["below_instantly_counter"].append({"campaign": x["name"], "leads": n, "leads_counter": w["leads_count"],
                                                   "sent": len(sent[x["id"]]), "sent_counter": w["emails_sent_count"]})
    (a.dir / "verify_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 1 if rep["problems"] else 3 if rep["below_instantly_counter"] else 0


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cmd_pack(a) -> int:
    D, out = a.dir / "data", a.dir / "parts"
    left = [*D.rglob("*.part"), *D.rglob("*.tmp")]
    if left or not (D / "email_bodies.jsonl").exists():
        sys.exit("export is not complete; run export first")
    files = sorted(p for p in D.rglob("*") if p.is_file())
    man = {str(p.relative_to(D)): {"sha256": sha(p), "rows": len(read(p)) if p.suffix == ".jsonl" else None} for p in files}
    (a.dir / "MANIFEST.json").write_text(json.dumps(man, indent=1))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as t:
        t.add(a.dir / "MANIFEST.json", "MANIFEST.json")
        for p in files:
            t.add(p, f"data/{p.relative_to(D)}")
    raw = buf.getvalue()
    out.mkdir(parents=True, exist_ok=True)
    for p in out.iterdir():
        p.unlink()
    names = []
    for n, i in enumerate(range(0, len(raw), PART_BYTES)):
        p = out / f"instantly_export.tar.xz.{n:03d}"
        p.write_bytes(raw[i:i + PART_BYTES])
        names.append(f"{sha(p)}  {p.name}")
    (out / "SHA256SUMS").write_text("\n".join(names) + "\n")
    print(f"{len(files)} files, {len(raw):,} bytes, {len(names)} parts")
    print("\n".join(names))
    return 0


def cmd_check_archive(a) -> int:
    src = a.parts or a.dir / "parts"
    raw = b""
    for ln in (a.dir / "parts" / "SHA256SUMS").read_text().splitlines():
        h, name = ln.split("  ")
        if sha(src / name) != h:
            sys.exit(f"FAIL {name}: hash differs")
        raw += (src / name).read_bytes()
    bad = rows = 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:xz") as t:
        man = json.load(t.extractfile("MANIFEST.json"))
        names = {m.name[5:] for m in t.getmembers() if m.name.startswith("data/")}
        for name, m in man.items():
            b = t.extractfile(f"data/{name}").read()
            n = sum(1 for ln in b.decode().splitlines() if ln and json.loads(ln) is not None) if name.endswith(".jsonl") else None
            rows += n or 0
            bad += hashlib.sha256(b).hexdigest() != m["sha256"] or n != m["rows"]
    print(f"{len(man)} files, {rows} rows, {bad} bad, {len(names ^ set(man))} unlisted")
    return 1 if bad or names != set(man) else 0


def lead_row(x: dict, extra: dict | None = None) -> dict:
    p = x.get("payload") or {}
    out = {k: x.get(k) if x.get(k) not in (None, "") else p.get(q) for k, q in (
        ("first_name", "firstName"), ("last_name", "lastName"), ("company_name", "companyName"), ("job_title", "jobTitle"),
        ("website", "website"), ("phone", "phone"), ("personalization", "personalization"))}
    out = {k: v for k, v in out.items() if v not in (None, "")}
    out["email"] = x["email"]
    if x.get("lt_interest_status") is not None:
        out["lt_interest_status"] = x["lt_interest_status"]
    if x.get("pl_value_lead"):
        out["pl_value_lead"] = x["pl_value_lead"]
    out["custom_variables"] = {**{k: v for k, v in p.items() if k not in STD_PAYLOAD}, **(extra or {})}
    return out


def fresh(x: dict) -> bool:
    """Never emailed and still sendable: the only leads that may sit in a campaign that can be switched on."""
    return x.get("status") in (1, 2) and not x.get("timestamp_last_contact") and not (x.get("status_summary") or {}).get("lastStep") \
        and not x.get("email_reply_count")


def history(x: dict, name: str) -> dict:
    st = {1: "active", 2: "paused", 3: "completed", -1: "bounced", -2: "unsubscribed", -3: "skipped"}
    last = (x.get("status_summary") or {}).get("lastStep") or {}
    h = {"old_campaign": name, "old_status": st.get(x.get("status"), str(x.get("status"))), "old_last_contact": x.get("timestamp_last_contact"),
         "old_last_step": last.get("stepID"), "old_replies": x.get("email_reply_count"), "old_opens": x.get("email_open_count"),
         "old_lead_id": x["id"]}
    return {k: v for k, v in h.items() if v not in (None, "")}


def first_subject(mail: dict) -> str:
    """The subject this person saw. If Instantly sent the spintax unrendered, take its first option without braces."""
    s = (mail.get("subject") or "").strip()
    if "{" not in s:
        return s
    opts = [o.strip() for o in re.sub(r"^\{\{\s*RANDOM\s*\||\}\}$", "", s).split("|")]
    return next((o for o in opts if o and not set(o) & set("{}")), "")


def followups(x: dict, rows: list[dict], mails: list[dict], names: dict, block: set) -> tuple[list[dict], list[tuple], set]:
    """Draft campaigns with only the emails still owed to people partway through campaign x, who never replied.

    One draft per (emails already received, sender name): a follow-up signed by a stranger would read as a mistake.
    The thread cannot be continued from another workspace, so the first owed email reuses the subject the person got.
    """
    steps, sent, groups = x["sequences"][0]["steps"], {}, {}
    for m in mails:
        if m.get("ue_type") == 1 and m.get("lead"):
            sent.setdefault(m["lead"].lower(), []).append(m)
    for r in rows:
        last = (r.get("status_summary") or {}).get("lastStep") or {}
        e = r["email"].lower()
        if fresh(r) or r.get("status") not in (1, 2) or r.get("email_reply_count") or not last.get("stepID") or e not in sent \
                or e in block or e.split("@")[-1] in block:
            continue
        got = sorted(sent[e], key=lambda m: m["timestamp_email"])
        n, subject, who = int(last["stepID"].split("_")[1]) + 1, first_subject(got[0]), names.get(got[-1]["eaccount"])
        if n < len(steps) and subject and who:
            groups.setdefault((n, who), []).append((r, subject, got[-1]["eaccount"]))
    camps, jobs, taken = [], [], set()
    for (n, who), g in sorted(groups.items()):
        left = json.loads(json.dumps(steps[n:]))
        for st in left:
            for v in st["variants"]:
                v["body"] = BELOW.sub(r"\1 I sent you", v.get("body") or "")
        for v in left[0]["variants"]:
            v["subject"] = v.get("subject") or "{{old_subject}}"
        key = f"followup:{x['id']}:{n}:{who}"
        camps.append({**x, "id": key, "name": f"{x['name']} | follow-up after email {n} | {who}", "sequences": [{**x["sequences"][0], "steps": left}],
                      "email_list": sorted({box for _, _, box in g}), "email_tag_list": []})
        jobs.append(("campaign", key, None, [lead_row(r, {**history(r, x["name"]), "old_subject": subject}) for r, subject, _ in g]))
        taken |= {r["id"] for r, _, _ in g}
    return camps, jobs, taken


def plan_restore(a) -> tuple:
    """Where every lead goes on import. Used by restore and by-campaign, so the folders show what the import will do."""
    D = a.dir / "data"
    camps, lists = read(D / "campaigns.jsonl"), read(D / "lead_lists.jsonl")
    plan = Counter()
    stop = {r["email"].lower() for f in (D / "leads").glob("*.jsonl") for r in read(f) if r.get("status") in (-1, -2)}
    block = sorted({b["bl_value"] for b in read(D / "blocklist.jsonl")} | stop)
    # Campaigns are paused for the final export, so "was active" may have to come from the earlier one.
    active = {x["id"] for x in read((a.active_from or a.dir) / "data" / "campaigns.jsonl") if x.get("status") == 1}
    if (D / "paused.json").exists():  # written by the pause command, the best record there is
        active = set(json.loads((D / "paused.json").read_text())["active"])
    names = {x["email"]: f"{x.get('first_name') or ''} {x.get('last_name') or ''}".strip() for x in read(D / "accounts.jsonl")}
    drafts: list[dict] = []
    jobs: list[tuple] = []  # (kind of container, old id, new-list name or None, rows)
    for x in camps:
        rows = read(D / "leads" / f"{x['id']}.jsonl")
        more, todo, taken = followups(x, rows, read(D / "emails" / f"{x['id']}.jsonl"), names, {b.lower() for b in block}) \
            if x["id"] in active else ([], [], set())
        drafts += more
        jobs += todo
        plan["leads_to_followup_drafts"] += len(taken)
        new, old = [r for r in rows if fresh(r)], [r for r in rows if not fresh(r) and r["id"] not in taken]
        jobs += [("campaign", x["id"], None, [lead_row(r) for r in new])] if new else []
        jobs += [("history", x["id"], f"{x['name']} | history", [lead_row(r, history(r, x["name"])) for r in old])] if old else []
        plan["leads_to_campaigns"] += len(new)
        plan["leads_to_history_lists"] += len(old)
    for s in read(D / "subsequences.jsonl"):
        rows = read(D / "leads" / f"{s['id']}.jsonl")
        jobs += [("history", s["id"], f"{s['name']} | subsequence history", [lead_row(r, history(r, s["name"])) for r in rows])] if rows else []
        plan["leads_to_history_lists"] += len(rows)
    for x in lists:
        rows = read(D / "list_leads" / f"{x['id']}.jsonl")
        jobs += [("list", x["id"], x["name"], [lead_row(r) for r in rows])]
        plan["leads_to_lists"] += len(rows)
    plan.update(campaigns=len(camps), followup_drafts=len(drafts), subsequences=len(read(D / "subsequences.jsonl")), tags=len(read(D / "tags.jsonl")),
                labels=len(read(D / "lead_labels.jsonl")), blocklist=len(block))
    return camps, drafts, jobs, plan, block, active


def cmd_by_campaign(a) -> int:
    """One readable folder per campaign: its leads, its email copies, its settings. Written new each time, then read back."""
    D, out = a.dir / "data", a.dir / "by_campaign"
    camps, drafts, jobs, _, _, active = plan_restore(a)
    if not active and not a.no_followups:
        sys.exit("no campaign in this export is active: pass --active-from <export made before the pause>, or --no-followups")
    if out.exists():
        shutil.rmtree(out)
    esc, state = html.escape, {0: "draft", 1: "active", 2: "paused", 3: "completed"}
    lead_state = {1: "in sequence", 2: "paused", 3: "completed", -1: "bounced", -2: "unsubscribed", -3: "skipped"}

    def copies(title: str, x: dict) -> str:
        h = [f"<h2>{esc(title)}</h2>"]
        for seq in x["sequences"]:
            for n, st in enumerate(seq["steps"], 1):
                wait = f" (next email after {st.get('delay')} {st.get('delay_unit') or 'days'})" if n < len(seq["steps"]) else ""
                h.append(f"<h3>Email {n}{esc(wait)}</h3>")
                for k, v in enumerate(st["variants"]):
                    off = " (switched off)" if v.get("v_disabled") else ""
                    h.append(f"<p><b>Version {chr(65 + k)}{off}. Subject:</b> {esc(v.get('subject') or '(same thread as the email before)')}</p>"
                             f"<blockquote>{v.get('body') or ''}</blockquote>")
        return "\n".join(h)

    index = []
    for x in sorted(camps, key=lambda x: x["name"].lower()):
        d = out / re.sub(r'[\\/:*?"<>|]', "-", x["name"]).strip(" .")
        d.mkdir(parents=True)  # fails if two campaigns would share a folder
        mine = [q for q in drafts if q["id"].startswith(f"followup:{x['id']}:")]
        goes = {}
        for kind, old, name, rows in jobs:
            if old == x["id"] or old in {q["id"] for q in mine}:
                to = "this campaign, starts at email 1" if kind == "campaign" and old == x["id"] else \
                    next(q["name"] for q in mine if q["id"] == old) if kind == "campaign" else f"list: {name} (not emailed again)"
                goes.update({r["email"].lower(): to for r in rows})
        leads, table = read(D / "leads" / f"{x['id']}.jsonl"), []
        for r in leads:
            if r.get("campaign") != x["id"]:
                sys.exit(f"lead {r['id']} belongs to another campaign than {x['name']}")
            h = history(r, x["name"])
            table.append({"email": r["email"], "first_name": r.get("first_name"), "last_name": r.get("last_name"), "company_name": r.get("company_name"),
                          "status": "not contacted yet" if fresh(r) else lead_state.get(r.get("status"), str(r.get("status"))),
                          "emails_received": int(h["old_last_step"].split("_")[1]) + 1 if h.get("old_last_step") else 0,
                          "last_contacted": h.get("old_last_contact"), "replies": h.get("old_replies"), "on_import_goes_to": goes[r["email"].lower()],
                          **{f"field: {k}": v for k, v in (r.get("payload") or {}).items()}})
        cols = list(dict.fromkeys(k for t in table for k in t)) or ["email"]
        with (d / "leads.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, cols)
            w.writeheader()
            w.writerows(table)
        with (d / "leads.csv").open(newline="", encoding="utf-8-sig") as f:
            back = Counter(t["email"] for t in csv.DictReader(f))
        if back != Counter(r["email"] for r in leads):
            sys.exit(f"{x['name']}: leads.csv does not hold the exported leads")
        parts = [copies("Email copies", x)] + [copies(f"Draft on import: {q['name']}", q) for q in mine]
        (d / "email_copies.html").write_text(f"<!doctype html><meta charset=utf-8><title>{esc(x['name'])}</title><h1>{esc(x['name'])}</h1>\n"
                                             + "\n".join(parts), encoding="utf-8")
        (d / "campaign_settings.json").write_text(json.dumps(x, indent=1, ensure_ascii=False), encoding="utf-8")
        to = Counter("start" if v.startswith("this") else "list" if v.startswith("list") else "follow" for v in (t["on_import_goes_to"] for t in table))
        index.append({"campaign": x["name"], "status": state.get(x.get("status"), x.get("status")), "leads": len(leads), "not_contacted_yet": to["start"],
                      "partway_get_followups": to["follow"], "finished_not_emailed_again": to["list"],
                      "emails_in_sequence": len(x["sequences"][0]["steps"]) if x["sequences"] else 0})
    with (out / "_all_campaigns.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, list(index[0]))
        w.writeheader()
        w.writerows(index)
    print(f"{len(index)} campaign folders, {sum(i['leads'] for i in index)} leads: {out}")
    return 0


def need(c: Client, leads: int) -> None:
    """Stop before the first write if the new plan cannot hold the leads."""
    subs = [v for v in (c.call("GET", "workspace-billing/plan-details").get("subscriptions") or {}).values() if isinstance(v, dict)]
    room = max((v.get("total_lead_limit") or 0 for v in subs), default=0) - max((v.get("current_lead_count") or 0 for v in subs), default=0)
    if leads and room < leads:
        sys.exit(f"the new Instantly plan has room for {room} leads and {leads} are needed: upgrade it first")


def still_on(c: Client, ids) -> list[dict]:
    with ThreadPoolExecutor(6) as ex:
        return [x for x in ex.map(lambda i: c.call("GET", f"campaigns/{i}"), ids) if x["status"] not in IDLE]


def cmd_pause(a) -> int:
    """Nothing is paused until the new account is proven ready, so a missing key or a small plan costs no sending time."""
    c, new, rec = Client("INSTANTLY_API_KEY"), Client("INSTANTLY_NEW_API_KEY"), a.dir / "data" / "paused.json"
    if (a.dir / "data" / "meta.json").exists() and not rec.exists():
        sys.exit("this folder already holds an export made before the pause: use a new --dir")
    ws = c.call("GET", "workspaces/current")["id"]
    if new.call("GET", "workspaces/current")["id"] == ws:
        sys.exit("both keys open the same workspace")
    ids = [x["id"] for x in scope(c)["campaigns"]]
    # analytics undercounts (8,259 shown, 10,009 to import on 2026-12-29), hence the margin
    need(new, int(1.25 * sum(x.get("leads_count") or 0 for x in c.call("GET", "campaigns/analytics") if x["campaign_id"] in set(ids))))
    on = still_on(c, ids)
    print(f"{len(ids)} campaigns, {len(on)} to pause:", *(f"  {x['name']}" for x in on), sep="\n")
    if not a.apply:
        print("dry run: nothing paused")
        return 0
    if not rec.exists():  # before the first pause, or a crash would lose which ones were active
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "source": ws, "active": [x["id"] for x in on]}, indent=1))
    for x in on:
        c.call("POST", f"campaigns/{x['id']}/pause")
    left = still_on(c, ids)
    print("still on:", [x["name"] for x in left])
    return 1 if left else 0


def cutover(a) -> tuple:
    """Shared guards of release and go-live: the import is proven and the old campaigns are off."""
    D, st_path = a.dir / "data", a.dir / "restore_state.json"
    if not (D / "paused.json").exists() or not st_path.exists():
        sys.exit("run pause and restore --apply on this folder first")
    pause, st = json.loads((D / "paused.json").read_text()), json.loads(st_path.read_text())
    if not st.get("leads_checked"):
        sys.exit("the last restore did not prove every lead arrived")
    src, new = Client("INSTANTLY_API_KEY"), Client("INSTANTLY_NEW_API_KEY")
    if src.call("GET", "workspaces/current")["id"] != pause["source"]:
        sys.exit("INSTANTLY_API_KEY no longer opens the old account, so its campaigns cannot be checked")
    if new.call("GET", "workspaces/current")["id"] != st["target"]:
        sys.exit("INSTANTLY_NEW_API_KEY does not open the workspace this export was restored to")
    on = still_on(src, [x["id"] for x in read(D / "campaigns.jsonl")])
    if on:
        sys.exit(f"still on in the old account, people would be emailed twice: {[x['name'] for x in on]}")
    return pause, st, src, new


def cmd_release(a) -> int:
    pause, st, src, new = cutover(a)
    rep = a.dir / "verify_report.json"
    if not rep.exists() or json.loads(rep.read_text())["problems"]:
        sys.exit("this export has no clean verify report")
    mine = {x["email"] for x in read(a.dir / "data" / "accounts.jsonl")}
    todo = sorted(mine & {x["email"] for x in src.all("accounts")})
    print(f"{len(todo)} of {len(mine)} inboxes to delete from the old account:", *todo, sep="\n  ")
    if not a.apply:
        print("dry run: nothing deleted")
        return 0
    for e in todo:
        src.call("DELETE", f"accounts/{e}")
    left = sorted(mine & {x["email"] for x in src.all("accounts")})
    print("still in the old account:", left)
    return 1 if left else 0


def cmd_go_live(a) -> int:
    pause, st, src, new = cutover(a)
    skip = {e.strip().lower() for e in (a.without or "").split(",") if e.strip()}
    ready = {x["email"].lower() for x in new.all("accounts") if x.get("status") == 1}
    out = sorted({x["email"].lower() for x in read(a.dir / "data" / "accounts.jsonl")} - ready - skip)
    if out:
        sys.exit(f"{len(out)} inboxes are not connected and healthy in the new account: {out}")
    _, drafts, jobs, _, _, active = plan_restore(a)
    due = datetime.fromisoformat(pause["at"]) + timedelta(days=FOLLOWUP_DAYS)
    late = datetime.now(timezone.utc) < due
    has = {old for kind, old, _, _ in jobs if kind == "campaign"}
    wait, go = [], []
    for old in [i for i in sorted(active) if i in has] + [x["id"] for x in drafts]:
        x = new.call("GET", f"campaigns/{st['campaigns'][old]}")
        if x["status"] != 0:  # on already, or stopped by a person since: leave it
            print(f"  left as it is (status {x['status']}): {x['name']}")
        elif old.startswith("followup:") and not (x.get("email_list") or []):
            print(f"  NO INBOX, left off: {x['name']}")
        else:
            (wait if old.startswith("followup:") and late else go).append(x)
    print(f"{len(active) - len(active & has)} formerly active campaigns have nobody left to start at email 1")
    print(f"switch on now: {len(go)}", *(f"  {x['name']}" for x in go), sep="\n")
    if wait:
        print(f"{len(wait)} follow-up campaigns wait until {due.isoformat()}: run go-live again then")
    if not a.apply:
        print("dry run: nothing switched on")
        return 0
    for x in go:
        new.call("POST", f"campaigns/{x['id']}/activate")
    off = [x["name"] for x in go if new.call("GET", f"campaigns/{x['id']}")["status"] in (0, 2)]
    print("did not switch on:", off)
    return 1 if off else 0


def cmd_restore(a) -> int:
    D, st_path = a.dir / "data", a.dir / "restore_state.json"
    sc = json.loads((D / "meta.json").read_text())
    camps, drafts, jobs, plan, block, active = plan_restore(a)
    print("plan:", dict(plan))
    for x in drafts:
        print(f"  {len(next(j[3] for j in jobs if j[1] == x['id'])):5} people, {len(x['sequences'][0]['steps'])} emails, "
              f"{len(x['email_list'])} inboxes: {x['name']}")
        if re.search(r"\bbelow\b", json.dumps(x["sequences"]), re.I):
            print("        CHECK THE COPY: it still says 'below', but nothing is quoted in a new email")
    if not active and not a.no_followups:
        sys.exit("no campaign in this export is active: pass --active-from <export made before the pause>, or --no-followups")
    if not a.apply:
        print("dry run: nothing written. The new workspace must hold the inboxes first; re-run --apply after connecting more.")
        return 0
    c = Client("INSTANTLY_NEW_API_KEY")
    target = c.call("GET", "workspaces/current")
    if target["id"] == sc["workspace"]["id"]:
        sys.exit("INSTANTLY_NEW_API_KEY opens the SOURCE workspace; refusing to write")
    st = json.loads(st_path.read_text()) if st_path.exists() else {"target": target["id"]}
    if st["target"] != target["id"]:
        sys.exit("restore_state.json belongs to another target workspace")

    done = st.setdefault("lead_chunks", {})
    need(c, sum(len(rows[i:i + 500]) for kind, old, _, rows in jobs for i in range(0, len(rows), 500) if f"{kind}:{old}:{i}" not in done))

    def save() -> None:
        st_path.write_text(json.dumps(st, indent=1))

    def make(kind: str, old: str, path: str, body: dict, match) -> str:
        """Create once: reuse the recorded id, else an object of the same name made by a run that died before saving."""
        m = st.setdefault(kind, {})
        if old not in m:
            used = set(m.values())
            hit = [x for x in match() if x["id"] not in used]
            m[old] = hit[0]["id"] if hit else c.call("POST", path, json=body)["id"]
            save()
        return m[old]

    def named(path: str, field: str, value: str, **q):
        return lambda: [x for x in c.all(path, **q) if x.get(field) == value]

    for t in read(D / "tags.jsonl"):
        make("tags", t["id"], "custom-tags", {k: t[k] for k in ("label", "description") if t.get(k)}, named("custom-tags", "label", t["label"]))
    value = {}
    for x in read(D / "lead_labels.jsonl"):
        make("labels", x["id"], "lead-labels", {k: x[k] for k in ("label", "interest_status_label", "description", "use_with_ai") if x.get(k) is not None},
             named("lead-labels", "label", x["label"]))
        value[x["interest_status"]] = next(y["interest_status"] for y in c.all("lead-labels") if y["id"] == st["labels"][x["id"]])
    have = {x["email"] for x in c.all("accounts")}
    for x in read(D / "accounts.jsonl"):
        if x["email"] in have and x["email"] not in st.setdefault("inbox_settings", []):
            c.call("PATCH", f"accounts/{x['email']}", json={k: x[k] for k in ACCOUNT_FIELDS if x.get(k) is not None})
            st["inbox_settings"].append(x["email"])
            save()
    for x in camps + drafts:
        body = {k: x[k] for k in CAMPAIGN_FIELDS if x.get(k) is not None}
        senders = [e for e in x.get("email_list") or [] if e in have]
        tagged = [st["tags"][t] for t in x.get("email_tag_list") or [] if t in st["tags"]]
        new = make("campaigns", x["id"], "campaigns", {**body, "email_list": senders, "email_tag_list": tagged}, named("campaigns", "name", x["name"]))
        if st.setdefault("senders", {}).get(x["id"]) != senders:
            c.call("PATCH", f"campaigns/{new}", json={"email_list": senders})
            st["senders"][x["id"]] = senders
            save()
    for s in read(D / "subsequences.jsonl"):
        parent = st["campaigns"][s["parent_campaign"]]
        body = {k: s[k] for k in SUB_FIELDS if s.get(k) is not None}
        cond = body.get("conditions") or {}
        if isinstance(cond.get("crm_status"), list):
            cond["crm_status"] = [value.get(v, v) for v in cond["crm_status"]]
        make("subsequences", s["id"], "subsequences", {**body, "parent_campaign": parent}, named("subsequences", "name", s["name"], parent_campaign=parent))
    for kind, old, name, rows in jobs:
        if kind == "campaign":
            where = {"campaign_id": st["campaigns"][old]}
        else:
            where = {"list_id": make("lists", f"{kind}:{old}", "lead-lists", {"name": name}, named("lead-lists", "name", name))}
        for r in rows:
            if r.get("lt_interest_status") in value:
                r["lt_interest_status"] = value[r["lt_interest_status"]]
        for i in range(0, len(rows), 500):
            k = f"{kind}:{old}:{i}"
            if k not in done:
                res = c.call("POST", "leads/add", json={**where, "leads": rows[i:i + 500], "idempotency_key": str(uuid.uuid5(uuid.UUID(target["id"]), k))})
                done[k] = {q: v for q, v in res.items() if isinstance(v, int)}
                save()
    for m in read(D / "tag_mappings.jsonl"):
        camp = m["resource_type"] == R_CAMPAIGN
        rid = st["campaigns"].get(m["resource_id"]) if camp else m["resource_id"] if m["resource_id"] in have else None
        if rid and m["id"] not in st.setdefault("mapped", []):
            c.call("POST", "custom-tags/toggle-resource", json={"tag_ids": [st["tags"][m["tag_id"]]], "resource_type": m["resource_type"],
                                                                "resource_ids": [rid], "assign": True})
            st["mapped"].append(m["id"])
            save()
    # Last: Instantly skips blocklisted addresses on lead import, so an earlier blocklist would drop history rows.
    for i in range(0, len(block), 500):
        if f"block:{i}" not in done:
            c.call("POST", "block-lists-entries/bulk-create", json={"bl_values": block[i:i + 500]})
            done[f"block:{i}"] = {"sent": len(block[i:i + 500])}
            save()
    # Read back from the target and compare with the archive.
    short = []
    for kind, old, name, rows in jobs:
        q = {"campaign": st["campaigns"][old]} if kind == "campaign" else {"list_id": st["lists"][f"{kind}:{old}"]}
        got = {x["email"].lower() for x in c.all("leads/list", **q)}
        miss = {r["email"].lower() for r in rows if r.get("email")} - got
        if miss:
            short.append({"in": name or old, "missing": len(miss), "examples": sorted(miss)[:3]})
    waiting = sorted({x["email"] for x in read(D / "accounts.jsonl")} - have)
    st["leads_checked"] = not short
    save()
    print(json.dumps({"missing_leads": short, "inboxes_not_connected": waiting}, indent=1))
    print("nothing was switched on (go-live does that). Webhooks are not created here: their secret header is not in the export.")
    return 1 if short or waiting else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Export, verify, pack and restore one owner's Instantly data")
    ap.add_argument("cmd", choices=["export", "verify", "pack", "check-archive", "by-campaign", "restore", "pause", "release", "go-live"])
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--parts", type=Path, help="check-archive: folder with downloaded parts")
    ap.add_argument("--apply", action="store_true", help="restore, pause, release, go-live: do it; without it nothing is written")
    ap.add_argument("--active-from", type=Path, help="restore: earlier export dir that shows which campaigns were active before the pause")
    ap.add_argument("--no-followups", action="store_true", help="restore: allow an export in which no campaign is active")
    ap.add_argument("--without", help="go-live: comma-separated inboxes to go ahead without")
    a = ap.parse_args()
    return {"export": cmd_export, "verify": cmd_verify, "pack": cmd_pack, "check-archive": cmd_check_archive,
            "by-campaign": cmd_by_campaign, "restore": cmd_restore, "pause": cmd_pause, "release": cmd_release, "go-live": cmd_go_live}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
