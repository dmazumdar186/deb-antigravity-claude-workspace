"""Tests for ops/d1_dump_order.py: offline, no network, sqlite3 only."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import d1_dump_order as DO
import pytest

TRICKY = "a;b -- not comment\n/* nor this */ it''s \"q\" `b` [c] ;end"

CHILD_FIRST = f"""PRAGMA defer_foreign_keys=TRUE;
CREATE TABLE job_flags (
  job_id TEXT PRIMARY KEY REFERENCES "jobs" (id), -- comment with 'quote; and "dq"
  note TEXT
);
INSERT INTO "job_flags" VALUES('j1','{TRICKY}');
CREATE TABLE applications (id TEXT PRIMARY KEY, job_id TEXT REFERENCES jobs(id), parent TEXT REFERENCES applications(id));
INSERT INTO "applications" VALUES('a1','j1',NULL);
/* block; comment */ CREATE TABLE IF NOT EXISTS "jobs" (id TEXT PRIMARY KEY, employer_id TEXT REFERENCES [employers] (id), title TEXT);
INSERT INTO "jobs" VALUES('j1','e1','line1
line2; -- x');
CREATE TABLE employers (id TEXT PRIMARY KEY, name TEXT);
INSERT INTO "employers" VALUES('e1','Acme;''s');
CREATE TABLE seqd (id INTEGER PRIMARY KEY AUTOINCREMENT);
DELETE FROM sqlite_sequence;
INSERT INTO "sqlite_sequence" VALUES('seqd',5);
CREATE INDEX applications_job ON applications (job_id);
CREATE TRIGGER t AFTER INSERT ON jobs BEGIN UPDATE jobs SET title = title || ';' WHERE id = NEW.id; END;
CREATE VIEW v AS SELECT id FROM jobs;
"""


def run(tmp_path: Path, text: str, *extra: str) -> tuple[int, dict, Path]:
    src = tmp_path / "in.sql"
    src.write_text(text, encoding="utf-8", newline="")
    out = tmp_path / "out.sql"
    rc = DO.main(["--in", str(src), "--out", str(out), *extra])
    return rc, out


def summary(capsys) -> dict:
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def replay(sql: str) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(sql)
    return con


def split(text: str) -> list[str]:
    import io

    return list(DO.split_statements(io.StringIO(text)))


def test_splitter_respects_strings_comments_identifiers():
    stmts = split(
        f"INSERT INTO t VALUES('{TRICKY}');\n-- c; c\nSELECT \"a;b\", [x;y], `z;w` /* ; */;"
    )
    assert len(stmts) == 2
    assert TRICKY in stmts[0]
    assert stmts[1].strip().startswith("-- c; c")


@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 7, 64])
def test_splitter_chunk_boundaries(monkeypatch, chunk):
    whole = split(CHILD_FIRST)
    monkeypatch.setattr(DO, "CHUNK", chunk)
    assert split(CHILD_FIRST) == whole
    assert len(whole) == 15


def test_child_before_parent_is_fixed(tmp_path, capsys):
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        replay(CHILD_FIRST)
    rc, out = run(tmp_path, CHILD_FIRST)
    s = summary(capsys)
    assert rc == 0
    assert list(s["tables"]) == [
        "employers",
        "jobs",
        "job_flags",
        "applications",
        "seqd",
    ]
    con = replay(out.read_text(encoding="utf-8"))
    assert con.execute("SELECT note FROM job_flags").fetchone()[0] == TRICKY.replace(
        "''", "'"
    )
    assert con.execute("SELECT title FROM jobs").fetchone()[0] == "line1\nline2; -- x"
    assert con.execute("SELECT seq FROM sqlite_sequence").fetchone()[0] == 5
    assert con.execute("SELECT count(*) FROM v").fetchone()[0] == 1
    text = out.read_text(encoding="utf-8")
    assert text.startswith("PRAGMA defer_foreign_keys=TRUE;\n")
    assert text.index("DELETE FROM sqlite_sequence") > text.index(
        'INSERT INTO "applications"'
    )
    assert text.index("CREATE INDEX") > text.index('INSERT INTO "sqlite_sequence"')
    assert text.index("CREATE TRIGGER") < text.index("CREATE VIEW")


def test_count_conservation(tmp_path, capsys):
    rc, out = run(tmp_path, CHILD_FIRST)
    s = summary(capsys)
    assert rc == 0
    assert s["statements_in"] == s["statements_out"] == len(split(CHILD_FIRST)) == 15
    assert len(split(out.read_text(encoding="utf-8"))) == 15
    assert s["pragmas"] == 1 and s["sqlite_sequence"] == 2 and s["other"] == 3
    assert s["tables"]["jobs"] == 1 and s["missing_parents"] == []
    assert sorted(x.strip() for x in split(out.read_text(encoding="utf-8"))) == sorted(
        x.strip() for x in split(CHILD_FIRST)
    )


def test_idempotent(tmp_path, capsys):
    rc, out = run(tmp_path, CHILD_FIRST)
    assert rc == 0
    out2 = tmp_path / "out2.sql"
    assert DO.main(["--in", str(out), "--out", str(out2)]) == 0
    assert out.read_bytes() == out2.read_bytes()


def test_cycle_exits_1(tmp_path, capsys):
    text = (
        "CREATE TABLE a (id TEXT PRIMARY KEY, b_id TEXT REFERENCES b (id));\n"
        "CREATE TABLE b (id TEXT PRIMARY KEY, a_id TEXT REFERENCES a (id));\n"
    )
    rc, out = run(tmp_path, text)
    s = summary(capsys)
    assert rc == 1 and not s["ok"]
    assert "cycle" in s["error"] and "a" in s["error"] and "b" in s["error"]
    assert not out.exists() and not (tmp_path / "out.sql.tmp").exists()


def test_unterminated_exits_1(tmp_path, capsys):
    rc, _ = run(tmp_path, "CREATE TABLE a (id TEXT);\nINSERT INTO a VALUES('x);\n")
    assert rc == 1 and "unterminated" in summary(capsys)["error"]


def test_refuses_existing_out_unless_force(tmp_path, capsys):
    (tmp_path / "out.sql").write_text("keep", encoding="utf-8")
    rc, out = run(tmp_path, CHILD_FIRST)
    assert rc == 2 and out.read_text(encoding="utf-8") == "keep"
    rc, out = run(tmp_path, CHILD_FIRST, "--force")
    assert rc == 0 and out.read_text(encoding="utf-8").startswith("PRAGMA")


def test_usage_errors(tmp_path):
    assert DO.main([]) == 2
    assert (
        DO.main(["--in", str(tmp_path / "nope.sql"), "--out", str(tmp_path / "o.sql")])
        == 2
    )


def test_comment_only_tail_kept_not_counted(tmp_path, capsys):
    rc, out = run(tmp_path, "CREATE TABLE a (id TEXT);\n-- trailing note; done\n")
    s = summary(capsys)
    assert rc == 0 and s["statements_in"] == s["statements_out"] == 1
    assert out.read_text(encoding="utf-8").endswith("-- trailing note; done\n")


def test_offline_drill_replays_a_child_before_parent_export(tmp_path):
    """The 28 Nov D1 bug: an export with jobs AFTER job_flags. Raw replay with FKs on fails (proves the check can
    fire); the drill's restore_sqlite (reordered, FKs on) restores every row."""
    import sqlite3

    import d1_restore_drill as RD

    dump = tmp_path / "export.sql"
    dump.write_text(
        "PRAGMA defer_foreign_keys=TRUE;\n"
        "CREATE TABLE job_flags (job_id TEXT PRIMARY KEY REFERENCES jobs (id));\n"
        "INSERT INTO \"job_flags\" VALUES('j1');\n"
        "CREATE TABLE jobs (id TEXT PRIMARY KEY, title TEXT);\n"
        "INSERT INTO \"jobs\" VALUES('j1','a; b -- c');\n",
        encoding="utf-8",
    )
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys=ON")
    with pytest.raises(sqlite3.OperationalError, match="no such table: main.jobs"):
        con.executescript(dump.read_text(encoding="utf-8"))
    assert RD.restore_sqlite(dump, ["jobs", "job_flags"]) == {"jobs": 1, "job_flags": 1}
    assert not (tmp_path / "export.sql.ordered.sql").exists()
