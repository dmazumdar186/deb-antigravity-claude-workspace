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


def test_accounts_gate_never_ignores_a_failing_reconcile_exit():
    """audit 2026-12-01 H2: reconcile_accounts exit 1 (needs-staff-recovery without a ticket) with missing == 0 must
    FAIL the rehearsal, not read as PASS."""
    rep = {"accounts": [{"status": "imported"}, {"status": "needs-staff-recovery", "recovery": ["email_invalid"]}]}
    assert R.accounts_gate(1, rep) is False
    assert R.accounts_gate(2, {}) is False
    assert R.accounts_gate(0, {"accounts": [{"status": "missing"}]}) is False
    assert R.accounts_gate(0, {"accounts": []}) is False
    assert R.accounts_gate(0, rep) is True
