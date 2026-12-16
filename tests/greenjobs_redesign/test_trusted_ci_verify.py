"""Trusted-CI result parsers (real node --test / pytest / vitest output shapes) and the verify binding: raw-report
digests + recount, and the GitHub run / job log / artifact digest anchor (API injected, offline).
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
import release_count_gate as gate  # noqa: E402
import trusted_ci  # noqa: E402

# ── real outputs (node 22 TAP / spec, pytest 9) trimmed to the lines the parsers read ─────────────────────────────
NESTED_TAP = """TAP version 13
# pass 999
# Subtest: outer
    # Subtest: inner ok
    ok 1 - inner ok
    ok 2 - inner skip # SKIP
    not ok 3 - inner fail
    ok 4 - inner todo # TODO
    1..4
not ok 1 - outer
# Subtest: top ok
ok 2 - top ok
1..2
# tests 6
# suites 0
# pass 2
# fail 2
# cancelled 0
# skipped 1
# todo 1
# duration_ms 59.697129
"""
CRASH_TAP = """TAP version 13
# Subtest: a
ok 1 - a
# ----- Native stack trace -----
# Subtest: crash.test.mjs
not ok 1 - crash.test.mjs
  signal: 'SIGABRT'
1..2
# tests 2
# suites 0
# pass 1
# fail 1
# cancelled 0
# skipped 0
# todo 0
# duration_ms 98.022835
"""
SPEC = """ℹ tests 12
ℹ suites 2
ℹ pass 3
ℹ fail 4
ℹ cancelled 1
ℹ skipped 2
ℹ todo 2
ℹ duration_ms 160.1
"""
PYTEST_MIX = "FAILED py/test_mix.py::test_fail - assert 0\n1 failed, 1 passed, 1 skipped, 1 xfailed, 1 xpassed, 1 error in 0.02s\n"
PYTEST_COLLECT = "ERROR py/test_collect.py\n!!!!!! Interrupted: 1 error during collection !!!!!!\n1 error in 0.08s\n"
JUNIT_COLLECT = (
    '<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests"><testsuite name="pytest" '
    'errors="1" failures="0" skipped="0" tests="1"><testcase classname="" name="py.test_collect">'
    '<error message="collection failure">ImportError</error></testcase></testsuite></testsuites>'
)
JUNIT_MIX = (
    '<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" errors="1" failures="1" '
    'skipped="2" tests="6"></testsuite></testsuites>'
)


def test_tap_nested_subtests_and_injected_stdout():
    # '# pass 999' is a test's console.log, not a summary; nested subtests count once, from the summary block
    assert trusted_ci.parse_tap(NESTED_TAP) == {"pass": 2, "fail": 2, "skip": 2}


def test_tap_multiple_summaries_sum_not_last_wins():
    # was: dict(findall) kept the LAST summary only, so a red stream followed by a green one read as green
    green = CRASH_TAP.replace("# pass 1\n# fail 1", "# pass 2\n# fail 0").replace(
        "not ok 1 - crash", "ok 1 - crash"
    )
    assert trusted_ci.parse_tap(NESTED_TAP + green) == {"pass": 4, "fail": 2, "skip": 2}


def test_tap_crash_counts_as_fail_and_no_summary_raises():
    assert trusted_ci.parse_tap(CRASH_TAP)["fail"] == 1
    with pytest.raises(ValueError):
        trusted_ci.parse_tap(
            "TAP version 13\n# Subtest: a\nok 1 - a\n"
        )  # killed before the summary


def test_tap_edited_summary_fails_closed():
    with pytest.raises(ValueError, match="outcome sum"):
        trusted_ci.parse_tap(NESTED_TAP.replace("# fail 2", "# fail 0"))
    # a summary that claims 0 fail while top-level 'not ok' points exist keeps the floor
    edited = NESTED_TAP.replace("# tests 6", "# tests 4").replace(
        "# fail 2", "# fail 0"
    )
    assert trusted_ci.parse_tap(edited)["fail"] == 1
    assert (
        trusted_ci.parse_tap("Bail out! db down\n# tests 0\n# pass 0\n# fail 0\n")[
            "fail"
        ]
        == 1
    )


def test_log_spec_pytest_xfail_errors_collection():
    assert trusted_ci.parse_log(SPEC) == {"pass": 3, "fail": 5, "skip": 4}
    # xfailed -> skip (was pass); xpassed and error -> fail
    assert trusted_ci.parse_log(PYTEST_MIX) == {"pass": 1, "fail": 3, "skip": 2}
    assert trusted_ci.parse_log(PYTEST_COLLECT) == {"pass": 0, "fail": 1, "skip": 0}
    assert trusted_ci.parse_log(NESTED_TAP + PYTEST_MIX) == {
        "pass": 3,
        "fail": 5,
        "skip": 4,
    }
    with pytest.raises(ValueError):
        trusted_ci.parse_log("no tests ran in 0.01s\n")


def test_log_lone_stdout_summary_lines_not_counted():
    # was: any '# pass N' line counted, so a test printing 'pass 999' under the TAP reporter inflated pass
    assert trusted_ci.parse_log("# pass 999\n3 passed in 0.1s\n") == {
        "pass": 3,
        "fail": 0,
        "skip": 0,
    }


def test_junit_collection_error_and_inconsistent_counts(tmp_path):
    (tmp_path / "c.xml").write_text(JUNIT_COLLECT)
    (tmp_path / "m.xml").write_text(JUNIT_MIX)
    assert trusted_ci.parse_junit([tmp_path / "c.xml"]) == {
        "pass": 0,
        "fail": 1,
        "skip": 0,
    }
    assert trusted_ci.parse_junit([tmp_path / "m.xml"]) == {
        "pass": 2,
        "fail": 2,
        "skip": 2,
    }
    (tmp_path / "x.xml").write_text(
        '<testsuite tests="1" failures="2" errors="0" skipped="0"/>'
    )
    with pytest.raises(ValueError):
        trusted_ci.parse_junit([tmp_path / "x.xml"])


def test_vitest_total_mismatch_and_unsuccessful_run(tmp_path):
    base = {
        "numTotalTests": 3,
        "numPassedTests": 3,
        "numFailedTests": 0,
        "numPendingTests": 0,
        "numTodoTests": 0,
        "success": True,
        "testResults": [],
    }
    assert trusted_ci.parse_vitest(base, tmp_path)[0] == {
        "pass": 3,
        "fail": 0,
        "skip": 0,
    }
    with pytest.raises(ValueError):
        trusted_ci.parse_vitest({**base, "numTotalTests": 5}, tmp_path)
    assert (
        trusted_ci.parse_vitest({**base, "success": False}, tmp_path)[0]["fail"] == 1
    )  # unhandled error


def test_record_nonzero_exit_never_clean(tmp_path):
    # run_tests.sh tier 1 (a python heredoc) prints no summary: a failure there exits 1 with pytest tiers all green
    (tmp_path / "t.log").write_text(
        "ok: schema\nTraceback (most recent call last):\n12 passed in 1.0s\n"
    )
    r = trusted_ci.record("tests", "c", 1, tmp_path, log=tmp_path / "t.log")
    assert (r["pass"], r["fail"]) == (12, 1) and "exit 1" in r["error"]


# ── verify binding ────────────────────────────────────────────────────────────────────────────────────────────
APP, TOOL = "a" * 40, "b" * 40
JOBS = [
    "sast",
    "python-pytest",
    "tests",
    "worker-vitest",
    "journeys",
    "security-tenant-isolation",
]


def _artifact(tmp_path: Path) -> tuple[Path, dict]:
    d = tmp_path / "art"
    (d / "jobs").mkdir(parents=True)
    green = CRASH_TAP.replace("# pass 1\n# fail 1", "# pass 2\n# fail 0").replace(
        "not ok 1 - crash", "ok 1 - crash"
    )
    (d / "journeys.tap").write_text(green)
    (d / "security.tap").write_text(green)
    (d / "tests.log").write_text("5 passed in 1.0s\n")
    (d / "sast_steps.log").write_text("".join(f"sast-step s{i} rc=0\n" for i in range(4)))
    (d / "pytest_smoke.xml").write_text(
        '<testsuite tests="4" failures="0" errors="0" skipped="0"/>'
    )
    (d / "vitest.json").write_text(
        json.dumps(
            {
                "numTotalTests": 7,
                "numPassedTests": 7,
                "numFailedTests": 0,
                "numPendingTests": 0,
                "numTodoTests": 0,
                "success": True,
            }
        )
    )
    counts = {
        "sast": 4,
        "python-pytest": 4,
        "tests": 5,
        "worker-vitest": 7,
        "journeys": 2,
        "security-tenant-isolation": 2,
    }
    jobs = {}
    for j in JOBS:
        jobs[j] = {
            "command": "c",
            "exit_code": 0,
            "pass": counts[j],
            "fail": 0,
            "skip": 0,
            "skipped": [],
            "test_files": [],
        }
        (d / "jobs" / f"{j}.json").write_text(json.dumps(jobs[j]))
    doc = {
        "kind": gate.TRUSTED_CI_KIND,
        "schema": 1,
        "app_sha": APP,
        "tooling_sha": TOOL,
        "run_id": "trusted-ci-run-123-1",
        "jobs": jobs,
        "reports": trusted_ci.report_digests(d),
    }
    raw = json.dumps(doc, indent=1).encode() + b"\n"
    (d / "trusted_ci.json").write_bytes(raw)
    return d, doc


class FakeGitHub:
    def __init__(self, raw: bytes, doc: dict):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("trusted_ci.json", raw)
        self.zip = buf.getvalue()
        self.run = {
            "id": 123,
            "head_sha": TOOL,
            "path": ".github/workflows/greenjobs_trusted_ci_run.yml",
            "run_attempt": 1,
        }
        self.jobs = [
            {
                "id": 9,
                "name": f"trusted-ci ({APP})",
                "status": "completed",
                "conclusion": "success",
                "head_sha": TOOL,
            }
        ]
        self.log = "\n".join(
            f"2026-12-15T18:00:00Z {j}: pass {r['pass']} fail {r['fail']} skip {r['skip']} exit "
            f"{r['exit_code']}"
            for j, r in doc["jobs"].items()
        )
        self.arts = [
            {
                "id": 77,
                "name": f"greenjobs-trusted-ci-{APP}",
                "expired": False,
                "digest": "sha256:" + hashlib.sha256(self.zip).hexdigest(),
            }
        ]

    def __call__(self, path: str) -> bytes:
        if path.endswith("/runs/123"):
            return json.dumps(self.run).encode()
        if "/runs/" in path and "/jobs" in path:
            return json.dumps({"jobs": self.jobs}).encode()
        if path.endswith("/jobs/9/logs"):
            return self.log.encode()
        if path.endswith("/artifacts?per_page=100"):
            return json.dumps({"artifacts": self.arts}).encode()
        if path.endswith("/artifacts/77/zip"):
            return self.zip
        raise ValueError(f"HTTP 404 {path}")


def _gh(d: Path, doc: dict, api) -> list[str]:
    raw = (d / "trusted_ci.json").read_bytes()
    return trusted_ci.verify_github(json.loads(raw), raw, "o/r", APP, TOOL, api)[1]


def _policy():
    return gate.load_policy()


def test_verify_genuine_passes(tmp_path):
    d, doc = _artifact(tmp_path)
    assert trusted_ci.verify_raw(doc, d, _policy()) == []
    assert _gh(d, doc, FakeGitHub((d / "trusted_ci.json").read_bytes(), doc)) == []


def _rewrite(d: Path, doc: dict) -> None:
    (d / "trusted_ci.json").write_bytes(json.dumps(doc, indent=1).encode() + b"\n")


@pytest.mark.parametrize(
    "case",
    [
        "missing_job",
        "edited_counts",
        "edited_counts_and_record",
        "raw_edited",
        "no_reports",
    ],
)
def test_verify_raw_rejects_tamper(tmp_path, case):
    d, doc = _artifact(tmp_path)
    t = copy.deepcopy(doc)
    if case == "missing_job":
        del t["jobs"]["journeys"]
    elif case == "edited_counts":
        t["jobs"]["security-tenant-isolation"]["pass"] = 40
    elif case == "edited_counts_and_record":
        t["jobs"]["journeys"]["pass"] = 12
        (d / "jobs" / "journeys.json").write_text(json.dumps(t["jobs"]["journeys"]))
        t["reports"]["jobs/journeys.json"] = hashlib.sha256(
            (d / "jobs" / "journeys.json").read_bytes()
        ).hexdigest()
    elif case == "raw_edited":
        (d / "security.tap").write_text(
            (d / "security.tap").read_text().replace("# pass 2", "# pass 3")
        )
    elif case == "no_reports":
        del t["reports"]
    assert trusted_ci.verify_raw(t, d, _policy()), case


@pytest.mark.parametrize(
    "case",
    [
        "forged_run",
        "head_sha",
        "workflow",
        "job_missing",
        "log_counts",
        "digest",
        "not_in_artifact",
        "attempt",
    ],
)
def test_verify_github_rejects_tamper(tmp_path, case):
    d, doc = _artifact(tmp_path)
    gh = FakeGitHub((d / "trusted_ci.json").read_bytes(), doc)
    if case == "forged_run":
        t = copy.deepcopy(doc)
        t["run_id"] = "trusted-ci-run-999-1"
        _rewrite(d, t)
    elif case == "head_sha":
        gh.run["head_sha"] = "c" * 40
    elif case == "workflow":
        gh.run["path"] = ".github/workflows/other.yml"
    elif case == "job_missing":
        gh.jobs = []
    elif case == "log_counts":
        gh.log = gh.log.replace("journeys: pass 2 fail 0", "journeys: pass 1 fail 1")
    elif case == "digest":
        gh.arts[0]["digest"] = "sha256:" + "0" * 64
    elif case == "not_in_artifact":
        t = copy.deepcopy(doc)
        t["jobs"]["journeys"][
            "skip"
        ] = 0  # same counts, re-serialised differently: still not the artifact's bytes
        (d / "trusted_ci.json").write_bytes(json.dumps(t).encode())
    elif case == "attempt":
        t = copy.deepcopy(doc)
        t["run_id"] = "trusted-ci-run-123-2"
        _rewrite(d, t)
    assert _gh(d, doc, gh), case
