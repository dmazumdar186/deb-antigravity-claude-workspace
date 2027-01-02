"""Registry tests for the GreenJobs 97-case matrix (tests/greenjobs_matrix/cases.json).

description: Pins the case registry to TEST_MATRIX.md @ b50f955f (97 cases, 43 P0,
  journey and needs counts) and checks the runner's offline helpers (write guard,
  recompute port, URL masking, row status rules). No network.
inputs: none (pytest)
outputs: pytest results only
"""

from __future__ import annotations

import collections
import importlib.util
import json
import sys
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "tests" / "greenjobs_matrix" / "cases.json"
RUNNER = (
    ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "matrix_run.py"
)

P0_IDS = [
    "J1-SIGNIN-001",
    "J1-SIGNIN-002",
    "J1-SIGNIN-003",
    "J1-SIGNIN-004",
    "J1-SIGNIN-005",
    "J1-SIGNIN-006",
    "J1-SIGNIN-007",
    "J1-SIGNIN-008",
    "J1-SIGNIN-009",
    "J1-SIGNIN-010",
    "J1-SIGNIN-011",
    "J1-SIGNIN-012",
    "J1-SIGNIN-013",
    "J1-SIGNIN-014",
    "J1-POST-001",
    "J1-POST-002",
    "J1-LIST-003",
    "J1-COMPANY-001",
    "J1-PERM-002",
    "J1-PERM-003",
    "J2-SIGNIN-001",
    "J2-SIGNIN-002",
    "J2-SIGNIN-004",
    "J2-JOBS-002",
    "J2-ISOLATION-002",
    "J3-PROFILE-001",
    "J3-SEARCH-001",
    "J3-SEARCH-002",
    "J3-SEARCH-008",
    "J3-ALERTS-001",
    "J3-ALERTS-002",
    "J4-ONBOARD-001",
    "J4-ONBOARD-002",
    "J4-ONBOARD-004",
    "J4-NEG-004",
    "J5-REGISTER-001",
    "J5-REGISTER-003",
    "J6-EMAIL-001",
    "J6-PERF-001",
    "J6-SEC-001",
    "J6-SEC-002",
    "J6-SMOKE-001",
    "J6-SMOKE-002",
    "J6-REGR-001",
    "J6-REGR-002",
]
LIVE_RO = [
    "J1-SIGNIN-011",
    "J1-PERM-002",
    "J1-PERM-003",
    "J3-SEARCH-001",
    "J3-SEARCH-002",
    "J3-SEARCH-003",
    "J3-SEARCH-004",
    "J6-PERF-001",
    "J6-SEC-001",
    "J6-SEC-002",
    "J6-SEC-003",
    "J3-SEARCH-005",
    "J6-UX-001",
    "J6-UX-002",
    "J6-SMOKE-001",
]
NEEDS = {"live_ro", "live_signin", "live_write", "staging_write", "inbox", "ci"}
REQUIRED = {
    "id": str,
    "journey": str,
    "priority": str,
    "needs": str,
    "steps": list,
    "expected": list,
    "sites": list,
    "executions": int,
    "matrix_status": str,
    "use_case": str,
}


