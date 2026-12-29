"""ops/board_counts.py (H30): the guard must fire on an empty or stale board and stay quiet on a cache race."""
import email.message
import io
import json
import os
import subprocess
import sys
import urllib.response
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


def _workflow(path=WORKFLOW):
    return pytest.importorskip("yaml").safe_load(path.read_text(encoding="utf-8"))


def _steps():
    return {s["name"]: s for s in _workflow()["jobs"]["board-counts"]["steps"]}


def _good_rows(monkeypatch):
    """Only the sector boards, links and market pages: the static pages are proven in the node tests."""
    real = bc.measure
    monkeypatch.setattr(bc, "measure", lambda *a: [r for r in real(*a) if r[0].split(":")[0] in
                                                  ("the site has live jobs", "board", "link", "market page")])


@pytest.mark.parametrize("broken,code,said", [
    ({}, 0, "PASS ie: "),
    ({ECO: 0}, 1, f"FAIL ie | board: {ECO} | "),  # an empty board
    ({"wind-jobs": 1}, 1, "FAIL ie | market page: wind-jobs | "),  # a wrong count
])
def test_the_command_fails_on_an_empty_board_and_on_a_wrong_count(monkeypatch, capsys, broken, code, said):
    _good_rows(monkeypatch)
    monkeypatch.setattr(bc.check, "__defaults__", (None, Site(broken), 0, None, ()))
    assert bc.main(["--site", "ie", "--settle", "0"]) == code
    assert said in capsys.readouterr().out


def test_the_command_fails_when_the_site_cannot_be_reached(monkeypatch, capsys):
    def urlopen(*a, **kw):
        raise OSError("no route to host")
    monkeypatch.setattr(bc.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(bc.time, "sleep", lambda s: None)
    assert bc.main(["--site", "both", "--settle", "0"]) == 2
    out = capsys.readouterr().out
    assert "BLOCKED ie" in out and "BLOCKED uk" in out and "PASS" not in out


def test_the_hourly_workflow_is_bounded_read_only_and_uses_the_monitor_channel():
    wf = _workflow()
    job, steps = wf["jobs"]["board-counts"], _steps()
    assert wf.get("on", wf.get(True))["schedule"] == [{"cron": "23 * * * *"}]
    assert wf["permissions"] == {"contents": "read"} and "permissions" not in job
    # the step stops before the job does, so a check that hangs still leaves time for the alert
    assert steps["Compare every board with the live jobs"]["timeout-minutes"] < job["timeout-minutes"] <= 60
    monitor = _workflow(ROOT / ".github/workflows/greenjobs_monitor.yml")
    told = {k: v for j in monitor["jobs"].values() for k, v in j.get("env", {}).items() if k.startswith("TELEGRAM_")}
    alert = steps["Send the alert"]
    assert told and {k: v for k, v in alert["env"].items() if k.startswith("TELEGRAM_")} == told
    assert "ops/telegram_alert.py\" --send" in alert["run"]
    assert "ops/telegram_alert.py" in (ROOT / ".github/workflows/greenjobs_monitor.yml").read_text(encoding="utf-8")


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
                       cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=30)
    assert r.returncode == code, r.stderr
    assert (tmp_path / "out").read_text().strip() == said.strip()


def test_the_hourly_workflow_alerts_on_anything_but_a_pass():
    assert _steps()["Send the alert"]["if"] == "always() && steps.counts.outcome != 'success'"


# ---------------------------------------------------------------- --access-from-env (D-3): staging boards only
STG = "https://greenjobs-gj-stg-ie.pages.dev"
CID, SECRET = "id-not-real.access", "secret-not-real"  # placeholders


@pytest.fixture
def wire(monkeypatch):
    """Every request that would leave the machine, as (url, headers); `answers` maps a url to (status, headers, body)."""
    sent, answers = [], {}

    class Wire(bc.urllib.request.HTTPSHandler):
        def https_open(self, req):
            sent.append((req.full_url, {k.lower(): v for k, v in req.header_items()}))
            code, headers, body = answers.get(req.full_url, (200, {}, "ok"))
            msg = email.message.Message()
            for k, v in headers.items():
                msg[k] = v
            r = urllib.response.addinfourl(io.BytesIO(body.encode()), msg, req.full_url, code)
            r.msg = "x"
            return r

        def http_open(self, req):
            return self.https_open(req)

    class PlainWire(bc.urllib.request.HTTPHandler):
        http_open = Wire.https_open

    real = bc.urllib.request.build_opener
    monkeypatch.setattr(bc.urllib.request, "build_opener", lambda *h: real(Wire, PlainWire, *h))
    monkeypatch.setattr(bc.urllib.request, "urlopen", lambda req, timeout=None: real(Wire, PlainWire).open(req))
    monkeypatch.setattr(bc.time, "sleep", lambda s: None)
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", CID)
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", SECRET)
    return sent, answers


