"""Offline tests for the three Release B matrix cases (no network): J6-SEC-003, J1-COMPANY-008, J6-EMAIL-003.

J6-SEC-003 (live_ro): a 304 must not carry the lock-down CSP, and the case passes only on a real 304.
J1-COMPANY-008 / J6-EMAIL-003 (ci): the release checkout's own node unit tests, run from a throwaway payload tree.
Each runner has a positive test and a negative test on the behaviour it must catch.
"""

import contextlib
import shutil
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

LOCKDOWN = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"  # security_headers.js NON_HTML_CSP
LM = "Tue, 22 Dec 2026 10:00:00 GMT"
WORKER = {"x-gj-render": "worker"}
CFG = mr.SiteCfg("ie", "https://b.example", None, "https://b.example", {"b.example"})
URL = "https://b.example/ie/employers/"


def case(cid):
    return next(c for c in mr.load_cases() if c["id"] == cid)


class Resp:
    def __init__(self, status, headers=None):
        self.status_code, self.headers = status, dict(headers or {})


class FakeHttp:
    """plain = answers to the unconditional GETs in order (the last repeats); cond = the same for conditional GETs."""

    def __init__(self, plain, cond=()):
        self.plain, self.cond, self.calls = list(plain), list(cond), []

    def get(self, url, headers=None, anon=False, **kw):
        h = dict(headers or {})
        self.calls.append((url, h, anon, kw.get("method", "GET")))
        q = (
            self.cond
            if ("If-Modified-Since" in h or "If-None-Match" in h)
            else self.plain
        )
        return q.pop(0) if len(q) > 1 else q[0]


class Self:
    def __init__(self, http):
        self.http = http


def sec_003(http):
    run = mr.CaseRun(case("J6-SEC-003"), "ie", "staging-gj")
    mr.Runner.c_J6_SEC_003(Self(http), run, CFG)
    return run.row(), http


# ---------------------------------------------------------------- J6-SEC-003


def test_sec_003_passes_on_a_304_without_the_lockdown_csp():
    http = FakeHttp(
        [
            Resp(200, WORKER),
            Resp(200, {**WORKER, "Last-Modified": LM}),
        ],  # MISS without a validator, then the HIT
        [Resp(304, {**WORKER, "Strict-Transport-Security": "max-age=31536000"})],
    )
    row, http = sec_003(http)
    assert row["status"] == "PASS", row["reason"]
    assert [c[0] for c in http.calls] == [URL] * 3
    assert http.calls[2][1] == {"If-Modified-Since": LM}
    assert all(
        anon and method == "GET" for _, _, anon, method in http.calls
    )  # a stranger's read-only request


def test_sec_003_fails_on_the_old_behaviour_304_with_default_src_none():
    row, _ = sec_003(
        FakeHttp(
            [Resp(200, {**WORKER, "Last-Modified": LM})],
            [Resp(304, {"Content-Security-Policy": LOCKDOWN})],
        )
    )
    assert row["status"] == "FAIL" and "default-src 'none'" in row["reason"]


@pytest.mark.parametrize(
    "csp",
    [
        'default-src "none"',
        "DEFAULT-SRC   'NONE'; base-uri 'none'",
        "img-src 'self'; " + LOCKDOWN,
    ],
)
def test_sec_003_lockdown_spellings_still_fail(csp):
    row, _ = sec_003(
        FakeHttp(
            [Resp(200, {**WORKER, "Last-Modified": LM})],
            [Resp(304, {"Content-Security-Policy": csp})],
        )
    )
    assert row["status"] == "FAIL"


def test_sec_003_a_page_csp_on_the_304_is_not_the_lockdown():
    board = "default-src 'self'; script-src 'self'; frame-ancestors 'none'"
    row, _ = sec_003(
        FakeHttp(
            [Resp(200, {**WORKER, "Last-Modified": LM})],
            [Resp(304, {"Content-Security-Policy": board})],
        )
    )
    assert row["status"] == "PASS"


def test_sec_003_without_a_304_is_blocked_never_passed():
    # the conditional GET keeps answering 200 with a clean header set: nothing proves the 304 path
    row, http = sec_003(
        FakeHttp([Resp(200, {**WORKER, "Last-Modified": LM})], [Resp(200, WORKER)])
    )
    assert row["status"] == "BLOCKED" and "never 304" in row["reason"]
    assert len(http.calls) == 1 + mr.COND_TRIES


def test_sec_003_a_304_on_a_later_try_is_judged():
    row, _ = sec_003(
        FakeHttp(
            [Resp(200, {**WORKER, "Last-Modified": LM})],
            [Resp(200, WORKER), Resp(304, {"Content-Security-Policy": LOCKDOWN})],
        )
    )
    assert row["status"] == "FAIL"


def test_sec_003_without_a_validator_is_blocked_after_the_ceiling():
    row, http = sec_003(FakeHttp([Resp(200, WORKER)], [Resp(304)]))
    assert row["status"] == "BLOCKED" and "no Last-Modified or ETag" in row["reason"]
    assert len(http.calls) == mr.COND_PRIME_TRIES


def test_sec_003_a_page_the_worker_did_not_render_is_blocked():
    row, http = sec_003(FakeHttp([Resp(200, {"Last-Modified": LM})], [Resp(304)]))
    assert row["status"] == "BLOCKED" and "x-gj-render" in row["reason"]
    assert len(http.calls) == 1  # no conditional request is sent


def test_sec_003_a_page_that_does_not_answer_200_fails():
    row, _ = sec_003(FakeHttp([Resp(503, WORKER)], [Resp(304)]))
    assert row["status"] == "FAIL"


