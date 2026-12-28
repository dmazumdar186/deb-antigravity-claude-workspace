"""Offline tests for the 7 Dec pipeline hardening (CI-only deploys, hard gates, durable ledger, deploy lock).

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_pipeline_hardening.py -q
Covers: stage/promote --execute refused outside GitHub Actions on main / release/* (failure a), the R2 deploy lock and
the per-env concurrency groups (b), a SKIP in mode full failing the smoke, record-smoke and verify-promotable (c), the
env-shaped R2 ledger push/pull (d), the config preflight's Access token suffix + secret-name checks (e). No network.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tomllib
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
GJ_TOKEN_ID = "77fce93529c875b10d5f39cbc79dcaa9.access"  # [env.staging-gj] ACCESS_SERVICE_TOKEN_IDS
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
    assert "…cef5702" in text and "…79dcaa9" in text and "ACCESS_SERVICE_TOKEN_IDS" in text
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


def _record(tmp_path, gate=None, write=True):
    p = _ledger(tmp_path, "pass", [{"name": "x", "status": "pass"}], mode="read_only")
    g = tmp_path / "post_deploy_gate.json"
    if write:
        g.write_text(json.dumps(gate) if isinstance(gate, dict) else str(gate), encoding="utf-8")
    rc = release.main(["record-smoke", "--ledger-dir", str(tmp_path), "--smoke", str(p), "--post-deploy-gate", str(g)])
    return rc, json.loads((tmp_path / "deploy_record.json").read_text())


def test_record_smoke_reads_post_deploy_gate(tmp_path):
    """PR 63 review: a passing smoke.json is never recorded as pass when the production_only post-deploy check failed
    (that failure rolls the release back): fail + rollback_pending for that sha. Missing / unreadable / other-sha fail closed."""
    rc, rec = _record(tmp_path, {"gate": "post_deploy_production_only", "verdict": "PASS", "sha": SHA})
    assert rc == 0 and rec["smoke"]["status"] == "pass" and rec["smoke"]["post_deploy_gate"] == "pass"
    assert "rolled_back" not in rec
    for bad, write in (({"verdict": "FAIL", "sha": SHA, "problems": ["[failed] J1-SIGNIN-006: EXPECTED-FAIL"]}, True),
                       ({"verdict": "PASS", "sha": "b" * 40}, True),
                       ({"sha": SHA}, True),
                       ("not json", True),
                       (None, False)):
        rc, rec = _record(tmp_path, bad, write)
        assert rc == 1, bad
        assert rec["smoke"]["status"] == "fail" and rec["smoke"]["post_deploy_gate"] == "fail", bad
        # D3 (15 Dec): the rollback step has not run yet, so the record never claims a restore; rollback() sets it
        assert rec["rolled_back"] is None and rec["rollback_pending"] is True, bad
        assert rec["sha"] == SHA and rec["smoke"]["post_deploy_problem"], bad
    rows = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [r["smoke"]["status"] for r in rows if r["event"] == "smoke"] == ["pass"] + ["fail"] * 5


def test_promote_workflow_record_step_passes_the_post_deploy_gate():
    wf = (ROOT / ".github/workflows/greenjobs_promote.yml").read_text(encoding="utf-8")
    rec = next(s for s in yaml.safe_load(wf)["jobs"]["promote"]["steps"] if s.get("id") == "record")
    assert '--post-deploy-gate "$LEDGER/post_deploy_gate.json"' in rec["run"]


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
    assert cdc["group"] == "greenjobs-deploy-staging-gj"
    prc = pr["jobs"]["promote"]["concurrency"]  # job-level, after verify (PR 62 review, finding 5)
    assert prc["group"] == "greenjobs-deploy-production"
    assert cdc["cancel-in-progress"] is False and prc["cancel-in-progress"] is False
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


# ── PR 62 review: workflow secret mapping hardening (findings 1-5) ──────────

import re  # noqa: E402
import subprocess  # noqa: E402

GJ_DIR = "execution/gtm_client_workflows/greenjobs_redesign/deploy"
PROD_SECRET_RE = re.compile(r"secrets\.(GREENJOBS_PROD_\w+)")


def _wfd(name: str) -> dict:
    d = yaml.safe_load((WF / name).read_text(encoding="utf-8"))
    d["on"] = d.get("on", d.get(True))
    return d


def _secret_refs(obj) -> list[str]:
    return re.findall(r"secrets\.(\w+)", json.dumps(obj))


def test_pr62_f1_access_pair_is_one_source_and_fails_closed():
    dep = _wfd("greenjobs_cd_staging.yml")["jobs"]["deploy-staging"]
    env = dep["env"]
    assert env["GREENJOBS_SMOKE_ACCESS_CLIENT_ID"] == "${{ secrets.GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID }}"
    assert env["GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"] == "${{ secrets.GREENJOBS_STAGING_GJ_ACCESS_CLIENT_SECRET }}"
    # never a fallback to (or a mix with) the GREENJOBS_SMOKE_ACCESS_* pair, anywhere in the workflow
    raw = (WF / "greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    assert "secrets.GREENJOBS_SMOKE_ACCESS_" not in raw
    for k in ("GREENJOBS_SMOKE_ACCESS_CLIENT_ID", "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET"):
        assert "||" not in env[k] and "&&" not in env[k]
    steps = dep["steps"]
    i_pair = next(i for i, s in enumerate(steps) if "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" in s.get("run", ""))
    i_pre = next(i for i, s in enumerate(steps) if 'release.py" preflight' in s.get("run", ""))
    i_dep = next(i for i, s in enumerate(steps) if 'release.py" stage' in s.get("run", ""))
    assert i_pair < i_pre < i_dep
    run = steps[i_pair]["run"]
    cid_v, sec_v = "SENTINELCLIENTID.access", "SENTINELSECRETVALUE"
    for cid, sec, want in ((cid_v, "", 1), ("", sec_v, 1), ("", "", 1), (cid_v, sec_v, 0)):
        r = subprocess.run(
            ["bash", "-c", run],
            env={"PATH": "/usr/bin:/bin", "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": cid, "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": sec},
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        assert r.returncode == want
        if want:
            assert "Configuration failure" in r.stdout and "GREENJOBS_STAGING_GJ_ACCESS_CLIENT_SECRET" in r.stdout
        assert "SENTINEL" not in r.stdout + r.stderr, "no credential value is ever printed"


@pytest.mark.parametrize("name,job,env_name", [
    ("greenjobs_cd_staging.yml", "deploy-staging", "staging-gj"),
    ("greenjobs_promote.yml", "promote", "production"),
])
def test_pr62_f2_secrets_scoped_to_one_environment_job(name, job, env_name):
    d = _wfd(name)
    assert "env" not in d, "no workflow-level env"
    assert not _secret_refs({k: v for k, v in d.items() if k != "jobs"})
    for jn, j in d["jobs"].items():
        if _secret_refs(j):
            assert jn == job and j.get("environment") == env_name, f"{name}:{jn} reads secrets outside {env_name}"
    assert d["jobs"][job]["environment"] == env_name
    if env_name != "production":
        assert not PROD_SECRET_RE.findall(json.dumps(d)), "staging never reads a production secret"
    raw = (WF / name).read_text(encoding="utf-8")
    assert "secrets.GREENJOBS_CF_TOKEN" in raw  # token mapping kept ...
    assert "KNOWN LIMITATION" in raw and "6b0991735e0b119bf486ac8a99291402" in raw  # ... with the shared-account note


def _target_step(name: str, job: str) -> dict:
    steps = _wfd(name)["jobs"][job]["steps"]
    return next(s for s in steps if s.get("name", "").startswith("Fail closed - target"))


@pytest.mark.parametrize("name,job,deploy_marker", [
    ("greenjobs_cd_staging.yml", "deploy-staging", 'release.py" stage'),
    ("greenjobs_promote.yml", "promote", 'release.py" promote'),
])
def test_pr62_f3_target_assertion_runs_before_lock_and_deploy(name, job, deploy_marker):
    steps = _wfd(name)["jobs"][job]["steps"]
    runs = [s.get("run", "") for s in steps]
    i_pre = next(i for i, r in enumerate(runs) if 'release.py" preflight' in r)
    i_tgt = next(i for i, s in enumerate(steps) if s.get("name", "").startswith("Fail closed - target"))
    i_lock = next(i for i, r in enumerate(runs) if '" lock --env' in r)
    i_dep = next(i for i, r in enumerate(runs) if deploy_marker in r)
    assert i_pre < i_tgt < i_lock < i_dep
    assert "${{" not in runs[i_tgt]


def _run_target(name, job, **env):
    st = _target_step(name, job)
    full = {"PATH": "/usr/bin:/bin", "GJ": str(ROOT / GJ_DIR), "EXPECT_ENV": st["env"]["EXPECT_ENV"], **env}
    return subprocess.run(["bash", "-c", st["run"]], env=full, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=ROOT)


def test_pr62_f3_target_assertion_accepts_the_real_targets():
    r = _run_target("greenjobs_cd_staging.yml", "deploy-staging", GREENJOBS_RELEASE_TARGET="staging-gj",
                    GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID=ACCT)
    assert r.returncode == 0, r.stdout + r.stderr
    r = _run_target("greenjobs_promote.yml", "promote", GREENJOBS_RELEASE_TARGET="production",
                    GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID=ACCT)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("name,job,env", [
    # wrong target selected for the staging job
    ("greenjobs_cd_staging.yml", "deploy-staging", {"GREENJOBS_RELEASE_TARGET": "production", "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID": ACCT}),
    ("greenjobs_cd_staging.yml", "deploy-staging", {"GREENJOBS_RELEASE_TARGET": "staging", "CLOUDFLARE_ACCOUNT_ID": ACCT}),
    # staging-gj account id is not the pinned account
    ("greenjobs_cd_staging.yml", "deploy-staging", {"GREENJOBS_RELEASE_TARGET": "staging-gj", "GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID": "f" * 32}),
    ("greenjobs_cd_staging.yml", "deploy-staging", {"GREENJOBS_RELEASE_TARGET": "staging-gj"}),
    # production job pointed at staging, or with an empty / malformed account id
    ("greenjobs_promote.yml", "promote", {"GREENJOBS_RELEASE_TARGET": "staging-gj", "GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID": ACCT}),
    ("greenjobs_promote.yml", "promote", {"GREENJOBS_RELEASE_TARGET": "production", "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID": ""}),
    ("greenjobs_promote.yml", "promote", {"GREENJOBS_RELEASE_TARGET": "production", "GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID": "not-an-id"}),
])
def test_pr62_f3_target_assertion_fails_closed(name, job, env):
    r = _run_target(name, job, **env)
    assert r.returncode == 1 and "Configuration failure" in r.stdout
    for v in env.values():
        if len(v) == 32:
            assert v not in r.stdout, "an account id value is never printed"


def test_pr62_f3_target_assertion_refuses_a_staging_name_equal_to_production(tmp_path):
    cfg = json.loads((ROOT / GJ_DIR / "environments.json").read_text(encoding="utf-8"))
    cfg["envs"]["staging-gj"]["d1"] = cfg["envs"]["production"]["d1"]
    (tmp_path / "environments.json").write_text(json.dumps(cfg), encoding="utf-8")
    st = _target_step("greenjobs_cd_staging.yml", "deploy-staging")
    r = subprocess.run(["bash", "-c", st["run"]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={"PATH": "/usr/bin:/bin", "GJ": str(tmp_path), "EXPECT_ENV": "staging-gj",
                            "GREENJOBS_RELEASE_TARGET": "staging-gj", "GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID": ACCT})
    assert r.returncode == 1 and "shares resource names with production" in r.stdout


def test_pr62_f4_main_push_never_stages_main():
    d = _wfd("greenjobs_cd_staging.yml")
    assert d["on"]["workflow_run"]["branches"] == ["release/**"]
    assert "push" not in d["on"]
    disp = d["on"]["workflow_dispatch"]["inputs"]
    assert disp["sha"]["required"] is True
    cond = " ".join(d["jobs"]["authorize"]["if"].split())
    assert "head_branch == 'main'" not in cond
    assert "github.event_name == 'workflow_run'" in cond
    assert "startsWith(github.event.workflow_run.head_branch, 'release/')" in cond
    assert "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'" in cond
    for job in ("authorize", "deploy-staging"):
        j = d["jobs"][job]
        assert j["env"]["SHA"] == "${{ github.event.workflow_run.head_sha || inputs.sha }}"
        gate = next(s["run"] for s in j["steps"] if "release_branch_gate.py" in s.get("run", ""))
        # the release sha must be pinned in release_branches.json (gate run from main's checkout)
        assert "_gate/" in gate and '--sha "$SHA"' in gate and '--branch "$BR"' in gate
        assert 'if [ -z "$HEAD_BRANCH" ]' in gate and '"$HEAD_BRANCH" = "main"' not in gate
        co = next(s for s in j["steps"] if s.get("uses", "").startswith("actions/checkout") and "path" not in s.get("with", {}))
        assert co["with"]["ref"] == "${{ github.event.workflow_run.head_sha || inputs.sha }}"
    assert d["jobs"]["deploy-staging"]["needs"] == ["authorize", "trusted-ci"]
    assert "needs.authorize.result == 'success'" in d["jobs"]["deploy-staging"]["if"]


def test_pr62_f5_one_non_cancelling_group_per_environment_on_the_deploy_job():
    cd, pr = _wfd("greenjobs_cd_staging.yml"), _wfd("greenjobs_promote.yml")
    assert "concurrency" not in cd and "concurrency" not in pr
    groups = {}
    for d, job in ((cd, "deploy-staging"), (pr, "promote")):
        c = d["jobs"][job]["concurrency"]
        assert c["cancel-in-progress"] is False
        assert "${{" not in c["group"], "a fixed group per environment, never a variable one"
        groups[d["jobs"][job]["environment"]] = c["group"]
        for other, oj in d["jobs"].items():
            if other != job:
                assert "concurrency" not in oj
    assert groups == {"staging-gj": "greenjobs-deploy-staging-gj", "production": "greenjobs-deploy-production"}


def test_staging_evidence_runs_in_the_scoped_staging_gj_job_with_the_staging_gj_pair():
    # The matrix runners and the evidence build need the Access pair; they must run in the one job that holds it,
    # under environment staging-gj, after the pair check, with no step-level override of the pair.
    jobs = _wfd("greenjobs_cd_staging.yml")["jobs"]
    holders = [n for n, j in jobs.items() if any("matrix_run.py" in s.get("run", "") for s in j.get("steps", []))]
    assert holders == ["deploy-staging"]
    dep = jobs["deploy-staging"]
    assert dep["environment"] == "staging-gj"
    steps = dep["steps"]
    i_pair = next(i for i, s in enumerate(steps) if "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" in s.get("run", ""))
    i_ev = next(i for i, s in enumerate(steps) if s.get("id") == "evidence")
    run = steps[i_ev]["run"]
    assert i_pair < i_ev
    assert "matrix_run.py" in run and "build-evidence" in run and "check-evidence" in run
    for needs in ("live_ro", "live_signin", "ci", "live_write"):
        assert needs in run
    for s in steps:
        assert not any(k.startswith("GREENJOBS_SMOKE_ACCESS_") for k in (s.get("env") or {}))
    up = next(s for s in steps if "greenjobs-staging-evidence-" in str((s.get("with") or {}).get("name", "")))
    # dispatches carry the sha in inputs.sha; the artifact promote downloads must be named for it either way
    assert up["with"]["name"] == "greenjobs-staging-evidence-${{ github.event.workflow_run.head_sha || inputs.sha }}"


# ── the J3-PROFILE-002 seed must reach the database the staging Worker uses (28 Dec, run 52384594284) ──


def _seed_step():
    steps = _wfd("greenjobs_cd_staging.yml")["jobs"]["deploy-staging"]["steps"]
    return next(s for s in steps if s.get("env", {}).get("SEED_DB"))


def _staging_db_id():
    toml = ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml"
    dbs = tomllib.loads(toml.read_text(encoding="utf-8"))["env"]["staging-gj"]["d1_databases"]
    return next(d["database_id"] for d in dbs if d["binding"] == "DB")


def _run_seed(tmp_path, reported_id, rc=0):
    """Run the workflow's own shell with a stand-in npx that records its arguments and reports a database id."""
    fake = tmp_path / "npx"
    fake.write_text(
        f'#!/bin/bash\nprintf "%s\\n" "$*" > "{tmp_path}/args"\n'
        f'echo "Executing on remote database greenjobs-staging ({reported_id}):"\nexit {rc}\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    env = {**dict(os.environ), "PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_WORKSPACE": str(ROOT)}
    env |= {"GJ": "execution/gtm_client_workflows/greenjobs_redesign/deploy", "SEED_DB": _seed_step()["env"]["SEED_DB"]}
    env |= {"STAGE_ENV": "staging-gj", "GREENJOBS_RELEASE_TARGET": "staging-gj"}
    return subprocess.run(
        ["bash", "-eo", "pipefail", "-c", _seed_step()["run"]],
        cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
    )  # fmt: skip


def test_seed_goes_through_the_staging_worker_config(tmp_path):
    r = _run_seed(tmp_path, _staging_db_id())
    assert r.returncode == 0, r.stdout + r.stderr
    assert " --env staging-gj " in (tmp_path / "args").read_text(encoding="utf-8")


def test_seed_fails_when_another_database_of_the_same_name_answers(tmp_path):
    r = _run_seed(tmp_path, "0fdfac64-cd0f-47f0-b59e-9ada16d6ec21")
    assert r.returncode != 0 and "did not reach the D1 the staging Worker uses" in r.stdout


def test_seed_fails_when_wrangler_fails(tmp_path):
    r = _run_seed(tmp_path, _staging_db_id(), rc=3)
    assert r.returncode == 3 and "seed failed" in r.stdout


# ── 28 Dec: refusals before the deploy, retries of transient reads, causes in the log ───────────────────────────────


def _staging_steps(job="deploy-staging"):
    return _wfd("greenjobs_cd_staging.yml")["jobs"][job]["steps"]


def _staging_step(name, job="deploy-staging"):
    return next(s for s in _staging_steps(job) if s.get("name", "").startswith(name))


def _index(prefix, job="deploy-staging"):
    return next(i for i, s in enumerate(_staging_steps(job)) if s.get("name", "").startswith(prefix))


def _run_step(tmp_path, step, python_body="", **env):
    """Run a workflow step's own shell; `sleep` only records, `python` is `python_body` (call number in $N)."""
    (tmp_path / "sleep").write_text(f'#!/bin/bash\necho "$1" >> "{tmp_path}/slept"\n', encoding="utf-8")
    (tmp_path / "python").write_text(
        f'#!/bin/bash\nprintf "%s\\n" "$*" >> "{tmp_path}/calls"\nN=$(wc -l < "{tmp_path}/calls")\n{python_body}\n',
        encoding="utf-8",
    )
    for f in ("sleep", "python"):
        (tmp_path / f).chmod(0o755)
    r = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp_path, capture_output=True, encoding="utf-8",
        errors="replace", timeout=60, env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "GJ": "gj", "SHA": SHA, **env},
    )  # fmt: skip

    def lines(name):
        f = tmp_path / name
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    r.slept, r.calls = lines("slept"), lines("calls")
    return r


