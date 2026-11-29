"""Promote uploads the Worker go-live monitor's Telegram secrets (29 Nov): after the Worker deploy, from the same-named
environment variables, value on stdin only, never printed; skipped with a WARNING when absent; dry run runs nothing.

Run: python3 -m pytest tests/greenjobs_redesign/smoke -q   (offline: wrangler goes to fakes)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402
from test_release import (
    cfg,
    mk,
    no_toml_placeholders,
    resolved,
    staging_pass,
)  # noqa: E402,F401

TOKEN = "123456789:AAFakeTokenForTestsOnly_0123456789"
CHAT = "-1001234567890"


class SecretRecorder:
    def __init__(self, code=0):
        self.calls: list[tuple[list[str], str]] = []
        self.code = code

    def __call__(self, argv, env, value):
        self.calls.append((argv, value))
        return self.code, "ok"


def _promote(cfg, tmp_path, execute, environ_extra, rec=None):
    rel, fake = mk(resolved(cfg), "production", tmp_path, execute=execute)
    rel.environ.update(environ_extra)
    rel.secret_runner = rec or SecretRecorder()
    out = rel.promote(staging_pass(), allow_destructive=True)
    return rel, fake, rel.secret_runner, out


def test_execute_uploads_both_after_the_worker_deploy_value_on_stdin_only(
    cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, fake, rec, out = _promote(
        cfg, tmp_path, True, {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}
    )
    assert [a[a.index("put") + 1] for a, _ in rec.calls] == [
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
    ]
    assert [v for _, v in rec.calls] == [TOKEN, CHAT]
    for argv, _ in rec.calls:
        assert (
            argv[-2:] == ["--env", "production"]
            and TOKEN not in " ".join(argv)
            and CHAT not in " ".join(argv)
        )
    assert out["worker_secrets"] == {
        "TELEGRAM_BOT_TOKEN": "uploaded",
        "TELEGRAM_CHAT_ID": "uploaded",
    }
    i_deploy = next(
        i
        for i, l in enumerate(rel.log)
        if " deploy " in l and "wrangler" in l and "pages" not in l
    )
    i_secret = next(
        i for i, l in enumerate(rel.log) if "secret put TELEGRAM_BOT_TOKEN" in l
    )
    assert i_deploy < i_secret
    printed = capsys.readouterr().out
    assert (
        TOKEN not in printed
        and TOKEN.split(":")[1] not in printed
        and CHAT not in printed
    )
    assert TOKEN not in (tmp_path / "ledger" / "ledger.jsonl").read_text(
        encoding="utf-8"
    )
    assert not any(
        "secret" in " ".join(c) for c in fake.calls
    ), "secrets never go through the plain runner"


def test_dry_run_prints_the_command_and_runs_nothing(
    cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, _, rec, out = _promote(
        cfg, tmp_path, False, {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}
    )
    assert rec.calls == []
    assert out["worker_secrets"] == {
        "TELEGRAM_BOT_TOKEN": "planned",
        "TELEGRAM_CHAT_ID": "planned",
    }
    printed = capsys.readouterr().out
    assert (
        "secret put TELEGRAM_BOT_TOKEN" in printed
        and "$TELEGRAM_BOT_TOKEN (stdin)" in printed
    )
    assert TOKEN not in printed and CHAT not in printed


def test_absent_env_vars_skip_with_a_warning_and_do_not_fail_the_release(
    cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, _, rec, out = _promote(cfg, tmp_path, True, {"TELEGRAM_CHAT_ID": CHAT})
    assert [v for _, v in rec.calls] == [CHAT]
    assert out["status"] == "deployed"
    assert out["worker_secrets"]["TELEGRAM_BOT_TOKEN"] == "skipped_missing_env"
    assert "WARNING: TELEGRAM_BOT_TOKEN is not set" in capsys.readouterr().out


def test_failed_put_is_a_warning_not_a_failed_release(
    cfg, tmp_path, no_toml_placeholders, capsys
):
    rel, _, rec, out = _promote(
        cfg,
        tmp_path,
        True,
        {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT},
        SecretRecorder(code=1),
    )
    assert out["status"] == "deployed"
    assert set(out["worker_secrets"].values()) == {"failed"}
    assert (
        "WARNING: Worker secret TELEGRAM_BOT_TOKEN upload failed"
        in capsys.readouterr().out
    )


def test_rerun_converges(cfg, tmp_path, no_toml_placeholders):
    env = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": CHAT}
    _, _, r1, o1 = _promote(cfg, tmp_path, True, env)
    _, _, r2, o2 = _promote(cfg, tmp_path, True, env)
    assert r1.calls == r2.calls and o1["worker_secrets"] == o2["worker_secrets"]


def test_subprocess_secret_runner_redacts_the_value(monkeypatch, capsys):
    class P:
        returncode, stdout, stderr = 0, f"echo {TOKEN}", ""

    seen = {}

    def fake_run(argv, **kw):
        seen.update(kw)
        return P()

    monkeypatch.setattr(release.subprocess, "run", fake_run)
    code, out = release.subprocess_secret_runner(
        ["wrangler", "secret", "put", "X"], {}, TOKEN
    )
    assert (
        code == 0
        and seen["input"] == TOKEN
        and TOKEN not in out
        and TOKEN not in capsys.readouterr().out
    )
