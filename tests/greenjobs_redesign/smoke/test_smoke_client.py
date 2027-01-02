"""Offline tests for the GreenJobs smoke client (deploy/smoke.py) against an in-process mock of the platform.

Run: python3 -m pytest tests/greenjobs_redesign/smoke -q
No network: the mock is a transport function; time is a fake clock.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
import smoke

SHA = "0123456789abcdef0123456789abcdef01234567"
SEC_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}
SECRETS = {
    "access_client_id": "cid",
    "access_client_secret": "csec",
    "build_token": "bt",
}


class Clock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = 0

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps += 1
        self.t += s


class MockGreenJobs:
    """Enough of the Worker + boards to exercise every smoke check, with switches to break each one."""

    def __init__(
        self,
        cfg,
        clock,
        live=1500,
        visible_after_s=120,
        closed_status=410,
        stats_off=0,
        drop_header=None,
        bad_redirect=False,
        dashboard_live=None,
        raise_on=None,
        no_cors=False,
        markers=True,
        extra_marker=None,
        no_job_page=False,
        old_link=None,
        alerts_status=202,
        html_cc=None,
        keith_live=False,
        asset_cc="public, max-age=0, must-revalidate",
        asset_url="/css/styles.css",
        worker_copy=False,
        static_job_page=False,
        list_status=200,
        lose_clicks=False,
        no_count_table=False,
        open_report=False,
        old_main_js=False,
    ):
        # client answers of 3 Dec: clicks by job id, and switches that break each part
        self.clicks: dict[str, int] = {}
        self.lose_clicks, self.no_count_table, self.open_report, self.old_main_js = lose_clicks, no_count_table, open_report, old_main_js
        self.static_job_page = static_job_page  # GAP 1: True = the board host serves the static Pages copy
        self.worker_copy = worker_copy  # eye r3 R3-2: True = the old Worker that rendered its own job page copy
        self.html_cc, self.keith_live, self.asset_cc, self.asset_url = html_cc, keith_live, asset_cc, asset_url
        self.old_link, self.alerts_status = old_link, alerts_status
        self.no_cors = no_cors
        self.markers, self.extra_marker, self.no_job_page = markers, extra_marker, no_job_page
        self.cfg, self.clock = cfg, clock
        self.jobs = {  # every other seed job applies on-site (the browser check needs one of each)
            f"ie:seed-{i}": {"status": "live", "mode": "email" if i % 2 else "link", "url": None if i % 2 else "https://ats.example.org/j",
                             "created": -1e9}
            for i in range(live)
        }
        self.visible_after_s, self.closed_status, self.stats_off = (
            visible_after_s,
            closed_status,
            stats_off,
        )
        self.drop_header, self.bad_redirect, self.raise_on = (
            drop_header,
            bad_redirect,
            raise_on,
        )
        self.dashboard_live = dashboard_live
        self.applications: set[str] = set()
        self.requests: list[tuple[str, str]] = []
        self.idem: dict[str, str] = {}
        self.list_calls: list[str] = []
        self.list_status = list_status
        # the same rule source the smoke samples from; offline (the mock board serves no data/jobs.json)
        probe = smoke.Smoke(cfg, "staging", "full", "0" * 40, transport=lambda *a: smoke.Resp(404, {}))
        self.redirects = {site: dict(probe.redirect_rules(site)) for site in ("ie", "uk")}

    def r(self, status, body=b"", headers=None, kind="json"):
        h = dict(SEC_HEADERS)
        if self.drop_header:
            h.pop(self.drop_header, None)
        h.update(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        return smoke.Resp(status, h, body)

    def live_ids(self):
        return sorted(
            k
            for k, j in self.jobs.items()
            if j["status"] == "live"
            and self.clock.now() - j["created"] >= self.visible_after_s
        )

    def __call__(self, method, url, headers, body):
        self.requests.append((method, url))
        if self.raise_on and self.raise_on in url:
            raise TimeoutError("mock timeout")
        u = urlsplit(url)
        path, q = u.path, parse_qs(u.query)
        if re.fullmatch(r"/(ie|uk)/account(/.*)?", path):
            return self.account(method, path, headers, body)
        if path == "/api/admin/jobs" and method == "GET":  # console list (admin_list_concurrency), any admin host
            self.list_calls.append(u.hostname)
            if headers.get("CF-Access-Client-Id") != "cid" or headers.get("CF-Access-Client-Secret") != "csec":
                return self.r(401, {"error": "unauthenticated"})
            if self.list_status != 200:
                return self.r(self.list_status, {"error": "internal"})
            assert parse_qs(u.query, keep_blank_values=True) == {"limit": ["50"], "offset": ["0"], "q": [""], "status": [""], "employer": [""]}
            return self.r(200, {"jobs": [], "next_offset": None, "offset": 0, "limit": 50, "total": 0})
        if path == "/admin/report":  # staff only; /admin* goes to the Worker on every host
            return self.worker(method, u, path, q, headers, body)
        if (
            u.hostname.endswith("pages.dev")
            or u.hostname in ("greenjobs.ie", "greenjobs.co.uk")
            and not path.startswith("/api/")
        ):
            site = (
                "uk"
                if ("-uk." in u.hostname or u.hostname.endswith(".co.uk"))
                else "ie"
            )
            return self.board(path, self.redirects[site])
        return self.worker(method, u, path, q, headers, body)

    def account(self, method, path, headers, body):
        """The account pages (migration 0006) as the smoke drives them: verify -> cookie, me, save, cv, apply, sign-out."""
        self.account_calls = getattr(self, "account_calls", [])
        self.account_calls.append((method, path))
        sub = path.split("/account", 1)[1]
        if headers.get("Accept") != "application/json":  # a page check (no JSON): the sign-in page
            return self.r(200, "<html><body>Sign in to your account</body></html>")
        if method == "POST":
            assert headers.get("Origin", "").endswith("pages.dev"), headers.get("Origin")
        if sub == "/verify":
            if json.loads(body)["t"] != "smoke-token":
                return self.r(400, {"error": "link_invalid"})
            return self.r(200, {"ok": True}, {"set-cookie": "__Host-gj_acct=sess123; Path=/; Secure; HttpOnly; SameSite=Lax"})
        if headers.get("Cookie") != "__Host-gj_acct=sess123":
            return self.r(401, {"error": "unauthenticated"})
        if sub == "/" and method == "GET":
            return self.r(200, {"signed_in": True, "csrf": "c" * 40, "account": {"email": "smoke-account@example.com"}})
        if sub == "/cv":
            assert b"%PDF-" in body and b'name="csrf"' in body
            return self.r(200, {"ok": True, "version": 1})
        data = json.loads(body or b"{}")
        if data.get("csrf") != "c" * 40:
            return self.r(403, {"error": "csrf"})
        if sub == "/saved-jobs":
            return self.r(200, {"ok": True, "saved": True})
        if sub == "/apply":
            return self.r(201, {"ok": True, "status": "received", "delivery": "dry_run"})
        if sub == "/sign-out":
            return self.r(200, {"ok": True})
        return self.r(404, {"error": "not_found"})

    def board(self, path, redirects):
        resp = self.board_inner(path, redirects)
        if resp.status == 200 and self.html_cc and path.endswith("/"):
            resp.headers["cache-control"] = self.html_cc
        return resp

    def board_inner(self, path, redirects):
        if path == "/js/main.js":
            return self.r(200, "track()" if self.old_main_js else "navigator.sendBeacon('/api/count')", {"cache-control": self.asset_cc})
        if path.split("?")[0] == self.asset_url:
            return self.r(200, "body{}", {"cache-control": self.asset_cc})
        if re.fullmatch(r"(/(ie|uk))?/for-keith/", path):
            return self.r(200, "<html>pitch</html>") if self.keith_live else self.r(404, "<html>404</html>")
        if path in redirects and path != redirects[path]:
            target = "/ie/wrong/" if self.bad_redirect else redirects[path]
            return self.r(301, "", {"location": target})
        m = re.fullmatch(r"/(ie|uk)/dashboard/", path)
        if m:
            n = (
                len(self.live_ids())
                if self.dashboard_live is None
                else self.dashboard_live
            )
            if not self.markers:
                return self.r(200, f'<html><p class="n">{n:,}</p></html>')
            extra = f'<b data-stat="{self.extra_marker}">5</b>' if self.extra_marker else ""
            return self.r(200, f'<html><p data-stat="live_jobs">{n:,}</p><b class="kpi__v num" data-stat="kpis.live">{n}</b>{extra}</html>')
        if re.fullmatch(r"/(ie|uk)/", path) and self.markers:
            return self.r(200, f'<html><link rel="stylesheet" href="{self.asset_url}"><script src="../js/main.js" defer></script><span data-live="n_jobs" data-stat="salary.n_jobs">{len(self.live_ids())}</span></html>')
        if re.fullmatch(r"/(ie|uk)/jobs/", path) and self.markers:
            n = len(self.live_ids())
            return self.r(200, f'<html><p class="lede"><span data-stat="salary.n_jobs">{n}</span> green roles</p><p><b data-stat="salary.n_jobs">{n}</b> live roles are indexed</p></html>')
        if self.old_link and path == "/ie/employers/":
            return self.r(200, f'<html><a href="{self.old_link}">rates</a></html>')
        jm = re.fullmatch(r"/(ie|uk)/jobs/([^/]+)/", path)
        if (
            jm and jm.group(2) in self.jobs
        ):  # production: the Worker route on the board host (staging: the board proxy)
            return self.job_page(jm.group(2))
        if jm and path not in redirects.values():  # no such job: the Worker answers 404 (production, 4 Dec)
            return self.r(404, "<html>404</html>")
        if path.startswith(("/ie/", "/uk/")):
            return self.r(200, "<html><body>board</body></html>")
        return self.r(404, "<html>404</html>")

    def job_page(self, slug):
        # GAP 1: the board host's job pages come from the Worker (board proxy / zone route)
        w = {} if self.static_job_page else {"x-gj-render": "worker"}
        if (
            not self.no_job_page
            and (self.jobs.get(slug) or {}).get("status") == "closed"
        ):
            return self.r(self.closed_status, "<html>closed</html>", w)
        if self.no_job_page or slug not in self.live_ids():
            return self.r(404, "<html>gone</html>", w)
        return self.r(
            200,
            '<html><script type="application/ld+json">{"@type":"JobPosting"}</script>' + f'{self.jobs[slug].get("reference", "")}</html>',
            w,
        )

    def worker(self, method, u, path, q, headers, body):
        if path == "/admin/report":
            return self.r(403 if headers.get("CF-Access-Client-Id") else 401, {"error": "forbidden"})
        if path == "/api/health":
            return self.r(200, {"ok": True})
        if path == "/api/stats":
            n = len(self.live_ids()) + self.stats_off
            return self.r(200, {"live_jobs": n, "salary": {"n_jobs": n}, "kpis": {"live": n}})
        m = re.fullmatch(r"/(ie|uk)/jobs/([^/]+)/", path)
        if m and method == "GET":
            if self.worker_copy or u.hostname in ("greenjobs.ie", "greenjobs.co.uk"):
                return self.job_page(m.group(2))
            site = "uk" if "-uk." in u.hostname else "ie"  # workers.dev: 301 to the edition's board (R3-2)
            board = self.cfg["envs"]["staging"]["board_urls"][site].rstrip("/")
            return self.r(301, "", {"location": board + path, "cache-control": "public, max-age=300"})
        if path == "/api/alerts" and method == "POST":
            data = json.loads(body or b"{}")
            assert data.get("consent") is True and headers.get("Content-Type") == "application/json"
            ok = 200 <= self.alerts_status < 300
            return self.r(self.alerts_status, {"ok": True, "next": "check_email"} if ok else {"error": "not_found"})
        if path == "/api/config":
            acao = {} if self.no_cors else {"access-control-allow-origin": headers.get("Origin", "")}
            return self.r(200, {"site": q["site"][0], "alerts": False, "newsletter": False}, acao)
        if path == "/api/jobs" and q.get("view") == ["board"]:
            ids = self.live_ids()
            limit = int(q.get("limit", ["200"])[0])
            after = q.get("after", [None])[0]
            start = ids.index(after) + 1 if after else 0
            page = ids[start : start + limit]
            nxt = page[-1] if start + limit < len(ids) else None
            return self.r(200, {"site": q["site"][0], "total": len(ids), "jobs": [{"id": i} for i in page], "next": nxt})
        if path == "/api/jobs":
            ids = self.live_ids()
            limit = int(q.get("limit", ["500"])[0])
            after = q.get("after", [None])[0]
            start = ids.index(after) + 1 if after else 0
            page = ids[start : start + limit]
            nxt = page[-1] if start + limit < len(ids) else None
            return self.r(200, {"jobs": [{"id": i} for i in page], "next": nxt})
        if path == "/api/export/jobs":
            return self.r(
                200 if headers.get("Authorization") == "Bearer bt" else 401, {}
            )
        m = re.fullmatch(r"/api/jobs/([^/]+)", path)
        if m and method == "GET":
            j = self.jobs.get(m.group(1))
            if j and j["status"] == "closed":
                return self.r(self.closed_status, {"error": "gone"})
            if j and m.group(1) in self.live_ids():
                return self.r(
                    200,
                    {
                        "id": m.group(1),
                        "apply_mode": j["mode"],
                        "apply_url": j.get("url"),
                    },
                )
            return self.r(404, {"error": "not_found"})
        if path == "/api/count" and method == "POST":  # src/clicks.js: 204 always, a foreign page 403
            if not headers["Origin"].endswith(("pages.dev", "workers.dev", "greenjobs.ie", "greenjobs.co.uk")):
                return self.r(403, {"error": "origin_not_allowed"})
            hit = json.loads(body)
            if "Mozilla" in headers["User-Agent"] and hit["kind"] == "apply_click" and not self.lose_clicks:
                self.clicks[hit["ref"]] = self.clicks.get(hit["ref"], 0) + 1
            return self.r(204, "")
        if path == "/api/apply":
            assert headers["Content-Type"].startswith("multipart/form-data")
            jid = re.search(rb'name="job_id"\r\n\r\n([^\r]+)', body).group(1).decode()
            j = self.jobs[jid]
            if j["mode"] == "link":
                return self.r(409, {"error": "apply_externally"})
            if b'name="cv"; filename=' not in body:  # CV required (operator 4 Dec)
                return self.r(400, {"error": "cv_required", "fields": ["cv"]})
            if jid in self.applications:
                return self.r(200, {"ok": True, "status": "already_received"})
            self.applications.add(jid)
            return self.r(
                201, {"ok": True, "status": "received", "delivery": "dry_run"}
            )
        if path.startswith("/api/admin/"):
            if (
                headers.get("CF-Access-Client-Id") != "cid"
                or headers.get("CF-Access-Client-Secret") != "csec"
            ):
                return self.r(401, {"error": "unauthenticated"})
            if path == "/api/admin/signups.csv":
                return self.r(403, {"error": "forbidden"})  # staff only: the Worker refuses every service token
            if path == "/api/admin/report/companies":
                return self.r(403, {"error": "forbidden"})
            if path == "/api/admin/report":  # a service token: the smoke's own company only
                if q["company"] != ["greenjobs staging smoke"] and not self.open_report:
                    return self.r(403, {"error": "forbidden"})
                if q.get("format") == ["csv"]:
                    return self.r(200, "Company,GreenJobs Staging Smoke\r\n", {"content-type": "text/csv; charset=utf-8"})
                return self.r(200, {"counted": not self.no_count_table, "jobs": [{"id": i, "apply_clicks": self.clicks.get(i, 0)} for i in self.jobs]})
            m = re.fullmatch(r"/api/admin/jobs/([^/]+)", path)
            if m and method == "GET":
                j = self.jobs[unquote(m.group(1))]
                return self.r(200, {"job": {"sectors": j["sectors"], "reference": j["reference"]}})
            if headers.get("Origin") != f"{u.scheme}://{u.netloc}" or not headers.get(
                "Idempotency-Key"
            ):
                return self.r(403, {"error": "csrf"})
            data = json.loads(body or b"{}")
            if path == "/api/admin/accounts/smoke-link" and method == "POST":
                assert data == {"email": "smoke-account@example.com"}
                return self.r(201, {"token": "smoke-token", "account_id": "acct:" + "0" * 24})
            if path == "/api/admin/jobs" and method == "POST" and len(data.get("sectors", [])) > 5:
                return self.r(400, {"error": "invalid_input", "fields": ["sectors"]})
            if path == "/api/admin/jobs" and method == "POST":
                key = headers["Idempotency-Key"]
                if key in self.idem:
                    return self.r(200, {"id": self.idem[key], "replayed": True})
                jid = f"ie:smoke-{len(self.jobs)}"
                self.idem[key] = jid
                self.jobs[jid] = {
                    "status": data["status"],
                    "mode": data["apply_mode"],
                    "url": data.get("apply_url"),
                    "sectors": data.get("sectors", []),
                    "reference": data.get("reference", ""),
                    "created": self.clock.now(),
                }
                return self.r(201, {"id": jid, "version": 1})
            m = re.fullmatch(r"/api/admin/jobs/([^/]+)/close", path)
            if m and method == "POST":
                self.jobs[m.group(1)]["status"] = "closed"
                return self.r(200, {"id": m.group(1), "status": "closed"})
        return self.r(404, {"error": "not_found"})


@pytest.fixture()
def cfg():
    return json.loads(
        (
            ROOT
            / "execution/gtm_client_workflows/greenjobs_redesign/deploy/environments.json"
        ).read_text(encoding="utf-8")
    )


class FakeBrowser:
    """Stands in for deploy/browser_smoke.mjs: records the spec, answers every task ok (or as told)."""

    def __init__(self, fail=(), raise_=None):
        self.specs, self.fail, self.raise_ = [], set(fail), raise_

    def __call__(self, spec):
        self.specs.append(spec)
        if self.raise_:
            raise RuntimeError(self.raise_)
        return {"checks": [{"name": t["name"], "ok": t["name"] not in self.fail, "detail": "fake"} for t in spec["tasks"]]}


@pytest.fixture(autouse=True)
def fake_browser(monkeypatch):
    fb = FakeBrowser()
    monkeypatch.setattr(smoke, "node_browser_runner", fb)
    return fb


def run(cfg, env="staging", mode="full", secrets=SECRETS, canary=False, **mock_kw):
    clock = Clock()
    mock = MockGreenJobs(cfg, clock, **mock_kw)
    s = smoke.Smoke(
        cfg,
        env,
        mode,
        SHA,
        transport=mock,
        secrets=dict(secrets),
        sleep=clock.sleep,
        clock=clock.now,
        canary=canary,
    )
    res = s.run()
    by = {c["name"]: c for c in res["checks"]}
    return res, by, mock, clock


def failed(res):
    return sorted(c["name"] for c in res["checks"] if c["status"] == "fail")


def test_full_staging_pass(cfg):
    res, by, mock, clock = run(cfg)
    assert res["status"] == "pass", failed(res)
    for name in (
        "health[ie]",
        "jobs_api[ie]",
        "stats_parity[ie]",
        "board_list[uk]",
        "dashboard[ie]",
        "redirects[ie]",
        "redirects[uk]",
        "export_auth",
        "signups_export_staff_only",
        "sectors_max_5",
        "job_sectors_5",
        "job_reference",
        "click_script",
        "report_read",
        "click_refusals",
        "click_counted",
        "report_csv",
        "report_staff_only",
        "admin_create[email]",
        "job_visible[link]",
        "apply[link]",
        "apply[email]",
        "admin_close[email]",
        "closed_status[link]",
        "account_sign_in_link",
        "account_sign_in",
        "account_page",
        "account_save_job",
        "account_cv_upload",
        "account_apply_stored_cv",
        "account_sign_out",
        "security_headers[worker:ie]",
        "security_headers[board:uk]",
    ):
        assert by[name]["status"] == "pass", name
    # staging has a Worker host per site (IE + the staging-uk deployment): no Worker check skips
    for name in ("health[uk]", "jobs_api[uk]", "stats_parity[uk]", "job_page[ie]", "job_page[uk]", "security_headers[worker:uk]"):
        assert by[name]["status"] == "pass", (name, by[name])
    assert [c["name"] for c in res["checks"] if c["status"] == "skip"] == []
    assert "figures compared: 5 (0 differ)" in by["stats_parity[uk]"]["detail"]
    assert any("staging-uk.debanjan186.workers.dev/api/health" in u for _, u in mock.requests)
    assert "1500 jobs over 2 page(s)" in by["jobs_api[ie]"]["detail"]
    assert "figures compared: 5 (0 differ)" in by["stats_parity[ie]"]["detail"]
    assert "20/20 ok" in by["redirects[ie]"]["detail"]
    assert 0 < clock.sleeps <= 900 // 30


@pytest.mark.parametrize(
    "broken, want",
    [
        ({"lose_clicks": True}, ["click_counted"]),
        ({"no_count_table": True}, ["click_counted", "report_read"]),  # released without migration 0023
        ({"open_report": True}, ["report_staff_only"]),
        ({"old_main_js": True}, ["click_script"]),  # the Worker is new, the board pages are not
    ],
)
def test_click_and_report_faults_fail_staging(cfg, broken, want):
    res, by, _, _ = run(cfg, **broken)
    assert res["status"] == "fail" and failed(res) == want
    assert res["skipped"] == []


def test_rerun_same_sha_converges(cfg):
    """A second smoke run for the same sha passes again and leaves nothing open behind it."""
    clock = Clock()
    mock = MockGreenJobs(cfg, clock)
    for _ in range(2):
        res = smoke.Smoke(cfg, "staging", "full", SHA, transport=mock, secrets=SECRETS, sleep=clock.sleep, clock=clock.now).run()
        assert res["status"] == "pass", failed(res)
    smoke_jobs = [j for k, j in mock.jobs.items() if k.startswith("ie:smoke-")]
    assert len(smoke_jobs) == 4 and all(j["status"] == "closed" for j in smoke_jobs)


def test_retry_within_a_run_reuses_idempotency_key(cfg):
    clock = Clock()
    mock = MockGreenJobs(cfg, clock)
    s = smoke.Smoke(cfg, "staging", "full", SHA, transport=mock, secrets=SECRETS, sleep=clock.sleep, clock=clock.now, run_id="r1")
    a = s.admin("POST", "https://w.example", "/api/admin/jobs", {"status": "draft", "apply_mode": "link"}, "create-x")
    b = s.admin("POST", "https://w.example", "/api/admin/jobs", {"status": "draft", "apply_mode": "link"}, "create-x")
    assert a.json()["id"] == b.json()["id"] and b.json().get("replayed")


def test_closed_job_must_be_410(cfg):
    res, _by, *_ = run(cfg, closed_status=404)
    # the API and the board host's Worker-rendered job page (GAP 1) both must say 410
    assert failed(res) == [
        "board_job_page[closed-email]",
        "board_job_page[closed-link]",
        "closed_status[email]",
        "closed_status[link]",
    ]


def test_board_job_page_must_come_from_the_worker(cfg):
    """GAP 1: a static (Pages) copy at the board host fails the smoke even when it answers 200."""
    res, *_ = run(cfg, static_job_page=True)
    bad = failed(res)
    assert {"job_page[ie]", "job_page[uk]", "board_job_page[open-email]", "board_job_page[closed-link]"} <= set(bad), bad


def test_job_never_visible_times_out_bounded(cfg):
    res, by, _mock, clock = run(cfg, visible_after_s=10_000)
    assert "job_visible[email]" in failed(res) and "job_visible[link]" in failed(res)
    assert clock.sleeps <= 2 * (900 // 30 + 1)
    assert (
        by["admin_close[email]"]["status"] == "pass"
    ), "jobs opened by the run are closed even after a failure"


def test_stats_mismatch_fails(cfg):
    res, *_ = run(cfg, stats_off=3)
    assert "stats_parity[ie]" in failed(res)


def test_dashboard_figure_mismatch_fails(cfg):
    res, by, *_ = run(cfg, dashboard_live=7)
    assert (
        "stats_parity[ie]" in failed(res)
        and "dashboard live_jobs=7" in by["stats_parity[ie]"]["detail"]
    )


def test_missing_security_header_fails(cfg):
    res, *_ = run(cfg, drop_header="x-frame-options")
    assert {"security_headers[board:ie]", "security_headers[worker:ie]"} <= set(
        failed(res)
    )


def test_bad_redirect_fails(cfg):
    res, by, *_ = run(cfg, bad_redirect=True)
    assert (
        "redirects[ie]" in failed(res) and "first bad" in by["redirects[ie]"]["detail"]
    )


def test_redirect_sample_is_deterministic_and_20(cfg):
    a = smoke.Smoke(cfg, "staging", "full", SHA).redirect_sample("ie")
    b = smoke.Smoke(cfg, "staging", "full", SHA).redirect_sample("ie")
    c = smoke.Smoke(cfg, "staging", "full", "f" * 40).redirect_sample("ie")
    assert a == b and len(a) == 20 and a != c


def test_network_error_is_a_failed_check_not_a_crash(cfg):
    _res, by, *_ = run(cfg, raise_on="/api/health")
    assert (
        by["health[ie]"]["status"] == "fail" and "HTTP 0" in by["health[ie]"]["detail"]
    )


def test_staging_full_without_access_token_fails(cfg):
    _res, by, mock, _ = run(cfg, secrets={"build_token": "bt"})
    assert by["write_flow"]["status"] == "fail"
    # the public alert sign-up needs no token; the erase probe is anonymous (negative check, never authenticates)
    assert not any(m == "POST" and "/api/alerts" not in u and smoke.ERASE_PATH not in u for m, u in mock.requests)


def test_production_read_only_writes_nothing(cfg):
    cfg["envs"]["production"].pop("smoke_origins", None)  # the mock serves one origin per site
    res, by, mock, _ = run(cfg, env="production", mode="read_only", secrets={})
    # the only non-GET is the anonymous erase-route refusal probe (no credentials, so it cannot write)
    assert not any(m != "GET" and smoke.ERASE_PATH not in u for m, u in mock.requests)
    assert by["export_auth"]["status"] == "skip"
    assert by["health[uk]"]["status"] == "pass"
    assert res["status"] == "pass", failed(res)


def test_production_canary_is_hidden_and_closed(cfg):
    cfg["envs"]["production"].pop("smoke_origins", None)  # the mock serves one origin per site
    res, by, mock, _ = run(cfg, env="production", mode="read_only", canary=True)
    assert res["status"] == "pass", failed(res)
    canary = [j for k, j in mock.jobs.items() if k.startswith("ie:smoke-")]
    assert len(canary) == 1 and canary[0]["status"] == "closed"
    assert by["canary_hidden"]["status"] == "pass"
    assert not any(m == "POST" and "/api/apply" in u for m, u in mock.requests)


def _apex_smoke(cfg, answer):
    s = smoke.Smoke(cfg, "production", "read_only", SHA, transport=lambda m, u, h, b: answer(u))
    s.check_apex_redirect()
    return {c["name"]: c for c in s.checks}


def test_production_smoke_probes_www_and_keeps_the_apex_301_tested(cfg):
    pr = cfg["envs"]["production"]
    assert pr["board_urls"]["ie"] == "https://greenjobs.ie"  # build canonical unchanged
    s = smoke.Smoke(cfg, "production", "read_only", SHA)
    assert dict(s.sites("board_urls")) == {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}
    assert dict(s.sites("worker_urls")) == {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}

    def good(u):
        host, path = u.split("/", 3)[2], "/" + u.split("/", 3)[3]
        return smoke.Resp(301, {"location": f"https://www.{host}{path}"})

    by = _apex_smoke(cfg, good)
    assert len(by) == 4 and all(c["status"] == "pass" for c in by.values())
    by = _apex_smoke(cfg, lambda u: smoke.Resp(200, {}))
    assert all(c["status"] == "fail" for c in by.values())
    by = _apex_smoke(cfg, lambda u: smoke.Resp(301, {"location": "https://www.greenjobs.ie/"}))
    assert by["apex_redirect[board_urls:ie]"]["status"] == "fail"  # path dropped


def test_apex_check_is_silent_without_smoke_origins(cfg):
    cfg["envs"]["production"].pop("smoke_origins", None)
    assert _apex_smoke(cfg, lambda u: smoke.Resp(200, {})) == {}


def test_full_mode_never_runs_on_production(cfg):
    with pytest.raises(ValueError):
        run(cfg, env="production", mode="full")
    assert smoke.main(["--env", "production", "--mode", "full", "--sha", SHA]) == 2


def test_transport_refuses_plain_http():
    with pytest.raises(ValueError):
        smoke.urllib_transport("GET", "http://example.com/", {}, None)


def test_live_wiring_paginates_the_board_set_and_needs_cors(cfg):
    res, by, mock, _ = run(cfg)
    for site in ("ie", "uk"):
        assert by[f"live_wiring[{site}]"]["status"] == "pass", by[f"live_wiring[{site}]"]
        assert "board set 1500 over 3 page(s)" in by[f"live_wiring[{site}]"]["detail"]
    # staging boards read the workers.dev origin with ?site= (one Worker host serves both editions)
    assert any("/api/jobs?view=board&site=uk" in u and "workers.dev" in u for _, u in mock.requests)
    res, by, _, _ = run(cfg, no_cors=True)
    assert by["live_wiring[ie]"]["status"] == "fail" and "CORS missing" in by["live_wiring[ie]"]["detail"]
    res, by, _, _ = run(cfg, stats_off=1)
    assert by["live_wiring[ie]"]["status"] == "fail"


def test_smoke_apply_sends_render_timestamp():
    """Regression (staging 2026-11-20): apply returned 400 because the smoke omitted the form's
    render timestamp. The multipart body must carry a numeric `ts` at least 3 s in the past."""
    import re as _re
    import time as _time
    from pathlib import Path as _P
    src = (_P(__file__).resolve().parents[3] / "execution/gtm_client_workflows/greenjobs_redesign/deploy/smoke.py").read_text()
    assert '"ts": str(int(time.time() * 1000) - 5000)' in src
    assert _time.time() * 1000 - 5000 < _time.time() * 1000 - 3000
    assert _re.search(r'def apply\(self', src)


def test_stats_parity_with_no_figure_markers_fails(cfg):
    """A parity check that compares nothing must not pass (staging 2026-11-20: 'compared: none' was a PASS)."""
    res, by, *_ = run(cfg, markers=False)
    assert {"stats_parity[ie]", "stats_parity[uk]"} <= set(failed(res))
    assert "figures compared: none" in by["stats_parity[ie]"]["detail"]


def test_stats_parity_marker_with_unknown_key_fails(cfg):
    res, by, *_ = run(cfg, extra_marker="kpis.no_such_figure")
    assert "stats_parity[ie]" in failed(res)
    assert "kpis.no_such_figure=5 vs stats: no such figure" in by["stats_parity[ie]"]["detail"]


def test_stats_parity_compares_every_marker_dotted_and_flat(cfg):
    res, by, *_ = run(cfg, dashboard_live=7)
    d = by["stats_parity[ie]"]["detail"]
    assert "dashboard live_jobs=7" in d and "dashboard kpis.live=7" in d and "figures compared: 5 (2 differ)" in d


def test_job_page_must_render(cfg):
    res, by, *_ = run(cfg, no_job_page=True)
    assert {"job_page[ie]", "job_page[uk]"} <= set(failed(res))
    assert "/uk/jobs/" in by["job_page[uk]"]["detail"] and "HTTP 404" in by["job_page[uk]"]["detail"]


def test_stat_lookup_matches_build_site():
    sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign"))
    import build_site

    stats = {"live_jobs": 3, "salary": {"n_jobs": 3, "median": "€5k"}, "kpis": {"days_to_close": None}}
    for key in ("live_jobs", "salary.n_jobs", "salary.median", "kpis.days_to_close", "kpis.nope", "salary.n_jobs.x"):
        assert smoke._stat_lookup(stats, key) == build_site.stat_lookup(stats, key), key


def test_alert_signup_must_answer_2xx_on_both_boards(cfg):
    res, by, mock, _ = run(cfg)
    assert by["alert_signup[ie]"]["status"] == "pass" and by["alert_signup[uk]"]["status"] == "pass"
    posts = [u for m, u in mock.requests if m == "POST" and "/api/alerts" in u]
    assert any("site=ie" in u for u in posts) and any("staging-uk" in u and "site=uk" in u for u in posts)
    res, by, _, _ = run(cfg, alerts_status=404)
    assert "alert_signup[ie]" in failed(res) and "alert_signup[uk]" in failed(res)


def test_alert_signup_is_not_run_on_production(cfg):
    res, by, mock, _ = run(cfg, env="production", mode="read_only")
    assert not any(n.startswith("alert_signup") for n in by)
    assert not any(m == "POST" and "/api/alerts" in u for m, u in mock.requests)


@pytest.mark.parametrize("link", [
    "https://www.greenjobs.ie/for-employers.asp",
    "//greenjobs.co.uk/jobs/12/x.asp?a=1",
    "https://jobs.strategiesuk.net/apply?id=1",
    "https://www.greenjobs.ie/browse-jobs/acme",
])


def test_old_platform_link_on_a_page_fails(cfg, link):
    res, by, _, _ = run(cfg, old_link=link)
    assert "no_old_platform_links[ie]" in failed(res), by["no_old_platform_links[ie]"]
    assert by["no_old_platform_links[uk]"]["status"] == "pass"


def test_no_old_platform_links_scans_job_pages_too(cfg):
    res, by, mock, _ = run(cfg)
    assert by["no_old_platform_links[ie]"]["status"] == "pass", by["no_old_platform_links[ie]"]
    assert "(5 job pages)" in by["no_old_platform_links[ie]"]["detail"]
    assert any(re.search(r"workers\.dev/ie/jobs/ie:seed-\d+/$", u) for _, u in mock.requests)


def test_jobs_page_without_figures_fails_parity(cfg):
    import smoke as _s
    res, by, _, _ = run(cfg, markers=False)
    assert "stats_parity[ie]" in failed(res)


# ── real-browser checks (eye review r2 N1) ──────────────────────────────────────


def test_browser_check_submits_the_on_page_form_per_edition_same_origin_on_the_board(cfg, fake_browser):
    res, by, mock, _ = run(cfg)
    assert res["status"] == "pass", failed(res)
    spec = fake_browser.specs[0]
    applies = [t for t in spec["tasks"] if t["kind"] == "apply"]
    assert sorted(t["name"] for t in applies) == ["browser_apply[ie]", "browser_apply[uk]", "browser_apply_cv[ie]"]
    for t in applies:
        site = t["name"][-3:-1]
        assert t["expect_post"] == cfg["envs"]["staging"]["board_urls"][site] + "/api/apply"  # GAP 1: Worker job page posts same-origin
        assert t["url"].startswith(cfg["envs"]["staging"]["board_urls"][site] + f"/{site}/jobs/")  # the board page, not the Worker copy
        assert t["email"].endswith("@example.com")
    link = [t for t in spec["tasks"] if t["kind"] == "link"]
    assert len(link) == 1 and link[0]["expect"] == "https://ats.example.org/j"
    lay = [t for t in spec["tasks"] if t["kind"] == "layout"]
    assert len(lay) == 2 and all(t["widths"] == [360, 375, 390, 414, 430] for t in lay)
    for name in ("browser_apply[ie]", "browser_apply[uk]", "browser_link_apply", "browser_layout[ie]", "browser_layout[uk]"):
        assert by[name]["status"] == "pass", name
    names = [c["name"] for c in res["checks"]]
    assert names.index("browser_apply[uk]") < names.index("apply[email]")  # before the write flow (per-IP apply limit)


def test_browser_check_fails_the_gate_when_the_form_post_fails(cfg, monkeypatch):
    monkeypatch.setattr(smoke, "node_browser_runner", FakeBrowser(fail={"browser_apply[uk]"}))
    res, by, _, _ = run(cfg)
    assert res["status"] == "fail" and by["browser_apply[uk]"]["status"] == "fail"


def test_browser_that_cannot_start_is_a_failure_not_a_skip(cfg, monkeypatch):
    monkeypatch.setattr(smoke, "node_browser_runner", FakeBrowser(raise_="chromium did not start"))
    res, by, _, _ = run(cfg)
    assert res["status"] == "fail"
    assert by["browser_apply[ie]"]["status"] == "fail" and "did not run" in by["browser_apply[ie]"]["detail"]
    assert [c["name"] for c in res["checks"] if c["status"] == "skip"] == []


def test_browser_check_without_an_email_job_fails(cfg):
    res, by, mock, _ = run(cfg, live=1)  # one seed job: link mode only
    assert by["browser_apply[ie]"]["status"] == "fail" and "no email-apply job" in by["browser_apply[ie]"]["detail"]


def test_production_browser_check_never_submits_a_form(cfg, fake_browser):
    res, by, _, _ = run(cfg, env="production", mode="read_only", secrets={})
    kinds = {t["kind"] for spec in fake_browser.specs for t in spec["tasks"]}
    assert "apply" not in kinds and {"link", "layout"} <= kinds
    # RCA C-4: the sign-in form is submitted on staging only. A synthetic address over its mail cap can therefore never
    # fail the production smoke, whose failure rolls the release back
    assert "account_signin" not in kinds


def test_staging_browser_check_submits_the_sign_in_form_on_both_boards(cfg, fake_browser):
    run(cfg)
    got = [t["name"] for t in fake_browser.specs[0]["tasks"] if t["kind"] == "account_signin"]
    assert sorted(got) == ["browser_account_signin[ie]", "browser_account_signin[uk]"]


def test_id_of_slug_matches_the_worker():
    assert smoke.id_of_slug("uk", "11502133") == "uk:strat:11502133"
    assert smoke.id_of_slug("ie", "gaia-9360") == "ie:gaia:9360"
    assert smoke.id_of_slug("ie", "ie:seed-3") == "ie:seed-3"


def test_browser_smoke_script_catches_a_form_that_posts_to_the_wrong_origin(tmp_path):
    """The real browser_smoke.mjs in Chromium against a local page: a 405 from the page's own origin fails the check;
    a 201 with the success message passes. Proves the script reads the page, not the API."""
    import shutil
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    if not shutil.which("node"):
        pytest.fail("node is required for the browser smoke")
    page = (
        '<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"></head><body><form data-apply-form action="/api/apply"><input id="ap-name" name="name">'
        '<input id="ap-email" name="email"><textarea id="ap-cover" name="cover_note"></textarea>'
        '<input id="ap-consent" type="checkbox" name="consent" value="yes"><button type="submit">Send</button>'
        '<p data-apply-status></p></form><script>var f=document.querySelector("form");f.addEventListener("submit",function(e){'
        'e.preventDefault();fetch(f.action,{method:"POST",body:new FormData(f)}).then(function(r){'
        'f.querySelector("[data-apply-status]").textContent=r.ok?"Application received. Thank you.":"Not sent ("+r.status+")";});});</script>'
        '<a data-apply href="https://ats.example.org/j">Apply</a></body></html>'
    )
    status = {"code": 405}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet test server
            return

        def do_GET(self):
            body = page.encode() if self.path.startswith("/job") else page.replace("<form", "<div").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(status["code"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        spec = {"tasks": [{"kind": "apply", "name": "a", "url": base + "/job", "expect_post": base + "/api/apply", "email": "x@example.com"},
                          {"kind": "apply", "name": "wrong_origin", "url": base + "/job", "expect_post": "https://worker.example/api/apply", "email": "x@example.com"},
                          {"kind": "link", "name": "l", "url": base + "/link", "expect": "https://ats.example.org/j"},
                          {"kind": "layout", "name": "w", "urls": [base + "/link"], "widths": [360]}]}
        res = subprocess.run(["node", str(smoke.BROWSER_SCRIPT)], input=json.dumps(spec), capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=300)
        got = {c["name"]: c for c in json.loads(res.stdout.strip().splitlines()[-1])["checks"]}
        assert got["a"]["ok"] is False and "405" in got["a"]["detail"], got["a"]
        assert got["wrong_origin"]["ok"] is False
        assert got["l"]["ok"] is True and got["w"]["ok"] is True, (got["l"], got["w"])
        status["code"] = 201
        res = subprocess.run(["node", str(smoke.BROWSER_SCRIPT)], input=json.dumps({"tasks": spec["tasks"][:2]}), capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=300)
        got = {c["name"]: c for c in json.loads(res.stdout.strip().splitlines()[-1])["checks"]}
        assert got["a"]["ok"] is True, got["a"]
        assert got["wrong_origin"]["ok"] is False  # right answer from the wrong place still fails
    finally:
        srv.shutdown()


def test_cache_policy_passes_with_revalidating_html(cfg):
    res, by, *_ = run(cfg, html_cc="public, max-age=0, must-revalidate")
    for site in ("ie", "uk"):
        for n in ("html_cache", "internal_pages_404", "asset_cache"):
            assert by[f"{n}[{site}]"]["status"] == "pass", by[f"{n}[{site}]"]


def test_cache_policy_fails_on_week_long_edge_ttl(cfg):
    res, by, *_ = run(cfg, html_cc="public, s-maxage=604800")
    assert by["html_cache[ie]"]["status"] == "fail" and "s-maxage=604800" in by["html_cache[ie]"]["detail"]
    res, by, *_ = run(cfg, html_cc="public, max-age=3600")
    assert by["html_cache[uk]"]["status"] == "fail"


def test_cache_policy_fails_when_for_keith_is_live(cfg):
    res, by, *_ = run(cfg, keith_live=True)
    assert by["internal_pages_404[ie]"]["status"] == "fail" and "/for-keith/ -> 200" in by["internal_pages_404[ie]"]["detail"]


def test_asset_cache_unversioned_long_ttl_fails_hashed_needs_immutable(cfg):
    res, by, *_ = run(cfg, asset_cc="public, max-age=31536000, immutable")
    assert by["asset_cache[ie]"]["status"] == "fail"  # unversioned asset must stay short
    res, by, *_ = run(cfg, asset_url="/css/styles.0123456789ab.css", asset_cc="public, max-age=31536000, immutable")
    assert by["asset_cache[ie]"]["status"] == "pass"


# ── eye review r3 ─────────────────────────────────────────────────────────────


def test_r3_2_worker_job_page_must_redirect_to_the_board(cfg):
    res, by, *_ = run(cfg)
    assert res["status"] == "pass", failed(res)
    assert "301 -> board" in by["job_page[ie]"]["detail"] and "301 -> board" in by["job_page[uk]"]["detail"]
    res, by, *_ = run(cfg, worker_copy=True)  # the r3 defect: a styleless copy on workers.dev
    assert {"job_page[ie]", "job_page[uk]"} <= set(failed(res))
    assert "did not redirect" in by["job_page[ie]"]["detail"]


def test_r3_1_browser_smoke_applies_once_with_a_pdf_cv(cfg, fake_browser):
    res, by, *_ = run(cfg)
    assert res["status"] == "pass", failed(res)
    # CV required (4 Dec): every browser apply attaches the PDF; the IE run keeps its own per-sha CV address
    cv = [t for t in fake_browser.specs[0]["tasks"] if t.get("cv") and t["name"].startswith("browser_apply_cv")]
    assert [t["name"] for t in cv] == ["browser_apply_cv[ie]"]
    assert all(t.get("cv") for t in fake_browser.specs[0]["tasks"] if t["kind"] == "apply")
    assert cv[0]["email"] == f"smoke-browser-cv-ie-{SHA[:12]}@example.com"
    assert cv[0]["expect_post"] == cfg["envs"]["staging"]["board_urls"]["ie"] + "/api/apply"
    assert by["browser_apply_cv[ie]"]["status"] == "pass"
    applies = [t for t in fake_browser.specs[0]["tasks"] if t["kind"] == "apply"]
    assert len(applies) + 2 <= 5, "browser + API applies stay within the 5 / 10 min per-IP limit"


def test_r3_1_browser_smoke_script_attaches_the_pdf(tmp_path):
    """The real browser_smoke.mjs: with cv: true the multipart POST carries smoke-cv.pdf, and the form is reset after
    the success message (R3-3); a server that drops the file fails the check."""
    import shutil
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    if not shutil.which("node"):
        pytest.fail("node is required for the browser smoke")
    page = (
        '<!doctype html><html><body><form data-apply-form action="/api/apply" enctype="multipart/form-data"><input id="ap-name" name="name">'
        '<input id="ap-email" name="email"><textarea id="ap-cover" name="cover_note"></textarea><input id="ap-cv" name="cv" type="file">'
        '<input id="ap-consent" type="checkbox" name="consent" value="yes"><button type="submit">Send</button>'
        '<p data-apply-status></p></form><script>var f=document.querySelector("form");f.addEventListener("submit",function(e){'
        'e.preventDefault();fetch(f.action,{method:"POST",body:new FormData(f)}).then(function(r){'
        'f.querySelector("[data-apply-status]").textContent=r.ok?"Application received. Thank you.":"Not sent ("+r.status+")";if(r.ok)f.reset();});});</script>'
        '</body></html>'
    )
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet test server
            return

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page.encode())

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append(body)
            ok = b"%PDF-" in body and b'filename="smoke-cv.pdf"' in body
            self.send_response(201 if ok else 503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{}")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        spec = {"tasks": [{"kind": "apply", "name": "cv", "cv": True, "url": base + "/job", "expect_post": base + "/api/apply", "email": "x@example.com"},
                          {"kind": "apply", "name": "nocv", "url": base + "/job", "expect_post": base + "/api/apply", "email": "x@example.com"}]}
        res = subprocess.run(["node", str(smoke.BROWSER_SCRIPT)], input=json.dumps(spec), capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=300)
        got = {c["name"]: c for c in json.loads(res.stdout.strip().splitlines()[-1])["checks"]}
        assert got["cv"]["ok"] is True and "CV sent" in got["cv"]["detail"], got["cv"]
        assert got["nocv"]["ok"] is False, "no file on the form: the test server answers 503"
        assert b'filename="smoke-cv.pdf"' in seen[0]
    finally:
        srv.shutdown()


class _R:
    def __init__(self, status, body):
        self.status, self._body, self.headers = status, body, {}

    def json(self):
        return self._body


def test_live_api_board_job_ids_come_from_the_paginated_jobs_api(cfg):
    """3 Dec switch: with live_api the board serves D1's LIVE jobs, so a legacy URL of a job closed since the
    static snapshot must be expected to go to the list (snapshot jobs.json still listed 11493410)."""
    s = smoke.Smoke(cfg, "staging", "full", SHA)
    s.ec = dict(s.ec, live_api=True, redirect_ids_from_live_api=True)
    calls = []

    def get(url, headers=None):
        calls.append(url)
        if "/data/jobs.json" in url:
            return _R(200, {"jobs": [{"id": "11493410"}]})  # stale snapshot: must NOT be used
        if "after=p2" in url:
            return _R(200, {"jobs": [{"id": "ie:strat:3"}], "next": None})
        return _R(200, {"jobs": [{"id": "ie:strat:1"}, {"id": "ie:strat:2"}], "next": "p2"})

    s.get = get
    assert s.board_job_ids("ie") == {"1", "2", "3"}
    assert not any("/data/jobs.json" in u for u in calls) and len(calls) == 2


def test_live_api_board_job_ids_unreadable_api_is_none(cfg):
    s = smoke.Smoke(cfg, "staging", "full", SHA)
    s.ec = dict(s.ec, live_api=True, redirect_ids_from_live_api=True)
    s.get = lambda url, headers=None: _R(503, None)
    assert s.board_job_ids("ie") is None


def test_legacy_job_redirect_rules(cfg):
    """Operator 4 Dec: a legacy job URL passes on 301 -> its own page answering 200, or 301 -> /{site}/jobs/ when the
    job is not live (page 410 / 404, or closing date passed). Anything else fails."""
    jobs = {"jobs": [{"id": "111", "closing": "2026-11-01"}, {"id": "222", "closing": "2999-01-01"}]}
    pages = {"111": 200, "222": 200, "333": 410, "444": 404, "555": 200}

    def answer(u):
        if u.endswith("/ie/data/jobs.json"):
            return smoke.Resp(200, {}, json.dumps(jobs).encode())
        m = re.search(r"/ie/jobs/(\d+)/$", u)
        return smoke.Resp(pages[m.group(1)] if m else 200, {})

    s = smoke.Smoke(cfg, "production", "read_only", SHA, transport=lambda m, u, h, b: answer(u))
    base = "https://www.greenjobs.ie"
    p = lambda jid, got, st=301: s.job_redirect_problem("ie", base, jid, st, got)  # noqa: E731
    assert p("222", "/ie/jobs/222/") == ""            # live job -> its own page, 200
    assert p("555", "/ie/jobs/555/") == ""
    assert p("111", "/ie/jobs/") == ""                # closing date passed -> list
    assert p("333", "/ie/jobs/") == ""                # page 410 -> list
    assert p("444", "/ie/jobs/") == ""                # no such job (404) -> list
    assert "live job sent to the list" in p("222", "/ie/jobs/")
    assert "want 200" in p("333", "/ie/jobs/333/")    # own page but closed (410)
    assert "want 301" in p("222", "/ie/jobs/222/", 302)
    assert "neither" in p("222", "/ie/")


def _edge(cfg, old_reads):
    """A fake edge that serves the OLD build's dashboard (one extra live job) for `old_reads` reads, then the new one."""
    clock = Clock()
    mock = MockGreenJobs(cfg, clock)
    seen = {"n": 0}

    def transport(method, url, headers, body):
        resp = mock(method, url, headers, body)
        if method == "GET" and urlsplit(url).path == "/api/stats":
            seen["stats"] = True  # stats_parity reads /api/stats, then the pages: count only its dashboard reads
        if method == "GET" and urlsplit(url).path == "/ie/dashboard/" and seen.get("stats"):
            seen["n"] += 1
            if old_reads is None or seen["n"] <= old_reads:
                n = len(mock.live_ids())
                resp = smoke.Resp(200, resp.headers, resp.body.replace(f'data-stat="kpis.live">{n}<'.encode(), f'data-stat="kpis.live">{n + 1}<'.encode()))
        return resp

    s = smoke.Smoke(cfg, "staging", "full", SHA, transport=transport, secrets=dict(SECRETS), sleep=clock.sleep, clock=clock.now)
    res = s.run()
    return {c["name"]: c for c in res["checks"]}, clock


