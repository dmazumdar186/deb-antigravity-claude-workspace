"""Offline tests for routing_matrix (no network): a fixed world passes, the 14 Dec incident world fails exactly
the cross-edition cases, POSTs are empty and credential-free, the budget cap holds, record -> replay round-trips.
"""

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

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
import routing_matrix as rm

LANG = {"ie": "en-IE", "uk": "en-GB"}


class World:
    """Synthetic board hosts. fixed=True: the approved Worker fix; False: production as on 14 Dec."""

    def __init__(self, env: str = "live", fixed: bool = True):
        self.cfgs = rm.env_cfgs(env)
        self.fixed = fixed
        self.site_of = {}
        self.apex = set()
        for s, c in self.cfgs.items():
            self.site_of[urlsplit(c.www).hostname] = s
            if c.apex:
                self.site_of[urlsplit(c.apex).hostname] = s
                self.apex.add(urlsplit(c.apex).hostname)
        self.sent = []

    def page(self, seg, switch, forms, data_page="account"):
        links = "".join(
            f'<a data-edswitch="{e}" hreflang="{LANG[e]}" href="{h}">x</a>'
            for e, h in switch.items()
        )
        fs = "".join(f'<form method="post" action="{a}"></form>' for a in forms)
        return rm.Resp(
            200,
            {"content-type": "text/html; charset=utf-8"},
            f'<html lang="{LANG[seg]}"><body data-edition="{seg}" data-page="{data_page}">'
            f'<form method="dialog"></form><form data-signup></form>{fs}{links}</body></html>',
        )

    def send(self, method, url):
        self.sent.append((method, url))
        p = urlsplit(url)
        h, path, q = p.hostname, p.path, p.query
        site = self.site_of[h]
        www = self.cfgs[site].www
        if h in self.apex:
            return rm.Resp(
                301 if method in ("GET", "HEAD") else 308,
                {"location": f"{www}{path}" + (f"?{q}" if q else "")},
            )
        seg = path.split("/")[1] if path.count("/") >= 1 else ""
        if seg in ("ie", "uk") and seg != site:
            if self.fixed and path != f"/{seg}":
                tgt = self.cfgs[seg].www
                if method in ("GET", "HEAD"):
                    return rm.Resp(
                        301, {"location": f"{tgt}{path}" + (f"?{q}" if q else "")}
                    )
                acct = path == f"/{seg}/account" or path.startswith(f"/{seg}/account/")
                return rm.Resp(
                    303, {"location": f"{tgt}/{seg}/{'account/' if acct else ''}"}
                )
            return self.stale(method, path, seg, site)
        return self.own(method, path, seg, site, www)

    def own(self, method, path, seg, site, www):
        other = rm.other(site)
        switch_other = (
            f"{self.cfgs[other].www}/{other}/index.html"
            if self.fixed
            else f"{www}/{other}/index.html"
        )
        if path == f"/{seg}/account" or path.startswith(f"/{seg}/account/"):
            sub = path[len(f"/{seg}/account") :]
            if method in ("GET", "HEAD"):
                if sub == "":
                    return rm.Resp(301, {"location": f"/{seg}/account/"})
                if sub in ("/", "/register", "/register/"):
                    return self.page(
                        seg,
                        {seg: f"/{seg}/index.html", other: switch_other},
                        [f"/{seg}/account/sign-in", f"/{seg}/account/register"],
                    )
                return rm.Resp(404)
            if method != "POST":
                return rm.Resp(
                    405,
                    {"content-type": "application/json"},
                    '{"ok":false,"error":"method_not_allowed"}',
                )
            return rm.Resp(
                403, {"content-type": "application/json"}, '{"error":"csrf"}'
            )
        if path == f"/{seg}":
            return rm.Resp(308, {"location": f"/{seg}/"})
        if path in (f"/{seg}/", f"/{seg}/index.html", f"/{seg}/jobs/"):
            if method in ("GET", "HEAD"):
                return self.page(seg, {}, [], "home")
            return rm.Resp(405, {"access-control-allow-origin": "*"})
        return rm.Resp(404)

    def stale(self, method, path, seg, site):
        """Static Pages copy of the other edition (the incident): 200 pages, 405 on every write."""
        if method not in ("GET", "HEAD"):
            return rm.Resp(405, {"access-control-allow-origin": "*"})
        if path in (f"/{seg}", f"/{seg}/account", f"/{seg}/account/register"):
            return rm.Resp(
                308, {"location": path + "/", "access-control-allow-origin": "*"}
            )
        if path in (
            f"/{seg}/",
            f"/{seg}/index.html",
            f"/{seg}/jobs/",
            f"/{seg}/account/",
            f"/{seg}/account/register/",
        ):
            return self.page(
                seg,
                {site: f"../../{site}/account/index.html", seg: f"/{seg}/index.html"},
                ["sign-in"],
                "info",
            )
        return rm.Resp(404, {"access-control-allow-origin": "*"})


