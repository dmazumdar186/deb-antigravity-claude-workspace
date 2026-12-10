"""Offline tests for matrix_signin (no network): Access wall -> BLOCKED, payments -> FAIL, ci cases PASS."""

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
    assert s.count("\nINSERT OR IGNORE") == 4 and "DELETE" not in s


def test_ci_cases_run_offline():
    for cid in ("J1-SIGNIN-013", "J6-SANITY-002"):
        assert ms.run_one(case(cid), "-", "staging-gj", None)["status"] == "PASS", cid
