"""pytest: import_rehearsal.error_tail keeps wrangler's error and nothing local (colours, log paths, banners)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "ops"))
import import_rehearsal as R  # noqa: E402


def test_error_tail_keeps_the_error_only():
    raw = (
        "\x1b[33m▲ [\x1b[43;30mWARNING\x1b[0m] Proxy environment variables detected.\x1b[0m\n"
        "\x1b[31m✘ [ERROR] no such table: main.jobs: SQLITE_ERROR\x1b[0m\n"
        '🪵  Logs were written to "/root/.config/.wrangler/logs/w.log"\n\n'
    )
    assert R.error_tail(raw) == ["✘ [ERROR] no such table: main.jobs: SQLITE_ERROR"]


def test_error_tail_bounds_lines_and_length():
    out = R.error_tail("\n".join(f"line {i} " + "x" * 300 for i in range(10)), n=3)
    assert len(out) == 3 and all(len(x) <= 160 for x in out) and out[-1].startswith("line 9")


def test_remote_d1_without_account_refuses_before_any_work(monkeypatch, capsys):
    monkeypatch.delenv("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("GJ_RUN_DIR", raising=False)  # would refuse later; the account check must come first
    assert R.main(["--remote-d1", "--remote-account", "", "--evidence", "x.json"]) == 2
    assert "--remote-account" in capsys.readouterr().err
