"""DECISION 4: a production release that crashes part-way must be recoverable to the EXACT last-known-good (LKG).

Offline only. Every Cloudflare / R2 / smoke call goes to the FakeCF stub from the smoke harness (no network, no real
token, no production resource). Faults are deterministic: an unexpected (non-StepError) exception is raised at a named
stage via `Release.checkpoint(stage)`, or after a named command returns via a runner wrapper.

Rules under test:
  * recovery restores the LKG stored in the promotion intent (written before any mutation), never an older ledger row;
  * a crash leaves an incomplete intent; the next promote is refused until recovery resolves it;
  * a second promote on the same ledger is refused while the first holds the lease, and writes nothing;
  * recover is dry-run by default and idempotent;
  * the intent must be durable (persist) before the first mutation;
  * the LKG identifier changes only on a verified commit.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

SMOKE = Path(__file__).resolve().parents[1] / "smoke"
sys.path.insert(0, str(SMOKE))
sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[3]
        / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
    ),
)

import release  # noqa: E402
from test_release import (  # noqa: E402,F401  (imported for pytest fixtures and helpers)
    SHA,
    V_NEW,
    V_OLD,
    FakeCF,
    LiveCF,
    cfg,
    mk,
    no_toml_placeholders,
    resolved,
    staging_pass,
)

OLD_SHA = "a" * 40
OLDER_SHA = "b" * 40
V_OLDER = "77777777-6666-4555-8444-333333333333"
LIVE_PAGES = {"ie": "dep-greenjobs-ie-latest", "uk": "dep-greenjobs-uk-latest"}
# stage the promote died at -> the targets it had already moved off the LKG
MOVED = {
    "intent": (),
    "migrated": (),
    "worker_promoted": ("worker",),
    "pages_deployed": ("worker", "ie", "uk"),
    "verified": ("worker", "ie", "uk"),
}
STAGES = list(MOVED)


class Crash(RuntimeError):
    """An unexpected failure: not a StepError or GateError, so the promote's gate handling does not catch it."""


def ledger_dir(tmp_path: Path) -> Path:
    return tmp_path / "ledger"


def seed_committed_lkg(tmp_path: Path) -> dict:
    """A prior verified commit: production is serving V_OLD (the LKG). The ledger's newest good row is an OLDER
    release (V_OLDER): a recovery that reads the previous ledger entry would restore the wrong target.
    """
    d = ledger_dir(tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    lkg = {
        "env": "production",
        "sha": OLD_SHA,
        "worker_version_id": V_OLD,
        "pages_deployments": dict(LIVE_PAGES),
        "extra_worker_versions": {},
        "run_id": "run-lkg",
    }
    (d / "lkg.json").write_text(json.dumps(lkg), encoding="utf-8")
    older = {
        **release.new_record("production", OLDER_SHA, True),
        "worker_version_id": V_OLDER,
        "smoke": {"status": "pass", "mode": "read_only"},
    }
    release.append_ledger(d, "deploy", older)
    return lkg


def crash_at(rel, stage: str) -> None:
    """Raise an unexpected exception when the promote reaches `stage` (after that stage is written)."""

    def checkpoint(s: str) -> None:
        if s == stage:
            raise Crash(f"injected unexpected failure at stage {stage}")

    rel.checkpoint = checkpoint


def crash_after_command(rel, pred, nth: int = 1) -> None:
    """Raise an unexpected exception right after the nth command matching `pred` has returned."""
    seen = {"n": 0}
    inner = rel.runner

    def runner(argv, env):
        rc, out = inner(argv, env)
        if pred(" ".join(argv)):
            seen["n"] += 1
            if seen["n"] == nth:
                raise Crash("injected crash after command returned")
        return rc, out

    rel.runner = runner


def worker_deploy(line: str) -> bool:
    return "wrangler" in line and " deploy " in f" {line} " and "pages" not in line


def pages_deploy(line: str) -> bool:
    return "deploy_cloudflare.sh" in line


def intent(tmp_path: Path) -> dict | None:
    p = ledger_dir(tmp_path) / "promotion_intent.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def lkg(tmp_path: Path) -> dict:
    return json.loads((ledger_dir(tmp_path) / "lkg.json").read_text(encoding="utf-8"))


def worker_rollbacks(fake: FakeCF) -> list[list[str]]:
    return [c for c in fake.calls if c[4:5] == ["rollback"]]


def pages_rollbacks(fake: FakeCF) -> list[tuple[str, str]]:
    return [c for c in fake.api_calls if c[0] == "POST" and c[1].endswith("/rollback")]


def serving(fake: LiveCF) -> tuple[str, dict]:
    """What production serves now, from the fake Cloudflare's own state."""
    return fake.versions.get("production", V_OLD), {
        s: fake.canonical.get(f"greenjobs-{s}", LIVE_PAGES[s]) for s in LIVE_PAGES
    }


def assert_restored_exact_lkg(fake: LiveCF, moved: tuple[str, ...]) -> None:
    """The LKG serves again, and exactly the targets the promote had moved were rolled back."""
    assert serving(fake) == (V_OLD, LIVE_PAGES), "production does not serve the stored LKG"
    assert [c[5] for c in worker_rollbacks(fake)] == ([V_OLD] if "worker" in moved else [])
    assert pages_rollbacks(fake) == [
        ("POST", f"/pages/projects/greenjobs-{s}/deployments/{LIVE_PAGES[s]}/rollback")
        for s in ("ie", "uk")
        if s in moved
    ]
    assert not any(
        V_OLDER in " ".join(c) for c in fake.calls
    ), "recovery must not touch the older ledger entry"
    assert not any(V_OLDER in p for _, p in fake.api_calls)


# ── A. crash at each critical stage: recovery restores the exact stored LKG ─────────────────────────────


@pytest.mark.parametrize("stage", STAGES)
def test_crash_at_stage_recovers_exact_lkg(stage, cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path, fake=LiveCF())
    crash_at(rel, stage)
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)

    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    out = rel2.recover(execute=True)
    assert out["status"] == "recovered"
    assert_restored_exact_lkg(fake, MOVED[stage])
    assert (
        lkg(tmp_path)["worker_version_id"] == V_OLD
    ), "a recovered crash must not move the LKG"
    assert lkg(tmp_path)["sha"] == OLD_SHA
    assert intent(tmp_path)["stage"] == "recovered"

    # idempotent: a second recover is a no-op and calls nothing
    before = len(fake.calls) + len(fake.api_calls)
    assert rel2.recover(execute=True)["status"] == "nothing_to_recover"
    assert len(fake.calls) + len(fake.api_calls) == before


