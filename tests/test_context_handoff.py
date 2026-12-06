"""Tests for execution/infrastructure/context_handoff.py (run: python3 -m pytest tests/test_context_handoff.py)."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "execution" / "infrastructure"))
import context_handoff as ch  # noqa: E402

HOOK = ROOT / ".claude" / "hooks" / "context-handoff.sh"


def _transcript(tmp_path, tokens, sidechain_tokens=None):
    lines = [json.dumps({"type": "user", "message": {"content": "hi"}})]
    lines.append(
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "usage": {
                        "input_tokens": 10,
                        "cache_read_input_tokens": tokens - 10,
                        "cache_creation_input_tokens": 0,
                        "output_tokens": 50,
                    }
                },
            }
        )
    )
    if sidechain_tokens:
        lines.append(
            json.dumps(
                {
                    "type": "assistant",
                    "isSidechain": True,
                    "message": {"usage": {"input_tokens": sidechain_tokens}},
                }
            )
        )
    lines.append("not json {")
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


def _hook(payload, env_extra):
    env = dict(__import__("os").environ, **env_extra)
    return subprocess.run(
        ["bash", str(HOOK)],
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=20,
    )


def test_usage_ignores_sidechain_and_garbage(tmp_path):
    assert (
        ch.last_usage_tokens(_transcript(tmp_path, 70_000, sidechain_tokens=5))
        == 70_000
    )


def test_threshold_fires_once_per_band(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    monkeypatch.setenv("HANDOFF_PCT", "30")
    payload = json.dumps(
        {"transcript_path": str(_transcript(tmp_path, 64_000)), "session_id": "s"}
    )
    first = ch.check(payload)  # 32% of 200k
    assert (
        "32% full" in first and "create_session" in first and "start_session" in first
    )
    assert ch.check(payload) == ""  # same band: silent


def test_below_threshold_silent(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    payload = json.dumps(
        {"transcript_path": str(_transcript(tmp_path, 40_000)), "session_id": "s2"}
    )
    assert ch.check(payload) == ""  # 20%


def test_threshold_env_bounded(monkeypatch):
    monkeypatch.setenv("HANDOFF_PCT", "0")
    assert ch._threshold() == 5
    monkeypatch.setenv("HANDOFF_PCT", "500")
    assert ch._threshold() == 95
    monkeypatch.setenv("HANDOFF_PCT", "abc")
    assert ch._threshold() == 30


def test_hook_fails_open_on_hostile_input():
    for bad in ["", "nope", json.dumps({"transcript_path": "/no/such/file"}), "[1,2]"]:
        r = _hook(bad, {})
        assert r.returncode == 0 and r.stdout == ""


def test_launch_commands_per_os():
    win = ch.launch_command("Windows", 'say "hi"', ROOT)
    assert win[-2:] == ["claude", 'say "hi"']
    mac = ch.launch_command("Darwin", "it's", ROOT)
    assert mac[0] == "osascript" and "claude" in mac[2]
    assert ch.launch_command("Linux", "x", ROOT) is None


def test_launch_dry_run_and_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    hp = ROOT / ".tmp" / "handoff" / "pytest_branch.md"
    hp.parent.mkdir(parents=True, exist_ok=True)
    hp.write_text("Goal: x\nNext: y\n", encoding="utf-8")
    monkeypatch.setattr(ch, "handoff_path", lambda branch=None: hp)
    calls = []
    monkeypatch.setattr(ch, "_branch", lambda: "b")
    monkeypatch.setattr(ch.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    try:
        assert ch.launch(go=False, force=False, system="Windows") == 0 and calls == []
        assert (
            ch.launch(go=True, force=False, system="Windows") == 0 and len(calls) == 1
        )
        assert (
            ch.launch(go=True, force=False, system="Windows") == 0 and len(calls) == 1
        )  # idempotent
        assert ch.launch(go=True, force=True, system="Windows") == 0 and len(calls) == 2
        assert ch.launch(go=True, force=False, system="Linux") == 2
        assert "Next: y" in ch.build_prompt(hp)
    finally:
        hp.unlink()


def test_missing_handoff_fails_loud(tmp_path):
    try:
        ch.build_prompt(tmp_path / "absent.md")
    except SystemExit as e:
        assert "missing or empty" in str(e)
    else:
        raise AssertionError("expected SystemExit")
