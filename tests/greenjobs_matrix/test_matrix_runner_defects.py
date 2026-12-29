"""Offline regression tests for the matrix runner defects of staging run 49539347471 (no network).

KeyError 'sub' crash, anonymous admin probes sent with the service token, Playwright cookie fields, sign-in link
429 per-address cap, J2-APPS-002 no-CV fixture, J3-SEARCH-001 recompute missing the description.
"""

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[2]
        / "execution"
        / "gtm_client_workflows"
        / "greenjobs_redesign"
    ),
)
import matrix_run as mr  # noqa: E402
import matrix_signin as ms  # noqa: E402


def case(cid):
    return next(c for c in mr.load_cases() if c["id"] == cid)


def ctx(transport, site="ie"):
    net = ms.Net(
        {"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"},
        {"b.example"},
        0,
        transport,
    )
    return ms.Ctx("staging-gj", site, "https://b.example", net, "mxs-test", Path("."))


# ---------------------------------------------------------------- 1. KeyError 'sub'


def test_signin_checks_carry_sub():
    r = ms.Rec()
    r.check("x", True)
    assert r.checks[0]["sub"] is None and set(r.checks[0]) >= {
        "sub",
        "name",
        "ok",
        "detail",
    }


def test_build_html_survives_checks_without_sub():
    c = case("J1-LIST-001")
    row = mr.static_row(c, "ie", "staging-gj", "FAIL", "r")
    row["evidence"]["checks"] = [
        {"name": "n", "ok": False, "detail": "d"}
    ]  # the pre-fix signin shape
    row["evidence"]["errors"] = [{"error": "e"}]
    meta = {"env": "staging-gj", "needs": "live_signin", "sites": ["ie"], "date": "2026-12-15", "run_id": None,
            "started_at": "2026-12-15T00:00:00+00:00", "finished_at": "2026-12-15T00:01:00+00:00", "ua": "x",
            "browser": None, "blocked_writes": 0, "blocked_analytics": 0, "guard_selftest": {}, "navigations": 0,
            "http_requests": 0, "idle_timeouts": 0, "access_service_token": False, "hosts": {}, "data": {},
            "source": "t", "budgets": mr.BUDGET, "gap_s": 1.0, "cases_sha256": "0"}
    doc = {
        "meta": meta,
        "summary": mr.summarize([row], [c], ["ie"]),
        "rows": [row],
    }
    try:
        out = mr.build_html(doc, [c])
    except KeyError as e:  # pragma: no cover - the regression itself
        pytest.fail(f"build_html crashed on a sub-less check: {e!r}")
    assert "J1-LIST-001" in out


def test_normalize_row_fills_sub_and_keeps_verdict():
    c = case("J1-LIST-001")
    row = mr.static_row(c, "ie", "staging-gj", "PASS", "ok")
    row["evidence"]["checks"] = [{"name": "n", "ok": 1}]
    out = mr.normalize_row(row, c, "ie", "staging-gj")
    assert out["status"] == "PASS" and out["evidence"]["checks"][0]["sub"] is None
    assert out["evidence"]["checks"][0]["ok"] is True


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "x",
        {"status": "MAYBE"},
        {
            "status": "PASS",
            "case_id": "a",
            "site": "ie",
            "reason": "",
            "evidence": None,
        },
    ],
)
def test_malformed_row_becomes_blocked_not_a_crash(bad):
    c = case("J1-LIST-001")
    out = mr.normalize_row(bad, c, "ie", "staging-gj")
    assert out["status"] == "BLOCKED" and "malformed row" in out["reason"]


def test_run_one_keyerror_inside_a_check_is_blocked_not_mislabelled(monkeypatch):
    def boom(rec):
        return {}["sub"]

    monkeypatch.setitem(ms.CI, "CI-TEST-BOOM", boom)
    c = dict(case(next(k for k in ms.CI if k != "CI-TEST-BOOM")), id="CI-TEST-BOOM")
    row = ms.run_one(c, "-", "staging-gj", None)
    assert row["status"] == "BLOCKED" and row["reason"].startswith(
        "check crashed: KeyError"
    )


