"""Known-gap exception (operator 20 Dec 2026): a presentation-lane release may carry the trusted-CI failures listed in
release_impact.json trusted_ci.known_gaps, only under every condition of release_count_gate.known_gap_refusals, and
it reports EXCEPTED, never PASS. Without a reason the gate behaves exactly as before."""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "deploy"
sys.path.insert(0, str(DEPLOY))
import release_count_gate as gate  # noqa: E402
import trusted_ci  # noqa: E402

JOB = "security-tenant-isolation"
TEST = "tests/sec/security_folder_cv_gate.test.mjs"
REAL = gate.load_policy()["trusted_ci"]
NAMES = [e["name"] for e in REAL["known_gaps"][JOB]]
GUARD = REAL["known_gaps_require_unchanged"]
REASON = "release the 7 presentation changes; hold the folder-privacy fix (bb0c2600)"
NOW = dt.datetime(2026, 12, 20, 12, 0, tzinfo=dt.timezone.utc)


def _git(repo: Path, *a: str) -> str:
    return subprocess.run(
        ["git", *a],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for rel, body in files.items():
        f = repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "commit",
        "-qm",
        msg,
    )
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def w(tmp_path: Path, monkeypatch):
    for k in (gate.KNOWN_GAP_ENV, "GJ_RELEASE_LANE", "GJ_RELEASE_BASELINE_SHA"):
        monkeypatch.delenv(k, raising=False)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    base = _commit(
        repo,
        {TEST: "test('x', () => {})\n", **{g: f"// {g}\n" for g in GUARD}},
        "baseline",
    )
    sha = _commit(
        repo, {"site/page.html": "<p>presentation</p>\n"}, "presentation change"
    )
    bad = _commit(repo, {GUARD[1]: "// privacy fix\n"}, "guarded change")
    pol = {
        "trusted_ci": {
            **{
                k: copy.deepcopy(REAL[k])
                for k in ("known_gaps", "known_gaps_require_unchanged")
            },
            "jobs": [JOB],
            "overlay_allowlist": ["tests/sec/*.test.mjs"],
            "allowed_skips": {},
            "command_must_contain": {},
        },
        "ci_job_test_globs": {JOB: {"globs": ["tests/sec/*.test.mjs"]}},
    }
    return {"repo": repo, "base": base, "sha": sha, "bad": bad, "pol": pol}


def _doc(
    w,
    sha=None,
    failed=None,
    fail=None,
    reason=REASON,
    lane="presentation",
    baseline=None,
    **rec,
) -> dict:
    sha = sha or w["sha"]
    failed = list(NAMES) if failed is None else failed
    body = _git(w["repo"], "show", f"{w['sha']}:{TEST}") + "\n"
    r = {
        "command": "node --test",
        "pass": 113,
        "fail": len(failed) if fail is None else fail,
        "skip": 0,
        "exit_code": 1,
        "skipped": [],
        "test_files": [TEST],
        **({"failed_tests": failed} if failed else {}),
        **rec,
    }
    d = {
        "kind": gate.TRUSTED_CI_KIND,
        "schema": 1,
        "app_sha": sha,
        "tooling_sha": w["sha"],
        "cases_sha256": gate._cases()[1],
        "run_id": "cd-staging-1-1",
        "generated_at": (NOW - dt.timedelta(hours=1)).isoformat(),
        "overlay": [
            {"path": TEST, "sha256": hashlib.sha256(body.encode()).hexdigest()}
        ],
        "jobs": {JOB: r},
    }
    if reason:
        d["known_gap_exception"] = {
            "reason": reason,
            "baseline_sha": baseline or w["base"],
            "lane": lane,
        }
    return d


def _run(w, doc, sha=None, pol=None, payload=True):
    exc: dict = {}
    ok, probs = gate.verify_trusted_ci(
        doc,
        sha or doc["app_sha"],
        w["sha"],
        gate._cases()[1],
        pol or w["pol"],
        24.0,
        NOW,
        w["repo"],
        w["repo"] if payload else None,
        exc,
    )
    return ok, probs, exc


def _refused(probs: list[str], needle: str) -> bool:
    return (
        len(probs) == 1
        and "known-gap exception refused" in probs[0]
        and needle in probs[0]
    )