# ── B/C. the commit boundary ───────────────────────────────────────────────────────────────────────────


def test_crash_after_lkg_written_before_commit_mark_keeps_the_verified_release(
    cfg, tmp_path, no_toml_placeholders
):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    crash_at(rel, "lkg_written")
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)
    assert (
        lkg(tmp_path)["worker_version_id"] == V_NEW
    ), "the LKG is written only after verification"

    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    assert rel2.recover(execute=True)["status"] == "finalized"
    assert worker_rollbacks(fake) == [] and pages_rollbacks(fake) == []
    assert lkg(tmp_path)["worker_version_id"] == V_NEW
    assert intent(tmp_path)["stage"] == "committed"


def test_crash_after_commit_is_not_rolled_back(cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    crash_at(rel, "committed")
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)

    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    assert rel2.recover(execute=True)["status"] == "nothing_to_recover"
    assert worker_rollbacks(fake) == [] and pages_rollbacks(fake) == []
    assert lkg(tmp_path)["worker_version_id"] == V_NEW


def test_successful_promote_commits_the_lkg(cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    rel, _ = mk(resolved(cfg), "production", tmp_path)
    assert rel.promote(staging_pass(), allow_destructive=True)["status"] == "deployed"
    assert lkg(tmp_path)["sha"] == SHA
    assert lkg(tmp_path)["worker_version_id"] == V_NEW
    assert intent(tmp_path)["stage"] == "committed"


# ── D/E. crashes inside a step, after the command took effect but before it was recorded ──────────────


def test_crash_after_unrecorded_worker_deploy_recovers_exact_lkg(
    cfg, tmp_path, no_toml_placeholders
):
    """The Worker went live at V_NEW, then the process died before deploy_worker recorded it."""
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path, fake=LiveCF())
    crash_after_command(rel, worker_deploy)
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)
    assert any(
        worker_deploy(" ".join(c)) for c in fake.calls
    ), "the Worker deploy must have run"

    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    assert rel2.recover(execute=True)["status"] == "recovered"
    assert_restored_exact_lkg(fake, ("worker",))


def test_crash_mid_pages_deploy_recovers_both_sites(
    cfg, tmp_path, no_toml_placeholders
):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path, fake=LiveCF())
    crash_after_command(rel, pages_deploy, nth=1)
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)

    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    assert rel2.recover(execute=True)["status"] == "recovered"
    assert_restored_exact_lkg(fake, ("worker", "ie"))


