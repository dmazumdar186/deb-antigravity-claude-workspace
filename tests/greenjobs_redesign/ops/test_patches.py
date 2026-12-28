"""Offline tests: compat_check, audit_summary, patch_state and the monthly report's patches section."""

import importlib.util
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
G = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(G / "deploy"))
sys.path.insert(0, str(G / "ops"))
import audit_summary as A  # noqa: E402
import compat_check as CC  # noqa: E402
import patch_state as PS  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "monthly_report_p", G / "ops/monthly_report.py"
)
MR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MR)

TOML = 'compatibility_date = "2026-09-01"\ncompatibility_flags = ["nodejs_compat"]\n[env.staging]\ncompatibility_flags = ["x_flag"]\n'


def test_compat_fresh_and_stale():
    r = CC.check(TOML, date(2026, 11, 20))
    assert (
        r["age_days"] == 80
        and not r["stale"]
        and r["flags_to_review"] == ["nodejs_compat", "x_flag"]
    )
    assert CC.check(TOML, date(2026, 12, 1))["stale"]


def test_compat_cli_exit_codes_and_json(tmp_path):
    t = tmp_path / "w.toml"
    t.write_text(TOML)
    out = tmp_path / "p.json"
    assert (
        CC.main(["--toml", str(t), "--today", "2026-11-20", "--write-json", str(out)])
        == 0
    )
    assert (
        CC.main(["--toml", str(t), "--today", "2027-01-01", "--write-json", str(out)])
        == 1
    )
    assert json.loads(out.read_text())["compat"]["stale"] is True
    t.write_text("nothing = 1")
    assert CC.main(["--toml", str(t)]) == 2
    assert CC.main(["--toml", str(tmp_path / "missing.toml")]) == 2


def test_real_wrangler_toml_parses():
    assert CC.check(
        (G / "platform_worker/wrangler.toml").read_text(), date(2026, 11, 20)
    )["compatibility_date"]


def _w(tmp, name, obj):
    p = tmp / name
    p.write_text(json.dumps(obj) if not isinstance(obj, str) else obj)
    return p


def test_audit_clean_and_findings(tmp_path):
    npm = _w(tmp_path, "n.json", {"vulnerabilities": {"a": {"severity": "low"}}})
    pip = _w(
        tmp_path,
        "p.json",
        {"dependencies": [{"name": "x", "version": "1", "vulns": []}]},
    )
    assert A.main(["--npm", str(npm), "--pip", str(pip)]) == 0
    npm = _w(
        tmp_path,
        "n2.json",
        {"vulnerabilities": {"a": {"severity": "high"}, "b": {"severity": "critical"}}},
    )
    pip = _w(
        tmp_path,
        "p2.json",
        {"dependencies": [{"name": "x", "version": "1", "vulns": [{"id": "PYSEC-1"}]}]},
    )
    out = tmp_path / "o.json"
    assert A.main(["--npm", str(npm), "--pip", str(pip), "--write-json", str(out)]) == 1
    a = json.loads(out.read_text())["audit"]
    assert a["npm_high_critical"] == 2 and a["pip_advisories"] == 1


def test_audit_missing_or_garbage_is_not_measured_and_fails(tmp_path):
    out = tmp_path / "o.json"
    bad = _w(tmp_path, "bad.json", "not json")
    assert (
        A.main(
            [
                "--npm",
                str(bad),
                "--pip",
                str(tmp_path / "none"),
                "--write-json",
                str(out),
            ]
        )
        == 1
    )
    a = json.loads(out.read_text())["audit"]
    assert a["npm_high_critical"] is None and a["pip_advisories"] is None


def test_patch_state_merges_idempotently(tmp_path):
    p = tmp_path / "i" / "patches.json"
    PS.merge_write(p, "audit", {"a": 1})
    PS.merge_write(p, "compat", {"b": 2})
    PS.merge_write(p, "audit", {"a": 1})
    assert json.loads(p.read_text()) == {"audit": {"a": 1}, "compat": {"b": 2}}
    p.write_text("{broken")
    assert PS.merge_write(p, "audit", {"a": 3}) == {"audit": {"a": 3}}