def test_policy_lists_the_11_failing_titles_and_the_two_guarded_paths():
    assert len(NAMES) == 11 and len(set(NAMES)) == 11
    assert all(len(e["reason"]) >= 20 for e in REAL["known_gaps"][JOB])
    assert sorted(GUARD) == sorted(
        [
            "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/employer.js",
            "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/entitlements.js",
        ]
    )
    assert all((ROOT / g).is_file() for g in GUARD)


def test_a_unlisted_failure_fails(w):
    ok, probs, exc = _run(w, _doc(w, failed=["a failure nobody listed"]))
    assert JOB not in ok and not exc and _refused(probs, "not in known_gaps")


def test_b_listed_failures_plus_one_unlisted_fails(w):
    ok, probs, exc = _run(w, _doc(w, failed=[*NAMES, "a twelfth failure"]))
    assert JOB not in ok and not exc and _refused(probs, "a twelfth failure")


def test_b2_unnamed_failure_or_crash_fails(w):
    ok, probs, _ = _run(w, _doc(w, fail=12))
    assert JOB not in ok and _refused(probs, "fail 12 != 11 named")
    ok, probs, _ = _run(w, _doc(w, error="exit 1 with no counted failure"))
    assert JOB not in ok and _refused(probs, "recorded error")


def test_c_guarded_path_changed_vs_baseline_fails(w):
    ok, probs, exc = _run(w, _doc(w, sha=w["bad"]))
    assert (
        JOB not in ok
        and not exc
        and _refused(probs, f"guarded path {GUARD[1]} changed")
    )


def test_c2_unknown_baseline_or_no_checkout_fails_closed(w):
    assert _refused(_run(w, _doc(w, baseline="none"))[1], "unknown")
    assert _refused(_run(w, _doc(w), payload=False)[1], "no payload checkout")


def test_d_reason_with_lane_full_fails(w, monkeypatch):
    ok, probs, _ = _run(w, _doc(w, lane="full"))
    assert JOB not in ok and _refused(probs, "is not presentation")
    monkeypatch.setenv("GJ_RELEASE_LANE", "full")
    assert _refused(_run(w, _doc(w))[1], "GJ_RELEASE_LANE")


def test_d2_workflow_authorize_refuses_the_exception_outside_presentation():
    import yaml

    y = yaml.safe_load(
        (ROOT / ".github/workflows/greenjobs_cd_staging.yml").read_text(
            encoding="utf-8"
        )
    )
    on = y.get("on") or y.get(True)
    assert on["workflow_dispatch"]["inputs"]["known_gap_exception"]["default"] == ""
    auth = y["jobs"]["authorize"]
    step = auth["steps"][0]["run"]
    assert auth["env"]["KNOWN_GAP_EXCEPTION"] == "${{ inputs.known_gap_exception }}"
    assert '"$LANE" != "presentation"' in step and "exit 1" in step
    for name, val in y["jobs"]["trusted-ci"]["env"].items():
        if name.startswith("GJ_RELEASE_"):
            assert val.startswith("${{ inputs.")


def test_d3_short_reason_or_env_mismatch_fails(w, monkeypatch):
    assert _refused(_run(w, _doc(w, reason="too short"))[1], "shorter than 20")
    monkeypatch.setenv(gate.KNOWN_GAP_ENV, "a different operator reason of some length")
    assert _refused(_run(w, _doc(w))[1], "differs from")


def test_e_no_reason_is_the_same_fail_as_today(w):
    want = [f"job {JOB}: ['not clean: pass 113 fail 11 skip 0 exit 1']"]
    ok, probs, exc = _run(w, _doc(w, reason=""))
    assert JOB not in ok and not exc and probs == want
    legacy = copy.deepcopy(w["pol"])
    for k in ("known_gaps", "known_gaps_require_unchanged"):
        legacy["trusted_ci"].pop(k)
    doc = _doc(w, reason="")
    doc["jobs"][JOB].pop("failed_tests")
    assert _run(w, doc, pol=legacy)[:2] == ({}, want)