def test_stats_parity_retries_while_the_edge_still_serves_the_old_build(cfg):
    by, clock = _edge(cfg, old_reads=2)  # stats_parity attempts 1-2 see the old build, attempt 3 the new one
    c = by["stats_parity[ie]"]
    assert c["status"] == "pass", c
    assert c["detail"].startswith("attempt 1: differs, attempt 2: differs, attempt 3: pass;"), c


def test_stats_parity_fails_after_3_attempts_on_a_stale_edge(cfg):
    by, _ = _edge(cfg, old_reads=None)
    c = by["stats_parity[ie]"]
    assert c["status"] == "fail" and c["detail"].startswith("attempt 1: differs, attempt 2: differs, attempt 3: differs;"), c
    assert "kpis.live" in c["detail"]
    assert smoke.STATS_PARITY_ATTEMPTS == 3 and smoke.STATS_PARITY_WAIT_S == 20


def test_admin_list_concurrency_hits_both_boards_x5(cfg):
    _, by, mock, _ = run(cfg)
    assert by["admin_list_concurrency"]["status"] == "pass", by["admin_list_concurrency"]
    assert sorted(set(mock.list_calls)) == ["greenjobs-stg-ie.pages.dev", "greenjobs-stg-uk.pages.dev"]
    assert len(mock.list_calls) == 10


