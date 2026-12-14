"""credential_check.py: offline tests with a fake HTTP getter (no network, no real secrets)."""

import json
import sys
from pathlib import Path

import pytest

DEPLOY = (
    Path(__file__).resolve().parents[2]
    / "execution"
    / "gtm_client_workflows"
    / "greenjobs_redesign"
    / "deploy"
)
sys.path.insert(0, str(DEPLOY))

import credential_check as cc  # noqa: E402

CFG = json.loads((DEPLOY / "credential_map.json").read_text(encoding="utf-8"))
GOOD_ID = "bf831f2c70d78d55467fdbed3c88cef8.access"
STALE_ID = "0000000000000000000000000cef5702.access"
SECRET = "s3cr3t-value-must-never-print-0123456789"


def fake_get(ok_tokens=(), access_status=200):
    def get(url, headers):
        if "CF-Access-Client-Id" in headers:
            return access_status
        auth = headers.get("Authorization", "")
        return 200 if any(auth == f"Bearer {t}" for t in ok_tokens) else 403

    return get


def row(rows, role):
    return next(r for r in rows if r["role"] == role)


def test_wrong_name_when_only_prod_alias_present():
    rows = cc.check(
        {"GREENJOBS_PROD_CF_TOKEN": "tokA"}, CFG, fake_get(ok_tokens=["tokA"])
    )
    assert row(rows, "cf_token_staging_gj")["status"] == "WRONG_NAME"
    assert row(rows, "cf_token_production")["status"] == "OK"


def test_missing_and_no_permission():
    rows = cc.check(
        {"GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN": "weak"}, CFG, fake_get()
    )
    assert row(rows, "cf_token_staging_gj")["status"] == "NO_PERMISSION"
    assert row(rows, "r2_ledger_token")["status"] == "MISSING"


def test_stale_access_id_is_wrong_token_and_never_probed():
    calls = []

    def get(url, headers):
        calls.append(url)
        return 200

    env = {
        "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": STALE_ID,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": SECRET,
    }
    r = row(cc.check(env, CFG, get), "access_staging_gj")
    assert r["status"] == "WRONG_TOKEN"
    assert not any("pages.dev" in u for u in calls)


def test_access_pair_ok_and_secret_never_in_output(capsys, monkeypatch, tmp_path):
    env = {
        "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": GOOD_ID,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": SECRET,
    }
    rows = cc.check(env, CFG, fake_get(access_status=200))
    r = row(rows, "access_staging_gj")
    assert r["status"] == "OK"
    blob = json.dumps(rows)
    assert SECRET not in blob and GOOD_ID not in blob and "c88cef8" in blob

    monkeypatch.setattr(cc, "http_status", fake_get(access_status=200))
    monkeypatch.setattr(cc.check, "__defaults__", (cc.http_status,))
    for k in list(cc.os.environ):
        if k.startswith(("GREENJOBS_", "TELEGRAM_", "CLOUDFLARE_")):
            monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    out = tmp_path / "o.json"
    cc.main(["--json", str(out)])
    printed = capsys.readouterr()
    assert SECRET not in printed.out + printed.err + out.read_text(encoding="utf-8")


def test_access_refused_by_worker_is_no_permission():
    env = {
        "GREENJOBS_SMOKE_ACCESS_CLIENT_ID": GOOD_ID,
        "GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET": SECRET,
    }
    assert (
        row(cc.check(env, CFG, fake_get(access_status=401)), "access_staging_gj")[
            "status"
        ]
        == "NO_PERMISSION"
    )


@pytest.mark.parametrize("require", [["access_staging_gj"], ["no_such_role"]])
def test_require_fails_closed(monkeypatch, require):
    for k in list(cc.os.environ):
        if k.startswith(("GREENJOBS_", "TELEGRAM_", "CLOUDFLARE_")):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(cc.check, "__defaults__", (fake_get(),))
    assert cc.main(["--require", *require]) == 1


def test_network_failure_logs_type_not_url(capsys):
    s = cc.http_status("http://127.0.0.1:9/bot-secret-in-url", {}, timeout=1)
    assert s == 0
    assert "bot-secret-in-url" not in capsys.readouterr().err