# ── recover leaves alone what already serves the LKG (28 Dec 2026) ─────────────────────────────────────


def crashed(cfg, tmp_path, stage):
    """A promote that died at `stage`; returns a fresh release on the same ledger and the same fake Cloudflare."""
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path, fake=LiveCF())
    crash_at(rel, stage)
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)
    return mk(resolved(cfg), "production", tmp_path, fake=fake)


@pytest.mark.parametrize("stage", ["intent", "migrated"])
def test_recover_rolls_nothing_back_when_the_lkg_already_serves(
    stage, cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, fake = crashed(cfg, tmp_path, stage)
    n = len(fake.api_calls)
    out = rel.recover(execute=True)
    assert out["status"] == "recovered" and intent(tmp_path)["stage"] == "recovered"
    assert worker_rollbacks(fake) == [] and pages_rollbacks(fake) == []
    assert out["record"]["rollback"]["done"] == []
    assert out["record"]["rollback"]["already_serving"] == ["worker", "pages:ie", "pages:uk"]
    assert capsys.readouterr().out.count("already serving") == 3
    # the proof ran after the skip: each site is read once to decide and once more to verify
    reads = [p for m, p in fake.api_calls[n:] if m == "GET"]
    assert sorted(reads) == sorted(["/pages/projects/greenjobs-ie", "/pages/projects/greenjobs-uk"] * 2)
    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    rel2.refuse_if_incomplete()  # the next promote is no longer refused


def test_recover_rolls_back_only_the_site_that_moved(cfg, tmp_path, no_toml_placeholders):
    rel, fake = crashed(cfg, tmp_path, "migrated")
    fake.canonical["greenjobs-uk"] = "dep-greenjobs-uk-new"
    out = rel.recover(execute=True)
    assert_restored_exact_lkg(fake, ("uk",))
    assert out["record"]["rollback"]["done"] == ["pages:uk"]
    assert intent(tmp_path)["stage"] == "recovered"


@pytest.mark.parametrize("how", ["unreadable", "empty"])
def test_recover_rolls_back_a_target_whose_serving_version_cannot_be_read(
    how, cfg, tmp_path, no_toml_placeholders
):
    rel, fake = crashed(cfg, tmp_path, "verified")
    getattr(fake, how).update({"production", "greenjobs-ie"})
    out = rel.recover(execute=True)
    assert_restored_exact_lkg(fake, ("worker", "ie", "uk"))
    assert out["record"]["rollback"]["already_serving"] == []


def test_a_skipped_site_that_fails_the_final_check_keeps_the_intent_open(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = crashed(cfg, tmp_path, "migrated")
    inner, reads = rel.api, []

    def api(method, path, *a):
        if method == "GET" and path.endswith("/greenjobs-ie"):
            reads.append(path)
            if len(reads) == 2:
                fake.canonical["greenjobs-ie"] = "dep-greenjobs-ie-other"
        return inner(method, path, *a)

    rel.api = api
    with pytest.raises(release.StepError, match="Pages ie: serving dep-greenjobs-ie-other"):
        rel.recover(execute=True)
    assert intent(tmp_path)["stage"] == "migrated"


def test_the_emergency_rollback_still_rolls_every_target_back(cfg, tmp_path, no_toml_placeholders):
    """Opt-in for recover: the rollback command reads nothing first and skips nothing; it reads once, afterwards."""
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)  # every target already serves the LKG
    rec = release.new_record("production", SHA, True)
    rec["previous"] = {"worker_version_id": V_OLD, "first_deploy": False, "pages_deployments": dict(LIVE_PAGES)}
    out = rel.rollback(rec)
    assert len(worker_rollbacks(fake)) == 1 and len(pages_rollbacks(fake)) == 2
    reads = [i for i, c in enumerate(fake.calls) if "deployments status" in " ".join(c)]
    assert len(reads) == 1 and reads[0] > fake.calls.index(worker_rollbacks(fake)[0])
    assert out["rollback"]["done"] == ["worker", "pages:ie", "pages:uk"] and "already_serving" not in out["rollback"]


@pytest.mark.parametrize("how, message", [("stuck_workers", f"worker: serving {V_NEW} after rollback"),
                                          ("unreadable_after", "worker version after rollback failed")])
def test_a_worker_rollback_that_is_not_proven_keeps_the_intent_open(how, message, cfg, tmp_path, no_toml_placeholders):
    """`wrangler rollback` exiting 0 is no proof. Both sites still go back first, and recover can be run again."""
    rel, fake = crashed(cfg, tmp_path, "verified")
    getattr(fake, how).add("production")
    with pytest.raises(release.StepError, match=re.escape(message)):
        rel.recover(execute=True)
    assert len(pages_rollbacks(fake)) == 2, "the sites are rolled back before the Worker is checked"
    assert intent(tmp_path)["stage"] == "verified"
    getattr(fake, how).clear()
    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake=fake)
    assert rel2.recover(execute=True)["status"] == "recovered"
    assert fake.versions["production"] == V_OLD


