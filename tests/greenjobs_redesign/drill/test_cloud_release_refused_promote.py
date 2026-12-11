"""GRE-INT-176 regression: `cloud_release.sh promote` must not roll production back when the promote was refused
before it deployed anything.

Incident (11 Dec 00:52-01:02 CET, SESSION_HANDOFF_2026-12-11.md): two refused promotes rolled production back one
release, because the rollback branch read an OLD `.tmp/greenjobs_release/production/deploy_record.json` left by an
earlier promote. A refused promote writes no new record (release.py promote raises GateError before finish()), so
the script found the stale record and restored its `previous` target.

Offline only: every Cloudflare / GitHub / R2 / smoke call is replaced by a stub in a throwaway git repository. No
network, no production resource, no real token. The stubs mirror the release.py behaviour the script depends on.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT_REL = Path(
    "execution/gtm_client_workflows/greenjobs_redesign/deploy/cloud_release.sh"
)
GJ_REL = SCRIPT_REL.parent

STUB_RELEASE_PY = r"""
import json, os, pathlib, sys
args = sys.argv[1:]
cmd = args[0] if args else ""
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
if cmd == "promote":
    mode = os.environ.get("STUB_PROMOTE", "refuse")
    ledger = pathlib.Path(args[args.index("--ledger-dir") + 1])
    if mode == "refuse":
        # release.py promote raises GateError before Release.finish(): no record is written
        print("GATE: refused before any deploy", file=sys.stderr)
        sys.exit(3)
    if mode == "deploy_fail":
        ledger.mkdir(parents=True, exist_ok=True)
        rec = {
            "env": "production",
            "sha": os.environ["STUB_SHA"],
            "worker_version_id": "V_NEW",
            "pages_deployments": {"ie": "D_NEW"},
            "previous": {
                "worker_version_id": "V_LIVE",
                "pages_deployments": {"ie": "D_LIVE"},
                "first_deploy": False,
            },
            "status": "failed",
            "rollback": None,
        }
        (ledger / "deploy_record.json").write_text(json.dumps(rec), encoding="utf-8")
        print("deploy failed after the Worker was deployed", file=sys.stderr)
        sys.exit(1)
sys.exit(0)
"""

STUB_OK = "import sys\nsys.exit(0)\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture()
def sandbox(tmp_path: Path) -> dict:
    root = tmp_path / "repo"
    gj = root / GJ_REL
    gj.mkdir(parents=True)
    shutil.copy(REPO / SCRIPT_REL, gj / "cloud_release.sh")
    (gj / "release.py").write_text(STUB_RELEASE_PY, encoding="utf-8")
    (gj / "smoke.py").write_text(STUB_OK, encoding="utf-8")
    (gj / "release_ledger_r2.py").write_text(STUB_OK, encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "npm").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (bindir / "npm").chmod(0o755)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "stub release tree")
    sha = _git(root, "rev-parse", "HEAD")
    return {"root": root, "bindir": bindir, "log": tmp_path / "calls.log", "sha": sha}


def _seed_stale_production_record(root: Path) -> None:
    """A record from an EARLIER successful promote: live = V_LIVE, that release's previous = V_OLDER."""
    ledger = root / ".tmp" / "greenjobs_release" / "production"
    ledger.mkdir(parents=True)
    stale = {
        "env": "production",
        "sha": "0" * 40,
        "worker_version_id": "V_LIVE",
        "pages_deployments": {"ie": "D_LIVE"},
        "previous": {
            "worker_version_id": "V_OLDER",
            "pages_deployments": {"ie": "D_OLDER"},
            "first_deploy": False,
        },
        "status": "deployed",
        "rollback": None,
    }
    (ledger / "deploy_record.json").write_text(json.dumps(stale), encoding="utf-8")


def _run_promote(sb: dict, mode: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": f"{sb['bindir']}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(sb["root"].parent),
        "CLAUDE_CODE_REMOTE": "true",
        "CLOUDFLARE_API_TOKEN": "stub",
        "CLOUDFLARE_ACCOUNT_ID": "stub",
        "GREENJOBS_CF_TOKEN": "stub",
        "GH_TOKEN": "stub",
        "STUB_LOG": str(sb["log"]),
        "STUB_SHA": sb["sha"],
        "STUB_PROMOTE": mode,
    }
    return subprocess.run(
        ["bash", str(sb["root"] / GJ_REL / "cloud_release.sh"), "promote"],
        cwd=sb["root"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _rollback_calls(sb: dict) -> list[list[str]]:
    if not sb["log"].exists():
        return []
    calls = [
        json.loads(line)
        for line in sb["log"].read_text(encoding="utf-8").splitlines()
        if line
    ]
    return [c for c in calls if c and c[0] == "rollback"]


def test_refused_promote_with_stale_record_does_not_roll_back(sandbox):
    """RED on the original script: the stale record drives a rollback that restores V_OLDER in production."""
    _seed_stale_production_record(sandbox["root"])
    proc = _run_promote(sandbox, "refuse")
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert _rollback_calls(sandbox) == [], (
        "a promote refused before any deploy must not roll production back; "
        "rollback was invoked from a record left by an earlier run"
    )


def test_refused_promote_without_any_record_does_not_roll_back(sandbox):
    """Control: no record at all, nothing to roll back. Passes on the original and must keep passing."""
    proc = _run_promote(sandbox, "refuse")
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert _rollback_calls(sandbox) == []


def test_failed_deploy_rolls_back_to_its_own_recorded_previous(sandbox):
    """Positive control: a promote that deployed and then failed must still roll back to the release that was live
    before it. Passes on the original and must keep passing after the fix."""
    _seed_stale_production_record(sandbox["root"])
    proc = _run_promote(sandbox, "deploy_fail")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    calls = _rollback_calls(sandbox)
    assert len(calls) == 1, proc.stdout + proc.stderr
    record_arg = calls[0][calls[0].index("--record") + 1]
    # the script runs in the sandbox root, so its relative --record path resolves there, not in the pytest cwd
    restored = json.loads((sandbox["root"] / record_arg).read_text(encoding="utf-8"))
    assert restored["sha"] == sandbox["sha"]
    assert restored["previous"]["worker_version_id"] == "V_LIVE"
