"""Operator condition 8: the production promote's FAILURE paths, driven offline through release.py's real code.

No network, no Cloudflare, no secrets: wrangler commands go to the FakeCF runner and Pages API calls to its fake
(tests/greenjobs_redesign/smoke/test_release.py). The workflow (.github/workflows/greenjobs_promote.yml) is checked
two ways: its step order and `if:` conditions are parsed with yaml, and the rollback step's own bash is executed
against stub release.py / smoke.py scripts (so its jq "was anything deployed?" logic is exercised for real).

Scope split (do not blur):
  * CODE rollback = Worker + Pages back to the versions recorded before the deploy. Demonstrated here.
  * DATABASE recovery = D1 Time Travel bookmark recorded before migrations. Rollback NEVER restores D1; it prints a
    manual `wrangler d1 time-travel restore` line. Restoring D1 is a manual step and is not drilled here.

Tests whose name contains `CURRENT_BEHAVIOUR_DEFECT` pin today's behaviour where it is not the safe one; each is
listed as a defect in PROMOTE_FAILURE_PATHS.md. If release.py / the workflow is fixed, flip the assertion.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SMOKE = Path(__file__).resolve().parents[1] / "smoke"
sys.path.insert(0, str(SMOKE))
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)

import release  # noqa: E402
from test_release import (  # noqa: E402,F401  (fixtures and helpers)
    SHA,
    V_NEW,
    V_OLD,
    FakeCF,
    cfg,
    mk,
    no_toml_placeholders,
    resolved,
    seed_stored_lkg,
    staging_pass,
)

WORKFLOW = ROOT / ".github/workflows/greenjobs_promote.yml"
LIVE_PAGES = {"ie": "dep-greenjobs-ie-latest", "uk": "dep-greenjobs-uk-latest"}
BOOKMARK = "00000085-0000024c-00004c6d-8e61117bf38d7adb71b934ebbf891683"


# ── helpers ────────────────────────────────────────────────────────────────────────────────────────────


def lines(fake: FakeCF) -> list[str]:
    return [" ".join(c) for c in fake.calls]


def is_worker_deploy(line: str) -> bool:
    return "wrangler" in line and " deploy " in f" {line} " and "pages" not in line


def mutations(fake: FakeCF) -> list[str]:
    """Every command or API call that changes production (deploy, migrate, rollback, D1 restore)."""
    out = [
        ln
        for ln in lines(fake)
        if is_worker_deploy(ln)
        or "deploy_cloudflare.sh" in ln
        or "migrations apply" in ln
        or " rollback " in f" {ln} "
        or "time-travel restore" in ln
        or "d1 execute" in ln
        and "--file" in ln
    ]
    out += [f"{m} {p}" for m, p in fake.api_calls if m != "GET"]
    return out


def worker_rolled_back_to(fake: FakeCF, version: str) -> bool:
    return any(c[4:6] == ["rollback", version] for c in fake.calls)


def pages_rolled_back_to(fake: FakeCF, pages: dict[str, str]) -> bool:
    return all(
        ("POST", f"/pages/projects/greenjobs-{s}/deployments/{d}/rollback")
        in fake.api_calls
        for s, d in pages.items()
    )


def record_on_disk(ledger: Path) -> dict:
    return json.loads((ledger / "deploy_record.json").read_text(encoding="utf-8"))


def write_smoke(path: Path, status: str, sha: str = SHA) -> Path:
    checks = [{"name": "health", "status": "pass" if status == "pass" else "fail"}]
    path.write_text(
        json.dumps(
            {
                "env": "production",
                "sha": sha,
                "status": status,
                "mode": "read_only",
                "checks": checks,
            }
        ),
        encoding="utf-8",
    )
    return path


def record_smoke(ledger: Path, smoke: Path, *extra: str) -> int:
    return release.main(
        ["record-smoke", "--ledger-dir", str(ledger), "--smoke", str(smoke), *extra]
    )


def failing_pages_deploy(rel, fake: FakeCF) -> None:
    """The Pages deploy (deploy_cloudflare.sh) exits 1; everything before it (migrate, Worker) succeeds."""
    inner = fake.runner

    def runner(argv, env):
        if "deploy_cloudflare.sh" in " ".join(argv):
            fake.calls.append(argv)
            return 1, "pages upload failed"
        return inner(argv, env)

    rel.runner = runner


def deployed_then_failed(cfg, tmp_path):
    """A promote that completed (Worker + Pages live, LKG committed); the smoke afterwards fails."""
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    rec = rel.promote(staging_pass(), allow_destructive=True)
    assert rec["status"] == "deployed"
    return rel, fake, rec


# ── (a) failure before any mutation ────────────────────────────────────────────────────────────────────


def test_a_preflight_failure_issues_no_deploy_and_records_nothing_to_roll_back(cfg, tmp_path, no_toml_placeholders):
    """--execute without GREENJOBS_RELEASE_TARGET=production -> preflight GateError before any Cloudflare call."""
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    rel.environ.pop("GREENJOBS_RELEASE_TARGET")
    with pytest.raises(release.GateError, match="GREENJOBS_RELEASE_TARGET"):
        rel.promote(staging_pass(), allow_destructive=True)
    assert fake.calls == [] and fake.api_calls == []
    assert not (tmp_path / "ledger" / "promotion_intent.json").exists()


def test_a_migration_gate_failure_before_mutation_records_fail_and_nothing_to_roll_back(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    with pytest.raises(release.GateError, match="destructive"):
        rel.promote(staging_pass(), allow_destructive=False)
    assert mutations(fake) == []
    ledger = tmp_path / "ledger"
    rec = record_on_disk(ledger)
    assert rec["status"] == "failed"
    assert rec["worker_version_id"] is None and rec["pages_deployments"] == {}
    # the workflow's record step then records the attempt as fail, partial false
    rc = record_smoke(
        ledger,
        write_smoke(tmp_path / "s.json", "fail"),
        "--promote-outcome",
        "failure",
        "--sha",
        SHA,
        "--env",
        "production",
    )
    assert rc == 1
    rec = record_on_disk(ledger)
    assert (
        rec["smoke"]["status"] == "fail" and "promote_failed" in rec["smoke"]["failed"]
    )
    assert rec["partial"] is False and rec["rolled_back"] is False


def test_a_refused_promote_without_any_record_is_still_recorded_fail(tmp_path):
    ledger = tmp_path / "ledger"
    rc = record_smoke(
        ledger,
        write_smoke(tmp_path / "s.json", "fail"),
        "--promote-outcome",
        "failure",
        "--sha",
        SHA,
        "--env",
        "production",
    )
    assert rc == 1
    rec = record_on_disk(ledger)
    assert (
        rec["status"] == "refused"
        and rec["smoke"]["status"] == "fail"
        and rec["partial"] is False
    )


# ── (b) partial deployment: Worker live, Pages deploy fails ────────────────────────────────────────────


def test_b_worker_deployed_pages_failed_is_partial_and_rollback_restores_worker_and_pages(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    failing_pages_deploy(rel, fake)
    with pytest.raises(release.StepError, match="Pages deploy"):
        rel.promote(staging_pass(), allow_destructive=True)
    assert any(is_worker_deploy(ln) for ln in lines(fake)), "the Worker went live first"
    ledger = tmp_path / "ledger"
    rec = record_on_disk(ledger)
    assert rec["status"] == "failed" and rec["worker_version_id"] == V_NEW
    assert rec["previous"]["worker_version_id"] == V_OLD
    assert rec["previous"]["pages_deployments"] == LIVE_PAGES

    rc = record_smoke(
        ledger,
        write_smoke(tmp_path / "s.json", "fail"),
        "--promote-outcome",
        "failure",
        "--sha",
        SHA,
        "--env",
        "production",
    )
    assert rc == 1
    rec = record_on_disk(ledger)
    assert rec["partial"] is True and rec["rolled_back"] is False

    rb_rel, rb_fake = mk(resolved(cfg), "production", tmp_path)
    out = rb_rel.rollback(rec)
    assert worker_rolled_back_to(rb_fake, V_OLD)
    assert pages_rolled_back_to(rb_fake, LIVE_PAGES)
    assert out["status"] == "rolled_back" and out["rolled_back"] is True
    assert record_on_disk(ledger)["rolled_back"] is True


def test_b_CURRENT_BEHAVIOUR_DEFECT_rollback_leaves_the_intent_incomplete_and_blocks_the_next_promote(
    cfg, tmp_path, no_toml_placeholders
):
    """After a successful automatic rollback the promotion intent is still at stage worker_promoted, so the next
    promote is refused until `release.py recover` runs (which rolls back a second time). Safe, but a manual step.
    """
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    failing_pages_deploy(rel, fake)
    with pytest.raises(release.StepError):
        rel.promote(staging_pass(), allow_destructive=True)
    rb_rel, _ = mk(resolved(cfg), "production", tmp_path)
    rb_rel.rollback(record_on_disk(tmp_path / "ledger"))
    intent = json.loads(
        (tmp_path / "ledger" / "promotion_intent.json").read_text(encoding="utf-8")
    )
    assert intent["stage"] == "worker_promoted"
    nxt, nfake = mk(resolved(cfg), "production", tmp_path)
    with pytest.raises(release.GateError, match="incomplete"):
        nxt.promote(staging_pass(), allow_destructive=True)
    assert mutations(nfake) == []


# ── (c) failed smoke after a complete deploy ───────────────────────────────────────────────────────────


def test_c_smoke_fail_is_recorded_fail_nonzero_and_rollback_restores_previous(
    cfg, tmp_path, no_toml_placeholders
):
    _, _, rec = deployed_then_failed(cfg, tmp_path)
    ledger = tmp_path / "ledger"
    pdg = tmp_path / "pdg.json"
    pdg.write_text(json.dumps({"verdict": "PASS", "sha": SHA}), encoding="utf-8")
    rc = record_smoke(
        ledger, write_smoke(tmp_path / "s.json", "fail"), "--post-deploy-gate", str(pdg)
    )
    assert (
        rc == 1
    ), "a failed smoke must fail the record step (the workflow's rollback trigger)"
    assert record_on_disk(ledger)["smoke"]["status"] == "fail"

    rb_rel, rb_fake = mk(resolved(cfg), "production", tmp_path)
    out = rb_rel.rollback(record_on_disk(ledger))
    assert worker_rolled_back_to(rb_fake, V_OLD) and pages_rolled_back_to(
        rb_fake, LIVE_PAGES
    )
    assert out["rolled_back"] is True and out["rollback"]["status"] == "done"


def test_c_smoke_pass_with_no_checks_or_foreign_sha_is_never_a_pass(tmp_path):
    ledger = tmp_path / "ledger"
    release.append_ledger(ledger, "deploy", release.new_record("production", SHA, True))
    empty = tmp_path / "e.json"
    empty.write_text(
        json.dumps({"status": "pass", "mode": "read_only", "checks": []}),
        encoding="utf-8",
    )
    assert record_smoke(ledger, empty) == 1
    assert (
        record_smoke(ledger, write_smoke(tmp_path / "f.json", "pass", sha="e" * 40))
        == 1
    )


def test_c_CURRENT_BEHAVIOUR_DEFECT_lkg_is_committed_before_the_smoke_so_a_rolled_back_release_stays_the_lkg(
    cfg, tmp_path, no_toml_placeholders
):
    """promote() commits lkg.json (and pushes it to R2) at the end of promote, BEFORE the workflow's smoke and
    post-deploy gate. rollback() does not revert lkg.json. After a smoke-fail rollback the stored LKG names the bad
    release while production serves the old one, so the next promote is refused until lkg.json is fixed by hand.
    """
    _, _, _ = deployed_then_failed(cfg, tmp_path)
    ledger = tmp_path / "ledger"
    assert (
        json.loads((ledger / "lkg.json").read_text(encoding="utf-8"))[
            "worker_version_id"
        ]
        == V_NEW
    )
    rb_rel, rb_fake = mk(resolved(cfg), "production", tmp_path)
    rb_rel.rollback(record_on_disk(ledger))
    assert (
        json.loads((ledger / "lkg.json").read_text(encoding="utf-8"))[
            "worker_version_id"
        ]
        == V_NEW
    ), "rollback leaves the LKG pointing at the rolled-back release"
    nxt, nfake = mk(
        resolved(cfg), "production", tmp_path
    )  # FakeCF reports V_OLD serving (post-rollback reality)
    with pytest.raises(release.GateError, match="differs from the stored LKG"):
        nxt.promote(staging_pass(), allow_destructive=True)
    assert mutations(nfake) == []


# ── (d) post-deploy gate FAIL or missing ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("gate", ["fail", "missing", "foreign_sha", "garbage"])
def test_d_post_deploy_gate_fail_or_missing_records_fail(
    gate, cfg, tmp_path, no_toml_placeholders
):
    deployed_then_failed(cfg, tmp_path)
    ledger = tmp_path / "ledger"
    pdg = tmp_path / "post_deploy_gate.json"
    if gate == "fail":
        pdg.write_text(json.dumps({"verdict": "FAIL", "sha": SHA}), encoding="utf-8")
    elif gate == "foreign_sha":
        pdg.write_text(
            json.dumps({"verdict": "PASS", "sha": "e" * 40}), encoding="utf-8"
        )
    elif gate == "garbage":
        pdg.write_text("{not json", encoding="utf-8")
    rc = record_smoke(
        ledger, write_smoke(tmp_path / "s.json", "pass"), "--post-deploy-gate", str(pdg)
    )
    assert rc == 1
    rec = record_on_disk(ledger)
    assert (
        rec["smoke"]["status"] == "fail" and rec["smoke"]["post_deploy_gate"] == "fail"
    )
    assert rec["rolled_back"] is True


def test_d_CURRENT_BEHAVIOUR_DEFECT_record_smoke_claims_rolled_back_before_any_rollback_ran(
    cfg, tmp_path, no_toml_placeholders
):
    """record-smoke sets rolled_back=true on a post-deploy-gate failure although no rollback has run yet. If the
    rollback step then dies outside StepError/GateError (or is cancelled), the durable record says restored.
    """
    _, fake, _ = deployed_then_failed(cfg, tmp_path)
    ledger = tmp_path / "ledger"
    record_smoke(
        ledger,
        write_smoke(tmp_path / "s.json", "pass"),
        "--post-deploy-gate",
        str(tmp_path / "absent.json"),
    )
    rec = record_on_disk(ledger)
    assert rec["rolled_back"] is True
    assert not any(
        " rollback " in f" {ln} " for ln in lines(fake)
    ), "no rollback has been issued"
    assert rec["rollback"] is None


# ── (e) rollback fails: loud, never success ────────────────────────────────────────────────────────────


def test_e_worker_rollback_command_fails_loud(cfg, tmp_path, no_toml_placeholders):
    _, _, rec = deployed_then_failed(cfg, tmp_path)
    rb_rel, rb_fake = mk(
        resolved(cfg), "production", tmp_path, FakeCF(fail_on=" rollback ")
    )
    with pytest.raises(release.StepError, match="Worker rollback"):
        rb_rel.rollback(rec)
    disk = record_on_disk(tmp_path / "ledger")
    assert disk["status"] == "rollback_failed" and disk["rolled_back"] is False
    assert disk["rollback"]["status"] == "partial" and disk["rollback"]["done"] == []
    assert release.read_ledger(tmp_path / "ledger")[-1]["event"] == "rollback"


def test_e_pages_rollback_ignored_by_cloudflare_fails_loud(
    cfg, tmp_path, no_toml_placeholders
):
    _, _, rec = deployed_then_failed(cfg, tmp_path)
    fake = FakeCF()
    fake.canonical = {"greenjobs-ie": "dep-new-ie", "greenjobs-uk": "dep-new-uk"}
    fake.rollback_ignored = True
    rb_rel, _ = mk(resolved(cfg), "production", tmp_path, fake)
    with pytest.raises(release.StepError, match="after rollback"):
        rb_rel.rollback(rec)
    disk = record_on_disk(tmp_path / "ledger")
    assert disk["status"] == "rollback_failed" and disk["rolled_back"] is False
    assert "worker" in disk["rollback"]["done"], "partial: Worker restored, Pages not"


def test_e_rollback_cli_exits_nonzero_when_the_rollback_command_fails(
    cfg, tmp_path, no_toml_placeholders, monkeypatch
):
    """Through release.main (what the workflow step runs): exit 1, so the bash -e step fails and the alert fires."""
    _, _, rec = deployed_then_failed(cfg, tmp_path)
    rp = tmp_path / "failed_deploy_record.json"
    rp.write_text(json.dumps(rec), encoding="utf-8")
    real = release.Release
    fake = FakeCF(fail_on=" rollback ")

    def factory(cfg_, env, sha, ledger_dir, execute, **_kw):
        ec = cfg_["envs"][env]
        environ = {"GREENJOBS_RELEASE_TARGET": env, ec["api_token_env"]: "tok-test", ec["account_id_env"]: "acct-test"}
        return real(resolved(cfg_), env, sha, ledger_dir, execute, runner=fake.runner, api=fake.api,
                    http_get=fake.http_get, workdir=tmp_path / "work" / env, environ=environ)

    monkeypatch.setattr(release, "Release", factory)
    monkeypatch.setenv("GITHUB_ENVIRONMENT", "production")
    try:
        rc = release.main(
            [
                "rollback",
                "--execute",
                "--env",
                "production",
                "--record",
                str(rp),
                "--ledger-dir",
                str(tmp_path / "ledger"),
                "--authorised-by",
                "drill",
            ]
        )
    finally:
        monkeypatch.setattr(release, "Release", real)
    assert rc == 1
    assert record_on_disk(tmp_path / "ledger")["status"] == "rollback_failed"


# ── (f) missing previous-version information ───────────────────────────────────────────────────────────


def test_f_first_deploy_rollback_refuses_and_points_to_unroute(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    rec = {**release.new_record("production", SHA, True), "worker_version_id": V_NEW}
    rec["previous"] = {
        "worker_version_id": None,
        "first_deploy": True,
        "pages_deployments": {},
        "d1_bookmark": None,
    }
    with pytest.raises(release.GateError, match="unroute"):
        rel.rollback(rec)
    assert fake.calls == [] and fake.api_calls == []
    disk = record_on_disk(tmp_path / "ledger")
    assert disk["status"] == "rollback_impossible" and disk["rolled_back"] is False
    assert "unroute" in disk["rollback"]["reason"]


@pytest.mark.parametrize("hole", ["worker", "pages_empty", "pages_one_site"])
def test_f_missing_previous_version_rollback_refuses_loud(
    hole, cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    rec = {**release.new_record("production", SHA, True), "worker_version_id": V_NEW}
    rec["previous"] = {
        "worker_version_id": V_OLD,
        "pages_deployments": dict(LIVE_PAGES),
        "d1_bookmark": BOOKMARK,
    }
    if hole == "worker":
        rec["previous"]["worker_version_id"] = None
    elif hole == "pages_empty":
        rec["previous"]["pages_deployments"] = {}
    else:
        rec["previous"]["pages_deployments"]["uk"] = None
    with pytest.raises(release.GateError, match="rollback target missing"):
        rel.rollback(rec)
    assert mutations(fake) == []
    assert record_on_disk(tmp_path / "ledger")["status"] == "rollback_impossible"


def test_f_missing_lkg_refuses_promote_before_any_mutation(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)  # no lkg.json seeded
    with pytest.raises(release.GateError, match="no stored LKG"):
        rel.promote(staging_pass(), allow_destructive=True)
    assert mutations(fake) == []
    assert not any("time-travel" in ln for ln in lines(fake) if "info" not in ln)
    assert not (tmp_path / "ledger" / "promotion_intent.json").exists()


def test_f_CURRENT_BEHAVIOUR_DEFECT_workflow_never_pulls_lkg_or_intent_into_the_fresh_runner_ledger():
    """release.py persists lkg.json / promotion_intent.json to R2, but no workflow step pulls them back into $LEDGER
    on the fresh runner, so in CI the R4 LKG gate sees no lkg.json (promote refuses before mutation) and the
    incomplete-intent refusal never sees a previous run's intent."""
    steps = promote_steps()
    pulls = [
        s
        for s in steps
        if 'release_ledger_r2.py" pull' in (s.get("run") or "")
        or " pull " in (s.get("run") or "")
    ]
    assert all("$LEDGER" not in s["run"] and "lkg.json" not in s["run"] for s in pulls)
    assert not any("lkg.json" in (s.get("run") or "") for s in steps)


