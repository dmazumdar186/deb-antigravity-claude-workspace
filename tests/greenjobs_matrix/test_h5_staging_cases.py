"""h5_staging_cases.py against a small fake of the staff API: no network, no session, no browser."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GJ = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(GJ))
import h5_staging_cases as h5  # noqa: E402

WF = ROOT / ".github" / "workflows" / "greenjobs_h5_staging.yml"
SHA = "a" * 40
STEPS = ("s_create", "s_access", "s_edit", "s_job_refused", "s_job", "s_logo", "s_lifecycle", "s_forms")


class Board:
    """The parts of the staff API the runner's own flow and clean-up need. Keeps every request it gets."""

    def __init__(self):
        self.calls, self.companies, self.jobs, self.fail = [], {}, {}, []

    def __call__(self, method, url, headers, body):
        u = urlsplit(url)
        site = "ie" if "-ie." in u.netloc else "uk"
        self.calls.append((method, url))
        path, q = unquote(u.path), {k: v[0] for k, v in parse_qs(u.query).items()}
        for i, (part, answer) in enumerate(self.fail):
            if part in path:
                del self.fail[i]
                if isinstance(answer, BaseException):
                    raise answer
                return answer
        data = json.loads(body) if body else {}
        if path == "/api/health":
            return self.ok({"ok": True, "service": "greenjobs-platform", "version": {"release": SHA[:12]}, "d1": {"migrated": True}})
        if path == "/api/admin/list-measures":
            return self.ok({"measures": []})
        if path == h5.CREATE:
            cid = f"{site}:gj:{len(self.companies)}"
            self.companies[cid] = {"id": cid, "name": data["company_name"], "disabled": False}
            return self.ok({"status": "created", "employer_id": cid, "mail": "dry_run", "staff_mail": {"sent": 0}}, 201)
        if path == "/api/admin/companies":
            rows = [c for c in self.companies.values() if c["id"].startswith(site) and q["q"].lower() in c["name"].lower()]
            off = int(q["offset"])  # pages of 2, so the clean-up has to follow next_offset
            return self.ok({"companies": rows[off:off + 2], "next_offset": off + 2 if off + 2 < len(rows) else None, "total": len(rows)})
        if path.endswith("/disable"):
            self.companies[path.split("/")[-2]]["disabled"] = True
            return self.ok({"status": "disabled"})
        if path == h5.JOBS and method == "POST":
            jid = f"{site}:gj:job{len(self.jobs)}"
            self.jobs[jid] = {"id": jid, "employer": data["employer"], "title": data["title"], "live": True}
            return self.ok({"id": jid, "ids": [jid], "urls": [f"/{site}/jobs/x/"]}, 201)
        if path == h5.JOBS:
            hit = [j for j in self.jobs.values() if j["live"] and j["id"].startswith(site)
                   and q.get("employer", "").lower() in j["employer"].lower() and q.get("q", "").lower() in j["title"].lower()]
            return self.ok({"jobs": hit, "total": len(hit)})
        if path.endswith("/close"):
            self.jobs[path.split("/")[-2]]["live"] = False
            return self.ok({"status": "closed"})
        raise AssertionError(f"the fake does not know {method} {path}")

    @staticmethod
    def ok(body, status=200):
        return h5.ms.Resp(status, {"content-type": "application/json"}, json.dumps(body))

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]


class Session:
    path = None

    def __init__(self, error=None):
        self.error = error

    def cookie(self):
        return "CF_Authorization=header.body.signature"

    def claims_error(self, site=None):
        return None


@pytest.fixture
def board(monkeypatch):
    monkeypatch.setattr(h5.ms, "load_session_inputs", lambda *a: {"staff": Session(), "nonstaff": Session()})
    return Board()


def steps(monkeypatch, first=None, skip=()):
    """Replace the real steps: the first one runs `first`, then every declared case except `skip` gets its expected answer."""
    def answer(self):
        if first:
            first(self)
        for case, site in h5.ROWS:
            if case not in ("cleanup", "create.mail") and case not in skip:
                self.put(case, site, h5.CASES[case][2])

    for name in STEPS:
        monkeypatch.setattr(h5.Runner, name, lambda self: None)
    monkeypatch.setattr(h5.Runner, STEPS[0], answer)


def go(board, tmp_path, *args):
    rc = h5.main(["--execute", "--out", str(tmp_path), *args], transport=board, forms=lambda spec: {}, gap=0, wait=0)
    return rc, json.loads((tmp_path / "h5_results.json").read_text(encoding="utf-8"))


def one_of_each(self):
    for site in h5.BOTH:
        for n in range(3):
            self.make(site, f"c{n}")
        self.post(site, self.name("c0"))


