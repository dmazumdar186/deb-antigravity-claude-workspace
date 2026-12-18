"""Sync the GreenJobs open-items tracker and Gmail client asks into Prodcraft Tickets (two-layer tickets).

description: Upsert GreenJobs tracker rows + Gmail sweep asks into Prodcraft Tickets D1, staff-only unless a client_title is set.
inputs:  --source <MASTER_OPEN_ITEMS.md> (default: git show origin/claude/gj-handoff-1207-evening:<path>),
         --gmail <gmail sweep .md> (optional), --titles <client titles JSON> (default tracker_client_titles.json),
         --tenant greenjobs, --execute (default is a dry run), --sqlite <file> (tests/local only),
         --brief (session-start: open P0/P1 tickets, all tenants, <=200 lines; the hook shows P0 titles + a P1 count; silent offline). Env: PRODCRAFT_CF_TOKEN.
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
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "execution/crm_and_pm/prodcraft_tickets"
TITLES = Path(__file__).resolve().parent / "tracker_client_titles.json"
DEFAULT_REF = "origin/main"  # MASTER is merged to main each unit; the 1207 branch went stale (9 Dec)
DEFAULT_PATH = "deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md"
ROW_RE = re.compile(r"^\|\s*([A-Z]\d+(?:\.\d+)?)\s*\|")
GMAIL_RE = re.compile(r"^(\d+)\.\s+(1a2[0-9a-f]{13}(?:,\s*1a2[0-9a-f]{13})*)\s*\|(.*)$")
MSG_RE = re.compile(r"\b1a2[0-9a-f]{13}\b")
Q_RE = re.compile(r"\bQ(\d{1,2})\b")
CLOSED_WORDS = ("CLOSED", "DONE", "ANSWERED", "SENT", "SUPERSEDED")
SEV_FOR = {"P0": "S1", "P1": "S2", "P2": "S3", "P3": "S4"}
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
    ct = re.sub(r"\s+", " ", str(meta.get("client_title", ""))).strip()[:150]
    tags = (
        f"Q: {', '.join(r['q']) or '-'}. Message ids: {', '.join(r['msg_ids']) or '-'}."
    )
    staff = (
        f"Tracker row {r['key']} ({r['section']}). Owner: {r['owner'] or '-'}. {tags}\n"
        f"Item: {r['item']}\nStatus: {r['status_raw']}\nDone when / evidence: {r['done_when'] or '-'}"
    )
    base = {
        "severity": r["severity"],
        "priority": r["pri"],
        "status": r["status"],
        "staff_notes": staff,
    }
    if (
        len(ct) >= 5
    ):  # client-visible: only curated text + neutral fixed text, never tracker text
        owner = (
            "GreenJobs"
            if r["owner"] in ("client", "Keith", "Diana", "Rashieda")
            else "Prodcraft"
        )
        note = re.sub(
            r"\s+", " ", str(meta.get("progress_note") or NEUTRAL[r["status"]])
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
        "owner": r["owner"],
        "due_date": "",
        "progress_note": "",
    }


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

    def __init__(self, timeout: float = 30):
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
        try:
            with urllib.request.urlopen(
                req, timeout=self.timeout, context=self.ctx
            ) as resp:
                body = json.load(resp)
        except (
            urllib.error.HTTPError
        ) as e:  # body has the D1 error text, never the token
            raise RuntimeError(f"D1 HTTP {e.code}: {e.read()[:300]!r}") from None
        if not body.get("success"):
            raise RuntimeError(f"D1 error: {body.get('errors')}")
        return body["result"][0].get("results", [])


# ---------- sync ----------
def plan(db, rows: list[dict], tenant_id: int, titles: dict, allow_publish: bool = False) -> dict:
    existing = {
        r["external_key"]: r
        for r in db.q(
            f"SELECT id, number, external_key, {', '.join(FIELDS)} FROM tickets WHERE tenant_id = ? AND external_key IS NOT NULL",
            [tenant_id],
        )
    }
    out = {"create": [], "update": [], "unchanged": 0, "close": 0}
    for r in rows:
        t = to_ticket(r, titles)
        cur = existing.get(r["key"])
        if cur is not None and int(cur["internal"] or 0) == 1 and not t["internal"] and not allow_publish:
            # A staff-only row never turns client-visible by sync alone (9 Dec: F4-2 leaked as GRE-7 for ~2 min).
            t = {**t, "internal": 1}
        if cur is None:
            out["create"].append((r["key"], t))
        elif any(str(cur[f]) != str(t[f]) for f in FIELDS):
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
                reporter_id,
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
            + (f", number = {NEXT_NUM[t['internal']]}" if renum else "")
            + f", updated_at = datetime('now'), closed_at = {CLOSED_AT.format(c='closed_at')} WHERE id = ?",
            [
                *(t[f] for f in FIELDS),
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


def brief(db, limit: int = 200) -> str:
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
        "--allow-publish",
        action="store_true",
        help="let a titled row that is staff-only in D1 become client-visible (default: keep it staff-only)",
    )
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
        except Exception as e:  # noqa: BLE001 - fail open on advice: stdout stays silent offline; reason to stderr (session-start.sh drops it via 2>/dev/null)
            print(f"[tracker_to_tickets] brief skipped: {type(e).__name__}", file=sys.stderr)
        return 0
    rows = parse(read_source(a.source))
    if a.gmail:
        rows += parse_gmail(Path(a.gmail).read_text(encoding="utf-8"))
    titles = (
        json.loads(Path(a.titles).read_text(encoding="utf-8"))
        if Path(a.titles).exists()
        else {}
    )
    tickets = [to_ticket(r, titles) for r in rows]
    if a.list_staff_only:
        print(" ".join(r["key"] for r, t in zip(rows, tickets) if t["internal"]))
    db = SqliteDB(a.sqlite) if a.sqlite else D1()
    tenant_id, reporter_id = context(db, a.tenant)
    p = plan(db, rows, tenant_id, titles, a.allow_publish)
    vis = sum(1 for t in tickets if not t["internal"])
    print(
        f"{'EXECUTE' if a.execute else 'DRY-RUN'} rows={len(rows)} client_visible={vis} staff_only={len(rows) - vis} "
        f"create={len(p['create'])} update={len(p['update'])} "
        f"close={p['close'] + sum(1 for _, t in p['create'] if t['status'] == 'closed')} unchanged={p['unchanged']}"
    )
    if a.execute:
        apply(db, p, tenant_id, reporter_id)
        after = plan(db, rows, tenant_id, titles, a.allow_publish)
        print(
            f"VERIFY pending_create={len(after['create'])} pending_update={len(after['update'])}"
        )
        if after["create"] or after["update"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
