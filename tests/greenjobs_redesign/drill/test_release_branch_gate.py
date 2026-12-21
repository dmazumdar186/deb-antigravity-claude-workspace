"""release_branch_gate.py + the three workflows' release/* wiring (operator approval 2026-12-14).

Accept and reject cases run against a real temporary git repo with an 'origin' remote; nothing is mocked.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
DEPLOY = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "deploy"
WF = ROOT / ".github" / "workflows"
sys.path.insert(0, str(DEPLOY))

import release_branch_gate as G  # noqa: E402

BR = "release/2026-12-15-small-fixes"


def _git(cwd: Path, *a: str) -> str:
    return subprocess.run(
        ["git", *a], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for rel, body in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", msg)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path: Path):
    """origin (bare) with main + an allowlisted release branch; returns (clone, shas)."""
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    tooling = {p: f"tool {p}\n" for p in G.PROTECTED_PATHS}
    base = _commit(work, {**tooling, "app.txt": "v1\n"}, "base")
    _git(work, "checkout", "-qb", BR)
    rel_ok = _commit(work, {"app.txt": "v1 + small fixes\n"}, "small fix")
    rel_unpinned = _commit(work, {"tests.txt": "assert True\n"}, "unreviewed test change")
    rel_drift = _commit(work, {G.PROTECTED_PATHS[0]: "weakened release.py\n"}, "drift")
    _git(work, "checkout", "-q", "main")
    main_only = _commit(work, {"other.txt": "main work\n"}, "main only")
    bare = tmp_path / "origin.git"
    _git(tmp_path, "clone", "-q", "--bare", str(work), str(bare))
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", str(bare), str(clone))
    _git(clone, "fetch", "-q", "origin", f"+refs/heads/{BR}:refs/remotes/origin/{BR}")
    return clone, {
        "rel_unpinned": rel_unpinned,
        "base": base,
        "rel_ok": rel_ok,
        "rel_drift": rel_drift,
        "main_only": main_only,
    }


ALLOW: dict = {}  # filled per test: {BR: [the authorized shas]}


@pytest.fixture(autouse=True)
def _allow(repo):
    _, s = repo
    ALLOW.clear()
    ALLOW[BR] = [s["rel_ok"], s["rel_drift"]]  # rel_drift authorized so the tooling rule alone must refuse it


def test_accept_main_sha_on_main(repo):
    clone, s = repo
    assert G.check(clone, s["main_only"], "", ALLOW).startswith("PASS main")
    assert G.check(clone, s["base"], "main", ALLOW).startswith("PASS main")


def test_accept_allowlisted_release_sha_with_main_tooling(repo):
    clone, s = repo
    assert G.check(clone, s["rel_ok"], BR, ALLOW).startswith(f"PASS {BR}")


@pytest.mark.parametrize(
    "case",
    [
        "release_sha_via_main_path",
        "unlisted",
        "sha_not_authorized",
        "bad_name",
        "not_on_branch",
        "tooling_drift",
        "short_sha",
        "unknown_sha",
        "branch_not_fetched",
    ],
)
def test_reject(repo, case):
    clone, s = repo
    args = {
        "release_sha_via_main_path": (s["rel_ok"], "", ALLOW, "not on main"),
        "unlisted": (
            s["rel_ok"],
            BR,
            {"release/other": [s["rel_ok"]]},
            "not in release_branches.json",
        ),
        "sha_not_authorized": (
            s["rel_unpinned"],
            BR,
            ALLOW,
            "not an authorized sha",
        ),
        "bad_name": (
            s["rel_ok"],
            "release/../main",
            {**ALLOW, "release/x": []},
            "not a valid release",
        ),
        "not_on_branch": (s["main_only"], BR, {BR: [s["main_only"]]}, f"is not on {BR}"),
        "tooling_drift": (s["rel_drift"], BR, ALLOW, "differs from main"),
        "short_sha": (s["rel_ok"][:12], BR, ALLOW, "40 lowercase hex"),
        "unknown_sha": ("0" * 40, BR, ALLOW, "not a commit"),
        "branch_not_fetched": (
            s["rel_ok"],
            "release/never-fetched",
            {"release/never-fetched": [s["rel_ok"]]},
            "not found",
        ),
    }[case]
    sha, branch, allow, needle = args
    with pytest.raises(G.GateError) as ei:
        G.check(clone, sha, branch, allow)
    assert needle in str(ei.value)


def test_cli_exit_codes(repo, tmp_path):
    """End to end through the CLI with an allowlist file: PASS exits 0; unlisted, unauthorized and drift exit 1."""
    clone, s = repo
    allow = tmp_path / "allow.json"
    allow.write_text(json.dumps({"releases": {BR: [s["rel_ok"], s["rel_drift"]]}}))
    script = str(DEPLOY / "release_branch_gate.py")

    def run(sha, branch):
        return subprocess.run([sys.executable, script, "--sha", sha, "--branch", branch, "--repo", str(clone),
                               "--allowlist", str(allow)], capture_output=True, text=True)

    ok = run(s["rel_ok"], BR)
    assert ok.returncode == 0 and ok.stdout.startswith(f"PASS {BR}"), ok.stderr
    for sha, branch in ((s["rel_drift"], BR), (s["rel_unpinned"], BR), (s["rel_ok"], "release/unlisted")):
        bad = run(sha, branch)
        assert bad.returncode == 1 and "RELEASE GATE REFUSED" in bad.stderr, (branch, bad.stdout)


def test_allowlist_on_main_is_valid_and_rejects_bad_shapes(tmp_path):
    real = G.load_allowlist()
    assert real and all(G.BRANCH_RE.match(b) for b in real)
    bad = tmp_path / "a.json"
    for text in ('{"releases": {"main": []}}', '{"releases": {"release/x": ["abc"]}}',
                 '{"branches": ["release/x"]}', '{"releases": {"release/x": "' + "a" * 40 + '"}}', "not json"):
        bad.write_text(text)
        with pytest.raises(G.GateError):
            G.load_allowlist(bad)


def test_protected_paths_exist_on_this_checkout():
    missing = [p for p in G.PROTECTED_PATHS if not (ROOT / p).is_file()]
    assert not missing, missing


# ---- workflow wiring -------------------------------------------------------------------------------------------


def _wf(name: str) -> dict:
    d = yaml.safe_load((WF / name).read_text(encoding="utf-8"))
    d["on"] = d.get("on", d.get(True))
    return d


def test_promote_dispatches_from_main_only_and_runs_the_gate_from_the_main_checkout():
    d = _wf("greenjobs_promote.yml")
    assert "release_branch" in d["on"]["workflow_dispatch"]["inputs"]
    v = d["jobs"]["verify"]
    assert v["if"].strip() == "github.ref == 'refs/heads/main'"
    assert v["steps"][0]["with"]["ref"] == "main"
    run = "\n".join(st.get("run", "") for st in v["steps"])
    assert "release_branch_gate.py" in run and "--branch" in run
    assert "${{" not in run, "inputs reach the shell via env only"
    assert d["jobs"]["promote"]["environment"] == "production"
    assert "concurrency" not in d, "the production group sits on the promote job, after verify"
    assert d["jobs"]["promote"]["concurrency"]["group"] == "greenjobs-deploy-production"


def test_cd_staging_authorizes_before_the_deploy_queue():
    """Audit finding 3: an unlisted release/* push must fail before it can replace a pending main deploy."""
    d = _wf("greenjobs_cd_staging.yml")
    assert "concurrency" not in d, "the deploy group sits on the deploy job, after authorize"
    auth, dep = d["jobs"]["authorize"], d["jobs"]["deploy-staging"]
    assert "concurrency" not in auth and "environment" not in auth
    assert "secrets." not in yaml.safe_dump(auth)
    assert dep["needs"] == ["authorize", "trusted-ci"] and "needs.authorize.result == 'success'" in dep["if"]
    assert "concurrency" not in d["jobs"]["trusted-ci"] and "environment" not in d["jobs"]["trusted-ci"]
    assert "secrets." not in yaml.safe_dump(d["jobs"]["trusted-ci"])
    assert dep["concurrency"]["group"].startswith("greenjobs-deploy-")
    assert dep["concurrency"]["cancel-in-progress"] is False
    run = "\n".join(st.get("run", "") for st in auth["steps"])
    assert "_gate/" in run and "release_branch_gate.py" in run and "${{" not in run
    pin = next(st for st in auth["steps"] if st.get("id") == "tooling")["run"]
    assert 'merge-base --is-ancestor "$T" origin/main' in pin
    assert next(st for st in auth["steps"] if st.get("with", {}).get("path") == "_gate")["with"]["ref"] == (
        "${{ steps.tooling.outputs.sha }}")


def test_cd_staging_accepts_release_branches_but_takes_the_gate_from_main():
    d = _wf("greenjobs_cd_staging.yml")
    # PR 62 review, finding 4: a push to main never stages main's tip; main is reached by an explicit dispatch only
    assert d["on"]["workflow_run"]["branches"] == ["release/**"]
    assert "startsWith(github.event.workflow_run.head_branch, 'release/')" in d["jobs"]["authorize"]["if"]
    assert "vars.GREENJOBS_STAGING_READY == 'true'" in d["jobs"]["authorize"]["if"]
    steps = d["jobs"]["deploy-staging"]["steps"]  # the deploy job re-runs the gate before preflight (defence in depth)
    gate_co = next(
        i for i, st in enumerate(steps) if st.get("with", {}).get("path") == "_gate"
    )
    assert steps[gate_co]["with"]["ref"] == "${{ needs.authorize.outputs.tooling_sha }}"  # main, pinned once
    gate_run = next(
        i
        for i, st in enumerate(steps)
        if "_gate/" in st.get("run", "") and "release_branch_gate.py" in st["run"]
    )
    preflight = next(
        i for i, st in enumerate(steps) if "preflight" in st.get("run", "")
    )
    assert gate_co < gate_run < preflight
    assert "${{" not in steps[gate_run]["run"]


def test_ci_runs_on_release_branch_pushes():
    d = _wf("greenjobs_ci.yml")
    assert d["on"]["push"]["branches"] == ["main", "release/**"]
