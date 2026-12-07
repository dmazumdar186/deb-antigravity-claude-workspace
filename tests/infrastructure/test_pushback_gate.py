"""Pushback Stop gate: blocks non-compliant replies, passes compliant ones, fails closed (pushback_protocol.md)."""
import base64, json, os, re, subprocess, sys, zlib
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "global_layer" / "pushback_gate.py"
GOOD = "Claim: ship the gate today.\nObjection: a loop with no exit could cost 5 extra turns per reply.\nResolution: reason text says exactly what to add."


def _line(role, content):
    return json.dumps({"type": role, "message": {"role": role, "content": content}})


def run(tmp_path, lines=None, raw=None, payload=None, extra_env=None):
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(tmp_path / "cfg"), **(extra_env or {}))
    tp = tmp_path / "t.jsonl"
    if raw is not None:
        tp.write_bytes(raw)
    elif lines is not None:
        tp.write_text("\n".join(lines), encoding="utf-8")
    data = payload if payload is not None else {"session_id": "s1", "transcript_path": str(tp), "stop_hook_active": True}
    r = subprocess.run([sys.executable, str(GATE)], input=json.dumps(data).encode(), capture_output=True, env=env, timeout=20)
    assert r.returncode == 0
    return json.loads(r.stdout) if r.stdout.strip() else None


def test_blocks_real_noncompliant_reply_even_with_stop_hook_active(tmp_path):
    out = run(tmp_path, [_line("user", "do it"), _line("assistant", [{"type": "text", "text": "Done. Pushed the branch."}])])
    assert out["decision"] == "block" and "Objection" in out["reason"]
    log = (tmp_path / "cfg" / "global_layer" / "pushback_gate.log").read_text()
    assert re.fullmatch(r"\S+ s1\n", log)  # timestamp + session id, no content


def test_passes_compliant_reply(tmp_path):
    assert run(tmp_path, [_line("user", "go"), _line("assistant", [{"type": "text", "text": GOOD}])]) is None


def test_objection_without_digit_blocks(tmp_path):
    bad = GOOD.replace("5 extra turns", "many turns")
    assert run(tmp_path, [_line("user", "go"), _line("assistant", bad)])["decision"] == "block"


def test_text_before_tool_calls_counts(tmp_path):
    lines = [_line("user", "go"),
             _line("assistant", [{"type": "text", "text": GOOD}, {"type": "tool_use", "id": "a", "name": "Bash", "input": {}}]),
             _line("user", [{"type": "tool_result", "tool_use_id": "a", "content": "ok"}]),
             _line("assistant", [{"type": "text", "text": "All done."}])]
    assert run(tmp_path, lines) is None


def test_previous_turn_triple_does_not_count(tmp_path):
    lines = [_line("user", "a"), _line("assistant", GOOD), _line("user", "b"), _line("assistant", "ok")]
    assert run(tmp_path, lines)["decision"] == "block"


@pytest.mark.parametrize("payload", [{}, {"transcript_path": "/nonexistent/x.jsonl"}, "garbage"])
def test_missing_transcript_fails_closed(tmp_path, payload):
    assert run(tmp_path, payload=payload)["decision"] == "block"


def test_empty_transcript_fails_closed(tmp_path):
    assert run(tmp_path, raw=b"")["decision"] == "block"


def test_non_utf8_transcript(tmp_path):
    bad = (_line("user", "x") + "\n\xff\xfe junk\n").encode("latin-1") + _line("assistant", GOOD).encode()
    assert run(tmp_path, raw=bad) is None
    assert run(tmp_path, raw=b"\xff\xfe\x00garbage")["decision"] == "block"


def test_check_warns_when_unregistered_and_silent_when_registered(tmp_path):
    env = dict(os.environ, CLAUDE_CONFIG_DIR=str(tmp_path), CLAUDE_PROJECT_DIR=str(tmp_path / "none"))
    r = subprocess.run([sys.executable, str(GATE), "--check"], capture_output=True, text=True, env=env)
    assert "NOT REGISTERED" in r.stdout and "install.sh" in r.stdout
    (tmp_path / "settings.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"command": "python3 x/pushback_gate.py"}]}]}}))
    assert subprocess.run([sys.executable, str(GATE), "--check"], capture_output=True, text=True, env=env).stdout == ""


def test_registered_everywhere():
    us = json.loads((ROOT / "scripts/global_layer/settings.user.json").read_text())
    assert "pushback_gate.py" in json.dumps(us["hooks"]["Stop"])
    sys.path.insert(0, str(ROOT / "scripts/global_layer"))
    import build_user_settings as b
    assert "pushback_gate.py" in json.dumps(b.generate({"hooks": {}})["hooks"]["Stop"])
    assert "pushback_gate.py" in (ROOT / "scripts/global_layer/install.sh").read_text()


def test_cloud_bootstrap_carries_identical_gate():
    s = (ROOT / "scripts/global_layer/cloud_setup.sh").read_text()
    blob = "".join(re.search(r"<<'B'\n(.*?)\nB\n", s, re.S).group(1).split())
    g = re.sub(r"# cloud-strip-start.*?# cloud-strip-end\n", "", GATE.read_text(), flags=re.S)
    g = "\n".join(x for x in g.splitlines() if not x.lstrip().startswith("#") and "# cloud-strip" not in x) + "\n"
    assert zlib.decompress(base64.b64decode(blob)).decode() == g
    assert len(s.splitlines()) <= 100 and "pushback_gate.py" in s
