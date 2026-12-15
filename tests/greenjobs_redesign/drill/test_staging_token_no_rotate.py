"""15 Dec regression: no GreenJobs script rotates the staging-only Access service token by default.

Finding (operator, 15 Dec): the staging-gj token was rotated about 50 times in 7 days. Source: `cloud_release.sh stage`
and `editor_journey_staging.mjs` both POSTed `access/service_tokens/<id>/rotate` on every run (8 Dec design), which
invalidated the pair stored in the GitHub staging-gj environment. Rotation now needs an explicit opt-in naming the
exact token id. Offline: `curl` is a stub that logs its arguments; no network, no real token.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
GJ_REL = Path("execution/gtm_client_workflows/greenjobs_redesign/deploy")
STG_TOKEN_ID = "89e14512-6005-4bfa-8f6e-3b243db08595"


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
                   cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture()
def sandbox(tmp_path: Path) -> dict:
    root = tmp_path / "repo"
    gj = root / GJ_REL
    gj.mkdir(parents=True)
    shutil.copy(REPO / GJ_REL / "cloud_release.sh", gj / "cloud_release.sh")
    for name in ("release.py", "smoke.py", "release_ledger_r2.py"):
        (gj / name).write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "curl.log"
    (bindir / "curl").write_text(f'#!/bin/sh\necho "$@" >> "{log}"\necho \'{{"errors":[{{"code":10000}}]}}\'\n',
                                 encoding="utf-8")
    (bindir / "npm").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    for f in ("curl", "npm"):
        (bindir / f).chmod(0o755)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "stub")
    return {"root": root, "bindir": bindir, "log": log}


def _stage(sb: dict, extra: dict) -> subprocess.CompletedProcess:
    env = {"PATH": f"{sb['bindir']}{os.pathsep}{os.environ['PATH']}", "HOME": str(sb["root"].parent),
           "CLAUDE_CODE_REMOTE": "true", "CLOUDFLARE_API_TOKEN": "stub", "CLOUDFLARE_ACCOUNT_ID": "stub",
           "GREENJOBS_CF_TOKEN": "stub", "GH_TOKEN": "stub", **extra}
    return subprocess.run(["bash", str(sb["root"] / GJ_REL / "cloud_release.sh"), "stage"], cwd=sb["root"],
                          env=env, capture_output=True, text=True, timeout=60)


def _rotate_calls(sb: dict) -> list[str]:
    if not sb["log"].exists():
        return []
    return [ln for ln in sb["log"].read_text(encoding="utf-8").splitlines() if "/rotate" in ln]


def test_stage_without_pair_refuses_and_never_rotates(sandbox):
    r = _stage(sandbox, {})
    assert r.returncode == 2, r.stderr
    assert "no rotation by default" in r.stderr
    assert _rotate_calls(sandbox) == []


def test_stage_with_env_pair_never_rotates(sandbox):
    r = _stage(sandbox, {"GREENJOBS_SMOKE_ACCESS_CLIENT_ID_STAGING_GJ": "stub.access",
                         "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET_STAGING_GJ": "stub"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert _rotate_calls(sandbox) == []


def test_wrong_opt_in_value_never_rotates(sandbox):
    r = _stage(sandbox, {"GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE": "1"})
    assert r.returncode == 2
    assert _rotate_calls(sandbox) == []


def test_explicit_opt_in_rotates_only_the_pinned_token(sandbox):
    r = _stage(sandbox, {"GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE": STG_TOKEN_ID})
    assert r.returncode == 5  # stub curl returns an error body, so the script refuses after the one attempt
    calls = _rotate_calls(sandbox)
    assert len(calls) == 1 and f"service_tokens/{STG_TOKEN_ID}/rotate" in calls[0]


def test_no_unguarded_rotate_call_in_repo_scripts():
    """Every service-token rotate call sits behind the opt-in; none enumerates tokens by name."""
    hits = []
    for rel in ("execution", "tests", ".github"):
        for p in (REPO / rel).rglob("*"):
            if p.suffix not in {".sh", ".py", ".mjs", ".js", ".yml", ".yaml"} or not p.is_file() or p == Path(__file__):
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            if re.search(r"service_tokens/[^\s\"'`]*/rotate", text):
                hits.append(p)
                assert "GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE" in text, f"{p} rotates without the opt-in"
            assert not re.search(r"access/service_tokens\?[^\s\"']*name=", text), f"{p} enumerates tokens by name"
    assert len(hits) == 2, hits
