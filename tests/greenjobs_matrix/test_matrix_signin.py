"""Offline tests for matrix_signin (no network): Access wall -> BLOCKED, payments -> FAIL, ci cases PASS."""

import json
import os
import signal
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


def ctx(transport):
    net = ms.Net(
        {"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"},
        {"b.example"},
        0,
        transport,
    )
    return ms.Ctx("staging-gj", "ie", "https://b.example", net, "mxs-test", Path("."))


def test_access_wall_is_blocked_with_status():
    c = ctx(lambda m, u, h, b: ms.Resp(401, {}, "<html>cloudflareaccess</html>"))
    row = ms.run_one(case("J1-LIST-001"), "ie", "staging-gj", c)
    assert row["status"] == "BLOCKED" and "401" in row["reason"]


def test_no_token_blocked():
    net = ms.Net({}, {"b.example"}, 0, lambda *a: ms.Resp(200, {}, "{}"))
    c = ms.Ctx("staging-gj", "ie", "https://b.example", net, "r", Path("."))
    assert ms.run_one(case("J1-LIST-004"), "ie", "staging-gj", c)["status"] == "BLOCKED"


def test_list_004_passes_on_empty_results():
    body = json.dumps({"jobs": [], "total": 0, "next_offset": None})
    c = ctx(lambda m, u, h, b: ms.Resp(200, {}, body))
    assert ms.run_one(case("J1-LIST-004"), "ie", "staging-gj", c)["status"] == "PASS"


def test_token_not_sent_to_foreign_host():
    net = ms.Net(
        {"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"},
        {"b.example"},
        0,
        lambda *a: ms.Resp(200, {}, "{}"),
    )
    try:
        net.call("GET", "https://evil.example/", svc=True)
    except RuntimeError:
        return
    raise AssertionError("token sent to a foreign host")


def test_signin_only_on_release_target():
    row = ms.run_one(
        case("J1-LIST-004"), "ie", "live", ctx(lambda *a: ms.Resp(200, {}, "{}"))
    )
    assert row["status"] == "BLOCKED" and "staging-gj" in row["reason"]


def test_payments_not_built_fails():
    row = ms.run_one(case("J2-JOBS-006"), "ie", "staging-gj", None)
    assert row["status"] == "FAIL" and "feature not built" in row["reason"]


def test_seed_sql_idempotent():
    s = ms.seed_sql("ie")
    assert s.count("\nINSERT OR IGNORE") == 5 and "DELETE" not in s  # 4 employers + 1 matrix candidate


def test_ci_cases_run_offline():
    for cid in ("J1-SIGNIN-013", "J6-SANITY-002"):
        assert ms.run_one(case(cid), "-", "staging-gj", None)["status"] == "PASS", cid


# --------------------------------------------------------------------------- one sign-in per (account, site)


class FakeBoard:
    """Answers the smoke-link / verify / account calls; counts smoke-link hits per email."""

    def __init__(self, link_status=201):
        self.link_status, self.links = link_status, {}

    def __call__(self, m, u, h, b):
        if u.endswith("/api/admin/jobs?limit=1&offset=0&q=&status=&employer="):
            return ms.Resp(200, {}, json.dumps({"jobs": []}))
        if u.endswith("/api/admin/accounts/smoke-link"):
            em = json.loads(b)["email"]
            self.links[em] = self.links.get(em, 0) + 1
            if self.link_status != 201:
                return ms.Resp(self.link_status, {}, '{"error":"x"}')
            return ms.Resp(201, {}, json.dumps({"token": "tok"}))
        if u.endswith("/account/verify"):
            return ms.Resp(200, {"set-cookie": "__Host-gj_acct=abc; Path=/"}, "{}")
        if u.endswith("/account/"):
            return ms.Resp(200, {}, json.dumps({"csrf": "c"}))
        return ms.Resp(200, {}, "{}")


def test_session_signs_in_once_per_account_and_reuses():
    fb = FakeBoard()
    c = ctx(fb)
    em = ms.emp_email("ie", "a")
    s1, s2 = c.session(em), c.session(em)
    assert s1 is s2 and s1["cookie"].startswith("__Host-gj_acct=")
    assert fb.links == {em: 1} and c.sign_ins == 1


def test_session_429_is_blocked_with_cap_wording_and_not_retried():
    fb = FakeBoard(429)
    c = ctx(fb)
    em = ms.emp_email("ie", "a")
    for _ in range(3):
        try:
            c.session(em)
        except ms.Blocked as e:
            msg = str(e)
        else:
            raise AssertionError("429 not blocked")
    assert "per-address cap" in msg and "@" not in msg
    assert fb.links == {em: 1}


def test_session_404_names_both_causes_without_the_address():
    c = ctx(FakeBoard(404))
    try:
        c.session(ms.emp_email("uk", "b"))
    except ms.Blocked as e:
        msg = str(e)
    else:
        raise AssertionError("404 not blocked")
    assert "not seeded" in msg and "ACCOUNT_DEBUG_HOOK" in msg and "@" not in msg


def test_sign_out_case_runs_last_and_others_reuse_one_sign_in(monkeypatch, tmp_path):
    fb = FakeBoard()
    order = []

    def fake(cid):
        def run(cx, rec):
            order.append(cid)
            cx.session(ms.emp_email(cx.site, "a"))
            rec.check("ok", True)

        return run

    ids = ["J2-SIGNIN-003", "J2-APPS-001", "J2-ISOLATION-001"]
    for cid in ids:
        monkeypatch.setitem(ms.SIGNIN, cid, fake(cid))
    real = ms.make_ctx
    monkeypatch.setattr(
        ms, "make_ctx", lambda env, site, envs, gap, out: real(env, site, envs, 0, out, fb)
    )
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "x")
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", "y")
    monkeypatch.setattr(ms.Net, "call", _no_sleep_call(ms.Net.call))
    rows = ms.run_cases([case(i) for i in ids], "staging-gj", 0, tmp_path)
    assert [r["status"] for r in rows] == ["PASS"] * 6
    assert order[-2:] == ["J2-SIGNIN-003", "J2-SIGNIN-003"]
    assert sorted(fb.links.values()) == [1, 1]  # one sign-in per (account, site)


def _no_sleep_call(orig):
    def call(self, *a, **k):
        self.gap = 0
        return orig(self, *a, **k)

    return call


def test_signed_out_session_is_not_reissued():
    fb = FakeBoard()
    c = ctx(fb)
    em = ms.emp_email("ie", "a")
    c.session(em)
    c._sess[em] = "signed out"
    try:
        c.session(em)
    except ms.Blocked:
        pass
    assert fb.links == {em: 1}