# ------------------------------------------------------------------ hosts
@pytest.mark.parametrize("url", [
    "https://greenjobs.ie/api/health", "https://www.greenjobs.co.uk/api/admin/jobs", "https://greenjobs-platform.greenjobs.workers.dev/",
    "http://greenjobs-gj-stg-ie.pages.dev/", "https://greenjobs-gj-stg-ie.pages.dev.evil.example/",
    "https://greenjobs-gj-stg-ie.pages.dev@greenjobs.ie/", "https://greenjobs-gj-stg-ie.pages.dev:8443/", "//greenjobs.ie/", "",
])
def test_any_other_host_is_refused(url):
    with pytest.raises(h5.StagingOnly):
        h5.check_url(url)


def test_a_production_board_gets_no_request(board, monkeypatch, tmp_path):
    monkeypatch.setitem(h5.STAGING_BOARDS, "ie", "https://greenjobs.ie")
    monkeypatch.setattr(h5, "check_url", lambda url, real=h5.check_url: (_ for _ in ()).throw(h5.StagingOnly("x")) if "greenjobs.ie" in url else real(url))
    rc, _ = go(board, tmp_path)
    assert rc == 1 and board.calls == []


def test_hosts_are_the_staging_boards_of_environments_json():
    envs = json.loads((GJ / "deploy" / "environments.json").read_text(encoding="utf-8"))["envs"]
    assert h5.STAGING_BOARDS == {k: v.rstrip("/") for k, v in envs["staging-gj"]["board_urls"].items()}
    assert set(re.findall(r"https://[a-z0-9.-]+", (GJ / "h5_staging_forms.mjs").read_text(encoding="utf-8"))) == set(h5.STAGING_BOARDS.values())


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_browser_helper_refuses_another_host():
    p = subprocess.run(["node", str(h5.FORMS_JS)], input=json.dumps({"task": "job", "board": "https://greenjobs.ie"}),
                       capture_output=True, text=True, timeout=30)
    assert p.returncode == 2 and "refused" in json.loads(p.stdout)["error"]