def run(world, env="live", **kw):
    return rm.execute(env, world, cfgs=world.cfgs, **kw)


def by_id(res):
    return {r["id"]: r for r in res["probes"]}


def test_cases_file_shape_and_matrix_coverage():
    cases = rm.load_cases()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)) == 19
    for c in cases:
        assert c["journey"] == "ROUTING" and c["needs"] == "live_ro"
        assert set(c["expect"]) <= set(rm.METHODS)
        assert set(c["expect"].values()) <= set(rm.CHECKS)
        if "see_other" in c["expect"].values():
            assert "see_other" in c
    # both hosts x own/other x 5 paths x 4 methods
    core = {
        (c["edition"], c["path"]): set(c["expect"])
        for c in cases
        if c["host"] == "www" and len(c["expect"]) == 4
    }
    for ed in ("own", "other"):
        for path in (
            "/{seg}/account/",
            "/{seg}/account/register",
            "/{seg}/account",
            "/{seg}/jobs/?rm=1",
            "/{seg}/",
        ):
            assert core[(ed, path)] == set(rm.METHODS), (ed, path)


def test_fixed_world_passes_within_budget():
    w = World("live", fixed=True)
    res = run(w)
    bad = [(r["id"], r["reason"]) for r in res["probes"] if r["status"] != "PASS"]
    assert bad == []
    assert res["counts"]["PASS"] == 98
    assert res["requests"] == len(w.sent) < 150
    assert rm.summary_line(res).startswith("routing_matrix PASS env=live probes=98")


def test_incident_world_fails_exactly_the_cross_edition_cases():
    res = run(World("live", fixed=False))
    failing = {i.split("/")[0] for i in res["failing"]}
    assert failing == {
        "RT-06",
        "RT-07",
        "RT-08",
        "RT-09",
        "RT-10",
        "RT-13",
        "RT-14",
        "RT-16",
    }
    assert res["counts"]["ERROR"] == 0
    rows = by_id(res)
    assert "status 200" in rows["RT-06/ie/GET"]["reason"]
    assert "status 405" in rows["RT-06/ie/POST"]["reason"]
    assert "www.greenjobs.ie/uk/index.html" in rows["RT-14/ie/GET"]["reason"]
    f16 = rows["RT-16/uk/GET"]["reason"]
    assert "'sign-in'" in f16 and "405" in f16
    # own-edition pages and forms stay green in the incident world
    for pid in ("RT-01/ie/GET", "RT-03/uk/HEAD", "RT-15/ie/GET", "RT-17/uk/GET"):
        assert rows[pid]["status"] == "PASS", rows[pid]
    assert rm.summary_line(res).startswith("routing_matrix FAIL")


def test_staging_skips_apex_and_passes():
    w = World("staging-gj", fixed=True)
    res = run(w, env="staging-gj")
    assert res["counts"] == {"PASS": 92, "FAIL": 0, "ERROR": 0, "SKIP": 6}
    assert not any("greenjobs.ie" in u for _, u in w.sent)