# --------------------------------------------------------------------------- staging_write (J1-POST-*), offline
class FakeWorker:
    """In-memory stand-in for the staging Worker's job routes (createJob / close / admin GET / public GET), with
    knobs to break one behaviour so each check is proven to fire."""

    BOARDS = {"ie": "https://b.example", "uk": "https://u.example"}

    WORKPLACES = {"office", "hybrid", "remote", "site", "unspecified"}  # facets.js WORKPLACES
    SECTORS = {"Solar energy", "Wind energy"}  # a slice of taxonomy.json

    def __init__(self, strip=True, close_410=True, keep_format=True, cv_limit=True, sniff=True, validate=True, leak_twin=False):
        self.jobs, self.calls, self.applications = {}, [], []
        self.strip, self.close_410, self.keep_format = strip, close_410, keep_format
        self.cv_limit, self.sniff, self.validate, self.leak_twin = cv_limit, sniff, validate, leak_twin

    def _apply(self, h, b):
        """routes/apply.js order: 415 non-multipart, 413 on Content-Length, cv_required, job lookup, 415 cv_type."""
        import re

        ct = h.get("Content-Type", "")
        if not ct.startswith("multipart/form-data"):
            return ms.Resp(415, {}, json.dumps({"error": "unsupported_media_type"}))
        if self.cv_limit and len(b) > 5 * 1024 * 1024 + 256 * 1024:
            return ms.Resp(413, {}, json.dumps({"error": "cv_too_large"}))
        boundary = ct.split("boundary=", 1)[1].encode()
        form = {}
        for part in b.split(b"--" + boundary)[1:-1]:
            head, _, val = part.strip(b"\r\n").partition(b"\r\n\r\n")
            name = re.search(rb'name="([^"]+)"', head).group(1).decode()
            form[name] = val
        if not form.get("cv"):
            return ms.Resp(400, {}, json.dumps({"error": "cv_required"}))
        if form.get("consent") != b"yes" or form.get("website"):
            return ms.Resp(400, {}, json.dumps({"error": "invalid_input"}))
        jid = form.get("job_id", b"").decode()
        if self.jobs.get(jid, {}).get("status") != "live":
            return ms.Resp(404, {}, json.dumps({"error": "job_not_found"}))
        if self.sniff and not form["cv"].startswith((b"%PDF-", b"\xd0\xcf\x11\xe0", b"PK\x03\x04")):
            return ms.Resp(415, {}, json.dumps({"error": "cv_type"}))
        self.applications.append(jid)
        return ms.Resp(201, {}, json.dumps({"ok": True}))

    def __call__(self, m, u, h, b):
        from urllib.parse import unquote, urlsplit

        self.calls.append((m, u))
        path = urlsplit(u).path
        if m == "GET" and path == "/api/admin/jobs":
            return ms.Resp(200, {}, json.dumps({"jobs": []}))
        if m == "POST" and path == "/api/apply":
            return self._apply(h, b)
        if m == "POST" and path == "/api/admin/jobs":
            body = json.loads(b)
            bad = [k for k, lo, hi in (("title", 3, 160), ("description", 20, 20000)) if not lo <= len(body.get(k) or "") <= hi]
            sectors = body.get("sectors") or []
            if not (1 <= len(sectors) <= 3 and set(sectors) <= self.SECTORS):
                bad.append("sectors")  # facets.js validatePicks
            if (body.get("workplace") or "unspecified") not in self.WORKPLACES:
                bad.append("workplace")
            if bad and self.validate:
                return ms.Resp(400, {}, json.dumps({"error": "invalid_input", "fields": bad}))
            ids = [f"{s}:gj:{h['Idempotency-Key']}" for s in body["sites"]]
            d = body["description"]
            if self.strip:
                import re

                d = re.sub(r"<script.*?</script>|<img[^>]*>| on\w+=\"[^\"]*\"| style=\"[^\"]*\"|javascript:[^\"]*", "", d)
            if not self.keep_format:
                d = d.replace("<strong>", "").replace("</strong>", "")
            for i in ids:
                self.jobs[i] = {"id": i, "status": body["status"], "description_html": d}
            return ms.Resp(201, {}, json.dumps({"id": ids[0], "ids": ids}))
        if m == "POST" and path.endswith("/close"):
            jid = unquote(path.split("/")[-2])
            self.jobs[jid]["status"] = "closed"
            return ms.Resp(200, {}, "{}")
        if m == "GET" and path.startswith("/api/admin/jobs/"):
            j = self.jobs.get(unquote(path.rsplit("/", 1)[1]))
            return ms.Resp(200, {}, json.dumps({"job": j})) if j else ms.Resp(404, {}, "{}")
        if m == "GET" and path.startswith("/api/jobs/"):
            jid = unquote(path.rsplit("/", 1)[1])
            j = self.jobs.get(jid)
            if not j and self.leak_twin:  # wrong: the job also shows on the other board
                j = next((v for k, v in self.jobs.items() if k.split(":", 1)[1] == jid.split(":", 1)[1]), None)
                if j:
                    return ms.Resp(200, {}, json.dumps(j))
            on_board = self.BOARDS[jid.split(":")[0]] == f"{urlsplit(u).scheme}://{urlsplit(u).hostname}"
            if not j or not on_board:
                return ms.Resp(404, {}, "{}")
            if j["status"] == "closed":
                return ms.Resp(410 if self.close_410 else 200, {}, json.dumps(j))
            return ms.Resp(200, {}, json.dumps(j))
        return ms.Resp(500, {}, "unexpected route")


def wctx(monkeypatch, fake):
    monkeypatch.setattr(ms, "VISIBLE_WAIT_S", 0)
    c = ctx(fake)
    c.net.hosts.add("u.example")
    monkeypatch.setattr(ms, "_boards", lambda _ctx: dict(FakeWorker.BOARDS))
    return c


def open_jobs(fake):
    return [i for i, j in fake.jobs.items() if j["status"] != "closed"]


def test_staging_write_cases_pass_on_a_correct_worker_and_close_every_job(monkeypatch):
    for cid in ("J1-POST-001", "J1-POST-002", "J1-POST-005"):
        fake = FakeWorker()
        row = ms.run_one(case(cid), "ie", "staging-gj", wctx(monkeypatch, fake))
        assert row["status"] == "PASS", (cid, row["reason"])
        assert fake.jobs and not open_jobs(fake), cid  # every synthetic job closed again


