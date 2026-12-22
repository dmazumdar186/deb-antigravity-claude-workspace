"""release_scope_gate.py: offline fixtures only (no network). A fake GET transport serves a good site; each test breaks
one deliverable and proves the gate catches it (a silent no-op would look like a pass).
"""

import json

import pytest

import release_scope_gate as g

STG = g.load_env("staging-gj")
HOSTS = g.load_hosts()
SHA = "f9481d66dbe1044708fe2beff1cf86f6eea90ca6"

GOOD_JS = (
    "var BOARDS = {\n"
    + ",\n".join(
        f"    {k}: ['{k}', '{h}', 'x', 1, 2]"
        for k, h in (
            ("conservationjobs", "86540b66"),
            ("ecologyjobs", "5a61c0a8"),
            ("environmentaljobs", "5f8bdbde"),
            ("renewableenergyjobs", "d60c01a9"),
            ("solarjobs", "5f170829"),
            ("wastejobs", "3f21a39b"),
            ("waterjobs", "5775fb1a"),
            ("windjobs", "4b4dc08e"),
        )
    )
    + "\n};"
)


def page(network=g.NETWORK_NEW, linkedin=g.LINKEDIN, bcorp=True, year="2026", extra=""):
    b = (
        (
            f'<a class="hdr__bcorp-link" href="{g.BCORP_URL}" rel="noopener"><img src="/assets/bcorp.svg" '
            f'alt="{g.BCORP_ALT}"></a>'
        )
        if bcorp
        else ""
    )
    return (
        f'<html><head><link rel="stylesheet" href="/assets/styles.css"></head><body data-root="../../">'
        f'<header class="hdr">{b}<a class="logo"><img src="/assets/logo.svg"></a></header>{extra}'
        f'<footer><p>{network}</p><a href="{linkedin}">LinkedIn</a>'
        f"<p>Gaia Talent Ltd, trading as GreenJobs, Head Office: Ennis Digital Hub, Ennis</p>"
        f"<p>© 2008–{year} Gaia Talent Ltd, trading as GreenJobs</p></footer>"
        f'<script src="/assets/main.js"></script></body></html>'
    )


def site(over=None):
    over = over or {}

    def transport(url, headers):
        if url in over:
            return over[url](url, headers) if callable(over[url]) else over[url]
        path = g.urlsplit(url).path
        if path.endswith("styles.css"):
            return g.Resp(
                200,
                {"content-type": "text/css"},
                'body{font-family:"Nunito",sans-serif}',
                url,
            )
        if path.endswith("main.js"):
            return g.Resp(200, {"content-type": "text/javascript"}, GOOD_JS, url)
        if "/assets/boards/" in path:
            return g.Resp(200, {"content-type": "image/jpeg"}, "", url)
        if path in ("/ie/", "/uk/"):
            return g.Resp(200, {}, page(extra=f"<p>{g.BCORP_NOTE_NEW}</p>"), url)
        if path.endswith("/account/"):
            return g.Resp(
                200, {}, '<form action="/uk/account/sign-in" method="post"></form>', url
            )
        return g.Resp(200, {}, page(), url)

    return transport


def go(transport, environ=None, console=lambda: {"/uk/": []}, access=None):
    hosts = {g.urlsplit(u).hostname for u in STG["board_urls"].values()}
    http = g.Http(access or {}, hosts, transport)
    return g.run("staging-gj", SHA, http, STG, HOSTS, console, None, environ or {})


def test_sixteen_hosts_from_the_forward_map():
    assert len(HOSTS) == 16 and len({h["board"] for h in HOSTS}) == 8


def test_good_site_passes_deliverables_but_identity_is_blocked_without_sessions():
    rep = go(site())
    assert all(
        c["status"] == "PASS" for hc in rep["hosts"].values() for c in hc.values()
    )
    assert rep["deliverables"]["same_presentation"]["status"] == "PASS"
    assert rep["regression_floor"]["staff_200"]["status"] == "BLOCKED"
    assert rep["verdict"] == "BLOCKED"  # never PASS without the session files


@pytest.mark.parametrize(
    "kw,check",
    [
        ({"linkedin": "https://www.linkedin.com/company/greenjobs"}, "linkedin"),
        ({"bcorp": False}, "bcorp_logo"),
        (
            {
                "network": "The GreenJobs Network of Websites: job boards wholly dedicated"
            },
            "wording_network",
        ),
        ({"year": "x"}, "footer"),
    ],
)
def test_each_broken_deliverable_fails(kw, check):
    url = g.host_page_url(STG, "staging-gj", HOSTS[3])
    rep = go(site({url: g.Resp(200, {}, page(**kw), url)}))
    assert rep["hosts"][HOSTS[3]["host"]][check]["status"] == "FAIL"
    assert rep["verdict"] == "FAIL"