def test_run_one_unknown_id_is_blocked():
    c = dict(case(next(iter(ms.CI))), id="CI-NOPE-999")
    row = ms.run_one(c, "-", "staging-gj", None)
    assert row["status"] == "BLOCKED" and "no implementation" in row["reason"]


# ---------------------------------------------------------------- 2. anonymous admin probes


def tr(status, foreign=None, hops=None, anon=True):
    hops = (
        hops
        if hops is not None
        else [{"status": status, "url": "https://w.example/admin/"}]
    )
    return {
        "status": status,
        "foreign": foreign,
        "hops": hops,
        "error": None,
        "anon": anon,
    }


ACCESS = "team.cloudflareaccess.com"


@pytest.mark.parametrize(
    "t,ok",
    [
        (tr(302, ACCESS), True),
        (tr(401), True),
        (tr(403), True),
        (tr(200), False),  # data served to a stranger
        (tr(405), False),  # the Worker was reached
        (tr(500), False),
        (tr(502), False),
        (tr(302, "evil.example"), False),  # redirect elsewhere
        (
            tr(403, hops=[{"status": 200, "url": "u"}, {"status": 403, "url": "u"}]),
            False,
        ),  # 200 in the chain
    ],
)
def test_refusal_ok_exact(t, ok):
    assert mr.refusal_ok(t) is ok


class FakeRun:
    def __init__(self):
        self.checks, self.errors = [], []

    def check(self, name, ok, detail="", url=None):
        self.checks.append((name, bool(ok)))
        return bool(ok)

    def error(self, msg):
        self.errors.append(msg)


def test_refused_200_still_fails():
    run = FakeRun()
    mr.Runner.refused(None, run, tr(200), "admin")
    assert run.checks == [("admin refused anonymously", False)]


def test_refused_access_redirect_passes():
    run = FakeRun()
    mr.Runner.refused(None, run, tr(302, ACCESS), "admin")
    assert run.checks == [("admin refused anonymously", True)]


def test_refused_non_anonymous_probe_is_blocked_not_passed():
    run = FakeRun()
    mr.Runner.refused(None, run, tr(302, ACCESS, anon=False), "admin")
    assert run.checks == [] and "not sent anonymously" in run.errors[0]


def test_refused_mid_chain_network_error_is_blocked_not_failed():
    run = FakeRun()
    t = tr(None, hops=[{"status": 302, "url": "u"}])
    t["error"] = "read timeout"
    mr.Runner.refused(None, run, t, "admin")
    assert run.checks == [] and "read timeout" in run.errors[0]


def test_refused_network_error_after_a_200_still_fails():
    run = FakeRun()
    t = tr(None, hops=[{"status": 200, "url": "u"}])
    t["error"] = "read timeout"
    mr.Runner.refused(None, run, t, "admin")
    assert run.checks == [("admin refused anonymously", False)]


class _R:
    status_code, headers, content, text, url = (
        302,
        {"Location": "https://team.cloudflareaccess.com/x"},
        b"",
        "",
        "",
    )


def test_http_anon_sends_no_service_token_and_no_session():
    http = mr.Http(
        mr.Pacer(1.0),
        {"CF-Access-Client-Id": "id", "CF-Access-Client-Secret": "s"},
        {"w.example"},
    )
    http.pacer.gap = 0
    seen = {}

    class Req:
        def request(self, method, url, headers=None, **kw):
            seen["stateless"] = dict(headers)
            return _R()

    class Sess:
        cookies = type("C", (), {"clear": lambda self: None})()

        def request(self, method, url, headers=None, **kw):
            seen["session"] = dict(headers)
            return _R()

    http.requests, http.s = Req(), Sess()
    http.get("https://w.example/admin/", anon=True)
    assert "session" not in seen and not any(
        k.lower().startswith("cf-access") for k in seen["stateless"]
    )
    http.get("https://w.example/admin/")  # the non-anon path still authenticates
    assert seen["session"].get("CF-Access-Client-Id") == "id"


