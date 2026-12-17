"""First production deploy (no previous Worker), `release.py unroute`, and `check-config --golive` (28 Nov).

Run: python3 -m pytest tests/greenjobs_redesign/smoke -q
Offline: wrangler goes to a fake runner, the Cloudflare API to a fake.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402
from test_release import (
    SHA,
    V_NEW,
    FakeCF,
    cfg,
    deployed_record,
    mk,
    no_toml_placeholders,
    resolved,
    seed_stored_lkg,
    staging_pass,
)  # noqa: E402,F401

RELEASE = ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py"
ROLLBACK_SH = (
    ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh"
)
TOML = (
    ROOT
    / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml"
)

# What wrangler 4 prints when the script does not exist (Cloudflare API error 10007).
NOT_FOUND = (
    "✘ [ERROR] A request to the Cloudflare API (/accounts/acct-test/workers/scripts/greenjobs-platform/deployments) failed.\n\n"
    "  This Worker does not exist on your account. [code: 10007]\n\n"
    "  If you think this is a bug, please open an issue at: https://github.com/cloudflare/workers-sdk/issues/new/choose\n"
)
AUTH_FAIL = (
    "✘ [ERROR] A request to the Cloudflare API (/accounts/acct-test/workers/scripts/greenjobs-platform/deployments) failed.\n\n"
    "  Authentication error [code: 10000]\n"
)


class FirstDeployCF(FakeCF):
    """The Worker was never deployed: `deployments status` fails with `status_out`."""

    def __init__(self, status_out=NOT_FOUND, **kw):
        super().__init__(**kw)
        self.status_out = status_out

    def runner(self, argv, env):
        if "deployments status" in " ".join(argv):
            self.calls.append(argv)
            return 1, self.status_out
        return super().runner(argv, env)


# ── 1. first deploy ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "out",
    [
        NOT_FOUND,
        "X [ERROR] This Worker does not exist on your account.",
        '{"errors":[{"code":10007,"message":"workers.api.error.script_not_found"}]}',
        "[code: 10007]",
    ],
)
def test_worker_not_found_matches_wranglers_real_strings(out):
    assert release.worker_not_found(out)


@pytest.mark.parametrize(
    "out",
    [
        AUTH_FAIL,
        NOT_FOUND
        + "\n  Authentication error [code: 10000]\n",  # not-found AND another error: not a clean first deploy
        "fetch failed",
        "",
        "Worker not found in your config file",
        "[code: 100070]",
    ],
)
def test_worker_not_found_refuses_other_failures(out):
    assert not release.worker_not_found(out)


def test_first_promote_records_first_deploy_and_deploys(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path, FirstDeployCF(pending=""))
    seed_stored_lkg(rel, fake)
    rec = rel.promote(staging_pass(), allow_destructive=False)
    assert rec["status"] == "deployed" and rec["worker_version_id"] == V_NEW
    assert rec["previous"]["worker_version_id"] is None
    assert rec["previous"]["first_deploy"] is True
    assert any(" deploy " in f" {' '.join(c)} " for c in fake.calls)


def test_promote_with_an_existing_worker_is_not_first_deploy(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path, FakeCF(pending=""))
    seed_stored_lkg(rel, fake)
    rec = rel.promote(staging_pass(), allow_destructive=False)
    assert (
        rec["previous"]["first_deploy"] is False
        and rec["previous"]["worker_version_id"]
    )


def test_promote_other_status_failure_still_stops(cfg, tmp_path, no_toml_placeholders):
    rel, fake = mk(
        resolved(cfg),
        "production",
        tmp_path,
        FirstDeployCF(status_out=AUTH_FAIL, pending=""),
    )
    with pytest.raises(release.StepError, match="record previous Worker version"):
        rel.promote(staging_pass(), allow_destructive=False)
    assert not any(" deploy " in f" {' '.join(c)} " for c in fake.calls)
    assert release.read_ledger(tmp_path / "ledger")[-1]["status"] == "failed"


def test_rollback_of_a_first_deploy_points_to_unroute(
    cfg, tmp_path, no_toml_placeholders
):
    rel, fake = mk(resolved(cfg), "production", tmp_path)
    rec = deployed_record()
    rec["previous"].update(worker_version_id=None, first_deploy=True)
    with pytest.raises(release.GateError, match="unroute"):
        rel.rollback(rec)
    assert fake.calls == [] and fake.api_calls == []
    assert (
        "first_deploy"
        in release.read_ledger(tmp_path / "ledger")[-1]["rollback"]["reason"]
    )


# ── 2. unroute ──────────────────────────────────────────────────────────────


class ZoneCF(FakeCF):
    """Zone + Worker-routes API: each zone holds our routes plus one route of another script."""

    def __init__(self, account="acct-test", paginated=False, **kw):
        super().__init__(**kw)
        self.account, self.paginated = account, paginated
        data = release.tomllib.loads(TOML.read_text(encoding="utf-8"))
        self.routes = {z: [] for z in ("greenjobs.ie", "greenjobs.co.uk")}
        for i, r in enumerate(data["env"]["production"]["routes"]):
            self.routes[r["zone_name"]].append(
                {"id": f"r{i}", "pattern": r["pattern"], "script": "greenjobs-platform"}
            )
        for z in self.routes:
            self.routes[z].append(
                {"id": f"other-{z}", "pattern": f"blog.{z}/*", "script": "someone-else"}
            )

    def api(self, method, path, token, account, body=None):
        assert token == "tok-test" and account == "acct-test"
        self.api_calls.append((method, path))
        if path.startswith("/zones?name="):
            z = path.split("=", 1)[1]
            return {
                "success": True,
                "result": [
                    {"id": f"zid-{z}", "name": z, "account": {"id": self.account}}
                ],
            }
        zone = path.split("/")[2].removeprefix("zid-")
        if method == "GET":
            info = {"page": 1, "total_pages": 2} if self.paginated else {}
            return {
                "success": True,
                "result": list(self.routes[zone]),
                "result_info": info,
            }
        rid = path.rsplit("/", 1)[1]
        self.routes[zone] = [r for r in self.routes[zone] if r["id"] != rid]
        return {"success": True, "result": {"id": rid}}


def test_unroute_removes_only_our_routes_on_both_zones_and_is_idempotent(
    cfg, tmp_path, no_toml_placeholders
):
    fake = ZoneCF()
    n_ours = sum(
        1
        for z in fake.routes.values()
        for r in z
        if r["script"] == "greenjobs-platform"
    )
    rel, _ = mk(resolved(cfg), "production", tmp_path, fake)
    rec = deployed_record()
    rec["previous"].update(worker_version_id=None, first_deploy=True)
    out = rel.unroute(rec)
    # 62 = 38 + 20 (P0 9 Dec: /{ed}/employers/* and the 4 landing routes per edition, www + apex)
    #      + 4 (10 Dec logo upload: /assets/logos/r2/* per edition, www + apex)
    # 66 = 62 + 4 (11 Dec live job counter: /{ed}/* per edition, www + apex)
    # 68 = 66 + 2 (14 Dec P0 sign-in 405 containment: www.greenjobs.ie/uk/* and www.greenjobs.co.uk/ie/*, www only)
    assert (
        out["status"] == "unrouted" and len(out["unroute"]["removed"]) == n_ours == 68
    )
    assert out["unroute"]["zones"] == ["greenjobs.co.uk", "greenjobs.ie"]
    assert all(
        len(v) == 1 and v[0]["script"] == "someone-else" for v in fake.routes.values()
    )
    assert not any(m == "DELETE" and "other-" in p for m, p in fake.api_calls)
    assert fake.calls == [], "no wrangler command: the Worker itself is untouched"
    assert (
        out["sha"] == SHA
        and release.read_ledger(tmp_path / "ledger")[-1]["event"] == "unroute"
    )
    # re-run: nothing left to remove, no DELETE
    rel2, _ = mk(resolved(cfg), "production", tmp_path, fake)
    before = len(fake.api_calls)
    again = rel2.unroute(None)
    assert again["unroute"]["removed"] == []
    assert not any(m == "DELETE" for m, _ in fake.api_calls[before:])
    # an unrouted deploy is never "last good"
    assert (
        release.last_good([{**out, "smoke": {"status": "pass"}}], "production") is None
    )


def test_unroute_refuses_a_zone_in_another_account(cfg, tmp_path, no_toml_placeholders):
    fake = ZoneCF(account="someone-elses-account")
    rel, _ = mk(resolved(cfg), "production", tmp_path, fake)
    with pytest.raises(
        release.GateError, match="not in the configured production account"
    ):
        rel.unroute(None)
    assert not any(m == "DELETE" for m, _ in fake.api_calls)
    assert release.read_ledger(tmp_path / "ledger")[-1]["status"] == "unroute_failed"


def test_unroute_refuses_a_paginated_route_list(cfg, tmp_path, no_toml_placeholders):
    fake = ZoneCF(paginated=True)
    rel, _ = mk(resolved(cfg), "production", tmp_path, fake)
    with pytest.raises(release.StepError, match="paginated"):
        rel.unroute(None)
    assert not any(m == "DELETE" for m, _ in fake.api_calls)


def test_unroute_dry_run_calls_nothing_and_names_the_api(cfg, tmp_path, capsys):
    fake = ZoneCF()
    rel, _ = mk(cfg, "production", tmp_path, fake, execute=False)
    rec = rel.unroute(None)
    out = capsys.readouterr().out
    assert fake.api_calls == [] and rec["status"] == "unroute_planned"
    assert "https://api.cloudflare.com/client/v4/zones?name=greenjobs.ie" in out
    assert "/workers/routes" in out and "tok-test" not in out


def test_unroute_refuses_staging(cfg, tmp_path):
    rel, fake = mk(cfg, "staging", tmp_path, ZoneCF())
    with pytest.raises(release.GateError, match="production only"):
        rel.unroute(None)
    assert fake.api_calls == []


def test_api_url_zone_paths_are_not_account_scoped():
    assert release.api_url("/zones?name=x", "a") == f"{release.CF_API}/zones?name=x"
    assert (
        release.api_url("/pages/projects/p", "a")
        == f"{release.CF_API}/accounts/a/pages/projects/p"
    )


def _run(cmd, **kw):
    return subprocess.run(
        cmd, cwd=ROOT, capture_output=True, text=True, check=False, **kw
    )


def test_rollback_sh_dispatches_a_first_deploy_record_to_unroute(tmp_path):
    rec = deployed_record()
    rec["previous"].update(worker_version_id=None, first_deploy=True)
    p = tmp_path / "deploy_record.json"
    p.write_text(json.dumps(rec), encoding="utf-8")
    env = {
        "PATH": "/usr/bin:/bin",
        "GREENJOBS_LEDGER_DIR": str(tmp_path / "ledger"),
        "HOME": str(tmp_path),
    }
    r = _run(["bash", str(ROLLBACK_SH), "--record", str(p)], env=env)
    assert r.returncode == 0, r.stderr
    assert (
        "first deploy" in r.stdout
        and "workers/routes" in r.stdout
        and "DRY RUN" in r.stdout
    )
    assert "rollback " not in r.stdout.split("first deploy", 1)[1].split("\n", 1)[0]


def test_rollback_sh_keeps_rolling_back_a_normal_record(tmp_path):
    p = tmp_path / "deploy_record.json"
    p.write_text(json.dumps(deployed_record()), encoding="utf-8")
    env = {
        "PATH": "/usr/bin:/bin",
        "GREENJOBS_LEDGER_DIR": str(tmp_path / "ledger"),
        "HOME": str(tmp_path),
    }
    r = _run(["bash", str(ROLLBACK_SH), "--record", str(p)], env=env)
    assert r.returncode == 0, r.stderr
    assert "Worker rollback" in r.stdout and "workers/routes" not in r.stdout


# ── 3. check-config --golive ────────────────────────────────────────────────


def _golive_toml(tmp_path, **over):
    src = TOML.read_text(encoding="utf-8")
    head, sec = src.split("[env.production.vars]", 1)
    body, tail = sec.split("\n[", 1)
    lines = body.split("\n")
    for k, v in over.items():
        lines = [
            f'{k} = "{v}"' if ln.split("=", 1)[0].strip() == k else ln for ln in lines
        ]
    p = tmp_path / "wrangler.toml"
    p.write_text(
        head + "[env.production.vars]" + "\n".join(lines) + "\n[" + tail,
        encoding="utf-8",
    )
    return p


READY = {
    "MAIL_PROVIDER": "resend",
    "DRY_RUN": "0",
    "LIVE_CONFIRM": "send-applications",
    "APPLY_INBOX_IE": "jobs@greenjobs.ie",
    "APPLY_INBOX_UK": "jobs@greenjobs.co.uk",
    "STAFF_EMAILS": "staff@greenjobs.ie",
    "ACCESS_AUD": "aud-test",
    "LIST_MAIL_PROVIDER": "resend",
    "LIST_FROM_IE": "GreenJobs <alerts@alerts.greenjobs.ie>",
    "LIST_FROM_UK": "GreenJobs <alerts@alerts.greenjobs.co.uk>",
}


def test_golive_passes_once_every_live_value_is_set(cfg, tmp_path):
    assert release.golive_problems(cfg, _golive_toml(tmp_path, **READY)) == []


@pytest.mark.parametrize("key", [*release.GOLIVE_REQUIRED_VARS])
def test_golive_refuses_each_empty_value(cfg, tmp_path, key):
    probs = release.golive_problems(cfg, _golive_toml(tmp_path, **{**READY, key: ""}))
    assert any(f"vars.{key} is empty" in x for x in probs), probs


def test_golive_refuses_mail_provider_none_and_the_repo_today(cfg, tmp_path):
    probs = release.golive_problems(
        cfg, _golive_toml(tmp_path, **{**READY, "MAIL_PROVIDER": "none"})
    )
    assert any('MAIL_PROVIDER is "none"' in x for x in probs)
    today = release.golive_problems(
        cfg
    )  # 30 Nov pm: Zero Trust live (ops/access_setup.py), every value set; commit B flips MAIL_PROVIDER and (1 Dec,
    # alerts live) LIST_MAIL_PROVIDER + LIST_FROM_* on alerts.*
    # 3 Dec switch done: the toml equals the live Worker (DRY_RUN 0, resend), so go-live reports nothing
    assert today == [], today


@pytest.mark.parametrize(
    "key,bad", [("DRY_RUN", "1"), ("DRY_RUN", ""), ("LIVE_CONFIRM", ""), ("LIVE_CONFIRM", "yes")]
)
def test_golive_refuses_b_that_would_still_send_dry(cfg, tmp_path, key, bad):
    # floor walk 1 Dec: B with MAIL_PROVIDER "resend" but DRY_RUN left "1" passed --golive and would ship dry mail
    probs = release.golive_problems(cfg, _golive_toml(tmp_path, **{**READY, key: bad}))
    assert any(f"vars.{key} must be" in x for x in probs), probs


def test_golive_cli_fails_a_b_with_dry_run_1(tmp_path):
    p = _golive_toml(tmp_path, **{**READY, "DRY_RUN": "1"})
    r = _run([sys.executable, "-c", (
        "import sys; sys.path.insert(0, %r); import release; from pathlib import Path; "
        "p = release.golive_problems(release.load_config(), Path(%r)); print(p); sys.exit(2 if p else 0)"
    ) % (str(RELEASE.parent), str(p))])
    assert r.returncode == 2 and 'DRY_RUN must be "0"' in r.stdout, r.stdout + r.stderr


def test_golive_alerts_need_the_list_stream_on_alerts_domains(cfg, tmp_path):
    probs = release.golive_problems(cfg, _golive_toml(tmp_path, **{**READY, "LIST_MAIL_PROVIDER": "none"}))
    assert any('LIST_MAIL_PROVIDER must be "resend"' in x for x in probs), probs
    probs = release.golive_problems(
        cfg, _golive_toml(tmp_path, **{**READY, "LIST_FROM_IE": "GreenJobs <no-reply@send.greenjobs.ie>"})
    )
    assert any("LIST_FROM_IE must send from alerts.greenjobs" in x for x in probs), probs
    # alerts off: the list stream is not required
    off = {**READY, "ALERTS_ENABLED": "0", "LIST_MAIL_PROVIDER": "none"}
    assert release.golive_list_stream_problems(off, "production") == []


def test_quota_shared_by_both_streams():
    assert release.quota_problems({"MAIL_DAILY_CAP": "1300", "LIST_MAIL_DAILY_CAP": "300"}, "production") == []
    assert release.quota_problems({"MAIL_DAILY_CAP": "1600", "LIST_MAIL_DAILY_CAP": "100"}, "production")


def test_golive_cli_exit_codes_and_plain_check_unchanged():
    r = _run([sys.executable, str(RELEASE), "check-config", "--golive"])
    assert r.returncode == 0, r.stdout  # post-switch toml = deployed production Worker (6 Dec parity)
    plain = _run([sys.executable, str(RELEASE), "check-config"])
    assert (
        plain.returncode == 0
        and "production: ok" in plain.stdout
        and "go-live" not in plain.stdout
    )
    st = _run(
        [sys.executable, str(RELEASE), "check-config", "--golive", "--env", "staging"]
    )
    assert st.returncode == 2


# ── 4. production senders + mail cap ───────────────────────────────────────


def test_production_senders_and_cap(cfg):
    v = release.tomllib.loads(TOML.read_text(encoding="utf-8"))["env"]["production"][
        "vars"
    ]
    assert v["MAIL_PROVIDER"] == "resend" and v["DRY_RUN"] == "0"  # live since the 3 Dec switch (= deployed Worker)
    assert v["MAIL_FROM_IE"] == v["MAIL_FROM"] == "GreenJobs <no-reply@send.greenjobs.ie>"
    assert v["MAIL_FROM_UK"] == "GreenJobs <no-reply@send.greenjobs.co.uk>"
    # list stream on alerts.* (1 Dec, live; = deployed Worker)
    assert v["LIST_FROM_IE"] == "GreenJobs <alerts@alerts.greenjobs.ie>"
    assert v["LIST_FROM_UK"] == "GreenJobs <alerts@alerts.greenjobs.co.uk>"
    # one Resend Pro team, both streams (1 Dec): 31 x (transactional + list) <= 50,000/month
    assert 31 * (int(v["MAIL_DAILY_CAP"]) + int(v["LIST_MAIL_DAILY_CAP"])) <= 50_000
    tx, ops, app = int(v["MAIL_DAILY_CAP"]), int(v["OPS_ALERT_MAIL_RESERVE"]), int(v["APPLY_MAIL_RESERVE"])
    assert (
        ops == 50 and tx - ops >= 10 * 46
    ), "applications line >= 10x the busiest real day (46, 12 Jan 2026)"
    assert (
        app >= 2 * 46
    ), "the application reserve alone covers twice the busiest real day"
    assert release.sender_problems(v, "production") == []


def test_list_stream_on_send_domain_is_refused_once_it_can_send():
    v = {
        "MAIL_FROM": "a@send.greenjobs.ie",
        "MAIL_FROM_UK": "a@send.greenjobs.co.uk",
        "LIST_FROM_IE": "b@send.greenjobs.ie",
        "LIST_FROM_UK": "b@send.greenjobs.co.uk",
        "MAIL_PROVIDER": "resend",
        "LIST_MAIL_PROVIDER": "none",
    }
    assert release.sender_problems(v, "production") == []
    probs = release.sender_problems({**v, "LIST_MAIL_PROVIDER": "resend"}, "production")
    assert sum("fix 11" in x for x in probs) == 2, probs
    assert release.sender_problems(
        {**v, "LIST_MAIL_PROVIDER": ""}, "production"
    ), "empty list provider follows MAIL_PROVIDER"
    assert release.sender_problems(
        {"MAIL_FROM_UK": "x@mail.greenjobs.co.uk"}, "production"
    )
    assert release.sender_problems(
        {"MAIL_FROM_IE": "x@alerts.greenjobs.ie"}, "production"
    ), "transactional: send.* only"


def test_golive_refuses_empty_alert_senders():
    """Round-2 audit 1 Dec: ALERTS_ENABLED with an empty LIST_FROM_* must not pass go-live (list mail from '')."""
    v = {"ALERTS_ENABLED": "1", "LIST_MAIL_PROVIDER": "resend", "LIST_FROM_IE": "", "LIST_FROM_UK": ""}
    out = release.golive_list_stream_problems(v, "production")
    assert any("LIST_FROM_IE" in p for p in out) and any("LIST_FROM_UK" in p for p in out)
