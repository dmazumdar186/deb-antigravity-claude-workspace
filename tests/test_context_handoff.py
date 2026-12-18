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
    monkeypatch.delenv("HANDOFF_TOKENS", raising=False)
    payload = json.dumps(
        {"transcript_path": str(_transcript(tmp_path, 174_000)), "session_id": "s"}
    )
    first = ch.check(payload)  # past the absolute 170,000 limit
    assert (
        "~174,000 tokens" in first and "handoff at 170,000" in first
        and "create_session" in first and "start_session" in first
    )
    assert ch.check(payload) == ""  # same band: silent


def test_below_threshold_silent(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("HANDOFF_TOKENS", raising=False)
    payload = json.dumps(
        {"transcript_path": str(_transcript(tmp_path, 169_000)), "session_id": "s2"}
    )
    assert ch.check(payload) == ""  # just under 170k


def test_token_limit_env_bounded(monkeypatch):
    monkeypatch.setenv("HANDOFF_TOKENS", "0")
    assert ch._token_limit() == 100_000  # never below the fixed prefix
    monkeypatch.setenv("HANDOFF_TOKENS", "5000000")
    assert ch._token_limit() == 900_000
    monkeypatch.setenv("HANDOFF_TOKENS", "abc")
    assert ch._token_limit() == 170_000
    monkeypatch.setenv("HANDOFF_TOKENS", "120_000")
    assert ch._token_limit() == 120_000


def test_limit_is_absolute_whatever_the_window(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("HANDOFF_TOKENS", raising=False)
    p = tmp_path / "w.jsonl"  # 170k on a 1M model is 17% of the window, but past the 170k limit
    p.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5",
                 "usage": {"input_tokens": 180_000}}}), encoding="utf-8")
    assert "handoff at 170,000" in ch.check(json.dumps({"transcript_path": str(p), "session_id": "w"}))


def test_hook_fails_open_on_hostile_input():
    for bad in ["", "nope", json.dumps({"transcript_path": "/no/such/file"}), "[1,2]"]:
        r = _hook(bad, {})
        assert r.returncode == 0 and r.stdout == ""


def test_launch_commands_per_os():
    win = ch.launch_command("Windows", "Read .tmp/handoff/b.md first", ROOT, r"C:\npm\claude.cmd")
    assert win[-4:] == ["cmd", "/k", r"C:\npm\claude.cmd", "Read .tmp/handoff/b.md first"]
    for bad in ['say "hi"', "a & calc", "%PATH%", "x ^ y", "a | dir", "a; b"]:
        try:
            ch.launch_command("Windows", bad, ROOT)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    assert ch.launch_command("Windows", "x", ROOT, r"C:\Program Files\claude.cmd")[-2] == "claude"
    mac = ch.launch_command("Darwin", "it's", ROOT)
    assert mac[0] == "osascript" and "claude" in mac[2]
    assert ch.launch_command("Linux", "x", ROOT) is None


def test_usage_found_behind_huge_rows(tmp_path):
    p = _transcript(tmp_path, 90_000)
    with p.open("a", encoding="utf-8") as f:
        for _ in range(3):
            f.write("\n" + json.dumps({"type": "attachment", "blob": "x" * 700_000}))
    assert ch.last_usage_tokens(p) == 90_000


def test_one_million_window_from_transcript_model(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("CONTEXT_WINDOW_TOKENS", raising=False)
    p = tmp_path / "m.jsonl"
    p.write_text(json.dumps({"type": "assistant", "message": {"model": "claude-x[1m]",
                 "usage": {"input_tokens": 150_000}}}), encoding="utf-8")
    assert ch.check(json.dumps({"transcript_path": str(p), "session_id": "m"})) == ""  # under 170k


def test_launch_dry_run_and_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    hp = ROOT / ".tmp" / "handoff" / "pytest_branch.md"
    hp.parent.mkdir(parents=True, exist_ok=True)
    hp.write_text("Goal: x\nNext: y\n", encoding="utf-8")
    monkeypatch.setattr(ch, "handoff_path", lambda branch=None: hp)
    calls = []
    monkeypatch.setattr(ch, "_branch", lambda: "b")
    monkeypatch.setattr(ch.shutil, "which", lambda n: None)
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


def test_window_known_model_and_overflow(monkeypatch):
    monkeypatch.delenv("CONTEXT_WINDOW_TOKENS", raising=False)
    assert ch.window_tokens("claude-opus-5-5") == 1_000_000
    assert ch.window_tokens("some-model", used=250_000) == 1_000_000
    assert ch.window_tokens("some-model", used=50_000) == 200_000


def test_stop_blocks_until_done(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    monkeypatch.delenv("HANDOFF_TOKENS", raising=False)
    t = _transcript(tmp_path, 180_000)  # past 170k
    payload = {"transcript_path": str(t), "session_id": "s"}
    out = json.loads(ch.stop(json.dumps(payload)))
    assert out["decision"] == "block" and "create_session" in out["reason"]
    assert ch.stop(json.dumps(dict(payload, stop_hook_active=True))) == ""  # no loop
    ch.mark_done(str(t))
    assert ch.stop(json.dumps(payload)) == "" and ch.check(json.dumps(payload)) == ""
    other = tmp_path / "other.jsonl"
    other.write_text(t.read_text(encoding="utf-8"), encoding="utf-8")
    assert ch.stop(json.dumps({"transcript_path": str(other)}))  # a new session is still guarded


def test_stop_silent_below_threshold_and_on_garbage(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "STATE_DIR", tmp_path / "state")
    t = _transcript(tmp_path, 20_000)
    assert ch.stop(json.dumps({"transcript_path": str(t)})) == ""
    for bad in ["", "x", "[1]", json.dumps({"transcript_path": "/nope"})]:
        assert ch.stop(bad) == ""


def test_build_prompt_names_real_branch(monkeypatch, tmp_path):
    """Regression: the prompt labelled the branch with its slug (claude_handoff-x) instead of claude/handoff-x."""
    monkeypatch.setattr(ch, "handoff_branch", lambda: "claude/handoff-abc")
    p = tmp_path / "h.md"
    p.write_text("x", encoding="utf-8")
    out = ch.build_prompt(p, embed=False)
    assert "(branch claude/handoff-abc)" in out and "claude_handoff" not in out
