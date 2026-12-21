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


# --- repo scan: discovery boundary (16 Dec, nightly run 49673633158) ---------------------------------------------
# The scan guards first-party source: every tracked or untracked script under SCAN_ROOTS. It must not read
# installed third-party packages: after `npm ci` the Cloudflare SDK sits in platform_worker/node_modules and
# legitimately contains the rotate endpoint. Only the directories below are left out, by exact name (or, for a
# virtualenv, by its pyvenv.cfg marker). test_no_tracked_file_hides_in_a_dependency_directory keeps the rule
# honest: nothing committed to this repository may live in one of them, so the exclusion cannot hide our code.
SCAN_ROOTS = ("execution", "tests", ".github", "scripts", "deliverables")
SCAN_SUFFIXES = {".sh", ".bash", ".py", ".mjs", ".cjs", ".js", ".ts", ".yml", ".yaml"}
DEPENDENCY_DIRS = frozenset({
    "node_modules", "bower_components", ".pnpm-store", ".yarn",      # installed Node packages and their caches
    "site-packages", "dist-packages", "__pypackages__",              # installed Python packages
    ".venv", "venv", ".tox", ".nox",                                 # virtualenvs (also: any dir with pyvenv.cfg)
    ".wrangler",                                                     # wrangler's bundled-SDK cache and local state
})
ROTATE_CALL = re.compile(r"service_tokens/[^\s\"'`]*/rotate")
NAME_ENUMERATION = re.compile(r"access/service_tokens\?[^\s\"']*name=")
OPT_IN = "GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE"


def _is_dependency_dir(d: Path) -> bool:
    return d.name in DEPENDENCY_DIRS or (d / "pyvenv.cfg").is_file()


def _first_party_files(repo: Path, roots=SCAN_ROOTS):
    """Every script file under the scan roots, minus installed-dependency directories (pruned, never entered)."""
    for rel in roots:
        for cur, dirs, files in os.walk(repo / rel):
            dirs[:] = sorted(d for d in dirs if not _is_dependency_dir(Path(cur) / d))
            for name in sorted(files):
                p = Path(cur) / name
                if p.suffix in SCAN_SUFFIXES and p.is_file():
                    yield p


def _scan(repo: Path, skip: frozenset = frozenset()) -> tuple[list[Path], list[str]]:
    """(files that contain a rotate call, violations). Same two rules as before the boundary fix."""
    hits, violations = [], []
    for p in _first_party_files(repo):
        if p in skip:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if ROTATE_CALL.search(text):
            hits.append(p)
            if OPT_IN not in text:
                violations.append(f"{p} rotates without the opt-in")
        if NAME_ENUMERATION.search(text):
            violations.append(f"{p} enumerates tokens by name")
    return hits, violations


def test_no_unguarded_rotate_call_in_repo_scripts():
    """Every service-token rotate call sits behind the opt-in; none enumerates tokens by name."""
    hits, violations = _scan(REPO, skip=frozenset({Path(__file__).resolve()}))
    assert violations == []
    assert sorted(p.relative_to(REPO).as_posix() for p in hits) == [
        "execution/gtm_client_workflows/greenjobs_redesign/deploy/cloud_release.sh",
        "tests/greenjobs_redesign/staging/editor_journey_staging.mjs",
    ]


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


_UNGUARDED = 'curl -X POST "$API/access/service_tokens/$ID/rotate"\n'
_GUARDED = '[ "$GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE" = "$ID" ] && ' + _UNGUARDED


@pytest.mark.parametrize("rel", [
    "execution/gtm_client_workflows/greenjobs_redesign/deploy/new_release.sh",
    "execution/modules/cf_tokens.py",
    "tests/greenjobs_redesign/staging/new_journey.mjs",
    ".github/workflows/new_job.yml",
    "scripts/ops_helper.sh",
    "deliverables/any_build/run.sh",
    "execution/platform_worker/src/vendor/sdk_copy.js",            # a first-party copy is first-party
    "execution/node_modules_tools/rotate.js",                      # a look-alike name is not a dependency dir
    "tests/venv_helpers/rotate.py",
])
def test_scan_catches_an_unguarded_rotate_call_in_first_party_source(tmp_path, rel):
    bad = _write(tmp_path, rel, _UNGUARDED)
    hits, violations = _scan(tmp_path)
    assert hits == [bad]
    assert violations == [f"{bad} rotates without the opt-in"]


def test_scan_catches_token_enumeration_by_name(tmp_path):
    bad = _write(tmp_path, "execution/deploy/find_token.sh", 'curl "$API/access/service_tokens?name=staging-gj"\n')
    hits, violations = _scan(tmp_path)
    assert hits == [] and violations == [f"{bad} enumerates tokens by name"]


def test_scan_accepts_a_guarded_rotate_call_and_still_counts_it(tmp_path):
    ok = _write(tmp_path, "execution/deploy/guarded.sh", _GUARDED)
    assert _scan(tmp_path) == ([ok], [])


@pytest.mark.parametrize("rel", [
    "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/node_modules/cloudflare/resources/zero-trust/access/service-tokens.mjs",
    "execution/app/node_modules/.pnpm/cloudflare@5/node_modules/cloudflare/index.js",
    "tests/.venv/lib/python3.13/site-packages/cloudflare/resources/tokens.py",
    "execution/tool/lib/python3.13/site-packages/cloudflare/tokens.py",
    "execution/platform_worker/.wrangler/tmp/bundle/sdk.js",
])
def test_scan_does_not_read_installed_dependency_directories(tmp_path, rel):
    _write(tmp_path, rel, _UNGUARDED)
    first_party = _write(tmp_path, "execution/deploy/unguarded.sh", _UNGUARDED)   # the safeguard still fires beside it
    hits, violations = _scan(tmp_path)
    assert hits == [first_party]
    assert violations == [f"{first_party} rotates without the opt-in"]


def test_scan_treats_a_directory_with_pyvenv_cfg_as_a_virtualenv(tmp_path):
    _write(tmp_path, "execution/tool/myenv/pyvenv.cfg", "home = /usr/bin\n")
    _write(tmp_path, "execution/tool/myenv/lib/cloudflare/tokens.py", _UNGUARDED)
    assert _scan(tmp_path) == ([], [])
    (tmp_path / "execution/tool/myenv/pyvenv.cfg").unlink()                      # without the marker it is ours
    assert len(_scan(tmp_path)[1]) == 1


def test_no_tracked_file_hides_in_a_dependency_directory():
    """The exclusion covers installed packages only: nothing committed to the repository lives in such a directory."""
    out = subprocess.run(["git", "ls-files", "-z", "--", *SCAN_ROOTS], cwd=REPO, check=True, capture_output=True,
                         text=True, encoding="utf-8").stdout
    tracked = [f for f in out.split("\0") if f]
    assert len(tracked) > 100, "git ls-files returned too little to trust"
    hidden = [f for f in tracked if DEPENDENCY_DIRS.intersection(Path(f).parts[:-1])]
    cfg_dirs = {Path(f).parent.as_posix() + "/" for f in tracked if Path(f).name == "pyvenv.cfg"}
    hidden += [f for f in tracked if any(f.startswith(d) for d in cfg_dirs)]
    assert hidden == [], f"tracked files inside a dependency directory are not scanned: {hidden[:5]}"