@pytest.fixture(scope="module")
def cases() -> list[dict]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def mr():
    spec = importlib.util.spec_from_file_location("matrix_run", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["matrix_run"] = mod  # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(mod)
    return mod


def test_exactly_97_cases(cases):
    assert len(cases) == 123  # +2 for A11 (2 Jan); before: +1 for F5 (29 Dec); before: +1 for H40 (29 Dec); before: +1 for H39 (29 Dec); before: +4 Release 3 ci cases (28 Dec); before: +5 Release 2 ci cases (28 Dec); before: +2 Release E ci cases (23 Dec); before: 97 + 3 Release B cases (23 Dec): J1-COMPANY-008, J6-EMAIL-003, J6-SEC-003


def test_ids_unique_and_well_formed(cases):
    ids = [c["id"] for c in cases]
    assert len(set(ids)) == len(ids)
    assert all(re.fullmatch(r"J[1-6]-[A-Z]+-\d{3}", i) for i in ids)
    assert all(c["id"].split("-")[0] == c["journey"] for c in cases)


def test_every_p0_present(cases):
    p0 = [c["id"] for c in cases if c["priority"] == "P0"]
    assert sorted(p0) == sorted(P0_IDS)
    assert len(p0) == 45


def test_schema(cases):
    for c in cases:
        for k, t in REQUIRED.items():
            assert isinstance(
                c.get(k), t
            ), f"{c.get('id')}: {k} missing or not {t.__name__}"
        assert c["priority"] in ("P0", "P1")
        assert c["needs"] in NEEDS
        assert c["matrix_status"] in ("OPEN", "EXPECTED-FAIL-ON-PROD", "NOT-BUILT")
        assert c["steps"] and all(isinstance(s, str) and s.strip() for s in c["steps"])
        assert c["expected"] and all(isinstance(s, str) and s.strip() for s in c["expected"])
        assert c["sites"] == ["-"] or set(c["sites"]) <= {"ie", "uk"} and c["sites"]
        assert c["executions"] >= 1


def test_journey_and_status_counts(cases):
    assert collections.Counter(c["journey"] for c in cases) == {
        "J1": 53,
        "J2": 17,
        "J3": 19,
        "J4": 8,
        "J5": 9,
        "J6": 17,
    }
    assert collections.Counter(c["matrix_status"] for c in cases) == {
        # 15 Dec held-case triage (qa/acceptance_coverage_map_2026-12-15.md): all 13 expected-fails of base cc88cd1
        # obsolete (8 OTP sign-in J1-SIGNIN-001..006/009/010, J1-LIST-002/003, J2-JOBS-003, J3-SEARCH-004, J6-UX-002;
        # fixed at release 3914b230915c) and 3 of 12 NOT-BUILT built (J1-COMPANY-005/006/007) -> OPEN.
        # 9 NOT-BUILT remain real.
        "OPEN": 114,
        "NOT-BUILT": 9,
    }
    assert sum(c["executions"] for c in cases) == 298


def test_needs_counts(cases):
    assert collections.Counter(c["needs"] for c in cases) == {
        "staging_write": 40,
        "inbox": 19,
        "live_signin": 18,
        "live_ro": 15,
        "ci": 29,
        "live_write": 2,
    }
    assert sorted(c["id"] for c in cases if c["needs"] == "live_ro") == sorted(LIVE_RO)


def test_no_personal_addresses(cases):
    assert "@" not in CASES.read_text(encoding="utf-8")


def test_every_live_ro_case_has_an_implementation(mr):
    for cid in LIVE_RO:
        assert hasattr(mr.Runner, "c_" + cid.replace("-", "_")), cid


def test_write_guard(mr):
    assert mr.is_write_request("POST", "https://www.greenjobs.ie/api/apply")
    for m in ("PUT", "PATCH", "DELETE", "post"):
        assert mr.is_write_request(m, "https://x/")
    for m in ("GET", "HEAD", "OPTIONS", "get"):
        assert not mr.is_write_request(m, "https://x/")
    assert mr.is_analytics("https://www.google-analytics.com/g/collect")
    assert not mr.is_analytics("https://www.greenjobs.ie/ie/")


def test_http_refuses_write_methods(mr):
    http = mr.Http(mr.Pacer(1.0))
    with pytest.raises(RuntimeError):
        http.get("https://www.greenjobs.ie/api/apply", method="POST")
    assert http.count == 0


def test_recompute_port(mr):
    jobs = [
        {
            "id": "1",
            "title": "Ecologist",
            "employer": "Acme",
            "location": "Cork",
            "regions": ["Munster"],
            "sectors": ["Ecology"],
            "type": "Full-time",
            "summary": "Field surveys",
        },
        {
            "id": "2",
            "title": "Senior Engineer",
            "employer": "Wind Co",
            "location": "Dublin",
            "regions": ["Leinster"],
            "sectors": ["Wind energy"],
            "type": "Full-time",
            "summary": None,
        },
        {
            "id": "3",
            "title": "Ecology Officer",
            "employer": "Café Verde",
            "location": "Galway",
            "regions": ["Connacht"],
            "sectors": ["Ecology", "Water"],
            "type": "Contract",
            "summary": "Rivers",
        },
    ]
    assert [j["id"] for j in mr.recompute(jobs, q="ecolog")] == ["1", "3"]
    # J3-SEARCH-001 (15 Dec): the app's rule, board.js applyFilters: no stopwords dropped, no accent folding
    assert [j["id"] for j in mr.recompute(jobs, q="senior engineer")] == ["2"]
    assert mr.recompute(jobs, q="the engineer") == []
    assert [j["id"] for j in mr.recompute(jobs, q="café")] == ["3"]
    assert [j["id"] for j in mr.recompute(jobs, loc="leinster")] == ["2"]
    assert [j["id"] for j in mr.recompute(jobs, sector="Water|Wind energy")] == [
        "2",
        "3",
    ]
    assert mr.recompute(jobs, q="zzqxj nomatchprobe") == []
    assert mr.is_closed({"closing": "2026-12-01"}, "2026-12-09")
    assert not mr.is_closed({"closing": "2026-12-09"}, "2026-12-09")
    assert mr.is_closed({"status": "closed"}, "2026-12-09")


def test_company_page_keys(mr):
    # pages.js employerSlug and the /{ed}/jobs/<id>/ key the company-page id-set diff compares on
    assert mr.employer_slug("  Acme & Sons Ltd. ") == "acme-sons-ltd"
    assert mr.employer_slug("") == "x"
    assert mr.job_key("/uk/jobs/gj-1e45-77/") == "gj-1e45-77"
    assert mr.job_key("/uk/jobs/gj-1e45-77/index.html") == "gj-1e45-77"
    assert mr.job_key("/uk/jobs/index.html") == ""
    assert mr.job_key("/uk/jobs/") == ""


def test_masking_and_figures(mr):
    u = mr.clean_url("https://www.greenjobs.ie/ie/jobs/?q=jane&sector=Water")
    assert "jane" not in u and "sector=Water" in u
    assert mr.clean_url(
        "https://misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/login/x?redirect_url=y"
    ).endswith("/login/x")
    assert "@" not in mr.short("mail someone@example.com now")
    assert (
        mr.clean_url("https://www.greenjobs.co.uk/uk/employers/jane-doe-ltd/")
        == "https://www.greenjobs.co.uk/uk/employers/*/"
    )
    assert (
        mr.clean_url("https://x.ie/browse-jobs/jane-doe/?a=1")
        == "https://x.ie/browse-jobs/*/?a=1"
    )
    assert mr.clean_url("https://x.ie/uk/employers/index.html").endswith(
        "/employers/index.html"
    )
    assert mr.parse_figure("€67.5k") == 67500
    assert mr.parse_figure("38%") == 38
    assert mr.js_str(42.0) == "42"
    assert mr.hsts_ok("max-age=31536000; includeSubDomains; preload")
    assert not mr.hsts_ok("max-age=300")
    assert (
        "example.invalid"
        in __import__("base64")
        .urlsafe_b64decode(mr.forged_expired_jwt().split(".")[1] + "==")
        .decode()
    )


def test_row_status_rules(mr, cases):
    case = next(c for c in cases if c["id"] == "J6-SEC-001")
    r = mr.CaseRun(case, "ie", "live")
    assert r.row()["status"] == "BLOCKED"  # no assertion ran: never PASS
    with r.sub("www"):
        r.check("a", True, "ok")
    assert r.row()["status"] == "PASS"
    with r.sub("apex"):
        raise RuntimeError("boom")
    assert r.row()["status"] == "BLOCKED"
    with r.sub("apex2"):
        r.check("b", False, "bad")
    row = r.row()
    assert row["status"] == "FAIL" and "bad" in row["reason"]


def test_not_automated_reasons(mr, cases):
    by = {c["id"]: c for c in cases}
    assert (
        "needs live_signin" in mr.not_automated_reason(by["J1-SIGNIN-001"], "live_ro")
        or by["J1-SIGNIN-001"]["needs"] != "live_signin"
    )
    nb = next(c for c in cases if c["matrix_status"] == "NOT-BUILT")
    assert mr.not_automated_reason(nb, "live_ro").startswith("feature not built")
    assert mr.not_automated_reason(by["J6-SEC-001"], "inbox").startswith(
        "--needs inbox"
    )


def test_plan_offline(mr, capsys):
    assert mr.main(["--plan"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cases"] == 123 and sorted(out["runnable_live_ro"]) == sorted(LIVE_RO)
    assert out["rows"] == 123 * 2 - sum(
        1
        for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"]
        if c["sites"] == ["-"]
    )


def test_daily_production_regression_is_scheduled_read_only_and_registered():
    """J6-REGR-001: greenjobs-nightly runs the read-only live_ro matrix against production every day, with no secret,
    and the continuity register names it (the string the case's own check scans for)."""
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "greenjobs_nightly.yml").read_text(encoding="utf-8"))
    crons = [s["cron"] for s in wf[True if True in wf else "on"]["schedule"]]
    assert any(re.fullmatch(r"\d+ \d+ \* \* \*", c) for c in crons), crons  # once a day, every day
    job = wf["jobs"]["production-regression"]
    assert "if" not in job and "env" not in job  # unconditional, nothing injected
    text = json.dumps(job)
    assert "secrets." not in text and "vars." not in text
    runs = " ".join(s.get("run", "") for s in job["steps"])
    assert "matrix_run.py --env live --needs live_ro" in runs
    for word in ("release.py", "smoke.py", "wrangler", "curl", "--canary", "staging_write", "live_write"):
        assert word not in runs, word
    # the alert is a job of its own: it fires on a failure and on a timeout, and only it holds the Telegram secrets
    alert = wf["jobs"]["production-regression-alert"]
    assert alert["needs"] == "production-regression"
    assert alert["if"] == "always() && needs.production-regression.result != 'success'"
    assert "telegram_alert.py --send" in " ".join(s.get("run", "") for s in alert["steps"])
    reg = json.dumps(json.loads((ROOT / "docs" / "continuity" / "greenjobs.json").read_text(encoding="utf-8")))
    assert re.search(
        r"daily[^\"]{0,80}(regression|matrix|smoke)|(regression|matrix)[^\"]{0,80}daily", reg, re.I
    )
    assert "production-regression" in reg