def test_trace_marks_anon():
    http = mr.Http(mr.Pacer(1.0))
    http.pacer.gap = 0
    http.get = lambda url, **kw: _R()
    t = http.trace("https://w.example/admin/", {"w.example"}, anon=True)
    assert t["anon"] is True and mr.refusal_ok(t)
    assert http.trace("https://w.example/admin/", {"w.example"})["anon"] is False


# ---------------------------------------------------------------- stored copies (B-5): a copy is not evidence


class _Page:
    """A page whose navigation answers with `render`; `late` = the marker of a fetch made after the last settle."""

    url = "https://w.example/ie/jobs/"

    def __init__(self, on_response, render, late=None):
        self.on_response, self.render, self.late = on_response, render, late

    def _answer(self, mark):
        r = type("R", (), {"status": 200, "url": self.url, "headers": {"x-gj-render": mark} if mark else {}})()
        self.on_response(r)
        return r

    def goto(self, url, **kw):
        return self._answer(self.render)

    def click_then_fetch(self):
        self._answer(self.late)

    def wait_for_load_state(self, *a, **kw):
        pass

    wait_for_timeout = wait_for_load_state


def _row_for(render, how):
    """One live_ro row whose only read is answered with x-gj-render: `render`, over HTTP or in the browser."""
    r = mr.Runner.__new__(mr.Runner)
    r.args, r.cfgs, r.br = type("A", (), {"env": "live"})(), {"ie": None}, None
    if how == "http":
        r.http = mr.Http(mr.Pacer(1.0))
        r.http.pacer.gap = 0
        headers = {"X-GJ-Render": render} if render else {}
        r.http.s.request = lambda *a, **kw: type("R", (), {"status_code": 200, "headers": headers, "content": b""})()

        def read(run):
            run.check("answers 200", r.http.get(_Page.url).status_code == 200)
    else:
        br = r.br = mr.Browser.__new__(mr.Browser)
        br.stored, br.PWTimeout, br.meta = ["left by the case before"], TimeoutError, {"navigations": 0, "idle_timeouts": 0}
        br.pacer = type("P", (), {"wait": lambda self: None})()
        pg = _Page(br._note_stored, render if how == "page" else "worker", render)
        br.pages = {"laptop": (None, pg, [])}

        def read(run):
            page, status = r.nav(run, "laptop", _Page.url)
            if how == "click":
                page.click_then_fetch()

    def case_fn(run, cfg):
        with run.sub("www"):
            read(run)

    r.c_X_1 = case_fn
    c = {**mr.load_cases()[0], "id": "X-1", "sites": ["ie"]}
    return r.run_case(c, "ie")


@pytest.mark.parametrize("how", ["http", "page", "click"])
@pytest.mark.parametrize("render", mr.STORED_RENDERS)
def test_a_stored_copy_blocks_the_row(render, how):
    row = _row_for(render, how)
    assert row["status"] == "BLOCKED" and "stored copy" in row["reason"] and render in row["reason"], row["reason"]


@pytest.mark.parametrize("how", ["http", "page", "click"])
@pytest.mark.parametrize("render", ["worker", "static-stamped", ""])
def test_a_fresh_answer_still_passes(render, how):
    row = _row_for(render, how)
    assert row["status"] == "PASS", row["reason"]


def test_the_job_list_read_from_a_stored_copy_is_never_kept():
    r = mr.Runner.__new__(mr.Runner)
    r.meta, r._data, r.http = {"data": {}}, {}, mr.Http(mr.Pacer(1.0))
    r.http.pacer.gap = 0
    r.http.s.request = lambda *a, **kw: type("R", (), {"status_code": 200, "headers": {"x-gj-render": "stale-copy"}, "content": b""})()
    with pytest.raises(mr.StoredCopy):
        r.data(mr.SiteCfg("ie", "https://b.example", None, "https://b.example", {"b.example"}))
    assert r._data == {}


