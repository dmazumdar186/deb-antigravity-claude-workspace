"""The exact-list delete of A13, run on an in-memory SQLite database (no network)."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[3] / "execution/gtm_client_workflows/greenjobs_redesign/ops"
sys.path.insert(0, str(OPS))
import test_data_cleanup as T  # noqa: E402
import test_data_leftovers as L  # noqa: E402

OTHER = "uk:gj:00000000-0000-0000-0000-000000000000"


class Fake:
    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("CREATE TABLE jobs(id); CREATE TABLE job_counters(job_id, views);"
                              "CREATE TABLE account_saved_jobs(account_id, job_id);"
                              "CREATE TABLE employer_disable_jobs(employer_id, job_id);")
        for j in (*L.ROWS["job_counters"], OTHER):
            self.db.execute("INSERT INTO job_counters VALUES (?, 1)", [j])
        for j in L.ROWS["account_saved_jobs"]:
            self.db.execute("INSERT INTO account_saved_jobs VALUES (?, ?)", [T.ACCOUNT, j])
            self.db.execute("INSERT INTO account_saved_jobs VALUES ('acct:someone', ?)", [j])
        for c, j in zip(T.COMPANIES, L.ROWS["employer_disable_jobs"]):
            self.db.execute("INSERT INTO employer_disable_jobs VALUES (?, ?)", [c, j])
        self.writes = 0

    def select(self, sql: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql)]

    def write(self, statements: list[str]) -> list[int]:
        self.writes += 1
        return [self.db.execute(s).rowcount for s in statements]


def counts(f: Fake) -> tuple[int, ...]:
    return tuple(f.db.execute("SELECT (SELECT count(*) FROM job_counters), (SELECT count(*) FROM account_saved_jobs), "
                              "(SELECT count(*) FROM employer_disable_jobs)").fetchone())


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    f = Fake()
    assert L.main([], f, lambda: [], tmp_path) == 0
    assert f.writes == 0 and list(tmp_path.glob("undo_*.json"))


def test_deletes_only_the_list_and_a_rerun_is_a_no_op(tmp_path: Path) -> None:
    f = Fake()
    assert L.main(["--execute"], f, lambda: [], tmp_path) == 0
    assert counts(f) == (1, 3, 0)
    assert L.main(["--execute"], f, lambda: [], tmp_path) == 0
    assert f.writes == 1


@pytest.mark.parametrize("case", ["busy", "job exists"])
def test_refuses(tmp_path: Path, case: str) -> None:
    f = Fake()
    if case == "job exists":
        f.db.execute("INSERT INTO jobs VALUES (?)", [L.ROWS["job_counters"][0]])
    assert L.main(["--execute"], f, lambda: ["backup"] if case == "busy" else [], tmp_path) == 1
    assert f.writes == 0
