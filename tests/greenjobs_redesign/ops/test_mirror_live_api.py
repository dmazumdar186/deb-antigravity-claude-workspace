"""The Vercel mirror built from the public board API, and the gate that keeps the last good copy.

description: Offline. release.urllib_get is replaced by a fake of the two board APIs and of the published record, so no
  request leaves the machine; the Vercel calls are fakes too. One test runs the real build_site.py.
inputs: none
outputs: pytest results; scratch under the repo's .tmp (build_site.py only builds there), removed afterwards
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path[:0] = [str(CODE), str(CODE / "ops")]
import mirror_deploy as M  # noqa: E402

RECORD_URL = "https://greenjobs-mirror.vercel.app/gj-mirror.json"


def job(ed: str, i: int, **kw) -> dict:
    return {
        "id": f"gj-{ed}-{i}", "title": f"Ecologist {i}", "employer": "Acme Wind", "location": "Dublin" if ed == "ie" else "London",
        "regions": [], "type": "Permanent", "sal_min": None, "sal_max": None, "cur": None, "period": None, "sal_text": "",
        "sectors": [], "posted": "2026-12-20", "closing": None, "summary": "A role in the green economy.",
        "text": "A role in the green economy, full time.", **kw,
    }  # fmt: skip


class Web:
    """The public web as the script sees it."""

    def __init__(self) -> None:
        self.jobs = {ed: [job(ed, i) for i in range(60)] for ed in ("ie", "uk")}
        self.patch: dict = {}
        self.record: tuple[int, bytes] = (404, b"")
        self.down = ""
        self.page = 200
        self.urls: list[str] = []

    def publish(self, ie: int, uk: int, content: str = "old") -> None:
        self.record = (200, json.dumps({"jobs": {"ie": ie, "uk": uk}, "content": content}).encode())

    def get(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        if self.down and self.down in url:
            raise M.release.StepError("network down")
        if url == RECORD_URL:
            return self.record
        ed = "ie" if url.startswith("https://www.greenjobs.ie/api/jobs?site=ie&view=board") else "uk"
        jobs, after = self.jobs[ed], url.partition("&after=")[2]
        at = [j["id"] for j in jobs].index(after) + 1 if after else 0
        page = jobs[at : at + self.page]
        body = {
            "site": ed, "today": datetime.now(timezone.utc).date().isoformat(), "total": len(jobs), "jobs": page,
            "next": page[-1]["id"] if at + self.page < len(jobs) else None, **(self.patch if ed == "uk" else {}),
        }  # fmt: skip
        return 200, json.dumps(body).encode()


@pytest.fixture
def web(monkeypatch):
    w = Web()
    monkeypatch.setattr(M.release, "urllib_get", w.get)
    monkeypatch.setattr(M.time, "sleep", lambda _s: None)
    monkeypatch.setenv("VERCEL_GREENJOBS_MIRROR_TOKEN", "test")
    return w


@pytest.fixture
def out():
    base = REPO / ".tmp" / "test_mirror_live_api"
    shutil.rmtree(base, ignore_errors=True)
    yield base / "site"
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def deploys(monkeypatch, web):
    """A build that writes one page per job, and a Vercel that serves what it was given."""
    sent: list[Path] = []

    def build(o: Path, data_dir: Path, _today: str) -> None:
        shutil.rmtree(o, ignore_errors=True)
        for ed in ("ie", "uk"):
            for j in json.loads((data_dir / f"{ed}.json").read_text(encoding="utf-8"))["jobs"]:
                p = o / ed / "jobs" / j["id"] / "index.html"
                p.parent.mkdir(parents=True)
                p.write_text(f"<html><head></head><body>{j['title']}</body></html>", encoding="utf-8")

    def deploy(_tok: str, _project: str, o: Path) -> dict:
        sent.append(o)
        web.record = (200, (o / M.RECORD).read_bytes())
        return {"id": "dpl_test", "readyState": "READY"}

    monkeypatch.setattr(M, "build", build)
    monkeypatch.setattr(M, "deploy", deploy)
    monkeypatch.setattr(M, "probe", lambda _url: {ed: {"status": 200, "banner": True} for ed in ("ie", "uk")})
    monkeypatch.setattr(M, "call", lambda *_a, **_k: (200, {"readyState": "READY"}))
    return sent


def test_builds_every_job_the_live_boards_list(web, out, capsys):
    web.jobs["uk"][0] = job("uk", 0, title="Wind Technician", location="Newbridge, Co. Kildare", regions=["Ireland & abroad"])
    web.jobs["ie"][0] = job("ie", 0, text="word " * 300)
    assert M.main(["--out", str(out)]) == 0
    assert "ie 60, uk 60" in capsys.readouterr().out
    for ed in ("ie", "uk"):
        for j in web.jobs[ed]:
            assert (out / ed / "jobs" / j["id"] / "index.html").is_file()
        assert "60 live roles" in (out / ed / "index.html").read_text(encoding="utf-8")
    assert "word\u2026" in (out / "ie/jobs/gj-ie-0/index.html").read_text(encoding="utf-8")
    assert json.loads((out / M.RECORD).read_text(encoding="utf-8"))["jobs"] == {"ie": 60, "uk": 60}
    assert len(web.urls) == 3


def test_reads_every_page_of_the_api(web, out, deploys):
    web.page = 25
    assert M.main(["--out", str(out)]) == 0
    assert len(list((out / "uk" / "jobs").iterdir())) == 60


@pytest.mark.parametrize(
    ("break_it", "says"),
    [
        (lambda w: w.jobs.update(uk=[]), "uk: the board API returned 0 jobs"),
        (lambda w: w.jobs.update(uk=w.jobs["uk"][:49]), "uk: 49 jobs, below the floor of 50"),
        (lambda w: w.publish(60, 121), "uk: 60 jobs, under half of the 121 in the published copy"),
        (lambda w: setattr(w, "down", "greenjobs.co.uk"), "network down after 3 tries"),
        (lambda w: w.patch.update(total=61), "uk: the board API returned 60 of 61 jobs"),
        (lambda w: w.patch.update(today="2026-09-22"), "dated '2026-09-22', not today"),
        (lambda w: w.patch.update(jobs="none"), "without a usable jobs list"),
        (lambda w: w.jobs["uk"].append(job("uk", 60, id="../../x")), "without a usable id or title"),
        (lambda w: setattr(w, "record", (200, b"<html>")), "cannot be compared"),
        (lambda w: setattr(w, "down", "vercel.app"), "network down after 3 tries"),
    ],
)
def test_refuses_and_keeps_the_published_copy(web, out, deploys, capsys, break_it, says):
    break_it(web)
    assert M.main(["--live", "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert "MIRROR NOT UPDATED, the published copy stays" in err and says in err
    assert deploys == []


def test_half_of_the_published_copy_is_still_accepted(web, out, deploys):
    web.publish(120, 120)
    assert M.main(["--live", "--out", str(out)]) == 0
    assert len(deploys) == 1


def test_same_jobs_again_publish_nothing(web, out, deploys, capsys):
    assert M.main(["--live", "--out", str(out)]) == 0
    assert M.main(["--live", "--out", str(out)]) == 0
    assert len(deploys) == 1 and "nothing to publish" in capsys.readouterr().out
    web.jobs["ie"].append(job("ie", 60))
    assert M.main(["--live", "--out", str(out)]) == 0
    assert len(deploys) == 2


def test_dry_run_never_deploys(web, out, deploys):
    assert M.main(["--out", str(out)]) == 0
    assert deploys == []


def test_a_job_without_a_page_is_refused(web, out, deploys, monkeypatch, capsys):
    build = M.build
    monkeypatch.setattr(M, "build", lambda o, d, t: (build(o, d, t), shutil.rmtree(o / "uk/jobs/gj-uk-7")))
    assert M.main(["--live", "--out", str(out)]) == 2
    assert "1 live jobs have no page in the build, e.g. uk/gj-uk-7" in capsys.readouterr().err and deploys == []


def test_deployment_that_still_serves_the_old_copy_fails(web, out, deploys, monkeypatch):
    web.publish(60, 60)
    monkeypatch.setattr(M, "deploy", lambda *_a: {"id": "dpl_test", "readyState": "READY"})
    assert M.main(["--live", "--out", str(out)]) == 1
