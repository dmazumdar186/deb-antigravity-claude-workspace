"""Offline tests for staging-gj: the staging target in GreenJobs' OWN Cloudflare account (2026-11-30).

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_staging_gj.py -q
Covers: check-config pins (no Access => every ACCESS_* var empty, no smoke hook, full_no_access smoke), the account
pin, the staging-kind gates (stage / seed accept staging-gj), the smoke's no-access mode (admin write flow SKIPPED,
admin fail-closed probes required; an admin host that answers 2xx fails), and promote's explicit
--accept-no-access-staging. No network.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
sys.path.insert(0, str(HERE))
import release  # noqa: E402
import smoke  # noqa: E402
import test_smoke_client as tsc  # noqa: E402  (the in-process platform mock)
from test_release import V_OLD, FakeCF, deployed_record, mk  # noqa: E402

SHA = tsc.SHA
GJ = "staging-gj"
GJ_ACCOUNT = "6b0991735e0b119bf486ac8a99291402"
TOML = (
    ROOT
    / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml"
)


@pytest.fixture()
def cfg():
    return release.load_config()


@pytest.fixture(autouse=True)
def fake_browser(monkeypatch):
    monkeypatch.setattr(smoke, "node_browser_runner", tsc.FakeBrowser())


def section_edit(tmp_path, section, old, new):
    src = TOML.read_text(encoding="utf-8")
    start = src.index(f"[env.{section}.vars]")
    end = src.index("[env.", start + 10)
    body = src[start:end]
    assert old in body, old
    p = tmp_path / "wrangler.toml"
    p.write_text(src[:start] + body.replace(old, new, 1) + src[end:], encoding="utf-8")
    return p


# ── config ──────────────────────────────────────────────────────────────────


def test_both_staging_targets_and_production_pass_check_config(cfg):
    for env in ("staging", GJ, "production"):
        assert release.check_wrangler_toml(cfg, env) == [], env
    assert release.staging_envs(cfg) == ["staging", GJ]
    assert release.env_kind(cfg["envs"][GJ], GJ) == "staging"


def test_staging_gj_is_in_greenjobs_account_and_never_names_production_resources(cfg):
    gj, prod = cfg["envs"][GJ], cfg["envs"]["production"]
    assert gj["account_id"] == GJ_ACCOUNT
    # 6 Dec: board_service_token = the board-host Access app + the staging smoke service token; full smoke
    assert gj["access"] == "board_service_token" and gj["smoke_mode"] == "full"
    assert gj["require_dry_run"] and not gj["robots_index"] and gj["analytics"] == "off"
    names = {
        gj["worker"],
        gj["d1"],
        *gj["pages"].values(),
        *(x["worker"] for x in gj["extra_workers"]),
    }
    assert not names & {prod["worker"], prod["d1"], *prod["pages"].values()}
    for url in (*gj["worker_urls"].values(), *gj["board_urls"].values()):
        host = urlsplit(url).hostname
        assert host.endswith(".greenjobs.workers.dev") or host.endswith(
            ".pages.dev"
        ), url  # no route, no zone
    # the ProdCraft staging target is unchanged
    assert cfg["envs"]["staging"]["worker_urls"]["ie"].endswith(
        ".debanjan186.workers.dev"
    )
    assert cfg["envs"]["staging"]["smoke_mode"] == "full"


@pytest.mark.parametrize(
    "section,old,new,needle",
    [
        (
            GJ,
            'ACCESS_TEAM_DOMAIN = "misty-sea-a24f.cloudflareaccess.com"',
            'ACCESS_TEAM_DOMAIN = ""',
            "ACCESS_TEAM_DOMAIN must be set",
        ),
        (GJ, 'ACCESS_AUD = "7b57bd9b8c076b5474874b7537358ae3709092314b9947c97c543012c8fe5e55"', 'ACCESS_AUD = ""', "ACCESS_AUD must be set"),
        (
            GJ,
            'ACCESS_SERVICE_TOKEN_IDS = "77fce93529c875b10d5f39cbc79dcaa9.access"',
            'ACCESS_SERVICE_TOKEN_IDS = ""',
            "ACCESS_SERVICE_TOKEN_IDS must hold exactly",
        ),
        (
            "staging-gj-uk",
            'ACCESS_SERVICE_TOKEN_IDS = "77fce93529c875b10d5f39cbc79dcaa9.access"',
            'ACCESS_SERVICE_TOKEN_IDS = "a.access,b.access"',
            "ACCESS_SERVICE_TOKEN_IDS must hold exactly",
        ),
        (
            GJ,
            'STAFF_EMAILS = "accounts@gaiatalent.com,debanjan@prodcraft.fyi,diana@greenjobs.ie,keith@gaiatalent.com,rashieda.ely@greenjobs.ie,rashieda@greenjobs.ie"',
            'STAFF_EMAILS = ""',
            "STAFF_EMAILS must be set",
        ),
        (GJ, 'DRY_RUN = "1"', 'DRY_RUN = "0"', "DRY_RUN"),
        (GJ, 'MAIL_PROVIDER = "none"', 'MAIL_PROVIDER = "resend"', "MAIL_PROVIDER"),
        (
            "staging-gj-uk",
            'ACCESS_TEAM_DOMAIN = "misty-sea-a24f.cloudflareaccess.com"',
            'ACCESS_TEAM_DOMAIN = ""',
            "ACCESS_TEAM_DOMAIN must be set",
        ),
        ("staging-gj-uk", 'DRY_RUN = "1"', 'DRY_RUN = "0"', "DRY_RUN"),
    ],
)
def test_check_config_pins_staging_gj(cfg, tmp_path, section, old, new, needle):
    p = section_edit(tmp_path, section, old, new)
    assert any(needle in x for x in release.check_wrangler_toml(cfg, GJ, p)), needle


def test_access_none_still_pins_every_access_var_empty(cfg, tmp_path):
    c = json.loads(json.dumps(cfg))
    c["envs"][GJ]["access"] = "none"  # the pre-2-Dec contract: the committed values must then be refused
    assert any("ACCESS_AUD must be empty" in x for x in release.check_wrangler_toml(c, GJ))


def test_board_otp_still_refuses_a_service_token_and_the_smoke_hook(cfg):
    c = json.loads(json.dumps(cfg))
    c["envs"][GJ].update(access="board_otp", smoke_mode="full_no_access")  # the 2-6 Dec contract
    probs = release.check_wrangler_toml(c, GJ)
    assert any("ACCESS_SERVICE_TOKEN_IDS must be empty" in x for x in probs)
    assert any("ACCOUNT_DEBUG_HOOK" in x for x in probs)


@pytest.mark.parametrize("edit", [{"kind": "production"}, {"require_dry_run": False}])
def test_board_service_token_is_staging_only(cfg, edit):
    c = json.loads(json.dumps(cfg))
    c["envs"][GJ].update(edit)
    assert any("staging only" in x for x in release.access_problems({}, c["envs"][GJ], GJ))
    c = json.loads(json.dumps(cfg))
    c["envs"]["production"]["access"] = "board_service_token"
    assert any("staging only" in x for x in release.check_wrangler_toml(c, "production"))


def test_check_config_ties_no_access_mode_to_access_none(cfg):
    c = json.loads(json.dumps(cfg))
    c["envs"][GJ]["smoke_mode"] = "full_no_access"
    probs = release.check_wrangler_toml(c, GJ)
    assert any("full_no_access" in x for x in probs) and any('must be "full"' in x for x in probs)
    c = json.loads(json.dumps(cfg))
    c["envs"]["staging"][
        "smoke_mode"
    ] = "full_no_access"  # the ProdCraft target HAS Access: never skip there
    assert any("full_no_access" in x for x in release.check_wrangler_toml(c, "staging"))


# ── release: kind gates + account pin ───────────────────────────────────────


def test_stage_dry_run_on_staging_gj_targets_only_its_own_resources(cfg, tmp_path):
    rel, fake = mk(cfg, GJ, tmp_path, execute=False)
    rec = rel.stage()
    assert rec["env"] == GJ and rec["status"] == "planned"
    text = "\n".join(rel.log)
    assert "--env staging-gj" in text and "--env staging-gj-uk" in text
    assert "greenjobs-gj-stg-ie" in text and "greenjobs-gj-stg-uk" in text
    assert " greenjobs-staging " in text
    for prod in (
        " greenjobs --",
        "greenjobs-ie/",
        "greenjobs-uk/",
        "--env production",
        "--env staging\n",
        "debanjan186",
    ):
        assert prod not in text, prod
    assert fake.calls == []


def test_execute_refuses_another_account(cfg, tmp_path):
    rel, fake = mk(cfg, GJ, tmp_path)  # account env var = "acct-test"
    with pytest.raises(release.GateError, match="pinned"):
        rel.stage()
    assert fake.calls == []


def test_execute_runs_with_the_pinned_account(cfg, tmp_path):
    rel, fake = mk(cfg, GJ, tmp_path, fake=FakeCF(workdir=tmp_path / "work" / GJ))
    rel.environ[cfg["envs"][GJ]["account_id_env"]] = GJ_ACCOUNT
    rel.preflight()  # no GateError: the account matches, no placeholder left


def test_release_target_must_name_staging_gj(cfg, tmp_path):
    rel, _ = mk(cfg, GJ, tmp_path)
    rel.environ["GREENJOBS_RELEASE_TARGET"] = "staging"
    rel.environ[cfg["envs"][GJ]["account_id_env"]] = GJ_ACCOUNT
    with pytest.raises(release.GateError, match="GREENJOBS_RELEASE_TARGET=staging-gj"):
        rel.preflight()


# ── smoke: full_no_access ───────────────────────────────────────────────────


class NoAccessWorker:
    """The platform mock, with the admin surface of a Worker whose ACCESS_* vars are empty (src/auth.js): no
    Cf-Access-Jwt-Assertion -> 401 unauthenticated; any JWT -> 503 auth_unavailable (not_configured). `open_admin`
    simulates the regression this gate exists for: an admin path answering 200."""

    def __init__(self, cfg, clock, open_admin=None):
        mcfg = json.loads(
            json.dumps(cfg)
        )  # the mock redirects workers.dev job pages to envs.staging's boards
        mcfg["envs"]["staging"]["board_urls"] = mcfg["envs"][GJ]["board_urls"]
        self.mock = tsc.MockGreenJobs(mcfg, clock)
        self.open_admin = open_admin
        self.admin_hits = []

    def __call__(self, method, url, headers, body):
        u = urlsplit(url)
        if u.hostname.endswith("workers.dev") and (
            u.path.startswith("/admin") or u.path.startswith("/api/admin")
        ):
            self.admin_hits.append((method, u.path, dict(headers)))
            if self.open_admin and self.open_admin in u.path:
                return tsc.smoke.Resp(200, {}, b'{"jobs":[]}')
            if headers.get("Cf-Access-Jwt-Assertion"):
                return tsc.smoke.Resp(503, {}, b'{"error":"auth_unavailable"}')
            return tsc.smoke.Resp(401, {}, b'{"error":"unauthenticated"}')
        return self.mock(method, url, headers, body)


def otp_cfg(cfg):
    """The board_otp contract (2-6 Dec): no service token, full_no_access. Still supported for an account without one."""
    c = json.loads(json.dumps(cfg))
    c["envs"][GJ].update(access="board_otp", smoke_mode="full_no_access")
    return c


def run_gj(cfg, open_admin=None, secrets=tsc.SECRETS):
    cfg = otp_cfg(cfg)
    clock = tsc.Clock()
    t = NoAccessWorker(cfg, clock, open_admin)
    s = smoke.Smoke(
        cfg,
        GJ,
        "full_no_access",
        SHA,
        transport=t,
        secrets=dict(secrets),
        sleep=clock.sleep,
        clock=clock.now,
    )
    res = s.run()
    return res, {c["name"]: c for c in res["checks"]}, t


def test_no_access_smoke_passes_with_admin_fail_closed_and_write_flow_skipped(cfg):
    res, by, t = run_gj(cfg)
    assert res["status"] == "pass", tsc.failed(res)
    assert res["mode"] == "full_no_access" and res["env"] == GJ
    assert by["write_flow"]["status"] == "skip" and by["write_flow"][
        "detail"
    ].startswith("SKIPPED-no-access")
    probes = [n for n in by if n.startswith("admin_fail_closed[")]
    assert len(probes) == 14  # 7 probes x 2 Worker hosts (incl. the staff-only sign-ups export)
    assert all(by[n]["status"] == "pass" for n in probes)
    # nothing was written: no admin create/close, no account flow
    assert not any(
        n.startswith(("admin_create", "admin_close", "account_")) for n in by
    )
    assert not any(
        m == "POST" and p == "/api/admin/jobs" and h.get("Idempotency-Key")
        for m, p, h in t.admin_hits
    )
    # the real (other account's) service token is never sent to the no-Access host
    assert all(
        h.get("CF-Access-Client-Secret") != tsc.SECRETS["access_client_secret"]
        for _, _, h in t.admin_hits
    )
    # the rest of the full suite still ran
    for n in (
        "health[ie]",
        "health[uk]",
        "stats_parity[ie]",
        "redirects[uk]",
        "export_auth",
        "alert_signup[ie]",
    ):
        assert by[n]["status"] == "pass", n
    skipped = [c["name"] for c in res["checks"] if c["status"] == "skip"]
    assert skipped == ["admin_list_concurrency", "write_flow"]  # both need the Access service token


@pytest.mark.parametrize(
    "path", ["/admin/", "/api/admin/jobs", "/api/admin/accounts/smoke-link"]
)
def test_admin_answering_without_access_fails_the_smoke(cfg, path):
    res, by, _ = run_gj(cfg, open_admin=path)
    assert res["status"] == "fail"
    assert any(
        n.startswith("admin_fail_closed[") and by[n]["status"] == "fail" for n in by
    )


def test_no_access_mode_refused_where_access_exists(cfg):
    with pytest.raises(ValueError, match="without Access"):
        smoke.Smoke(
            cfg,
            "staging",
            "full_no_access",
            SHA,
            transport=lambda *a: smoke.Resp(404, {}),
        ).run()
    assert (
        smoke.main(["--env", "staging", "--mode", "full_no_access", "--sha", SHA]) == 2
    )
    assert (
        smoke.main(["--env", "production", "--mode", "full_no_access", "--sha", SHA])
        == 2
    )
    assert smoke.main(["--env", "nope", "--sha", SHA]) == 2


# ── promote gate ────────────────────────────────────────────────────────────


def rec(env=GJ, mode="full_no_access", status="pass", fail_closed="pass", sha=SHA):
    sm = {"status": status, "mode": mode}
    if fail_closed is not None:
        sm["admin_fail_closed"] = fail_closed
    return {"env": env, "sha": sha, "executed": True, "smoke": sm}


def test_no_access_record_needs_the_explicit_flag(cfg):
    with pytest.raises(release.GateError, match="--accept-no-access-staging"):
        release.verify_promotable(rec(), SHA, cfg)
    release.verify_promotable(rec(), SHA, cfg, accept_no_access=True, operator_approval="operator: test")


@pytest.mark.parametrize(
    "bad",
    [
        rec(fail_closed=None),
        rec(fail_closed="fail"),
        rec(status="fail"),
        rec(sha="f" * 40),
        rec(env="production"),
        rec(mode="read_only"),
        {**rec(), "executed": False},
    ],
)
def test_no_access_record_rejected_even_with_the_flag(cfg, bad):
    with pytest.raises(release.GateError):
        release.verify_promotable(bad, SHA, cfg, accept_no_access=True, operator_approval="operator: test")


def test_full_pass_on_staging_gj_promotes_without_the_flag(cfg):
    release.verify_promotable(rec(mode="full", fail_closed=None), SHA, cfg)


def test_record_smoke_stores_skips_and_fail_closed_verdict(cfg, tmp_path, capsys):
    res, _, _ = run_gj(cfg)
    led = tmp_path / "ledger"
    release.append_ledger(
        led, "deploy", {**release.new_record(GJ, SHA, True), "status": "deployed"}
    )
    (tmp_path / "smoke.json").write_text(json.dumps(res), encoding="utf-8")
    assert (
        release.main(
            [
                "record-smoke",
                "--ledger-dir",
                str(led),
                "--smoke",
                str(tmp_path / "smoke.json"),
            ]
        )
        == 0
    )
    r = json.loads((led / "deploy_record.json").read_text(encoding="utf-8"))
    assert r["smoke"]["mode"] == "full_no_access" and r["smoke"]["skipped"] == [
        "admin_list_concurrency",
        "write_flow",
    ]
    assert r["smoke"]["admin_fail_closed"] == "pass"
    (led / "rec.json").write_text(json.dumps(r), encoding="utf-8")
    assert (
        release.main(
            ["verify-promotable", "--record", str(led / "rec.json"), "--sha", SHA]
        )
        == 3
    )
    assert (
        release.main(
            [
                "verify-promotable",
                "--record",
                str(led / "rec.json"),
                "--sha",
                SHA,
                "--accept-no-access-staging", "--operator-approval", "operator: test",
            ]
        )
        == 0
    )


def test_promote_records_the_no_access_staging(cfg, tmp_path, monkeypatch):
    rel, _ = mk(cfg, "production", tmp_path, execute=False)
    with pytest.raises(release.GateError):
        rel.promote(rec(), allow_destructive=True)
    rel, _ = mk(cfg, "production", tmp_path, execute=False)
    out = rel.promote(rec(), allow_destructive=True, accept_no_access=True, operator_approval="operator: test")
    assert out["staging"] == {
        "env": GJ,
        "smoke_mode": "full_no_access",
        "admin_checks": "skipped_no_access",
        "ci": "success",
        "no_access_operator_approval": "operator: test",
    }


# ── smoke: full with the board-host service token (6 Dec) ───────────────────


class BoardAccessWorker(NoAccessWorker):
    """staging-gj since 6 Dec: Access (with the smoke service token) only on the pages.dev board hosts; every
    workers.dev admin request is refused by the Worker, service-token headers or not."""

    def __call__(self, method, url, headers, body):
        u = urlsplit(url)
        if u.path.startswith(("/admin", "/api/admin")):
            self.admin_hits.append((method, u.hostname, u.path))
            if u.hostname.endswith("workers.dev"):
                return tsc.smoke.Resp(401, {}, b'{"error":"unauthenticated"}')
            if not (method == "GET" and u.path == "/api/admin/jobs"):  # the board proxy forwards /api/admin to the Worker
                return self.mock.worker(method, u, u.path, parse_qs(u.query), headers, body)
        return self.mock(method, url, headers, body)


def test_full_smoke_on_staging_gj_runs_every_admin_call_through_the_board_hosts(cfg):
    clock = tsc.Clock()
    t = BoardAccessWorker(cfg, clock)
    res = smoke.Smoke(cfg, GJ, "full", SHA, transport=t, secrets=dict(tsc.SECRETS), sleep=clock.sleep,
                      clock=clock.now).run()
    by = {c["name"]: c for c in res["checks"]}
    assert res["status"] == "pass", tsc.failed(res)
    assert [c["name"] for c in res["checks"] if c["status"] == "skip"] == []
    for n in ("admin_list_concurrency", "admin_create[email]", "admin_create[link]", "account_sign_in_link",
              "account_apply_stored_cv", "admin_close[email]", "admin_close[link]"):
        assert by[n]["status"] == "pass", n
    # the anonymous erase probe deliberately also hits the Worker host (no credentials); every credentialed call stays
    # on the board host
    assert t.admin_hits and all(h.endswith(".pages.dev") for _, h, p in t.admin_hits if p != smoke.ERASE_PATH)
    for site in ("ie", "uk"):
        assert ".pages.dev" in by[f"erase_refused_service_token[{site}]"]["detail"]
        assert by[f"erase_refused_unauthenticated[{site}]"]["status"] == "pass"


def test_prodcraft_staging_write_flow_stays_on_the_worker_host(cfg):
    s = smoke.Smoke(cfg, "staging", "full", SHA, transport=lambda *a: smoke.Resp(404, {}))
    assert s.admin_base("ie", "https://w.example") == "https://w.example"
    g = smoke.Smoke(cfg, GJ, "full", SHA, transport=lambda *a: smoke.Resp(404, {}))
    assert g.admin_base("ie", "https://w.example") == cfg["envs"][GJ]["board_urls"]["ie"]


# ── D1 id pin (28 Dec, RCA D-4: two staging databases carry the same name) ───────────────────────────────────

OLD_STAGING_D1 = "0fdfac64-cd0f-47f0-b59e-9ada16d6ec21"
STAGING_GJ_D1 = "d7358cab-85f3-45cd-b926-24b58f59c991"
PRODUCTION_D1 = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
RELEASE_2 = "9fc2da8a546f58f17b5a969cbafaab455b6d0965"
RELEASE_OLD_STAGING_ID = "b8b27b5665041ccfe5d5f012af822d70d31b17c9"


def d1_id_problems(cfg, env, p=None):
    return [x for x in release.check_wrangler_toml(cfg, env, p) if "database_id" in x or "d1_id" in x]


def d1_id_edit(tmp_path, sections, new_id):
    """The committed toml with the D1 id of each [[env.<section>.d1_databases]] replaced."""
    src = TOML.read_text(encoding="utf-8")
    for s in sections:
        start = src.index(f"[[env.{s}.d1_databases]]")
        a = src.index('database_id = "', start) + len('database_id = "')
        src = src[:a] + new_id + src[src.index('"', a):]
    p = tmp_path / "wrangler.toml"
    p.write_text(src, encoding="utf-8")
    return p


def test_every_environment_pins_the_d1_id_its_toml_binds(cfg):
    assert cfg["envs"][GJ]["d1_id"] == STAGING_GJ_D1 and cfg["envs"]["production"]["d1_id"] == PRODUCTION_D1
    for env in cfg["envs"]:
        assert d1_id_problems(cfg, env) == [], env


@pytest.mark.parametrize("sections, named", [
    ([GJ, "staging-gj-uk"], [GJ, "staging-gj-uk"]),  # both Workers on the old database: "equal to the primary" is not enough
    ([GJ], [GJ]),
    (["staging-gj-uk"], ["staging-gj-uk"]),
])
def test_a_toml_bound_to_the_old_staging_database_of_the_same_name_is_refused(cfg, tmp_path, sections, named):
    p = d1_id_edit(tmp_path, sections, OLD_STAGING_D1)
    probs = d1_id_problems(cfg, GJ, p)
    assert len(probs) == len(named) and all(OLD_STAGING_D1 in x and STAGING_GJ_D1 in x for x in probs), probs
    for n in named:
        assert any(f"env.{n}.d1_databases" in x for x in probs), (n, probs)
    assert d1_id_problems(cfg, "production", p) == []  # the other environments are not affected


def test_production_bound_to_another_database_is_refused(cfg, tmp_path):
    probs = d1_id_problems(cfg, "production", d1_id_edit(tmp_path, ["production"], STAGING_GJ_D1))
    assert len(probs) == 1 and PRODUCTION_D1 in probs[0]


def test_an_environment_without_a_pinned_d1_id_is_refused(cfg):
    c = json.loads(json.dumps(cfg))
    del c["envs"][GJ]["d1_id"]
    probs = d1_id_problems(c, GJ)
    assert probs and all("d1_id" in x for x in probs)


@pytest.mark.parametrize("sha, env, refused", [
    (RELEASE_2, GJ, False),
    (RELEASE_2, "production", False),
    (RELEASE_OLD_STAGING_ID, GJ, True),
    (RELEASE_OLD_STAGING_ID, "production", False),  # a production rollback to this sha is never refused by the pin
])
def test_the_pin_on_the_two_shipped_release_tomls(cfg, tmp_path, sha, env, refused):
    r = subprocess.run(["git", "show", f"{sha}:{TOML.relative_to(ROOT).as_posix()}"], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        pytest.skip(f"{sha[:12]} is not in this clone (shallow checkout)")
    p = tmp_path / "wrangler.toml"
    p.write_text(r.stdout, encoding="utf-8")
    probs = d1_id_problems(cfg, env, p)
    assert bool(probs) is refused, probs
    if refused:
        assert len(probs) == 2 and all(OLD_STAGING_D1 in x for x in probs)  # both Workers


def test_a_production_rollback_runs_on_a_payload_with_the_old_staging_id(
    cfg, monkeypatch, tmp_path
):
    """The real rollback() and its preflight, on a payload whose staging Workers bind the old database: production
    rolls back, staging-gj is refused before any call."""
    payload = tmp_path / "payload"
    d = payload / cfg["worker_dir"]
    d.mkdir(parents=True)
    d1_id_edit(d, [GJ, "staging-gj-uk"], OLD_STAGING_D1)
    monkeypatch.setenv(release.PAYLOAD_ENV, str(payload))

    def rel_for(env):
        rel, fake = mk(cfg, env, tmp_path)
        ec = cfg["envs"][env]
        if ec.get("account_id"):
            rel.environ[ec["account_id_env"]] = ec["account_id"]
        return rel, fake

    rel, fake = rel_for("production")
    rec = rel.rollback(deployed_record())
    assert rec["rolled_back"] is True and any(
        c[4:6] == ["rollback", V_OLD] for c in fake.calls
    )

    rel, fake = rel_for(GJ)
    rec = deployed_record()
    rec["previous"]["extra_worker_versions"] = {
        xw["worker"]: V_OLD for xw in cfg["envs"][GJ]["extra_workers"]
    }
    with pytest.raises(release.GateError, match=OLD_STAGING_D1):
        rel.rollback(rec)
    assert fake.calls == []
