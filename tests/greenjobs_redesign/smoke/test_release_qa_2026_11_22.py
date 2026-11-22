"""QA 2026-11-22 fixes in deploy/release.py + deploy/rollback.sh: rollback covers every Worker (RB-1, Q-RB-UK),
staging records carry a rollback target (RB-3), summary_md tolerates hand-made records (RB-2), and check-config
requires the shared rate-limit Durable Object in every Worker env (Q-RL).

Run: python3 -m pytest tests/greenjobs_redesign/smoke -q   (offline: fake runner, no Cloudflare)
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from test_release import (
    ROOT,
    SHA,
    V_NEW,
    V_OLD,
    mk,
    no_toml_placeholders,
    resolved,
)  # noqa: F401 (fixture)
import release


@pytest.fixture()
def cfg():
    return release.load_config()


def staging_record_with_uk(prev_uk=V_OLD):
    return {
        **release.new_record("staging", SHA, True),
        "worker_version_id": V_NEW,
        "extra_worker_versions": {"greenjobs-platform-staging-uk": V_NEW},
        "previous": {
            "worker_version_id": V_OLD,
            "pages_deployments": {"ie": "dep-ie-old", "uk": "dep-uk-old"},
            "d1_bookmark": None,
            "extra_worker_versions": {"greenjobs-platform-staging-uk": prev_uk},
        },
    }


def test_rollback_restores_the_uk_staging_worker_too(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "staging", tmp_path)
    rec = rel.rollback(staging_record_with_uk())
    rolls = [c for c in fake.calls if c[4:5] == ["rollback"]]
    assert [c[5] for c in rolls] == [V_OLD, V_OLD]
    assert rolls[0][-2:] == ["--env", "staging"] and rolls[1][-2:] == [
        "--env",
        "staging-uk",
    ]
    assert rec["rollback"]["done"] == [
        "worker",
        "worker:greenjobs-platform-staging-uk",
        "pages:ie",
        "pages:uk",
    ]
    assert rec["status"] == "rolled_back"


def test_rollback_refuses_when_the_uk_worker_target_is_missing(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "staging", tmp_path)
    with pytest.raises(release.GateError, match="rollback target missing"):
        rel.rollback(staging_record_with_uk(prev_uk=None))
    assert fake.calls == [] and fake.api_calls == []


def test_rollback_dry_run_prints_every_worker(cfg, tmp_path, capsys):
    rel, fake = mk(cfg, "staging", tmp_path, execute=False)
    rel.rollback(staging_record_with_uk())
    out = capsys.readouterr().out
    assert (
        fake.calls == []
        and "--env staging-uk" in out
        and out.count(f"rollback {V_OLD}") == 2
    )


def test_rollback_sh_dry_run_covers_both_workers_and_both_pages_projects(tmp_path):
    """deploy/rollback.sh end to end (dry run: prints the commands, calls nothing)."""
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps(staging_record_with_uk()), encoding="utf-8")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("CLOUDFLARE_") and k != "GREENJOBS_RELEASE_TARGET"
    }
    env["GREENJOBS_LEDGER_DIR"] = str(tmp_path / "ledger")
    script = (
        ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh"
    )
    p = subprocess.run(
        ["bash", str(script), "--env", "staging", "--record", str(rec)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=ROOT,
        timeout=120,
    )
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
    assert p.stdout.count(f"rollback {V_OLD}") == 2 and "--env staging-uk" in p.stdout
    assert (
        "/pages/projects/greenjobs-stg-ie/deployments/dep-ie-old/rollback" in p.stdout
    )
    assert (
        "/pages/projects/greenjobs-stg-uk/deployments/dep-uk-old/rollback" in p.stdout
    )
    assert release.read_ledger(tmp_path / "ledger")[-1]["status"] == "rollback_planned"


def test_summary_md_tolerates_a_hand_made_record():
    md = release.summary_md(
        {"env": "staging", "sha": SHA, "executed": True, "status": "x"}
    )
    assert "| smoke | not_run |" in md and "| started / finished | - / - |" in md


def test_u_e3_resend_senders_only_on_the_send_subdomain(cfg, tmp_path):
    ok = {
        "MAIL_FROM": "GreenJobs <applications@send.greenjobs.ie>",
        "LIST_FROM_IE": "",
        "LIST_FROM_UK": "a@send.greenjobs.co.uk",
    }
    assert release.sender_problems(ok, "production") == []
    for bad in (
        "GreenJobs <alerts@mail.greenjobs.ie>",
        "x@mail.greenjobs.co.uk",
        "x@greenjobs.ie",
        "x@webmail.greenjobs.ie",
        "nonsense",
    ):
        assert release.sender_problems({"LIST_FROM_UK": bad}, "production"), bad
    src = (ROOT / cfg["worker_dir"] / "wrangler.toml").read_text(encoding="utf-8")
    assert "@mail.greenjobs" not in src
    p = tmp_path / "w.toml"
    p.write_text(
        src.replace(
            'LIST_FROM_IE = ""',
            'LIST_FROM_IE = "GreenJobs.ie <alerts@mail.greenjobs.ie>"',
        ),
        encoding="utf-8",
    )
    assert any("UID E3" in x for x in release.check_wrangler_toml(cfg, "production", p))
    runbook = (
        ROOT / "deliverables/greenjobs_migration_2026-11-06/build/CUTOVER_RUNBOOK.md"
    ).read_text(encoding="utf-8")
    assert "`send.greenjobs.ie` / `send.greenjobs.co.uk`" in runbook
    assert "sender subdomain such as\n      `mail.greenjobs.ie`" not in runbook
    envs = (
        ROOT
        / "execution/gtm_client_workflows/greenjobs_redesign/deploy/ENVIRONMENTS.md"
    ).read_text(encoding="utf-8")
    assert "send.greenjobs.ie" in envs and "send.greenjobs.co.uk" in envs


@pytest.mark.parametrize("env", ["staging", "production"])
def test_check_config_requires_the_shared_rate_counter(cfg, tmp_path, env):
    src = (ROOT / cfg["worker_dir"] / "wrangler.toml").read_text(encoding="utf-8")
    wenvs = [
        cfg["envs"][env]["wrangler_env"],
        *(x["wrangler_env"] for x in cfg["envs"][env].get("extra_workers") or []),
    ]
    data = release.tomllib.loads(src)
    for w in wenvs:
        assert release.rate_counter_problems(data["env"][w], w) == []
        head = f'[[env.{w}.durable_objects.bindings]]\nname = "RATE_COUNTER"'
        assert head in src
        p = tmp_path / f"{w}.toml"
        p.write_text(
            src.replace(head, f'[[env.{w}.durable_objects.bindings]]\nname = "OTHER"'),
            encoding="utf-8",
        )
        assert any(
            "RATE_COUNTER" in x for x in release.check_wrangler_toml(cfg, env, p)
        ), w
        mig = f'[[env.{w}.migrations]]\ntag = "v1-rate-counter"\nnew_sqlite_classes = ["RateCounter"]'
        assert mig in src
        p.write_text(src.replace(mig, ""), encoding="utf-8")
        assert any(
            "migrations must declare RateCounter" in x
            for x in release.check_wrangler_toml(cfg, env, p)
        ), w
