"""cv_site_backfill: idempotent, untagged rows listed, dual accounts tagged per file. Fixture sqlite, no network."""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[2]
        / "execution/gtm_client_workflows/greenjobs_redesign"
    ),
)
import cv_site_backfill as B  # noqa: E402


class Store:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            "CREATE TABLE account_cvs (account_id, version, store_key, origin, status);"
            "CREATE TABLE account_sources (account_id, site, kind);"
            "CREATE TABLE account_cv_sites (account_id TEXT, version INTEGER, site TEXT, PRIMARY KEY (account_id, version));"
        )

    def rows(self, sql):
        return [dict(r) for r in self.db.execute(sql).fetchall()]

    def run(self, sql):
        self.db.executescript(sql)


def key(a, n):
    return f"accounts/{a}/cv/import-{n:016x}.pdf"


def fixture():
    s = Store()
    s.db.executescript(
        "INSERT INTO account_sources VALUES ('ie1','ie','candidate'),('uk1','uk','candidate'),"
        "('dual','ie','candidate'),('dual','uk','candidate');"
    )
    for a, v, n in [
        ("ie1", 1, 1),
        ("uk1", 1, 2),
        ("orphan", 1, 3),
        ("dual", 1, 4),
        ("dual", 2, 5),
        ("dual", 3, 6),
        ("dual", 4, 7),
    ]:
        s.db.execute(
            "INSERT INTO account_cvs VALUES (?,?,?,'import','current')",
            (a, v, key(a, n)),
        )
    return s


def SHAS():  # file 7 is absent from the archive
    return {f"{4:016x}": {"ie"}, f"{5:016x}": {"uk"}, f"{6:016x}": {"ie", "uk"}}


def test_dual_account_each_cv_tagged_by_its_own_files_site():
    p = B.plan(fixture(), SHAS)
    w = {(a, v): s for a, v, s in p["write"]}
    assert w[("dual", 1)] == "ie" and w[("dual", 2)] == "uk"
    assert w[("ie1", 1)] == "ie" and w[("uk1", 1)] == "uk"
    assert p["counts"]["both"] == 1 and ("dual", 3) not in w


def test_row_with_no_source_stays_untagged_and_is_listed():
    p = B.plan(fixture(), SHAS)
    assert ("orphan", 1) not in {(a, v) for a, v, _ in p["write"]}
    assert ("orphan", 1, "no_candidate_source_for_account") in p["untagged"]
    assert ("dual", 4, "dual_account_file_not_in_archive") in p["untagged"]
    assert p["counts"]["no_source"] == 2


def test_rerun_is_a_noop():
    s = fixture()
    p1 = B.plan(s, SHAS)
    assert B.apply(s, p1) == 4
    first = s.rows("SELECT * FROM account_cv_sites ORDER BY 1,2")
    p2 = B.plan(s, SHAS)
    assert p2["write"] == [] and p2["counts"]["already_tagged"] == 4
    B.apply(s, p1)  # even replaying the old plan writes nothing new
    assert s.rows("SELECT * FROM account_cv_sites ORDER BY 1,2") == first


def test_never_overwrites_an_existing_tag():
    s = fixture()
    s.db.execute("INSERT INTO account_cv_sites VALUES ('ie1', 1, 'uk')")
    B.apply(s, B.plan(s, SHAS))
    assert s.rows("SELECT site FROM account_cv_sites WHERE account_id='ie1'") == [
        {"site": "uk"}
    ]


def test_production_apply_needs_confirm_flag():
    assert B.main(["--env", "production", "--apply"]) == 2