def test_old_bcorp_note_fails():
    u = STG["board_urls"]["uk"] + "/uk/"
    rep = go(
        site(
            {u: g.Resp(200, {}, page(extra=f"<p>{g.BCORP_NOTE_OLD} for social</p>"), u)}
        )
    )
    assert rep["deliverables"]["wording_bcorp_note[uk]"]["status"] == "FAIL"


def test_typography_and_board_logo_and_presentation():
    assert g.check_typography(["body{font-family:Arial}"])["status"] == "FAIL"
    js = GOOD_JS.replace("windjobs: ['windjobs', '4b4dc08e'", "nope: ['x', '4b4dc08e'")
    t = site()
    rep = go(lambda u, h: g.Resp(200, {}, js, u) if u.endswith("main.js") else t(u, h))
    wind = [h["host"] for h in HOSTS if h["board"] == "windjobs"]
    assert all(rep["hosts"][w]["board_logo"]["status"] == "FAIL" for w in wind)
    url = g.host_page_url(STG, "staging-gj", HOSTS[0])
    rep = go(
        site(
            {
                url: g.Resp(
                    200,
                    {},
                    page(extra="").replace('class="logo"', 'class="logo2"'),
                    url,
                )
            }
        )
    )
    assert rep["deliverables"]["same_presentation"]["status"] == "FAIL"


def test_access_wall_is_blocked_not_pass_and_headers_only_to_staging_hosts():
    seen = []

    def wall(url, headers):
        seen.append((g.urlsplit(url).hostname, "CF-Access-Client-Id" in headers))
        return g.Resp(403, {}, "<html>cloudflareaccess", url)

    rep = go(wall, access={"CF-Access-Client-Id": "id", "CF-Access-Client-Secret": "s"})
    assert rep["verdict"] == "BLOCKED"
    assert all(sent for host, sent in seen if host.endswith("pages.dev"))
    http = g.Http(
        {"CF-Access-Client-Id": "id"},
        {"greenjobs-gj-stg-uk.pages.dev"},
        lambda u, h: g.Resp(200, h, "", u),
    )
    assert (
        "CF-Access-Client-Id"
        not in http.get("https://www.greenjobs.co.uk/").headers.get(
            "cf-access-client-id", ""
        )
        and http.get("https://www.greenjobs.co.uk/").headers.get("cf-access-client-id")
        is None
    )


def test_network_error_is_blocked_and_carries_no_secret():
    def boom(url, headers):
        raise ConnectionError(
            "secret-value-should-not-leak " + headers.get("CF-Access-Client-Secret", "")
        )

    rep = go(
        boom,
        access={"CF-Access-Client-Id": "id", "CF-Access-Client-Secret": "TOPSECRET"},
    )
    assert rep["verdict"] == "BLOCKED" and "TOPSECRET" not in json.dumps(rep)


def test_console_new_errors_against_baseline():
    assert (
        g.judge_console(
            {"/uk/": ["Uncaught x at https://a.dev/1.js:3"]},
            {"/uk/": ["Uncaught x at https://b.co/1.js:9"]},
        )["status"]
        == "PASS"
    )
    assert (
        g.judge_console({"/uk/": ["TypeError: boom"]}, {"/uk/": []})["status"] == "FAIL"
    )

    def broken():
        raise RuntimeError("playwright not installed")

    assert (
        go(site(), console=broken)["regression_floor"]["console_errors"]["status"]
        == "BLOCKED"
    )


def test_identity_reuses_matrix_signin(monkeypatch):
    import matrix_signin as ms

    calls = []

    def ident(self, role, fresh=False):
        calls.append(role)
        if role == "nonstaff":
            raise ms.Blocked("nonstaff session expired")
        return object()

    monkeypatch.setattr(ms.Ctx, "identity", ident)
    monkeypatch.setattr(
        ms, "load_session_inputs", lambda environ=None: {"staff": 1, "nonstaff": 1}
    )
    out = g.identity_checks("staging-gj", STG)
    assert (
        out["staff_200"]["status"] == "PASS"
        and out["nonstaff_403"]["status"] == "BLOCKED"
    )
    assert calls == ["staff", "nonstaff"]
    assert (
        g.identity_checks("production", g.load_env("production"))["staff_200"]["status"]
        == "N/A"
    )


