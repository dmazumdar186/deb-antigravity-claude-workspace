"""common.cf_token: placeholder-safe Cloudflare token resolution (proxy stopped injecting on 30 Nov 2026)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

import common as C

sys.path.insert(1, str(Path(C.__file__).resolve().parent.parent))
import d1_backup as BK  # noqa: E402
import dns_watcher as DW  # noqa: E402

MAIN = "mainTok_0123456789abcdefghijklmnopqrstuvw"
BACKUP = "bkupTok_0123456789abcdefghijklmnopqrstuvw"
ACTIVE = "realTok_0123456789abcdefghijklmnopqrstuvw"


@pytest.mark.parametrize(
    "bad",
    ["", "proxy-injected", "proxy", "short_token_123", "x" * 29, "has spaces in it ok"],
)
def test_placeholders_are_unusable(bad):
    assert not C.cf_token_usable(bad)
    assert C.cf_token_usable(MAIN)


def test_placeholder_in_cloudflare_api_token_falls_to_greenjobs(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "proxy-injected")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", MAIN)
    monkeypatch.setenv("GREENJOBS_CF_TOKEN_B", BACKUP)
    assert C.cf_token() == MAIN
    err = capsys.readouterr().err
    assert "GREENJOBS_CF_TOKEN" in err and MAIN not in err


def test_both_placeholders_fall_to_backup_token(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "proxy-injected")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "proxy-injected")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN_B", BACKUP)
    assert C.cf_token() == BACKUP


def test_real_cloudflare_api_token_wins_by_default(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", ACTIVE)
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", MAIN)
    assert C.cf_token() == ACTIVE


def test_all_missing_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "proxy-injected")
    with pytest.raises(C.CfTokenError) as e:
        C.cf_token()
    msg = str(e.value)
    assert all(n in msg for n in C.CF_TOKEN_ENVS) and "proxy-injected" not in msg


def test_d1_backup_wrangler_child_env_gets_the_resolved_token(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "proxy-injected")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", MAIN)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    seen: list[str | None] = []

    def run(cmd):  # run_cmd's subprocess inherits os.environ: that IS wrangler's env
        seen.append(os.environ.get("CLOUDFLARE_API_TOKEN"))
        return (
            0,
            "",
        )  # counts print nothing -> backup fails loud after the first call; the env is what we test

    BK.backup(tmp_path, "2026-12-01", "greenjobs", "b", live=True, runner=run)
    assert seen == [MAIN]


def test_d1_backup_without_any_usable_token_fails_loud(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "proxy-injected")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct")
    calls = []
    r = BK.backup(
        tmp_path,
        "2026-12-01",
        "greenjobs",
        "b",
        live=True,
        runner=lambda c: calls.append(c) or (0, ""),
    )
    assert (
        r["status"] == "failed" and "CLOUDFLARE_API_TOKEN" in r["error"] and calls == []
    )
    row = json.loads((tmp_path / "backup_log.jsonl").read_text().splitlines()[-1])
    assert row["ok"] is False


def test_dns_watcher_parity_uses_greenjobs_token_past_a_placeholder(
    monkeypatch, tmp_path
):
    import dns_parity as P

    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "proxy-injected")
    monkeypatch.setenv("GREENJOBS_CF_TOKEN_B", BACKUP)
    got = {}

    def fake_load(token, domains):
        got["token"] = token
        raise RuntimeError("stop here")

    monkeypatch.setattr(P, "load_cf_zones", fake_load)
    assert DW.parity_main(None, tmp_path, None, None) == 2
    assert got["token"] == BACKUP


def test_dns_watcher_parity_without_token_is_drift(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "proxy-injected")
    assert DW.parity_main(None, tmp_path, None, None) == 2
    assert "no usable Cloudflare token" in capsys.readouterr().err