# ── F. detection and refusal ────────────────────────────────────────────────────────────────────────────


def test_next_promote_is_refused_until_the_incomplete_deploy_is_recovered(
    cfg, tmp_path, no_toml_placeholders
):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    crash_at(rel, "worker_promoted")
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)
    stage_before = intent(tmp_path)["stage"]

    rel3, fake3 = mk(resolved(cfg), "production", tmp_path)
    with pytest.raises(release.GateError, match="incomplete"):
        rel3.promote(staging_pass(), allow_destructive=True)
    assert fake3.calls == [] and fake3.api_calls == []
    assert (
        intent(tmp_path)["stage"] == stage_before
    ), "the refused promote must not touch the intent"


# ── G. concurrency lock ─────────────────────────────────────────────────────────────────────────────────


def test_concurrent_promote_is_refused_and_writes_nothing(
    cfg, tmp_path, no_toml_placeholders
):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    rival_fake = FakeCF()
    rival, _ = mk(resolved(cfg), "production", tmp_path, fake=rival_fake)
    seen = {}

    def checkpoint(stage: str) -> None:
        if stage == "migrated" and not seen:
            seen["run_id"] = intent(tmp_path)["run_id"]
            with pytest.raises(release.GateError, match="lock"):
                rival.promote(staging_pass(), allow_destructive=True)

    rel.checkpoint = checkpoint
    assert rel.promote(staging_pass(), allow_destructive=True)["status"] == "deployed"
    assert (
        rival_fake.calls == [] and rival_fake.api_calls == []
    ), "the refused rival must call nothing"
    assert (
        intent(tmp_path)["run_id"] == seen["run_id"]
    ), "the rival must not overwrite the first run's intent"


