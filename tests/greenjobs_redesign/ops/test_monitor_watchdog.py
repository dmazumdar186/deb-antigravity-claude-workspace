"""pytest: monitor_watchdog.py raises the alarm when the go-live monitor stops; quiet while it runs. No network."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[3]
        / "execution"
        / "gtm_client_workflows"
        / "greenjobs_redesign"
        / "ops"
    ),
)
import monitor_watchdog as W  # noqa: E402

NOW = "2026-12-04T12:00:00Z"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "acct")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    sent = []
    monkeypatch.setattr(W, "alert", lambda m: sent.append(m) or True)
    return sent


def serve(monkeypatch, payload=None, exc=None):
    def fake(req, timeout=30):
        if exc:
            raise exc
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(W.urllib.request, "urlopen", fake)


def run(capsys, *args):
    code = W.main(["--now", NOW, *args])
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_fresh_state_is_quiet(env, monkeypatch, capsys):
    serve(monkeypatch, {"last_run": "2026-12-04T11:02:00Z"})
    code, out = run(capsys, "--send")
    assert code == 0 and out["ok"] and env == []


def test_stale_state_alerts_once_with_send(env, monkeypatch, capsys):
    serve(monkeypatch, {"last_run": "2026-12-04T09:00:00Z"})
    code, out = run(capsys, "--send")
    assert (
        code == 1
        and not out["ok"]
        and out["age_min"] == 180.0
        and len(env) == 1
        and "WATCHDOG" in env[0]
    )


def test_stale_without_send_is_dry_run(env, monkeypatch, capsys):
    serve(monkeypatch, {"last_run": "2026-12-04T09:00:00Z"})
    code, out = run(capsys)
    assert code == 1 and env == [] and out["sent"] is False


def test_unreadable_or_empty_state_alerts(env, monkeypatch, capsys):
    serve(monkeypatch, exc=urllib.error.URLError("down"))
    assert run(capsys, "--send")[0] == 1 and len(env) == 1
    serve(monkeypatch, {})
    assert run(capsys, "--send")[0] == 1 and len(env) == 2


def test_limit_boundary(env, monkeypatch, capsys):
    serve(monkeypatch, {"last_run": "2026-12-04T09:30:00Z"})  # exactly 150 min
    assert run(capsys, "--send")[0] == 0
    serve(monkeypatch, {"last_run": "2026-12-04T09:29:00Z"})
    assert run(capsys, "--send")[0] == 1


def test_missing_env_is_usage(monkeypatch, capsys):
    monkeypatch.delenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", raising=False)
    assert W.main(["--now", NOW]) == 2
    capsys.readouterr()


def test_judge_is_pure():
    now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
    assert W.judge({"last_run": "2026-12-04T11:00:00Z"}, now, 150)[0] is True
    assert W.judge(None, now, 150)[0] is False