def signed(headers):
    return headers.get("cf-access-client-id") == CID and headers.get("cf-access-client-secret") == SECRET


def test_the_token_goes_to_the_staging_board_it_was_asked_for(wire, capsys):
    sent, answers = wire
    answers[f"{STG}/api/stats?site=ie"] = (200, {}, json.dumps(Site().stats))
    bc.main(["--site", "ie", "--settle", "0", "--base", STG, "--access-from-env"])
    assert len(sent) > 5 and all(u.startswith(STG + "/") and signed(h) for u, h in sent)
    out = "".join(capsys.readouterr())
    assert CID not in out and SECRET not in out


def test_without_the_option_no_request_carries_the_token(wire):
    sent, _ = wire
    assert bc.main(["--site", "ie", "--settle", "0", "--base", STG]) == 2
    assert bc.main(["--site", "both", "--settle", "0"]) == 2
    assert len(sent) == 3 and not any("access" in k for _, h in sent for k in h)


@pytest.mark.parametrize("where,carries", [
    ("https://www.greenjobs.ie/x", False), ("https://login.example.com/x", False),
    ("http://greenjobs-gj-stg-ie.pages.dev/x", False), ("https://greenjobs-stg-ie.pages.dev/x", False),
    (f"{STG}:8443/x", False), (f"{STG}/x", True)])
def test_a_redirect_carries_the_token_only_to_the_same_staging_site(wire, where, carries):
    sent, answers = wire
    answers[f"{STG}/"] = (302, {"Location": where}, "")
    assert bc.access_get(bc.staging_hosts(STG), {"CF-Access-Client-Id": CID, "CF-Access-Client-Secret": SECRET})(f"{STG}/")[1] == where
    assert [u for u, _ in sent] == [f"{STG}/", where] and signed(sent[0][1])
    assert signed(sent[1][1]) is carries and any("access" in k for k in sent[1][1]) is carries


@pytest.mark.parametrize("base", [
    None, "https://www.greenjobs.ie", "https://greenjobs.ie", "https://greenjobs.co.uk", "https://windjobsuk.com",
    "http://greenjobs-gj-stg-ie.pages.dev", "https://greenjobs-gj-stg-ie.pages.dev.evil.example",
    "https://greenjobs-gj-stg-ie.pages.dev@evil.example", f"{STG}:8443", f"{STG}:x"])
def test_the_option_is_refused_for_any_address_that_is_not_a_staging_host(wire, capsys, base):
    with pytest.raises(SystemExit) as e:
        bc.main(["--site", "ie", "--settle", "0", "--access-from-env", *(["--base", base] if base else [])])
    out = "".join(capsys.readouterr())
    assert e.value.code == 2 and wire[0] == [] and "needs --base" in out and SECRET not in out


@pytest.mark.parametrize("unset", list(bc.ACCESS) if hasattr(bc, "ACCESS") else ["-"])
def test_a_missing_token_is_named_and_nothing_is_read(wire, monkeypatch, capsys, unset):
    monkeypatch.setenv(unset, " ")
    with pytest.raises(SystemExit) as e:
        bc.main(["--site", "ie", "--settle", "0", "--base", STG, "--access-from-env"])
    out = "".join(capsys.readouterr())
    assert e.value.code == 2 and wire[0] == [] and unset in out and CID not in out and SECRET not in out


def test_no_public_host_is_ever_a_staging_host():
    envs = json.loads((P / "deploy/environments.json").read_text(encoding="utf-8"))["envs"]
    for env in envs.values():
        for base in env["board_urls"].values():
            assert (urlsplit(base).hostname in bc.staging_hosts(base)) is (env["kind"] == "staging"), base
    assert not any(bc.staging_hosts(b) for b in (*bc.HOSTS.values(), *(f"https://{d}" for d in bc.DOMAINS)))


def test_the_headers_are_the_ones_smoke_sends():
    src = (P / "deploy/smoke.py").read_text(encoding="utf-8")
    for var, header in bc.ACCESS.items():
        assert f'"{var}"' in src and f'"{header}": ' in src