def test_post_001_fails_when_formatting_is_lost(monkeypatch):
    fake = FakeWorker(keep_format=False)
    row = ms.run_one(case("J1-POST-001"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "<strong>" in row["reason"]
    assert not open_jobs(fake)


def test_post_005_fails_when_hostile_html_survives(monkeypatch):
    fake = FakeWorker(strip=False)
    row = ms.run_one(case("J1-POST-005"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "stripped" in row["reason"]
    assert not open_jobs(fake)


def test_post_004_close_checks_then_blocked_on_staff_only_reopen(monkeypatch):
    fake = FakeWorker()
    row = ms.run_one(case("J1-POST-004"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "BLOCKED" and "staff only" in row["reason"]
    assert not open_jobs(fake)
    bad = FakeWorker(close_410=False)
    row = ms.run_one(case("J1-POST-004"), "ie", "staging-gj", wctx(monkeypatch, bad))
    assert row["status"] == "FAIL" and "410" in row["reason"]


def test_staging_write_refuses_a_real_site_and_blocks_unimplemented_cases(monkeypatch):
    fake = FakeWorker()
    row = ms.run_one(case("J1-POST-001"), "ie", "prod", wctx(monkeypatch, fake))
    assert row["status"] == "BLOCKED" and "staging-gj only" in row["reason"] and not fake.calls
    other = next(
        c for c in mr.load_cases()
        if c["needs"] == "staging_write" and c["id"] not in ms.WRITE and c["matrix_status"] != "NOT-BUILT"
    )
    row = ms.run_one(other, "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "BLOCKED" and "no staging_write runner" in row["reason"]
    nb = next((c for c in mr.load_cases() if c["needs"] == "staging_write" and c["matrix_status"] == "NOT-BUILT"), None)
    if nb:
        row = ms.run_one(nb, "ie", "staging-gj", wctx(monkeypatch, fake))
        assert row["status"] == "FAIL" and "not built" in row["reason"]


def test_staging_write_without_service_token_is_blocked(monkeypatch):
    fake = FakeWorker()
    c = wctx(monkeypatch, fake)
    c.net.access = {}
    row = ms.run_one(case("J1-POST-001"), "ie", "staging-gj", c)
    assert row["status"] == "BLOCKED" and not fake.jobs


def test_close_selected_sends_a_body_the_worker_accepts():
    """15 Dec fix: close_selected used workplace "onsite" and no sectors, which validatePicks refuses with 400."""
    fake = FakeWorker()
    rec = ms.Rec()
    ms.close_selected(ctx(fake), rec)
    assert not rec.failed, rec.__dict__
    assert fake.jobs and not open_jobs(fake)


def test_fake_worker_refuses_the_old_close_selected_body():
    """The fake really applies the picks rule: the pre-fix body (onsite, no sectors) is refused 400 naming both."""
    fake = FakeWorker()
    old = {"title": "matrix close", "description": "x" * 30, "sites": ["ie"], "workplace": "onsite", "status": "draft"}
    r = fake("POST", "https://b.example/api/admin/jobs", {"Idempotency-Key": "k"}, json.dumps(old).encode())
    assert r.status == 400 and set(json.loads(r.text)["fields"]) >= {"sectors", "workplace"}


def test_neg_003_passes_on_a_correct_worker_and_stores_nothing(monkeypatch):
    for site in ("ie", "uk"):
        fake = FakeWorker()
        c = wctx(monkeypatch, fake)
        c.site, c.board = site, FakeWorker.BOARDS[site]
        row = ms.run_one(case("J5-NEG-003"), site, "staging-gj", c)
        assert row["status"] == "PASS", (site, row["reason"])
        assert fake.applications == [] and fake.jobs and not open_jobs(fake)


def test_neg_003_fails_when_oversize_is_accepted(monkeypatch):
    fake = FakeWorker(cv_limit=False)
    row = ms.run_one(case("J5-NEG-003"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "413" in row["reason"] and not open_jobs(fake)


def test_neg_003_fails_when_wrong_type_is_accepted(monkeypatch):
    fake = FakeWorker(sniff=False)
    row = ms.run_one(case("J5-NEG-003"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "415" in row["reason"] and not open_jobs(fake)


def test_neg_003_refused_off_staging_with_no_calls(monkeypatch):
    fake = FakeWorker()
    row = ms.run_one(case("J5-NEG-003"), "ie", "live", wctx(monkeypatch, fake))
    assert row["status"] == "BLOCKED" and fake.calls == []


def test_post_002_fails_when_the_job_also_shows_on_the_other_board(monkeypatch):
    fake = FakeWorker(leak_twin=True)
    row = ms.run_one(case("J1-POST-002"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "twin" in row["reason"] and not open_jobs(fake)


def test_post_005_fails_when_invalid_input_is_accepted(monkeypatch):
    fake = FakeWorker(validate=False)
    row = ms.run_one(case("J1-POST-005"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "FAIL" and "refused 400" in row["reason"]


# --------------------------------------------------------------------------- J6-SANITY-001 picker + apply cases


class FakeApply(FakeWorker):
    """FakeWorker plus the apply behaviours the new cases assert: dry-run receipt, duplicate answer, per-IP rate
    limit, header-injection refusal, the employer's applicants page, and apply_mode on the public job detail."""

    def __init__(self, dedupe=True, limit=5, escape=True, refuse_headers=True, modes=None, own_job=True, **kw):
        super().__init__(**kw)
        self.dedupe, self.limit, self.escape, self.refuse_headers = dedupe, limit, escape, refuse_headers
        self.modes, self.counted, self.rows, self.applied_to = modes or {}, 0, {}, []
        if own_job:
            self.jobs["ie:gj:own"] = {"id": "ie:gj:own", "status": "live", "apply_mode": "email", "employer_id": "e1"}

    def _apply(self, h, b):
        import html as _html
        import re

        boundary = h["Content-Type"].split("boundary=", 1)[1].encode()
        form = {}
        for part in b.split(b"--" + boundary)[1:-1]:
            head, _, val = part[2:-2].partition(b"\r\n\r\n")
            form[re.search(rb'name="([^"]+)"', head).group(1).decode()] = val
        if len(form.get("cv", b"")) > 5 * 1024 * 1024:
            return ms.Resp(413, {}, json.dumps({"error": "cv_too_large"}))
        self.counted += 1
        if self.limit and self.counted > self.limit:
            return ms.Resp(429, {"Retry-After": "600"}, json.dumps({"error": "rate_limited"}))
        name, email = form["name"].decode(), form["email"].decode()
        if self.refuse_headers and ("\r" in name or "\n" in name):
            return ms.Resp(400, {}, json.dumps({"error": "invalid_input"}))
        jid = form["job_id"].decode()
        if self.jobs.get(jid, {}).get("status") != "live":
            return ms.Resp(404, {}, json.dumps({"error": "job_not_found"}))
        self.applied_to.append(jid)
        if self.dedupe and (jid, email) in self.rows:
            return ms.Resp(200, {}, json.dumps({"ok": True, "status": "already_received"}))
        self.rows[(jid, email)] = _html.escape(name) if self.escape else name
        return ms.Resp(201, {}, json.dumps({"ok": True, "status": "received", "delivery": "dry_run"}))

    def __call__(self, m, u, h, b):
        from urllib.parse import unquote, urlsplit

        path = urlsplit(u).path
        if path.endswith("/api/admin/accounts/smoke-link"):
            return ms.Resp(201, {}, json.dumps({"token": "tok"}))
        if path.endswith("/account/verify"):
            return ms.Resp(200, {"set-cookie": "__Host-gj_acct=abc; Path=/"}, "{}")
        if path.endswith("/account/"):
            return ms.Resp(200, {}, json.dumps({"csrf": "c"}))
        if path == "/api/employer/jobs":
            # the real Worker's listOwn page shape (employer.js): {next_offset, offset, limit, jobs}
            from urllib.parse import parse_qs

            q = parse_qs(urlsplit(u).query)
            off, lim = int(q.get("offset", ["0"])[0]), min(200, int(q.get("limit", ["200"])[0]))
            own = [j for j in self.jobs.values() if j.get("employer_id")][off : off + lim + 1]
            nxt = off + lim if len(own) > lim else None
            return ms.Resp(200, {}, json.dumps({"next_offset": nxt, "offset": off, "limit": lim, "jobs": own[:lim]}))
        if path == "/employer/applications/":
            jid = unquote(urlsplit(u).query.split("job=", 1)[1])
            return ms.Resp(200, {}, "".join(f"<td>{v}</td>" for (j, _), v in self.rows.items() if j == jid))
        if path == "/api/alerts/unsubscribe":
            return ms.Resp(400, {}, "Link not valid")
        if m == "GET" and path == "/api/jobs":
            self.calls.append((m, u))
            return ms.Resp(200, {}, json.dumps({"jobs": [{"id": i} for i in self.modes]}))
        if m == "GET" and path.startswith("/api/jobs/") and unquote(path.rsplit("/", 1)[1]) in self.modes:
            jid = unquote(path.rsplit("/", 1)[1])
            return ms.Resp(200, {}, json.dumps({"id": jid, "apply_mode": self.modes[jid]}))
        r = super().__call__(m, u, h, b)
        if m == "POST" and path == "/api/admin/jobs" and r.status == 201:
            for i in r.json()["ids"]:
                self.jobs[i]["apply_mode"] = "email"
        return r


def run_w(monkeypatch, cid, fake, site="ie"):
    monkeypatch.setattr(ms.time, "sleep", lambda _s: None)
    return ms.run_one(case(cid), site, "staging-gj", wctx(monkeypatch, fake))


def test_picker_skips_link_mode_jobs_and_takes_the_first_internal_one():
    fake = FakeApply(modes={"ie:strat:1": "link", "ie:strat:2": "link", "ie:strat:3": "email", "ie:strat:4": "email"})
    assert ms.internal_apply_job(ctx(fake)) == ("ie:strat:3", 3)


def test_picker_returns_none_when_every_live_job_applies_externally():
    fake = FakeApply(modes={"ie:strat:1": "link", "ie:strat:2": "link"})
    assert ms.internal_apply_job(ctx(fake)) == (None, 2)


def test_sanity_001_fails_loudly_with_no_internal_job_and_never_applies(monkeypatch):
    fake = FakeApply(modes={"ie:strat:1": "link"})
    posted = []
    orig = fake.__call__

    def spy(m, u, h, b):
        if u.endswith("/account/apply"):
            posted.append(u)
        return orig(m, u, h, b)

    row = ms.run_one(case("J6-SANITY-001"), "ie", "staging-gj", ctx(spy))
    assert row["status"] == "FAIL" and "internal-apply job" in row["reason"] and not posted


def test_sanity_001_applies_to_the_internal_job_not_the_first_listed(monkeypatch):
    fake = FakeApply(modes={"ie:strat:1": "link", "ie:strat:2": "email"})
    sent = []
    orig = fake.__call__

    def spy(m, u, h, b):
        if u.endswith("/account/apply"):
            sent.append(json.loads(b)["job_id"])
            return ms.Resp(409, {}, json.dumps({"error": "apply_externally"}))
        return orig(m, u, h, b)

    row = ms.run_one(case("J6-SANITY-001"), "ie", "staging-gj", ctx(spy))
    assert sent == ["ie:strat:2"]
    assert row["status"] == "FAIL" and "apply_externally" in row["reason"]  # a 409 is never accepted as a pass


def test_apply_cases_pass_on_a_correct_worker_and_close_their_jobs(monkeypatch):
    for cid in ("J5-NEG-001", "J5-NEG-004", "J5-NEG-006"):
        fake = FakeApply(own_job=False)
        row = run_w(monkeypatch, cid, fake)
        assert row["status"] == "PASS", (cid, row["reason"])
        assert fake.jobs and not open_jobs(fake), cid


def test_neg_001_sends_exactly_the_cv_limit_and_fails_when_refused(monkeypatch):
    assert len(ms._pdf(ms.CV_EXACT_BYTES)) == 5 * 1024 * 1024 and ms._pdf().startswith(b"%PDF-")
    monkeypatch.setattr(ms, "CV_EXACT_BYTES", 5 * 1024 * 1024 + 1)
    row = run_w(monkeypatch, "J5-NEG-001", FakeApply(own_job=False))
    assert row["status"] == "FAIL" and "413" in row["reason"]


def test_neg_004_fails_when_the_second_apply_is_stored_again(monkeypatch):
    fake = FakeApply(dedupe=False, own_job=False)
    row = run_w(monkeypatch, "J5-NEG-004", fake)
    assert row["status"] == "FAIL" and "deduplicated" in row["reason"] and not open_jobs(fake)


def test_neg_006_fails_when_no_limit_is_enforced(monkeypatch):
    fake = FakeApply(limit=0, own_job=False)
    row = run_w(monkeypatch, "J5-NEG-006", fake)
    assert row["status"] == "FAIL" and "429" in row["reason"] and not open_jobs(fake)


def test_apply_waits_once_for_the_next_bucket_when_the_budget_is_spent(monkeypatch):
    fake = FakeApply(own_job=False)
    fake.counted = 5  # earlier cases spent this bucket
    slept = []

    def sleep(sec):
        slept.append(sec)
        fake.counted = 0  # a new bucket

    monkeypatch.setattr(ms.time, "sleep", sleep)
    row = ms.run_one(case("J5-NEG-001"), "ie", "staging-gj", wctx(monkeypatch, fake))
    assert row["status"] == "PASS", row["reason"]
    assert len(slept) == 1 and 0 < slept[0] <= ms.APPLY_BUCKET_S + 3


def test_neg_005_passes_on_escaped_output_and_uses_only_the_matrix_employers_job(monkeypatch):
    fake = FakeApply()
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "PASS", row["reason"]
    assert set(fake.applied_to) == {"ie:gj:own"}


def test_neg_005_fails_when_markup_comes_back_raw_or_header_injection_is_accepted(monkeypatch):
    row = run_w(monkeypatch, "J5-NEG-005", FakeApply(escape=False))
    assert row["status"] == "FAIL" and "escaped" in row["reason"]
    row = run_w(monkeypatch, "J5-NEG-005", FakeApply(refuse_headers=False))
    assert row["status"] == "FAIL" and "header injection" in row["reason"]


def test_neg_005_is_blocked_without_a_matrix_employer_job_and_applies_nowhere(monkeypatch):
    fake = FakeApply(own_job=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "BLOCKED" and "synthetic matrix employer" in row["reason"] and not fake.applied_to


def test_alerts_003_checks_the_tampered_link_then_stays_blocked(monkeypatch):
    row = run_w(monkeypatch, "J3-ALERTS-003", FakeApply())
    assert row["status"] == "BLOCKED" and "list_mail_ledger" in row["reason"]
    assert [c for c in row.get("checks", []) if "tampered" in str(c)] or "tampered" in row["reason"]


def test_cases_that_need_staff_or_an_inbox_stay_blocked_with_their_reason(monkeypatch):
    for cid, why in ms.WRITE_BLOCKED.items():
        assert cid not in ms.WRITE
        fake = FakeApply()
        row = run_w(monkeypatch, cid, fake, site=mr.case_sites(case(cid), ["ie", "uk"])[0])
        assert row["status"] == "BLOCKED" and why in row["reason"] and not fake.calls, cid


def test_rate_limit_case_runs_last_on_one_staging_board(monkeypatch, tmp_path):
    order = []
    monkeypatch.setattr(ms, "make_ctx", lambda env, site, *a: ("ctx", site))
    monkeypatch.setattr(ms, "run_one", lambda c, site, env, cx: order.append((c["id"], site, cx)) or
                        {"status": "PASS", "reason": ""})
    ms.run_cases([case("J5-NEG-006"), case("J5-NEG-004")], "staging-gj", 0, tmp_path)
    assert [o[0] for o in order] == ["J5-NEG-004", "J5-NEG-004", "J5-NEG-006"]
    assert order[-1][1:] == ("-", ("ctx", "ie"))


# --------------------------------------------------------------------------- opt-in session files (identity cases)

STG = "https://greenjobs-gj-stg-ie.pages.dev"
STG_AUD, STG_TEAM = ms.staging_access("ie")


def jwt(tag, aud=None, iss=None, exp_in=3600, **extra):
    """An unsigned Access-shaped session JWT (the runner decodes the payload only; the fake board decides identity)."""
    import base64
    import time as _t

    b = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")  # noqa: E731
    claims = {"aud": aud if isinstance(aud, list) else [aud or STG_AUD], "iss": iss or f"https://{STG_TEAM}", **extra}
    if exp_in is not None:
        claims["exp"] = int(_t.time()) + exp_in
    return f"{b({'alg': 'RS256'})}.{b(claims)}.{tag}{'s' * 30}"


STAFF_V, OTHER_V, DEAD_V = jwt("staffSESSION"), jwt("otherSESSION"), jwt("deadSESSION")


class FakeIdent:
    """Staging board behind Access: the cookie decides who you are; sign-out kills the staff cookie."""

    def __init__(self, refuse=409, logout_kills=True, err="no_job_credits", creates=False, charges=False, site="ie"):
        self.calls, self.cookies, self.out = [], [], False
        self.refuse, self.logout_kills = refuse, logout_kills
        self.err, self.creates, self.charges = err, creates, charges
        self.ent, self.jobs, self.site = None, [], site
        # employer.js listOwn shape: rows carry id/title/status; GET pages with ?limit=&offset= and next_offset
        self.rows, self.closed, self.posts = {}, [], 0

    def _add(self, jid, title, status="live"):
        self.jobs.append(jid)
        self.rows[jid] = {"id": jid, "title": title, "status": status}

    def _page(self, u):
        from urllib.parse import parse_qs, urlsplit

        q = parse_qs(urlsplit(u).query)
        off, lim = int(q.get("offset", ["0"])[0]), min(200, int(q.get("limit", ["200"])[0]))
        ids = list(reversed(self.jobs))  # newest first, as ORDER BY updated_at DESC
        page = [self.rows.get(i, {"id": i}) for i in ids[off : off + lim + 1]]
        return {"next_offset": off + lim if len(page) > lim else None, "offset": off, "limit": lim, "jobs": page[:lim]}

    def __call__(self, m, u, h, b):
        from urllib.parse import urlsplit

        path = urlsplit(u).path
        ck = h.get("Cookie", "")
        self.calls.append((m, path))
        self.cookies.append((urlsplit(u).hostname, ck))
        J = lambda st, o: ms.Resp(st, {}, json.dumps(o))  # noqa: E731
        wall = ms.Resp(302, {"location": "https://t.cloudflareaccess.com/cdn-cgi/access/login"}, "")
        who = "staff" if STAFF_V in ck and not self.out else "other" if OTHER_V in ck else None
        if path == "/cdn-cgi/access/logout":
            self.out = self.logout_kills
            return ms.Resp(200, {}, "<html>signed out</html>")
        if path.startswith("/admin") or (path.startswith("/api/admin") and "CF-Access-Client-Id" not in h):
            if who is None:
                return wall
            if who == "other":
                return J(403, {"error": "forbidden", "echo": ck})
            if path == "/api/admin/list-measures":
                return J(200, {"measures": [], "echo": ck})
            if path == "/api/admin/review":
                return J(200, {"items": []})
            if path == "/api/admin/entitlements":
                return J(200, {"employers": [{"employer_id": f"{self.site}:syn:1", "entitlements": self.ent}]})
            if path.startswith("/api/admin/entitlements/") and m == "PUT":
                body = json.loads(b)
                cur = self.ent or {"version": 0, "job_credits": None, "pending": None}
                assert body.pop("version") == cur["version"]
                self.ent = {**cur, **body, "version": cur["version"] + 1}
                return J(200, {"entitlements": self.ent})
            return ms.Resp(200, {}, "<html><body>tab " + ck + "</body></html>")
        if path == "/api/admin/accounts/smoke-link":
            return J(201, {"token": "t"})
        if path == "/api/admin/import":
            return J(400, {"error": "invalid_input"})
        if path.startswith("/api/admin"):
            return J(403, {"error": "forbidden"}) if path != "/api/admin/jobs" else J(200, {"jobs": []})
        if path.endswith("/account/verify"):
            return ms.Resp(200, {"set-cookie": "__Host-gj_acct=acct1; Path=/"}, "{}")
        if path.endswith("/account/"):
            return J(200, {"csrf": "c"})
        if path == "/api/employer/entitlements":
            return J(200, {"employers": [{"employer_id": f"{self.site}:syn:1", "entitlements": self.ent}]})
        if path == "/api/employer/jobs" and m == "GET":
            return J(200, self._page(u))
        if path.startswith("/api/employer/jobs/") and path.endswith("/close") and m == "POST":
            from urllib.parse import unquote

            jid = unquote(path.split("/")[-2])
            self.closed.append(jid)
            if jid in self.rows:
                self.rows[jid]["status"] = "closed"
            return J(200, {"id": jid})
        if path == "/api/employer/jobs" and m == "POST":
            self.posts += 1
            title = json.loads(b).get("title")
            if (self.ent or {}).get("pending") == 1:
                return J(403, {"error": "pending_approval"})
            if (self.ent or {}).get("job_credits") == 0:
                if self.creates:  # a faulty Worker: answers the refusal but stores the job
                    self._add(f"{self.site}:gj:9", title)
                if self.charges:  # a faulty Worker: answers the refusal but moves the balance
                    self.ent = {**self.ent, "job_credits": -1}
                return J(self.refuse, {"error": self.err})
            self._add(f"{self.site}:gj:1", title)
            return J(201, {"id": f"{self.site}:gj:1", "version": 1})
        return J(404, {"error": "not_found"})


def ictx(fake, files, board=STG):
    net = ms.Net({"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"}, {"greenjobs-gj-stg-ie.pages.dev", "b.example"}, 0, fake)
    c = ms.Ctx("staging-gj", "ie", board, net, "mxs-test", Path("."))
    c.ident = ms.load_session_inputs(files)
    return c


def sess(tmp_path, **vals):
    out = {}
    for role, v in vals.items():
        f = tmp_path / f"{role}.txt"
        f.write_text(v + "\n", encoding="utf-8")
        out[ms.SESSION_VARS[role]] = str(f)
    return out


def test_no_session_variables_leaves_identity_cases_as_they_were(monkeypatch):
    for v in ms.SESSION_VARS.values():
        monkeypatch.delenv(v, raising=False)
    assert ms.load_session_inputs() == {}
    fake = FakeIdent()
    c = ictx(fake, {})
    row = ms.run_one(case("J1-PERM-001"), "ie", "staging-gj", c)
    assert row["status"] != "PASS" and "needs staff Access identity on staging" in row["reason"]
    row = ms.run_one(case("J1-SIGNIN-012"), "ie", "staging-gj", c)
    assert row["status"] != "PASS" and "cannot be minted by automation" in row["reason"]
    for cid in ms.STAFF_WRITE:
        row = ms.run_one(case(cid), "ie", "staging-gj", c)
        assert row["status"] == "BLOCKED" and ms.WRITE_BLOCKED[cid] in row["reason"], cid
    assert not any(ck for _h, ck in fake.cookies)  # no session cookie header on the default path


def test_session_value_comes_from_the_file_only(tmp_path):
    assert ms.load_session_inputs({ms.STAFF_SESSION_VAR: STAFF_V})["staff"].error  # a plain value is not a path
    bad = tmp_path / "bad.txt"
    bad.write_text("two words\r\nX-Injected: 1", encoding="utf-8")
    assert ms.load_session_inputs({ms.STAFF_SESSION_VAR: str(bad)})["staff"].error
    ok = ms.load_session_inputs(sess(tmp_path, staff="CF_Authorization=" + STAFF_V))["staff"]
    assert ok.error is None and ok.cookie() == "CF_Authorization=" + STAFF_V and STAFF_V not in repr(ok)


def test_wrong_identity_is_blocked_never_used(tmp_path):
    fake = FakeIdent()
    c = ictx(fake, sess(tmp_path, staff=OTHER_V, nonstaff=STAFF_V))
    for cid in ("J1-PERM-001", "J1-POST-003", "J2-JOBS-002"):
        row = ms.run_one(case(cid), "ie", "staging-gj", c)
        assert row["status"] == "BLOCKED" and "non-staff identity" in row["reason"], cid
    row = ms.run_one(case("J1-SIGNIN-012"), "ie", "staging-gj", c)
    assert row["status"] == "BLOCKED" and "STAFF identity" in row["reason"]
    assert not fake.jobs and fake.ent is None


def test_expired_session_is_blocked(tmp_path):
    c = ictx(FakeIdent(), sess(tmp_path, staff=DEAD_V, nonstaff=DEAD_V))
    for cid in ("J1-PERM-001", "J1-SIGNIN-007", "J1-SIGNIN-012", "J4-NEG-004"):
        row = ms.run_one(case(cid), "ie", "staging-gj", c)
        assert row["status"] == "BLOCKED" and "expired or not valid" in row["reason"], cid


def test_session_is_refused_for_a_host_that_is_not_staging(tmp_path):
    fake = FakeIdent()
    files = sess(tmp_path, staff=STAFF_V, nonstaff=OTHER_V)
    for board in ("https://b.example", "https://greenjobs.ie", "http://greenjobs-gj-stg-ie.pages.dev"):
        c = ictx(fake, files, board=board)
        for cid in ("J1-PERM-001", "J1-SIGNIN-012"):
            row = ms.run_one(case(cid), "ie", "staging-gj", c)
            assert row["status"] == "BLOCKED" and "refused" in row["reason"], (board, cid)
    assert not any("CF_Authorization" in ck for _h, ck in fake.cookies)
    c = ictx(fake, files)
    c.env = "production"
    assert ms.run_one(case("J1-PERM-001"), "ie", "production", c)["status"] == "BLOCKED"
    assert not any("CF_Authorization" in ck for _h, ck in fake.cookies)


def test_identity_cases_pass_with_the_right_sessions_and_the_value_never_shows(monkeypatch, tmp_path, capsys):
    fake = FakeIdent()
    for k, v in sess(tmp_path, staff=STAFF_V, nonstaff=OTHER_V).items():
        monkeypatch.setenv(k, v)
    real = ms.make_ctx
    monkeypatch.setattr(ms, "make_ctx", lambda env, site, envs, gap, out: real(env, site, envs, 0, out, fake))
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "x")
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", "y")
    monkeypatch.setenv(ms.SESSION_FINAL_VAR, "1")
    ie = [dict(case(i), sites=["ie"], dimensions="ie") for i in ("J1-SIGNIN-007", "J1-PERM-001", "J1-SIGNIN-012", "J1-ACCOUNTS-007", "J1-LIST-004")]
    rows = ms.run_cases(ie, "staging-gj", 0, tmp_path)
    ids = ("J1-PERM-001", "J1-SIGNIN-012", "J1-ACCOUNTS-007", "J1-LIST-004", "J1-SIGNIN-007")  # sign-out ran last
    assert len(rows) == 5
    by = dict(zip(ids, rows))
    out = capsys.readouterr().out
    assert [ln.split()[0] for ln in out.splitlines() if ln.startswith("J")] == list(ids)
    for cid in ("J1-SIGNIN-007", "J1-PERM-001", "J1-SIGNIN-012", "J1-ACCOUNTS-007"):
        assert by[cid]["status"] == "PASS", (cid, by[cid]["reason"])
    text = json.dumps(rows) + out
    assert STAFF_V not in text and OTHER_V not in text  # the fake echoes the cookie; rows and stdout stay clean
    # the non-staff case sent only the non-staff session; a non-identity case sent no session cookie at all
    assert fake.out and all(h == "greenjobs-gj-stg-ie.pages.dev" for h, ck in fake.cookies if "CF_Authorization" in ck)


def test_sign_out_that_does_not_end_the_session_fails(tmp_path):
    c = ictx(FakeIdent(logout_kills=False), sess(tmp_path, staff=STAFF_V))
    row = ms.run_one(case("J1-SIGNIN-007"), "ie", "staging-gj", c)
    assert row["status"] == "FAIL" and "after sign-out" in row["reason"]
    row = ms.run_one(case("J1-PERM-001"), "ie", "staging-gj", c)
    assert row["status"] == "BLOCKED" and "ended by the sign-out case" in row["reason"]


def test_sign_out_case_order_is_unchanged_without_a_staff_session(monkeypatch, tmp_path):
    for v in ms.SESSION_VARS.values():
        monkeypatch.delenv(v, raising=False)
    order = []
    monkeypatch.setattr(ms, "make_ctx", lambda env, site, *a: ("ctx", site))
    monkeypatch.setattr(ms, "run_one", lambda c, site, env, cx: order.append(c["id"]) or
                        {"status": "PASS", "reason": ""})
    cs = [case("J1-SIGNIN-007"), case("J1-PERM-001")]
    ms.run_cases(cs, "staging-gj", 0, tmp_path)
    assert order[0] == "J1-SIGNIN-007"
    f = tmp_path / "s.txt"
    f.write_text(STAFF_V, encoding="utf-8")
    monkeypatch.setenv(ms.STAFF_SESSION_VAR, str(f))
    order.clear()

    class C:  # run_cases sets .ident on the shared context
        ident = {}

    monkeypatch.setattr(ms, "make_ctx", lambda env, site, *a: C())
    ms.run_cases(cs + [case("J5-NEG-006")], "staging-gj", 0, tmp_path)
    assert order[-1] == "J1-SIGNIN-007" and set(order[:-2]) == {"J1-PERM-001", "J5-NEG-006"}


def test_zero_credit_post_refusal_is_exactly_409_no_job_credits(monkeypatch, tmp_path):
    """Operator contract correction: 409 + no_job_credits, no job created, balance unchanged; anything else FAILs."""
    monkeypatch.setattr(ms.time, "sleep", lambda _s: None)
    files = sess(tmp_path, staff=STAFF_V)
    for cid in ("J2-JOBS-002", "J4-NEG-004"):
        fake = FakeIdent(refuse=409)
        row = ms.run_one(case(cid), "ie", "staging-gj", ictx(fake, files))
        assert row["status"] == "PASS", (cid, row["reason"])
        # entitlements put back to what they were (NULL = unmetered stays NULL), nothing posted
        assert fake.ent["job_credits"] is None and not fake.jobs
        names = " | ".join(c["name"] for c in row["evidence"]["checks"])
        assert "exactly HTTP 409" in names and "no_job_credits" in names and "no job is created" in names
        assert "credit balance unchanged" in names
        bad = (
            ("402", dict(refuse=402)),
            ("403", dict(refuse=403)),
            ("error code", dict(refuse=409, err="conflict")),
            ("no job is created", dict(refuse=409, creates=True)),
            ("credit balance unchanged", dict(refuse=409, charges=True)),
        )
        for want, kw in bad:
            fake = FakeIdent(**kw)
            row = ms.run_one(case(cid), "ie", "staging-gj", ictx(fake, files))
            failed = " | ".join(f"{c['name']}: {c['detail']}" for c in row["evidence"]["checks"] if not c["ok"])
            assert row["status"] == "FAIL" and want in failed, (cid, kw, failed)
    # the pending-approval leg of J4-NEG-004 is still judged on its own code
    fake = FakeIdent(refuse=409)
    row = ms.run_one(case("J4-NEG-004"), "ie", "staging-gj", ictx(fake, files))
    assert any("pending_approval" in c["name"] and c["ok"] for c in row["evidence"]["checks"])
    c2, c4 = case("J2-JOBS-002"), case("J4-NEG-004")
    assert "409" in c2["expected"][0] and "no_job_credits" in c2["expected"][0] and "402" not in json.dumps(c2)
    assert "409 no_job_credits" in c4["expected"][0] and "pending_approval" in c4["expected"][0] and "402" not in json.dumps(c4)


# --------------------------------------------------------------------------- session safety (order, isolation, expiry, clean-up)


def _both_sites(monkeypatch, tmp_path, fake, final, **vals):
    for k, v in sess(tmp_path, **vals).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "x")
    monkeypatch.setenv("GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET", "y")
    monkeypatch.delenv(ms.SESSION_FINAL_VAR, raising=False)
    real = ms.make_ctx
    monkeypatch.setattr(ms, "make_ctx", lambda env, site, envs, gap, out: real(env, site, envs, 0, out, fake))
    cs = [case("J1-SIGNIN-007"), case("J1-PERM-001")]
    return ms.run_cases(cs, "staging-gj", 0, tmp_path, session_final=final)


def test_orchestrator_schedules_sign_out_after_every_session_case():
    cs = [c for c in mr.load_cases() if c["id"] in ms.IDENTITY_CASES]
    assert {c["needs"] for c in cs} >= {"live_signin", "staging_write"}  # the session spans more than one needs group
    tiers = [ms.SESSION_ENDERS, ms.WRITE_LAST, ms.STAFF_SESSION_ENDERS]
    order = [c["id"] for c in mr.order_cases(list(reversed(cs)) + cs[:0], tiers)]
    assert order[-1] == "J1-SIGNIN-007" and len(order) == len(ms.IDENTITY_CASES)
    mr.assert_enders_last(order, ms.IDENTITY_CASES, ms.STAFF_SESSION_ENDERS)
    bad = ["J1-PERM-001", "J1-SIGNIN-007", "J2-JOBS-002"]
    with pytest.raises(RuntimeError, match="J2-JOBS-002"):
        mr.assert_enders_last(bad, ms.IDENTITY_CASES, ms.STAFF_SESSION_ENDERS)
    mr.assert_enders_last(["J1-SIGNIN-007", "J1-LIST-004"], ms.IDENTITY_CASES, ms.STAFF_SESSION_ENDERS)  # not a session case


def test_a_session_case_scheduled_after_sign_out_stops_the_run_before_any_request(monkeypatch, tmp_path):
    fake = FakeIdent()
    monkeypatch.setattr(mr, "order_cases", lambda cases, tiers: sorted(cases, key=lambda c: c["id"] != "J1-SIGNIN-007"))
    with pytest.raises(RuntimeError, match="scheduled after the sign-out case"):
        _both_sites(monkeypatch, tmp_path, fake, True, staff=STAFF_V)
    assert not fake.calls and not (tmp_path / "staff.txt").exists()


def test_sign_out_runs_once_on_the_last_site_and_is_blocked_on_the_earlier_one(monkeypatch, tmp_path):
    fake = FakeIdent()
    rows = _both_sites(monkeypatch, tmp_path, fake, True, staff=STAFF_V)
    by = {(r["case_id"], r["site"]): r for r in rows}
    assert [(r["case_id"], r["site"]) for r in rows][-2:] == [("J1-SIGNIN-007", "ie"), ("J1-SIGNIN-007", "uk")]
    assert by[("J1-PERM-001", "ie")]["status"] == by[("J1-PERM-001", "uk")]["status"] == "PASS"
    assert by[("J1-SIGNIN-007", "ie")]["status"] == "BLOCKED" and "deferred to the last site (uk)" in by[("J1-SIGNIN-007", "ie")]["reason"]
    assert by[("J1-SIGNIN-007", "uk")]["status"] == "PASS", by[("J1-SIGNIN-007", "uk")]["reason"]
    outs = [i for i, (m, p) in enumerate(fake.calls) if p == "/cdn-cgi/access/logout"]
    assert len(outs) == 1 and fake.cookies[outs[0]][0] == "greenjobs-gj-stg-uk.pages.dev"
    # nothing that needs the staff session was sent after the sign-out except the sign-out's own re-check
    assert [p for _m, p in fake.calls[outs[0] + 1 :]] == ["/admin/"]


def test_sign_out_is_blocked_unless_the_invocation_is_the_last_use_of_the_session(monkeypatch, tmp_path):
    fake = FakeIdent()
    rows = _both_sites(monkeypatch, tmp_path, fake, None, staff=STAFF_V)  # no flag, no variable: not final
    so = [r for r in rows if r["case_id"] == "J1-SIGNIN-007"]
    assert [r["status"] for r in so] == ["BLOCKED", "BLOCKED"] and all("not marked as the last use" in r["reason"] for r in so)
    assert not fake.out and ("GET", "/cdn-cgi/access/logout") not in fake.calls
    assert all(r["status"] == "PASS" for r in rows if r["case_id"] == "J1-PERM-001")
    assert mr.parse_args(["--needs", "live_signin", "--session-final"]).session_final is True
    assert mr.parse_args([]).session_final is False


def test_session_of_another_audience_or_issuer_is_refused(tmp_path):
    import tomllib

    prod = tomllib.loads(ms.WRANGLER.read_text(encoding="utf-8"))["env"]["production"]["vars"]["ACCESS_AUD"]
    assert prod and prod != STG_AUD and ms.staging_access("uk") == (STG_AUD, STG_TEAM)  # one Access app for IE + UK
    for bad, why in (
        (jwt("prodSESSION", aud=prod), "audience mismatch"),
        (jwt("twoAUD", aud=[STG_AUD, prod]), "audience mismatch"),
        (jwt("issSESSION", iss="https://other-team.cloudflareaccess.com"), "issuer mismatch"),
    ):
        fake = FakeIdent()
        c = ictx(fake, sess(tmp_path, staff=bad, nonstaff=bad))
        for cid in ("J1-PERM-001", "J1-SIGNIN-012", "J1-SIGNIN-007", "J2-JOBS-002"):
            row = ms.run_one(case(cid), "ie", "staging-gj", c)
            assert row["status"] == "BLOCKED" and why in row["reason"], (cid, row["reason"])
            assert bad not in json.dumps(row) and prod not in json.dumps(row)
        assert not any("CF_Authorization" in ck for _h, ck in fake.cookies)  # never sent anywhere


def test_expired_or_long_lived_session_is_blocked_with_minutes_only(tmp_path):
    assert ms.SESSION_MAX_REMAINING_MIN <= 120
    cases_ = (
        (jwt("oldSESSION", exp_in=-600), "expired 10 min ago"),
        (jwt("longSESSION", exp_in=(ms.SESSION_MAX_REMAINING_MIN + 30) * 60 + 30), "not short-lived"),
        (jwt("noexpSESSION", exp_in=None), "no expiry"),
        ("notajwt" + "a" * 40, "does not hold an Access session JWT"),
    )
    for bad, why in cases_:
        fake = FakeIdent()
        inp = ms.load_session_inputs(sess(tmp_path, staff=bad))["staff"]
        assert inp.error and why in inp.error and bad not in inp.error and bad not in repr(inp), why
        c = ictx(fake, sess(tmp_path, staff=bad))
        row = ms.run_one(case("J1-PERM-001"), "ie", "staging-gj", c)
        assert row["status"] == "BLOCKED" and why in row["reason"] and bad not in json.dumps(row)
        assert not any("CF_Authorization" in ck for _h, ck in fake.cookies)
    assert f"{ms.SESSION_MAX_REMAINING_MIN + 30} min of lifetime left" in ms.session_claims_error(cases_[1][0])
    ok = jwt("okSESSION", exp_in=ms.SESSION_MAX_REMAINING_MIN * 60 - 60)
    assert ms.session_claims_error(ok, "ie") is None and ms.session_claims_error(ok, "uk") is None
    # a session that expires mid-run is refused at use, not only at load
    live = ms.load_session_inputs(sess(tmp_path, staff=STAFF_V))["staff"]
    assert live.error is None
    import time as _t

    assert "expired" in ms.session_claims_error(STAFF_V, "ie", now=_t.time() + 2 * 3600)


def _session_run(monkeypatch, tmp_path, run_one):
    files = sess(tmp_path, staff=STAFF_V, nonstaff=OTHER_V)
    for k, v in files.items():
        monkeypatch.setenv(k, v)

    class C:
        ident = {}

    monkeypatch.setattr(ms, "make_ctx", lambda env, site, *a: C())
    monkeypatch.setattr(ms, "run_one", run_one)
    paths = [Path(p) for p in files.values()]
    assert all(p.exists() for p in paths)
    return paths


def test_session_files_are_removed_after_a_successful_run(monkeypatch, tmp_path):
    seen = []
    paths = _session_run(monkeypatch, tmp_path, lambda c, s, e, cx: seen.append(all(p.exists() for p in paths)) or {"status": "PASS", "reason": ""})
    before = signal.getsignal(signal.SIGTERM)
    ms.run_cases([case("J1-PERM-001")], "staging-gj", 0, tmp_path)
    assert seen and all(seen) and not any(p.exists() for p in paths)  # there during the run, gone after
    assert signal.getsignal(signal.SIGTERM) is before
    # a second run in the same job finds no file: BLOCKED with the reason, never the service-token path
    assert ms.load_session_inputs()["staff"].error


def test_session_files_are_removed_after_a_failed_run(monkeypatch, tmp_path):
    def boom(c, s, e, cx):
        raise RuntimeError("case crashed")

    paths = _session_run(monkeypatch, tmp_path, boom)
    rows = ms.run_cases([case("J1-PERM-001")], "staging-gj", 0, tmp_path)
    assert rows and all(r["status"] == "BLOCKED" for r in rows) and not any(p.exists() for p in paths)
    paths = _session_run(monkeypatch, tmp_path, boom)
    monkeypatch.setattr(ms, "_run_cases", lambda *a: (_ for _ in ()).throw(OSError("runner broke")))
    with pytest.raises(OSError):
        ms.run_cases([case("J1-PERM-001")], "staging-gj", 0, tmp_path)
    assert not any(p.exists() for p in paths)


def test_session_files_are_removed_on_cancellation(monkeypatch, tmp_path):
    def ctrl_c(c, s, e, cx):
        raise KeyboardInterrupt

    paths = _session_run(monkeypatch, tmp_path, ctrl_c)
    with pytest.raises(KeyboardInterrupt):
        ms.run_cases([case("J1-PERM-001")], "staging-gj", 0, tmp_path)
    assert not any(p.exists() for p in paths)

    def term(c, s, e, cx):
        os.kill(os.getpid(), signal.SIGTERM)
        for _ in range(200):  # the handler runs between bytecodes
            pass
        return {"status": "PASS", "reason": ""}

    before = signal.getsignal(signal.SIGTERM)
    paths = _session_run(monkeypatch, tmp_path, term)
    with pytest.raises(SystemExit) as ex:
        ms.run_cases([case("J1-PERM-001")], "staging-gj", 0, tmp_path)
    assert ex.value.code == 143 and not any(p.exists() for p in paths)
    assert signal.getsignal(signal.SIGTERM) is before


def test_removed_session_file_is_overwritten_first(monkeypatch, tmp_path):
    f = tmp_path / "s.txt"
    f.write_text(STAFF_V, encoding="utf-8")
    inp = ms.load_session_inputs({ms.STAFF_SESSION_VAR: str(f)})
    wrote = []
    real_unlink = Path.unlink
    monkeypatch.setattr(Path, "unlink", lambda self, **k: wrote.append(self.read_bytes()) or real_unlink(self, **k))
    assert ms.wipe_session_files(inp) == [] and not f.exists()
    assert wrote == [b"\0" * len(STAFF_V)] and inp["staff"].error


class FakeEmpPost(FakeApply):
    """FakeApply with no job of employer A, whose own POST /api/employer/jobs either goes live or is refused."""

    def __init__(self, post_status=201, visible=True, close_status=200, close_works=True, no_id=False, **kw):
        super().__init__(own_job=False, **kw)
        self.post_status, self.closed, self.no_id = post_status, [], no_id
        self.visible, self.close_status, self.close_works = visible, close_status, close_works

    def __call__(self, m, u, h, b):
        from urllib.parse import unquote, urlsplit

        path = urlsplit(u).path
        if m == "GET" and path == "/api/employer/entitlements":
            return ms.Resp(200, {}, json.dumps({"employers": [{"employer_id": "e1", "entitlements": {}}]}))
        if m == "POST" and path == "/api/employer/jobs":
            if self.post_status != 201:
                return ms.Resp(self.post_status, {}, json.dumps({"error": "no_job_credits"}))
            jid = "ie:gj:fixture"
            self.jobs[jid] = {"id": jid, "status": "live", "apply_mode": "email", "employer_id": "e1"}
            return ms.Resp(201, {}, json.dumps({} if self.no_id else {"id": jid}))
        if m == "POST" and path.startswith("/api/employer/jobs/") and path.endswith("/close"):
            jid = unquote(path.split("/")[-2])
            if self.close_works:
                self.jobs[jid]["status"] = "closed"
            self.closed.append(jid)
            return ms.Resp(self.close_status, {}, "{}")
        if m == "GET" and path in ("/api/jobs/ie%3Agj%3Afixture", "/api/jobs/ie:gj:fixture"):
            if self.visible == "raise":
                raise TimeoutError("visibility read timed out")
            if not self.visible:
                return ms.Resp(404, {}, json.dumps({"error": "job_not_found"}))
        return super().__call__(m, u, h, b)


def test_neg_005_close_read_back_reads_every_page_not_just_the_first(monkeypatch):
    # audit 18 Dec: the closed fixture sits beyond page 1 of the employer's own list; a page-1-only read-back
    # reported "not found" (a false clean-up failure). This fake lists every row with an employer_id as the
    # employer's own, so 120 older closed rows push the fixture to page 3; none of them is posted to or closed.
    fake = FakeEmpPost()
    for i in range(120):
        fake.jobs[f"ie:gj:other{i}"] = {"id": f"ie:gj:other{i}", "status": "closed", "employer_id": "e9"}
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "PASS", row["reason"]
    assert fake.closed == ["ie:gj:fixture"] and fake.jobs["ie:gj:fixture"]["status"] == "closed"
    assert not any(j.startswith("ie:gj:other") for j in fake.closed + list(fake.applied_to))


def test_neg_005_posts_its_own_employer_a_fixture_runs_and_closes_it(monkeypatch):
    fake = FakeEmpPost()
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "PASS", row["reason"]
    assert set(fake.applied_to) == {"ie:gj:fixture"} and fake.closed == ["ie:gj:fixture"]
    assert fake.jobs["ie:gj:fixture"]["status"] == "closed"


def test_neg_005_fixture_still_closed_when_a_check_fails(monkeypatch):
    fake = FakeEmpPost(escape=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "FAIL" and fake.closed == ["ie:gj:fixture"]


def test_neg_005_blocked_with_the_refusal_when_employer_a_cannot_post(monkeypatch):
    fake = FakeEmpPost(post_status=409)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "BLOCKED" and "HTTP 409" in row["reason"] and not fake.applied_to


# Cleanup regressions (review of PR 91, 18 Dec): every step after the fixture post is inside try/finally, and the
# close is proven by reading the exact job back, not by the close call's HTTP status.


def test_neg_005_visibility_timeout_after_post_still_closes_the_fixture_once(monkeypatch):
    fake = FakeEmpPost(visible=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "BLOCKED" and "did not go live" in row["reason"] and not fake.applied_to
    assert fake.closed == ["ie:gj:fixture"] and fake.jobs["ie:gj:fixture"]["status"] == "closed"
    assert [c["ok"] for c in row["evidence"]["checks"] if c["name"] == "clean-up: job closed"] == [True]


def test_neg_005_visibility_crash_after_post_still_closes_the_fixture_once(monkeypatch):
    fake = FakeEmpPost(visible="raise")
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "BLOCKED" and not fake.applied_to
    assert fake.closed == ["ie:gj:fixture"] and fake.jobs["ie:gj:fixture"]["status"] == "closed"


def test_close_409_with_the_job_still_live_is_a_failed_clean_up_not_a_pass(monkeypatch):
    fake = FakeEmpPost(close_status=409, close_works=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "FAIL" and "clean-up: job closed" in row["reason"] and "status live" in row["reason"]
    assert any("CLEAN-UP FAILED" in n and "ie:gj:fixture" in n for n in row["evidence"]["notes"])


def test_close_200_but_read_back_still_live_is_a_failed_clean_up(monkeypatch):
    fake = FakeEmpPost(close_status=200, close_works=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "FAIL" and "status live" in row["reason"]


def test_failed_clean_up_is_named_first_on_a_blocked_row(monkeypatch):
    fake = FakeEmpPost(visible=False, close_status=409, close_works=False)
    row = run_w(monkeypatch, "J5-NEG-005", fake)
    assert row["status"] == "BLOCKED" and row["reason"].startswith("CLEAN-UP FAILED: synthetic job ie:gj:fixture")
    assert "did not go live" in row["reason"]


# --------------------------------------------------------------------------- zero-credit clean-up safety (J2-JOBS-002, J4-NEG-004)
# Operator-approved fix (18 Dec): the zero-credit post fails closed unless the COMPLETE job list (every page) and a
# balance of exactly 0 were read first; clean-up closes only a job that was not there before the post AND is the
# post's own (its response id or this run+case+leg title); every other new job is reported, never closed.

ZC_CASES = ("J2-JOBS-002", "J4-NEG-004")
POSTED = object()  # an extra job stored under the title the zero-credit post carried


class FakeCredits(FakeIdent):
    def __init__(self, site="ie", before=0, page_fail=None, page_fail_after_post=False, bad_page=None, extra=(),
                 return_id=None, close_works=True, restore_fail=None, ignore_set=False, **kw):
        super().__init__(site=site, **kw)
        for n in range(before):  # pre-existing jobs of employer A (e.g. the J5-NEG-005 reuse job), oldest first
            self._add(f"{site}:gj:old{n}", f"Existing job {n}")
        self.page_fail, self.page_fail_after_post, self.bad_page = page_fail, page_fail_after_post, bad_page
        self.extra, self.return_id, self.close_works = list(extra), return_id, close_works
        self.restore_fail, self.ignore_set = restore_fail, ignore_set
        self.zero_posts, self.title, self.offsets = 0, None, []

    def _zero(self):
        return (self.ent or {}).get("job_credits") == 0

    def __call__(self, m, u, h, b):
        from urllib.parse import parse_qs, urlsplit

        path = urlsplit(u).path
        J = lambda st, o: ms.Resp(st, {}, json.dumps(o))
        if path == "/api/admin/entitlements" and self.restore_fail == "read" and self._zero():
            return J(500, {"error": "internal"})
        if path.startswith("/api/admin/entitlements/") and m == "PUT":
            body = json.loads(b)
            if self.restore_fail == "put" and "job_credits" in body and body["job_credits"] != 0:
                return J(500, {"error": "internal"})
            if self.ignore_set and body.get("job_credits") == 0:  # staff "set" answered 200 but did not take
                return J(200, {"entitlements": self.ent})
        if path == "/api/employer/jobs" and m == "GET":
            off = int(parse_qs(urlsplit(u).query).get("offset", ["0"])[0])
            self.offsets.append(off)
            if off == self.page_fail and (self.zero_posts > 0) == self.page_fail_after_post:
                return J(500, {"error": "internal"})
            if self.bad_page:
                pg = self._page(u)
                return J(200, self.bad_page(pg) if pg["offset"] == 0 else pg)  # the first page is the broken one
        if path.startswith("/api/employer/jobs/") and path.endswith("/close") and not self.close_works:
            from urllib.parse import unquote

            self.closed.append(unquote(path.split("/")[-2]))  # answers 200 but the job stays live
            return J(200, {})
        if path == "/api/employer/jobs" and m == "POST" and self._zero():
            self.zero_posts += 1
            self.title = json.loads(b).get("title")
            for jid, title in self.extra:
                self._add(jid, self.title if title is POSTED else title)
            if self.return_id:
                return J(self.refuse, {"error": self.err, "id": self.return_id})
        return super().__call__(m, u, h, b)


def zc_run(tmp_path, fake, cid, site):
    net = ms.Net({"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"},
                 {"greenjobs-gj-stg-ie.pages.dev", "greenjobs-gj-stg-uk.pages.dev"}, 0, fake)
    c = ms.Ctx("staging-gj", site, f"https://greenjobs-gj-stg-{site}.pages.dev", net, "mxs-test", Path("."))
    c.ident = ms.load_session_inputs(sess(tmp_path, staff=STAFF_V))
    return ms.run_one(dict(case(cid), sites=[site]), site, "staging-gj", c)


def zc_failed(row):
    return " | ".join(f"{c['name']}: {c['detail']}" for c in row["evidence"]["checks"] if not c["ok"])


zc = pytest.mark.parametrize("site", ("ie", "uk"))
zcc = pytest.mark.parametrize("cid", ZC_CASES)


@zc
@zcc
def test_zc_passes_over_a_multi_page_job_list_and_closes_nothing(monkeypatch, tmp_path, site, cid):
    fake = FakeCredits(site=site, before=120)  # three pages of 50
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "PASS", row["reason"]
    assert fake.zero_posts == 1 and fake.closed == [] and fake.ent["job_credits"] is None
    assert fake.offsets[:3] == [0, 50, 100] and fake.offsets[3:6] == [0, 50, 100]  # every page, before and after
    assert fake.title == f"[mxs-test] matrix {cid} {'jobs002' if cid == 'J2-JOBS-002' else 'neg404-credits'}"


@zc
@zcc
def test_zc_unreadable_baseline_sends_no_post_and_restores_credits(tmp_path, site, cid):
    fake = FakeCredits(site=site, before=3, page_fail=0)
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and "not sent" in row["reason"], row["reason"]
    assert fake.zero_posts == 0 and fake.closed == [] and fake.ent["job_credits"] is None


def _short_page(pg):  # a page with rows but no next_offset key: not a complete list
    pg.pop("next_offset")
    return pg


def _lying_next(pg):  # claims to be the last page while holding a full page
    pg["jobs"] = pg["jobs"][:50]
    pg["next_offset"] = None if len(pg["jobs"]) < 50 else pg["offset"] + 7
    return pg


def _dup(pg):  # the same id twice on one page (a row shifted between reads)
    pg["jobs"] = pg["jobs"][:-1] + pg["jobs"][:1]
    return pg


@zc
@zcc
@pytest.mark.parametrize("kw", (
    {"page_fail": 50},  # page 2 errors
    {"bad_page": _short_page},
    {"bad_page": _lying_next},
    {"bad_page": _dup},
), ids=("page2-error", "no-next-offset", "inconsistent-next", "duplicate-id"))
def test_zc_pagination_failure_is_unreadable_never_empty(tmp_path, site, cid, kw):
    fake = FakeCredits(site=site, before=60, **kw)
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and "not sent" in row["reason"], (kw, row["reason"])
    assert fake.zero_posts == 0 and fake.closed == [] and fake.ent["job_credits"] is None


@zc
@zcc
def test_zc_unverified_zero_balance_sends_no_post(tmp_path, site, cid):
    fake = FakeCredits(site=site, ignore_set=True)  # the staff set did not take: NULL = unmetered, a post would publish
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL", row["reason"]
    assert fake.posts == (1 if cid == "J4-NEG-004" else 0) and not fake.jobs  # only the pending leg posted


@zc
@zcc
def test_zc_unrelated_and_pre_existing_jobs_are_never_closed(tmp_path, site, cid):
    # the faulty Worker stores an untagged job while refusing; the employer already has jobs (J5-NEG-005 reuse job)
    fake = FakeCredits(site=site, before=55, extra=[(f"{site}:gj:other", "A real employer job")])
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and "no job is created" in zc_failed(row)
    assert fake.closed == [] and all(r["status"] == "live" for r in fake.rows.values())
    assert f"{site}:gj:other" in zc_failed(row)
    assert any("CLEAN-UP FAILED" in n and f"{site}:gj:other" in n for n in row["evidence"]["notes"])


@zc
@zcc
def test_zc_ambiguous_ids_are_never_closed(tmp_path, site, cid):
    # the refusal names an id that was already there before the post (a replayed / pre-existing job)
    fake = FakeCredits(site=site, before=2, return_id=f"{site}:gj:old0")
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and "no job is created" in zc_failed(row)
    assert fake.closed == [] and f"{site}:gj:old0" in zc_failed(row)


@zc
@zcc
def test_zc_multiple_unexpected_creations_close_only_this_runs_and_verify_each(tmp_path, site, cid):
    fake = FakeCredits(site=site, before=51, extra=[
        (f"{site}:gj:m1", POSTED), (f"{site}:gj:m2", POSTED), (f"{site}:gj:x", "Someone else's job"),
    ])
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and "no job is created" in zc_failed(row)
    assert sorted(fake.closed) == [f"{site}:gj:m1", f"{site}:gj:m2"]
    assert fake.rows[f"{site}:gj:x"]["status"] == "live"
    closes = [c for c in row["evidence"]["checks"] if c["name"] == "clean-up: job closed"]
    assert len(closes) == 2 and all(c["ok"] for c in closes)
    assert f"{site}:gj:x" in zc_failed(row)


@zc
@zcc
def test_zc_response_id_absent_from_baseline_is_closed_and_verified(tmp_path, site, cid):
    fake = FakeCredits(site=site, before=1, extra=[(f"{site}:gj:r", "untitled")], return_id=f"{site}:gj:r")
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and fake.closed == [f"{site}:gj:r"]
    assert [c["ok"] for c in row["evidence"]["checks"] if c["name"] == "clean-up: job closed"] == [True]


@zc
@zcc
def test_zc_failed_closure_verification_fails_the_case(tmp_path, site, cid):
    fake = FakeCredits(site=site, before=1, extra=[(f"{site}:gj:m1", POSTED)], close_works=False)
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and fake.closed == [f"{site}:gj:m1"]
    assert [c["ok"] for c in row["evidence"]["checks"] if c["name"] == "clean-up: job closed"] == [False]
    assert any("CLEAN-UP FAILED" in n and f"{site}:gj:m1" in n for n in row["evidence"]["notes"])


@zc
@zcc
def test_zc_unreadable_list_after_the_post_fails_clean_up(tmp_path, site, cid):
    fake = FakeCredits(site=site, before=60, page_fail=50, page_fail_after_post=True)
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL" and fake.zero_posts == 1 and fake.closed == []
    assert "clean-up: the job list is read after the post" in zc_failed(row)


@zc
@zcc
@pytest.mark.parametrize("how", ("put", "read"))
def test_zc_failed_entitlement_restoration_fails_the_case_loudly(tmp_path, site, cid, how):
    fake = FakeCredits(site=site, restore_fail=how)
    row = zc_run(tmp_path, fake, cid, site)
    assert row["status"] == "FAIL", row["reason"]
    assert [c["ok"] for c in row["evidence"]["checks"] if c["name"] == "clean-up: the employer's entitlements are put back"][-1] is False
    assert row["reason"].startswith("CLEAN-UP FAILED") or "entitlements are put back" in row["reason"]


@zc
def test_employer_post_answering_2xx_without_an_id_is_a_loud_clean_up_failure(monkeypatch, site):
    # J5-NEG-005 fixture path: a created job the response does not name would leak silently (old: BLOCKED "did not go live")
    fake = FakeEmpPost(no_id=True)
    row = run_w(monkeypatch, "J5-NEG-005", fake, site=site)
    assert row["status"] == "FAIL" and row["reason"].startswith("CLEAN-UP FAILED"), row["reason"]
    assert "no job id" in row["reason"] and not fake.applied_to and fake.closed == []
