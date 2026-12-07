"""Sync the GreenJobs open-items tracker and Gmail client asks into Prodcraft Tickets (two-layer tickets).

description: Upsert GreenJobs tracker rows + Gmail sweep asks into Prodcraft Tickets D1, staff-only unless a client_title is set.
inputs:  --source <MASTER_OPEN_ITEMS.md> (default: git show origin/claude/gj-handoff-1207-evening:<path>),
         --gmail <gmail sweep .md> (optional), --titles <client titles JSON> (default tracker_client_titles.json),
         --tenant greenjobs, --execute (default is a dry run), --sqlite <file> (tests/local only),
         --brief (session-start: open P0/P1 tickets, <=40 lines, silent offline). Env: PRODCRAFT_CF_TOKEN.
outputs: dry run prints counts only; --execute upserts D1 rows on (tenant_id, external_key) and re-plans to
         verify 0 pending. Writes go straight to D1 (REST), so the Worker's notify (Telegram/email) never fires.
Directive: directives/crm_and_pm/tracker_to_tickets.md

Visibility: a row is client-visible only when the titles file gives it a client_title. Client-visible fields are
built from that file (client_title, due_date, progress_note) plus neutral fixed text; tracker text (mistakes,
rulings, evidence) only ever lands in staff_notes, which the Worker strips for client sessions. Rows without a
client_title get internal = 1 (the Worker never returns them to a client).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "execution/crm_and_pm/prodcraft_tickets"
TITLES = Path(__file__).resolve().parent / "tracker_client_titles.json"
DEFAULT_REF = "origin/claude/gj-handoff-1207-evening"
DEFAULT_PATH = "deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md"
ROW_RE = re.compile(r"^\|\s*([A-Z]\d+(?:\.\d+)?)\s*\|")
GMAIL_RE = re.compile(r"^(\d+)\.\s+(1a2[0-9a-f]{13}(?:,\s*1a2[0-9a-f]{13})*)\s*\|(.*)$")
MSG_RE = re.compile(r"\b1a2[0-9a-f]{13}\b")
Q_RE = re.compile(r"\bQ(\d{1,2})\b")
CLOSED_WORDS = ("CLOSED", "DONE", "ANSWERED", "SENT")
SEV_FOR = {"P0": "S1", "P1": "S2", "P2": "S3", "P3": "S4"}
PEOPLE = ("Debanjan", "Keith", "Rashieda", "Diana")  # first names; ids are resolved from D1 users, never hardcoded
CLIENTS = PEOPLE[1:]
STATUSES = ("new", "in_progress", "need_info", "closed")
NEUTRAL = {
    "new": "Logged; not started yet.",
    "in_progress": "Work in progress.",
    "need_info": "Waiting on an answer.",
    "closed": "Done.",
}
FIELDS = (
    "title",
    "severity",
    "priority",
    "status",
    "impact",
    "affected",
    "steps",
    "expected",
    "actual",
    "acceptance",
    "internal",
    "staff_notes",
    "owner",
    "due_date",
    "progress_note",
)


def split_cells(line: str) -> list[str]:
    return [
        c.strip().replace("\\|", "|")
        for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]
    ]


def map_status(raw: str) -> str:
    head = raw.strip().upper()
    if head.startswith(CLOSED_WORDS):
        return "closed"
    if head.startswith(("IN-PROGRESS", "IN PROGRESS", "CLAIMED")):
        return "in_progress"
    if head.startswith(("NEEDS-", "WAITING")):
        return "need_info"
    return "new"


def parse(text: str) -> list[dict]:
    """Every table row whose first cell is a row id (A1, G65, ...). Duplicate ids get -2, -3 suffixes."""
    rows, seen, section = [], {}, ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if not ROW_RE.match(line):
            continue
        c = split_cells(line)
        rid = c[0]
        seen[rid] = seen.get(rid, 0) + 1
        key = rid if seen[rid] == 1 else f"{rid}-{seen[rid]}"
        if (
            rid.startswith("G") and len(c) >= 5
        ):  # ID | Who, date | Msg id | Ask | Status | Matrix row | Tracker
            item, status_raw, pri = c[3], c[4], ""
            done = f"Matrix row {c[5]}; tracker {c[6]}" if len(c) >= 7 else ""
            owner, link = (c[1].split(" ")[0] if c[1] else ""), (
                c[6] if len(c) >= 7 else ""
            )
        else:  # ID | Item | Pri | Status | Done when / Evidence
            item, pri, status_raw = c[1], c[2], c[3]
            done, link = (c[4] if len(c) > 4 else ""), ""
            up = status_raw.upper()
            owner = (
                "client"
                if "NEEDS-CLIENT" in up
                else "operator" if "NEEDS-OPERATOR" in up else "Prodcraft"
            )
        rows.append(
            {
                "key": key,
                "id": rid,
                "section": section,
                "item": item,
                "pri": pri.strip(),
                "link": link,
                "owner": owner,
                "who": c[1] if rid.startswith("G") and len(c) >= 5 else "",
                "gmail": False,
                "msg_ids": sorted(set(MSG_RE.findall(line))),
                "q": sorted(
                    {f"Q{n}" for n in Q_RE.findall(line)}, key=lambda s: int(s[1:])
                ),
                "status_raw": status_raw,
                "status": map_status(status_raw),
                "done_when": done,
            }
        )
    by_id = {r["id"]: r for r in rows}
    for (
        r
    ) in (
        rows
    ):  # G rows have no Pri column: inherit from the linked tracker row, else P2 ('-' -> P3)
        if r["pri"] not in SEV_FOR:
            linked = by_id.get(r["link"].strip())
            r["pri"] = (
                linked["pri"]
                if linked and linked["pri"] in SEV_FOR
                else ("P3" if r["pri"] == "-" else "P2")
            )
        r["severity"] = SEV_FOR[r["pri"]]
    return rows


def parse_gmail(text: str) -> list[dict]:
    """Numbered sweep lines: 'N. <msg id>[, <msg id>] | date | from | ask'. Key GM-<first msg id>."""
    rows = []
    for line in text.splitlines():
        m = GMAIL_RE.match(line.strip())
        if not m:
            continue
        ids = MSG_RE.findall(m.group(2))
        parts = [p.strip() for p in m.group(3).split("|")]
        rows.append(
            {
                "key": f"GM-{ids[0]}",
                "id": f"GM-{ids[0]}",
                "section": f"Gmail sweep item {m.group(1)}",
                "item": " | ".join(parts),
                "pri": "P2",
                "severity": "S3",
                "link": "",
                "owner": "Prodcraft",
                "who": "",
                "gmail": True,
                "msg_ids": ids,
                "q": sorted({f"Q{n}" for n in Q_RE.findall(line)}),
                "status_raw": "OPEN (Gmail sweep)",
                "status": "new",
                "done_when": "",
            }
        )
    return rows


def to_ticket(r: dict, titles: dict) -> dict:
    meta = titles.get(r["key"]) or {}
    pri = meta.get("priority") or r["pri"]
    if pri not in SEV_FOR:
        raise ValueError(f"{r['key']}: priority {pri!r} is not P0..P3")
    status = meta.get("status") or r["status"]
    if status not in STATUSES:
        raise ValueError(f"{r['key']}: status {status!r}")
    assignee = meta.get("assignee")
    if assignee is not None and assignee not in PEOPLE:
        raise ValueError(f"{r['key']}: assignee {assignee!r}")
    dup = meta.get("duplicate_of")
    if dup:
        status = "closed"
    ct = re.sub(r"\s+", " ", str(meta.get("client_title", ""))).strip()[:150]
    tags = (
        f"Q: {', '.join(r['q']) or '-'}. Message ids: {', '.join(r['msg_ids']) or '-'}."
    )
    staff = (
        (f"duplicate of {dup}\n" if dup else "")
        + (f"Triage: {meta['triage_reason']}\n" if meta.get("triage_reason") else "")
        + f"Tracker row {r['key']} ({r['section']}). Owner: {r['owner'] or '-'}. {tags}\n"
        f"Item: {r['item']}\nStatus: {r['status_raw']}\nDone when / evidence: {r['done_when'] or '-'}"
    )
    base = {
        "severity": SEV_FOR[pri],
        "priority": pri,
        "status": status,
        "staff_notes": staff,
    }
    if len(ct) >= 5 and not dup:  # client-visible: only curated text + neutral fixed text, never tracker text
        owner = assignee or (
            "GreenJobs"
            if r["owner"] in ("client", "Keith", "Diana", "Rashieda")
            else "Prodcraft"
        )
        note = re.sub(
            r"\s+", " ", str(meta.get("progress_note") or NEUTRAL[status])
        ).strip()[:200]
        neutral = "Tracked by Prodcraft; progress shown below."
        return {
            **base,
            "title": ct,
            "impact": neutral,
            "affected": "",
            "steps": neutral,
            "expected": "",
            "actual": "",
            "acceptance": "",
            "internal": 0,
            "owner": owner,
            "due_date": str(meta.get("due_date", ""))[:10],
            "progress_note": note,
        }
    title = re.sub(r"\s+", " ", r["item"]).strip()
    title = f"[{r['key']}] " + (title if len(title) <= 130 else title[:127] + "...")
    return {
        **base,
        "title": title,
        "impact": f"Internal row {r['key']}. {tags}",
        "affected": r["owner"],
        "steps": r["item"],
        "expected": r["done_when"],
        "actual": r["status_raw"],
        "acceptance": r["done_when"],
        "internal": 1,
        "owner": assignee or r["owner"],
        "due_date": "",
        "progress_note": "",
    }


def with_splits(rows: list[dict], titles: dict) -> list[dict]:
    """Titles entries with split_of add a synthetic row cloned from the parent (e.g. A15-W, the weekly export)."""
    by_key = {r["key"]: r for r in rows}
    out = list(rows)
    for key, meta in titles.items():
        parent = by_key.get(meta.get("split_of") or "")
        if parent and key not in by_key:
            out.append({**parent, "key": key, "id": key, "item": meta.get("item") or parent["item"],
                        "status": "new", "status_raw": f"OPEN (split from {parent['key']})", "done_when": ""})
    return out


def _first_client(text: str) -> str | None:
    hits = [(m.start(), n) for n in CLIENTS for m in [re.search(rf"\b{n}\b", text or "", re.I)] if m]
    return min(hits)[1] if hits else None


def reporters(rows: list[dict], titles: dict) -> dict:
    """key -> (first name, how). explicit raised_by > Gmail from/ask > shared msg id > leading client name > Debanjan."""
    gm = {}
    for r in rows:
        if r.get("gmail"):
            n = _first_client(r["item"])
            for mid in r["msg_ids"]:
                if n and mid not in gm:
                    gm[mid] = n
    out = {}
    for r in rows:
        rb = (titles.get(r["key"]) or {}).get("raised_by")
        if rb:
            if rb not in PEOPLE:
                raise ValueError(f"{r['key']}: raised_by {rb!r}")
            out[r["key"]] = (rb, "explicit")
            continue
        if r.get("gmail"):
            n = _first_client(r["item"])
        else:
            n = next((gm[m] for m in r["msg_ids"] if m in gm), None)
            if not n:  # a client first name at the start of the row (G rows: the Who cell comes first)
                head = f"{r.get('who', '')} {r['item']}".strip()
                m = re.match(rf"\**\s*({'|'.join(CLIENTS)})\b", head, re.I)
                n = m.group(1).capitalize() if m else None
        out[r["key"]] = (n, "heuristic") if n else ("Debanjan", "default")
    return out


def user_ids(db) -> dict:
    """First name -> user id from D1 (enabled users). Debanjan falls back to the first staff user."""
    users = db.q("SELECT id, name, role FROM users WHERE disabled = 0 ORDER BY id")
    ids = {}
    for u in users:
        first = (u["name"] or "").split(" ")[0].strip().capitalize()
        if first in PEOPLE and first not in ids:
            ids[first] = u["id"]
    if "Debanjan" not in ids:
        staff = [u["id"] for u in users if u["role"] == "staff"]
        if staff:
            ids["Debanjan"] = staff[0]
    return ids


# ---------- backends ----------
class SqliteDB:
    def __init__(self, path: str):
        self.c = sqlite3.connect(path)
        self.c.row_factory = sqlite3.Row

    def q(self, sql: str, params: list | tuple = ()) -> list[dict]:
        rows = [dict(r) for r in self.c.execute(sql, params).fetchall()]
        self.c.commit()
        return rows


class D1:
    """Cloudflare D1 REST API (account + database id pinned in wrangler.toml); token from PRODCRAFT_CF_TOKEN."""

    TRIES, GAP = 5, 0.25

    def __init__(self, timeout: float = 30):
        self.last = 0.0
        toml = (APP / "wrangler.toml").read_text(encoding="utf-8")
        acct = re.search(r'^account_id\s*=\s*"([^"]+)"', toml, re.M).group(1)
        db = re.search(r'database_id\s*=\s*"([^"]+)"', toml).group(1)
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/d1/database/{db}/query"
        self.token = os.environ.get("PRODCRAFT_CF_TOKEN", "")
        if not self.token:
            raise RuntimeError("PRODCRAFT_CF_TOKEN is not set")
        ca = os.environ.get("SSL_CERT_FILE") or (
            "/root/.ccr/ca-bundle.crt"
            if os.path.exists("/root/.ccr/ca-bundle.crt")
            else None
        )
        self.ctx = ssl.create_default_context(cafile=ca)
        self.timeout = timeout

    def q(self, sql: str, params: list | tuple = ()) -> list[dict]:
        req = urllib.request.Request(
            self.url,
            data=json.dumps({"sql": sql, "params": list(params)}).encode(),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
        )
        for attempt in range(self.TRIES):
            wait = self.GAP - (time.monotonic() - self.last)
            if wait > 0:  # throttle: at most ~4 queries/s (live D1 returned 429 code 971 on 7 Dec)
                time.sleep(wait)
            self.last = time.monotonic()
            try:
                with urllib.request.urlopen(
                    req, timeout=self.timeout, context=self.ctx
                ) as resp:
                    body = json.loads(resp.read())
                break
            except urllib.error.HTTPError as e:  # body has the D1 error text, never the token
                if e.code in (429, 500, 502, 503, 504) and attempt < self.TRIES - 1:
                    time.sleep(2**attempt)  # 1, 2, 4, 8 s
                    continue
                raise RuntimeError(f"D1 HTTP {e.code}: {e.read()[:300]!r}") from None
        if not body.get("success"):
            raise RuntimeError(f"D1 error: {body.get('errors')}")
        return body["result"][0].get("results", [])


# ---------- sync ----------
CMP = FIELDS + ("reporter_id",)


def plan(db, rows: list[dict], tenant_id: int, titles: dict) -> dict:
    ids = user_ids(db)
    who = reporters(rows, titles)
    existing = {
        r["external_key"]: r
        for r in db.q(
            f"SELECT id, number, external_key, reporter_id, {', '.join(FIELDS)} FROM tickets WHERE tenant_id = ? AND external_key IS NOT NULL",
            [tenant_id],
        )
    }
    out = {"create": [], "update": [], "unchanged": 0, "close": 0}
    for r in rows:
        t = to_ticket(r, titles)
        t["reporter_id"] = ids.get(who[r["key"]][0]) or ids.get("Debanjan")
        cur = existing.get(r["key"])
        if cur is not None and cur["status"] == "closed" and t["status"] != "closed":
            t["status"] = "closed"  # closed in the app as work lands: a re-run never reopens it
            if not t["internal"]:
                t["progress_note"] = NEUTRAL["closed"]
        if cur is None:
            out["create"].append((r["key"], t))
        elif any(str(cur[f]) != str(t[f]) for f in CMP):
            out["update"].append((cur, t))
            if t["status"] == "closed" and cur["status"] != "closed":
                out["close"] += 1
        else:
            out["unchanged"] += 1
    return out


NEXT_NUM = {
    1: "(SELECT COALESCE(MIN(number), 0) - 1 FROM tickets WHERE tenant_id = ? AND number < 0)",
    0: "(SELECT COALESCE(MAX(number), 0) + 1 FROM tickets WHERE tenant_id = ? AND number > 0)",
}
CLOSED_AT = "CASE WHEN ? = 'closed' THEN COALESCE({c}, datetime('now')) ELSE NULL END"


def apply(db, p: dict, tenant_id: int, reporter_id: int) -> None:
    cols = ", ".join(FIELDS)
    for key, t in p["create"]:
        db.q(
            f"INSERT INTO tickets (tenant_id, number, type, workaround, reporter_id, external_key, closed_at, {cols})"
            f" VALUES (?, {NEXT_NUM[t['internal']]}, 'bug', '', ?, ?, {CLOSED_AT.format(c='NULL')},"
            f" {', '.join('?' for _ in FIELDS)}) ON CONFLICT (tenant_id, external_key) DO NOTHING",
            [
                tenant_id,
                tenant_id,
                t.get("reporter_id") or reporter_id,
                key,
                t["status"],
                *(t[f] for f in FIELDS),
            ],
        )
    for cur, t in p["update"]:
        # Visibility flip renumbers, so clients never see an INT number and staff-only rows leave no client gap.
        renum = (cur["number"] < 0) != bool(t["internal"])
        db.q(
            "UPDATE tickets SET "
            + ", ".join(f"{f} = ?" for f in FIELDS)
            + ", reporter_id = ?"
            + (f", number = {NEXT_NUM[t['internal']]}" if renum else "")
            + f", updated_at = datetime('now'), closed_at = {CLOSED_AT.format(c='closed_at')} WHERE id = ?",
            [
                *(t[f] for f in FIELDS),
                t.get("reporter_id") or reporter_id,
                *([tenant_id] if renum else []),
                t["status"],
                cur["id"],
            ],
        )


def context(db, slug: str) -> tuple[int, int]:
    ten = db.q("SELECT id FROM tenants WHERE slug = ?", [slug])
    staff = db.q(
        "SELECT id FROM users WHERE role = 'staff' AND disabled = 0 ORDER BY id LIMIT 1"
    )
    if not ten or not staff:
        raise RuntimeError(f"tenant '{slug}' or a staff user not found")
    return ten[0]["id"], staff[0]["id"]


def read_source(src: str | None) -> str:
    if src:
        return Path(src).read_text(encoding="utf-8")
    return subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{DEFAULT_REF}:{DEFAULT_PATH}"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout


def brief(db, limit: int = 40) -> str:
    rows = db.q(
        "SELECT t.number, t.title, t.status, t.priority, tn.slug FROM tickets t JOIN tenants tn ON tn.id = t.tenant_id"
        " WHERE t.priority IN ('P0','P1') AND t.status IN ('new','in_progress','need_info')"
        " ORDER BY t.priority, t.number DESC LIMIT ?",
        [limit],
    )
    out = []
    for r in rows:
        n = r["number"]
        out.append(
            f"{r['slug'][:3].upper()}-{'INT-' + str(-n) if n < 0 else n} {r['priority']} {r['status']} {r['title'][:90]}"
        )
    return "\n".join(out[:limit])


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--source")
    ap.add_argument(
        "--gmail",
        help="Gmail sweep markdown with numbered '<msg id> | date | from | ask' lines",
    )
    ap.add_argument(
        "--titles",
        default=str(TITLES),
        help="JSON {row key: {client_title, due_date, progress_note}}",
    )
    ap.add_argument("--tenant", default="greenjobs")
    ap.add_argument(
        "--execute",
        action="store_true",
        help="write to D1 (default: dry run, counts only)",
    )
    ap.add_argument(
        "--sqlite", help="use a local SQLite file instead of live D1 (tests)"
    )
    ap.add_argument(
        "--brief",
        action="store_true",
        help="print open P0/P1 tickets (<=40 lines); silent on any error",
    )
    ap.add_argument(
        "--list-staff-only",
        action="store_true",
        help="print the keys that stay staff-only",
    )
    a = ap.parse_args()
    if a.brief:
        try:
            db = SqliteDB(a.sqlite) if a.sqlite else D1(timeout=4)
            out = brief(db)
            if out:
                print(out)
        except (
            Exception
        ):  # noqa: BLE001 - session-start helper must stay silent offline (fail open on advice)
            pass
        return 0
    rows = parse(read_source(a.source))
    if a.gmail:
        rows += parse_gmail(Path(a.gmail).read_text(encoding="utf-8"))
    titles = (
        json.loads(Path(a.titles).read_text(encoding="utf-8"))
        if Path(a.titles).exists()
        else {}
    )
    rows = with_splits(rows, titles)
    tickets = [to_ticket(r, titles) for r in rows]
    if a.list_staff_only:
        print(" ".join(r["key"] for r, t in zip(rows, tickets) if t["internal"]))
    db = SqliteDB(a.sqlite) if a.sqlite else D1()
    tenant_id, reporter_id = context(db, a.tenant)
    p = plan(db, rows, tenant_id, titles)
    vis = sum(1 for t in tickets if not t["internal"])
    print(
        f"{'EXECUTE' if a.execute else 'DRY-RUN'} rows={len(rows)} client_visible={vis} staff_only={len(rows) - vis} "
        f"create={len(p['create'])} update={len(p['update'])} "
        f"close={p['close'] + sum(1 for _, t in p['create'] if t['status'] == 'closed')} unchanged={p['unchanged']}"
    )
    if a.execute:
        apply(db, p, tenant_id, reporter_id)
        after = plan(db, rows, tenant_id, titles)
        print(
            f"VERIFY pending_create={len(after['create'])} pending_update={len(after['update'])}"
        )
        if after["create"] or after["update"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