def test_every_page_the_browser_opens_reports_its_answers():
    """The listener is what sees a click's own page load; without it only a goto is checked."""
    heard = {}
    pg = type("Pg", (), {"set_default_timeout": lambda s, t: None, "on": lambda s, ev, fn: heard.update({ev: fn}),
                         "evaluate": lambda s, js: "blocked"})()
    ctx = type("Cx", (), {"route": lambda s, *a: None, "new_page": lambda s: pg})()
    br = mr.Browser.__new__(mr.Browser)
    br.b, br.pages, br.stored = type("B", (), {"new_context": lambda s, **kw: ctx})(), {}, []
    br._guard_selftest = lambda *a: None
    br.page("laptop")
    heard["response"](type("R", (), {"headers": {"x-gj-render": "stale-copy"}, "url": "https://w.example/"})())
    with pytest.raises(mr.StoredCopy):
        br.assert_fresh()


def test_browser_anon_device_resolves():
    assert mr.ANON_SUFFIX == "-anon" and mr.MAX_CONTEXTS == 3 and "laptop" in mr.DEVICES


# ---------------------------------------------------------------- 3. Playwright cookie fields


def test_pw_cookie_uses_origin_root_and_playwright_casing():
    ck = ms.pw_cookie(
        "https://b.example/employer/?x=1", "__Host-gj_acct=abc; Path=/; Secure"
    )
    assert ck == {
        "name": "__Host-gj_acct",
        "value": "abc",
        "url": "https://b.example/",
        "secure": True,
        "httpOnly": True,
        "sameSite": "Lax",
    }
    assert (
        "path" not in ck and "domain" not in ck
    )  # url-form: Playwright derives host-only + Path=/


@pytest.mark.parametrize(
    "url,cookie",
    [
        ("http://b.example/", "a=b"),
        ("https://b.example/", "=b"),
        ("https://b.example/", ""),
    ],
)
def test_pw_cookie_refuses_bad_input(url, cookie):
    with pytest.raises(ms.Blocked):
        ms.pw_cookie(url, cookie)


# ---------------------------------------------------------------- 4. sign-in link 429


class Board:
    """smoke-link answers per address: {email: [status, status, ...]} consumed in order; default 201."""

    def __init__(self, plan, retry_after=None):
        self.plan, self.ra, self.links = (
            {k: list(v) for k, v in plan.items()},
            retry_after,
            {},
        )

    def __call__(self, m, u, h, b):
        if u.endswith("/api/admin/jobs?limit=1&offset=0&q=&status=&employer="):
            return ms.Resp(200, {}, json.dumps({"jobs": []}))
        if u.endswith("/api/admin/accounts/smoke-link"):
            em = json.loads(b)["email"]
            self.links[em] = self.links.get(em, 0) + 1
            st = self.plan.get(em, [201]).pop(0) if self.plan.get(em) else 201
            if st == 201:
                return ms.Resp(201, {}, json.dumps({"token": "tok"}))
            hd = (
                {"retry-after": str(self.ra)}
                if (st == 429 and self.ra is not None)
                else {}
            )
            return ms.Resp(st, hd, '{"error":"x"}')
        if u.endswith("/account/verify"):
            return ms.Resp(200, {"set-cookie": "__Host-gj_acct=abc; Path=/"}, "{}")
        if u.endswith("/account/"):
            return ms.Resp(200, {}, json.dumps({"csrf": "c"}))
        return ms.Resp(200, {}, "{}")


def test_candidate_pool_prefers_the_per_site_matrix_account():
    assert ms.candidate_pool("uk") == [ms.cand_email("uk"), ms.SMOKE_ACCOUNT]
    assert ms.cand_email("ie") != ms.cand_email("uk") and ms.cand_email("ie").endswith(
        "@example.com"
    )


