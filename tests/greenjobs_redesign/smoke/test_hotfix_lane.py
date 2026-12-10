"""Offline tests for the GreenJobs hotfix lane (operator 10 Dec, "yeah do it").

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_hotfix_lane.py -q
Covers: release.py apply_hotfix_gate (accepts a merged descendant of the live sha touching only manifest paths;
refuses an extra path, a non-descendant, an expired or missing manifest, SKIP>0, origin/main itself, a sha not
merged into main, CI not green, a /api/health mismatch, an unknown live sha); the normal-promote no-revert gate;
the rollback decision (a refused gate never rolls back, a D1 or Worker write does) in release.py and in
cloud_release.sh (stub python3/npm on PATH, temp git repo). No network, no Cloudflare, dummy env values only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
DEPLOY = ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
sys.path.insert(0, str(DEPLOY))
sys.path.insert(0, str(HERE))
import release  # noqa: E402
from test_release import (
    FakeCF,
    mk,
    no_toml_placeholders,
    resolved,
    staging_pass,
)  # noqa: E402,F401

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)
PATHS = ["app/fix.py", "app/fix2.py"]


def git(repo: Path, *cmd: str) -> str:
    r = subprocess.run(
        ["git", *cmd],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def commit(repo: Path, files: dict[str, str], msg: str) -> str:
    for name, body in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(body, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path):
    """A0 -> A (live). B: hotfix of app/fix.py. X: fix2 + an extra path. N: from A0 (not a descendant of A).
    U: hotfix never merged. M (origin/main): A + merges of B, X, N (strategy ours: ancestry only).
    """
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.invalid")
    git(r, "config", "user.name", "t")
    git(r, "config", "commit.gpgsign", "false")
    a0 = commit(
        r, {"app/fix.py": "0\n", "app/fix2.py": "0\n", "app/other.py": "0\n"}, "A0"
    )
    a = commit(r, {"app/fix.py": "1\n"}, "A live")
    c = {"A0": a0, "A": a}
    for name, base, files in (
        ("B", a, {"app/fix.py": "hotfix\n"}),
        ("X", a, {"app/fix2.py": "x\n", "app/other.py": "extra\n"}),
        ("N", a0, {"app/fix.py": "n\n"}),
        ("U", a, {"app/fix.py": "unmerged\n"}),
    ):
        git(r, "checkout", "-q", "-b", f"b_{name}", base)
        c[name] = commit(r, files, name)
    git(r, "checkout", "-q", "main")
    git(r, "merge", "-q", "-s", "ours", "--no-edit", c["B"], c["X"], c["N"])
    c["M"] = git(r, "rev-parse", "HEAD")
    c["repo"] = r
    return c


@pytest.fixture()
def evidence(tmp_path, monkeypatch):
    d = tmp_path / "evidence"
    monkeypatch.setattr(release, "GATE_EVIDENCE_DIR", d)
    return d


def live_record(path: Path, sha: str, **over) -> Path:
    rec = {
        "env": "production",
        "executed": True,
        "status": "deployed",
        "smoke": {"status": "pass"},
        "sha": sha,
    }
    rec.update(over)
    path.write_text(json.dumps(rec), encoding="utf-8")
    return path


def manifest(path: Path, **over) -> Path:
    m = {
        "kind": release.HOTFIX_KIND,
        "paths": PATHS,
        "approved_at_utc": (NOW - dt.timedelta(hours=1)).isoformat(),
        "expires_utc": (NOW + dt.timedelta(hours=23)).isoformat(),
        "approved_by": "operator",
        "operator_quote": "yeah do it",
    }
    m.update(over)
    path.write_text(json.dumps(m), encoding="utf-8")
    return path


def smoke(path: Path, skip: int = 0) -> Path:
    checks = [{"name": "health", "status": "pass"}] + [
        {"name": f"s{i}", "status": "skip"} for i in range(skip)
    ]
    path.write_text(
        json.dumps({"status": "pass", "mode": "full", "checks": checks}),
        encoding="utf-8",
    )
    return path


@pytest.fixture()
def gate(repo, tmp_path, evidence):
    """Calls apply_hotfix_gate with a valid setup; keyword overrides change one input at a time."""

    def run(
        sha=None,
        *,
        man="ok",
        live=None,
        skip=0,
        main=None,
        ci="success",
        health=None,
        smoke_on=True,
    ):
        if man == "ok":
            man = manifest(tmp_path / "manifest.json")
        args = argparse.Namespace(
            sha=sha or repo["B"],
            hotfix=man,
            live_record=live or live_record(tmp_path / "live.json", repo["A"]),
            ledger_dir=None,
            smoke_result=smoke(tmp_path / "smoke.json", skip) if smoke_on else None,
        )
        return release.apply_hotfix_gate(
            args,
            NOW,
            main_sha=main or repo["M"],
            ci_conclusion=lambda s: ci,
            live_health=health,
            need_smoke=smoke_on,
            cwd=repo["repo"],
        )

    return run


# ── hotfix gate ─────────────────────────────────────────────────────────────


def test_accepts_merged_descendant_touching_only_listed_paths(gate, repo, evidence):
    rep = gate(health=lambda: {"ie": repo["A"], "uk": repo["A"]})
    assert rep["verdict"] == "HOTFIX" and rep["files_since_live"] == ["app/fix.py"]
    assert rep["smoke_skips"] == 0 and rep["merged_into_main"] is True
    out = json.loads(
        (evidence / f"release_hotfix_gate_{repo['B'][:12]}_promote.json").read_text()
    )
    assert out["live_sha"] == repo["A"] and out["waived"] == [
        "newest origin/main",
        "97/97 matrix count",
    ]


def test_refuses_extra_path(gate, repo):
    with pytest.raises(release.GateError, match="outside"):
        gate(repo["X"])


def test_refuses_a_file_that_only_shares_a_listed_prefix(gate, repo, tmp_path):
    # "app/fix.p" is not "app/fix.py": an entry is an exact file unless it ends in "/"
    with pytest.raises(release.GateError, match="outside"):
        gate(man=manifest(tmp_path / "m.json", paths=["app/fix.p"]))


def test_refuses_non_descendant(gate, repo):
    with pytest.raises(release.GateError, match="does not descend"):
        gate(repo["N"])


def test_refuses_expired_manifest(gate, tmp_path):
    m = manifest(
        tmp_path / "m.json",
        approved_at_utc=(NOW - dt.timedelta(hours=5)).isoformat(),
        expires_utc=(NOW - dt.timedelta(minutes=1)).isoformat(),
    )
    with pytest.raises(release.GateError, match="expired"):
        gate(man=m)


def test_refuses_over_long_manifest_life(gate, tmp_path):
    m = manifest(
        tmp_path / "m.json", expires_utc=(NOW + dt.timedelta(hours=60)).isoformat()
    )
    with pytest.raises(release.GateError, match="manifest life"):
        gate(man=m)


@pytest.mark.parametrize("man", [None, "missing"])
def test_refuses_missing_manifest(gate, tmp_path, man):
    with pytest.raises(
        release.GateError, match="needs a manifest|missing or unreadable"
    ):
        gate(man=None if man is None else tmp_path / "nope.json")


def test_refuses_skip_in_staging_smoke(gate):
    with pytest.raises(release.GateError, match="0 SKIP"):
        gate(skip=1)


def test_promote_refuses_without_smoke_result(gate, repo, tmp_path):
    args = argparse.Namespace(
        sha=repo["B"],
        hotfix=manifest(tmp_path / "m.json"),
        live_record=live_record(tmp_path / "l.json", repo["A"]),
        ledger_dir=None,
        smoke_result=None,
    )
    with pytest.raises(release.GateError, match="needs --smoke-result"):
        release.apply_hotfix_gate(
            args,
            NOW,
            main_sha=repo["M"],
            ci_conclusion=lambda s: "success",
            cwd=repo["repo"],
        )


def test_refuses_origin_main_itself(gate, repo):
    with pytest.raises(release.GateError, match="origin/main itself"):
        gate(main=repo["B"])


def test_refuses_hotfix_not_merged_into_main(gate, repo, tmp_path):
    m = manifest(tmp_path / "m.json", paths=["app/fix.py"])
    with pytest.raises(release.GateError, match="not merged into origin/main"):
        gate(repo["U"], man=m)


def test_refuses_ci_not_green(gate):
    with pytest.raises(release.GateError, match="CI gate"):
        gate(ci="failure")


def test_refuses_health_mismatch(gate, repo):
    with pytest.raises(release.GateError, match="api/health"):
        gate(health=lambda: {"ie": repo["A"], "uk": repo["N"]})
    with pytest.raises(release.GateError, match="api/health"):
        gate(health=lambda: {"ie": None, "uk": repo["A"]})


def test_refuses_unknown_or_failed_live_record(gate, repo, tmp_path):
    with pytest.raises(release.GateError, match="not a live build"):
        gate(live=live_record(tmp_path / "f.json", repo["A"], status="failed"))
    with pytest.raises(release.GateError, match="rolled back"):
        gate(
            live=live_record(
                tmp_path / "r.json", repo["A"], rollback={"status": "done"}
            )
        )
    args = argparse.Namespace(
        sha=repo["B"],
        hotfix=manifest(tmp_path / "m.json"),
        live_record=None,
        ledger_dir=None,
        smoke_result=None,
    )
    with pytest.raises(release.GateError, match="live sha unknown"):
        release.apply_hotfix_gate(
            args, NOW, main_sha=repo["M"], need_smoke=False, cwd=repo["repo"]
        )


def test_stage_variant_needs_no_smoke(gate, repo, evidence):
    assert gate(smoke_on=False)["stage"] == "stage"
    assert (evidence / f"release_hotfix_gate_{repo['B'][:12]}_stage.json").is_file()


def test_manifest_paths_refuse_globs_parents_and_top_level(gate, tmp_path):
    for bad in (
        ["app/*.py"],
        ["../x/y"],
        ["./app/fix.py"],
        ["fix.py"],
        [".env"],
        ["/app/fix.py"],
    ):
        with pytest.raises(release.GateError, match="manifest path"):
            gate(man=manifest(tmp_path / "m.json", paths=bad))


def test_hotfix_and_override_are_exclusive(tmp_path):
    args = argparse.Namespace(
        hotfix=tmp_path / "m.json", gate_override=tmp_path / "o.json"
    )
    with pytest.raises(release.GateError, match="exclusive"):
        release.enforce_release_gate(args)


# ── normal promote: never silently revert what production serves ──────────


def test_no_revert_accepts_a_release_containing_the_live_sha(repo):
    release.check_no_revert(repo["M"], {"ie": repo["A"], "uk": repo["B"]}, repo["repo"])


def test_no_revert_refuses_a_release_that_drops_a_live_hotfix(repo):
    with pytest.raises(release.GateError, match="would revert"):
        release.check_no_revert(
            repo["M"], {"ie": repo["U"], "uk": repo["U"]}, repo["repo"]
        )


def test_no_revert_health_fallback_and_fail_closed(repo, tmp_path):
    args = argparse.Namespace(
        sha=repo["M"],
        live_record=live_record(tmp_path / "l.json", repo["A"]),
        ledger_dir=None,
    )
    # a site that does not answer falls back to the production record (A is in M)
    release.enforce_no_revert(
        args, health=lambda: {"ie": repo["A"], "uk": None}, cwd=repo["repo"]
    )
    args.live_record = live_record(tmp_path / "u.json", repo["U"])
    with pytest.raises(release.GateError, match="would revert"):
        release.enforce_no_revert(
            args, health=lambda: {"ie": None, "uk": None}, cwd=repo["repo"]
        )
    args.live_record = None
    with pytest.raises(release.GateError, match="live sha unknown"):
        release.enforce_no_revert(
            args, health=lambda: {"ie": None, "uk": None}, cwd=repo["repo"]
        )


def test_main_runs_no_revert_on_a_normal_execute_promote(monkeypatch, tmp_path):
    calls = []
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setattr(release, "ci_deploy_problem", lambda *a, **k: None)
    monkeypatch.setattr(release, "config_preflight", lambda *a, **k: [])
    monkeypatch.setattr(release, "enforce_release_gate", lambda a: calls.append("gate"))

    def refuse(a):
        calls.append("no-revert")
        raise release.GateError("no-revert gate: test")

    monkeypatch.setattr(release, "enforce_no_revert", refuse)
    monkeypatch.setattr(
        release.Release, "promote", lambda *a, **k: calls.append("PROMOTE")
    )
    rc = release.main(
        ["promote", "--sha", "a" * 40, "--ledger-dir", str(tmp_path), "--execute"]
    )
    assert rc == 3 and calls == ["gate", "no-revert"]


# ── rollback only after a production write started ───────────────────────


def test_rollback_needed_decision():
    sha = "c" * 40
    base = {"env": "production", "executed": True, "sha": sha, "deploy_started": []}
    assert release.rollback_needed(None, sha) is False
    assert (
        release.rollback_needed(
            {**base, "deploy_started": ["worker"], "sha": "d" * 40}, sha
        )
        is False
    )  # stale
    assert release.rollback_needed(base, sha) is False
    assert release.rollback_needed({**base, "deploy_started": ["worker"]}, sha) is True
    assert release.rollback_needed({**base, "deploy_started": ["d1"]}, sha) is True
    assert (
        release.rollback_needed({**base, "worker_version_id": "v"}, sha) is True
    )  # older record shape
    assert (
        release.rollback_needed(
            {**base, "deploy_started": ["worker"], "rollback": {"status": "done"}}, sha
        )
        is False
    )


def test_failure_during_d1_migration_counts_as_a_deploy(
    cfg_resolved, tmp_path, no_toml_placeholders
):
    rel, fake = mk(
        cfg_resolved, "production", tmp_path, FakeCF(fail_on="migrations apply")
    )
    with pytest.raises(release.StepError):
        rel.promote(staging_pass(), allow_destructive=True)
    assert rel.record["deploy_started"] == ["d1"] and not rel.record.get(
        "worker_version_id"
    )
    assert release.rollback_needed(rel.record, rel.sha) is True


def test_failure_before_any_production_write_is_no_deploy(
    cfg_resolved, tmp_path, no_toml_placeholders
):
    rel, fake = mk(
        cfg_resolved, "production", tmp_path, FakeCF(fail_on="time-travel info")
    )
    with pytest.raises(release.StepError):
        rel.promote(staging_pass(), allow_destructive=True)
    assert release.rollback_needed(rel.record, rel.sha) is False


def test_successful_promote_lists_each_write(
    cfg_resolved, tmp_path, no_toml_placeholders
):
    rel, _ = mk(cfg_resolved, "production", tmp_path)
    rec = rel.promote(staging_pass(), allow_destructive=True)
    assert rec["deploy_started"][:2] == ["d1", "worker"] and any(
        s.startswith("pages:") for s in rec["deploy_started"]
    )


@pytest.fixture()
def cfg_resolved():
    return resolved(release.load_config())


def test_needs_rollback_cli(tmp_path):
    sha = "c" * 40
    rec = tmp_path / "deploy_record.json"
    assert (
        release.main(["needs-rollback", "--record", str(rec), "--sha", sha]) == 1
    )  # no record: nothing ran
    rec.write_text("{not json", encoding="utf-8")
    assert (
        release.main(["needs-rollback", "--record", str(rec), "--sha", sha]) == 0
    )  # uncertain: roll back
    rec.write_text(
        json.dumps(
            {"env": "production", "executed": True, "sha": sha, "deploy_started": []}
        )
    )
    assert release.main(["needs-rollback", "--record", str(rec), "--sha", sha]) == 1
    rec.write_text(
        json.dumps(
            {
                "env": "production",
                "executed": True,
                "sha": sha,
                "deploy_started": ["worker"],
            }
        )
    )
    assert release.main(["needs-rollback", "--record", str(rec), "--sha", sha]) == 0


# ── cloud_release.sh promote: rollback decision end to end (stubbed tools) ─


STUB_PY = r"""#!/usr/bin/env bash
echo "python3 $*" >> "$STUB_LOG"
script="$(basename "${1:-}")"; sub="${2:-}"
if [ "$script" = release.py ] && [ "$sub" = needs-rollback ]; then shift; exec "$REAL_PY" "$REAL_RELEASE" "$@"; fi
if [ "$script" = release.py ] && [ "$sub" = promote ]; then
  if [ -n "${PROMOTE_WRITES:-}" ]; then printf '%s' "$PROMOTE_WRITES" > .tmp/greenjobs_release/production/deploy_record.json; fi
  exit "${PROMOTE_RC:-0}"
