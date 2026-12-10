"""account_cv_site_tag: site tagging is evidence-only, idempotent, and reports a reason for every row left NULL."""

import sqlite3
import sys
from pathlib import Path

GJ = (
    Path(__file__).resolve().parents[2]
    / "execution"
    / "gtm_client_workflows"
    / "greenjobs_redesign"
)
sys.path.insert(0, str(GJ))
import account_cv_site_tag as T  # noqa: E402

K = lambda sha, aid="a1": f"accounts/{aid}/cv/import-{sha}.pdf"  # noqa: E731
A = "aaaaaaaaaaaaaaaa"
B = "bbbbbbbbbbbbbbbb"
C = "cccccccccccccccc"


def test_decide_prefers_archive_then_single_source_and_never_guesses():
    arch = {A: {"ie"}, B: {"uk"}, C: {"ie", "uk"}}
    assert T.decide(K(A), {"ie", "uk"}, arch) == ("ie", "archive")
    assert T.decide(K(B), {"ie", "uk"}, arch) == ("uk", "archive")
    assert T.decide(K("d" * 16), {"uk"}, arch) == ("uk", "single_source")
    assert T.decide(K(C), {"ie", "uk"}, arch) == (None, "both_boards_in_archive")
    assert T.decide(K("d" * 16), {"ie", "uk"}, arch) == (
        None,
        "not_in_archive_dual_source",
    )
    assert T.decide(K("d" * 16), set(), arch) == (None, "no_source")
    assert (
        T.decide("accounts/a1/cv/v1-xyz.pdf", {"ie", "uk"}, arch)[0] is None
    )  # upload key: not an import


def test_plan_counts_and_sql_is_idempotent():
    rows = [
        {"account_id": "a1", "store_key": K(A)},
        {"account_id": "a1", "store_key": K(B)},
        {"account_id": "a2", "store_key": K(C, "a2")},
    ]
    ups, n = T.plan(
        rows,
        {"a1": {"ie", "uk"}, "a2": {"ie", "uk"}},
        {A: {"ie"}, B: {"uk"}, C: {"ie", "uk"}},
    )
    assert n == {"tag_ie": 1, "tag_uk": 1, "null_both_boards_in_archive": 1}
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE account_cvs (store_key TEXT, origin TEXT, site TEXT)")
    for r in rows:
        db.execute(
            "INSERT INTO account_cvs VALUES (?, 'import', NULL)", (r["store_key"],)
        )
    for _ in range(2):  # second pass changes nothing
        for site, key in ups:
            db.execute(T.sql_for(site, key))
    got = dict(db.execute("SELECT store_key, site FROM account_cvs").fetchall())
    assert got == {K(A): "ie", K(B): "uk", K(C, "a2"): None}
    db.execute(T.sql_for("uk", K(A)))  # an already-tagged row is never retagged
    assert (
        db.execute(
            "SELECT site FROM account_cvs WHERE store_key = ?", (K(A),)
        ).fetchone()[0]
        == "ie"
    )