def test_session_any_falls_over_from_capped_to_next():
    pool = ms.candidate_pool("ie")
    b = Board({pool[0]: [429]})
    used, s = ctx(b).session_any(pool)
    assert used == pool[1] and s["cookie"].startswith("__Host-gj_acct=")


def test_session_any_falls_over_from_unseeded_404():
    pool = ms.candidate_pool("ie")
    used, _ = ctx(Board({pool[0]: [404]})).session_any(pool)
    assert used == pool[1]


def test_session_any_does_not_fall_over_on_a_server_error():
    pool = ms.candidate_pool("ie")
    b = Board({pool[0]: [500]})
    with pytest.raises(ms.Blocked) as e:
        ctx(b).session_any(pool)
    assert "HTTP 500" in str(e.value) and b.links.get(pool[1], 0) == 0


def test_session_any_records_the_skipped_reason():
    pool = ms.candidate_pool("ie")
    notes = []
    used, _ = ctx(Board({pool[0]: [429]})).session_any(pool, notes)
    assert used == pool[1] and len(notes) == 1 and "429" in notes[0] and pool[0] not in notes[0]


def test_cached_failure_keeps_its_kind():
    pool = ms.candidate_pool("ie")
    c = ctx(Board({pool[0]: [500]}))
    with pytest.raises(ms.Blocked):
        c.session(pool[0])
    with pytest.raises(ms.Blocked) as e:
        c.session_any(pool)
    assert not isinstance(e.value, ms.AddressUnavailable)


def test_session_any_blocked_when_all_capped_without_addresses():
    pool = ms.candidate_pool("ie")
    with pytest.raises(ms.Blocked) as e:
        ctx(Board({pool[0]: [429], pool[1]: [429]})).session_any(pool)
    assert "no synthetic candidate" in str(e.value) and "@" not in str(e.value)


def test_short_retry_after_is_honoured_once(monkeypatch):
    slept = []
    monkeypatch.setattr(ms.time, "sleep", slept.append)
    em = ms.cand_email("ie")
    b = Board({em: [429, 201]}, retry_after=5)
    s = ctx(b).session(em)
    assert s["cookie"] and slept == [5.0] and b.links[em] == 2


def test_long_retry_after_is_not_waited(monkeypatch):
    slept = []
    monkeypatch.setattr(ms.time, "sleep", slept.append)
    em = ms.cand_email("ie")
    b = Board({em: [429, 201]}, retry_after=3600)
    with pytest.raises(ms.Blocked):
        ctx(b).session(em)
    assert slept == [] and b.links[em] == 1


def test_seed_sql_includes_matrix_candidates_idempotently():
    for site in ("ie", "uk"):
        sql = ms.seed_sql(site)
        assert f"'{ms.cand_email(site)}'" in sql
    assert all(
        line.startswith("INSERT OR IGNORE")
        for line in sql.splitlines()
        if "matrix-candidate" in line
    )


# ---------------------------------------------------------------- 5. J2-APPS-002 no-CV fixture


def test_apps_002_blocked_with_exact_blocker_when_no_cv_less_application(monkeypatch):
    def board(m, u, h, b):
        if "/applications" in u and "matrix:" in u or "/files/" in u:
            return ms.Resp(404, {}, '{"error":"not_found"}')
        if u.endswith("/applications"):
            return ms.Resp(
                200,
                {},
                json.dumps(
                    {"applications": [{"id": "a1", "files": [{"n": 0, "kind": "cv"}]}]}
                ),
            )
        return ms.Resp(200, {}, "{}")

    monkeypatch.setattr(
        ms,
        "_own_jobs",
        lambda c, em: (
            {"cookie": "k"},
            None,
            {"jobs": [{"id": "ie:1", "applications": 1}]},
        ),
    )
    row = ms.run_one(case("J2-APPS-002"), "ie", "staging-gj", ctx(board))
    assert (
        row["status"] == "BLOCKED"
        and "cv_required" in row["reason"]
        and "D1" in row["reason"]
    )


