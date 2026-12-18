"""Tests for d1_dump_to_sqlite.py: same rows as the reconcilers' in-memory --d1-dump load, refusal outside the run dir.

description: offline unit tests (tempfile run dir via dpa_guard.RunDir); no network.
inputs: none
outputs: pytest results
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import d1_dump_to_sqlite as m  # noqa: E402
import dpa_guard  # noqa: E402

DUMP = (
    "PRAGMA defer_foreign_keys=TRUE;\r\n"
    "CREATE TABLE jobs (id TEXT PRIMARY KEY, body TEXT);\n"
    "INSERT INTO \"jobs\" VALUES('a','line1\r\nline2; still a value;');\n"
    "INSERT INTO \"jobs\" VALUES('b',\n'multi\nline');\n"
    "CREATE INDEX ix ON jobs(body);\n"
)


def _rows(c):
    return sorted(c.execute("SELECT id, body FROM jobs").fetchall())


def test_matches_in_memory_load():
    with dpa_guard.RunDir() as run:
        os.environ["GJ_RUN_DIR"] = str(run)
        src = run / "d1.sql"
        src.write_bytes(DUMP.encode("utf-8"))
        dst = run / "d1.sqlite"
        assert m.main([str(src), str(dst), "--batch", "1"]) == 0
        mem = sqlite3.connect(":memory:")
        with open(src, encoding="utf-8", newline="") as fh:
            mem.executescript(fh.read())
        disk = sqlite3.connect(dst)
        assert _rows(disk) == _rows(mem)
        assert _rows(disk)[0][1] == "line1\r\nline2; still a value;"
        disk.close()
        assert m.main([str(src), str(dst)]) == 0  # re-run overwrites, same result
        assert _rows(sqlite3.connect(dst)) == _rows(mem)


def test_refuses_outside_run_dir(tmp_path):
    src = tmp_path / "d1.sql"
    src.write_text(DUMP)
    assert m.main([str(src), str(tmp_path / "out.sqlite")]) == 2
