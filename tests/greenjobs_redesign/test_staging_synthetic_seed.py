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


COUNT_SQL = {
    "employers": "SELECT count(1) FROM employers",
    "jobs": "SELECT count(1) FROM jobs",
    "job_facets": "SELECT count(1) FROM job_facets",
    "job_flags": "SELECT count(1) FROM job_flags",
    "applications": "SELECT count(1) FROM applications",
    "accounts": "SELECT count(1) FROM accounts",
    "account_sources": "SELECT count(1) FROM account_sources",
}


def test_builds_schema_valid_synthetic_rows_and_reruns_converge(tmp_path):
    m = seed.build(tmp_path, 0.005)
    db = schema_db()
    for _ in range(2):  # second load = no-op (ON CONFLICT DO NOTHING)
        for f in m["files"]:
            db.executescript((tmp_path / f).read_text(encoding="utf-8"))
    assert set(m["counts"]) == set(COUNT_SQL)
    for table, n in m["counts"].items():
        assert db.execute(COUNT_SQL[table]).fetchone()[0] == n, table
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


def test_dry_run_prints_a_command_that_names_the_environment_and_its_config(tmp_path, monkeypatch, capsys):
    """RCA D-7: two databases are named greenjobs-staging; a bare-name command writes to the old one."""
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.setattr(seed, "staging_target", lambda env: seed.json.loads(seed.CFG.read_text(encoding="utf-8"))["envs"][env])
    assert seed.main(["--out", str(tmp_path), "--scale", "0.005"]) == 0
    lines = [x for x in capsys.readouterr().out.splitlines() if x.startswith("would run:")]
    assert lines and all("--env staging-gj" in x and f"--config {seed.WORKER_DIR}/wrangler.toml" in x for x in lines)


def test_matrix_signin_prints_a_command_that_names_the_environment_and_its_config(tmp_path):
    import subprocess

    r = subprocess.run([sys.executable, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/matrix_signin.py"),
                        "--emit-seed-sql", str(tmp_path / "seed")], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    assert r.returncode == 0, r.stderr[-300:]
    assert "--env staging-gj" in r.stdout and f"--config {seed.WORKER_DIR}/wrangler.toml" in r.stdout
    assert "staging only" in r.stdout