def test_apps_002_fails_when_no_cv_application_renders_an_empty_cell(monkeypatch):
    def board(m, u, h, b):
        if "matrix:" in u or "/files/" in u:
            return ms.Resp(404, {}, "{}")
        if u.endswith("/applications"):
            return ms.Resp(
                200, {}, json.dumps({"applications": [{"id": "a1", "files": []}]})
            )
        if "/employer/applications/?job=" in u:
            return ms.Resp(200, {}, "<table><tr><td>Name</td><td></td></tr></table>")
        return ms.Resp(200, {}, "{}")

    monkeypatch.setattr(
        ms,
        "_own_jobs",
        lambda c, em: ({"cookie": "k"}, None, {"jobs": [{"id": "ie:1"}]}),
    )
    row = ms.run_one(case("J2-APPS-002"), "ie", "staging-gj", ctx(board))
    assert row["status"] == "FAIL"


# ---------------------------------------------------------------- 6. J3-SEARCH-001 recompute (app rule)


JOBS = [
    {
        "id": "1",
        "title": "Project Officer",
        "employer": "Acme",
        "location": "Cork",
        "regions": ["Munster"],
        "sectors": ["Ecology"],
        "type": "Full-time",
        "summary": None,
        "text": "You will run peatland restoration surveys.",
    },
    {
        "id": "2",
        "title": "Senior Engineer",
        "employer": "Wind Co",
        "location": "Dublin",
        "regions": ["Leinster"],
        "sectors": ["Wind energy"],
        "type": "Full-time",
        "summary": "Turbines",
        "text": "Offshore.",
    },
]


def test_description_only_match_is_counted():
    assert [j["id"] for j in mr.recompute(JOBS, q="peatland")] == ["1"]
    assert [j["id"] for j in mr.recompute(JOBS, q="Peatland   RESTORATION")] == ["1"]


@pytest.mark.parametrize(
    "q",
    [
        "<script>alert(1)</script>",
        "' OR 1=1 --",
        "zzqxj nomatchprobe",
        "peatland zzqxj",
    ],
)
def test_hostile_or_non_matching_query_recomputes_to_zero(q):
    assert mr.recompute(JOBS, q=q) == []


def test_matches_q_is_the_app_rule():
    # board.js applyFilters: every whitespace word is a substring; no stopwords dropped, no accent folding
    assert mr.matches_q(JOBS[1], "") and mr.matches_q(JOBS[1], None)
    assert not mr.matches_q(JOBS[1], "the engineer")
    assert mr.matches_q({"title": "Café Verde"}, "café") and not mr.matches_q(
        {"title": "Café Verde"}, "cafe"
    )


def test_fetch_jobs_requests_descriptions():
    src = (Path(mr.__file__)).read_text(encoding="utf-8")
    assert '"text": "0"' not in src and "'text': '0'" not in src


def test_closed_slugs_maps_admin_ids_to_page_slugs_for_one_site_only():
    rows = [{"id": "ie:strat:42"}, {"id": "ie:gj:0a1b-2c"}, {"id": "uk:strat:7"}, {"id": "ie:other:1"},
            {"id": "ie:gj:../x"}, {}, None]
    assert mr.closed_slugs(rows, "ie") == ["42", "gj-0a1b-2c"]
    assert mr.closed_slugs([], "ie") == [] and mr.closed_slugs(None, "uk") == []


def test_closed_slugs_covers_every_source_the_worker_serves_a_page_for():
    # J3-SEARCH-003 (run 50099600852, ie): the admin list answered 5 closed rows but 0 were tried, because feed
    # jobs ('ie:gaia:N', ...) were skipped although board.js SLUG_RE serves '/ie/jobs/gaia-N/'.
    rows = [{"id": "ie:gaia:9"}, {"id": "ie:broadbean:a-1"}, {"id": "ie:idibu:2"}, {"id": "ie:logicmelon:3"}]
    assert mr.closed_slugs(rows, "ie") == ["gaia-9", "broadbean-a-1", "idibu-2", "logicmelon-3"]
    worker = (Path(mr.__file__).parent / "platform_worker" / "src" / "routes" / "board.js").read_text(encoding="utf-8")
    m = re.search(r"const SLUG_RE = /\^\(\?:\\d\{1,20\}\|\(([a-z|]+)\)-", worker)
    assert m and set(m.group(1).split("|")) | {"strat"} == set(mr.PAGE_SOURCES)


