"""The state table of the matrix stays true: every case has a state, every cited test exists, the table is current.

description: Checks case_state.json with matrix_state.py, that the nightly offline job runs exactly the cases marked
  NIGHTLY_OFFLINE, and that every file and test title cited in the parity spec exists. No network.
inputs: none (pytest)
outputs: pytest results only
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GJ = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SPEC = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa" / "B9_PARITY_SPEC.md"
_s = importlib.util.spec_from_file_location("matrix_state", GJ / "matrix_state.py")
ms = importlib.util.module_from_spec(_s)
_s.loader.exec_module(ms)

CASES = json.loads(ms.CASES.read_text(encoding="utf-8"))["cases"]
STATE = json.loads(ms.STATE.read_text(encoding="utf-8"))["cases"]


def ids(state: str) -> set[str]:
    return {k for k, v in STATE.items() if v["state"] == state}


def test_every_case_has_a_state_and_every_cited_test_exists():
    assert ms.problems(CASES, STATE) == []


def test_a_wrong_citation_is_caught():
    broken = json.loads(json.dumps(STATE))
    broken["J1-SIGNIN-001"]["tests"][0]["title"] = "no such test"
    broken["J1-LIST-003"]["run"] = ""
    del broken["J6-UX-001"]
    found = "\n".join(ms.problems(CASES, broken))
    for cid in ("J1-SIGNIN-001", "J1-LIST-003", "J6-UX-001"):
        assert cid in found


def test_table_is_current():
    assert ms.main(["--check"]) == 0


def test_nightly_live_state_is_the_live_ro_set():
    assert ids("NIGHTLY_LIVE") == {c["id"] for c in CASES if c["needs"] == "live_ro"}


def test_nightly_offline_job_runs_exactly_the_cases_marked_so():
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "greenjobs_nightly.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["matrix-offline"]
    assert "if" not in job and "env" not in job
    alert = [s for s in job["steps"] if s.get("if") == "failure()"]
    assert len(alert) == 1
    others = json.dumps([s for s in job["steps"] if s not in alert])
    assert "secrets." not in others and "vars." not in others
    run = next(s["run"] for s in job["steps"] if "matrix_run.py" in s.get("run", ""))
    assert "--env live --needs ci" in run
    listed = re.search(r"--ids (\S+)", run).group(1).split(",")
    assert len(listed) == len(set(listed)) and set(listed) == ids("NIGHTLY_OFFLINE")
    assert set(listed) <= {c["id"] for c in CASES if c["needs"] == "ci"}


def test_parity_spec_cites_real_code_and_tests():
    """A code citation is `path.js:line`; a test citation is `file.test.mjs` or .js followed by the title's first words in quotes."""
    text = SPEC.read_text(encoding="utf-8")
    bases = {
        "test": [ROOT / "tests" / "greenjobs_redesign" / d for d in ("platform", "security", "journeys", ".")]
        + [ROOT / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "js"],
        "code": [GJ / "platform_worker" / "src", GJ, ROOT / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"],
    }

    def find(name: str, kind: str) -> Path | None:
        return next((b / name for b in bases[kind] if (b / name).is_file()), None)

    tests = re.findall(r"`([\w./-]+\.test\.m?js)` \"([^\"]+)\"", text)
    code = re.findall(r"`([\w./-]+\.(?:js|html|toml|json|py)):(\d+)`", text)
    assert len(tests) >= 40 and len(code) >= 40
    bad = []
    for name, title in tests:
        p = find(name, "test")
        if p is None or title not in p.read_text(encoding="utf-8").replace("\\'", "'"):
            bad.append(f"{name}: {title}")
    for name, line in code:
        p = find(name, "code")
        if p is None or int(line) > len(p.read_text(encoding="utf-8").splitlines()):
            bad.append(f"{name}:{line}")
    assert bad == []
    # a test file named without a title would escape the check above
    assert len(re.findall(r"`[\w./-]+\.test\.m?js`", text)) == len(tests)
