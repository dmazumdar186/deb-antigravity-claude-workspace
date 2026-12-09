"""
description: Unit tests for tracker_to_tickets (parser count, idempotent upsert, two-layer visibility, brief).
inputs: tracker source via git ref (or TRACKER_SOURCE env path), optional GMAIL_SWEEP env path
outputs: pytest results; temp sqlite DBs only
"""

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

# Frozen snapshot (127 rows) for the count tests; the live default ref moved to origin/main on 9 Dec.
_live_ref, tt.DEFAULT_REF = tt.DEFAULT_REF, "origin/claude/gj-handoff-1207-evening"
SRC = tt.read_source(os.environ.get("TRACKER_SOURCE"))
tt.DEFAULT_REF = _live_ref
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
    assert 0 < len(out) <= 200 and all(re.match(r"GRE-INT-\d+ P[01] ", ln) for ln in out)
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


def test_sync_never_publishes_staff_only_row(tmp_path):
    db = tt.SqliteDB(fresh_db(tmp_path))
    rows = tt.parse(SRC)
    key = rows[0]["key"]
    titles = {key: {"client_title": "Neutral client title", "due_date": "2026-12-12"}}
    tid, rid = tt.context(db, "greenjobs")
    tt.apply(db, tt.plan(db, rows, tid, {}), tid, rid)  # all staff-only
    p = tt.plan(db, rows, tid, titles)  # titled now, but the default must not publish
    tt.apply(db, p, tid, rid)
    assert db.q("SELECT COUNT(id) n FROM tickets WHERE internal=0")[0]["n"] == 0
    assert len(tt.plan(db, rows, tid, titles)["update"]) == 0  # converged, no flapping
    tt.apply(db, tt.plan(db, rows, tid, titles, allow_publish=True), tid, rid)
    v = db.q("SELECT number FROM tickets WHERE internal=0")
    assert len(v) == 1 and v[0]["number"] == 1


def test_superseded_row_closes_ticket():
    # 9 Dec: G50 read "SUPERSEDED 8 Dec: 5105.zip fetched" yet synced as an open need_info ticket (GRE-INT-109).
    assert tt.map_status("SUPERSEDED 8 Dec: 5105.zip fetched") == "closed"
    assert tt.map_status("NEEDS-CLIENT") == "need_info"