def test_production_checks_the_forward_redirect():
    prod = g.load_env("production")
    h = HOSTS[0]
    base = site()

    def t(url, headers):
        if url == f"https://{h['host']}/":
            return g.Resp(
                301,
                {"location": "https://www.greenjobs.co.uk/uk/jobs/?board=wrong"},
                "",
                url,
            )
        return base(url, headers)

    rep = g.run(
        "production", SHA, g.Http({}, set(), t), prod, [h], lambda: {}, None, {}
    )
    assert rep["hosts"][h["host"]]["forward"]["status"] == "FAIL"


REL_PASS = {"gate": "greenjobs_release_scope", "sha": SHA, "verdict": "PASS"}
ACCEPT = "[failed] J1-X-001 FAIL and not COVERED_BY_TEST: ['no touched capability lists it']"


def maint(problems, **kw):
    import datetime as dt

    m = {
        "gate": "staging_evidence_maintenance",
        "sha": SHA,
        "evaluated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "problems": problems,
    }
    m.update(kw)
    return m


def test_judge_lets_only_out_of_scope_acceptance_through_and_blocks_everything_else():
    assert g.judge(REL_PASS, maint([ACCEPT]), SHA) == (True, [])
    assert g.judge(REL_PASS, maint([]), SHA) == (True, [])
    for bad in (
        "[provenance] run_id x",
        "[sha] wrong",
        "[stale] old",
        "[ci] job red",
        "[impact] x",
        "[smoke] x",
        "[incomplete] evidence ran registry abc, this sha has def",
        "[artifact] x",
        "[baseline] x",
        # audit 19 Dec findings 1-2: required / baseline safety / protection / unverifiable / unknown all block
        "[failed] J1-B-002 required: FAIL (baseline safety case)",
        "[failed] J1-B-003 required: NOT_RUN",
        "[incomplete] J2-A required: FAIL missing sites ['ie']",
        "[protection] P-1 protection missing or not PASS: ['x']",
        "[unverifiable] U-1: production_only, no post-deploy runner and no named protection",
        "[failed] 3 pre_deploy case(s): ['a']",
        "[failed] x",
        "[failed] J1-X-001 FAIL and not COVERED_BY_TEST: (baseline safety case)",
        "[brand_new_class] J1-X-001 FAIL and not COVERED_BY_TEST: []",
        "no class prefix at all",
    ):
        ok, why = g.judge(REL_PASS, maint([ACCEPT, bad]), SHA)
        assert not ok and why, bad


def test_judge_blocks_maintenance_crash_stale_or_other_sha():
    assert not g.judge(REL_PASS, maint([]), SHA, gate_rc=1)[0]
    assert g.judge(REL_PASS, maint([]), SHA, gate_rc=0)[0]
    assert not g.judge(REL_PASS, maint([], sha="0" * 40), SHA)[0]
    assert not g.judge(REL_PASS, maint([], evaluated_at="2026-01-01T00:00:00+00:00"), SHA)[0]
    assert not g.judge(REL_PASS, maint([], evaluated_at=None), SHA)[0]
    assert not g.judge(REL_PASS, maint([], gate="other"), SHA)[0]
    assert not g.judge(REL_PASS, {"problems": []}, SHA)[0]


def test_load_hosts_enforces_exactly_sixteen(tmp_path, monkeypatch):
    full = json.loads(g.FORWARD_MAP.read_text(encoding="utf-8"))
    for doms in (full["domains"][:-1], full["domains"] + full["domains"][:1]):
        p = tmp_path / "fm.json"
        p.write_text(json.dumps({**full, "domains": doms}))
        monkeypatch.setattr(g, "FORWARD_MAP", p)
        with pytest.raises(ValueError):
            g.load_hosts()


def test_cli_run_is_blocked_when_hosts_are_not_sixteen(tmp_path, monkeypatch):
    p = tmp_path / "fm.json"
    p.write_text(json.dumps({"domains": []}))
    monkeypatch.setattr(g, "FORWARD_MAP", p)
    out = tmp_path / "o.json"
    rc = g._cli(["run", "--env", "staging-gj", "--sha", SHA, "--out", str(out), "--no-browser"])
    assert rc == 1 and json.loads(out.read_text())["verdict"] == "BLOCKED"


def test_judge_requires_release_pass_for_this_sha():
    assert not g.judge({**REL_PASS, "verdict": "BLOCKED"}, maint([]), SHA)[0]
    assert not g.judge({**REL_PASS, "sha": "0" * 40}, maint([]), SHA)[0]
    assert not g.judge(None, maint([]), SHA)[0]
    assert not g.judge(REL_PASS, None, SHA)[0]