def test_closed_job_probe_bypasses_the_worker_edge_cache():
    src = Path(mr.__file__).read_text(encoding="utf-8")
    body = src[src.index("def c_J3_SEARCH_003"):src.index("def c_J3_SEARCH_004")]
    assert "/jobs/{slug}/{bust}" in body and "limit=50&offset={off}&status=closed" in body


def _worker_slug_re():
    worker = (Path(mr.__file__).parent / "platform_worker" / "src" / "routes" / "board.js").read_text(encoding="utf-8")
    m = re.search(r"const SLUG_RE = /(.+?)/;", worker)
    assert m, "board.js SLUG_RE not found"
    return re.compile(m.group(1))


def test_closed_slugs_only_returns_slugs_the_worker_can_serve():
    # J3-SEARCH-003 (run 50313859244): every admin-listed closed id probed answered 404 (10 ie, 15 uk). The old
    # '[A-Za-z0-9-]+' ref check accepted refs board.js SLUG_RE refuses (idOfSlug -> null -> 404 for any status):
    # a non-digit strat ref (the importer's closed stub 'strat:no-job-id'), a strat ref over 20 digits, a ref over
    # 64 characters. None of those can ever answer 410, so none may be chosen as the closed-job fixture.
    uuid = "87fd169a-cd10-4dbb-86bd-d9fb50554f66"
    rows = [{"id": "ie:gj:" + "a" * 65}, {"id": "ie:strat:no-job-id"}, {"id": "ie:strat:abc-1"},
            {"id": "ie:strat:" + "1" * 21}, {"id": "ie:gaia:" + "9" * 65}, {"id": f"uk:gj:{uuid}"},
            {"id": f"ie:gj:{uuid}"}, {"id": "ie:strat:123"}, {"id": "ie:gaia:" + "9" * 64}]
    assert mr.closed_slugs(rows, "ie") == [f"gj-{uuid}", "123", "gaia-" + "9" * 64]
    slug_re = _worker_slug_re()
    for slug in mr.closed_slugs(rows, "ie"):
        assert slug_re.fullmatch(slug), slug


def test_closed_slugs_agrees_with_worker_slug_re():
    # Drift guard: for every id shape, closed_slugs returns a slug exactly when board.js SLUG_RE would serve it.
    slug_re = _worker_slug_re()
    refs = ["1", "1" * 20, "1" * 21, "a", "a" * 64, "a" * 65, "a-1", "-", "no-job-id", "x_y", "a.b", ""]
    for src in mr.PAGE_SOURCES:
        for ref in refs:
            got = mr.closed_slugs([{"id": f"ie:{src}:{ref}"}], "ie")
            slug = ref if src == "strat" else f"{src}-{ref}"
            assert got == ([slug] if slug_re.fullmatch(slug) else []), (src, ref, got)


def test_closed_job_lookup_is_bounded_and_records_probed_slugs():
    src = Path(mr.__file__).read_text(encoding="utf-8")
    body = src[src.index("def c_J3_SEARCH_003"):src.index("def c_J3_SEARCH_004")]
    assert "range(0, 50 * CLOSED_PAGES, 50)" in body and "CLOSED_PROBES" in body
    assert "admin slugs probed {probed}" in body
    assert 1 <= mr.CLOSED_PAGES <= 5 and 1 <= mr.CLOSED_PROBES <= 25
    # the 410 and no-apply-form assertions stay as they were
    assert 'expect=410, label="closed job"' in body and '"closed job shows no apply form"' in body
