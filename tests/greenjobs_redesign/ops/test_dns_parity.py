"""DNS parity guard (dns_parity.py): every 'must not alert' case has a sibling that must alert."""

from __future__ import annotations

import pytest

import dns_parity as P


@pytest.mark.parametrize("label,fx,must,needle", P.scenarios(), ids=[s[0] for s in P.scenarios()])
def test_scenario(label, fx, must, needle, tmp_path):
    out = P.run_fixture(fx, tmp_path / "s.json")
    r = out["state"]["domains"][P.FIX_DOM]
    assert out["drift"] is must, out["lines"]
    assert needle in "; ".join(r["drift"])
    if label.startswith("(e)"):
        assert any("localhost" in x for x in r["excluded"])


def test_www_alerts_on_second_consecutive_failure_only(tmp_path):
    st = tmp_path / "s.json"
    assert not P.run_fixture(P.fixture(www=503), st)["drift"]
    assert P.run_fixture(P.fixture(www=503), st)["drift"]
    assert not P.run_fixture(P.fixture(), st)["drift"]  # recovery resets the streak


def test_lookup_timeout_is_unknown_not_missing_then_alerts_after_3_runs(tmp_path):
    st = tmp_path / "s.json"
    fx = P.fixture(fail={("ftp." + P.FIX_DOM, "A")})
    for i in range(2):
        out = P.run_fixture(fx, st)
        assert not out["drift"] and "lookups unknown" in out["lines"][0]
    assert "lookups unknown 3 runs" in P.run_fixture(fx, st)["lines"][0]


def test_old_ns_mid_move_is_ok_and_reverting_after_cloudflare_alerts(tmp_path):
    st = tmp_path / "s.json"
    fx = P.fixture(rdap=P.FIX_OLD_NS)
    fx["live"][(P.FIX_DOM, "NS")] = [n + "." for n in P.FIX_OLD_NS]
    out = P.run_fixture(fx, st)
    assert not out["drift"] and "registry=old" in out["lines"][0]
    assert not P.run_fixture(P.fixture(), st)["drift"]  # moved
    assert "went back" in P.run_fixture(fx, st)["lines"][0]


def test_exclusions_need_a_reason(tmp_path):
    p = tmp_path / "x.json"
    p.write_text('{"exclusions": [{"domain": "a", "name_regex": "x", "type": "A", "scope": "values", "reason": ""}]}')
    with pytest.raises(ValueError):
        P.load_exclusions(p)
    assert all(e["reason"] for e in P.load_exclusions())  # the shipped file


def test_cloudflare_client_is_get_only():
    ro = P.ReadOnlyCF.__new__(P.ReadOnlyCF)
    for m in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(PermissionError):
            ro.call(m, "/zones/x/dns_records")


def test_normalisation():
    assert P.norm_value("TXT", '"v=spf1 a" " -all"') == P.norm_value("TXT", "v=spf1 a -all")
    assert P.norm_value("TXT", "ABC") != P.norm_value("TXT", "abc")  # DKIM/ACME are case-sensitive
    assert P.norm_value("MX", "010 Mail.Example.COM.") == "10 mail.example.com"
    assert P.cf_value({"type": "SRV", "content": "0 443 t.example", "priority": 0,
                       "data": {"priority": 0, "weight": 0, "port": 443, "target": "T.example."}}) == P.norm_value("SRV", "0 0 443 t.example.")


def test_new_cf_record_not_yet_visible_is_a_note_but_a_wrong_value_alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "FIX_EXCLUSIONS", P.FIX_EXCLUSIONS + [
        {"domain": P.FIX_DOM, "name_regex": r"(^|\.)send\.", "type": "*", "scope": "extra_in_cf", "reason": "fixture: new"}])
    fx = P.fixture()
    fx["cf"] = fx["cf"] + [{"type": "TXT", "name": "send.send." + P.FIX_DOM, "content": '"v=spf1 include:amazonses.com ~all"'}]
    st = tmp_path / "a.json"
    out = P.run_fixture(fx, st, "2026-11-26T16:00:00Z")
    assert not out["drift"] and "not yet visible" in out["lines"][0]
    assert not P.run_fixture(fx, st, "2026-11-27T16:00:00Z")["drift"]  # 24 h: still a note
    late = P.run_fixture(fx, st, "2026-11-28T16:00:00Z")  # 48 h: the ceiling
    assert late["drift"] and "still not visible" in late["lines"][0]
    fx["live"][("send.send." + P.FIX_DOM, "TXT")] = ["v=spf1 -all"]
    assert P.run_fixture(fx, tmp_path / "b.json")["drift"]


def test_registry_reverting_alerts_even_while_resolvers_cache_cloudflare(tmp_path):
    st = tmp_path / "s.json"
    assert not P.run_fixture(P.fixture(), st)["drift"]
    fx = P.fixture(rdap=P.FIX_OLD_NS)  # registry flipped back, resolvers still answer Cloudflare
    assert "registry nameservers went back" in P.run_fixture(fx, st)["lines"][0]


def test_partial_run_keeps_other_domains_state(tmp_path):
    st = tmp_path / "s.json"
    P.run_fixture(P.fixture(www=503), st)  # www streak 1 for the fixture domain
    C = P.C
    C.write_json(st, {**C.read_json(st), "domains": {**C.read_json(st)["domains"], "other.example": {"www_fail_streak": 1}}})
    P.run_fixture(P.fixture(www=503), st)
    d = C.read_json(st)["domains"]
    assert d["other.example"]["www_fail_streak"] == 1 and d[P.FIX_DOM]["www_fail_streak"] == 2