# ── (g) database: rollback never restores D1; the bookmark is kept for a manual restore ────────────────


def test_g_rollback_never_restores_d1_and_records_the_manual_bookmark_command(
    cfg, tmp_path, no_toml_placeholders
):
    _, _, rec = deployed_then_failed(cfg, tmp_path)
    assert rec["previous"]["d1_bookmark"] == BOOKMARK
    assert rec["backup"] == {
        "kind": "d1_time_travel_bookmark",
        "bookmark": BOOKMARK,
        "verified": True,
    }
    rb_rel, rb_fake = mk(resolved(cfg), "production", tmp_path)
    out = rb_rel.rollback(rec)
    assert not any(
        "time-travel restore" in ln for ln in lines(rb_fake)
    ), "no automatic D1 restore"
    assert not any("d1" in ln and "time-travel" in ln for ln in lines(rb_fake))
    manual = out["rollback"]["d1_manual_restore"]
    assert (
        f"d1 time-travel restore greenjobs --bookmark {BOOKMARK}" in manual
        and "--env production" in manual
    )
    assert out["rolled_back"] is True, "rolled_back means CODE only; D1 is untouched"


def test_g_bookmark_is_taken_before_migrations_and_kept_in_the_intent(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    failing_pages_deploy(rel, fake)
    with pytest.raises(release.StepError):
        rel.promote(staging_pass(), allow_destructive=True)
    ls = lines(fake)
    i_bm = next(i for i, ln in enumerate(ls) if "time-travel info" in ln)
    i_mig = next(i for i, ln in enumerate(ls) if "migrations apply" in ln)
    assert i_bm < i_mig
    intent = json.loads(
        (tmp_path / "ledger" / "promotion_intent.json").read_text(encoding="utf-8")
    )
    assert intent["d1_bookmark"] == BOOKMARK


def test_g_recover_also_never_restores_d1(cfg, tmp_path, no_toml_placeholders):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    seed_stored_lkg(rel, fake)
    failing_pages_deploy(rel, fake)
    with pytest.raises(release.StepError):
        rel.promote(staging_pass(), allow_destructive=True)
    rc_rel, rc_fake = mk(resolved(cfg), "production", tmp_path)
    out = rc_rel.recover(execute=True)
    assert out["status"] == "recovered"
    assert worker_rolled_back_to(rc_fake, V_OLD)
    assert not any("time-travel restore" in ln for ln in lines(rc_fake))
    assert BOOKMARK in out["record"]["rollback"]["d1_manual_restore"]


# ── workflow: static yaml checks ───────────────────────────────────────────────────────────────────────


def promote_steps() -> list[dict]:
    wf = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return wf["jobs"]["promote"]["steps"]


def step(
    steps: list[dict], sid: str | None = None, name_has: str | None = None
) -> tuple[int, dict]:
    for i, s in enumerate(steps):
        if (sid and s.get("id") == sid) or (name_has and name_has in s.get("name", "")):
            return i, s
    raise AssertionError(f"step {sid or name_has} not found")


def test_yaml_no_deploy_before_the_gates_and_lock():
    steps = promote_steps()
    i_verify, _ = step(steps, name_has="Staging smoke passed")
    i_evidence, _ = step(steps, name_has="staging evidence of exactly this sha")
    i_pre, _ = step(steps, name_has="Config preflight")
    i_fail_closed, _ = step(steps, name_has="Fail closed")
    i_lock, _ = step(steps, name_has="Deploy lock")
    i_promote, _ = step(steps, sid="promote")
    i_smoke, _ = step(steps, sid="smoke")
    i_record, _ = step(steps, sid="record")
    i_rb, _ = step(steps, sid="rollback")
    assert (
        i_verify
        < i_evidence
        < i_pre
        < i_fail_closed
        < i_lock
        < i_promote
        < i_smoke
        < i_record
        < i_rb
    )
    mutating = [
        i for i, s in enumerate(steps) if 'release.py" promote' in (s.get("run") or "")
    ]
    assert mutating == [i_promote], "promote --execute runs in exactly one step"
    for s in steps[:i_promote]:  # no step before the gate passes can deploy
        run = s.get("run") or ""
        assert (
            "wrangler deploy" not in run
            and "rollback --execute" not in run
            and "deploy_cloudflare" not in run
        )
        assert "if" not in s or "always()" not in str(
            s["if"]
        ), "a pre-deploy gate is never skipped over"


def test_yaml_rollback_runs_on_failure_of_promote_smoke_or_record():
    steps = promote_steps()
    _, rb = step(steps, sid="rollback")
    cond = rb["if"]
    assert cond.startswith("failure()")
    for sid in ("smoke", "record", "promote"):
        assert f"steps.{sid}.outcome == 'failure'" in cond
    assert 'release.py" rollback --execute' in rb["run"]
    _, smoke = step(steps, sid="smoke")
    assert smoke["if"] == "steps.promote.outcome == 'success'"
    _, rec = step(steps, sid="record")
    assert "always()" in rec["if"] and "steps.promote.outcome != 'skipped'" in rec["if"]
    assert "--post-deploy-gate" in rec["run"] and "--promote-outcome" in rec["run"]


def test_yaml_lock_release_and_ledger_steps_always_run_and_the_alert_is_present():
    steps = promote_steps()
    i_unlock, unlock = step(steps, name_has="Release the R2 deploy lock")
    assert unlock["if"] == "always()" and "unlock" in unlock["run"]
    _, push = step(steps, name_has="Production record + smoke.json to R2")
    assert push["if"] == "always()"
    _, art = step(steps, name_has="Upload deploy ledger artifact")
    assert art["if"] == "always()"
    i_alert, alert = step(steps, name_has="Alert")
    assert (
        "always()" in alert["if"]
        and "exit 1" in alert["run"]
        and "::error" in alert["run"]
    )
    for sid in ("promote", "smoke", "record"):
        assert f"steps.{sid}.outcome != 'success'" in alert["if"]
    i_rb, _ = step(steps, sid="rollback")
    assert i_rb < i_unlock, "the lock is held until after the rollback"


def test_yaml_CURRENT_BEHAVIOUR_DEFECT_rollback_does_not_run_on_cancel_or_job_timeout():
    """failure() is false on cancellation (incl. the 60-min job timeout); the record/alert steps run (always()), the
    rollback does not, so a deploy cancelled mid-way is recorded and alerted but left in place.
    """
    _, rb = step(promote_steps(), sid="rollback")
    assert "always()" not in rb["if"] and "cancelled()" not in rb["if"]


def test_yaml_CURRENT_BEHAVIOUR_DEFECT_post_rollback_smoke_failure_does_not_fail_the_step():
    _, rb = step(promote_steps(), sid="rollback")
    assert (
        '|| echo "::error::production still failing smoke after rollback"' in rb["run"]
    )


# ── workflow: the rollback step's bash, executed against stubs ─────────────────────────────────────────


def run_rollback_step(
    tmp_path: Path, record: dict | None, release_rc: int = 0
) -> tuple[int, str, list[str]]:
    _, rb = step(promote_steps(), sid="rollback")
    gj = tmp_path / "gj"
    gj.mkdir()
    log = tmp_path / "calls.log"
    for name, rc in (("release.py", release_rc), ("smoke.py", 0)):
        (gj / name).write_text(
            "import sys\n"
            f"open({str(log)!r}, 'a').write({name!r} + ' ' + ' '.join(sys.argv[1:]) + '\\n')\n"
            f"sys.exit({rc})\n",
            encoding="utf-8",
        )
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python").symlink_to(sys.executable)
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    if record is not None:
        (ledger / "deploy_record.json").write_text(json.dumps(record), encoding="utf-8")
    env = {
        "PATH": f"{shim}{os.pathsep}{os.environ.get('PATH', '')}",
        "LEDGER": str(ledger),
        "GJ": str(gj),
        "SHA": SHA,
        "GITHUB_ACTOR": "drill",
        "GITHUB_RUN_ID": "1",
    }
    p = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", rb["run"]],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return p.returncode, p.stdout + p.stderr, calls


needs_bash_jq = pytest.mark.skipif(
    not (shutil.which("bash") and shutil.which("jq")), reason="bash + jq needed"
)


@needs_bash_jq
def test_step_nothing_deployed_means_no_rollback_call(tmp_path):
    rc, out, calls = run_rollback_step(
        tmp_path, release.new_record("production", SHA, True)
    )
    assert rc == 0 and calls == [] and "production unchanged" in out


@needs_bash_jq
def test_step_no_record_means_no_rollback_call(tmp_path):
    rc, out, calls = run_rollback_step(tmp_path, None)
    assert rc == 0 and calls == [] and "nothing to roll back" in out


@needs_bash_jq
@pytest.mark.parametrize("partial", ["worker_only", "pages_only"])
def test_step_partial_deploy_calls_rollback(partial, tmp_path):
    rec = release.new_record("production", SHA, True)
    if partial == "worker_only":
        rec["worker_version_id"] = V_NEW
    else:
        rec["pages_deployments"] = {"ie": "dep-new-ie"}
    rc, out, calls = run_rollback_step(tmp_path, rec)
    assert rc == 0
    assert any(
        c.startswith("release.py rollback --execute --env production") for c in calls
    )
    assert any(c.startswith("smoke.py") for c in calls), "post-rollback smoke runs"
    assert "was rolled back" in out


@needs_bash_jq
def test_step_rollback_failure_fails_the_step_loud(tmp_path):
    rec = {**release.new_record("production", SHA, True), "worker_version_id": V_NEW}
    rc, out, calls = run_rollback_step(tmp_path, rec, release_rc=1)
    assert rc != 0, "a failed rollback must fail the step (and so the job)"
    assert not any(c.startswith("smoke.py") for c in calls)
    assert "was rolled back" not in out
