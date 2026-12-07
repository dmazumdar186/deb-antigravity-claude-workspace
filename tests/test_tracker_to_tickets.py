"""
description: Unit tests for tracker_to_tickets (parser count, idempotent upsert, two-layer visibility, brief).
inputs: tracker source via git ref (or TRACKER_SOURCE env path), optional GMAIL_SWEEP env path
outputs: pytest results; temp sqlite DBs only
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "execution" / "crm_and_pm"))
import tracker_to_tickets as tt  # noqa: E402

SRC = tt.read_source(os.environ.get("TRACKER_SOURCE"))
GMAIL = os.environ.get(
    "GMAIL_SWEEP",
    "/tmp/claude-0/s/109947505983/scratchpad/gmail_sweep_2026-12-07_part2.md",
)


def fresh_db(tmp_path):
    p = tmp_path / "t.db"
    c = sqlite3.connect(p)
    c.executescript((tt.APP / "schema.sql").read_text(encoding="utf-8"))
    c.execute("INSERT INTO tenants (name, slug) VALUES ('GreenJobs', 'greenjobs')")
    c.execute(
        "INSERT INTO users (email, name, role, pw_hash, pw_salt, tenant_id) VALUES ('s@x.test','S','staff','x','y',NULL)"
    )
    c.commit()
    c.close()
    return str(p)


def test_parser_count_matches_independent_regex():
    independent = len(re.findall(r"(?m)^\| [A-Z]\d", SRC))
    rows = tt.parse(SRC)
    assert len(rows) == independent == 127
    assert len({r["key"] for r in rows}) == len(rows)  # duplicate ids get unique keys


@pytest.mark.skipif(not Path(GMAIL).exists(), reason="gmail sweep not present")
def test_gmail_count():
    assert len(tt.parse_gmail(Path(GMAIL).read_text(encoding="utf-8"))) == 17


def test_upsert_idempotent_and_closes(tmp_path):
    db = tt.SqliteDB(fresh_db(tmp_path))
    rows = tt.parse(SRC)
    tid, rid = tt.context(db, "greenjobs")
    p1 = tt.plan(db, rows, tid, {})
    assert len(p1["create"]) == 127
    tt.apply(db, p1, tid, rid)
    p2 = tt.plan(db, rows, tid, {})
    assert (len(p2["create"]), len(p2["update"]), p2["unchanged"]) == (0, 0, 127)
    closed = sum(1 for r in rows if tt.map_status(r["status"]) == "closed")
    n = db.q(
        "SELECT COUNT(id) n FROM tickets WHERE status='closed' AND closed_at IS NOT NULL"
    )[0]["n"]
    assert n == closed > 0


def test_two_layers(tmp_path):
    db = tt.SqliteDB(fresh_db(tmp_path))
    rows = tt.parse(SRC)
    key = rows[0]["key"]
    titles = {key: {"client_title": "Neutral client title", "due_date": "2026-12-12"}}
    tid, rid = tt.context(db, "greenjobs")
    tt.apply(db, tt.plan(db, rows, tid, titles), tid, rid)
    assert db.q("SELECT COUNT(id) n FROM tickets WHERE internal=1")[0]["n"] == 126
    v = db.q("SELECT * FROM tickets WHERE internal=0")
    assert (
        len(v) == 1 and v[0]["title"] == "Neutral client title" and v[0]["number"] == 1
    )
    assert all(
        n < 0
        for (n,) in [
            (r["number"],) for r in db.q("SELECT number FROM tickets WHERE internal=1")
        ]
    )
    # no tracker text leaks into a client-visible field
    item = rows[0]["item"][:40]
    for f in (
        "title",
        "impact",
        "affected",
        "steps",
        "expected",
        "actual",
        "acceptance",
        "progress_note",
        "owner",
    ):
        assert item not in str(v[0][f]), f
    assert item in v[0]["staff_notes"]
    # flip back to staff-only renumbers negative
    tt.apply(db, tt.plan(db, rows, tid, {}), tid, rid)
    assert db.q("SELECT COUNT(id) n FROM tickets WHERE internal=0")[0]["n"] == 0


def test_brief_cli(tmp_path):
    path = fresh_db(tmp_path)
    db = tt.SqliteDB(path)
    tid, rid = tt.context(db, "greenjobs")
    tt.apply(db, tt.plan(db, tt.parse(SRC), tid, {}), tid, rid)
    out = subprocess.run(
        [
            sys.executable,
            str(ROOT / "execution/crm_and_pm/tracker_to_tickets.py"),
            "--brief",
            "--sqlite",
            path,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    ).stdout.splitlines()
    assert 0 < len(out) <= 40 and all(re.match(r"GRE-INT-\d+ P[01] ", ln) for ln in out)
    bad = subprocess.run(
        [
            sys.executable,
            str(ROOT / "execution/crm_and_pm/tracker_to_tickets.py"),
            "--brief",
            "--sqlite",
            "/nonexistent/x.db",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    assert bad.stdout == "" and bad.returncode == 0
# ---------- reporters, priority override, dedupe, triage, throttle (2026-12-07) ----------
def people_db(tmp_path):
    path = fresh_db(tmp_path)
    c = sqlite3.connect(path)
    c.execute("UPDATE users SET name='Debanjan (Prodcraft)' WHERE role='staff'")
    for n in ("Keith Molony", "Rashieda Ely", "Diana Lupu"):
        c.execute(
            "INSERT INTO users (email, name, role, pw_hash, pw_salt, tenant_id) VALUES (?,?,'client','x','y',1)",
            (n.split()[0].lower() + "@gj.test", n),
        )
    c.commit()
    c.close()
    return tt.SqliteDB(path)


def g(key, item, msg=(), who=""):
    return {
        "key": key,
        "id": key,
        "section": "s",
        "item": item,
        "pri": "P2",
        "severity": "S3",
        "link": "",
        "owner": who or "Prodcraft",
        "who": who,
        "msg_ids": list(msg),
        "q": [],
        "status_raw": "OPEN",
        "status": "new",
        "done_when": "",
        "gmail": key.startswith("GM-"),
    }


def test_reporter_precedence():
    gm = [g("GM-1", "3 Dec | x.com | Diana: hi. Keith: yes", ["1a2aaaaaaaaaaaaa"])]
    titles = {"T1": {"raised_by": "Rashieda"}}
    rows = gm + [
        g("T1", "Keith asks"),
        g("T2", "foo", ["1a2aaaaaaaaaaaaa"]),
        g("T3", "Keith: do x"),
        g("T4", "nobody here"),
        g("T5", "ask", who="Rashieda"),
    ]
    got = tt.reporters(rows, titles)
    assert got == {
        "GM-1": ("Diana", "heuristic"),
        "T1": ("Rashieda", "explicit"),
        "T2": ("Diana", "heuristic"),
        "T3": ("Keith", "heuristic"),
        "T4": ("Debanjan", "default"),
        "T5": ("Rashieda", "heuristic"),
    }


def test_reporter_ids_from_db_and_idempotent(tmp_path):
    db = people_db(tmp_path)
    ids = tt.user_ids(db)
    assert (
        set(ids) == {"Debanjan", "Keith", "Rashieda", "Diana"}
        and ids["Keith"] != ids["Debanjan"]
    )
    rows = [g("A9", "Keith: x"), g("A8", "plain")]
    tid, _ = tt.context(db, "greenjobs")
    tt.apply(db, tt.plan(db, rows, tid, {}), tid, ids["Debanjan"])
    r = {
        x["external_key"]: x["reporter_id"]
        for x in db.q("SELECT external_key, reporter_id FROM tickets")
    }
    assert r == {"A9": ids["Keith"], "A8": ids["Debanjan"]}
    p = tt.plan(db, rows, tid, {"A8": {"raised_by": "Diana"}})
    assert len(p["update"]) == 1  # reporter change alone is an update
    tt.apply(db, p, tid, ids["Debanjan"])
    assert (
        db.q("SELECT reporter_id FROM tickets WHERE external_key='A8'")[0][
            "reporter_id"
        ]
        == ids["Diana"]
    )
    p = tt.plan(db, rows, tid, {"A8": {"raised_by": "Diana"}})
    assert (len(p["create"]), len(p["update"]), p["unchanged"]) == (0, 0, 2)


def test_priority_override_duplicate_assignee():
    r = g("X1", "item")
    t = tt.to_ticket(
        r,
        {
            "X1": {
                "client_title": "Some title",
                "priority": "P0",
                "assignee": "Keith",
                "triage_reason": "SECRET-REASON",
            }
        },
    )
    assert (t["priority"], t["severity"], t["owner"], t["internal"]) == (
        "P0",
        "S1",
        "Keith",
        0,
    )
    assert "SECRET-REASON" in t["staff_notes"]
    assert all("SECRET" not in str(t[f]) for f in tt.FIELDS if f != "staff_notes")
    d = tt.to_ticket(r, {"X1": {"client_title": "Some title", "duplicate_of": "A2"}})
    assert (
        d["internal"] == 1
        and d["status"] == "closed"
        and d["staff_notes"].startswith("duplicate of A2")
    )
    s = tt.to_ticket(r, {"X1": {"priority": "P3", "assignee": "Diana"}})
    assert (s["internal"], s["priority"], s["severity"], s["owner"]) == (
        1,
        "P3",
        "S4",
        "Diana",
    )
    with pytest.raises(ValueError):
        tt.to_ticket(r, {"X1": {"priority": "P9"}})


def test_titles_file_decisions():
    t = json.loads(tt.TITLES.read_text(encoding="utf-8"))
    assert {
        k
        for k, v in t.items()
        if v.get("priority") == "P0" and not v.get("duplicate_of")
    } == {"A1"}
    assert t["A15"]["status"] == "closed" and "newsletter sent" in t["A15"]["triage_reason"]
    w = t["A15-W"]
    assert (w["split_of"], w["priority"], w["assignee"], w["due_date"], w["raised_by"]) == (
        "A15", "P1", "Debanjan", "2026-12-14", "Rashieda")
    dup = {k: v["duplicate_of"] for k, v in t.items() if v.get("duplicate_of")}
    assert dup == {
        "G18": "A1",
        "G49": "A1",
        "G50": "A1",
        "F12": "A1",
        "F2": "A1",
        "G48": "A15",
        "G37": "A2",
        "G38": "A3",
        "G39": "A4",
        "G44": "A4",
        "G1": "A10",
        "F10": "B8",
        "G30": "A11",
        "G43": "A5",
        "G47": "B10",
    }
    for k in "B1 B2 B3 B5 C2 C3 C4 C5 F1 F4-2 F15 D1 G34".split():
        assert t[k]["priority"] == "P1", k
    rb = {
        "Keith": "A1 A11",
        "Rashieda": "A2 A3 A4 A5 G12 G13 G15 G33 G34 B10 G46 A15",
        "Diana": "G9 G27 G28",
        "Debanjan": "B9 C2 C3 C4 C5 F6 C8",
    }
    for who, keys in rb.items():
        for k in keys.split():
            assert t[k]["raised_by"] == who, k
    rows = tt.parse(SRC) + (
        tt.parse_gmail(Path(GMAIL).read_text(encoding="utf-8"))
        if Path(GMAIL).exists()
        else []
    )
    for r in rows:  # every open ticket is triaged: priority + assignee + reason
        m = t.get(r["key"], {})
        if r["status"] != "closed" and not m.get("duplicate_of"):
            assert (
                m.get("priority") in tt.SEV_FOR
                and m.get("assignee") in tt.PEOPLE
                and m.get("triage_reason")
            ), r["key"]


class _Resp:
    def __init__(self, body):
        self.b = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return self.b


def test_d1_retries_429(monkeypatch):
    import io
    import urllib.error

    calls, sleeps = [], []

    def fake(req, timeout=None, context=None):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError(
                "u", 429, "x", {}, io.BytesIO(b'{"errors":[{"code":971}]}')
            )
        return _Resp({"success": True, "result": [{"results": [{"n": 1}]}]})

    monkeypatch.setenv("PRODCRAFT_CF_TOKEN", "dummy")
    monkeypatch.setattr(tt.urllib.request, "urlopen", fake)
    monkeypatch.setattr(tt.time, "sleep", lambda s: sleeps.append(s))
    assert tt.D1().q("SELECT 1 n") == [{"n": 1}]
    assert len(calls) == 3 and [s for s in sleeps if s >= 1] == [1, 2]
    calls.clear()

    def always(req, timeout=None, context=None):
        calls.append(1)
        raise urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(tt.urllib.request, "urlopen", always)
    with pytest.raises(RuntimeError, match="429"):
        tt.D1().q("SELECT 1")
    assert len(calls) == 5


def test_split_row_status_override_and_closed_sticks(tmp_path):
    db = people_db(tmp_path)
    ids = tt.user_ids(db)
    titles = {"X1": {"status": "closed", "triage_reason": "done"},
              "X1-W": {"split_of": "X1", "item": "Weekly export", "priority": "P1", "assignee": "Debanjan",
                       "raised_by": "Keith", "triage_reason": "repeatable"}}
    rows = tt.with_splits([g("X1", "today"), g("X2", "other")], titles)
    assert [r["key"] for r in rows] == ["X1", "X2", "X1-W"]
    tid, _ = tt.context(db, "greenjobs")
    tt.apply(db, tt.plan(db, rows, tid, titles), tid, ids["Debanjan"])
    st = {x["external_key"]: (x["status"], x["reporter_id"]) for x in db.q("SELECT external_key, status, reporter_id FROM tickets")}
    assert st["X1"][0] == "closed" and st["X1-W"] == ("new", ids["Keith"])
    db.q("UPDATE tickets SET status='closed', closed_at=datetime('now') WHERE external_key='X2'")  # staff closes live
    p = tt.plan(db, rows, tid, titles)
    assert (len(p["create"]), len(p["update"]), p["unchanged"]) == (0, 0, 3)  # closed sticks; re-run is a no-op