def test_wrong_edition_marker_fails():
    w = World("live", fixed=True)
    orig = w.page

    def swapped(seg, switch, forms, data_page="account"):
        return orig(rm.other(seg), switch, forms, data_page)

    w.page = swapped
    rows = by_id(run(w, cases=[c for c in rm.load_cases() if c["id"] == "RT-01"]))
    assert rows["RT-01/ie/GET"]["status"] == "FAIL"
    assert "data-edition='uk'" in rows["RT-01/ie/GET"]["reason"]


def test_pages_405_on_account_options_is_not_the_worker():
    w = World("live", fixed=True)
    real = w.send

    def send(method, url):
        if method == "OPTIONS" and "/account" in url:
            return rm.Resp(405, {"access-control-allow-origin": "*"})
        return real(method, url)

    w.send = send
    rows = by_id(run(w, cases=[c for c in rm.load_cases() if c["id"] == "RT-01"]))
    assert rows["RT-01/ie/OPTIONS"]["status"] == "FAIL"
    assert "not from the account Worker" in rows["RT-01/ie/OPTIONS"]["reason"]


def test_post_spec_is_empty_and_credential_free():
    h, body = rm.request_spec("POST")
    assert body == b""
    low = {k.lower() for k in h}
    assert not low & {"origin", "referer", "cookie", "authorization"}
    assert h["Content-Type"] == "application/x-www-form-urlencoded"
    for m in ("DELETE", "PUT", "PATCH"):
        with pytest.raises(ValueError):
            rm.request_spec(m)


def test_cap_stops_requests_and_errors_loud():
    w = World("live", fixed=True)
    res = run(w, cap=10)
    assert len(w.sent) == 10 and res["requests"] == 10
    assert res["counts"]["ERROR"] > 0
    assert any("request cap 10 reached" in r["reason"] for r in res["probes"])


def test_one_retry_on_network_error_then_pass():
    w = World("live", fixed=True)
    real = w.send
    state = {"n": 0}

    def flaky(method, url):
        state["n"] += 1
        if state["n"] == 1:
            raise TimeoutError("read timed out")
        return real(method, url)

    w.send = flaky
    res = run(w, cases=[c for c in rm.load_cases() if c["id"] == "RT-19"])
    assert res["counts"]["PASS"] == 2 and res["requests"] == 3


def test_persistent_5xx_is_error_after_one_retry():
    class Down:
        def send(self, method, url):
            return rm.Resp(503)

    w = World("live")
    res = rm.execute(
        "live",
        Down(),
        cases=[c for c in rm.load_cases() if c["id"] == "RT-19"],
        cfgs=w.cfgs,
    )
    assert res["requests"] == 4 and res["counts"]["FAIL"] == 2


def test_record_then_replay_offline(tmp_path):
    rec = {}
    first = run(World("live", fixed=False), record=rec)
    path = tmp_path / "rec.json"
    path.write_text(json.dumps({"responses": rec}))
    again = rm.execute("live", rm.FixtureTransport(str(path)))
    assert again["failing"] == first["failing"]
    assert again["counts"] == first["counts"]


def test_missing_fixture_is_error_not_pass():
    res = rm.execute(
        "live",
        rm.FixtureTransport({"responses": {}}),
        cases=[c for c in rm.load_cases() if c["id"] == "RT-19"],
    )
    assert res["counts"]["ERROR"] == 2


def test_reduce_html_keeps_only_asserted_tags():
    raw = (
        '<html lang="en-IE"><head><title>t</title></head><body data-edition="ie" class="x">'
        '<p>someone@example.com</p><form method="post" action="/ie/account/sign-in">'
        '<input name="email" value="someone@example.com"></form>'
        '<a data-edswitch="uk" href="https://b/uk/">UK</a></body></html>'
    )
    out = rm.reduce_html(raw)
    assert "example.com" not in out and "title" not in out
    t = rm.parse(out)
    assert t.html["lang"] == "en-IE" and t.body["data-edition"] == "ie"
    assert t.forms[0]["action"] == "/ie/account/sign-in"
    assert t.switch[0]["href"] == "https://b/uk/"


def test_plan_mode_sends_nothing(capsys):
    assert rm.main(["--env", "staging-gj"]) == 0
    assert "no network sent" in capsys.readouterr().out


