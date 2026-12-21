"""One-time exception in greenjobs-promote: staging evidence recorded under an older main tooling sha.

The step's own shell script is taken from the workflow file and run in a temporary git repo, so the accept
and refuse paths are the real ones. The exception must stay bound to one candidate sha and one evidence
tooling sha, and must report EXCEPTED, never a pass.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "greenjobs_promote.yml"
CANDIDATE = "0257fcc43531ca6bdfcdde117d567376c73e78c5"
EVIDENCE_TOOLING = "6dab07e9624a926ff619da012361d60723a18252"
ALLOWED = "tools/release.py\ntests/test_gate.py\n"
SCOPE = "tools tests wf"


def _doc() -> dict:
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _step(job: str, key: str, value: str) -> dict:
    for s in _doc()["jobs"][job]["steps"]:
        if s.get(key) == value:
            return s
    raise AssertionError(f"no step with {key}={value} in job {job}")


def _git(repo: Path, *a: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *a],
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        },
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for rel, body in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path: Path) -> dict:
    r = tmp_path / "r"
    r.mkdir()
    _git(r, "init", "-q")
    old = _commit(
        r,
        {
            "tools/release.py": "a\n",
            "tools/gate.py": "g\n",
            "tests/test_gate.py": "t\n",
        },
        "old",
    )
    ok = _commit(
        r,
        {"tools/release.py": "b\n", "tests/test_gate.py": "t2\n", "other/x.txt": "x\n"},
        "allowed only",
    )
    bad = _commit(r, {"tools/gate.py": "g2\n"}, "gate changed")
    _git(r, "checkout", "-q", "--orphan", "side")
    side = _commit(r, {"tools/release.py": "z\n"}, "unrelated history")
    return {
        "dir": r,
        "old": old,
        "ok": ok,
        "bad": bad,
        "side": side,
        "out": tmp_path / "out.txt",
    }


def _run(repo: dict, **over: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ["PATH"],
        "GITHUB_OUTPUT": str(repo["out"]),
        "SHA": "c" * 40,
        "BOOTSTRAP_LKG": "false",
        "T": repo["ok"],
        "EV_INPUT": repo["old"],
        "EXC_SHA": "c" * 40,
        "EXC_EVIDENCE_TOOLING": repo["old"],
        "EXC_SCOPE": SCOPE,
        "EXC_ALLOWED": ALLOWED,
    }
    env.update(over)
    script = _step("verify", "id", "evidence_tooling")["run"]
    return subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=repo["dir"],
        env=env,
        capture_output=True,
        text=True,
    )


def _out(repo: dict) -> str:
    return repo["out"].read_text(encoding="utf-8") if repo["out"].exists() else ""


def test_empty_input_keeps_the_pinned_tooling(repo):
    r = _run(repo, EV_INPUT="")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _out(repo) == f"sha={repo['ok']}\n"
    assert "EXCEPTED" not in r.stdout


def test_recorded_pair_is_accepted_and_reported_as_excepted(repo):
    r = _run(repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _out(repo) == f"sha={repo['old']}\n"
    assert "::warning::[EXCEPTED" in r.stdout and "not passed" in r.stdout
    assert "PASS" not in r.stdout


@pytest.mark.parametrize(
    "case",
    [
        "other_candidate",
        "other_evidence_sha",
        "bootstrap",
        "gate_file_changed",
        "not_ancestor",
        "same_as_pinned",
    ],
)
def test_everything_else_is_refused(repo, case):
    over = {
        "other_candidate": {"SHA": "d" * 40},
        "other_evidence_sha": {"EV_INPUT": repo["ok"], "T": repo["bad"]},
        "bootstrap": {"BOOTSTRAP_LKG": "true"},
        "gate_file_changed": {"T": repo["bad"]},
        "not_ancestor": {
            "EV_INPUT": repo["side"],
            "EXC_EVIDENCE_TOOLING": repo["side"],
        },
        "same_as_pinned": {"T": repo["old"]},
    }[case]
    r = _run(repo, **over)
    assert r.returncode != 0, r.stdout
    assert "::error::" in r.stdout
    assert _out(repo) == ""
    assert "EXCEPTED" not in r.stdout


def test_the_exception_is_bound_to_one_candidate_and_one_evidence_tooling_sha():
    step = _step("verify", "id", "evidence_tooling")
    env = step["env"]
    assert env["EXC_SHA"] == CANDIDATE
    assert env["EXC_EVIDENCE_TOOLING"] == EVIDENCE_TOOLING
    assert env["EV_INPUT"] == "${{ inputs.evidence_tooling_sha }}"
    assert "${{" not in step["run"]
    allowed = env["EXC_ALLOWED"].split()
    assert sorted(allowed) == sorted(
        [
            "execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py",
            "tests/greenjobs_redesign/test_maintenance_gate.py",
            "tests/greenjobs_redesign/test_promote_evidence_tooling_exception.py",
            ".github/workflows/greenjobs_promote.yml",
        ]
    )
    # release.py is on the list on purpose: its one change between the two shas is the operator's 20 Dec
    # "read the sha from live production" baseline for a bootstrap record. No other gate module may differ.
    assert not [
        a
        for a in allowed
        if a.endswith(
            ("release_count_gate.py", "trusted_ci.py", "release_scope_gate.py")
        )
    ]
    assert set(env["EXC_SCOPE"].split()) == {
        "execution/gtm_client_workflows/greenjobs_redesign",
        "tests/greenjobs_redesign",
        ".github/workflows",
    }
    inp = _doc()[True]["workflow_dispatch"]["inputs"]["evidence_tooling_sha"]
    assert inp["required"] is False and inp["default"] == ""


def test_only_the_evidence_step_reads_the_evidence_tooling_sha():
    doc = _doc()
    assert (
        doc["jobs"]["verify"]["outputs"]["evidence_tooling_sha"]
        == "${{ steps.evidence_tooling.outputs.sha }}"
    )
    promote = doc["jobs"]["promote"]
    assert promote["env"]["TOOLING_SHA"] == "${{ needs.verify.outputs.tooling_sha }}"
    users = [
        s for s in promote["steps"] if "evidence_tooling_sha" in str(s.get("env", {}))
    ]
    assert len(users) == 1
    step = users[0]
    assert step["name"].startswith("The staging evidence of exactly this sha")
    assert (
        step["env"]["TOOLING_SHA"] == "${{ needs.verify.outputs.evidence_tooling_sha }}"
    )
    assert step["env"]["RUN_TOOLING_SHA"] == "${{ needs.verify.outputs.tooling_sha }}"
    assert "${{" not in step["run"]
    assert "[EXCEPTED, not passed]" in step["run"]
    gate = [s for s in promote["steps"] if s.get("with", {}).get("path") == "_gate"]
    assert len(gate) == 1
    assert gate[0]["with"]["ref"] == "${{ needs.verify.outputs.tooling_sha }}"
    assert gate[0]["with"]["fetch-depth"] == 0
