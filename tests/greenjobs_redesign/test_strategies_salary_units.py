"""B5.3 (3 Dec): Strategies salaries in minor units / 0 placeholders -> major units / NULL (importer + D1 repair SQL)."""
import sqlite3
import sys
from pathlib import Path

GJ = Path(__file__).resolve().parents[2] / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(GJ))
import strategies_import as si  # noqa: E402
import build_site as bs  # noqa: E402

CASES = [
    ((5000000, 7500000), (50000, 75000)),  # live ie:strat:11519522, advert "EUR 50,000-75,000"
    ((8751000, None), (87510, None)),      # Department of Housing, advert EUR 87,510
    ((0, 0), (None, None)),                # "Competitive Salary Offered"
    ((40000, 45000), (40000, 45000)),      # already major units: unchanged
    ((450, 500), (450, 500)),              # day rates: unchanged
    ((None, None), (None, None)),
    ((500001, None), (500001, None)),      # not a whole multiple of 100: left for annual_mid to reject
    ((90000000, None), (90000000, None)),  # /100 still above the ceiling: left alone
]


def test_importer_salary_units():
    for raw, want in CASES:
        assert si.strategies_salary(*raw) == want, raw
    lo, hi = si.strategies_salary(5000000, 7500000)
    assert bs.annual_mid({"sal_min": lo, "sal_max": hi, "cur": "EUR"}, "EUR") == (50000, 75000, 62500)


def test_d1_repair_sql_matches_importer_and_is_idempotent():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, sal_min INTEGER, sal_max INTEGER)")
    rows = [(f"ie:strat:{i}", *raw) for i, (raw, _) in enumerate(CASES)] + [("ie:gj:x", 0, 0)]
    db.executemany("INSERT INTO jobs VALUES (?,?,?)", rows)
    sql = (GJ / "ops" / "d1_salary_minor_units_fix_2026-12-03.sql").read_text(encoding="utf-8")
    for _ in range(2):  # second run is a no-op
        db.executescript(sql)
        got = {r[0]: (r[1], r[2]) for r in db.execute("SELECT * FROM jobs")}
        for i, (_, want) in enumerate(CASES):
            assert got[f"ie:strat:{i}"] == want, i
        assert got["ie:gj:x"] == (0, 0)  # only Strategies rows are touched