def test_cli_judge_exit_codes(tmp_path):
    r, m = tmp_path / "r.json", tmp_path / "m.json"
    r.write_text(json.dumps(REL_PASS))
    m.write_text(json.dumps(maint([ACCEPT])))
    assert (
        g._cli(["judge", "--release", str(r), "--maintenance", str(m), "--sha", SHA])
        == 0
    )
    m.write_text(json.dumps(maint([])))
    assert (
        g._cli(["judge", "--release", str(r), "--maintenance", str(m), "--sha", SHA,
                "--maintenance-rc", "3"])
        == 1
    )
    m.write_text(json.dumps(maint(["[failed] x"])))
    assert (
        g._cli(["judge", "--release", str(r), "--maintenance", str(m), "--sha", SHA])
        == 1
    )
    m.write_text(json.dumps(maint(["[provenance] x"])))
    assert (
        g._cli(["judge", "--release", str(r), "--maintenance", str(m), "--sha", SHA])
        == 1
    )
    assert (
        g._cli(["judge", "--release", str(r), "--maintenance", str(m), "--sha", "abc"])
        == 2
    )


def test_operator_identity_exception_is_excepted_never_pass_and_only_without_a_session():
    out = g.identity_checks("staging-gj", STG, environ={g.IDENTITY_EXCEPTION_VAR: "operator 19 Dec"})
    assert {v["status"] for v in out.values()} == {g.EXCEPTED}
    assert all("NOT RUN" in v["detail"] and "operator 19 Dec" in v["detail"] for v in out.values())
    assert g.overall([g.PASS, g.EXCEPTED]) == g.PASS
    assert g.overall([g.EXCEPTED, g.BLOCKED]) == g.BLOCKED
    assert g.overall([g.EXCEPTED, g.FAIL]) == g.FAIL
    blank = g.identity_checks("staging-gj", STG, environ={g.IDENTITY_EXCEPTION_VAR: "  "})
    assert {v["status"] for v in blank.values()} == {g.BLOCKED}
    prod = g.identity_checks("production", g.load_env("production"), environ={g.IDENTITY_EXCEPTION_VAR: "x"})
    assert {v["status"] for v in prod.values()} == {g.NA}


def test_identity_exception_does_not_mask_a_provided_session(monkeypatch):
    import matrix_signin as ms

    def ident(self, role, fresh=False):
        raise ms.Blocked("expired")

    monkeypatch.setattr(ms.Ctx, "identity", ident)
    monkeypatch.setattr(ms, "load_session_inputs", lambda environ=None: {"staff": 1, "nonstaff": 1})
    out = g.identity_checks("staging-gj", STG, environ={g.IDENTITY_EXCEPTION_VAR: "operator 19 Dec"})
    assert {v["status"] for v in out.values()} == {g.BLOCKED}


# --- operator-deferred cases: one sha, ten ids, exact status only (20 Dec 2026) ---------------------------------
DSHA = g.DEFERRED_SHA
DREL = {"gate": "greenjobs_release_scope", "sha": DSHA, "verdict": "PASS"}
DEFERRED = [f"[failed] {c} required: {s}" for c, s in g.DEFERRED_CASES.items()]


def test_deferred_cases_are_exactly_the_ten_of_run_50624197496():
    assert DSHA == "0257fcc43531ca6bdfcdde117d567376c73e78c5" and len(g.DEFERRED_CASES) == 10
    assert sorted(DEFERRED) == sorted(
        [
            "[failed] J1-SIGNIN-007 required: FAIL",
            "[failed] J1-SIGNIN-012 required: FAIL",
            "[failed] J1-COMPANY-004 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-003 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-004 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-005 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-006 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-007 required: FAIL",
            "[failed] J1-PERM-001 required: FAIL",
            "[failed] J2-APPS-002 required: FAIL",
        ]
    )


def test_judge_lets_the_ten_deferred_cases_through_for_that_sha_only():
    assert g.judge(DREL, maint(DEFERRED, sha=DSHA), DSHA) == (True, [])
    # any other sha: every one of the ten still blocks
    ok, why = g.judge(REL_PASS, maint(DEFERRED), SHA)
    assert not ok and len(why) == 10