def test_sec_003_uses_the_etag_when_there_is_no_last_modified():
    row, http = sec_003(
        FakeHttp([Resp(200, {**WORKER, "ETag": 'W/"abc"'})], [Resp(304)])
    )
    assert row["status"] == "PASS" and http.calls[-1][1] == {"If-None-Match": 'W/"abc"'}
    assert (
        mr.conditional_headers({}) == {}
        and mr.conditional_headers({"ETag": " ", "Last-Modified": ""}) == {}
    )


# ---------------------------------------------------------------- ci cases on a throwaway release payload

node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
NEW_ROW = "export function companiesConsoleJs() {\n  return `rows.forEach(function (c) { cell(tr, c.name); });`;\n}\n"
OLD_ROW = NEW_ROW.replace("cell(tr, c.name);", "cell(tr, c.name + ' (' + c.id + ')');")
T_PASS = "import test from 'node:test';\nimport assert from 'node:assert/strict';\ntest('ok', () => { assert.equal(1, 1); });\n"
T_FAIL = T_PASS.replace("assert.equal(1, 1)", "assert.equal(1, 2)")
T_SKIP = T_PASS + "test('later', { skip: true }, () => {});\n"
T_NONE = "export const nothing = 1;\n"


@pytest.fixture
def payload(tmp_path, monkeypatch):
    def make(companies=NEW_ROW, companies_test=T_PASS, email_test=T_PASS):
        root = tmp_path / "payload"
        src = root.joinpath(*ms.PAYLOAD_WORKER_SRC, "accounts")
        tests = root.joinpath(*ms.PAYLOAD_TESTS)
        src.mkdir(parents=True, exist_ok=True)
        tests.mkdir(parents=True, exist_ok=True)
        for path, text in (
            (src / "companies.js", companies),
            (tests / "companies_row_no_id_h8.test.mjs", companies_test),
            (tests / "application_email_ticket176.test.mjs", email_test),
        ):
            if text is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(text, encoding="utf-8")
        monkeypatch.setattr(mr, "_PAYLOAD", root)
        return root

    return make


def ci(cid):
    return ms.run_one(case(cid), "-", "staging-gj", None)


def test_the_ci_cases_are_registered_and_read_the_release_payload():
    assert (
        ms.CI["J1-COMPANY-008"] is ms.ci_company_008
        and ms.CI["J6-EMAIL-003"] is ms.ci_email_003
    )
    assert all(
        case(c)["needs"] == "ci" and case(c)["sites"] == ["-"]
        for c in ("J1-COMPANY-008", "J6-EMAIL-003")
    )


@node
def test_company_008_passes_on_the_name_only_row(payload):
    payload()
    row = ci("J1-COMPANY-008")
    assert row["status"] == "PASS", row["reason"]


@node
def test_company_008_fails_on_the_old_row_that_appends_the_id(payload):
    payload(
        companies=OLD_ROW
    )  # the unit test still passes: the source check alone must catch it
    row = ci("J1-COMPANY-008")
    assert row["status"] == "FAIL" and "c.id" in row["reason"]


@node
def test_company_008_fails_when_its_unit_test_fails(payload):
    payload(companies_test=T_FAIL)
    assert ci("J1-COMPANY-008")["status"] == "FAIL"


def test_company_008_without_the_source_or_the_test_is_blocked(payload):
    payload(companies=None)
    assert ci("J1-COMPANY-008")["status"] == "BLOCKED"
    payload(companies_test=None)
    row = ci("J1-COMPANY-008")
    assert (
        row["status"] != "PASS" and "companies_row_no_id_h8.test.mjs" in row["reason"]
    )


@node
def test_email_003_passes_when_the_release_unit_test_passes(payload):
    payload()
    row = ci("J6-EMAIL-003")
    assert row["status"] == "PASS", row["reason"]


@node
@pytest.mark.parametrize("text", [T_FAIL, T_SKIP], ids=["failing", "skipped"])
def test_email_003_fails_on_a_failing_or_skipped_test(payload, text):
    payload(email_test=text)
    assert ci("J6-EMAIL-003")["status"] == "FAIL"


@node
def test_email_003_a_file_with_no_test_never_passes_on_an_empty_count(
    payload, monkeypatch
):
    payload(email_test=T_NONE)
    real = ms.subprocess.run

    def no_tests(*a, **k):
        p = real(*a, **k)
        return ms.subprocess.CompletedProcess(
            p.args,
            0,
            "TAP version 13\n1..0\n# tests 0\n# pass 0\n# fail 0\n# skipped 0\n",
            "",
        )

    monkeypatch.setattr(ms.subprocess, "run", no_tests)
    row = ci("J6-EMAIL-003")
    assert row["status"] == "FAIL" and "tests=0" in row["reason"]


def test_email_003_without_the_test_file_is_blocked(payload):
    payload(email_test=None)
    row = ci("J6-EMAIL-003")
    assert (
        row["status"] == "BLOCKED"
        and "application_email_ticket176.test.mjs" in row["reason"]
    )


def test_ci_cases_are_blocked_without_node(payload, monkeypatch):
    payload()
    monkeypatch.setattr(ms.shutil, "which", lambda name: None)
    assert ci("J6-EMAIL-003")["status"] == "BLOCKED"


def test_no_release_b_runner_can_post_an_application():
    """Apply budget: none of the new cases reaches matrix_signin._apply, and the live_ro runner sends GET only."""
    import release_impact_gate as g

    assert (
        not {"J1-COMPANY-008", "J6-EMAIL-003", "J6-SEC-003"} & g.apply_posting_cases()
    )
    with contextlib.suppress(Exception):
        mr.Http.get(
            object.__new__(mr.Http), "https://b.example/api/apply", method="POST"
        )
        raise AssertionError("the read-only client sent a POST")