# ------------------------------------------------------------------ dry run and exit codes
def test_dry_run_sends_nothing(board, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(h5.ms, "load_session_inputs", lambda *a: pytest.fail("a dry run must not read a session"))
    assert h5.main(["--out", str(tmp_path)], transport=board, forms=lambda s: pytest.fail("browser")) == 0
    assert board.calls == [] and not list(tmp_path.iterdir())
    out = capsys.readouterr().out
    assert f"{len(h5.ROWS)} cases" in out and all(f"defect{n}." in out for n in range(1, 10))


def test_all_passed_is_zero(board, monkeypatch, tmp_path):
    steps(monkeypatch, one_of_each)
    rc, res = go(board, tmp_path, "--release", SHA)
    assert (rc, res["counts"]) == (0, {"PASS": len(h5.ROWS), "FAIL": 0, "NOT RUN": 0}), res["notes"]


def test_a_wrong_answer_is_nonzero(board, monkeypatch, tmp_path):
    def first(self):
        one_of_each(self)
        self.put("edit.unknown", "ie", "200 saved changed=[]")

    steps(monkeypatch, first, skip=("edit.unknown",))
    rc, res = go(board, tmp_path)
    assert rc == 1 and res["counts"]["FAIL"] == 1 and res["counts"]["NOT RUN"] == 0


def test_a_case_that_did_not_run_is_nonzero(board, monkeypatch, tmp_path):
    steps(monkeypatch, one_of_each, skip=("logo.unknown",))
    rc, res = go(board, tmp_path)
    assert rc == 1 and res["counts"]["FAIL"] == 0
    assert [r["case"] for r in res["rows"] if r["result"] == "NOT RUN"] == ["logo.unknown"]


def test_an_undeclared_or_repeated_case_is_an_error():
    r = h5.Runner({}, {}, ("t", "h5.example"), Board())
    r.put("edit.unknown", "ie", "x")
    for case, site in (("edit.unknown", "ie"), ("edit.unknown", "uk"), ("nope", "ie")):
        with pytest.raises(RuntimeError):
            r.put(case, site, "x")


# ------------------------------------------------------------------ clean-up
@pytest.mark.parametrize("error", [ValueError("boom"), SystemExit(143), KeyboardInterrupt()])
def test_clean_up_runs_after_an_exception(board, monkeypatch, tmp_path, error):
    def first(self):
        one_of_each(self)
        self.send("ie", "POST", h5.CREATE, self.company("ie", "x", company_name="unexpected name"))
        self.post("uk", "Company of another name")
        raise error

    steps(monkeypatch, first)
    if isinstance(error, Exception):
        assert go(board, tmp_path)[0] == 1
    else:
        with pytest.raises(type(error)):
            go(board, tmp_path)
    assert len(board.companies) == 7 and all(c["disabled"] for c in board.companies.values())
    assert len(board.jobs) == 3 and not any(j["live"] for j in board.jobs.values())
    res = json.loads((tmp_path / "h5_results.json").read_text(encoding="utf-8"))
    assert [r["result"] for r in res["rows"] if r["case"] == "cleanup"] == ["PASS", "PASS"]


def test_clean_up_covers_an_earlier_run_and_tries_twice(board, monkeypatch, tmp_path):
    board.companies["ie:gj:old"] = {"id": "ie:gj:old", "name": "ZZ H5 0ld left over", "disabled": False}
    board.companies["ie:gj:real"] = {"id": "ie:gj:real", "name": "Real Company", "disabled": False}
    steps(monkeypatch, one_of_each)
    board.fail.append(("/disable", OSError("connection lost")))
    rc, res = go(board, tmp_path)
    assert rc == 0 and "try 1" in res["notes"][0]
    assert board.companies["ie:gj:old"]["disabled"] and not board.companies["ie:gj:real"]["disabled"]


def test_a_failed_clean_up_is_nonzero(board, monkeypatch, tmp_path):
    steps(monkeypatch, one_of_each)
    board.fail += [("/disable", OSError("down"))] * 2
    rc, res = go(board, tmp_path)
    assert rc == 1 and [(r["site"], r["result"]) for r in res["rows"] if r["case"] == "cleanup"] == [("ie", "NOT RUN"), ("uk", "PASS")]


# ------------------------------------------------------------------ stops before the first write
def test_no_staff_session_writes_nothing(board, monkeypatch, tmp_path):
    monkeypatch.setattr(h5.ms, "load_session_inputs", lambda *a: {})
    rc, res = go(board, tmp_path)
    assert rc == 1 and board.writes() == [] and res["counts"]["NOT RUN"] == len(h5.ROWS)


def test_another_release_on_staging_writes_nothing(board, tmp_path):
    rc, res = go(board, tmp_path, "--release", "b" * 40)
    assert rc == 1 and board.writes() == [] and "serves" in res["notes"][0]


def test_an_unhealthy_board_writes_nothing(board, tmp_path):
    board.fail.append(("/api/health", Board.ok({"ok": False}, 503)))
    rc, _ = go(board, tmp_path)
    assert rc == 1 and board.writes() == []


# ------------------------------------------------------------------ requests and results
def test_a_429_is_repeated_once(monkeypatch):
    b, waits = Board(), []
    monkeypatch.setattr(h5.time, "sleep", waits.append)
    b.fail.append(("list-measures", h5.ms.Resp(429, {"retry-after": "7"}, "{}")))
    r = h5.Runner({"staff": Session()}, {}, ("t", "h5.example"), b, gap=0).send("ie", "GET", "/api/admin/list-measures")
    assert r.status == 200 and waits == [7.0] and len(b.calls) == 2


def test_results_hold_no_address_and_no_session(board, monkeypatch, tmp_path):
    local, domain = h5.test_mailbox()

    def first(self):
        one_of_each(self)
        self.put("edit.unknown", "ie", f"{local}@{domain} {local}+x@{domain}")
        raise ValueError(f"{local}@{domain}")

    steps(monkeypatch, first)
    go(board, tmp_path)
    for name in ("h5_results.json", "h5_results.md"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert domain not in text and "signature" not in text and "(address)" in text


def test_the_png_builder_hits_the_exact_size():
    assert len(h5.png(64, 64, 1048576)) == 1048576 and len(h5.png(64, 64, 1048577)) == 1048577


# ------------------------------------------------------------------ the workflow
def test_workflow_is_manual_and_shares_the_staging_queue():
    text = WF.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    assert set(wf[True]) == {"workflow_dispatch"} and wf["permissions"] == {"contents": "read"}
    (job,) = wf["jobs"].values()
    cd = yaml.safe_load((WF.parent / "greenjobs_cd_staging.yml").read_text(encoding="utf-8"))
    assert job["concurrency"] == cd["jobs"]["deploy-staging"]["concurrency"]
    assert job["environment"] == "staging-gj" and job["if"] == "github.ref == 'refs/heads/main'"
    assert "production" not in text.lower()
    run = next(s for s in job["steps"] if "h5_staging_cases.py" in s.get("run", ""))
    assert "--execute" in run["run"] and "|| true" not in run["run"] and not run.get("continue-on-error")
    assert "inputs." not in run["run"]  # the input reaches the shell as a variable, never as text
    assert any(s.get("if") == "always()" and "upload-artifact" in s.get("uses", "") for s in job["steps"])