def test_f_positive_case_is_excepted_never_pass(w):
    ok, probs, exc = _run(w, _doc(w))
    assert probs == [] and ok == {JOB: []}  # excepted: vouches for no absent test file
    assert (
        exc[JOB]["fail"] == 11
        and exc[JOB]["names"] == sorted(NAMES)
        and exc[JOB]["reason"] == REASON
    )


def test_f2_trusted_ci_verify_reports_excepted_with_the_real_counts(
    w, monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(trusted_ci.gate, "load_policy", lambda *a, **k: w["pol"])
    monkeypatch.setattr(trusted_ci, "verify_raw", lambda *a, **k: [])
    monkeypatch.setattr(trusted_ci, "verify_integrity", lambda *a, **k: [])
    d = tmp_path / "ev"
    d.mkdir()
    doc = _doc(w)
    doc["generated_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    (d / "trusted_ci.json").write_text(json.dumps(doc), encoding="utf-8")
    res = trusted_ci.verify(
        d, None, w["sha"], w["sha"], w["repo"], in_job=True, payload_repo=w["repo"]
    )
    assert res["verdict"] == f"EXCEPTED (11 known gaps: operator: {REASON})"
    assert res["counts"][JOB]["fail"] == 11 and res["excepted"][JOB]["names"] == sorted(
        NAMES
    )
    assert JOB not in res["clean_jobs"] and res["problems"] == []
    rc = trusted_ci.main(
        [
            "verify",
            "--in-job",
            "--dir",
            str(d),
            "--app-sha",
            w["sha"],
            "--tooling-sha",
            w["sha"],
            "--tooling-repo",
            str(w["repo"]),
            "--payload-repo",
            str(w["repo"]),
            "--out",
            str(tmp_path / "v.json"),
        ]
    )
    out = capsys.readouterr().out
    assert (
        rc == 0 and "EXCEPTED (11 known gaps: operator: " in out and ": PASS" not in out
    )
    assert f"{JOB}: pass 113 fail 11" in out
    (d / "trusted_ci.json").write_text(json.dumps(_doc(w, reason="")), encoding="utf-8")
    assert (
        trusted_ci.main(
            [
                "verify",
                "--in-job",
                "--dir",
                str(d),
                "--app-sha",
                w["sha"],
                "--tooling-sha",
                w["sha"],
                "--tooling-repo",
                str(w["repo"]),
                "--out",
                str(tmp_path / "v.json"),
            ]
        )
        == 1
    )
    assert ": FAIL" in capsys.readouterr().out


def test_tap_failed_names_and_merge_binding(monkeypatch):
    tap = (
        "# Subtest: p\n    # Subtest: c\n    not ok 1 - c\nnot ok 1 - p\nok 2 - g\nnot ok 3 - s # SKIP x\n"
        "not ok 4 - a \\# b\n# tests 4\n# pass 1\n# fail 2\n"
    )
    assert trusted_ci.tap_failed_names(tap) == ["c", "a # b"]
    man = {"tooling_sha": "t" * 40}
    for k in (gate.KNOWN_GAP_ENV, "GJ_RELEASE_LANE", "GJ_RELEASE_BASELINE_SHA"):
        monkeypatch.delenv(k, raising=False)
    assert "known_gap_exception" not in trusted_ci.merge(
        "a" * 40, "t" * 40, "r", man, {}, NOW, exception=trusted_ci.exception_from_env()
    )
    monkeypatch.setenv(gate.KNOWN_GAP_ENV, f"  {REASON} ")
    monkeypatch.setenv("GJ_RELEASE_LANE", "presentation")
    monkeypatch.setenv("GJ_RELEASE_BASELINE_SHA", "b" * 40)
    got = trusted_ci.merge(
        "a" * 40, "t" * 40, "r", man, {}, NOW, exception=trusted_ci.exception_from_env()
    )
    assert got["known_gap_exception"] == {
        "reason": REASON,
        "baseline_sha": "b" * 40,
        "lane": "presentation",
    }


def test_controls_cover_the_exception():
    names = {c[0] for c in trusted_ci.CONTROLS}
    assert {"known-gap-unlisted-failure", "known-gap-no-reason"} <= names and len(
        trusted_ci.CONTROLS
    ) == 13