def _r2_step(tmp_path, which):
    (tmp_path / "led").mkdir(exist_ok=True)
    (tmp_path / "led/deploy_record.json").write_text("{}", encoding="utf-8")
    word = f"release_ledger_r2.py\" {which} "
    return next(s for s in _staging_steps() if word in s.get("run", "") and "gaia" not in s["name"].lower())


@pytest.mark.parametrize("which", ["push", "unlock"])
def test_r2_push_and_unlock_wait_out_a_throttle(tmp_path, which):
    r = _run_step(tmp_path, _r2_step(tmp_path, which), "[ $N -ge 3 ] || exit 1", LEDGER="led", STAGE_ENV="staging-gj")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(r.calls) == 3 and r.slept == ["60", "120"] and all("--execute" in c for c in r.calls)


@pytest.mark.parametrize("which", ["push", "unlock"])
def test_r2_push_and_unlock_still_fail_when_every_attempt_fails(tmp_path, which):
    r = _run_step(tmp_path, _r2_step(tmp_path, which), "exit 1", LEDGER="led", STAGE_ENV="staging-gj")
    assert r.returncode == 1 and "::error::" in r.stdout
    assert len(r.calls) == 5 and r.slept == ["60", "120", "240", "480"]  # cloud_release.sh's backoff