fi
if [ "$script" = release_ledger_r2.py ] && [ "$sub" = pull ] && [[ " $* " == *" prod_live "* ]] && [ -n "${STUB_LIVE:-}" ]; then
  mkdir -p prod_live; echo '{}' > prod_live/deploy_record.json
fi
exit 0
"""


@pytest.fixture()
def cloud(tmp_path):
    r = tmp_path / "cr"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.invalid")
    git(r, "config", "user.name", "t")
    git(r, "config", "commit.gpgsign", "false")
    sha = commit(
        r, {"README": "x\n", ".gitignore": ".tmp/\nstaging_ledger/\nprod_live/\n"}, "c"
    )
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, body in (("python3", STUB_PY), ("npm", "#!/usr/bin/env bash\nexit 0\n")):
        (stubs / name).write_text(body, encoding="utf-8")
        (stubs / name).chmod((stubs / name).stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "calls.log"
    led = r / ".tmp/greenjobs_release/production"
    led.mkdir(parents=True)

    def run(**env):
        e = {
            "PATH": f"{stubs}:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "HOME": str(tmp_path),
            "CLAUDE_CODE_REMOTE": "true",
            # dummy placeholders: the script only checks these are non-empty; stubs never use them
            "CLOUDFLARE_API_TOKEN": "dummy",
            "CLOUDFLARE_ACCOUNT_ID": "dummy",
            "GREENJOBS_CF_TOKEN": "dummy",
            "GH_TOKEN": "dummy",
            "STUB_LOG": str(log),
            "REAL_PY": sys.executable,
            "REAL_RELEASE": str(DEPLOY / "release.py"),
            **env,
        }
        p = subprocess.run(
            ["bash", str(DEPLOY / "cloud_release.sh"), "promote"],
            cwd=r,
            env=e,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        return p, (log.read_text(encoding="utf-8") if log.exists() else "")

    return {"run": run, "sha": sha, "led": led}


def prod_record(sha, started):
    return json.dumps(
        {
            "env": "production",
            "executed": True,
            "sha": sha,
            "deploy_started": started,
            "worker_version_id": "v-new" if "worker" in started else None,
            "pages_deployments": {},
        }
    )


def test_cloud_refused_gate_with_stale_record_does_not_roll_back(cloud):
    # the 10 Dec incident: a record from an earlier run of this sha is on disk, then the gate refuses (rc 3)
    (cloud["led"] / "deploy_record.json").write_text(
        prod_record(cloud["sha"], ["worker"]), encoding="utf-8"
    )
    p, log = cloud["run"](PROMOTE_RC="3")
    assert p.returncode == 3, p.stdout + p.stderr
    assert "release.py rollback" not in log and "no rollback" in p.stdout
    assert (cloud["led"] / "stale_deploy_record.json").is_file()


@pytest.mark.parametrize("started", [["worker"], ["d1"]])
def test_cloud_failure_after_a_production_write_rolls_back(cloud, started):
    p, log = cloud["run"](
        PROMOTE_RC="1", PROMOTE_WRITES=prod_record(cloud["sha"], started)
    )
    assert p.returncode == 1, p.stdout + p.stderr
    assert "release.py rollback --execute --env production" in log


def test_cloud_hotfix_passes_manifest_live_record_and_smoke(cloud):
    p, log = cloud["run"](GJ_HOTFIX_MANIFEST="m.json", STUB_LIVE="1")
    assert p.returncode == 0, p.stdout + p.stderr
    line = next(ln for ln in log.splitlines() if "release.py promote" in ln)
    assert (
        "--hotfix m.json --live-record prod_live/deploy_record.json --smoke-result staging_ledger/smoke.json"
        in line
    )


def test_cloud_hotfix_without_live_record_refuses_before_promote(cloud):
    p, log = cloud["run"](GJ_HOTFIX_MANIFEST="m.json")
    assert p.returncode == 3 and "release.py promote" not in log
