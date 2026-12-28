"""ops/board_counts.py (H30): the guard must fire on an empty or stale board and stay quiet on a cache race."""
import json
import os
import subprocess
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


def test_unreadable_counts_are_read_again_once(monkeypatch):
    waits, answers = [], [RuntimeError("503"), [("a", True, "", "")]]

    def measure(*a):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(bc, "measure", measure)
    assert bc.check("ie", settle=330, sleep=waits.append) == [("a", True, "", "")]
    assert waits == [330]
    answers += [RuntimeError("503"), RuntimeError("503")]
    with pytest.raises(RuntimeError):
        bc.check("ie", settle=330, sleep=waits.append)


@pytest.mark.parametrize("codes,want,tries", [
    ([503, 200], 200, 2), ([429, 0, 200], 200, 3), ([503, 503, 503, 200], 503, 3), ([404, 200], 404, 1), ([0, 0, 0], 0, 3)])
def test_a_busy_or_silent_answer_is_asked_again_and_a_real_one_is_not(monkeypatch, codes, want, tries):
    left = list(codes)

    class Answer:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return b"ok"
        def geturl(self): return "https://x/"
        status, headers = 200, {}

    def urlopen(req, *a, **kw):
        code = left.pop(0)
        if code == 200:
            return Answer()
        raise bc.urllib.error.HTTPError("https://x/", code, "", {}, None) if code else OSError("no answer")
    monkeypatch.setattr(bc.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(bc.time, "sleep", lambda s: None)
    assert bc.http_get("https://x/")[0] == want
    assert len(codes) - len(left) == tries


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


WORKFLOW = ROOT / ".github/workflows/greenjobs_board_counts.yml"


def _steps():
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return {s["name"]: s for s in wf["jobs"]["board-counts"]["steps"]}


@pytest.mark.parametrize("output, code, said", [
    ("FAIL uk | board: Wind energy | 0 shown, 6 live | https://x/uk\nFAIL uk: 58 of 59 counts equal the live jobs", 1,
     "wrong=1\nfirst=FAIL uk | board: Wind energy | 0 shown, 6 live | https://x/uk"),
    ("BLOCKED uk: /api/stats answered HTTP 503", 2, "wrong=0\nfirst=BLOCKED uk: /api/stats answered HTTP 503"),
    ("PASS ie: 51 of 51 counts equal the live jobs", 0, "wrong=0\nfirst="),
])
def test_the_hourly_workflow_passes_the_result_on(tmp_path, output, code, said):
    """The real shell step, with the guard replaced by one that prints a known result."""
    (tmp_path / "ops").mkdir()
    (tmp_path / "ops/board_counts.py").write_text(f"print({output!r})\nraise SystemExit({code})\n")
    (tmp_path / "python").write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n')
    (tmp_path / "python").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "G": str(tmp_path), "DRILL": "",
           "GITHUB_OUTPUT": str(tmp_path / "out")}
    r = subprocess.run(["bash", "-e", "-c", _steps()["Compare every board with the live jobs"]["run"]],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == code, r.stderr
    assert (tmp_path / "out").read_text().strip() == said.strip()


def test_the_hourly_workflow_alerts_on_anything_but_a_pass():
    assert _steps()["Send the alert"]["if"] == "always() && steps.counts.outcome != 'success'"
