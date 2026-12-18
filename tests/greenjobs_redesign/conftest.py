"""GreenJobs tests: synthetic fixture rows only, so pytest's own temp root may hold "member data" outputs.

dpa_guard.TEST_ROOTS is a Python-level seam (no CLI can reach it). The deletion log and the DPA-signed marker are
redirected into a private pytest temp dir per test so a test run never touches <repo>/.tmp/. test_dpa_guards.py clears the seam to
prove each guard fires on real paths.
"""

import json
import sys
from pathlib import Path

import pytest

_GJ = (
    Path(__file__).resolve().parents[2]
    / "execution"
    / "gtm_client_workflows"
    / "greenjobs_redesign"
)
if str(_GJ) not in sys.path:
    sys.path.insert(0, str(_GJ))

import dpa_guard  # noqa: E402


@pytest.fixture(autouse=True)
def _dpa_sandbox(tmp_path_factory, monkeypatch):
    # a private dir per test, never inside the test's own tmp_path (some tests list tmp_path's contents)
    d = tmp_path_factory.mktemp("_dpa")
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [tmp_path_factory.getbasetemp()])
    monkeypatch.setattr(dpa_guard, "DELETION_LOG", d / "gj_deletion_log.jsonl")
    marker = d / "greenjobs_dpa_signed.json"
    marker.write_text(
        json.dumps({"signed_on": "2026-01-01", "signed_by": "Controller director"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(dpa_guard, "DPA_MARKER", marker)
    yield


@pytest.fixture(autouse=True)
def _ci_green_offline(monkeypatch, request):
    """release.verify_promotable reads greenjobs-ci's conclusion from GitHub; tests stay offline with a green CI unless
    they pass their own ci_conclusion (test_release.py proves a failing sha is refused); "real_ci" tests opt out."""
    mod = sys.modules.get("release")
    if "real_ci" not in request.node.name and mod is not None and hasattr(mod, "github_ci_conclusion"):
        monkeypatch.setattr(mod, "github_ci_conclusion", lambda sha: "success")
    yield