def test_deferred_exception_is_narrow():
    for bad in (
        "[failed] J1-SIGNIN-007 required: NOT-BUILT",  # status differs from the recorded run
        "[failed] J1-COMPANY-004 required: FAIL",
        "[failed] J1-SIGNIN-007 required: FAIL (baseline safety case)",
        "[failed] J1-SIGNIN-008 required: FAIL",  # not in the list
        "[failed] J2-ISOLATION-001 required: FAIL",
        "[incomplete] J1-SIGNIN-007 required: FAIL missing sites ['ie']",
        "[failed] J1-SIGNIN-007 required: FAIL\n[failed] J6-SEC-001 required: FAIL",
        "x [failed] J1-SIGNIN-007 required: FAIL",
        "[ci] job red",
    ):
        assert g.deferred_case(bad, DSHA) is None, bad
        ok, why = g.judge(DREL, maint(DEFERRED + [bad], sha=DSHA), DSHA)
        assert not ok and len(why) == 1, bad
    assert g.deferred_case(DEFERRED[0], DSHA.upper()) is None
    assert g.deferred_case(None, DSHA) is None and g.deferred_case(["x"], DSHA) is None
    # still needs the release-scope PASS, a clean gate exit rule and this sha's report
    assert not g.judge({**DREL, "verdict": "BLOCKED"}, maint(DEFERRED, sha=DSHA), DSHA)[0]
    assert not g.judge(DREL, maint(DEFERRED), DSHA)[0]


def test_cli_judge_prints_deferred_as_excepted_never_pass(tmp_path, capsys):
    r, m = tmp_path / "r.json", tmp_path / "m.json"
    r.write_text(json.dumps(DREL))
    m.write_text(json.dumps(maint(DEFERRED, sha=DSHA)))
    rc = g._cli(["judge", "--sha", DSHA, "--release", str(r), "--maintenance", str(m)])
    out = capsys.readouterr().out
    assert rc == 0 and out.count("EXCEPTED, operator-deferred for 0257fcc43531 only, not passed") == 10


# --- second operator-deferred set: the erase release sha, six ids, exact status only (22 Dec 2026) -------------------
ESHA = g.DEFERRED_ERASE_SHA
EREL = {"gate": "greenjobs_release_scope", "sha": ESHA, "verdict": "PASS"}
EDEFERRED = [f"[failed] {c} required: {s}" for c, s in g.DEFERRED_ERASE_CASES.items()]


def test_erase_deferred_cases_are_exactly_the_six_of_run_51011098404():
    assert ESHA == "3e14b529914f332073870449295acf7aa32cbe7b"
    assert sorted(EDEFERRED) == sorted(
        [
            "[failed] J1-SIGNIN-007 required: FAIL",
            "[failed] J1-COMPANY-004 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-003 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-004 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-005 required: NOT-BUILT",
            "[failed] J1-ACCOUNTS-006 required: NOT-BUILT",
        ]
    )
    assert set(g.DEFERRED_BY_SHA) == {DSHA, ESHA}
    # a subset of the first exception, with the same recorded statuses: nothing new is excepted
    assert all(g.DEFERRED_CASES[c] == s for c, s in g.DEFERRED_ERASE_CASES.items())


def test_judge_lets_the_six_through_for_the_erase_sha_only():
    assert g.judge(EREL, maint(EDEFERRED, sha=ESHA), ESHA) == (True, [])
    ok, why = g.judge(REL_PASS, maint(EDEFERRED), SHA)
    assert not ok and len(why) == 6


def test_erase_exception_does_not_inherit_the_other_four():
    four = [p for p in DEFERRED if p not in EDEFERRED]
    assert len(four) == 4
    for bad in four + [
        "[failed] J1-SIGNIN-007 required: NOT-BUILT",
        "[failed] J1-COMPANY-004 required: FAIL",
        "[failed] J2-ISOLATION-001 required: FAIL",
        "[failed] J6-SMOKE-001 required: FAIL",
        "[incomplete] J1-SIGNIN-007 required: FAIL missing sites ['ie']",
        "[failed] J1-SIGNIN-007 required: FAIL (baseline safety case)",
    ]:
        assert g.deferred_case(bad, ESHA) is None, bad
        ok, why = g.judge(EREL, maint(EDEFERRED + [bad], sha=ESHA), ESHA)
        assert not ok and len(why) == 1, bad
    assert g.deferred_case(EDEFERRED[0], ESHA[:12]) is None
    assert g.deferred_case(EDEFERRED[0], None) is None and g.deferred_case(EDEFERRED[0], ["x"]) is None
    # the first sha keeps its ten, unchanged
    assert all(g.deferred_case(p, DSHA) for p in DEFERRED)
    assert not g.judge({**EREL, "verdict": "BLOCKED"}, maint(EDEFERRED, sha=ESHA), ESHA)[0]
