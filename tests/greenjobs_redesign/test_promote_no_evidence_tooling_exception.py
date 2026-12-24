"""R22: the one-time evidence-tooling exception (20 Dec, one candidate) is gone from the promote workflow.

The staging evidence is always verified against the pinned tooling; no input can point it elsewhere, and a
difference between the evidence tooling and the run tooling stops the promote.
"""
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WF = ROOT / ".github" / "workflows" / "greenjobs_promote.yml"


def _doc():
    return yaml.safe_load(WF.read_text(encoding="utf-8"))


def _step(job, key, value):
    hits = [s for s in _doc()["jobs"][job]["steps"] if s.get(key) == value]
    assert len(hits) == 1, f"{job}: expected one step with {key}={value!r}, found {len(hits)}"
    return hits[0]


def _evidence_step():
    hits = [s for s in _doc()["jobs"]["promote"]["steps"]
            if "needs.verify.outputs.evidence_tooling_sha" in str(s.get("env", {}))]
    assert len(hits) == 1
    return hits[0]


def test_no_input_can_change_the_evidence_tooling():
    inputs = _doc()[True]["workflow_dispatch"]["inputs"]
    assert "evidence_tooling_sha" not in inputs
    text = WF.read_text(encoding="utf-8")
    for gone in ("inputs.evidence_tooling_sha", "EXC_", "0257fcc4", "6dab07e9", "EXCEPTED"):
        assert gone not in text, gone


def test_evidence_step_always_yields_the_pinned_tooling(tmp_path):
    step = _step("verify", "id", "evidence_tooling")
    assert step["env"] == {"T": "${{ steps.tooling.outputs.sha }}"}
    out = tmp_path / "out"
    out.write_text("")
    pinned = "a" * 40
    env = {"PATH": os.environ["PATH"], "T": pinned, "GITHUB_OUTPUT": str(out),
           "EV_INPUT": "b" * 40}  # a stray value in the environment changes nothing
    p = subprocess.run(["bash", "-euo", "pipefail", "-c", step["run"]], env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert out.read_text().strip() == f"sha={pinned}"
    assert _doc()["jobs"]["verify"]["outputs"]["evidence_tooling_sha"] == "${{ steps.evidence_tooling.outputs.sha }}"


def _guard(tooling, run_tooling):
    lines = [l for l in _evidence_step()["run"].splitlines() if "TOOLING_SHA" in l][:2]
    assert len(lines) == 2
    env = {"PATH": os.environ["PATH"], "TOOLING_SHA": tooling, "RUN_TOOLING_SHA": run_tooling}
    return subprocess.run(["bash", "-euo", "pipefail", "-c", "\n".join(lines) + "\necho REACHED"],
                          env=env, capture_output=True, text=True)


def test_a_different_evidence_tooling_stops_the_promote():
    p = _guard("a" * 40, "b" * 40)
    assert p.returncode == 1 and "REACHED" not in p.stdout
    assert "::error::[provenance]" in p.stdout and "promote stopped" in p.stdout


def test_a_missing_evidence_tooling_stops_the_promote():
    p = _guard("", "b" * 40)
    assert p.returncode == 1 and "REACHED" not in p.stdout


def test_the_pinned_tooling_passes_the_guard():
    p = _guard("a" * 40, "a" * 40)
    assert p.returncode == 0 and "REACHED" in p.stdout
