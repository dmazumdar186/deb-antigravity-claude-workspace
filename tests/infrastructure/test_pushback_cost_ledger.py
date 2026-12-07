"""Pushback reminder + per-turn cost ledger (scripts/global_layer/{pushback.sh,cost_ledger.py,cost_chart.py}).

Positive tests on a real transcript fixture (usage rows copied from a real session, content redacted): each hook must
actually fire (brain lesson prove-safeguards-actually-fire). Temp HOME only; nothing touches the real ~/.claude.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GL = ROOT / "scripts" / "global_layer"
FIX = ROOT / "tests" / "fixtures" / "global_layer" / "transcript_real.jsonl"
sys.path.insert(0, str(GL))
import build_user_settings as bus  # noqa: E402
import cost_chart  # noqa: E402
import cost_ledger as cl  # noqa: E402


def _env(tmp_path: Path) -> dict:
    e = dict(os.environ)
    e.pop("GJ_GLOBAL_LAYER_OFF", None)
    e.pop("GJ_COST_LEDGER", None)
    e["CLAUDE_CONFIG_DIR"] = str(tmp_path / "cfg")
    return e


def _ledger(tmp_path: Path) -> Path:
    return tmp_path / "cfg" / "global_layer" / "cost_ledger.jsonl"


def _stop(tmp_path: Path, transcript: Path, sid: str = "s1", raw: str | None = None):
    payload = raw if raw is not None else json.dumps(
        {"session_id": sid, "transcript_path": str(transcript), "hook_event_name": "Stop"})
    return subprocess.run([sys.executable, str(GL / "cost_ledger.py")], input=payload, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=_env(tmp_path), timeout=10)


def _rows(tmp_path: Path) -> list[dict]:
    p = _ledger(tmp_path)
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _fixture_lines() -> list[str]:
    return FIX.read_text().splitlines(keepends=True)


def _expected(lines: list[str]) -> tuple[int, float, int]:
    """Independent recompute: distinct ids, cost, last context."""
    msgs = {}
    for ln in lines:
        d = json.loads(ln)
        if d["type"] == "assistant":
            msgs[d["message"]["id"]] = d["message"]
    cost = sum(cl.call_cost(m["model"], m["usage"]) for m in msgs.values())
    u = list(msgs.values())[-1]["usage"]
    ctx = u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"]
    return len(msgs), cost, ctx


# ---------- pushback ----------

@pytest.mark.skipif(shutil.which("bash") is None, reason="bash required")
def test_pushback_fires_one_line(tmp_path):
    r = subprocess.run(["bash", str(GL / "pushback.sh")], input='{"prompt":"hi"}', capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_env(tmp_path), timeout=10)
    lines = r.stdout.strip().splitlines()
    assert r.returncode == 0 and len(lines) == 1
    for word in ("total bullshit", "quantified", "pushback_protocol.md"):
        assert word in lines[0]
    assert len(lines[0]) <= 300  # re-sent every call


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash required")
def test_pushback_off_switch(tmp_path):
    e = _env(tmp_path) | {"GJ_GLOBAL_LAYER_OFF": "1"}
    r = subprocess.run(["bash", str(GL / "pushback.sh")], input="{}", capture_output=True, text=True, env=e,
                       timeout=10)
    assert r.returncode == 0 and r.stdout == ""


def test_protocol_directive_has_roster_and_numbers():
    t = (ROOT / "directives" / "infrastructure" / "pushback_protocol.md").read_text()
    for w in ("total bullshit", "rocket scientists", "ethical hackers", "quant engineers", "CIO", "risk %"):
        assert w in t


def test_claude_md_debate_section_short_and_mirrored():
    c = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert len(c) <= 7000
    assert c == (ROOT / "AGENTS.md").read_text(encoding="utf-8") == (ROOT / "GEMINI.md").read_text(encoding="utf-8")
    sec = c.split("## Debate protocol", 1)[1].split("\n## ", 1)[0]
    assert len("## Debate protocol" + sec) <= 600 and "pushback_protocol.md" in sec


# ---------- settings registration ----------

def test_generator_registers_both_hooks_and_merge_converges(tmp_path):
    repo = json.loads((ROOT / ".claude" / "settings.json").read_text())
    gen = bus.generate(repo, "/h/.claude/global_layer/dispatch.sh")
    cmds = [h["command"] for gs in gen["hooks"].values() for g in gs for h in g["hooks"]]
    assert 'bash "/h/.claude/global_layer/pushback.sh"' in cmds
    assert 'python3 "/h/.claude/global_layer/cost_ledger.py"' in cmds
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}))
    assert bus.merge_into(p, gen) == "updated"
    assert bus.merge_into(p, gen) == "unchanged"
    s = json.loads(p.read_text())
    stop = [h["command"] for g in s["hooks"]["Stop"] for h in g["hooks"]]
    assert stop.count('python3 "/h/.claude/global_layer/cost_ledger.py"') == 1 and "mine" in stop


def test_committed_reference_settings_in_sync():
    r = subprocess.run([sys.executable, str(GL / "build_user_settings.py"), "--check", str(GL / "settings.user.json")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert r.returncode == 0, r.stdout


# ---------- cost ledger ----------

def test_ledger_fires_on_real_transcript_two_turns(tmp_path):
    lines = _fixture_lines()
    cut = next(i for i, ln in enumerate(lines) if i > 4 and json.loads(ln)["type"] == "user")
    t = tmp_path / "t.jsonl"
    t.write_text("".join(lines[:cut]))
    r = _stop(tmp_path, t)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    t.write_text("".join(lines))
    _stop(tmp_path, t)
    rows = _rows(tmp_path)
    assert [r["turn"] for r in rows] == [1, 2]
    n1, c1, x1 = _expected(lines[:cut])
    n2, c2, x2 = _expected(lines[cut:])
    assert rows[0]["calls"] == n1 and abs(rows[0]["turn_cost_usd"] - c1) < 1e-5 and rows[0]["context_tokens"] == x1
    assert rows[1]["calls"] == n2 and rows[1]["context_tokens"] == x2
    assert abs(rows[1]["cum_cost_usd"] - (c1 + c2)) < 1e-5
    assert rows[0]["model"] == "claude-opus-5-5" and rows[0]["session_id"] == "s1"


def test_ledger_idempotent_refire_appends_nothing(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("".join(_fixture_lines()))
    _stop(tmp_path, t)
    _stop(tmp_path, t)
    _stop(tmp_path, t)
    assert len(_rows(tmp_path)) == 1


def test_ledger_partial_last_line_read_next_time(tmp_path):
    lines = _fixture_lines()
    t = tmp_path / "t.jsonl"
    last = lines[-1]
    t.write_text("".join(lines[:-1]) + last[:20])  # mid-write
    _stop(tmp_path, t)
    t.write_text("".join(lines))
    _stop(tmp_path, t)
    total = sum(r["turn_cost_usd"] for r in _rows(tmp_path))
    assert abs(total - _expected(lines)[1]) < 1e-5


def test_ledger_ignores_sidechain_and_separates_sessions(tmp_path):
    lines = _fixture_lines()
    side = json.loads(next(ln for ln in lines if '"assistant"' in ln))
    side["isSidechain"] = True
    side["message"]["id"] = "msg_side"
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps(side) + "\n")
    _stop(tmp_path, t, "a")
    assert _rows(tmp_path) == []
    t.write_text("".join(lines))
    _stop(tmp_path, t, "a")
    _stop(tmp_path, t, "b")
    assert [(r["session_id"], r["turn"]) for r in _rows(tmp_path)] == [("a", 1), ("b", 1)]


def test_ledger_transcript_shrunk_restarts(tmp_path):
    lines = _fixture_lines()
    t = tmp_path / "t.jsonl"
    t.write_text("".join(lines))
    _stop(tmp_path, t)
    t.write_text("".join(lines[:3]))
    r = _stop(tmp_path, t)
    assert r.returncode == 0


@pytest.mark.parametrize("raw", ["", "not json", "[]", '{"session_id":"x"}',
                                 '{"session_id":"x","transcript_path":"/nonexistent/t.jsonl"}'])
def test_ledger_fail_open_silent(tmp_path, raw):
    r = _stop(tmp_path, tmp_path / "none", raw=raw)
    assert r.returncode == 0 and r.stdout == "" and _rows(tmp_path) == []


def test_ledger_fail_open_on_unwritable_ledger(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("".join(_fixture_lines()))
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "global_layer").write_text("a file, not a dir")
    r = _stop(tmp_path, t)
    assert r.returncode == 0 and r.stdout == "" and "cost_ledger:" in r.stderr


def test_ledger_hostile_session_id_stays_in_state_dir(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("".join(_fixture_lines()))
    _stop(tmp_path, t, sid="../../../evil")
    states = [p for p in (tmp_path / "cfg" / "global_layer" / "state").iterdir() if p.suffix != ".lock"]
    assert len(states) == 1 and states[0].name == "cost_evil.json"
    assert not (tmp_path / "evil").exists()


def test_ledger_under_100ms_on_large_transcript(tmp_path):
    lines = _fixture_lines()
    big = tmp_path / "big.jsonl"
    with big.open("w") as f:  # ~5k lines of prior history
        for i in range(400):
            for ln in lines:
                d = json.loads(ln)
                if d["type"] == "assistant":
                    d["message"]["id"] += f"_{i}"
                f.write(json.dumps(d) + "\n")
    _stop(tmp_path, big)  # first run reads all
    with big.open("a") as f:
        f.write("".join(lines))
    best = 9.0
    for _ in range(3):
        t0 = time.perf_counter()
        _stop(tmp_path, big)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.1, f"{best*1000:.0f} ms"


def test_fable_cache_read_rate_not_ten_percent():
    u = {"cache_read_input_tokens": 1_000_000}
    assert cl.call_cost("claude-fable-5-1", u) == pytest.approx(0.25)
    assert cl.call_cost("claude-opus-5-5", u) == pytest.approx(0.5)


def test_cache_write_1h_vs_5m():
    u5 = {"cache_creation_input_tokens": 1_000_000}
    u1 = {"cache_creation_input_tokens": 1_000_000, "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000,
                                                                        "ephemeral_5m_input_tokens": 0}}
    assert cl.call_cost("claude-opus-5-5", u5) == pytest.approx(6.25)
    assert cl.call_cost("claude-opus-5-5", u1) == pytest.approx(10.0)


# ---------- chart ----------

def test_chart_writes_svg_and_recovers_quadratic(tmp_path):
    led = tmp_path / "l.jsonl"
    rows = [{"session_id": "quad", "turn": t, "cum_cost_usd": 0.01 * t * t, "context_tokens": 1000 * t}
            for t in range(1, 30)]
    led.write_text("".join(json.dumps(r) + "\n" for r in rows) + "garbage\n")
    out = tmp_path / "c.svg"
    assert cost_chart.main(["--ledger", str(led), "--out", str(out)]) == 0
    assert out.read_text().startswith("<svg") and "k=2.00" in out.read_text()


def test_chart_empty_ledger(tmp_path, capsys):
    assert cost_chart.main(["--ledger", str(tmp_path / "none"), "--out", str(tmp_path / "c.svg")]) == 0
    assert "no ledger rows" in capsys.readouterr().out


# ---------- audit round 1 fixes ----------

def test_ledger_same_size_rewrite_with_new_ids_is_counted(tmp_path):
    lines = _fixture_lines()
    t = tmp_path / "t.jsonl"
    t.write_text("".join(lines))
    _stop(tmp_path, t)
    n1 = len(_rows(tmp_path))
    body = "".join(lines)
    ids = {json.loads(x)["message"]["id"] for x in lines if json.loads(x)["type"] == "assistant"}
    for i in ids:  # same length, new ids -> must be recognised as a different transcript
        body = body.replace(i, i[:-1] + ("Z" if i[-1] != "Z" else "Y"))
    t2 = tmp_path / "t2.jsonl"
    t2.write_text(body)
    os.replace(t2, t)  # new inode, same size
    _stop(tmp_path, t)
    assert len(_rows(tmp_path)) > n1


def test_ledger_malformed_usage_value_does_not_stall(tmp_path):
    lines = _fixture_lines()
    bad = []
    for ln in lines:
        d = json.loads(ln)
        if d["type"] == "assistant":
            d["message"]["usage"]["input_tokens"] = "abc"
            d["message"]["usage"]["cache_creation"] = "junk"
        bad.append(json.dumps(d) + "\n")
    t = tmp_path / "t.jsonl"
    t.write_text("".join(bad))
    r = _stop(tmp_path, t)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    assert _rows(tmp_path) and all(x["turn_cost_usd"] >= 0 for x in _rows(tmp_path))


def test_ledger_concurrent_fires_no_duplicate_rows(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("".join(_fixture_lines()))
    ps = [subprocess.Popen([sys.executable, str(GL / "cost_ledger.py")], stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env(tmp_path))
          for _ in range(8)]
    payload = json.dumps({"session_id": "s1", "transcript_path": str(t)}).encode()
    errs = [p.communicate(payload, timeout=20)[1] for p in ps]
    assert all(e == b"" for e in errs)
    n_ids, cost, _ = _expected(_fixture_lines())
    rows = _rows(tmp_path)
    assert sum(r["calls"] for r in rows) == n_ids
    assert abs(rows[-1]["cum_cost_usd"] - cost) < 1e-5


def test_prices_have_four_rates_per_model():
    for k, v in cl.PRICES.items():
        assert len(v) == 4 and abs(v[3] - 1.25 * v[0]) < 1e-9, k
    assert cl.PRICES["fable"][2] == 0.25
