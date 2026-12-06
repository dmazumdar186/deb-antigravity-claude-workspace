"""ops/staging_synthetic_seed.py: synthetic-only, schema-valid, idempotent, staging-only."""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/ops"))
import staging_synthetic_seed as seed  # noqa: E402

D1 = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/d1"


def schema_db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        try:
            db.executescript(m.read_text(encoding="utf-8"))
        except (
            sqlite3.OperationalError
        ):  # a migration the schema snapshot already carries (duplicate column)
            pass
    return db


def test_builds_schema_valid_synthetic_rows_and_reruns_converge(tmp_path):
    m = seed.build(tmp_path, 0.005)
    db = schema_db()
    for _ in range(2):  # second load = no-op (ON CONFLICT DO NOTHING)
        for f in m["files"]:
            db.executescript((tmp_path / f).read_text(encoding="utf-8"))
    for table, n in m["counts"].items():
        assert db.execute(f"SELECT count(1) FROM {table}").fetchone()[0] == n, table
    assert (
        db.execute(
            "SELECT count(1) FROM audit_log WHERE action = ?", (seed.MARKER_ACTION,)
        ).fetchone()[0]
        == 1
    )
    assert (
        db.execute("SELECT count(1) FROM jobs WHERE status != 'closed'").fetchone()[0]
        == 0
    )  # boards unchanged
    ie, uk = (
        db.execute("SELECT count(1) FROM jobs WHERE site = ?", (s,)).fetchone()[0]
        for s in ("ie", "uk")
    )
    assert uk > ie  # prod split: UK ~2.75x IE
    sql = "".join((tmp_path / f).read_text(encoding="utf-8") for f in m["files"])
    emails = set(re.findall(r"'([^'\s]+@[^'\s]+)'", sql))
    assert emails and all(e.endswith("@example.com") for e in emails)
    assert all(len(s) < seed.MAX_STMT + 100 for s in sql.split(";\n"))


def test_refuses_production_and_unknown_envs(monkeypatch):
    with pytest.raises(SystemExit):
        seed.staging_target("production")
    with pytest.raises(SystemExit):
        seed.staging_target("nope")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "not-the-pinned-account")
    with pytest.raises(SystemExit):
        seed.staging_target("staging-gj")
