"""Release hardening (operator brief 2026-12-11, R1-R10): lock takeover, fencing, exact LKG identity, live-vs-stored
refusal, typed NotFound vs transient reads, explicit bootstrap, production gate, workflow audit, fault injection,
incomplete-intent refusal on dry run.

Offline only. Every Cloudflare / R2 / smoke call goes to the FakeCF stub from the smoke harness, or to an in-process
runner. No real production command is run: the CLI tests patch Release.promote and friends and assert they are
never reached when the gate refuses.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SMOKE = Path(__file__).resolve().parents[1] / "smoke"
DEPLOY = (
    Path(__file__).resolve().parents[3]
    / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
)
WORKFLOWS = Path(__file__).resolve().parents[3] / ".github/workflows"
sys.path.insert(0, str(SMOKE))
sys.path.insert(0, str(DEPLOY))

import release  # noqa: E402
import release_ledger_r2 as ledger_cli  # noqa: E402
from test_release import (  # noqa: E402,F401  (fixtures and helpers shared with the smoke harness)
    SHA,
    V_NEW,
    V_OLD,
    FakeCF,
    cfg,
    mk,
    no_toml_placeholders,
    resolved,
    staging_pass,
)

OLD_SHA = "a" * 40
V_OLDER = "77777777-6666-4555-8444-333333333333"
LIVE_PAGES = {"ie": "dep-greenjobs-ie-latest", "uk": "dep-greenjobs-uk-latest"}


class Crash(RuntimeError):
    """An unexpected failure, not a StepError or GateError."""


def ledger(tmp_path: Path) -> Path:
    return tmp_path / "ledger"


def read(tmp_path: Path, name: str) -> dict | None:
    p = ledger(tmp_path) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def seed_lkg(tmp_path: Path, worker: str = V_OLD) -> None:
    d = ledger(tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    (d / "lkg.json").write_text(
        json.dumps(
            {
                "env": "production",
                "sha": OLD_SHA,
                "worker_version_id": worker,
                "pages_deployments": dict(LIVE_PAGES),
                "extra_worker_versions": {},
                "run_id": "run-lkg",
            }
        ),
        encoding="utf-8",
    )


def expire_lock(tmp_path: Path) -> None:
    p = ledger(tmp_path) / release.LOCK_FILE
    body = json.loads(p.read_text(encoding="utf-8"))
    body["lease_until"] = 0
    p.write_text(json.dumps(body), encoding="utf-8")


def is_worker_deploy(line: str) -> bool:
    return "wrangler" in line and " deploy " in f" {line} " and "pages" not in line


def is_mutating_call(fake: FakeCF) -> list[str]:
    bad = [
        " ".join(c)
        for c in fake.calls
        if is_worker_deploy(" ".join(c)) or "d1 execute" in " ".join(c)
    ]
    bad += [
        f"{m} {p}" for m, p in fake.api_calls if m in ("POST", "PUT", "PATCH", "DELETE")
    ]
    return bad


# ── R1: expired-lease takeover is a single atomic step ─────────────────────────────────────────────


def test_r1_takeover_loses_race_against_a_fresh_live_lease(
    cfg, tmp_path, no_toml_placeholders, monkeypatch
):
    """Taker B reads an expired lock, but taker A takes over first. B must be refused and A must keep the lock.

    The current code overwrites the lock after its read (write_json_atomic), so B clobbers A's live lease.
    """
    rel_a, _ = mk(resolved(cfg), "production", tmp_path)
    rel_b, _ = mk(resolved(cfg), "production", tmp_path)
    token_a = rel_a.acquire_lock()  # A holds a live lease
    expire_lock(tmp_path)  # the lease B will observe is expired

    real_read = release.read_json_file
    calls = {"n": 0}

    def stale_then_race(path):
        calls["n"] += 1
        if calls["n"] == 1:
            # B's view: an expired lock. Meanwhile A re-acquires a live lease on disk.
            expired = real_read(path)
            live = {
                **expired,
                "owner": "owner-a-fresh",
                "lease_until": 10**12,
                "generation": 99,
            }
            path.write_text(json.dumps(live), encoding="utf-8")
            return expired
        return real_read(path)

    monkeypatch.setattr(release, "read_json_file", stale_then_race)
    with pytest.raises(release.GateError):
        rel_b.acquire_lock()
    held = real_read(ledger(tmp_path) / release.LOCK_FILE)
    assert held["owner"] == "owner-a-fresh", "B clobbered a live lease taken by A"
    assert (
        token_a  # A's own token is irrelevant now; the lock on disk is A's live lease
    )


def test_r1_takeover_leaves_no_tombstone_and_bumps_generation(
    cfg, tmp_path, no_toml_placeholders
):
    rel_a, _ = mk(resolved(cfg), "production", tmp_path)
    rel_b, _ = mk(resolved(cfg), "production", tmp_path)
    rel_a.acquire_lock()
    assert read(tmp_path, release.LOCK_FILE)["generation"] == 1
    expire_lock(tmp_path)
    rel_b.acquire_lock()
    assert read(tmp_path, release.LOCK_FILE)["generation"] == 2
    leftovers = [
        p.name
        for p in ledger(tmp_path).iterdir()
        if ".stale" in p.name or p.name.endswith(".tmp")
    ]
    assert leftovers == [], f"takeover left files behind: {leftovers}"


# ── R2: fencing. A superseded owner cannot renew or mutate ──────────────────────────────────────────


def test_r2_superseded_owner_cannot_renew_or_fence(cfg, tmp_path, no_toml_placeholders):
    rel_a, _ = mk(resolved(cfg), "production", tmp_path)
    rel_b, _ = mk(resolved(cfg), "production", tmp_path)
    token_a = rel_a.acquire_lock()
    expire_lock(tmp_path)
    token_b = rel_b.acquire_lock()
    assert token_a != token_b

    with pytest.raises(release.GateError):
        rel_a.renew_lock(token_a)  # superseded: renewal must be refused
    rel_b.renew_lock(token_b)  # the current owner renews
    with pytest.raises(release.GateError):
        rel_a.fence(token_a)  # a stale owner may not mutate
    rel_b.fence(token_b)


# ── R3: the LKG names the exact release ─────────────────────────────────────────────────────────────


def test_r3_committed_lkg_names_release_and_ledger_position(
    cfg, tmp_path, no_toml_placeholders
):
    seed_lkg(tmp_path)
    rel, _ = mk(resolved(cfg), "production", tmp_path)
    rel.promote(staging_pass(), allow_destructive=True)
    lkg = read(tmp_path, "lkg.json")
    assert lkg["worker_version_id"] == V_NEW
    assert lkg["release_id"] == rel.run_id
    assert isinstance(lkg["ledger_position"], int) and lkg["ledger_position"] >= 1
    intent = read(tmp_path, "promotion_intent.json")
    assert intent["stage"] == "committed"
    assert intent["lkg"]["worker_version_id"] == V_OLD
    assert (
        "release_id" in intent["lkg"]
    ), "the intent must name the exact LKG it would restore"


# ── R4: refuse on live-vs-ledger mismatch before any mutation ───────────────────────────────────────


def test_r4_promote_without_stored_lkg_refuses_before_any_mutation(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(
        resolved(cfg), "production", tmp_path
    )  # no lkg.json: production has no recorded LKG
    with pytest.raises(release.GateError):
        rel.promote(staging_pass(), allow_destructive=True)
    assert is_mutating_call(fake) == [], "a mutation ran with no stored LKG to restore"
    assert read(tmp_path, "promotion_intent.json") is None


def test_r4_live_mismatch_with_stored_lkg_refuses_before_any_mutation(
    cfg, tmp_path, no_toml_placeholders
):
    seed_lkg(
        tmp_path, worker=V_OLDER
    )  # ledger says V_OLDER, live production serves V_OLD
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    with pytest.raises(release.GateError):
        rel.promote(staging_pass(), allow_destructive=True)
    assert is_mutating_call(fake) == []


# ── R6: explicit bootstrap for the first deploy ─────────────────────────────────────────────────────


def test_r6_bootstrap_records_live_state_as_the_first_lkg_then_promote_works(
    cfg, tmp_path, no_toml_placeholders
):
    rel, _ = mk(resolved(cfg), "production", tmp_path)
    rel.bootstrap(authorised_by="operator-test")
    lkg = read(tmp_path, "lkg.json")
    assert lkg["release_id"] == "bootstrap"
    assert lkg["worker_version_id"] == V_OLD and lkg["pages_deployments"] == LIVE_PAGES
    rel2, _ = mk(resolved(cfg), "production", tmp_path)
    rel2.promote(staging_pass(), allow_destructive=True)
    assert read(tmp_path, "lkg.json")["worker_version_id"] == V_NEW


def test_r6_bootstrap_refuses_when_an_lkg_already_exists(
    cfg, tmp_path, no_toml_placeholders
):
    seed_lkg(tmp_path)
    rel, _ = mk(resolved(cfg), "production", tmp_path)
    with pytest.raises(release.GateError):
        rel.bootstrap(authorised_by="operator-test")
    assert read(tmp_path, "lkg.json")["worker_version_id"] == V_OLD


def test_r6_bootstrap_dry_run_writes_nothing(cfg, tmp_path, no_toml_placeholders):
    rel, fake = mk(resolved(cfg), "production", tmp_path, execute=False)
    rel.bootstrap(authorised_by="operator-test")
    assert read(tmp_path, "lkg.json") is None
    assert is_mutating_call(fake) == []


def test_r6_cli_help_lists_bootstrap():
    out = subprocess.run(
        [sys.executable, str(DEPLOY / "release.py"), "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    assert "bootstrap" in out.stdout


# ── R7: mutating production actions only inside GitHub environment production, with authorisation ──

PROD_MUTATIONS = [
    ["promote", "--execute"],
    ["recover", "--execute"],
    ["rollback", "--execute", "--record", "x.json"],
]


def _cli(monkeypatch, tmp_path, argv, github=True):
    for k in ("GITHUB_ACTIONS", "GITHUB_ENVIRONMENT", "CLAUDE_CODE_REMOTE"):
        monkeypatch.delenv(k, raising=False)
    if github:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
    calls: list[str] = []
    for name in ("promote", "rollback", "recover", "stage", "preflight"):
        monkeypatch.setattr(
            release.Release, name, lambda self, *a, _n=name, **k: calls.append(_n) or {}
        )
    rc = release.main(
        [
            *argv,
            "--env",
            "production",
            "--sha",
            SHA,
            "--ledger-dir",
            str(tmp_path / "ledger"),
        ]
    )
    return rc, calls


@pytest.mark.parametrize("argv", PROD_MUTATIONS)
def test_r7_production_execute_refused_without_github_environment(
    argv, monkeypatch, tmp_path, capsys
):
    rc, calls = _cli(monkeypatch, tmp_path, argv, github=True)
    err = capsys.readouterr().err
    assert rc == 3 and "GITHUB_ENVIRONMENT" in err, err
    assert calls == []


def test_r7_execute_refused_without_authorised_by(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_ENVIRONMENT", "production")
    calls: list[str] = []
    monkeypatch.setattr(release.Release, "promote", lambda self, *a, **k: calls.append("promote") or {})
    rc = release.main(
        ["promote", "--execute", "--env", "production", "--sha", SHA, "--ledger-dir", str(tmp_path / "ledger")]
    )
    err = capsys.readouterr().err
    assert rc == 3 and "authorised-by" in err, err
    assert calls == []


def test_r7_dry_run_is_allowed_outside_github(monkeypatch, tmp_path):
    rc, calls = _cli(monkeypatch, tmp_path, ["promote"], github=False)
    assert rc == 0 and calls == ["promote"], "dry run must stay available everywhere"


# ── R8: workflow audit. No push / pull_request / schedule chain reaches a mutating release command ─────

REACHABLE_TRIGGERS = {
    "pull_request",
    "pull_request_target",
    "push",
    "schedule",
    "workflow_run",
}
# Explicit, reviewed exceptions. Each entry: workflow file -> reason. Nothing else may carry a mutating command.
REVIEWED_STAGING_EXCEPTIONS = {
    "greenjobs_cd_staging.yml": "staging deploy by design: workflow_run after a green greenjobs-ci on an allowlisted "
    "release/* sha (or a dispatch from main), job gated on GREENJOBS_STAGING_READY, environment staging-gj (never production)",
}
MUTATING_RE = ("release.py", "release_ledger_r2.py", "cloud_release.sh")


def _triggers(doc: dict) -> set[str]:
    on = doc.get("on", doc.get(True))  # PyYAML parses the bare key `on` as boolean True
    if isinstance(on, str):
        return {on}
    if isinstance(on, list):
        return set(on)
    return set(on or {})


def _mutating_runs(doc: dict) -> list[tuple[str, str, str]]:
    found = []
    for job_name, job in (doc.get("jobs") or {}).items():
        for step in job.get("steps") or []:
            run = step.get("run") or ""
            for line in run.splitlines():
                if "--execute" in line and any(m in line for m in MUTATING_RE):
                    found.append((job_name, str(job.get("environment")), line.strip()))
    return found


def _workflows() -> list[Path]:
    return sorted(WORKFLOWS.glob("greenjobs_*.yml"))


def test_r8_no_push_pr_schedule_or_workflow_run_chain_reaches_a_mutating_release_command():
    problems = []
    for wf in _workflows():
        doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        trig = _triggers(doc)
        muts = _mutating_runs(doc)
        if (
            muts
            and trig & REACHABLE_TRIGGERS
            and wf.name not in REVIEWED_STAGING_EXCEPTIONS
        ):
            problems.append(
                (wf.name, sorted(trig & REACHABLE_TRIGGERS), [m[2] for m in muts])
            )
    assert (
        problems == []
    ), f"mutating release command reachable from a push/PR/schedule chain: {problems}"


def test_r8_every_production_mutation_sits_in_a_production_environment_job():
    problems = []
    for wf in _workflows():
        doc = yaml.safe_load(wf.read_text(encoding="utf-8"))
        for job, env, line in _mutating_runs(doc):
            if "--env production" in line and env != "production":
                problems.append((wf.name, job, env, line))
    assert problems == []


def test_r8_audit_covers_every_greenjobs_workflow():
    assert (
        len(_workflows()) == 11
    ), "the audit must see every greenjobs workflow (11 on disk, incl. greenjobs_trusted_ci_run.yml and greenjobs_metrics.yml)"
    assert {"greenjobs_board_counts.yml", "greenjobs_h5_staging.yml"} <= {w.name for w in _workflows()}


# ── R5: a typed NotFound is absent; a transient read failure is never absent ────────────────────────


def _run_pull(monkeypatch, tmp_path, rc_for_get, extra):
    def runner(argv, env):
        if "object" in argv and "get" in argv:
            return rc_for_get
        return 0

    local = tmp_path / "local"
    environ = {}
    for k in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        environ[k] = "x"
    monkeypatch.setattr(ledger_cli.F, "token", lambda env: "tok-test")
    monkeypatch.setattr(ledger_cli.F, "account", lambda env: "acct-test")
    rc = ledger_cli.main(
        [
            "pull",
            "--env",
            "production",
            "--names",
            "lkg.json",
            "--execute",
            "--local-dir",
            str(local),
            *extra,
        ],
        runner=runner,
        local=local,
        environ=environ,
    )
    return rc, local / "lkg.json"


def test_r5_pull_of_an_absent_object_with_allow_absent_is_not_a_failure(
    monkeypatch, tmp_path, capsys
):
    rc, target = _run_pull(
        monkeypatch, tmp_path, ledger_cli.NOT_FOUND, ["--allow-absent"]
    )
    assert rc == 0
    assert not target.exists()
    assert "absent" in capsys.readouterr().out


def test_r5_pull_transient_failure_is_never_treated_as_absent(
    monkeypatch, tmp_path, capsys
):
    rc, target = _run_pull(monkeypatch, tmp_path, 1, ["--allow-absent"])
    assert rc != 0
    assert not target.exists()
    assert "absent" not in capsys.readouterr().out


def test_r5_pull_absent_without_allow_absent_still_fails(monkeypatch, tmp_path):
    rc, target = _run_pull(monkeypatch, tmp_path, ledger_cli.NOT_FOUND, [])
    assert rc != 0 and not target.exists()


# ── last good Gaia feed snapshot between fresh CI runners (staging run 51779335740, 25 Dec) ──────────────


def _snap_cli(monkeypatch, action, local, store, *extra):
    """The ledger CLI against an in-memory R2 (key -> bytes)."""

    def runner(argv, env):
        op, key = argv[argv.index("object") + 1], argv[argv.index("object") + 2]
        f = Path(argv[argv.index("--file") + 1])
        if op == "put":
            store[key] = f.read_bytes()
        elif key not in store:
            return ledger_cli.NOT_FOUND
        else:
            f.write_bytes(store[key])
        return 0

    monkeypatch.setattr(ledger_cli.F, "token", lambda env: "tok-test")
    monkeypatch.setattr(ledger_cli.F, "account", lambda env: "acct-test")
    argv = [action, "--env", "staging", "--names", ledger_cli.GAIA_SNAPSHOT, "--execute", "--local-dir", str(local)]
    return ledger_cli.main([*argv, *extra], runner=runner, local=local, environ={})


def test_gaia_snapshot_survives_to_a_fresh_runner(monkeypatch, tmp_path):
    assert ledger_cli.GAIA_SNAPSHOT == release.GAIA_LAST_GOOD
    a, b, store = tmp_path / "a", tmp_path / "b", {}
    a.mkdir()
    body = {"env": "staging", "fetched_at": "2026-12-25T06:00:00+00:00", "jobs": [{"id": "1"}]}
    (a / ledger_cli.GAIA_SNAPSHOT).write_text(json.dumps(body), encoding="utf-8")
    assert _snap_cli(monkeypatch, "push", a, store) == 0
    assert list(store) == [f"greenjobs-backups/release/staging/{ledger_cli.GAIA_SNAPSHOT}"]
    assert _snap_cli(monkeypatch, "pull", b, store) == 0
    assert json.loads((b / ledger_cli.GAIA_SNAPSHOT).read_text(encoding="utf-8")) == body


@pytest.mark.parametrize("change", [{"env": "production"}, {"fetched_at": None}, {"jobs": []}])
def test_gaia_snapshot_of_another_env_undated_or_empty_is_not_stored(monkeypatch, tmp_path, change):
    body = {"env": "staging", "fetched_at": "2026-12-25T06:00:00+00:00", "jobs": [{"id": "1"}]} | change
    (tmp_path / ledger_cli.GAIA_SNAPSHOT).write_text(json.dumps(body), encoding="utf-8")
    store = {}
    assert _snap_cli(monkeypatch, "push", tmp_path, store) != 0
    assert store == {}


def test_staging_workflow_pulls_the_snapshot_before_and_pushes_it_after_the_deploy():
    wf = yaml.safe_load((WORKFLOWS / "greenjobs_cd_staging.yml").read_text(encoding="utf-8"))
    steps = next(j["steps"] for j in wf["jobs"].values() if any(s.get("id") == "deploy" for s in j["steps"]))
    is_snap = lambda s, op: f"release_ledger_r2.py\" {op} " in s.get("run", "") and release.GAIA_LAST_GOOD in s["run"]  # noqa: E731
    at = {s.get("id") or s.get("name"): n for n, s in enumerate(steps)}
    pull = next(n for n, s in enumerate(steps) if is_snap(s, "pull"))
    push = next(n for n, s in enumerate(steps) if is_snap(s, "push"))
    assert pull < at["deploy"] < push
    assert not any(s.get("continue-on-error") for s in steps if "smoke.py" in s.get("run", "") or s.get("id") == "deploy")


# ── R9: fault injection at the recovered stage; fake clock for the lease ─────────────────────────────


def test_r9_crash_at_recovered_stage_is_idempotent(cfg, tmp_path, no_toml_placeholders):
    seed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)

    def crash_at_verified(stage):
        if stage == "verified":
            raise Crash("injected crash at verified")

    rel.checkpoint = crash_at_verified
    with pytest.raises(Crash):
        rel.promote(
            staging_pass(), allow_destructive=True
        )  # leaves an incomplete intent at stage `verified`
    rel2, fake2 = mk(resolved(cfg), "production", tmp_path, fake=fake)

    def boom(stage):
        if stage == "recovered":
            raise Crash("injected crash at recovered")

    rel2.checkpoint = boom
    with pytest.raises(Crash):
        rel2.recover(execute=True)
    n = len(fake2.calls) + len(fake2.api_calls)
    rel3, _ = mk(resolved(cfg), "production", tmp_path, fake=fake2)
    assert rel3.recover(execute=True)["status"] == "nothing_to_recover"
    assert (
        len(fake2.calls) + len(fake2.api_calls) == n
    ), "a re-run after a crash at `recovered` must call nothing"


def test_r9_lease_expiry_on_a_fake_clock(
    cfg, tmp_path, no_toml_placeholders, monkeypatch
):
    clock = {"t": 1_000_000.0}
    monkeypatch.setattr(release.time, "time", lambda: clock["t"])
    rel_a, _ = mk(resolved(cfg), "production", tmp_path)
    rel_b, _ = mk(resolved(cfg), "production", tmp_path)
    rel_a.acquire_lock()
    clock["t"] += release.LEASE_S - 1
    with pytest.raises(release.GateError):
        rel_b.acquire_lock()
    clock["t"] += 2  # now past the lease
    rel_b.acquire_lock()
    assert read(tmp_path, release.LOCK_FILE)["generation"] == 2


# ── R10: an incomplete intent blocks a dry-run promote too ──────────────────────────────────────────


def test_r10_dry_run_promote_refuses_an_incomplete_intent(
    cfg, tmp_path, no_toml_placeholders
):
    seed_lkg(tmp_path)
    d = ledger(tmp_path)
    (d / "promotion_intent.json").write_text(
        json.dumps(
            {"run_id": "run-x", "stage": "migrated", "target_sha": SHA, "lkg": {}}
        ),
        encoding="utf-8",
    )
    rel, fake = mk(resolved(cfg), "production", tmp_path, execute=False)
    with pytest.raises(release.GateError):
        rel.promote(staging_pass(), allow_destructive=True)
    assert is_mutating_call(fake) == []
