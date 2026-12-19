"""Offline tests for ops/mint_staging_sessions.py and the cd-staging session wiring (no network, spend 0.00)."""

import importlib.util
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
OPS = REPO / "execution/gtm_client_workflows/greenjobs_redesign/ops"
spec = importlib.util.spec_from_file_location("mint", OPS / "mint_staging_sessions.py")
mint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mint)
WF = REPO / ".github/workflows/greenjobs_cd_staging.yml"


def test_nonstaff_identity_never_on_a_staff_list():
    staff = mint.staff_lists()
    assert "debanjan@prodcraft.fyi" in staff
    assert mint.ROLES["nonstaff"][0] == "debolshop@gmail.com"
    assert mint.guard_nonstaff(staff) is None
    assert mint.guard_nonstaff(staff | {"debolshop@gmail.com"}).startswith("refused")


def test_check_mode_sets_nothing(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(mint.subprocess, "run", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(mint.subprocess, "Popen", lambda *a, **k: calls.append(a))
    assert mint.main(["--repo", "o/r"]) == 0
    assert calls == [] and "--check" in capsys.readouterr().out


def test_dispatch_needs_full_shas():
    assert mint.main(["--repo", "o/r", "--dispatch", "abc"]) == 2


def _step(name_part):
    job = yaml.safe_load(WF.read_text(encoding="utf-8"))["jobs"]["deploy-staging"]
    return next(s for s in job["steps"] if name_part in s.get("name", "")), job


def test_workflow_session_wiring():
    ev, job = _step("Run the 97-case matrix")
    assert job["environment"] == "staging-gj"
    run = ev["run"]
    assert "secrets.GREENJOBS_STAGING_GJ_STAFF_SESSION" in ev["env"]["STAFF_SESSION"]
    assert "secrets.GREENJOBS_STAGING_GJ_NONSTAFF_SESSION" in ev["env"]["NONSTAFF_SESSION"]
    assert "umask 077" in run and "$RUNNER_TEMP/gj_staff_session" in run
    assert re.search(r"for needs in [^;]*\blive_signin; do", run), "live_signin must run last"
    assert "live_signin) stage_sessions; extra=(--session-final)" in run
    assert not re.search(r"echo[^\n]*\$(NON)?STAFF_SESSION\b(?!\")", run.replace('"$STAFF_SESSION"', ""))
    chk, _ = _step("Check the Access session secrets")
    assert "::add-mask::$STAFF_SESSION" in chk["run"] and "::add-mask::$NONSTAFF_SESSION" in chk["run"]
    rm, _ = _step("Remove the Access session files")
    assert rm["if"] == "always()" and "gj_nonstaff_session" in rm["run"]