@pytest.mark.parametrize("which", ["push", "unlock"])
def test_r2_refusals_are_not_retried(tmp_path, which):
    r = _run_step(tmp_path, _r2_step(tmp_path, which), "exit 2", LEDGER="led", STAGE_ENV="staging-gj")
    assert r.returncode == 2 and len(r.calls) == 1 and not r.slept


def test_the_backoff_is_the_one_of_cloud_release():
    sh = (ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/cloud_release.sh").read_text(encoding="utf-8")
    assert "for w in 60 120 240 480 0; do" in sh


def test_the_job_ends_before_its_deploy_lock_expires():
    assert 75 < _wfd("greenjobs_cd_staging.yml")["jobs"]["deploy-staging"]["timeout-minutes"] < 120


def test_ci_status_read_is_retried_only_when_github_did_not_answer(tmp_path):
    step = _staging_step("Sanity (the record is promotable")
    for d in "abc":
        (tmp_path / d).mkdir()
    fail = "echo 'GATE: CI gate: GitHub API read failed (URLError)' >&2; exit 3"
    r = _run_step(tmp_path / "a", step, f"[ $N -ge 3 ] || {{ {fail}; }}", LEDGER="led")
    assert r.returncode == 0 and len(r.calls) == 3
    r = _run_step(tmp_path / "b", step, fail, LEDGER="led")
    assert r.returncode == 3 and len(r.calls) == 4 and "::error::" in r.stdout
    r = _run_step(tmp_path / "c", step, "echo 'GATE: CI is red'; exit 3", LEDGER="led")
    assert r.returncode == 3 and len(r.calls) == 1 and not r.slept


def test_ci_status_retry_matches_the_message_release_py_prints():
    src = (ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py").read_text(encoding="utf-8")
    assert "GitHub API read failed (" in src


def test_trusted_ci_download_is_tried_three_times():
    dl = [
        s
        for s in _staging_steps()
        if s.get("uses", "").startswith("actions/download-artifact") and s["with"]["path"] == ".tmp/trusted_ci"
    ]
    assert len(dl) == 3 and all(s["with"] == dl[0]["with"] and s["continue-on-error"] is True for s in dl)
    assert dl[0]["if"] == "steps.deploy.outcome == 'success'"
    assert [s["if"] for s in dl[1:]] == [f"steps.{s['id']}.outcome == 'failure'" for s in dl[:2]]
    assert _index("Download the trusted-CI evidence of this run (3rd") < next(i for i, s in enumerate(_staging_steps()) if s.get("id") == "evidence")


def test_nothing_reruns_smoke_or_a_matrix_case():
    runs = [s.get("run", "") for s in _staging_steps()]
    assert sum("release.py\" record-smoke" in r for r in runs) <= 1
    for r in runs:
        if "for w in " in r:
            assert "matrix_signin" not in r and "smoke.py" not in r and "record-smoke" not in r


# matrix causes


def _causes(tmp_path, rows, **env):
    (tmp_path / "led").mkdir()
    if rows is not None:
        body = rows if isinstance(rows, str) else json.dumps({"rows": rows})
        (tmp_path / "led/matrix_ci.json").write_text(body, encoding="utf-8")
    return _run_step(tmp_path, _staging_step("Every matrix case that did not pass"), LEDGER="led", **env)


def test_every_non_pass_row_is_printed_with_its_reason(tmp_path):
    row = {"case_id": "J3-PROFILE-002", "site": "ie", "env": "staging-gj"}
    r = _causes(
        tmp_path,
        [
            {**row, "status": "FAIL", "reason": "POST /account/link\nHTTP 429 at 100%"},
            {**row, "case_id": "J1-APPLY-001", "site": "uk", "status": "BLOCKED", "reason": ""},
            {**row, "case_id": "J2-OK-001", "status": "PASS", "reason": ""},
        ],
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [
        "::error::J3-PROFILE-002 [ie] FAIL: POST /account/link%0AHTTP 429 at 100%25",
        "::error::J1-APPLY-001 [uk] BLOCKED: no reason recorded",
        "1 of 3 matrix rows passed",
    ]


def test_matrix_causes_never_print_a_secret_or_a_real_address(tmp_path):
    secret, link = "s3cr3t-value-of-the-job", "A1b2" * 11
    reason = f"token {secret} link /x?token=abc123 cookie {link} Bearer zzz for jane@greenjobs.ie at {SHA}"
    r = _causes(tmp_path, [{"case_id": "C", "status": "FAIL", "reason": reason}], X_API_TOKEN=secret)
    for leak in (secret, link, "abc123", "zzz", "jane"):
        assert leak not in r.stdout, r.stdout
    assert SHA in r.stdout


@pytest.mark.parametrize("rows", [None, "{", "[]"])
def test_a_missing_or_broken_matrix_result_is_said(tmp_path, rows):
    r = _causes(tmp_path, rows)
    assert r.returncode == 0 and "::error::" in r.stdout


def test_matrix_causes_run_after_a_stopped_evidence_step():
    s = _staging_step("Every matrix case that did not pass")
    assert s["if"] == "always() && steps.evidence.outcome != 'skipped'"
    assert next(i for i, x in enumerate(_staging_steps()) if x.get("id") == "evidence") < _staging_steps().index(s)


# the promote command


def test_promote_command_carries_this_runs_inputs(tmp_path):
    s = _staging_step("The promote command for this passed run")
    assert s["if"].startswith("success() && ") and _staging_steps()[-1]["name"] == s["name"]
    r = _run_step(
        tmp_path, s, IN_BRANCH="release/x", IN_LANE="scoped", IN_BASELINE="b" * 40, TOOLING_SHA="c" * 40,
        GITHUB_REPOSITORY="o/r",
    )  # fmt: skip
    cmd = next(x for x in r.stdout.splitlines() if x.startswith("gh api"))
    (tmp_path / "gh").write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    (tmp_path / "gh").chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    got = subprocess.run(["bash", "-c", cmd], env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=30)
    args = got.stdout.splitlines()
    assert args[:4] == ["api", "-X", "POST", "repos/o/r/actions/workflows/425884928/dispatches"]
    inputs = dict(a[7:].split("]=", 1) for a in args if a.startswith("inputs["))
    assert inputs == {
        "sha": SHA, "release_branch": "release/x", "lane": "scoped", "baseline_sha": "b" * 40, "tooling_sha": "c" * 40,
    }  # fmt: skip
    promote = _wfd("greenjobs_promote.yml")
    assert set(inputs) <= set((promote.get("on") or promote[True])["workflow_dispatch"]["inputs"])


# where the two scripts run


def test_preflight_runs_in_the_first_job_with_the_pinned_tooling():
    s = _staging_step("Release preflight", "authorize")
    names = [x.get("id") for x in _staging_steps("authorize")]
    assert names.index("gate_tooling") < _index("Release preflight", "authorize")
    assert s["if"] == "${{ !cancelled() && steps.gate_tooling.outcome == 'success' }}"
    assert "continue-on-error" not in s and "${{" not in s["run"]
    assert "PF=_gate/" in s["run"] and '--tooling-sha "$PINNED"' in s["run"]


def test_preflight_step_refuses_with_the_scripts_exit_code_or_when_it_is_missing(tmp_path):
    s = _staging_step("Release preflight", "authorize")
    env = {"PINNED": "p", "HEAD_BRANCH": "", "BASELINE": "", "RUN_LANE": "full"}
    r = _run_step(tmp_path, s, **env)
    assert r.returncode == 1 and "has no release_preflight.py" in r.stdout
    pf = tmp_path / "_gate/execution/gtm_client_workflows/greenjobs_redesign/deploy/release_preflight.py"
    pf.parent.mkdir(parents=True)
    pf.write_text("raise SystemExit(1)", encoding="utf-8")
    assert _run_step(tmp_path, s, **env).returncode == 1
    pf.write_text("", encoding="utf-8")
    assert _run_step(tmp_path, s, **env).returncode == 0


def test_prepare_runs_between_the_seed_and_the_smoke():
    s = _staging_step("Prepare the synthetic sign-in accounts")
    seed = next(i for i, x in enumerate(_staging_steps()) if "SEED_DB" in x.get("env", {}))
    first_smoke = next(i for i, x in enumerate(_staging_steps()) if "smoke" in x.get("run", "") and i > seed + 1)
    assert _staging_steps().index(s) == seed + 1 < first_smoke
    assert s["run"].strip().endswith("--execute") and "continue-on-error" not in s
    assert "always()" not in s.get("if", "")