def test_expired_lease_is_taken_over(cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    (ledger_dir(tmp_path) / "promote.lock.json").write_text(
        json.dumps({"owner": "dead-run", "lease_until": 1.0}), encoding="utf-8"
    )
    rel, _ = mk(resolved(cfg), "production", tmp_path)
    assert rel.promote(staging_pass(), allow_destructive=True)["status"] == "deployed"
    assert not (
        ledger_dir(tmp_path) / "promote.lock.json"
    ).exists(), "the lock is released on exit"


# ── I. a refused promote before the intent writes no intent, no LKG, no lock, no mutation ──────────────


@pytest.mark.parametrize(
    "refusal", ["destructive_without_flag", "wrong_sha_staging_record"]
)
def test_refused_promote_before_intent_writes_nothing(
    refusal, cfg, tmp_path, no_toml_placeholders
):
    seed_committed_lkg(tmp_path)
    before = sorted(p.name for p in ledger_dir(tmp_path).iterdir())
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    if refusal == "destructive_without_flag":
        with pytest.raises(release.GateError, match="destructive"):
            rel.promote(staging_pass(), allow_destructive=False)
    else:
        with pytest.raises(release.GateError):
            rel.promote(staging_pass(sha="f" * 40), allow_destructive=True)
    assert intent(tmp_path) is None
    assert lkg(tmp_path)["worker_version_id"] == V_OLD
    assert not (ledger_dir(tmp_path) / "promote.lock.json").exists()
    assert not any(
        "migrations apply" in " ".join(c) or worker_deploy(" ".join(c))
        for c in fake.calls
    ), "no mutation may run"
    assert pages_rollbacks(fake) == []
    after = sorted(p.name for p in ledger_dir(tmp_path).iterdir())
    assert set(after) - set(before) <= {
        "deploy_record.json",
        "summary.md",
        "ledger.jsonl",
    }, "only the audit ledger may change on a refusal"


# ── J. recover is dry-run by default ────────────────────────────────────────────────────────────────────


def test_recover_dry_run_changes_and_calls_nothing(cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    crash_at(rel, "pages_deployed")
    with pytest.raises(Crash):
        rel.promote(staging_pass(), allow_destructive=True)
    stage_before = intent(tmp_path)["stage"]
    files_before = sorted(p.name for p in ledger_dir(tmp_path).iterdir())

    rel2, fake2 = mk(
        resolved(cfg), "production", tmp_path, fake=FakeCF(), execute=False
    )
    out = rel2.recover(execute=False)
    assert out["status"] == "dry_run"
    assert fake2.calls == [] and fake2.api_calls == []
    assert intent(tmp_path)["stage"] == stage_before
    assert sorted(p.name for p in ledger_dir(tmp_path).iterdir()) == files_before


# ── K. durability: the intent must be persisted before the first mutation ──────────────────────────────


def test_intent_not_durable_blocks_every_mutation(cfg, tmp_path, no_toml_placeholders):
    seed_committed_lkg(tmp_path)
    rel, fake = mk(resolved(cfg), "production", tmp_path)

    def persist(name: str) -> None:
        raise release.StepError(f"R2 unreachable while persisting {name}")

    rel.persist = persist
    with pytest.raises(release.StepError, match="persisting"):
        rel.promote(staging_pass(), allow_destructive=True)
    assert not any("migrations apply" in " ".join(c) for c in fake.calls)
    assert not any(worker_deploy(" ".join(c)) for c in fake.calls)
    assert pages_rollbacks(fake) == []


# ── L. no stored LKG: recovery is loud, not a guess ────────────────────────────────────────────────────


def test_recover_without_stored_lkg_is_loud(cfg, tmp_path, no_toml_placeholders):
    d = ledger_dir(tmp_path)
    d.mkdir(parents=True)
    (d / "promotion_intent.json").write_text(
        json.dumps(
            {
                "run_id": "run-x",
                "env": "production",
                "target_sha": SHA,
                "lkg": None,
                "stage": "worker_promoted",
            }
        ),
        encoding="utf-8",
    )
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    with pytest.raises(release.GateError, match="LKG"):
        rel.recover(execute=True)
    assert worker_rollbacks(fake) == [] and pages_rollbacks(fake) == []


def test_r2_persist_pushes_the_file_and_fails_closed(monkeypatch, tmp_path):
    """The production persist hook pushes via release_ledger_r2.py; a failed push stops the mutation (StepError)."""
    calls = []

    class Done:
        def __init__(self, rc):
            self.returncode = rc

    def ok(cmd, **kw):
        calls.append(cmd)
        return Done(0)

    monkeypatch.setattr(release.subprocess, "run", ok)
    release.r2_persist(tmp_path, "production")("promotion_intent.json")
    cmd = calls[0]
    assert (
        cmd[1].endswith("release_ledger_r2.py") and "push" in cmd and "--execute" in cmd
    )
    assert cmd[cmd.index("--names") + 1] == "promotion_intent.json"
    assert cmd[cmd.index("--env") + 1] == "production"

    # a relative ledger dir is resolved against the caller's cwd, not the CLI's cwd (ROOT = main's _gate in CI)
    calls.clear()
    monkeypatch.chdir(tmp_path)
    release.r2_persist(Path(".tmp/ledger"), "production")("lkg.json")
    local = calls[0][calls[0].index("--local-dir") + 1]
    assert local == str((tmp_path / ".tmp/ledger").resolve())

    monkeypatch.setattr(release.subprocess, "run", lambda cmd, **kw: Done(1))
    with pytest.raises(
        release.StepError, match="persisting promotion_intent.json to R2 failed"
    ):
        release.r2_persist(tmp_path, "production")("promotion_intent.json")


def test_cli_recover_dry_run_changes_nothing(
    monkeypatch, cfg, tmp_path, no_toml_placeholders
):
    """`release.py recover` with no --execute: exit 0, no subprocess, the intent and LKG files untouched."""
    d = ledger_dir(tmp_path)
    d.mkdir(parents=True)
    intent_doc = {
        "run_id": "run-cli",
        "env": "production",
        "target_sha": SHA,
        "lkg": {
            "sha": OLD_SHA,
            "worker_version_id": V_OLD,
            "pages_deployments": dict(LIVE_PAGES),
        },
        "stage": "pages_deployed",
    }
    (d / "promotion_intent.json").write_text(json.dumps(intent_doc), encoding="utf-8")
    before = (d / "promotion_intent.json").read_bytes()

    def no_call(*a, **kw):
        raise AssertionError("dry-run recover must not run a subprocess")

    monkeypatch.setattr(release.subprocess, "run", no_call)
    rc = release.main(
        ["recover", "--env", "production", "--sha", SHA, "--ledger-dir", str(d)]
    )
    assert rc == 0
    assert (d / "promotion_intent.json").read_bytes() == before
    assert not (d / "lkg.json").exists() and not (d / "promote.lock.json").exists()
