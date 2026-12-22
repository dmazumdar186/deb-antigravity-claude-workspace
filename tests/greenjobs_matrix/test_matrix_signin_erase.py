"""Offline tests for the J3-PROFILE-002 staging_write runner (self-delete + erasure); mocked transport, no network."""

import json
import sys
from pathlib import Path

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

BOARD = "https://greenjobs-gj-stg-ie.pages.dev"
CASE = next(c for c in mr.load_cases() if c["id"] == "J3-PROFILE-002")


def ctx(transport, board=BOARD, env="staging-gj"):
    host = board.split("//")[1]
    net = ms.Net(
        {"CF-Access-Client-Id": "x", "CF-Access-Client-Secret": "y"},
        {host},
        0,
        transport,
    )
    return ms.Ctx(env, "ie", board, net, "mxs-test", Path("."))


class FakeWorker:
    """Minimal staging Worker: smoke-link, verify, account JSON, profile, cv, delete. `erase` False = a broken delete."""

    def __init__(self, erase=True):
        self.erase, self.active, self.tokens, self.calls = erase, True, set(), []
        self.headline, self.cv = None, 0

    def __call__(self, m, u, h, b):
        path = u.split(".dev", 1)[1]
        self.calls.append((m, path))
        ck = h.get("Cookie", "")
        live = self.active and ck == "__Host-gj_acct=s1"
        if path == "/api/admin/jobs?limit=1&offset=0&q=&status=&employer=":
            return ms.Resp(200, {}, json.dumps({"jobs": []}))
        if path == "/api/admin/accounts/smoke-link":
            if not self.active:
                return ms.Resp(404, {}, '{"error":"not_found"}')
            t = f"tok{len(self.tokens)}"
            self.tokens.add(t)
            return ms.Resp(201, {}, json.dumps({"token": t}))
        if path == "/ie/account/verify":
            t = json.loads(b)["t"]
            if self.active and t in self.tokens:
                return ms.Resp(200, {"set-cookie": "__Host-gj_acct=s1; Path=/"}, "{}")
            return ms.Resp(400, {}, '{"error":"link_invalid"}')
        if path == "/ie/account/" and m == "GET":
            if not live:
                return ms.Resp(200, {}, '{"signed_in":false}')
            return ms.Resp(
                200,
                {},
                json.dumps(
                    {
                        "signed_in": True,
                        "csrf": "c",
                        "account": {"headline": self.headline},
                        "cv": {"version": self.cv} if self.cv else None,
                    }
                ),
            )
        if path in ("/ie/account/cv", "/ie/account/applications") and m == "GET":
            return ms.Resp(200 if live else 401, {}, "{}")
        if path == "/ie/account/profile":
            self.headline = json.loads(b)["headline"]
            return ms.Resp(200, {}, "{}")
        if path == "/ie/account/cv":
            self.cv += 1
            return ms.Resp(200, {}, json.dumps({"version": self.cv}))
        if path == "/ie/account/delete":
            if self.erase:
                self.active = False
            return ms.Resp(
                200, {"set-cookie": "__Host-gj_acct=; Path=/; Max-Age=0"}, "{}"
            )
        return ms.Resp(404, {}, "{}")


def test_refuses_non_staging_host_before_any_call():
    w = FakeWorker()
    for board, env in (
        ("https://greenjobs.ie", "staging-gj"),
        ("https://greenjobs-stg-ie.pages.dev", "staging-gj"),
        (BOARD, "production"),
    ):
        row = ms.run_one(CASE, "ie", env, ctx(w, board, env))
        assert row["status"] == "BLOCKED" and "refused" in row["reason"]
    assert w.calls == []


def test_assert_staging_host_raises():
    import pytest

    with pytest.raises(ms.StagingOnlyRefused):
        ms.assert_staging_host("staging-gj", "https://greenjobs.co.uk/uk/account/")
    assert (
        ms.assert_staging_host("staging-gj", BOARD) == "greenjobs-gj-stg-ie.pages.dev"
    )


def test_pass_path_records_erasure():
    w = FakeWorker()
    row = ms.run_one(CASE, "ie", "staging-gj", ctx(w))
    assert row["status"] == "PASS", row["reason"]
    names = [c["name"] for c in row["evidence"]["checks"]]
    assert "sign-in with a pre-delete link fails" in names and len(names) == 9
    assert ("POST", "/ie/account/delete") in w.calls


def test_fail_path_when_delete_does_not_erase():
    row = ms.run_one(CASE, "ie", "staging-gj", ctx(FakeWorker(erase=False)))
    assert row["status"] == "FAIL"
    assert "old session is dead" in row["reason"] and "smoke-link 404" in row["reason"]


def test_unseeded_account_is_blocked():
    w = FakeWorker()
    w.active = False
    row = ms.run_one(CASE, "ie", "staging-gj", ctx(w))
    assert row["status"] == "BLOCKED" and "seed" in row["reason"]


def test_seed_sql_reactivates_candidate():
    sql = ms.seed_sql("uk")
    assert (
        "matrix-candidate-del-uk@example.com" in sql
        and "ON CONFLICT (id) DO UPDATE" in sql
    )
