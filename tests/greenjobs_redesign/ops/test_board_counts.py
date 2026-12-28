"""ops/board_counts.py (H30): the guard must fire on an empty or stale board and stay quiet on a cache race."""
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[3]
P = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(P / "ops"))
import board_counts as bc  # noqa: E402

ECO, WIND = "Ecology, nature recovery & biodiversity", "Wind energy"
LIVE = {ECO: 3, WIND: 2, "Solar energy": 0, "Renewable energy & storage": 1}
PAGES = ("sectors", "guides", "salary-guide")


class Site:
    """A board that answers from LIVE; `broken` maps a path or sector name to the figure it shows instead."""

    def __init__(self, broken=None, stats=None):
        self.broken, self.calls = broken or {}, 0
        self.stats = stats or {"live_jobs": 6, "sectors": [{"name": k, "n": v} for k, v in LIVE.items()],
                               "landings": [{"slug": "wind-jobs", "n": 2}, {"slug": "solar-jobs", "n": 0}]}

    def __call__(self, url):
        self.calls += 1
        u = urlsplit(url)
        if u.path == "/api/stats":
            return 200, url, json.dumps(self.stats) if not isinstance(self.stats, str) else self.stats
        asked = parse_qs(u.query).get("sector", [""])[0]
        sector = bc.SHORT_NAMES.get(asked, asked)
        if u.path == "/ie/jobs/":
            return 200, url, self.board(self.broken.get(asked, LIVE.get(sector, 6)))
        if u.path == "/ie/wind-jobs/":
            return 200, url, self.board(self.broken.get("wind-jobs", 2))
        if u.path == "/ie/solar-jobs/":
            return 404, url, ""
        return 200, url, ""

    @staticmethod
    def board(n):
        return f'<p id="count">{n} roles</p>'


def failed(rows, kinds=("board", "link", "market page")):
    return sorted(name for name, ok, _, _ in rows if not ok and name.split(":")[0] in kinds)


@pytest.fixture(autouse=True)
def readers(monkeypatch):
    # page reading is proven against the real pages in platform/live_counts_h30.test.mjs
    monkeypatch.setattr(bc, "listed", lambda page: int(page.split(">")[1].split()[0]) if "roles" in page else None)


def test_equal_counts_pass_and_an_empty_market_page_may_be_down():
    assert failed(bc.measure("ie", "https://x", Site(), ())) == []


@pytest.mark.parametrize("broken,name", [
    ({ECO: 0}, f"board: {ECO}"), ({"conservation": 0}, "link: conservation"),
    ({"": 5}, "board: all jobs"), ({"wind-jobs": 1}, "market page: wind-jobs")])
def test_each_wrong_count_is_named(broken, name):
    assert name in failed(bc.measure("ie", "https://x", Site(broken), ()))


def test_a_cache_race_clears_after_one_wait_and_a_real_fault_does_not(monkeypatch):
    waits = []
    seen = iter([[("a", False, "", "")], [("a", True, "", "")]])
    monkeypatch.setattr(bc, "measure", lambda *a: next(seen))
    assert bc.check("ie", settle=330, sleep=waits.append) == [("a", True, "", "")]
    assert waits == [330]
    monkeypatch.setattr(bc, "measure", lambda *a: [("a", False, "", "")])
    assert not bc.check("ie", settle=330, sleep=waits.append)[0][1]
    assert waits == [330, 330]


@pytest.mark.parametrize("body", ["", "<html>", "[]", '{"live_jobs": 1}'])
def test_unreadable_stats_never_pass(monkeypatch, body, capsys):
    monkeypatch.setattr(bc, "http_get", Site(stats=body or "{}"))
    monkeypatch.setattr(bc.check, "__defaults__", (None, Site(stats=body or "{}"), 0, None, ()))
    assert bc.main(["--site", "ie", "--settle", "0"]) == 2
    assert "BLOCKED ie" in capsys.readouterr().out


def test_no_live_jobs_at_all_is_a_fault():
    rows = bc.measure("ie", "https://x", Site(stats={"live_jobs": 0, "sectors": [], "landings": []}), ())
    assert rows[0][:2] == ("the site has live jobs", False)


def test_short_names_point_at_real_sectors():
    text = (P / "platform_worker/src/site_assets.gen.js").read_text(encoding="utf-8")
    for name in bc.SHORT_NAMES.values():
        assert name in text, name


def test_the_nightly_live_case_runs_the_guard():
    src = (P / "matrix_run.py").read_text(encoding="utf-8")
    body = src.split("def c_J6_SMOKE_001(")[1].split("\n    def ")[0]
    assert "board_counts.check(" in body
