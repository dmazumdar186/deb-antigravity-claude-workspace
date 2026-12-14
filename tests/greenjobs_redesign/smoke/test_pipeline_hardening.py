"""Offline tests for the 7 Dec pipeline hardening (CI-only deploys, hard gates, durable ledger, deploy lock).

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_pipeline_hardening.py -q
Covers: stage/promote --execute refused outside GitHub Actions on main / release/* (failure a), the R2 deploy lock and
the per-env concurrency groups (b), a SKIP in mode full failing the smoke, record-smoke and verify-promotable (c), the
env-shaped R2 ledger push/pull (d), the config preflight's Access token suffix + secret-name checks (e). No network.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy"))
sys.path.insert(0, str(HERE))
import release  # noqa: E402
import release_ledger_r2 as L  # noqa: E402
import smoke  # noqa: E402
import test_smoke_client as tsc  # noqa: E402
from test_smoke_client import fake_browser  # noqa: E402,F401  (autouse: the browser check runs in-process)

SHA = "a" * 40
ACCT = "6b0991735e0b119bf486ac8a99291402"
R2ENV = {"CLOUDFLARE_API_TOKEN": "t" * 40, "CLOUDFLARE_ACCOUNT_ID": ACCT}
GJ_TOKEN_ID = "bf831f2c70d78d55467fdbed3c88cef8.access"  # [env.staging-gj] ACCESS_SERVICE_TOKEN_IDS
OTHER_TOKEN_ID = "b132c1aeefca481be2dbe0947cef5702.access"  # [env.staging] (ProdCraft) token


@pytest.fixture()
def cfg():
    return release.load_config()


# ── (a) CI-only --execute ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "environ",
    [
        {},
        {"GITHUB_ACTIONS": "false", "GITHUB_REF": "refs/heads/main"},
        {"GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/claude/stale-branch"},
        {"GITHUB_ACTIONS": "true"},
    ],
)
def test_ci_gate_refuses_outside_ci_main(environ):
    assert release.ci_deploy_problem(environ)


@pytest.mark.parametrize("ref", ["refs/heads/main", "refs/heads/release/2026-12-08"])
def test_ci_gate_allows_main_and_release(ref):
    assert release.ci_deploy_problem({"GITHUB_ACTIONS": "true", "GITHUB_REF": ref}) is None


M = "a" * 40
CLOUD = {"CLAUDE_CODE_REMOTE": "true"}


def test_cloud_gate_allows_only_origin_main_tip_clean():
    assert release.ci_deploy_problem(CLOUD, M, M, M, True) is None


@pytest.mark.parametrize(
    "sha,main_sha,head,clean",
    [
        ("b" * 40, M, M, True),  # stale / other sha
        (M, M, "b" * 40, True),  # local HEAD behind origin/main
        (M, M, M, False),  # dirty tree
        (M, M, M, None),  # git status failed
        (M, None, M, True),  # ls-remote failed
        (None, M, M, True),  # no --sha
    ],
)
def test_cloud_gate_refuses_anything_but_main_tip(sha, main_sha, head, clean):
    assert release.ci_deploy_problem(CLOUD, sha, main_sha, head, clean)


def test_cloud_gate_needs_remote_flag():
    assert release.ci_deploy_problem({"CLAUDE_CODE_REMOTE": "false"}, M, M, M, True)


@pytest.mark.parametrize("cmd,env", [("stage", "staging-gj"), ("promote", "production")])
def test_execute_refused_outside_ci_before_anything_runs(cmd, env, monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setenv("GREENJOBS_RELEASE_TARGET", env)

    def boom(*a, **k):  # nothing may be constructed, let alone run
        raise AssertionError("Release built outside CI")

    monkeypatch.setattr(release, "Release", boom)
    rc = release.main([cmd, "--env", env, "--sha", SHA, "--ledger-dir", str(tmp_path), "--execute"])
    err = capsys.readouterr().err
    assert rc == 3 and "only in GitHub Actions" in err and "dry run" in err


def test_dry_run_still_works_locally(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    called = []
    monkeypatch.setattr(release.Release, "stage", lambda self: called.append(self.execute))
    assert release.main(["stage", "--env", "staging-gj", "--sha", SHA, "--ledger-dir", str(tmp_path)]) == 0
    assert called == [False]


def test_execute_in_ci_runs_the_preflight_first(monkeypatch, tmp_path, capsys):
    for k in list(release.os.environ):
        if k.startswith(("GREENJOBS_", "CLOUDFLARE_")):
            monkeypatch.delenv(k)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setattr(release, "Release", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    rc = release.main(["stage", "--env", "staging-gj", "--sha", SHA, "--ledger-dir", str(tmp_path), "--execute"])
    assert rc == 3 and "config preflight" in capsys.readouterr().err


# ── (e) config preflight ────────────────────────────────────────────────────


def _gj_env(client_id=GJ_TOKEN_ID):
    return {
        "GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN": "secret-token-value",
        "GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID": ACCT,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": client_id,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": "secret-access-value",
        "GREENJOBS_SMOKE_BUILD_TOKEN": "secret-build-value",
    }


def test_preflight_ok_when_token_matches(cfg):
    assert release.config_preflight(cfg, "staging-gj", _gj_env()) == []
    # the id without the .access suffix (as Cloudflare shows it) matches too
    assert release.config_preflight(cfg, "staging-gj", _gj_env(GJ_TOKEN_ID.removesuffix(".access"))) == []


def test_preflight_token_suffix_mismatch(cfg):
    probs = release.config_preflight(cfg, "staging-gj", _gj_env(OTHER_TOKEN_ID))
    text = "; ".join(probs)
    assert "…cef5702" in text and "…c88cef8" in text and "ACCESS_SERVICE_TOKEN_IDS" in text
    assert OTHER_TOKEN_ID.split(".")[0] not in text and GJ_TOKEN_ID.split(".")[0] not in text  # suffixes only


def test_preflight_names_missing_secrets_never_values(cfg):
    env = _gj_env()
    del env["GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"], env["GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN"]
    text = "; ".join(release.config_preflight(cfg, "staging-gj", env))
    assert "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" in text and "GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN" in text
    assert "secret-" not in text


def test_preflight_staging_prodcraft_token_matches_its_own_env(cfg):
    env = {
        "CLOUDFLARE_API_TOKEN": "x",
        "CLOUDFLARE_ACCOUNT_ID": "y",
        "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": OTHER_TOKEN_ID,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": "s",
        "GREENJOBS_SMOKE_BUILD_TOKEN": "b",
    }
    assert release.config_preflight(cfg, "staging", env) == []
    assert release.config_preflight(cfg, "staging", {**env, "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": GJ_TOKEN_ID})


def test_preflight_cli_exit_3_on_mismatch(monkeypatch, capsys):
    for k, v in _gj_env(OTHER_TOKEN_ID).items():
        monkeypatch.setenv(k, v)
    assert release.main(["preflight", "--env", "staging-gj"]) == 3
    out = capsys.readouterr()
    assert "FAIL" in out.out and "secret-" not in out.out + out.err


# ── (c) SKIP fails mode full, end to end ────────────────────────────────────


def test_skip_in_full_mode_fails_the_smoke(cfg, monkeypatch):
    monkeypatch.setattr(smoke.Smoke, "check_export", lambda self: self.rec("export_auth", None, "skipped"))
    res, by, _mock, _ = tsc.run(cfg)
    assert by["export_auth"]["status"] == "skip"
    assert res["status"] == "fail" and res["skipped"] == ["export_auth"]


def test_skip_in_read_only_mode_is_not_a_failure(cfg):
    cfg["envs"]["production"].pop("smoke_origins", None)
    res, by, _m, _ = tsc.run(cfg, env="production", mode="read_only", secrets={})
    assert by["export_auth"]["status"] == "skip" and res["status"] == "pass"


def _ledger(tmp_path, smoke_status, checks, mode="full"):
    (tmp_path / "deploy_record.json").write_text(
        json.dumps({"env": "staging-gj", "sha": SHA, "executed": True, "status": "deployed"}), encoding="utf-8"
    )
    p = tmp_path / "smoke.json"
    p.write_text(json.dumps({"env": "staging-gj", "sha": SHA, "mode": mode, "status": smoke_status, "checks": checks}))
    return p


def test_record_smoke_exits_nonzero_on_fail_and_on_full_mode_skip(tmp_path):
    p = _ledger(tmp_path, "fail", [{"name": "x", "status": "fail"}])
    assert release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p)]) == 1
    # an older smoke.json that called a SKIP a pass is still recorded as a fail
    p = _ledger(tmp_path, "pass", [{"name": "x", "status": "pass"}, {"name": "y", "status": "skip"}])
    assert release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p)]) == 1
    rec = json.loads((tmp_path / "deploy_record.json").read_text())
    assert rec["smoke"]["status"] == "fail" and rec["smoke"]["skipped"] == ["y"]
    p = _ledger(tmp_path, "pass", [])  # no checks ran
    assert release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p)]) == 1
    p = _ledger(tmp_path, "pass", [{"name": "x", "status": "pass"}])
    assert release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p)]) == 0


def test_verify_promotable_refuses_any_skip_or_fail(cfg):
    rec = {"env": "staging-gj", "sha": SHA, "executed": True,
           "smoke": {"status": "pass", "mode": "full", "failed": [], "skipped": ["write_flow"]}}
    with pytest.raises(release.GateError, match="0 FAIL and 0 SKIP"):
        release.verify_promotable(rec, SHA, cfg, ci_conclusion=lambda s: "success")
    rec["smoke"]["skipped"] = []
    release.verify_promotable(rec, SHA, cfg, ci_conclusion=lambda s: "success")


def test_stage_sh_exits_with_the_record_smoke_status():
    s = (ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh").read_text()
    assert 'exit "$src"' in s and '[ "$rc" -ne 0 ] && exit "$rc"' in s


# ── (b) deploy lock ─────────────────────────────────────────────────────────


class FakeR2:
    def __init__(self):
        self.store: dict[str, bytes] = {}
        self.calls: list[list[str]] = []

    def __call__(self, argv, env):
        self.calls.append(argv)
        i = argv.index("object")
        op, key = argv[i + 1], argv[i + 2]
        if op == "delete":
            return 0 if self.store.pop(key, None) is not None else 1
        f = Path(argv[argv.index("--file") + 1])
        if op == "put":
            self.store[key] = f.read_bytes()
        elif key in self.store:
            f.write_bytes(self.store[key])
        else:
            return L.NOT_FOUND
        return 0


class BrokenGetR2(FakeR2):
    """R2 reachable for put/delete but every GET fails for a reason other than "not found" (auth, network)."""

    def __call__(self, argv, env):
        if argv[argv.index("object") + 1] == "get":
            self.calls.append(argv)
            return 1
        return super().__call__(argv, env)


NOW = dt.datetime(2026, 12, 7, 12, 0, tzinfo=dt.timezone.utc)
LOCK = "greenjobs-backups/release/staging-gj/deploy.lock"


def _lock(r2, holder, at):
    r2.store[LOCK] = json.dumps({"holder": holder, "sha": "b" * 40, "at": at}).encode()


def test_lock_refused_while_another_run_holds_it(capsys):
    r2 = FakeR2()
    _lock(r2, "session-x", "2026-12-07T11:30:00Z")
    rc = L.main(["lock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=r2, environ=R2ENV, now=NOW)
    assert rc == 3 and "session-x" in capsys.readouterr().err
    assert json.loads(r2.store[LOCK])["holder"] == "session-x"  # untouched


def test_lock_taken_when_free_stale_or_ours_and_unlock_only_ours():
    r2 = FakeR2()
    args = ["lock", "--env", "staging-gj", "--holder", "run-1", "--sha", SHA, "--execute"]
    assert L.main(args, runner=r2, environ=R2ENV, now=NOW) == 0
    assert json.loads(r2.store[LOCK])["holder"] == "run-1"
    assert L.main(args, runner=r2, environ=R2ENV, now=NOW) == 0  # re-run converges
    _lock(r2, "dead-run", "2026-12-07T08:00:00Z")  # 4 h old > ttl 120 min
    assert L.main(args, runner=r2, environ=R2ENV, now=NOW) == 0
    _lock(r2, "other", "2026-12-07T11:59:00Z")
    assert L.main(["unlock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=r2, environ=R2ENV) == 0
    assert LOCK in r2.store  # another run's lock is never released
    _lock(r2, "run-1", "2026-12-07T11:59:00Z")
    assert L.main(["unlock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=r2, environ=R2ENV) == 0
    assert LOCK not in r2.store


def test_lock_refuses_when_the_lock_state_cannot_be_read(capsys):
    r2 = BrokenGetR2()
    rc = L.main(["lock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=r2, environ=R2ENV, now=NOW)
    assert rc == 3 and "fail closed" in capsys.readouterr().err
    assert LOCK not in r2.store  # nothing written


def test_unlock_exits_nonzero_when_the_lock_state_cannot_be_read(capsys):
    r2 = BrokenGetR2()
    _lock(r2, "run-1", "2026-12-07T11:59:00Z")
    rc = L.main(["unlock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=r2, environ=R2ENV)
    assert rc == 1 and "not released" in capsys.readouterr().err
    assert LOCK in r2.store  # never deleted blind


def test_unlock_with_no_lock_object_is_ok(capsys):
    rc = L.main(["unlock", "--env", "staging-gj", "--holder", "run-1", "--execute"], runner=FakeR2(), environ=R2ENV)
    assert rc == 0 and "none held" in capsys.readouterr().out


def test_run_cmd_maps_wrangler_not_found_and_keeps_other_failures(monkeypatch):
    import subprocess

    def fake(stderr):
        return lambda *a, **k: subprocess.CompletedProcess(a[0], 1, stdout="", stderr=stderr)

    get = L.obj("get", LOCK, Path("x"))
    monkeypatch.setattr(subprocess, "run", fake("✘ [ERROR] The specified key does not exist."))
    assert L.run_cmd(get, {}) == L.NOT_FOUND
    monkeypatch.setattr(subprocess, "run", fake("✘ [ERROR] Authentication error [code: 10000]"))
    assert L.run_cmd(get, {}) == 1
    monkeypatch.setattr(subprocess, "run", fake("npx: command not found"))
    assert L.run_cmd(get, {}) == 1
    monkeypatch.setattr(subprocess, "run", fake("The specified key does not exist."))
    assert L.run_cmd(L.obj("delete", LOCK, Path("x")), {}) == 1  # only a GET maps to NOT_FOUND


def test_lock_needs_env_and_holder():
    assert L.main(["lock", "--env", "staging-gj", "--execute"], runner=FakeR2(), environ=R2ENV) == 2


WF = ROOT / ".github/workflows"


@pytest.mark.parametrize("name", ["greenjobs_ci.yml", "greenjobs_cd_staging.yml", "greenjobs_promote.yml"])
def test_workflows_parse(name):
    assert isinstance(yaml.safe_load((WF / name).read_text(encoding="utf-8")), dict)


def test_deploy_workflows_lock_per_env_and_never_cancel_a_running_deploy():
    cd = yaml.safe_load((WF / "greenjobs_cd_staging.yml").read_text(encoding="utf-8"))
    pr = yaml.safe_load((WF / "greenjobs_promote.yml").read_text(encoding="utf-8"))
    # cd-staging holds the group on the deploy job, after the secret-less authorize job (release/* audit 14 Dec)
    cdc = cd["jobs"]["deploy-staging"]["concurrency"]
    assert cdc["group"].startswith("greenjobs-deploy-${{ vars.GREENJOBS_STAGING_ENV")
    assert pr["concurrency"]["group"] == "greenjobs-deploy-production"
    assert cdc["cancel-in-progress"] is False and pr["concurrency"]["cancel-in-progress"] is False
    assert pr["jobs"]["promote"]["environment"] == "production"
    assert "refs/heads/main" in pr["jobs"]["verify"]["if"]
    # the R2 ledger token lives only in the staging*/production environments: never use it in the env-less verify job
    assert "GREENJOBS_LEDGER_R2_API_TOKEN" not in json.dumps(pr["jobs"]["verify"])
    psteps = pr["jobs"]["promote"]["steps"]
    runs = [s.get("run", "") for s in psteps]
    i_pull = next(i for i, r in enumerate(runs) if "release_ledger_r2.py\" pull" in r)
    i_fb = next(i for i, r in enumerate(runs) if "gh run download" in r)
    i_ver = next(i for i, r in enumerate(runs) if "verify-promotable" in r)
    i_pre = next(i for i, r in enumerate(runs) if "release.py\" preflight" in r)
    i_dep = next(i for i, r in enumerate(runs) if "release.py\" promote" in r)
    assert i_pull < i_fb < i_ver < i_pre < i_dep
    assert psteps[i_pull].get("continue-on-error") is True
    assert "::error::" in runs[i_fb] and "exit 1" in runs[i_fb]
    assert "staging_ledger/deploy_record.json" in runs[i_dep]
    steps = " ".join(s.get("run", "") for s in cd["jobs"]["deploy-staging"]["steps"])
    for want in ("preflight", "lock --env", "--mode full", "record-smoke", "verify-promotable", "push --env", "unlock"):
        assert want in steps


# ── (d) durable ledger, env shape ───────────────────────────────────────────


def test_env_ledger_push_then_pull_by_sha(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    _ledger(src, "pass", [{"name": "x", "status": "pass"}])
    r2 = FakeR2()
    base = ["--env", "staging-gj", "--sha", SHA, "--execute"]
    assert L.main(["push", *base, "--local-dir", str(src)], runner=r2, environ=R2ENV) == 0
    assert set(r2.store) == {
        f"greenjobs-backups/release/staging-gj/{SHA}/deploy_record.json",
        f"greenjobs-backups/release/staging-gj/{SHA}/smoke.json",
        "greenjobs-backups/release/staging-gj/deploy_record.json",
        "greenjobs-backups/release/staging-gj/smoke.json",
    }
    assert L.main(["pull", *base, "--local-dir", str(dst)], runner=r2, environ=R2ENV) == 0
    assert (dst / "deploy_record.json").read_bytes() == (src / "deploy_record.json").read_bytes()
    # a pull for another sha finds nothing and fails loud
    assert L.main(["pull", "--env", "staging-gj", "--sha", "c" * 40, "--execute", "--local-dir", str(tmp_path / "z")],
                  runner=r2, environ=R2ENV) == 1


def test_env_ledger_push_refuses_a_record_of_another_env_or_sha(tmp_path):
    _ledger(tmp_path, "pass", [{"name": "x", "status": "pass"}])
    r2 = FakeR2()
    assert L.main(["push", "--env", "production", "--sha", SHA, "--local-dir", str(tmp_path), "--execute"],
                  runner=r2, environ=R2ENV) == 2
    assert L.main(["push", "--env", "staging-gj", "--sha", "c" * 40, "--local-dir", str(tmp_path), "--execute"],
                  runner=r2, environ=R2ENV) == 2
    assert r2.store == {}


def test_cloud_session_cannot_spoof_github_actions_route():
    """Audit 8 Dec: GITHUB_ACTIONS=true exported in a cloud shell must not bypass the origin/main checks."""
    r = release
    env = {"CLAUDE_CODE_REMOTE": "true", "GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"}
    assert r.ci_deploy_problem(env, sha="a" * 40, main_sha="b" * 40, head_sha="a" * 40, clean=True)
    assert r.ci_deploy_problem(env, sha="a" * 40, main_sha="a" * 40, head_sha="a" * 40, clean=True) is None
