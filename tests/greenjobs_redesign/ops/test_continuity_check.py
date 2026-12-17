"""Offline tests for ops/continuity_check.py: every check's OK/WARN/FAIL/UNKNOWN path and the exit-code roll-up.

No network: every transport (HTTP GET, TLS fetch, Resend lister, gh, R2) is a fake.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import continuity_check as CC
import pytest

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeGet:
    """Routes URL substrings to (status, json-able body)."""

    def __init__(self, routes: dict[str, tuple[int, object]]):
        self.routes, self.urls = routes, []

    def __call__(self, url, headers, timeout):
        self.urls.append(url)
        for frag, (code, body) in self.routes.items():
            if frag in url:
                return code, (
                    body if isinstance(body, bytes) else json.dumps(body).encode()
                )
        return 404, b"{}"


def statuses(results):
    return [r.status for r in results]


# ---------------------------------------------------------------- 1. Cloudflare
def cf(exp, access=(200, {"result": [{"id": 1}]}), status="active"):
    res = {"status": status}
    if exp is not None:
        res["expires_on"] = exp
    return FakeGet({"tokens/verify": (200, {"result": res}), "access/apps": access})


def test_cf_token_ok_no_expiry():
    r = CC.check_cf_token(cf(None), "acct", NOW, 30)
    assert statuses(r) == ["OK", "OK"] and "no expiry" in r[0].detail


def test_cf_token_warn_fail_and_days():
    r = CC.check_cf_token(cf(iso(NOW + timedelta(days=10))), "acct", NOW, 30)
    assert r[0].status == "WARN" and "10 d left" in r[0].detail
    assert (
        CC.check_cf_token(cf(iso(NOW + timedelta(days=40))), "acct", NOW, 30)[0].status
        == "OK"
    )
    assert (
        CC.check_cf_token(cf(iso(NOW - timedelta(days=1))), "acct", NOW, 30)[0].status
        == "FAIL"
    )


def test_cf_token_unauthorised_is_fail_and_never_echoes_token(monkeypatch):
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "sekretFakeTokenValue0123456789abcdefABCD")
    get = FakeGet(
        {
            "tokens/verify": (401, {"errors": [{"message": "Invalid API Token"}]}),
            "access/apps": (403, {"errors": [{"message": "Authentication error"}]}),
        }
    )
    r = CC.check_cf_token(get, "acct", NOW, 30)
    assert statuses(r) == ["FAIL", "UNKNOWN"]
    assert all("sekret" not in x.detail for x in r)


def test_cf_access_not_enabled_is_warn():
    access = (
        400,
        {
            "errors": [
                {"message": "access.api.error.not_enabled: Access is not enabled."}
            ]
        },
    )
    r = CC.check_cf_token(cf(None, access=access), "acct", NOW, 30)
    assert r[1].status == "WARN" and "Access is not enabled" in r[1].detail


# ---------------------------------------------------------------- 2. domains
def rdap(exp):
    return (
        200,
        {
            "events": [
                {"eventAction": "registration", "eventDate": "2010-01-01T00:00:00Z"},
                {"eventAction": "expiration", "eventDate": exp},
            ]
        },
    )


def test_domains_mixed_and_ie_unknown():
    routes = {f"domain/{d}": rdap("2027-12-02T00:00:00Z") for d in CC.RDAP_DOMAINS}
    routes["domain/windjobsuk.com"] = rdap(iso(NOW + timedelta(days=5)))
    routes["domain/solarjobsuk.com"] = rdap(iso(NOW - timedelta(days=2)))
    routes["domain/wastejobsuk.com"] = (404, {})
    r = {x.name: x for x in CC.check_domains(FakeGet(routes), NOW, 30, None)}
    assert r["domain greenjobs.co.uk"].status == "OK"
    assert r["domain windjobsuk.com"].status == "WARN"
    assert r["domain solarjobsuk.com"].status == "FAIL"
    assert r["domain wastejobsuk.com"].status == "UNKNOWN"
    assert (
        r["domain greenjobs.ie"].status == "UNKNOWN"
        and "Hosting Ireland" in r["domain greenjobs.ie"].detail
    )


def test_domains_ie_pinned():
    routes = {f"domain/{d}": rdap("2027-12-02T00:00:00Z") for d in CC.RDAP_DOMAINS}
    r = CC.check_domains(FakeGet(routes), NOW, 30, "2026-12-15")
    assert r[-1].status == "WARN" and "pinned" in r[-1].detail


# ---------------------------------------------------------------- 3. TLS
def test_tls_all_paths():
    def fetch(h):
        if h == "www.greenjobs.ie":
            return {
                "not_after": NOW + timedelta(days=63),
                "issuer": "Let's Encrypt YR2",
            }
        if h == "greenjobs.ie":
            return {
                "not_after": NOW + timedelta(days=3),
                "issuer": "Google Trust Services WE1",
            }
        if h == "www.greenjobs.co.uk":
            return {"not_after": NOW - timedelta(hours=1), "issuer": "Sectigo"}
        raise ConnectionResetError(104, "Connection reset by peer")

    r = CC.check_tls(fetch, NOW, 30)
    assert statuses(r) == ["OK", "WARN", "FAIL", "UNKNOWN"]
    assert "Let's Encrypt" in r[0].detail


def test_tls_intercepted_is_unknown():
    r = CC.check_tls(
        lambda h: {
            "not_after": NOW + timedelta(days=30),
            "issuer": "Anthropic Egress Gateway SDS Issuing CA",
        },
        NOW,
        30,
    )
    assert set(statuses(r)) == {"UNKNOWN"}


# ---------------------------------------------------------------- 4. Resend
def test_resend_ok_fail_unknown():
    ok = CC.check_resend(
        lambda: [{"name": d, "status": "verified"} for d in CC.SEND_DOMAINS]
    )
    assert statuses(ok) == ["OK", "OK"]
    bad = CC.check_resend(lambda: [{"name": "send.greenjobs.ie", "status": "pending"}])
    assert statuses(bad) == ["FAIL", "FAIL"]

    def boom():
        raise SystemExit("resend GET /domains: HTTP 401")

    assert statuses(CC.check_resend(boom)) == ["UNKNOWN", "UNKNOWN"]


# ---------------------------------------------------------------- 5. CI
def fake_gh(conclusion, annotation=""):
    def gh(path):
        if path.endswith("per_page=10"):
            return {
                "workflow_runs": [
                    {"id": 1, "name": "greenjobs-cd-staging", "conclusion": "skipped"},
                    {
                        "id": 7,
                        "name": "greenjobs-ci",
                        "status": "completed",
                        "conclusion": conclusion,
                        "created_at": "2026-11-30T12:16:31Z",
                    },
                ]
            }
        if path.endswith("/jobs"):
            return {"jobs": [{"id": 99}]}
        if path.endswith("/annotations"):
            return [{"message": annotation}] if annotation else []
        raise AssertionError(path)

    return gh


def test_ci_paths():
    assert CC.check_ci(fake_gh("success"))[0].status == "OK"
    msg = "The job was not started because recent account payments have failed or your spending limit needs to be increased."
    r = CC.check_ci(fake_gh("failure", msg))[0]
    assert (
        r.status == "WARN"
        and "payments have failed" in r.detail
        and "not a production outage" in r.detail
    )
    assert CC.check_ci(fake_gh("failure"))[0].status == "WARN"

    def broken(path):
        raise RuntimeError("gh: not logged in")

    assert CC.check_ci(broken)[0].status == "UNKNOWN"
    assert CC.check_ci(lambda p: {"workflow_runs": []})[0].status == "UNKNOWN"


# ---------------------------------------------------------------- 6. R2
class FakeR2:
    def __init__(self, listing=(200, [], ""), state=(200, b"{}")):
        self.listing, self.state = listing, state

    def list(self, bucket, prefix):
        return self.listing

    def get(self, bucket, key):
        return self.state


def obj(key, hours_ago):
    return {"key": key, "last_modified": iso(NOW - timedelta(hours=hours_ago))}


def state(hours_ago):
    return 200, json.dumps({"last_run": iso(NOW - timedelta(hours=hours_ago))}).encode()


def test_r2_ok_and_fail():
    fresh = FakeR2(
        (200, [obj("d1/2026-11-29.sql", 30), obj("d1/2026-11-30.sql", 5)], ""), state(1)
    )
    assert statuses(CC.check_r2(lambda: fresh, "b", "b/monitor/state.json", NOW)) == [
        "OK",
        "OK",
    ]
    stale = FakeR2((200, [obj("d1/2026-11-28.sql", 27)], ""), state(4))
    assert statuses(CC.check_r2(lambda: stale, "b", "b/monitor/state.json", NOW)) == [
        "FAIL",
        "FAIL",
    ]
    no_last = FakeR2((200, [obj("d1/x.sql", 1)], ""), (200, b"{}"))
    assert statuses(CC.check_r2(lambda: no_last, "b", "b/m.json", NOW))[1] == "FAIL"


def test_r2_split_backup_parts_are_not_a_fresh_backup():
    part = "d1/2026-12-17.sql.gz.0123456789ab.part-0001-of-0003"
    # a split run that died before its manifest: fresh parts, last committed backup 30 h old
    torn = FakeR2((200, [obj("d1/2026-12-16.sql.gz.manifest.json", 30), obj(part, 1)], ""), state(1))
    assert statuses(CC.check_r2(lambda: torn, "b", "b/monitor/state.json", NOW))[0] == "FAIL"
    only_parts = FakeR2((200, [obj(part, 1)], ""), state(1))
    assert statuses(CC.check_r2(lambda: only_parts, "b", "b/monitor/state.json", NOW))[0] == "FAIL"
    good = FakeR2((200, [obj(part, 2), obj("d1/2026-12-17.sql.gz.manifest.json", 1)], ""), state(1))
    assert statuses(CC.check_r2(lambda: good, "b", "b/monitor/state.json", NOW))[0] == "OK"


def test_r2_unknown_paths():
    nothing = FakeR2((200, [], ""), (404, b"<Error><Code>NoSuchKey</Code></Error>"))
    r = CC.check_r2(lambda: nothing, "b", "b/monitor/state.json", NOW)
    assert statuses(r) == ["UNKNOWN", "UNKNOWN"] and "not producing yet" in r[0].detail
    denied = FakeR2(
        (403, [], "AccessDenied"), (403, b"<Error><Code>AccessDenied</Code></Error>")
    )
    r = CC.check_r2(lambda: denied, "b", "b/m.json", NOW)
    assert statuses(r) == ["UNKNOWN", "UNKNOWN"] and "AccessDenied" in r[0].detail

    def no_env():
        raise LookupError("env missing: R2_ENDPOINT")

    assert statuses(CC.check_r2(no_env, "b", "b/m.json", NOW)) == ["UNKNOWN", "UNKNOWN"]


# ---------------------------------------------------------------- 7. Workers plan
def test_workers_plan():
    assert (
        CC.check_workers_plan(FakeGet({"subscriptions": (403, {})}), "a")[0].status
        == "UNKNOWN"
    )
    paid = {
        "result": [
            {
                "state": "Paid",
                "rate_plan": {"id": "workers_paid", "public_name": "Workers Paid"},
            }
        ]
    }
    r = CC.check_workers_plan(FakeGet({"subscriptions": (200, paid)}), "a")[0]
    assert r.status == "OK" and "Workers Paid" in r.detail
    assert (
        CC.check_workers_plan(FakeGet({"subscriptions": (200, {"result": []})}), "a")[
            0
        ].status
        == "WARN"
    )


# ---------------------------------------------------------------- roll-up
@pytest.mark.parametrize(
    "sts,code",
    [
        (["OK", "OK"], 0),
        (["OK", "UNKNOWN"], 0),
        (["OK", "WARN", "UNKNOWN"], 1),
        (["WARN", "FAIL"], 2),
        (["FAIL"], 2),
        ([], 0),
    ],
)
def test_exit_code(sts, code):
    assert CC.exit_code([CC.Result("x", s, "") for s in sts]) == code


def test_run_all_with_fakes_and_crash_isolation():
    args = CC.build_parser().parse_args(["--only", "resend,ci,workers"])

    def crash():
        raise KeyError("boom")

    r = CC.run_all(args, get=FakeGet({}), lister=crash, gh=fake_gh("success"), now=NOW)
    names = [x.name for x in r]
    assert "resend" in names and "ci greenjobs-ci" in names and "workers plan" in names
    assert CC.exit_code(r) == 0


def test_bad_ie_expiry_is_usage_error(capsys):
    assert CC.main(["--ie-expiry", "31/12/2027", "--only", "none"]) == 2
