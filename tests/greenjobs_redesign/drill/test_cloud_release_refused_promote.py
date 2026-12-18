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
        # DECISION 4: the durable intent is written before the first mutation; it names the exact LKG to restore
        intent = {
            "env": "production",
            "run_id": "stub-run",
            "target_sha": os.environ["STUB_SHA"],
            "stage": "worker_promoted",
            "lkg": {"sha": "0" * 40, "worker_version_id": "V_LIVE", "pages_deployments": {"ie": "D_LIVE"}},
        }
        (ledger / "promotion_intent.json").write_text(json.dumps(intent), encoding="utf-8")
        print("deploy failed after the Worker was deployed", file=sys.stderr)
        sys.exit(1)
if cmd == "recover":
    if "--execute" in args:
        ledger = pathlib.Path(args[args.index("--ledger-dir") + 1])
        stored = json.loads((ledger / "promotion_intent.json").read_text(encoding="utf-8"))
        (ledger / "recovered.json").write_text(json.dumps(stored["lkg"]), encoding="utf-8")
    sys.exit(0)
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


def _run_promote(sb: dict, mode: str, script_mode: str = "promote") -> subprocess.CompletedProcess:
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
        ["bash", str(sb["root"] / GJ_REL / "cloud_release.sh"), script_mode],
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


def _recover_execute_calls(sb: dict) -> list[list[str]]:
    if not sb["log"].exists():
        return []
    calls = [
        json.loads(line)
        for line in sb["log"].read_text(encoding="utf-8").splitlines()
        if line
    ]
    return [c for c in calls if c and c[0] == "recover" and "--execute" in c]


def _seed_failed_promotion(sb: dict) -> None:
    """What a promote that deployed and then failed leaves behind (greenjobs_promote.yml since 15 Dec): its record
    and the durable promotion intent naming the exact LKG. The R2 pull in `recover` is stubbed, so seed it locally."""
    ledger = sb["root"] / ".tmp" / "greenjobs_release" / "production"
    ledger.mkdir(parents=True, exist_ok=True)
    env = {**dict(os.environ), "STUB_LOG": str(sb["log"]) + ".seed", "STUB_SHA": sb["sha"], "STUB_PROMOTE": "deploy_fail"}
    subprocess.run(["python3", str(sb["root"] / GJ_REL / "release.py"), "promote", "--ledger-dir", str(ledger)],
                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    assert (ledger / "promotion_intent.json").exists()


def test_cloud_promote_is_unsupported_and_touches_nothing(sandbox):
    """15 Dec: the one production path is greenjobs_promote.yml. `cloud_release.sh promote` refuses (exit 3) before
    any R2 pull, lock, release.py, smoke or rollback call, and says where to promote instead."""
    _seed_stale_production_record(sandbox["root"])
    proc = _run_promote(sandbox, "deploy_fail")
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "unsupported" in proc.stderr and "greenjobs_promote.yml" in proc.stderr
    assert not sandbox["log"].exists(), "no release.py call may run on a refused cloud promote"


def test_failed_deploy_recovers_to_the_stored_lkg_not_a_record(sandbox):
    """A promote that deployed and then failed is recovered by `release.py recover --execute` to the EXACT LKG stored
    in the durable promotion intent. The script must not roll back from a deploy record any more (strengthened from
    the earlier 'rollback --record' positive control, which restored whatever `previous` a record carried).
    15 Dec: the cloud runner no longer promotes; its `recover` mode carries this path.
    """
    _seed_stale_production_record(sandbox["root"])
    _seed_failed_promotion(sandbox)
    proc = _run_promote(sandbox, "deploy_fail", script_mode="recover")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (
        _rollback_calls(sandbox) == []
    ), "the record-driven rollback must be gone; recovery replaces it"
    calls = _recover_execute_calls(sandbox)
    assert len(calls) == 1, proc.stdout + proc.stderr
    assert (
        calls[0][calls[0].index("--ledger-dir") + 1]
        == ".tmp/greenjobs_release/production"
    )
    # the stub recover writes what it was asked to restore; it must be the stored LKG (V_LIVE / D_LIVE)
    restored = json.loads(
        (
            sandbox["root"] / ".tmp/greenjobs_release/production/recovered.json"
        ).read_text(encoding="utf-8")
    )
    assert restored["worker_version_id"] == "V_LIVE"
    assert restored["pages_deployments"] == {"ie": "D_LIVE"}