def test_write_on_get_only_page_may_404_but_never_5xx():
    w = World("live", fixed=True)
    real = w.send
    status = {"code": 404}

    def send(method, url):
        if method in ("POST", "OPTIONS") and url.endswith("/ie/"):
            return rm.Resp(status["code"], {"content-type": "application/json"}, "{}")
        return real(method, url)

    w.send = send
    only = [c for c in rm.load_cases() if c["id"] == "RT-05"]
    assert by_id(run(w, cases=only))["RT-05/ie/POST"]["status"] == "PASS"
    status["code"] = 502
    assert by_id(run(w, cases=only))["RT-05/ie/POST"]["status"] == "FAIL"


FIX = Path(__file__).resolve().parent / "fixtures"


def test_recorded_production_14_dec_fails_only_the_cross_edition_cases():
    """Replay of the live production run on 14 Dec 2026 (before the Worker fix deploy): no network."""
    res = rm.execute(
        "live", rm.FixtureTransport(str(FIX / "routing_live_2026-12-14.json"))
    )
    assert res["counts"] == {"PASS": 52, "FAIL": 46, "ERROR": 0, "SKIP": 0}
    assert {i.split("/")[0] for i in res["failing"]} == {
        "RT-06",
        "RT-07",
        "RT-08",
        "RT-09",
        "RT-10",
        "RT-13",
        "RT-14",
        "RT-16",
    }


def test_recorded_staging_14_dec_runs_the_fix():
    """Staging on 14 Dec 2026 runs the fix: every cross-edition, switch-link and form case passes. The four
    recorded failures are bare /ie and /uk (no trailing slash) answering the Worker's 404 there."""
    res = rm.execute(
        "staging-gj",
        rm.FixtureTransport(str(FIX / "routing_staging-gj_2026-12-14.json")),
    )
    assert res["counts"] == {"PASS": 88, "FAIL": 4, "ERROR": 0, "SKIP": 6}
    assert sorted(res["failing"]) == [
        "RT-12/ie/GET",
        "RT-12/uk/GET",
        "RT-13/ie/GET",
        "RT-13/uk/GET",
    ]


def test_empty_selection_is_error_not_green():
    res = rm.execute("live", rm.FixtureTransport({"responses": {}}), cases=[])
    assert res["counts"]["PASS"] == 0 and not res["failing"]
    assert res["verdict"] == "ERROR"
    assert res["verdict_reason"] == "0 probes passed: 0 skipped"
    assert "routing_matrix ERROR" in rm.summary_line(res)


def test_all_skip_selection_exits_1(tmp_path, capsys):
    """Staging has no apex host: RT-17..19 are all SKIP, which must not exit 0."""
    rc = rm.main(
        [
            "--env",
            "staging-gj",
            "--fixtures",
            str(FIX / "routing_staging-gj_2026-12-14.json"),
            "--cases",
            "RT-17,RT-18,RT-19",
            "--out",
            str(tmp_path / "out.json"),
        ]
    )
    out = capsys.readouterr().out
    assert rc == 1
    assert "routing_matrix ERROR" in out and "pass=0" in out and "skip=6" in out
    assert "0 probes passed: 6 skipped" in out
    assert json.loads((tmp_path / "out.json").read_text())["verdict"] == "ERROR"


def test_off_board_form_action_fails_without_sending():
    w = World("live", fixed=True)
    orig = w.page

    def off_board(seg, switch, forms, data_page="account"):
        if forms:
            forms = ["https://evil.example.net/collect"] + list(forms)
        return orig(seg, switch, forms, data_page)

    w.page = off_board
    only = [c for c in rm.load_cases() if c["id"] == "RT-15"]
    res = run(w, cases=only)
    assert not any("evil.example.net" in u for _, u in w.sent)
    fails = [r for r in res["probes"] if r["status"] == "FAIL"]
    assert fails and all(
        "form action points off-board: evil.example.net" in r["reason"] for r in fails
    )
    assert res["verdict"] == "FAIL"