def test_report_lines_never_invent_numbers():
    assert all("not measured yet" in x for x in MR.patch_lines(None))
    assert all(
        "not measured yet" in x
        for x in MR.patch_lines(
            {
                "audit": {"at": "d", "npm_high_critical": None, "pip_advisories": 0},
                "compat": {"age_days": None},
            }
        )
    )
    ok = MR.patch_lines(
        {
            "audit": {"at": "2026-11-16", "npm_high_critical": 0, "pip_advisories": 0},
            "compat": {"at": "2026-11-16", "age_days": 10, "stale": False},
        }
    )
    assert "no known serious issues" in ok[0] and "up to date" in ok[1]
    bad = MR.patch_lines(
        {
            "audit": {"at": "d", "npm_high_critical": 1, "pip_advisories": 2},
            "compat": {"at": "d", "age_days": 99, "stale": True},
        }
    )
    assert "3 known" in bad[0] and "due for a routine update" in bad[1]


# ── greenjobs_audit.yml: the alert step itself (failed 15 and 21 Dec 2026 before the issue was updated) ──────────

AUDIT_YML = ROOT / ".github/workflows/greenjobs_audit.yml"
BASH = shutil.which("bash")


def _audit_steps() -> dict:
    wf = yaml.safe_load(AUDIT_YML.read_text(encoding="utf-8"))
    return {s.get("name"): s for s in wf["jobs"]["audit"]["steps"]}


def _run_issue_step(tmp_path, script, compat=None):
    """The step's own shell under GitHub's flags (bash -e -o pipefail), with a stub gh that logs its calls."""
    a = tmp_path / "a"
    a.mkdir()
    (a / "audit.md").write_text("- ws (high)\n", encoding="utf-8")
    if compat is not None:
        (a / "compat.md").write_text(compat, encoding="utf-8")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "gh.log"
    gh = bin_ / "gh"
    gh.write_text(f'#!/bin/bash\necho "$*" >> "{log}"\n[ "$1 $2" = "issue list" ] && echo 52\nexit 0\n', encoding="utf-8")
    gh.chmod(0o755)
    f = tmp_path / "step.sh"
    f.write_text(script, encoding="utf-8")
    env = {
        "PATH": f"{bin_}:/usr/bin:/bin", "RUNNER_TEMP": str(tmp_path), "GITHUB_RUN_ID": "7",
        "GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r",
    }
    p = subprocess.run([BASH, "--noprofile", "--norc", "-e", "-o", "pipefail", str(f)], env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    body = a / "body.md"
    return p, body.read_text(encoding="utf-8") if body.exists() else "", log.read_text(encoding="utf-8")


@pytest.mark.skipif(BASH is None, reason="bash not installed")
def test_audit_issue_step_updates_the_issue_with_and_without_compat(tmp_path):
    script = _audit_steps()["Open or update the single alert issue"]["run"]
    for name, compat in (("without", None), ("with", "compat 95 days old\n")):
        d = tmp_path / name
        d.mkdir()
        p, body, calls = _run_issue_step(d, script, compat)
        assert p.returncode == 0, p.stderr
        assert "- ws (high)" in body and "Run: https://github.com/o/r/actions/runs/7" in body
        assert ("compat 95 days old" in body) is (compat is not None)
        assert "issue edit 52" in calls


@pytest.mark.skipif(BASH is None, reason="bash not installed")
def test_audit_issue_step_old_form_is_the_december_failure(tmp_path):
    old = '{ cat "$RUNNER_TEMP/a/audit.md"; echo; cat "$RUNNER_TEMP/a/compat.md" 2>/dev/null; echo; } > "$RUNNER_TEMP/a/body.md"\n'
    p, _, calls = _run_issue_step(tmp_path, "gh label create x || true\n" + old + "gh issue edit 52\n")
    assert p.returncode != 0
    assert "issue edit" not in calls


def test_audit_finding_still_fails_the_job():
    steps = _audit_steps()
    fail, issue = steps["Fail the job on a finding"], steps["Open or update the single alert issue"]
    assert fail["run"].strip() == "exit 1"
    assert fail["if"] == issue["if"] == "steps.sum.outputs.rc != '0' || steps.compat.outputs.rc != '0'"
    assert not any(s.get("continue-on-error") for s in steps.values())