def test_admin_list_concurrency_fails_on_any_500(cfg):
    _, by, _, _ = run(cfg, list_status=500)
    assert by["admin_list_concurrency"]["status"] == "fail" and "not 200" in by["admin_list_concurrency"]["detail"]


# ── RCA C-4: what the browser sign-in check accepts ─────────────────────────────

SENT = ("If we can deliver to that address, an email from GreenJobs is on its way: your sign-in link if it has a GreenJobs "
        "account (it works once, for 15 minutes), or what to do next if not. Nothing within 5 minutes? Check your spam.")
THROTTLED = "That address already asked for an email from GreenJobs within the last hour, so we did not send another one now."
THROTTLED_DAY = ("That address already asked for several emails from GreenJobs in the last 24 hours, so we did not send "
                 "another one.")
REGISTERED = "If we can deliver to that address, an email from GreenJobs is on its way: the link that creates your account."
NOTE = '<p class="note" role="status">{}</p>'
ERROR = '<h1>Not done</h1><p class="lede" role="alert">{}</p>'


@pytest.fixture(scope="module")
def sign_in_results():
    """The real browser_smoke.mjs in Chromium against a local copy of the Worker's sign-in flow: a plain form whose
    POST answers 303 to ?m=<key> (sent, throttled and throttled_day alike) or an error page with its own status."""
    import shutil
    import subprocess
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    if not shutil.which("node"):
        pytest.fail("node is required for the browser smoke")
    cases = {  # name -> (POST status, page after it)
        "sent": (303, NOTE.format(SENT)),
        "slow": (303, NOTE.format(SENT)),
        "throttled": (303, NOTE.format(THROTTLED)),
        "throttled_day": (303, NOTE.format(THROTTLED_DAY)),
        "no_note": (303, ""),
        "other_note": (303, NOTE.format(REGISTERED)),
        "s429": (429, ERROR.format("Too many requests. Please wait ten minutes and try again.")),
        "s500": (500, "Internal Server Error"),
        "s503": (503, ERROR.format("Sign-in is not available right now. Please try again later.")),
        "s500_sent": (500, NOTE.format(SENT)),
        "s403": (403, ERROR.format("This form must be sent from the GreenJobs site.")),
        "unsent": (400, ERROR.format("Your request has not been sent yet. Your details are still here: please press the button again.")),
    }
    nav = "<nav>" + "GreenJobs navigation and search. " * 30 + "</nav>"  # the note is far beyond the first 400 characters

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet test server
            return

        def page(self, code, body):
            data = f"<!doctype html><html><body>{nav}{body}</body></html>".encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path, _, q = self.path.partition("?")
            case = path.split("/")[1]
            form = f'<form method="post" action="/{case}/account/sign-in"><input name="email"><button type="submit">Send</button></form>'
            if case == "slow" and q:
                time.sleep(2)
            self.page(200, (cases[case][1] if q else "") + form)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            case = self.path.split("/")[1]
            code, body = cases[case]
            if code != 303:
                return self.page(code, body)
            self.send_response(303)
            self.send_header("Location", f"/{case}/account/?m=x")
            self.send_header("Content-Length", "0")
            self.end_headers()

    class Srv(ThreadingHTTPServer):
        def handle_error(self, request, client_address):  # Chromium drops keep-alive sockets on exit
            return

    srv = Srv(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        tasks = [{"kind": "account_signin", "name": n, "url": f"{base}/{n}/account/", "email": "x@example.com"} for n in cases]
        res = subprocess.run(["node", str(smoke.BROWSER_SCRIPT)], input=json.dumps({"tasks": tasks}), capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=300)
        return {c["name"]: c for c in json.loads(res.stdout.strip().splitlines()[-1])["checks"]}
    finally:
        srv.shutdown()


@pytest.mark.parametrize("case", ["sent", "slow"])
def test_browser_sign_in_passes_on_the_link_sent_screen(sign_in_results, case):
    c = sign_in_results[case]
    assert c["ok"] is True and "303" in c["detail"], c


@pytest.mark.parametrize("case, status", [("throttled", 303), ("throttled_day", 303), ("s429", 429)])
def test_browser_sign_in_over_the_mail_cap_is_not_a_success_and_says_why(sign_in_results, case, status):
    c = sign_in_results[case]
    assert c["ok"] is False and "RATE LIMITED" in c["detail"] and str(status) in c["detail"], c


@pytest.mark.parametrize("case, status", [("s500", 500), ("s503", 503), ("s500_sent", 500), ("s403", 403), ("no_note", 303),
                                          ("other_note", 303)])
def test_browser_sign_in_fails_on_an_error_or_without_the_link_sent_screen(sign_in_results, case, status):
    c = sign_in_results[case]
    assert c["ok"] is False and "RATE LIMITED" not in c["detail"] and str(status) in c["detail"], c


def test_the_sign_in_texts_the_browser_check_reads_are_the_workers():
    """The phrases in browser_smoke.mjs are the Worker's own: a reworded screen fails here, not on staging."""
    src = (ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/routes.js").read_text(encoding="utf-8")
    js = smoke.BROWSER_SCRIPT.read_text(encoding="utf-8")
    for phrase in ("your sign-in link if it has a GreenJobs account", "That address already asked for"):
        assert phrase in src and phrase in js, phrase


def test_browser_sign_in_names_a_form_that_came_back_unsent(sign_in_results):
    c = sign_in_results["unsent"]
    assert c["ok"] is False and "came back unsent" in c["detail"] and "400" in c["detail"], c
