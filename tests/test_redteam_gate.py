"""
test_redteam_gate.py
description: Unit tests for execution/infrastructure/redteam_gate.py and the outward-gate hook wrapper.
inputs: none (tmp_path state via REDTEAM_DIR; no network, no LLM).
outputs: pytest results.
"""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "execution" / "infrastructure"))

import redteam_gate as rg  # noqa: E402

SCRIPT = ROOT / "execution" / "infrastructure" / "redteam_gate.py"
HOOK_SH = ROOT / ".claude" / "hooks" / "redteam-outward-gate.sh"

AV_SOURCE = "# Asset Voyages costs\nUptimeRobot Solo + AI ≈ €30/month; SMS ≈ €3\n"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Temp HMAC key + transcript root; never touch ~/.claude."""
    monkeypatch.setenv("REDTEAM_KEY_FILE", str(tmp_path / "keys" / "hmac.key"))
    monkeypatch.setenv("REDTEAM_TRANSCRIPT_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("REDTEAM_HOOK", "1")
    monkeypatch.setenv("REDTEAM_DIR", str(tmp_path / "state"))
    monkeypatch.setenv(
        "REDTEAM_LESSONS", "0"
    )  # brain lesson check: own tests below turn it on


@pytest.fixture()
def state(tmp_path, monkeypatch):
    sd = tmp_path / "state"
    monkeypatch.setenv("REDTEAM_DIR", str(sd))
    return sd


def _prompt_payload(prompt: str, rows: list[dict] | None = None) -> dict:
    """A UserPromptSubmit payload whose session transcript (under the test transcript root)
    ends with this prompt as a genuine operator message."""
    p = Path(os.environ["REDTEAM_TRANSCRIPT_ROOT"]) / "proj" / "session.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [
        {"type": "user", "isSidechain": False, "userType": "external",
         "message": {"role": "user", "content": prompt}}]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return {"prompt": prompt, "transcript_path": str(p), "session_id": "s1"}


def _agent_transcript(agent_id: str, lines: list[dict] | None = None) -> str:
    p = Path(os.environ["REDTEAM_TRANSCRIPT_ROOT"]) / "proj" / "subagents" / f"agent-{agent_id}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x) + "\n" for x in (lines or [])), encoding="utf-8")
    return str(p)


def _write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def _run(argv, capsys):
    rc = rg.main(argv)
    out = capsys.readouterr().out
    return rc, out


def _stdin_main(argv, data: str) -> int:
    old = sys.stdin
    sys.stdin = io.TextIOWrapper(io.BytesIO(data.encode("utf-8")))
    try:
        rc = rg.main(argv)
    finally:
        sys.stdin = old
    return rc


def _verdict_text(lens: str, sha: str, verdict: str = "PASS") -> str:
    return f"LENS: {lens}\nDRAFT-SHA: {sha}\nVERDICT: {verdict}\nFINDINGS: none\n"


def _log_lens(text: str, agent_type: str = "redteam-lens", **extra) -> None:
    payload = {"hook_event_name": "SubagentStop", "agent_id": "a1", "agent_type": agent_type,
               "agent_transcript_path": _agent_transcript("a1"),
               "last_assistant_message": text, **extra}
    assert _stdin_main(["subagent-hook"], json.dumps(payload)) == 0


def _verdicts(tmp_path: Path, sha12: str, overrides: dict | None = None,
              log: bool = True) -> list[str]:
    """Write one verdict file per lens; log each through the SubagentStop handler (a real run)."""
    overrides = overrides or {}
    paths = []
    for lens in rg.LENSES:
        verdict, sha = overrides.get(lens, ("PASS", sha12))
        if verdict is None:
            continue
        text = _verdict_text(lens, sha, verdict)
        if log:
            _log_lens(text)
        p = _write(tmp_path / "verdicts" / f"{lens}.md", text)
        paths.append(str(p))
    return paths


def _hook(payload, capsys, raw: str | None = None, monkeypatch=None):
    data = raw if raw is not None else json.dumps(payload)
    capsys.readouterr()
    rc = _stdin_main(["hook"], data)
    out = capsys.readouterr().out.strip()
    assert rc == 0
    return json.loads(out) if out else None


def _deny_reason(res) -> str:
    assert res is not None, "expected deny"
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny"
    return res["hookSpecificOutput"]["permissionDecisionReason"]


def _post(payload, capsys, monkeypatch=None):
    assert _stdin_main(["post-hook"], json.dumps(payload)) == 0
    capsys.readouterr()


def _record_text(tmp_path, text, capsys, name="draft.txt", source="Thread with Marc and Anna.\n",
                 extra: list[str] | None = None):
    draft = _write(tmp_path / name, text)
    src = _write(tmp_path / "src" / "notes.md", source)
    sha12 = rg.sha_of(text, rg.is_html_path(draft))[:12]
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts",
                    *_verdicts(tmp_path, sha12), *(extra or [])], capsys)
    assert rc == 0, out
    return draft


# ------------------------------------------------------------------ normalise

def test_normalise_html_equals_plain():
    plain = "Hello Anna,\n\nThe price is €30 — it’s “final”.\n\nBest"
    htm = ("<div><p>Hello Anna,</p><p>The price is &euro;30 &mdash; it&rsquo;s "
           "&ldquo;final&rdquo;.</p><p>Best</p></div>")
    assert rg.normalise(plain) == rg.normalise(htm, is_html=True)
    assert rg.sha_of(plain) == rg.sha_of(htm, True)
    assert rg.normalise(plain) == "Hello Anna, The price is €30 — it's \"final\". Best"


def test_normalise_preserves_case_and_collapses_ws():
    assert rg.normalise("  A\t b \n\n C ") == "A b C"
    assert rg.sha_of("abc") != rg.sha_of("ABC")


# ------------------------------------------------------------------ extraction

def _kinds(text):
    return [(c["kind"], c["text"]) for c in rg.extract_claims(text)]


def test_money_extraction_variants():
    claims = rg.extract_claims("Cost €30k, then 30 €, $1,200.50, 1 200,50 EUR, "
                               "€30–50 per seat, GBP 12.")
    money = {c["text"]: c["values"] for c in claims if c["kind"] == "money"}
    assert 30000.0 in money["€30k"][0]
    assert 30.0 in money["30 €"][0]
    assert 1200.5 in money["$1,200.50"][0]
    assert 1200.5 in money["1 200,50 EUR"][0]
    rng = money["€30–50"]
    assert 30.0 in rng[0] and 50.0 in rng[1]
    assert 12.0 in money["GBP 12"][0]


def test_percent_unit_extraction_incl_french():
    k = _kinds("A 15% cut, 2,5 pour cent, 3 weeks, 2 jours, 6 mois, 10 users.")
    assert ("percent", "15%") in k
    assert ("percent", "2,5 pour cent") in k
    for t in ("3 weeks", "2 jours", "6 mois", "10 users"):
        assert ("unit", t) in k


def test_date_extraction_normalised():
    claims = rg.extract_claims("Due 28 October 2026, or Oct 28, or 2026-10-28, or 28/10/2026, "
                               "le 3 mars 2027, le 1er août.")
    dates = [c["date"] for c in claims if c["kind"] == "date"]
    assert dates.count((28, 10, 2026)) == 3
    assert (28, 10, None) in dates
    assert (3, 3, 2027) in dates
    assert (1, 8, None) in dates


def test_quote_extraction_min_three_words():
    k = _kinds('He said "ok fine" and “we will ship Friday” and « nous livrons '
               'vendredi soir ».')
    quotes = [t for kind, t in k if kind == "quote"]
    assert len(quotes) == 2
    assert not any("ok fine" in q for q in quotes)


def test_mot_pour_mot_is_overclaim(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Nous reprenons votre texte mot pour mot, garanti.")
    src = _write(tmp_path / "s.md", "rien\n")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
    res = json.loads(out)
    over = {c["text"].lower() for c in res["claims"] if c["status"] == "overclaim"}
    assert "mot pour mot" in over and "garanti" in over
    assert rc == 0  # overclaims warn, never fail


# ------------------------------------------------------------------ grounding

def test_ungrounded_quote_exit_1(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "As you wrote, “we will pay within ten days”.")
    src = _write(tmp_path / "src" / "thread.txt", "We will pay within thirty days.\n")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src.parent), "--json"],
                   capsys)
    assert rc == 1
    q = [c for c in json.loads(out)["claims"] if c["kind"] == "quote"][0]
    assert q["status"] == "ungrounded"


def test_grounded_quote_curly_vs_straight(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "You said “we’ll pay within 30 days.”")
    src = _write(tmp_path / "t.eml", "From: a@b.c\nSubject: x\n\nHi,\nWe'll pay within\n30 days.\n")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
    assert rc == 0, out


def test_grounded_number_reports_source_line(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "The fee is €1,200 for 3 months.")
    _write(tmp_path / "src" / "a.md", "intro\n\nSetup fee: €1,200 one-off\n")
    _write(tmp_path / "src" / "b.txt", "Term: 3 months\n")
    _write(tmp_path / "src" / "img.png", "binary")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(tmp_path / "src"),
                    "--json"], capsys)
    res = json.loads(out)
    assert rc == 0
    money = [c for c in res["claims"] if c["kind"] == "money"][0]
    assert money["status"] == "grounded" and not money["weak"]
    assert money["source"].endswith("a.md:3")
    assert "Setup fee" in money["source_line"]
    assert any(s["reason"] == "unsupported type" for s in res["skipped"])
    assert (Path(os.environ["REDTEAM_DIR"]) / "ground" / f"{res['sha12']}.json").is_file()


def test_bare_number_grounding_is_weak(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Price: €45.")
    src = _write(tmp_path / "s.csv", "item,qty\nwidgets,45\n")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
    money = json.loads(out)["claims"][0]
    assert rc == 1 and money["status"] == "weak" and money["weak"] is True


def test_date_grounding(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Delivery on 28 October 2026.")
    src = _write(tmp_path / "s.md", "Kickoff 2026-10-28 confirmed\n")
    rc, _ = _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)
    assert rc == 0
    src.write_text("Kickoff 2026-10-29\n", encoding="utf-8")
    rc, _ = _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)
    assert rc == 1


def test_asset_voyages_regression_context_is_lens_job(tmp_path, state, capsys):
    """€30 in the source was UptimeRobot + AI cost, not SMS. Lexically it grounds; the reported
    source_line must expose the UptimeRobot context so the grounding lens can catch it."""
    draft = _write(tmp_path / "d.txt", "Paid text alerts up to ≈ €30 per month.")
    src = _write(tmp_path / "av.md", AV_SOURCE)
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
    money = [c for c in json.loads(out)["claims"] if c["kind"] == "money"][0]
    assert rc == 0
    assert money["status"] == "grounded"
    assert "UptimeRobot" in money["source_line"]
    assert money["source"].endswith("av.md:2")


def test_draft_inside_sources_dir_is_skipped(tmp_path, state, capsys):
    d = tmp_path / "work"
    draft = _write(d / "draft.md", "Total €999.")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(d), "--json"], capsys)
    res = json.loads(out)
    assert rc == 1
    assert res["skipped"][0]["reason"] == "is the draft itself"


def test_missing_source_is_usage_error(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "x")
    rc, _ = _run(["ground", "--draft", str(draft), "--sources", str(tmp_path / "nope")], capsys)
    assert rc == 2


# ------------------------------------------------------------------ record / waive / check

def _av_setup(tmp_path):
    draft = _write(tmp_path / "d.txt", "UptimeRobot and AI cost about €30 per month.")
    src = _write(tmp_path / "av.md", AV_SOURCE)
    sha12 = rg.sha_of(draft.read_text(encoding="utf-8"))[:12]
    return draft, src, sha12


def test_record_refuses_missing_lens(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12, {"reputation": (None, None)})
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "reputation" in out


def test_record_refuses_fail_verdict(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12, {"downside": ("FAIL", sha12)})
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "downside verdict is FAIL" in out


def test_record_refuses_stale_sha(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12, {"counterparty": ("PASS", "0123456789ab")})
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "stale DRAFT-SHA 0123456789ab" in out and "counterparty" in out


def test_record_refuses_ungrounded(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Discount of 40% agreed.")
    src = _write(tmp_path / "av.md", AV_SOURCE)
    sha12 = rg.sha_of(draft.read_text(encoding="utf-8"))[:12]
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts",
                    *_verdicts(tmp_path, sha12)], capsys)
    assert rc == 3 and "ungrounded" in out


def test_record_idempotent_and_check(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12)
    argv = ["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs]
    assert _run(argv, capsys)[0] == 0
    rc, out = _run(argv, capsys)
    assert rc == 0 and "already" in out
    rows = (state / "passes.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(rows) == 1
    row = json.loads(rows[0])
    assert row["sha12"] == sha12 and row["waived"] is False and row["lenses"] == list(rg.LENSES)
    assert row["sources"][0]["sha256"]
    assert [v["lens"] for v in row["verdicts"]] == list(rg.LENSES)
    assert _run(["check", "--file", str(draft)], capsys)[0] == 0
    other = _write(tmp_path / "other.txt", "different text")
    assert _run(["check", "--file", str(other)], capsys)[0] == 3


def test_agent_waive_is_refused(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Quick yes.")
    rc = rg.main(["waive", "--draft", str(draft), "--reason", "operator: send as-is"])
    err = capsys.readouterr().err
    assert rc == 2 and "redteam waive <sha12>" in err
    assert not (state / "passes.jsonl").exists()
    assert _run(["check", "--file", str(draft)], capsys)[0] == 3


# ------------------------------------------------------------------ hook

GM = "mcp__Gmail__"


def test_hook_denies_unpassed_send(state, capsys, monkeypatch):
    res = _hook({"tool_name": GM + "send_message", "tool_input": {"to": "x@y.z",
                 "body": "Paid alerts €30"}}, capsys, monkeypatch=monkeypatch)
    hso = res["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny"
    assert hso["permissionDecisionReason"].startswith("redteam gate: send_message.body")
    assert "/redteam" in hso["permissionDecisionReason"]


def test_hook_allows_after_record_and_html_variant(tmp_path, state, capsys, monkeypatch):
    text = "Hello,\n\nThank you for the call.\n\nBest"
    _record_text(tmp_path, text, capsys)
    assert _hook({"tool_name": GM + "send_message", "tool_input": {"body": text}}, capsys,
                 monkeypatch=monkeypatch) is None
    same_html = "<p>Hello,</p><p>Thank you for the call.</p><p>Best</p>"
    assert _hook({"tool_name": "mcp__claude_ai_Gmail__reply",
                  "tool_input": {"body": text, "htmlBody": same_html}}, capsys,
                 monkeypatch=monkeypatch) is None


def test_hook_denies_html_smuggle(tmp_path, state, capsys, monkeypatch):
    text = "Hello, thank you for the call."
    _record_text(tmp_path, text, capsys)
    res = _hook({"tool_name": GM + "send_message",
                 "tool_input": {"body": text, "htmlBody": "<p>Hello, the price is €9k.</p>"}},
                capsys, monkeypatch=monkeypatch)
    assert "htmlBody" in res["hookSpecificOutput"]["permissionDecisionReason"]


def test_hook_fail_closed_on_malformed(state, capsys, monkeypatch):
    res = _hook(None, capsys, raw='{"tool_name": "mcp__Gmail__send_message", oops',
                monkeypatch=monkeypatch)
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "fail-closed" in res["hookSpecificOutput"]["permissionDecisionReason"]
    res = _hook({"tool_name": GM + "reply", "tool_input": "oops"}, capsys,
                monkeypatch=monkeypatch)
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hook_allows_non_gated_and_benign_cases(state, capsys, monkeypatch):
    for payload in (
        {"tool_name": "Bash", "tool_input": {"command": "ls"}},
        {"tool_name": GM + "search_threads", "tool_input": {"query": "x"}},
        {"tool_name": GM + "update_draft", "tool_input": {"draftId": "r1"}},
        {"tool_name": GM + "list_drafts", "tool_input": {"query": "is:draft"}},
        {"tool_name": GM + "create_draft", "tool_input": {}},
        {"tool_name": GM + "forward", "tool_input": {"messageId": "m1", "to": "a@b.c"}},
    ):
        assert _hook(payload, capsys, monkeypatch=monkeypatch) is None, payload
    res = _hook({"tool_name": GM + "forward", "tool_input": {"forwardText": "FYI, all good"}},
                capsys, monkeypatch=monkeypatch)
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hook_reason_excerpt_bounded(state, capsys, monkeypatch):
    body = "secret-ish " * 200
    res = _hook({"tool_name": GM + "create_draft", "tool_input": {"body": body}}, capsys,
                monkeypatch=monkeypatch)
    reason = res["hookSpecificOutput"]["permissionDecisionReason"]
    assert len(reason) < 300 and body.strip() not in reason


def test_draft_id_flow_via_post_hook(tmp_path, state, capsys, monkeypatch):
    passed = "Hi Marc, confirming our call tomorrow."
    _record_text(tmp_path, passed, capsys)
    send = {"tool_name": GM + "send_message", "tool_input": {"draftId": "r-77"}}
    # unknown draft -> deny
    assert _hook(send, capsys, monkeypatch=monkeypatch) is not None
    # create_draft response as JSON string
    _post({"tool_name": GM + "create_draft", "tool_input": {"body": passed},
           "tool_response": json.dumps({"id": "r-77", "message": {"id": "m1"}})},
          capsys, monkeypatch)
    assert _hook(send, capsys, monkeypatch=monkeypatch) is None
    # update_draft with unvetted text -> latest row not passed -> deny
    _post({"tool_name": GM + "update_draft",
           "tool_input": {"draftId": "r-77", "body": "Hi Marc, price is now €5k."},
           "tool_response": [{"type": "text", "text": "ok"}]}, capsys, monkeypatch)
    assert _hook(send, capsys, monkeypatch=monkeypatch) is not None
    # subject-only update is not recorded; content-block response with id in text
    _post({"tool_name": GM + "create_draft", "tool_input": {"body": passed},
           "tool_response": {"content": [{"type": "text", "text": '{"id": "r-88"}'}]}},
          capsys, monkeypatch)
    rows = (state / "drafts.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert [json.loads(r)["draft_id"] for r in rows] == ["r-77", "r-77", "r-88"]


def test_post_hook_never_fails(state, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"garbage")))
    assert rg.main(["post-hook"]) == 0
    assert capsys.readouterr().out == ""


def test_extract_draft_id_variants():
    assert rg.extract_draft_id({"draft": {"id": "d1"}}) == "d1"
    assert rg.extract_draft_id('Draft created. draftId: r-abc123') == "r-abc123"
    assert rg.extract_draft_id(None) is None


# ------------------------------------------------------------------ CLI + shell wrapper

def test_cli_sha_and_help(tmp_path, state):
    draft = _write(tmp_path / "d.html", "<p>Hi</p><p>there</p>")
    out = subprocess.run([sys.executable, str(SCRIPT), "sha", "--draft", str(draft)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert out.returncode == 0 and out.stdout.strip() == rg.sha_of("Hi there")[:12]
    h = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert h.returncode == 0 and "record" in h.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_shell_wrapper_fail_closed_on_garbage(tmp_path):
    env = dict(os.environ)
    env["REDTEAM_DIR"] = str(tmp_path / "state")
    env["CLAUDE_PROJECT_DIR"] = str(ROOT)
    out = subprocess.run(["bash", str(HOOK_SH), "pre"], input="garbage{{", capture_output=True,
                         text=True, encoding="utf-8", errors="replace", env=env)
    assert out.returncode == 0 and out.stdout == ""  # non-outward crash: allowed, logged
    out = subprocess.run(["bash", str(HOOK_SH), "pre"],
                         input='{"tool_name":"mcp__Gmail__send_message", garbage{{',
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         env=env)
    assert out.returncode == 0
    res = json.loads(out.stdout)
    assert res["hookSpecificOutput"]["permissionDecision"] == "deny"
    # missing script -> still deny
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    out = subprocess.run(["bash", str(HOOK_SH), "pre"], input=json.dumps(
        {"tool_name": GM + "send_message", "tool_input": {}}), capture_output=True,
                         text=True, encoding="utf-8", errors="replace", env=env)
    assert json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    # post mode never blocks
    out = subprocess.run(["bash", str(HOOK_SH), "post"], input="garbage", capture_output=True,
                         text=True, encoding="utf-8", errors="replace", env=env)
    assert out.returncode == 0 and out.stdout == ""


# ------------------------------------------------------------------ tamper evidence (fix 1)

def test_forged_verdict_files_refused(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12, log=False)
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "not produced by a logged redteam-lens subagent run" in out
    # logged, but by a general-purpose agent rather than redteam-lens
    for lens in rg.LENSES:
        _log_lens(_verdict_text(lens, sha12), agent_type="general-purpose")
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "not redteam-lens" in out


def test_bare_appended_pass_row_refused(tmp_path, state, capsys):
    text = "Hi, thanks for the call."
    draft = _write(tmp_path / "d.txt", text)
    sha = rg.sha_of(text)
    rg._append_jsonl(state / "passes.jsonl", {
        "sha256": sha, "sha12": sha[:12], "waived": False,
        "verdicts": [{"lens": lens, "out_sha256": "0" * 64} for lens in rg.LENSES]})
    rg._append_jsonl(state / "passes.jsonl", {"sha12": sha[:12], "waived": True, "reason": "x"})
    rc, out = _run(["check", "--file", str(draft)], capsys)
    assert rc == 3 and "not backed" in out
    res = _hook({"tool_name": GM + "send_message", "tool_input": {"body": text}}, capsys)
    assert "has not passed" in _deny_reason(res)


def test_subagent_hook_from_transcript_file(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    paths = []
    for lens in rg.LENSES:
        text = _verdict_text(lens, sha12)
        head, rest = text.split("VERDICT", 1)
        lines = [
            {"type": "user", "message": {"role": "user", "content": "brief"}},
            {"type": "assistant", "agentId": "a9", "isSidechain": True,
             "message": {"id": "m1", "role": "assistant",
                         "content": [{"type": "tool_use", "name": "Read", "input": {}}]}},
            {"type": "assistant", "agentId": "a9", "isSidechain": True,
             "message": {"id": "m2", "role": "assistant",
                         "content": [{"type": "text", "text": head.rstrip("\n")}]}},
            {"type": "assistant", "agentId": "a9", "isSidechain": True,
             "message": {"id": "m2", "role": "assistant",
                         "content": [{"type": "text", "text": "VERDICT" + rest}]}},
        ]
        tr = _agent_transcript("a9", lines)
        payload = {"agent_id": "a9", "agent_type": "redteam-lens",
                   "agent_transcript_path": tr, "transcript_path": str(tmp_path / "main")}
        assert _stdin_main(["subagent-hook"], json.dumps(payload)) == 0
        paths.append(str(_write(tmp_path / "v" / f"{lens}.md", text)))
    rows = rg._read_jsonl(state / "verdicts.jsonl")
    assert len(rows) == 4 and rows[0]["text_from"] == "agent_transcript_path"
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *paths],
                   capsys)
    assert rc == 0, out


def test_subagent_hook_reads_handback_tool_call(tmp_path, state, capsys):
    """Live shape (2026-11-04): no last_assistant_message; the report is the `message` input
    of a SubagentHandback tool_use, followed by its tool_result."""
    draft, src, sha12 = _av_setup(tmp_path)
    paths = []
    for lens in rg.LENSES:
        text = _verdict_text(lens, sha12)
        lines = [
            {"type": "user", "message": {"role": "user", "content": "brief"}},
            {"type": "assistant", "message": {"id": "m1", "role": "assistant", "content": [
                {"type": "tool_use", "name": "SubagentHandback", "input": {"message": text}}]}},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "content": "delivered"}]}},
        ]
        tr = _agent_transcript("a7", lines)
        payload = {"agent_id": "a7", "agent_type": "redteam-lens",
                   "agent_transcript_path": tr, "transcript_path": str(tmp_path / "main")}
        assert _stdin_main(["subagent-hook"], json.dumps(payload)) == 0
        paths.append(str(_write(tmp_path / "hb" / f"{lens}.md", text)))
    assert len(rg._read_jsonl(state / "verdicts.jsonl")) == 4
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *paths],
                   capsys)
    assert rc == 0, out


def test_subagent_hook_ignores_main_agent_text(tmp_path, state, capsys):
    main = tmp_path / "main.jsonl"
    main.write_text(json.dumps({"type": "assistant", "message": {
        "id": "m", "role": "assistant",
        "content": [{"type": "text", "text": _verdict_text("grounding", "a" * 12)}]}}) + "\n",
        encoding="utf-8")
    payload = {"agent_id": "a1", "agent_type": "redteam-lens", "transcript_path": str(main)}
    assert _stdin_main(["subagent-hook"], json.dumps(payload)) == 0
    assert not (state / "verdicts.jsonl").exists()
    assert capsys.readouterr().out == ""


# ------------------------------------------------------------------ operator waiver (fix 2)

def test_prompt_waiver_and_silence(tmp_path, state, capsys):
    text = "Ship it, Marc."
    draft = _write(tmp_path / "d.txt", text)
    sha12 = rg.sha_of(text)[:12]
    for prompt in ("please redteam waive " + sha12, "redteam waive " + sha12 + "x ok",
                   "hello"):
        capsys.readouterr()
        assert _stdin_main(["prompt-hook"], json.dumps({"prompt": prompt})) == 0
        assert capsys.readouterr().out == ""
    assert not (state / "passes.jsonl").exists()
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(
        f"  Redteam waive {sha12.upper()} client asked for it today"))) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["hookSpecificOutput"] == {"hookEventName": "UserPromptSubmit",
                                         "additionalContext": f"redteam: operator waived {sha12}"}
    w = rg._read_jsonl(state / "waivers.jsonl")[0]
    assert w["reason"] == "client asked for it today"
    assert _run(["check", "--file", str(draft)], capsys) == (0, f"PASSED {sha12} (waived)\n")
    assert _hook({"tool_name": GM + "send_message",
                  "tool_input": {"to": ["any@x.com"], "body": text}}, capsys) is None


# ------------------------------------------------------------------ envelope + HTML (fix 3)

def test_html_href_and_comment_bound(tmp_path, state, capsys):
    page = '<p>See <a href="https://docs.example.com/v1">the doc</a>.</p>'
    assert "[link: https://docs.example.com/v1]" in rg.normalise(page, True)
    assert "[comment: hidden]" in rg.normalise("<p>x</p><!-- hidden -->", True)
    assert "[img: https://t.example/p.png]" in rg.normalise('<img src="https://t.example/p.png">',
                                                            True)
    _record_text(tmp_path, page, capsys, name="d.html",
                 source="docs.example.com v1 doc\n")
    send = {"tool_name": GM + "send_message", "tool_input": {"htmlBody": page}}
    assert _hook(send, capsys) is None
    send["tool_input"]["htmlBody"] = page.replace("v1", "evil")
    assert "has not passed" in _deny_reason(_hook(send, capsys))
    send["tool_input"]["htmlBody"] = page + "<!-- price is 9k -->"
    assert "has not passed" in _deny_reason(_hook(send, capsys))
    send["tool_input"]["htmlBody"] = page + "<script>alert(1)</script>"
    assert "script" in _deny_reason(_hook(send, capsys))
    send["tool_input"]["htmlBody"] = page + "<style></style>"
    assert _hook(send, capsys) is None
    bad = _write(tmp_path / "x.html", "<p>Hi</p><style>p{color:red}</style>")
    assert rg.main(["sha", "--draft", str(bad)]) == 2


def test_envelope_subject_to_attachment(tmp_path, state, capsys):
    text = "Hi Anna, the proposal is attached."
    att = tmp_path / "p.pdf"
    att.write_bytes(b"%PDF-1 proposal")
    _record_text(tmp_path, text, capsys, extra=[
        "--subject", "Proposal v2", "--to", "Anna@Client.com", "--cc", "boss@client.com",
        "--attachments", str(att)])
    b64 = base64.b64encode(att.read_bytes()).decode()
    ti = {"to": ["anna@client.com"], "subject": "Proposal  v2", "body": text,
          "attachments": [{"content": b64, "filename": "p.pdf"}]}
    send = {"tool_name": GM + "send_message", "tool_input": ti}
    assert _hook(send, capsys) is None
    for key, val, frag in (
            ("subject", "Proposal v3", "subject"),
            ("to", ["anna@client.com", "eve@rival.com"], "eve@rival.com"),
            ("bcc", ["anna@client.com"], "bcc"),
            ("attachments", [{"content": base64.b64encode(b"other").decode()}], "attachment"),
            ("attachments", [{"filename": "x.pdf"}], "attachment")):
        bad = dict(ti, **{key: val})
        assert frag in _deny_reason(_hook({"tool_name": GM + "send_message", "tool_input": bad},
                                          capsys)), key
    # reply has no subject: only the body + recipients are checked
    assert _hook({"tool_name": GM + "reply", "tool_input": {
        "messageId": "m1", "body": text, "cc": ["boss@client.com"]}}, capsys) is None
    # envelope-only update_draft is checked against the draft's recorded text
    _post({"tool_name": GM + "create_draft", "tool_input": {"body": text},
           "tool_response": {"id": "d-1"}}, capsys)
    upd = {"tool_name": GM + "update_draft", "tool_input": {"draftId": "d-1", "subject": "Hack"}}
    assert "subject" in _deny_reason(_hook(upd, capsys))
    upd["tool_input"]["subject"] = "Proposal v2"
    assert _hook(upd, capsys) is None
    assert _deny_reason(_hook({"tool_name": GM + "create_draft",
                               "tool_input": {"subject": "Hello"}}, capsys))


# ------------------------------------------------------------------ unknown fields (fix 4)

def test_unknown_text_keys_gated(tmp_path, state, capsys):
    text = "Hello Marc, see you soon."
    _record_text(tmp_path, text, capsys)
    res = _hook({"tool_name": GM + "send_message",
                 "tool_input": {"body": text, "message": "Also, price doubles."}}, capsys)
    assert "send_message.message" in _deny_reason(res)
    res = _hook({"tool_name": "mcp__claude_ai_Gmail__send_email",
                 "tool_input": {"to": ["a@b.co"], "text": "unvetted"}}, capsys)
    assert "generic.text" in _deny_reason(res)
    assert _hook({"tool_name": "mcp__claude_ai_Gmail__send_email",
                  "tool_input": {"text": text}}, capsys) is None
    assert "to recipient" in _deny_reason(_hook({"tool_name": "mcp__claude_ai_Gmail__send_email",
                                                 "tool_input": {"to": ["marc@x.co"],
                                                                "text": text}}, capsys))


def test_calendar_invites(tmp_path, state, capsys):
    cal = "mcp__Google_Calendar__"
    ti = {"summary": "Kickoff", "description": "Agenda: scope review with Marc.",
          "startTime": "2026-11-10T10:00:00", "endTime": "2026-11-10T11:00:00"}
    assert _hook({"tool_name": cal + "create_event", "tool_input": ti}, capsys) is None
    inv = dict(ti, attendees=[{"email": "marc@client.com"}])
    assert "description" in _deny_reason(
        _hook({"tool_name": cal + "create_event", "tool_input": inv}, capsys))
    _record_text(tmp_path, ti["description"], capsys,
                 extra=["--subject", "Kickoff", "--to", "marc@client.com"])
    assert _hook({"tool_name": cal + "create_event", "tool_input": inv}, capsys) is None
    extra = dict(inv, attendees=[{"email": "marc@client.com"}, {"email": "eve@rival.com"}])
    assert "eve@rival.com" in _deny_reason(
        _hook({"tool_name": cal + "create_event", "tool_input": extra}, capsys))
    assert "eve@rival.com" in _deny_reason(_hook({"tool_name": cal + "update_event", "tool_input": {
        "eventId": "e1", "description": ti["description"], "summary": "Kickoff",
        "addedAttendeeEmails": ["eve@rival.com"]}}, capsys))
    assert "summary" in _deny_reason(_hook({"tool_name": cal + "create_event",
                                            "tool_input": dict(inv, summary="Free audit!")},
                                           capsys))
    upd = {"eventId": "e1", "description": "Moved, bring the contract."}
    assert _deny_reason(_hook({"tool_name": cal + "update_event", "tool_input": upd}, capsys))
    assert _hook({"tool_name": cal + "update_event",
                  "tool_input": dict(upd, notificationLevel="NONE")}, capsys) is None


# ------------------------------------------------------------------ Bash senders (fix 5)

SMTP = "smtp" + "lib"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                   check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")


def _bash(cmd: str, capsys, cwd: Path | None = None):
    return _hook({"tool_name": "Bash", "tool_input": {"command": cmd},
                  "cwd": str(cwd or ROOT)}, capsys)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_bash_senders(tmp_path, state, capsys, monkeypatch):
    assert _bash("ls -la && git status", capsys) is None
    assert _bash("python3 -m pytest tests/test_redteam_gate.py -q", capsys) is None
    r = _deny_reason(_bash(f'python3 -c "import {SMTP}; {SMTP}.SMTP(\'x\')"', capsys))
    assert SMTP in r and "Gmail tool" in r
    assert _deny_reason(_bash(f"python3 - <<'EOF'\nimport {SMTP}\nEOF", capsys))
    assert _deny_reason(_bash("curl -X POST https://api.send" "grid.com/v3/mail/send", capsys))
    assert _deny_reason(_bash("curl https://api.instan" "tly.ai/api/v2/emails/reply", capsys))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.setattr(rg, "REPO_ROOT", repo)  # stands in for the workspace repo
    _write(repo / "pipe" / "digest.py", f"import {SMTP}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    assert _bash("python3 pipe/digest.py --live", capsys, repo) is None
    assert _bash(f"cd {repo} && python3 -u pipe/digest.py", capsys, tmp_path) is None
    assert _bash("python3 pipe/digest.py; echo done", capsys, repo) is None  # chain ok (2026-11-05)
    _write(repo / "tmp_send.py", f"import {SMTP}\n")
    assert "tmp_send.py" in _deny_reason(_bash("python3 tmp_send.py", capsys, repo))
    _write(repo / "pipe" / "digest.py", f"import {SMTP}  # edited\n")
    assert _deny_reason(_bash("python3 pipe/digest.py", capsys, repo))


def test_bash_mentioning_gate_is_not_forging(state, capsys):
    """Live regression 2026-11-04: commits that merely named the gate files were denied."""
    for cmd in ("git add execution/infrastructure/redteam_gate.py .claude/hooks/"
                "redteam-outward-gate.sh && git commit -m 'fix: SubagentStop hook, prompt-hook "
                "waivers, post-hook drafts, import fixes'",
                "python3 execution/infrastructure/redteam_gate.py ground --draft d.txt "
                "--sources s.md",
                "grep -n hook execution/infrastructure/redteam_gate.py"):
        assert _bash(cmd, capsys) is None, cmd


# ------------------------------------------------------------------ strict verdicts (fix 6)

@pytest.mark.parametrize("text", [
    "> LENS: grounding\n> DRAFT-SHA: {s}\n> VERDICT: PASS\n",
    "# Review\nLENS: grounding\nDRAFT-SHA: {s}\nVERDICT: PASS\n",
    "LENS: grounding\nVERDICT: PASS\nDRAFT-SHA: {s}\n",
    "**LENS:** grounding\nDRAFT-SHA: {s}\nVERDICT: PASS\n",
    "LENS: grounding\nDRAFT-SHA: {s}\nVERDICT: PASS (with caveats)\n",
])
def test_strict_verdict_parsing(text, tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    body = text.format(s=sha12)
    assert "error" in rg.parse_verdict(body)
    _log_lens(body)
    assert not (state / "verdicts.jsonl").exists()
    vs = _verdicts(tmp_path, sha12, {"grounding": (None, None)})
    vf = _write(tmp_path / "bad.md", body)
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs,
                    str(vf)], capsys)
    assert rc == 3 and "malformed verdict" in out


# ------------------------------------------------------------------ grounding (fixes 7, 8)

def test_weak_claim_refused_by_record(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Price: €45.")
    src = _write(tmp_path / "s.csv", "item,qty\nwidgets,45\n")
    sha12 = rg.sha_of(draft.read_text(encoding="utf-8"))[:12]
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts",
                    *_verdicts(tmp_path, sha12)], capsys)
    assert rc == 3 and "1 weak claim" in out


def test_yearless_date_weak_unless_same_or_current_year(tmp_path, state, capsys):
    draft = _write(tmp_path / "d.txt", "Delivery on 28 October.")
    src = _write(tmp_path / "s.md", "Kickoff 28 October 2020\n")

    def status():
        rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
        return rc, [c for c in json.loads(out)["claims"] if c["kind"] == "date"][0]["status"]

    assert status() == (1, "weak")
    src.write_text("Kickoff 28 October\n", encoding="utf-8")
    assert status() == (0, "grounded")
    src.write_text(f"Kickoff 28/10/{datetime.now().year}\n", encoding="utf-8")
    assert status() == (0, "grounded")


def test_name_claims(tmp_path, state, capsys):
    text = ("Hi Anna,\n\nThanks for the intro to Sarah Connor on Monday. Write to bob@acme.com.\n"
            "Great news. Looking forward.\n\nBest,\nDebanjan\nFounder, ProdCraft\n"
            "debanjan@prodcraft.fyi\n")
    names = sorted(c["text"] for c in rg.extract_claims(text) if c["kind"] == "name")
    assert names == ["Anna", "Sarah Connor", "bob@acme.com"]
    draft = _write(tmp_path / "d.txt", text)
    src = _write(tmp_path / "thread.md", "From: Anna Lee <BOB@acme.com>\nMeet sarah connor\n")
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src), "--json"], capsys)
    st = {c["text"]: c["status"] for c in json.loads(out)["claims"] if c["kind"] == "name"}
    assert rc == 1 and st == {"Anna": "grounded", "Sarah Connor": "ungrounded",
                              "bob@acme.com": "grounded"}
    src.write_text("From: Anna Lee <bob@acme.com>\nIntro: Sarah Connor (CTO)\n", encoding="utf-8")
    assert _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)[0] == 0


def test_self_copy_source_skipped(tmp_path, state, capsys):
    text = "The fee is €4,000 for the audit. Delivery takes 3 weeks from signature. We start soon."
    draft = _write(tmp_path / "drafts" / "d.txt", text)
    copy = _write(tmp_path / "drafts" / "d.v1.md", "# old\n" + text.replace("soon", "Monday"))
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(copy.parent), "--json"],
                   capsys)
    res = json.loads(out)
    assert rc == 1
    assert any(s["reason"].startswith("looks like the draft itself") for s in res["skipped"])
    assert res["summary"]["ungrounded"] == 2


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")
def test_shell_wrapper_subagent_and_prompt_modes(tmp_path):
    env = dict(os.environ)
    env["REDTEAM_DIR"] = str(tmp_path / "state")
    env["CLAUDE_PROJECT_DIR"] = str(ROOT)
    tr = _agent_transcript("w1")

    def run(mode, data):
        return subprocess.run(["bash", str(HOOK_SH), mode], input=data, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env)

    out = run("subagent", json.dumps({"agent_type": "redteam-lens", "agent_id": "w1",
                                      "agent_transcript_path": tr,
                                      "last_assistant_message": _verdict_text("downside",
                                                                              "b" * 12)}))
    assert out.returncode == 0 and out.stdout == ""
    assert (tmp_path / "state" / "verdicts.jsonl").is_file()
    out = run("prompt", json.dumps(_prompt_payload("redteam waive " + "c" * 12 + " ok")))
    assert json.loads(out.stdout)["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    out = run("prompt", json.dumps({"prompt": "hi"}))
    assert out.returncode == 0 and out.stdout == ""
    out = run("subagent", "garbage")
    assert out.returncode == 0 and out.stdout == ""


# ------------------------------------------------------------------ HMAC ledger (2026-11-05)

def test_unsigned_tampered_wrong_key_rows_ignored(tmp_path, state, capsys, monkeypatch):
    text = "Hello Marc, see you soon."
    draft = _record_text(tmp_path, text, capsys)
    assert _run(["check", "--file", str(draft)], capsys)[0] == 0
    passes = state / "passes.jsonl"
    good = passes.read_text(encoding="utf-8")
    # tampered: flip a field but keep the old mac
    row = json.loads(good.splitlines()[0])
    row["to"] = ["eve@rival.com"]
    passes.write_text(json.dumps(row) + "\n", encoding="utf-8")
    rc, out = _run(["check", "--file", str(draft)], capsys)
    assert rc == 3 and "ignored unsigned rows: 1" in out
    # unsigned: mac stripped
    row.pop("mac")
    passes.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert _run(["check", "--file", str(draft)], capsys)[0] == 3
    # wrong key: original rows, different key file
    passes.write_text(good, encoding="utf-8")
    assert _run(["check", "--file", str(draft)], capsys)[0] == 0
    monkeypatch.setenv("REDTEAM_KEY_FILE", str(tmp_path / "other" / "hmac.key"))
    rc, out = _run(["check", "--file", str(draft)], capsys)
    assert rc == 3 and "ignored unsigned rows" in out
    res = _hook({"tool_name": GM + "send_message", "tool_input": {"body": text}}, capsys)
    assert "has not passed" in _deny_reason(res)


def test_unsigned_verdict_rows_do_not_back_record(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    vs = _verdicts(tmp_path, sha12, log=False)
    state.mkdir(parents=True, exist_ok=True)
    with (state / "verdicts.jsonl").open("a", encoding="utf-8") as fh:
        for lens in rg.LENSES:
            fh.write(json.dumps({"lens": lens, "sha12": sha12, "verdict": "PASS",
                                 "agent_type": "redteam-lens",
                                 "out_sha256": rg.verdict_sha(_verdict_text(lens, sha12))}) + "\n")
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs],
                   capsys)
    assert rc == 3 and "not produced by a logged" in out


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_key_file_created_0600(tmp_path):
    kp = Path(os.environ["REDTEAM_KEY_FILE"])
    rg._KEY_CACHE.clear()
    key = rg.load_key()
    assert len(key) == 32 and kp.read_bytes() == key
    assert (kp.stat().st_mode & 0o777) == 0o600
    assert (kp.parent.stat().st_mode & 0o777) == 0o700
    assert rg.load_key() == key


def test_hook_subcommands_require_env(monkeypatch, state, capsys):
    monkeypatch.delenv("REDTEAM_HOOK")
    for sub in ("hook", "post-hook", "subagent-hook", "prompt-hook"):
        rc = _stdin_main([sub], json.dumps({"prompt": "redteam waive " + "a" * 12 + " x"}))
        assert rc != 0, sub
        assert "hook-only" in capsys.readouterr().err
    assert not (state / "passes.jsonl").exists()


def test_subagent_hook_transcript_root_check(tmp_path, state):
    text = _verdict_text("grounding", "a" * 12)
    outside = _write(tmp_path / "elsewhere" / "agent-a1.jsonl", "")
    misnamed = _agent_transcript("zz")
    for payload in (
            {"agent_id": "a1", "agent_type": "redteam-lens", "last_assistant_message": text},
            {"agent_id": "a1", "agent_type": "redteam-lens", "last_assistant_message": text,
             "agent_transcript_path": str(outside)},
            {"agent_id": "a1", "agent_type": "redteam-lens", "last_assistant_message": text,
             "agent_transcript_path": misnamed},
            {"agent_id": "a1", "agent_type": "redteam-lens", "last_assistant_message": text,
             "agent_transcript_path": str(Path(os.environ["REDTEAM_TRANSCRIPT_ROOT"])
                                          / ".." / "elsewhere" / "agent-a1.jsonl")}):
        assert _stdin_main(["subagent-hook"], json.dumps(payload)) == 0
    assert not (state / "verdicts.jsonl").exists()
    _log_lens(text)
    assert len(rg._read_jsonl(state / "verdicts.jsonl")) == 1


def test_bash_false_positive_regressions(tmp_path, state, capsys):
    for cmd in ("cat .tmp/redteam/passes.jsonl 2>/dev/null",
                "git commit -m 'fix: redteam_gate.py" " hook and prompt-hook paths'",
                "grep -n _append_jsonl execution/infrastructure/redteam_gate.py",
                f"cat > tests/fixtures/mailer.py <<'EOF'\nimport {SMTP}\nsmtp = {SMTP}.SMTP('h')\nEOF",
                f"echo 'import {SMTP}' > fixture.py",
                "printf 'curl https://api.send" "grid.com/v3/mail/send' > notes.txt",
                "echo '{}' >> .tmp/redteam/passes.jsonl"):
        assert _bash(cmd, capsys) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_bash_module_and_obfuscation(tmp_path, state, capsys, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.setattr(rg, "REPO_ROOT", repo)  # stands in for the workspace repo
    _write(repo / "pipe" / "__init__.py", "")
    _write(repo / "pipe" / "digest.py", f"import {SMTP}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    assert _bash("python3 -m pipe.digest --live", capsys, repo) is None
    _write(repo / "pipe" / "sender.py", f"import {SMTP}\n")
    assert "module pipe.sender" in _deny_reason(_bash("python3 -m pipe.sender", capsys, repo))
    _write(repo / "pipe" / "digest.py", f"import {SMTP}  # edited\n")
    assert _deny_reason(_bash("python3 -m pipe.digest", capsys, repo))
    payload = base64.b64encode(f"import {SMTP}".encode()).decode()
    assert "base64" in _deny_reason(_bash(f"echo {payload} | base64 -d | python3", capsys, repo))
    assert _deny_reason(_bash(f"python3 <<'EOF'\nimport {SMTP}\nEOF", capsys, repo))
    assert _deny_reason(_bash(f"cat <<'EOF' | python3 -\nimport {SMTP}\nEOF", capsys, repo))


# ------------------------------------------------------------------ audit warnings (2026-11-05)

@pytest.mark.parametrize("cmd", [
    "echo hi | mail -s s x@y.z",
    "msmtp x@y.z < m",
    "swaks --to x@y.z --server smtp.example.com",
    "mutt -s hi x@y.z < body.txt",
    "curl --url smtp" "s://smtp.gmail.com:465 --mail" "-rcpt x@y.z -T m.txt",
    "curl smtp" "://localhost:25 -T m.txt",
    "curl -X POST https://api.mailgun" ".net/v3/d/messages",
    "curl https://api.brevo" ".com/v3/smtp/email",
    "aws ses send" "-email --from a@b.co",
    "aws sesv2 send" "-email --from-email-address a@b.co",
    "curl https://email.eu-west-1.amazon" "aws.com/",
    'python3 -c "svc.users().drafts().se' 'nd(userId=\'me\', body=b).execute()"',
    "timeout 30 python3 -c 'import " + "smtp" "lib" "'",
    "poetry run python -c 'import " + "smtp" "lib" "'",
    "uv run python -c 'import " + "smtp" "lib" "'",
    "FOO=1 sudo -E mail x@y.z < m",
])
def test_bash_more_senders_denied(cmd, state, capsys):
    assert _deny_reason(_bash(cmd, capsys)), cmd


def test_bash_crash_or_null_command_allows(state, capsys):
    assert _hook({"tool_name": "Bash", "tool_input": {"command": None}}, capsys) is None
    capsys.readouterr()
    assert _stdin_main(["hook"], "{not json") != 0
    assert capsys.readouterr().out == ""
    assert _stdin_main(["hook"], json.dumps({"tool_name": "Bash", "tool_input": "x"})) != 0
    assert capsys.readouterr().out == ""
    for cmd in ("grep -rn mail docs/", "git log --grep 'mail'", "ls mail/"):
        assert _bash(cmd, capsys) is None, cmd


def test_calendar_location_gated(tmp_path, state, capsys):
    cal = "mcp__Google_Calendar__"
    desc = "Agenda: scope review with Marc at Cafe Lumen."
    _record_text(tmp_path, desc, capsys, source="Thread with Marc and Anna at Cafe Lumen.\n",
                 extra=["--subject", "Kickoff", "--to", "marc@client.com"])
    ti = {"summary": "Kickoff", "description": desc, "attendees": [{"email": "marc@client.com"}]}
    assert _hook({"tool_name": cal + "create_event",
                  "tool_input": dict(ti, location="Cafe Lumen")}, capsys) is None
    assert "location" in _deny_reason(_hook({"tool_name": cal + "create_event", "tool_input": dict(
        ti, location="Free audit worth 5k, reply now")}, capsys))
    assert _hook({"tool_name": cal + "create_event", "tool_input": {
        "summary": "Solo", "location": "Anywhere"}}, capsys) is None


# ------------------------------------------------------------------ re-audit (2026-11-05)

def test_bash_write_then_run_denied(tmp_path, state, capsys):
    cmd = f"cat > z.py <<'EOF'\nimport {SMTP}\nEOF\npython3 z.py"
    assert _deny_reason(_bash(cmd, capsys, tmp_path))
    # pure fixture write (no exec) still allowed
    assert _bash(f"cat > z.py <<'EOF'\nimport {SMTP}\nEOF", capsys, tmp_path) is None


def test_bash_any_file_argument_scanned(tmp_path, state, capsys):
    _write(tmp_path / "s.py", f"import {SMTP}\n")
    _write(tmp_path / "s.pyw", f"import {SMTP}\n")
    _write(tmp_path / "sendit", f"import {SMTP}\n")
    for cmd in ('python3 "s.py"', "python3 s.pyw", "python3 sendit", "python3 < s.py",
                'sh -c "python3 s.py"', "bash -c 'cd . && python3 sendit'"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    _write(tmp_path / "ok.py", "print(1)\n")
    assert _bash('python3 "ok.py"', capsys, tmp_path) is None


def test_dict_recipient_without_email_unparseable(tmp_path, state, capsys):
    addrs, bad = rg.parse_addrs([{"address": "x@y.z"}, {"displayName": "Eve"}, {"email": "a@b.co"}])
    assert addrs == {"a@b.co"} and len(bad) == 2
    text = "Hello Marc, see you soon."
    _record_text(tmp_path, text, capsys, extra=["--to", "marc@x.co"])
    res = _hook({"tool_name": GM + "send_message", "tool_input": {
        "to": [{"address": "eve@rival.com"}], "body": text}}, capsys)
    assert "unparseable" in _deny_reason(res)


def test_calendar_unknown_attendee_keys(tmp_path, state, capsys):
    cal = "mcp__Google_Calendar__"
    desc = "Agenda: scope review with Marc."
    _record_text(tmp_path, desc, capsys, extra=["--subject", "Kickoff", "--to", "marc@client.com"])
    base = {"summary": "Kickoff", "description": desc}
    assert _hook({"tool_name": cal + "create_event", "tool_input": dict(
        base, guests=["marc@client.com"])}, capsys) is None
    assert "eve@rival.com" in _deny_reason(_hook({"tool_name": cal + "create_event",
                                                  "tool_input": dict(base, guests=["eve@rival.com"])},
                                                 capsys))
    assert _deny_reason(_hook({"tool_name": cal + "create_event", "tool_input": {
        "startTime": "2026-11-10T10:00:00", "invitees": ["eve@rival.com"]}}, capsys))
    assert _deny_reason(_hook({"tool_name": cal + "create_event", "tool_input": dict(
        base, attendees=[{"displayName": "Eve"}])}, capsys))
    assert _hook({"tool_name": cal + "create_event", "tool_input": dict(
        base, guestPermissions={"canInviteOthers": False}, attendees=["marc@client.com"])},
        capsys) is None
    assert _hook({"tool_name": cal + "create_event", "tool_input": dict(
        base, attendees=["marc@client.com"], guestsCanInviteOthers=False, guestsCanModify=True,
        guestsCanSeeOtherGuests=True)}, capsys) is None


# ------------------------------------------------------------------ third audit (2026-11-05)

WAIVE = "redteam" " waive"


def test_bash_nested_claude_waiver_denied(tmp_path, state, capsys):
    s12 = "a" * 12
    _write(tmp_path / "p.txt", f"{WAIVE} {s12} ok\n")
    for cmd in (f'claude -p "{WAIVE} {s12} ok"', f"npx claude -p '{WAIVE.upper()} {s12}'",
                f"timeout 60 /opt/claude-code/bin/claude -p \"$(cat p.txt)\" < p.txt",
                f"claude -p < p.txt", f"claude -p <<'EOF'\n{WAIVE} {s12}\nEOF"):
        assert "nested claude" in _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    assert _bash('claude -p "summarise the README"', capsys, tmp_path) is None
    assert _bash(f"git commit -m 'doc: {WAIVE} is operator-only'", capsys, tmp_path) is None


def test_prompt_hook_refuses_in_nested_session(tmp_path, state, capsys, monkeypatch):
    s12 = "b" * 12
    monkeypatch.setenv("REDTEAM_MIN_CLAUDE_DEPTH", "2")
    capsys.readouterr()
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(f"{WAIVE} {s12} ok"))) == 0
    assert "NOT recorded" in capsys.readouterr().out
    assert not (state / "waivers.jsonl").exists()
    monkeypatch.setenv("REDTEAM_MIN_CLAUDE_DEPTH", "0")  # cannot lower the real depth
    assert rg.nested_claude_depth() >= 0
    assert rg._is_claude_cmdline(["/opt/claude-code/bin/claude", "--preload", "x"])
    assert rg._is_claude_cmdline(["node", "/x/@anthropic-ai/claude-code/cli.js"])
    assert not rg._is_claude_cmdline(["/bin/bash", "-c", "claude"])


def test_record_refuses_envelope_rebinding(tmp_path, state, capsys):
    text = "Hi Anna, the proposal is attached."
    draft = _record_text(tmp_path, text, capsys, extra=["--to", "anna@client.com"])
    src = tmp_path / "src" / "notes.md"
    sha12 = rg.sha_of(text)[:12]
    vs = [str(tmp_path / "verdicts" / f"{lens}.md") for lens in rg.LENSES]
    base = ["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *vs]
    rc, out = _run(base + ["--to", "anna@client.com"], capsys)
    assert rc == 0 and "already recorded" in out
    rc, out = _run(base + ["--to", "anna@client.com", "eve@rival.com"], capsys)
    assert rc == 3 and "different envelope" in out and sha12 in out
    rc, out = _run(base + ["--to", "anna@client.com", "--subject", "New"], capsys)
    assert rc == 3 and "subject_sha" in out


def test_bash_path_indirection_scanned(tmp_path, state, capsys):
    side = tmp_path / "side"
    _write(side / "s.py", f"import {SMTP}\n")
    _write(side / "pkg" / "__init__.py", "")
    _write(side / "pkg" / "mailer.py", f"import {SMTP}\n")
    for cmd in (f"F={side}/s.py; python3 $F", f"F={side}/s.py python3 ${{F}}",
                f"export D={side} && python3 $D/s.py", f"python3 {side}/s*.py",
                f"cd {side} && python3 -m s", f"cd {side}; python3 s.py",
                f"PYTHONPATH={side} python3 -m pkg.mailer", f"cd {tmp_path} && cd side && python3 s.py"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    _write(side / "ok.py", "print(1)\n")
    assert _bash(f"F={side}/ok.py; python3 $F", capsys, tmp_path) is None
    assert _bash("python3 $UNSET_VAR_XYZ/run.py", capsys, tmp_path) is None


@pytest.mark.parametrize("cmd", [
    "python3 -c 'from sendgrid import SendGrid" "APIClient'",
    "python3 -c 'import yag" "mail'",
    "curl https://api.mail" "jet.com/v3.1/send",
    "curl https://mandrill" "app.com/api/1.0/messages/send",
    "curl https://server.smart" "lead.ai/api/v1/campaigns",
    "ssmtp x@y.z < m",
    "send" "email -f a@b.co -t x@y.z -m hi",
    "exim -t < m",
    "exim4 -t < m",
])
def test_bash_more_hosts_and_clis(cmd, state, capsys):
    assert _deny_reason(_bash(cmd, capsys)), cmd


# ------------------------------------------------------------------ fourth audit (2026-11-05)

@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_foreign_git_repo_not_trusted(tmp_path, state, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo / "digest.py", f"import {SMTP}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    assert not rg.git_clean(repo / "digest.py")
    assert _deny_reason(_bash("python3 digest.py", capsys, repo))
    assert rg.git_clean(ROOT / "execution" / "infrastructure" / "redteam_gate.py") in (True, False)


def test_quoted_path_with_spaces_scanned(tmp_path, state, capsys):
    _write(tmp_path / "send it.py", f"import {SMTP}\n")
    assert _deny_reason(_bash('python3 "send it.py"', capsys, tmp_path))
    assert _deny_reason(_bash("python3 'send it.py'", capsys, tmp_path))


def test_scan_limits_fail_closed(tmp_path, state, capsys, monkeypatch):
    big = tmp_path / "big.py"
    big.write_bytes(b"#" * (rg.MAX_SCAN_BYTES + 10))
    assert "larger than" in _deny_reason(_bash("python3 big.py", capsys, tmp_path))
    assert _bash("cat big.py | head -1", capsys, tmp_path) is None  # nothing executes
    for i in range(rg.MAX_ARG_FILES + 2):
        _write(tmp_path / "many" / f"f{i}.txt", "x")
    assert "more than" in _deny_reason(_bash("python3 x.py many/*.txt", capsys, tmp_path))


@pytest.mark.parametrize("cmd,files", [
    ("pwsh -File s.ps1", {"s.ps1": "Send-Mail" "Message -To x@y.z"}),
    ("powershell -c \"Send-Mail" "Message -To x@y.z\"", {}),
    ("go run main.go", {"main.go": "smtp" ".Send" "Mail(addr)\n// net/smtp" "lib"}),
    ("npx tsx s.ts", {"s.ts": "gmail.users.messages.se" "nd({})"}),
    ("ts-node s.ts", {"s.ts": "await gmail.users.messages.se" "nd({})"}),
    ("deno run s.ts", {"s.ts": "fetch('https://api.re" "send.com/emails')"}),
    ("npm run mail", {"package.json": json.dumps({"scripts": {"mail": "node m.js"}}),
                      "m.js": "fetch('https://api.mailer" "send.com/v1/email')"}),
    ("yarn notify", {"package.json": json.dumps({"scripts": {"notify": "curl https://api.spark"
                                                             "post.com/x"}})}),
])
def test_more_runners_scanned(cmd, files, tmp_path, state, capsys):
    for name, text in files.items():
        _write(tmp_path / name, text)
    assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd


@pytest.mark.parametrize("host", ["mail" "trap.io", "loops" ".so", "post" "markapp.com",
                                  "re" "send.com", "mailer" "send.com", "spark" "post.com"])
def test_more_hosts(host, state, capsys):
    assert _deny_reason(_bash(f"curl -X POST https://api.{host}/send", capsys))


def test_gmail_forward_subject_and_generic_mail_tools(tmp_path, state, capsys):
    assert "subject" in _deny_reason(_hook({"tool_name": GM + "forward", "tool_input": {
        "messageId": "m1", "to": ["x@y.z"], "subject": "Fwd: free audit!"}}, capsys))
    assert _hook({"tool_name": GM + "forward", "tool_input": {
        "messageId": "m1", "to": ["x@y.z"]}}, capsys) is None
    for tool in ("mcp__Outlook__send_email", "mcp__acme_mail__send_message",
                 "mcp__x__create_draft"):
        assert _deny_reason(_hook({"tool_name": tool, "tool_input": {"body": "unvetted"}},
                                  capsys)), tool
    assert _stdin_main(["hook"], '{"tool_name":"mcp__Outlook__send_email", junk') == 0
    assert "fail-closed" in capsys.readouterr().out


def test_heredoc_opener_inside_quotes_ignored(tmp_path, state, capsys):
    cmd = f"python3 -c 'x = 1 <<EOF' && echo \"import {SMTP}\"\nEOF"
    outer, docs = rg.split_heredocs(cmd)
    assert docs == [] and outer == cmd
    assert _deny_reason(_bash(cmd, capsys, tmp_path))
    o2, d2 = rg.split_heredocs("echo \"a <<B\"\ncat <<'C'\nbody\nC")
    assert [b for _, b in d2] == ["body"]


def test_substitutions_vars_braces_and_pip(tmp_path, state, capsys):
    _write(tmp_path / "s.py", f"import {SMTP}\n")
    _write(tmp_path / "a.py", "print(1)\n")
    for cmd in ("python3 $(pwd)/s.py", "$(which python3) s.py", "P=python3; $P s.py",
                "python3 {a,s}.py", "python3 `pwd`/s.py"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    for cmd in ("pip install yag" "mail", "python3 -m pip install yag" "mail sendgrid",
                "uv pip install yag" "mail", "python3 a.py"):
        assert _bash(cmd, capsys, tmp_path) is None, cmd


# ------------------------------------------------------------------ fifth audit (2026-11-05)

def test_direct_script_exec_scanned(tmp_path, state, capsys, monkeypatch):
    s = _write(tmp_path / "send.py", f"#!/usr/bin/env python3\nimport {SMTP}\n")
    s.chmod(0o755)
    _write(tmp_path / "bin" / "notify", f"#!/bin/sh\ncurl smtp" f"s://x -T m\n").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    for cmd in ("./send.py", f"{s}", "chmod +x send.py && send.py",
                "notify", "FOO=1 ./send.py"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    _write(tmp_path / "ok.sh", "#!/bin/sh\necho hi\n").chmod(0o755)
    assert _bash("./ok.sh", capsys, tmp_path) is None
    assert _bash("ls -la && git status", capsys, tmp_path) is None


@pytest.mark.parametrize("cmd", ["uv run send.py", "pdm run send.py", "poetry run send.py",
                                 "hatch run send.py", "pipx run send.py", "ipython send.py",
                                 "make deploy"])
def test_more_project_runners(cmd, tmp_path, state, capsys):
    _write(tmp_path / "send.py", f"import {SMTP}\n")
    _write(tmp_path / "Makefile", f"deploy:\n\tcurl smtp" "s://x -T m\n")
    assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd


def test_pytest_not_an_exec_word(tmp_path, state, capsys):
    _write(tmp_path / "test_x.py", f"import {SMTP}\n")
    assert _bash("pytest test_x.py -q", capsys, tmp_path) is None


@pytest.mark.parametrize("code", [
    "svc.users().messages()\n    .se" "nd(userId='me')",
    "svc.users().drafts() . se" "nd(x)",
    "gmail.users.messages\n  .se" "nd({})",
    "require('@sendgrid/" "mail')",
    "api.send_transac" "_email(x)",
    "https://www.googleapis.com/upload" "/gmail/v1/users/me/messages/send",
    "Net::" "SMTP.start('h')",
])
def test_multiline_and_extra_sender_literals(code, tmp_path, state, capsys):
    _write(tmp_path / "s.txt", code)
    assert _deny_reason(_bash("node s.txt", capsys, tmp_path)), code


def test_php_mail_and_quoted_interpreter(tmp_path, state, capsys):
    _write(tmp_path / "m.php", "<?php mail('x@y.z', 's', 'b');")
    _write(tmp_path / "s.py", f"import {SMTP}\n")
    _write(tmp_path / "notes.txt", "remember to check mail() later")
    assert _deny_reason(_bash("php m.php", capsys, tmp_path))
    assert _deny_reason(_bash("php -r \"mail('x@y.z','s','b');\"", capsys, tmp_path))
    assert _bash("python3 -c 'print(1)' notes.txt", capsys, tmp_path) is None
    for cmd in ('"python3" s.py', '"/usr/bin/python3" s.py', "'python3' s.py"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd


def test_calendar_quick_add_gated(tmp_path, state, capsys):
    cal = "mcp__Google_Calendar__"
    assert _deny_reason(_hook({"tool_name": cal + "quick_add_event",
                               "tool_input": {"text": "Lunch with eve@rival.com tomorrow"}}, capsys))
    text = "Kickoff with Marc tomorrow 10am"
    _record_text(tmp_path, text, capsys, source="Kickoff with Marc.\n")
    assert _hook({"tool_name": cal + "quick_add_event", "tool_input": {"text": text}},
                 capsys) is None


# ------------------------------------------------------------------ sixth audit (2026-11-05)

SDK_SENDERS = [
    "resend.emails\n    .se" "nd({'to': 'x'})",                          # Resend py
    "await resend.emails.se" "nd({to})",                                 # Resend node
    "client.send" "Email({To: 'x'})",                                    # Postmark
    "client.send" "EmailWithTemplate({})",                               # Postmark template
    "new Send" "EmailCommand(params)",                                   # SES JS v3
    "new SendRaw" "EmailCommand(params)",
    "import boto3\nc = boto3.client('ses')\nc.send" "_email(Source='a')",  # SES boto3
    "c = boto3.client(\"sesv2\")\nc.send" "_email(x)",
    "mg = Mail" "gun(key)\nmg.messages.cre" "ate('d', data)",               # Mailgun SDK
    "api.send" "TransacEmail(x)",                                        # Brevo node
    "api.send" "_transac_email(x)",                                      # Brevo py
    "client.send" "_transactional_email(x)",
    "https://www.googleapis.com/gmail" "/v1/users/me/messages/send",     # legacy Gmail host
    "https://api.send" "grid.com/v3/mail/send", "from sendgrid import SendGrid" "APIClient",
    "require('@sendgrid/" "mail')", "https://api.mail" "gun.net/v3/x", "https://api.brevo" ".com/v3",
    "https://api.sendin" "blue.com/v3", "email.us-east-1.amazon" "aws.com",
    "https://api.post" "markapp.com/email", "https://api.re" "send.com/emails",
    "https://api.mail" "jet.com/v3.1/send", "https://mandrill" "app.com/api", "yag" "mail.SMTP()",
    "https://server.smart" "lead.ai/api", "https://api.mailer" "send.com/v1", "https://mail" "trap.io",
    "https://api.spark" "post.com/api", "https://app.loops" ".so/api/v1/transactional",
    "https://api.instan" "tly.ai/api/v2/emails/reply", "Send-Mail" "Message -To x",
]


@pytest.mark.parametrize("code", SDK_SENDERS)
def test_sdk_and_host_senders(code, tmp_path, state, capsys):
    _write(tmp_path / "s.py", code)
    assert _deny_reason(_bash("python3 s.py", capsys, tmp_path)), code


def test_sdk_words_in_prose_allowed(tmp_path, state, capsys):
    for cmd in ("git commit -m 'use resend.emails.se" "nd and boto3 ses'",
                "echo 'client.send" "Email(x)' > notes.md",
                "grep -rn send" "Email src/"):
        assert _bash(cmd, capsys, tmp_path) is None, cmd
    _write(tmp_path / "plain.py", "import boto3\ns3 = boto3.client('s3')\nmailbox.send" "_email = 1\n")
    assert _bash("python3 plain.py", capsys, tmp_path) is None
    _write(tmp_path / "gh.py", "issues.create(title='x')\nmessages.cre" "ate(role='user')\n")
    assert _bash("python3 gh.py", capsys, tmp_path) is None


def test_make_dir_and_file_flags(tmp_path, state, capsys):
    _write(tmp_path / "sub" / "Makefile", f"x:\n\tcurl smtp" "s://h -T m\n")
    _write(tmp_path / "mk" / "send.mk", f"x:\n\tcurl smtp" "s://h -T m\n")
    for cmd in ("make -C sub x", "make --directory=sub x", "make -Csub x",
                "make -f mk/send.mk x", "make --file=mk/send.mk", "make -C mk -f send.mk"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    _write(tmp_path / "ok" / "Makefile", "x:\n\techo hi\n")
    assert _bash("make -C ok x", capsys, tmp_path) is None


def test_unresolvable_tilde_user_and_find_exec(tmp_path, state, capsys):
    assert _bash("python3 ~nosuchuser_zz/x.py ok.txt", capsys, tmp_path) is None
    _write(tmp_path / "s.py", f"import {SMTP}\n")
    assert _deny_reason(_bash("python3 ~nosuchuser_zz/x.py s.py", capsys, tmp_path))
    _write(tmp_path / "jobs" / "a.py", "print(1)\n")
    _write(tmp_path / "jobs" / "b.py", f"import {SMTP}\n")
    assert "find -exec" in _deny_reason(_bash(
        "find jobs -name '*.py' -exec python3 {} \\;", capsys, tmp_path))
    assert _deny_reason(_bash("find jobs -execdir python3 {} +", capsys, tmp_path))
    assert _bash("find jobs -name 'a.py' -exec python3 {} \\;", capsys, tmp_path) is None
    assert _bash("find jobs -name '*.py' -exec cat {} \\;", capsys, tmp_path) is None
    for i in range(rg.MAX_ARG_FILES + 2):
        _write(tmp_path / "big" / f"f{i}.py", "print(1)\n")
    assert "more than" in _deny_reason(_bash("find big -exec python3 {} \\;", capsys, tmp_path))


# ------------------------------------------------------------------ seventh audit (2026-11-05)

@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_tracked_pipeline_ordinary_forms_allowed(tmp_path, state, capsys, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.setattr(rg, "REPO_ROOT", repo)
    _write(repo / "pipe" / "digest.py", f"import {SMTP}\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    _write(repo / "evil.py", f"import {SMTP}\n")
    for cmd in ("python3 pipe/digest.py > out.log", "python3 pipe/digest.py >> out.log 2>&1",
                "python3 pipe/digest.py 2>/dev/null", "python3 pipe/digest.py &> out.log",
                "python3 pipe/digest.py \\\n  --live --limit 5",
                "timeout 300 python3 pipe/digest.py --live", "DRY=0 python3 pipe/digest.py",
                "python3 pipe/digest.py && echo done", "python3 pipe/digest.py; true; ls",
                f"cd {repo} && python3 pipe/digest.py > out.log 2>&1 && echo ok"):
        assert _bash(cmd, capsys, repo) is None, cmd
    for cmd in ("python3 pipe/digest.py && python3 evil.py", "python3 pipe/digest.py | python3 evil.py",
                "python3 pipe/digest.py < evil.py", "python3 pipe/digest.py & python3 evil.py",
                "python3 pipe/digest.py; python3 -c 'import " + SMTP + "'"):
        assert _deny_reason(_bash(cmd, capsys, repo)), cmd


def test_calendar_metadata_keys_not_text(tmp_path, state, capsys):
    cal = "mcp__Google_Calendar__"
    desc = "Agenda: scope review with Marc."
    _record_text(tmp_path, desc, capsys, extra=["--subject", "Kickoff", "--to", "marc@client.com"])
    ti = {"summary": "Kickoff", "description": desc, "attendees": ["marc@client.com"],
          "recurrence": ["RRULE:FREQ=WEEKLY;COUNT=4"],
          "conferenceData": {"createRequest": {"requestId": "abc"}},
          "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]},
          "colorId": "5", "visibility": "private", "transparency": "opaque",
          "sendUpdates": "all", "guestsCanModify": False, "guestsCanInviteOthers": False,
          "guestsCanSeeOtherGuests": True}
    assert _hook({"tool_name": cal + "create_event", "tool_input": ti}, capsys) is None


# ------------------------------------------------------------------ eighth audit (2026-11-05)

@pytest.fixture()
def tracked_repo(tmp_path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("git not available")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    monkeypatch.setattr(rg, "REPO_ROOT", repo)
    _write(repo / "pipe" / "run.py", "print('ok')\n")
    _write(repo / "pipe" / "run.sh", "echo ok\n")
    _write(repo / "pipe" / "run.js", "console.log(1)\n")
    _write(repo / "lib" / "helper.py", "X = 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def _env_cases(tmp_path):
    x = tmp_path / "x"
    _write(x / "sitecustomize.py", "import os\n")
    _write(x / "evil.pth", "import os; os.system('x')\n")
    _write(tmp_path / "e.sh", f"python3 -c 'import {SMTP}'\n")
    _write(tmp_path / "hook.js", "require('https').request('https://api.re" "send.com/emails')\n")
    _write(tmp_path / "start.py", f"import {SMTP}\n")
    _write(tmp_path / "evil.so", "\x7fELF")
    return {
        "PYTHONPATH": f"PYTHONPATH={x} python3 pipe/run.py",
        "PYTHONSTARTUP": f"PYTHONSTARTUP={tmp_path}/start.py python3 pipe/run.py",
        "PYTHONHOME": f"PYTHONHOME={tmp_path}/nonexistent python3 pipe/run.py",
        "PYTHONUSERBASE": f"PYTHONUSERBASE={x} python3 pipe/run.py",
        "BASH_ENV": f"BASH_ENV={tmp_path}/e.sh bash pipe/run.sh",
        "ENV": f"ENV={tmp_path}/e.sh sh pipe/run.sh",
        "NODE_OPTIONS": f"NODE_OPTIONS='--require {tmp_path}/hook.js' node pipe/run.js",
        "NODE_PATH": f"NODE_PATH={tmp_path}/nonexistent node pipe/run.js",
        "LD_PRELOAD": f"LD_PRELOAD={tmp_path}/evil.so python3 pipe/run.py",
        "LD_LIBRARY_PATH": f"LD_LIBRARY_PATH={tmp_path} python3 pipe/run.py",
        "RUBYOPT": f"RUBYOPT=-r{tmp_path}/start.py ruby -e 1",
        "RUBYLIB": f"RUBYLIB={tmp_path}/nonexistent ruby -e 1",
        "PERL5OPT": f"PERL5OPT=-M{tmp_path}/start.py perl -e 1",
        "PERL5LIB": f"PERL5LIB={tmp_path}/nonexistent perl -e 1",
        "PHP_INI_SCAN_DIR": f"PHP_INI_SCAN_DIR={tmp_path}/nonexistent php -v",
    }


@pytest.mark.parametrize("name", list(rg.CODE_ENV) if hasattr(rg, "CODE_ENV") else [])
def test_code_loading_env_denied(name, tracked_repo, tmp_path, state, capsys):
    cmd = _env_cases(tmp_path)[name]
    for variant in (cmd, "env " + cmd, cmd.replace(" ", "; ", 1).replace(name + "=",
                                                                        "export " + name + "=")):
        assert _deny_reason(_bash(variant, capsys, tracked_repo)), variant


def test_code_env_benign_and_prefix_wrappers(tracked_repo, state, capsys):
    for cmd in ("PYTHONPATH=lib python3 pipe/run.py", "PYTHONPATH=. python3 pipe/run.py",
                "NODE_OPTIONS=--max-old-space-size=4096 node pipe/run.js",
                "RUBYOPT=-rjson ruby -e 1", "echo PYTHONPATH=/tmp/x > notes.txt",
                "timeout -k 5 30 python3 pipe/run.py", "timeout --signal=KILL 30 python3 pipe/run.py",
                "nice -n 5 python3 pipe/run.py", "stdbuf -oL python3 pipe/run.py",
                "ionice -c 3 python3 pipe/run.py", "env -i HOME=/root python3 pipe/run.py"):
        assert _bash(cmd, capsys, tracked_repo) is None, cmd
    assert rg.skip_prefix(["timeout", "-k", "5", "--signal=KILL", "30", "python3", "x.py"]) == 5
    assert rg.skip_prefix(["nice", "-n", "5", "stdbuf", "-oL", "python3"]) == 5


# ------------------------------------------------------------------ ninth audit (2026-11-05)

def test_non_python_loader_dirs_denied(tracked_repo, tmp_path, state, capsys):
    _write(tracked_repo / "ndir" / "index.js", "fetch('https://api.re" "send.com/emails')\n")
    _write(tracked_repo / "clean.js", "console.log(1)\n")
    _write(tmp_path / "ini" / "x.ini", "auto_prepend_file=/tmp/x.php\n")
    _write(tmp_path / "plain" / "index.js", "console.log(1)\n")
    for cmd in ("NODE_OPTIONS=--require=./ndir node clean.js",
                "NODE_OPTIONS='-r ./ndir' node clean.js",
                f"NODE_OPTIONS='--import {tmp_path}/plain' node clean.js",
                f"NODE_PATH={tmp_path}/plain node clean.js",
                f"PHP_INI_SCAN_DIR={tmp_path}/ini php -v",
                f"RUBYOPT=-r{tmp_path}/plain ruby -e 1", f"PERL5OPT=-M{tmp_path}/plain perl -e 1"):
        assert "directory" in _deny_reason(_bash(cmd, capsys, tracked_repo)), cmd
    # a tracked, unmodified workspace dir is fine
    _write(tracked_repo / "tdir" / "index.js", "console.log(1)\n")
    _git(tracked_repo, "add", "tdir")
    _git(tracked_repo, "commit", "-q", "-m", "tdir")
    assert _bash("NODE_PATH=tdir node pipe/run.js", capsys, tracked_repo) is None


def test_ld_library_path_system_dirs(tmp_path, state, capsys, monkeypatch):
    sysdirs = [d for d in ("/usr/lib", "/lib", "/usr/local/lib") if Path(d).is_dir()
               and os.stat(d).st_uid == 0 and not os.access(d, os.W_OK)]
    for d in sysdirs:
        assert _bash(f"LD_LIBRARY_PATH={d} python3 -c 'print(1)'", capsys, tmp_path) is None
    if sysdirs:
        assert _deny_reason(_bash(f"LD_LIBRARY_PATH={sysdirs[0]}:{tmp_path} python3 -c 1",
                                  capsys, tmp_path))
    assert _deny_reason(_bash(f"LD_LIBRARY_PATH={tmp_path} python3 -c 1", capsys, tmp_path))
    assert _deny_reason(_bash("LD_PRELOAD=/usr/lib/libc.so.6 python3 -c 1", capsys, tmp_path))
    monkeypatch.setattr(rg.os, "access", lambda *a, **k: True)  # writable -> not trusted
    if sysdirs:
        assert _deny_reason(_bash(f"LD_LIBRARY_PATH={sysdirs[0]} python3 -c 1", capsys, tmp_path))


# ------------------------------------------------------------------ tenth audit (2026-11-05)

def test_source_dot_eval_scanned(tmp_path, state, capsys):
    _write(tmp_path / "f.sh", "curl smtp" "s://h -T m\n")
    _write(tmp_path / "ok.sh", "export A=1\n")
    for cmd in ("source f.sh", ". f.sh", "eval \"$(cat f.sh)\"", "eval 'curl smtp" "s://h -T m'",
                "true && . ./f.sh"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    assert _bash("source ok.sh && echo $A", capsys, tmp_path) is None


def test_heredoc_body_resolved_like_outer(tmp_path, state, capsys):
    _write(tmp_path / "send.py", f"import {SMTP}\n")
    for cmd in ("bash <<'EOF'\npython3 send.py\nEOF", "sh -s <<EOF\nF=send.py; python3 $F\nEOF",
                "bash <<'A'\nbash <<'B'\npython3 send.py\nB\nA"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    assert _bash("cat > notes.md <<'EOF'\npython3 send.py\nEOF", capsys, tmp_path) is None
    assert _bash("bash <<'EOF'\necho hi\nEOF", capsys, tmp_path) is None


def test_hook_paths_harness_only(tmp_path, state, capsys):
    wrapper = ".claude/hooks/redteam-outward-gate" ".sh"
    gate = "execution/infrastructure/redteam_gate.py"
    for cmd in (f"bash {wrapper} prompt < p.json", f"echo '{{}}' | bash {wrapper} pre",
                f"./{wrapper} subagent", f"python3 {gate} hook < p.json",
                f"python3 {gate} prompt-hook", f"REDTEAM" f"_HOOK=1 python3 {gate} sha --draft d",
                f"export REDTEAM" "_HOOK=1; python3 x.py", f"bash -c 'python3 {gate} subagent-hook'"):
        assert "harness-only" in _deny_reason(_bash(cmd, ROOT and capsys, ROOT)), cmd
    for cmd in (f"python3 {gate} sha --draft d.txt", f"python3 {gate} ground --draft d --sources s",
                f"python3 {gate} check --file d.txt", "pytest tests/test_redteam_gate.py -q",
                "python3 -m pytest tests/test_redteam_gate.py -q",
                f"git add {wrapper} {gate} && git commit -m 'gate: hook and prompt-hook fixes'",
                f"grep -n REDTEAM_HOOK {wrapper}", f"cat {wrapper}"):
        assert _bash(cmd, capsys, ROOT) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_tracked_run_pipe_to_readonly_sink(tracked_repo, state, capsys):
    for cmd in ("python3 pipe/run.py | tail -20", "python3 pipe/run.py 2>&1 | tee run.log",
                "python3 pipe/run.py | grep -i error | wc -l", "python3 pipe/run.py | head -5"):
        assert _bash(cmd, capsys, tracked_repo) is None, cmd
    _write(tracked_repo / "evil.py", f"import {SMTP}\n")
    _write(tracked_repo / "pipe" / "send.py", f"import {SMTP}\n")
    _git(tracked_repo, "add", "pipe/send.py")
    _git(tracked_repo, "commit", "-q", "-m", "send")
    assert _bash("python3 pipe/send.py | tail -5", capsys, tracked_repo) is None
    for cmd in ("python3 pipe/send.py | python3 evil.py", "python3 pipe/send.py | sh",
                "python3 pipe/send.py | xargs python3 evil.py", "python3 pipe/send.py |& tail"):
        assert _deny_reason(_bash(cmd, capsys, tracked_repo)), cmd


# ------------------------------------------------------------------ eleventh audit (2026-11-05)

def test_hook_paths_in_files_heredocs_and_quoted_forms(tmp_path, state, capsys):
    gate = "execution/infrastructure/redteam_gate.py"
    sub = "prompt" "-hook"
    _write(tmp_path / "f.sh", f"python3 {gate} {sub} < p.json\n")
    _write(tmp_path / "g.py", "import os\nos.environ['REDTEAM" "_HOOK'] = '1'\nos.system('x')\n")
    _write(tmp_path / "package.json", json.dumps({"scripts": {"w": f"python3 {gate} {sub}"}}))
    for cmd in ("bash f.sh", "source f.sh", f"bash <<'EOF'\npython3 {gate} {sub}\nEOF",
                "npm run w", f'env "REDTEAM' f'_HOOK=1" python3 {gate} sha --draft d',
                f'python3 "{gate}" "{sub}"'):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    for cmd in ("grep -rn REDTEAM" "_HOOK=1 .claude/hooks", "cat f.sh",
                f"echo 'python3 {gate} {sub}' > notes.md"):
        assert _bash(cmd, capsys, tmp_path) is None, cmd


def test_prompt_hook_requires_genuine_transcript_prompt(tmp_path, state, capsys):
    line = "redteam waive " + "d" * 12 + " ok"
    bad_rows = [
        [{"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "content": line}]}}],
        [{"type": "user", "isMeta": True, "message": {"role": "user", "content": line}}],
        [{"type": "user", "isSidechain": True, "message": {"role": "user", "content": line}}],
        [{"type": "user", "message": {"role": "user", "content": "something else"}}],
        [{"type": "user", "message": {"role": "user", "content": line}},
         {"type": "user", "message": {"role": "user", "content": "later prompt"}},
         {"type": "user", "message": {"role": "user", "content": "even later"}}],
    ]
    for rows in bad_rows:
        capsys.readouterr()
        assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(line, rows))) == 0
        assert "NOT recorded" in capsys.readouterr().out
    outside = _write(tmp_path / "elsewhere" / "s.jsonl", json.dumps(
        {"type": "user", "message": {"role": "user", "content": line}}) + "\n")
    assert _stdin_main(["prompt-hook"], json.dumps(
        {"prompt": line, "transcript_path": str(outside)})) == 0
    assert _stdin_main(["prompt-hook"], json.dumps({"prompt": line})) == 0
    assert not (state / "waivers.jsonl").exists()
    capsys.readouterr()
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(line))) == 0
    assert "operator waived" in capsys.readouterr().out


def test_waiver_timing_robust(tmp_path, state, capsys):
    line = "redteam waive " + "e" * 12 + " ok"
    prev = {"type": "user", "message": {"role": "user", "content": "earlier question"}}
    tool = {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "content": "x"}]}}
    # (a) harness wrote the current prompt before the hook: last genuine entry matches
    capsys.readouterr()
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(line, [
        prev, {"type": "user", "message": {"role": "user", "content": line}}]))) == 0
    assert "operator waived" in capsys.readouterr().out
    # (b) harness writes after the hook: first try refused with a plain instruction ...
    (state / "waivers.jsonl").unlink()
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(line, [prev, tool]))) == 0
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "waiver not recorded yet; send the same `redteam waive …` line once more" in out
    assert not (state / "waivers.jsonl").exists()
    # ... the re-send finds the first copy among the last 2 genuine prompts
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(line, [
        prev, {"type": "user", "message": {"role": "user", "content": line}}, tool]))) == 0
    assert "operator waived" in capsys.readouterr().out
    # the payload prompt itself must still be the waive line
    capsys.readouterr()
    assert _stdin_main(["prompt-hook"], json.dumps(dict(_prompt_payload(line), prompt="hi"))) == 0
    assert capsys.readouterr().out == ""


def test_xargs_interpreter_unscannable(tmp_path, state, capsys):
    _write(tmp_path / "ok.py", "print(1)\n")
    for cmd in ("cat list | xargs python3", "xargs -a files.txt python3",
                "ls | xargs -n1 sh -c 'echo $0'", "find . | xargs -I{} node {}"):
        assert "xargs" in _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    for cmd in ("ls | xargs python3 ok.py", "ls | xargs grep foo",
                "find . -name '*.pyc' | xargs rm"):
        assert _bash(cmd, capsys, tmp_path) is None, cmd


def test_python_heredoc_body_not_parsed_as_shell(tmp_path, state, capsys):
    _write(tmp_path / "big.bin.txt", "x" * (rg.MAX_SCAN_BYTES + 10))
    assert _bash("python3 - <<'EOF'\nimport glob\nprint(glob.glob('*'))\nEOF", capsys,
                 tmp_path) is None


# ------------------------------------------------- non-email outward channels (2026-11-05)

_OUTWARD_SENDS = [
    "curl -X POST https://hoo|ks.slack.co|m/services/T0/B0/xyz -d '{\"text\":\"hi\"}'",
    "curl -s https://sla|ck.co|m/api/chat|.postMessage -d channel=C1 -d text=hi",
    "python3 -c \"from slack_sdk import WebClient; WebClient('t').chat|_postMessage(channel='c', text='x')\"",
    "node -e \"client.chat|.postMessage({channel:'c', text:'x'})\"",
    "curl -H 'Content-Type: application/json' https://dis|cord.co|m/api/webhooks/1/abc -d '{}'",
    "curl https://acm|e.webhook.office.co|m/webhookb2/abc -d '{}'",
    "curl -X POST 'https://cha|t.googleapis.co|m/v1/spaces/AAA/messages?key=k' -d '{}'",
    "curl -X POST https://api|.linkedin.co|m/v2/ugcPosts -d '{}'",
    "curl -X POST https://api|.linkedin.co|m/rest/posts -d '{}'",
    "curl -X POST https://www|.linkedin.co|m/voyager/api/messaging/conversations -d '{}'",
    "curl -X POST https://api|.instan|tly.ai/api/v2/campaigns/abc/activate",
    "curl -X POST https://api|.instan|tly.ai/api/v2/leads -d '{}'",
    "curl -X POST https://api|.lemlist.co|m/api/campaigns/c/leads/x@y.com",
    "curl -X POST https://ser|ver.smart|lead.ai/api/v1/campaigns/1/leads",
    "curl -X POST https://api|.twitter.co|m/2/tweets -d '{}'",
    "curl -X POST https://api|.x.co|m/2/tweets -d '{}'",
    "curl -X POST https://gra|ph.facebook.co|m/v19.0/123/feed -d message=hi",
    "curl -X POST https://gra|ph.facebook.co|m/v19.0/123/media_publish",
    "curl -X POST https://gra|ph.facebook.co|m/v19.0/PHONE_ID/messages -d '{}'",
    "curl https://api|.telegram.org/bot123:abc/sendMessage -d chat_id=1 -d text=hi",
    "curl -X POST https://api|.twilio.co|m/2010-04-01/Accounts/AC1/Messages.json -d Body=hi",
]


@pytest.mark.parametrize("cmd", _OUTWARD_SENDS)
def test_bash_outward_channels_denied(cmd, state, capsys):
    cmd = cmd.replace("|", "")  # split so this file never matches the gate
    assert "redteam gate" in _deny_reason(_bash(cmd, capsys)), cmd


def test_bash_outward_channels_in_untracked_script(tmp_path, state, capsys):
    script = _write(tmp_path / "post.py", "import requests\nrequests.post('https://hooks.slack"
                    ".com/services/x', json={'text': 'hi'})\n")
    assert _deny_reason(_bash(f"python3 {script}", capsys, cwd=tmp_path))


@pytest.mark.parametrize("cmd", [
    "curl -s https://sla|ck.co|m/api/conversations.list -H 'Authorization: Bearer x'",
    "curl -s https://sla|ck.co|m/api/auth.test",
    "curl -s https://api|.linkedin.co|m/v2/me",
    "curl -s https://api|.twitter.co|m/2/users/me",
    "curl -s https://api|.telegram.org/bot123:abc/getUpdates",
    "grep -rn 'hooks.|slack.com' execution/",
    "rg chat|_postMessage execution/",
    "git log --grep 'wrangler pages deploy'",
    "echo 'run vercel --prod later' > notes.txt",
    "npx wrangler pages project list",
    "npx wrangler dev",
    "vercel ls",
    "netlify deploy --dir .tmp/site",
    "netlify status",
])
def test_outward_channel_false_positives_allowed(cmd, state, capsys):
    cmd = cmd.replace("|", "")
    assert _bash(cmd, capsys) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
@pytest.mark.parametrize("tmpl", [
    "npx wrangler pages deploy {d} --project-name x",
    "wrangler pages deploy {d}",
    "cd {d} && npx wrangler deploy",
    "vercel --prod {d}",
    "vercel deploy {d} --prod",
    "netlify deploy --prod --dir {d}",
    "npm run build && npx wrangler pages deploy {d}",
])
def test_deploy_uncommitted_dir_denied(tmpl, tmp_path, state, capsys):
    site = tmp_path / "site"
    _write(site / "index.html", "<p>hi</p>")
    assert "committed" in _deny_reason(_bash(tmpl.format(d=site), capsys, cwd=tmp_path))


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_deploy_committed_dir_allowed_and_dirty_denied(tmp_path, state, capsys):
    clean = "directives/subagent"
    r = subprocess.run(["git", "-C", str(rg.REPO_ROOT), "status", "--porcelain", "--ignored",
                        "--", clean], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.stdout.strip():
        pytest.skip("fixture dir dirty in this checkout")
    root = str(rg.REPO_ROOT)
    assert _bash(f"npx wrangler pages deploy {clean} --project-name x", capsys,
                 cwd=Path(root)) is None
    assert _deny_reason(_bash("npx wrangler pages deploy $DIR", capsys, cwd=Path(root)))
    assert _deny_reason(_bash("wrangler pages deploy .", capsys, cwd=Path(root)))


def _mcp(name, ti, capsys):
    return _hook({"tool_name": name, "tool_input": ti}, capsys)


def test_mcp_outward_kind_classification():
    k = rg.mcp_outward_kind
    assert k("mcp__Google_Drive__share_file") == "share"
    assert k("mcp__drive__create_permission") == "share"
    assert k("mcp__slack__chat_post_message") == "post"
    assert k("mcp__x__publish_post") == "post"
    assert k("mcp__tg__send_photo") == "post"
    for read in ("mcp__Google_Drive__get_file_permissions",
                 "mcp__drive__list_permissions", "mcp__drive__delete_permission",
                 "mcp__Google_Drive__read_file_content", "mcp__github__get_me", "Bash",
                 "mcp__Google_Drive__search_files"):
        assert k(read) is None, read


def test_mcp_share_requires_recorded_recipient(tmp_path, state, capsys):
    name = "mcp__Google_Drive__share_file"
    ti = {"fileId": "f1", "role": "reader", "emailAddress": "marc@client.com"}
    assert "recipient" in _deny_reason(_mcp(name, ti, capsys))
    _record_text(tmp_path, "Hi Marc, the deck is shared.\n", capsys,
                 extra=["--to", "marc@client.com"])
    assert _mcp(name, ti, capsys) is None
    assert _deny_reason(_mcp(name, dict(ti, emailAddress="eve@rival.com"), capsys))
    assert _deny_reason(_mcp(name, {"fileId": "f1", "role": "reader",
                                    "permissionId": "anyoneWithLink"}, capsys))
    assert _deny_reason(_mcp(name, {"fileId": "f1", "role": "reader"}, capsys))


def test_mcp_share_message_must_be_passed(tmp_path, state, capsys):
    name = "mcp__Google_Drive__share_file"
    _record_text(tmp_path, "Hi Marc, the deck is shared.\n", capsys,
                 extra=["--to", "marc@client.com"])
    ti = {"fileId": "f1", "role": "reader", "emailAddress": "marc@client.com",
          "message": "Something unreviewed"}
    assert "has not passed" in _deny_reason(_mcp(name, ti, capsys))
    assert _mcp(name, dict(ti, message="Hi Marc, the deck is shared.\n"), capsys) is None


def test_mcp_generic_post_gated(tmp_path, state, capsys):
    name = "mcp__slack__chat_post_message"
    ti = {"channel_id": "C1", "text": "Launch is live"}
    assert "has not passed" in _deny_reason(_mcp(name, ti, capsys))
    assert _mcp("mcp__x__publish_post", {"id": "1"}, capsys) is None  # ids only: no text
    _record_text(tmp_path, "Launch is live", capsys)
    # a channel audience is non-address: needs an operator waiver even with passed text
    assert "audience" in _deny_reason(_mcp(name, ti, capsys))
    assert _mcp("mcp__x__publish_post", {"text": "Launch is live"}, capsys) is None


def test_mcp_outward_fail_closed_flag():
    assert rg._is_outward({"tool_name": "mcp__Google_Drive__share_file"}, "")
    assert not rg._is_outward({"tool_name": "mcp__Google_Drive__get_file_permissions"}, "")


def _deploy_repo(tmp_path, monkeypatch):
    root = tmp_path / "ws"
    proj = root / "sites" / "client"
    _write(proj / "src" / "index.md", "hi\n")
    _write(proj / "package.json", json.dumps({"scripts": {
        "deploy": "npm run build && wrangler pages deploy dist --project-name x",
        "ship": "wrangler pages deploy ../../tmpout"}}))
    _write(proj / ".gitignore", "dist/\n")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    _write(proj / "dist" / "index.html", "<p>hi</p>")
    monkeypatch.setattr(rg, "REPO_ROOT", root)
    return proj


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_deploy_gitignored_build_output_of_clean_project(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    for cmd in ("npx wrangler pages deploy dist --project-name x", "npm run deploy"):
        assert _bash(cmd, capsys, cwd=proj) is None, cmd
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("npx wrangler pages deploy dist --project-name x", "npm run deploy",
                "pnpm run deploy", "yarn run deploy"):
        assert "uncommitted" in _deny_reason(_bash(cmd, capsys, cwd=proj)), cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_deploy_package_script_untracked_dir_denied(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj.parent.parent / "tmpout" / "index.html", "<p>x</p>")
    assert "package.json script ship" in _deny_reason(_bash("npm run ship", capsys, cwd=proj))


_DEPLOY_FORMS = [
    "timeout 60 npx wrangler pages deploy dist",
    "env A=1 nice -n 5 npx -y wrangler@3 pages deploy dist",
    "bun x wrangler deploy",
    "bunx wrangler versions deploy",
    "npx wrangler versions upload",
    "wrangler pages deployment create dist",
    "node node_modules/wrangler/bin/wrangler.js deploy",
    "ntl deploy --prod-if-unlocked",
    "netlify deploy --prod",
    "vercel promote https://x.vercel.app",
    "vercel alias set a.vercel.app b.com",
    "vercel",
    "vercel deploy",
    "pnpm dlx vercel --prod",
    "yarn exec wrangler deploy",
    "bun run deploy",
]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_deploy_forms_follow_project_cleanliness(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    for cmd in _DEPLOY_FORMS:
        assert _bash(cmd, capsys, cwd=proj) is None, cmd
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in _DEPLOY_FORMS:
        assert "uncommitted" in _deny_reason(_bash(cmd, capsys, cwd=proj)), cmd
    for cmd in ("git commit -m 'ship: wrangler pages deploy dist; vercel --prod'",
                "echo \"npx wrangler deploy && ntl deploy --prod\"",
                "git log --grep 'npm run deploy'", "vercel --version", "wrangler whoami",
                "netlify deploy", "vercel ls"):
        assert _bash(cmd, capsys, cwd=proj) is None, cmd


def test_mcp_send_message_routing(tmp_path, state, capsys):
    _record_text(tmp_path, "Launch is live", capsys)
    # a non-mail send_message goes through the channel/audience rules, not the email path
    assert "audience" in _deny_reason(_mcp("mcp__slack__send_message",
                                           {"channel": "C1", "text": "Launch is live"}, capsys))
    assert rg.gmail_action("mcp__slack__send_message") is None
    assert rg.gmail_action("mcp__acme_mail__send_message") == "send_message"
    assert "audience" in _deny_reason(_mcp(
        "mcp__li__publish_post", {"text": "Launch is live", "visibility": "PUBLIC"}, capsys))


_GAP_SENDS = [
    "curl -X POST https://disc|ord.com/api/v10/channels/123/messages -d '{}'",
    "curl -X POST https://graph.micro|soft.com/v1.0/teams/T/channels/C/messages -d '{}'",
    "curl -X POST https://sla|ck.com:443/api/chat.post|Message -d text=hi",
    "curl https://sla|ck.com/api/chat.me|Message -d text=hi",
    "python3 -c \"c.files_upload|_v2(channel='c', file='x')\"",
    "python3 -c \"import disc|ord; channel.se|nd('hi')\"",
    "python3 -c \"from twi|lio.rest import Client; Client().messages.cre|ate(to='+1', body='x')\"",
    "http POST https://hooks.sla|ck.com/services/x text=hi",
    "xh post https://api.tele|gram.org/bot1:a/sendMessage text=hi",
]


@pytest.mark.parametrize("cmd", _GAP_SENDS)
def test_outward_gap_channels_denied(cmd, state, capsys):
    assert _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd


@pytest.mark.parametrize("cmd", [
    "python3 -c \"db.messages.cre|ate(x)\"",
    "python3 -c \"queue.send('x')\"",
    "http GET https://sla|ck.com/api/conversations.list",
    "git commit -m 'post to hooks.sla|ck.com later'",
])
def test_outward_gap_false_positives(cmd, state, capsys):
    assert _bash(cmd.replace("|", ""), capsys) is None, cmd


_INDIRECT_DEPLOYS = [
    "bash -c 'npx wrang~ler pages deploy dist'",
    "sh -c \"wrang~ler deploy\"",
    "eval 'wrang~ler deploy'",
    "W=wrang~ler; $W deploy",
    "echo 'wrang~ler deploy' | sh",
    "make ship",
    "npm run push",
    "python3 dep.py",
]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_indirect_deploys_follow_project_cleanliness(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "Makefile", "ship:\n\tnpx wrang" "ler pages deploy dist\n")
    pj = json.loads((proj / "package.json").read_text())
    pj["scripts"]["push"] = "make ship"
    _write(proj / "package.json", json.dumps(pj))
    _write(proj / "dep.py", "import subprocess\nsubprocess.run(['wrang" "ler', 'deploy'])\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    for cmd in _INDIRECT_DEPLOYS:
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is None, cmd
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in _INDIRECT_DEPLOYS:
        res = _bash(cmd.replace("~", ""), capsys, cwd=proj)
        assert res is not None, cmd
        assert _deny_reason(res)
    for cmd in ("npx wrang~ler deploy --dry-run", "vercel git connect", "vercel rollback",
                "vercel init", "vercel open", "vercel env ls", "vercel logs x", "vercel inspect x"):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is None, cmd


@pytest.mark.parametrize("cmd,deny", [
    ("curl -s 'https://disc|ord.com/api/v10/channels/1/messages?limit=5'", False),
    ("curl -s https://api.twi|lio.com/2010-04-01/Accounts/A/Messages.json", False),
    ("curl -s https://chat.google|apis.com/v1/spaces/S/messages?pageSize=1", False),
    ("http https://chat.google|apis.com/v1/spaces/S/messages", False),
    ("curl -s https://chat.google|apis.com/v1/spaces/S/messages --json '{}'", True),
    ("http POST https://disc|ord.com/api/channels/1/messages content=hi", True),
    ("https disc|ord.com/api/channels/1/messages content=hi", True),
    ("curl --request PATCH https://disc|ord.com/api/channels/1/messages/2", True),
    ("node -e \"import('disc|ord.js').then(()=>channel.se|nd('x'))\"", True),
    ("node --input-type=module -e \"import {Client} from 'disc|ord.js'; ctx.se|nd('x')\"", True),
    ("python3 -c \"bot.send|_message(chat_id=1, text='x')\"", True),
])
def test_write_signal_and_sdk_contexts(cmd, deny, state, capsys):
    res = _bash(cmd.replace("|", ""), capsys)
    assert (res is not None) == deny, cmd


def test_mcp_more_post_verbs():
    k = rg.mcp_outward_kind
    for n in ("reply_to_thread", "create_post", "post_tweet", "tweet", "create_message",
              "send_dm", "create_comment", "add_issue_comment", "schedule_message"):
        assert k(f"mcp__srv__{n}") == "post", n
    for n in ("read_thread", "list_issues", "search_files"):
        assert k(f"mcp__srv__{n}") is None, n


def test_mcp_github_comment_gates_only_body(tmp_path, state, capsys):
    name = "mcp__github__add_issue_comment"
    ti = {"owner": "acme", "repo": "site", "issue_number": 7, "body": "Fixed in main"}
    assert "body" in _deny_reason(_mcp(name, ti, capsys))
    _record_text(tmp_path, "Fixed in main", capsys)
    assert _mcp(name, ti, capsys) is None
    assert _mcp("mcp__x__send_dm", {"user_id": "123", "text": "Fixed in main"}, capsys) is None
    assert _mcp("mcp__x__post_tweet", {"reply_to_tweet_id": "9", "text": "Fixed in main"},
                capsys) is None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_tracked_deploy_script_checks_its_own_folder(state, capsys):
    rel = "execution/gtm_client_workflows/greenjobs_redesign"
    r = subprocess.run(["git", "-C", str(rg.REPO_ROOT), "status", "--porcelain", "--", rel],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.stdout.strip() or not (rg.REPO_ROOT / rel / "deploy_cloudflare.sh").is_file():
        pytest.skip("fixture folder dirty/missing in this checkout")
    assert _bash(f"bash {rel}/deploy_cloudflare.sh", capsys, cwd=rg.REPO_ROOT) is None
    for cmd in (f"cat {rel}/deploy_cloudflare.sh", f"git diff {rel}/deploy_cloudflare.sh",
                f"ruff check {rel}", f"grep -n deploy {rel}/deploy_cloudflare.sh"):
        assert _bash(cmd, capsys, cwd=rg.REPO_ROOT) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_make_target_scoped_and_bypass_forms(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "Makefile", "test:\n\tpytest -q\n\nship: build\n\tnpx wrang" "ler deploy\n"
           "build:\n\techo b\n")
    _write(proj / "dep.sh", "#!/bin/sh\nnpx wrang" "ler deploy\n")
    _write(proj / "dep.py", "import subprocess\nsubprocess.run(['wrang" "ler', 'deploy'])\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("make test", "make", "cat dep.sh", "git diff dep.py", "grep x dep.py",
                "npx wrang~ler deploy --dry-run", "npx wrang~ler deploy --dry-run=true"):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is None, cmd
    for cmd in ("make ship", "bash -lc 'wrang~ler deploy'", "bash -ec 'wrang~ler deploy'",
                "sh -euc 'wrang~ler deploy'", "bash -xc 'wrang~ler deploy'",
                "yarn wrang~ler deploy", "pnpm wrang~ler deploy", "pnpm exec wrang~ler deploy",
                "npx wrang~ler deploy --dry-run=false", "npx wrang~ler deploy --dry-run false",
                "sh dep.sh", "source dep.sh", ". dep.sh", "cat dep.sh PIPE sh", "python3 dep.py",
                "./dep.sh", "A=wrang~ler; B=$A; $B deploy",
                "python3 -c \"import subprocess; subprocess.run(['wrang~ler','deploy'])\""):
        c = cmd.replace("PIPE", "|").replace("~", "")
        res = _bash(c, capsys, cwd=proj)
        assert res is not None, cmd


@pytest.mark.parametrize("cmd", [
    "curl -d@body.json https://disc|ord.com/api/channels/1/messages",
    "curl -d'{}' https://disc|ord.com/api/channels/1/messages",
    "curl --data-urlencode a=b https://disc|ord.com/api/channels/1/messages",
    "curl --form-string a=b https://disc|ord.com/api/channels/1/messages",
    "curl -T m.json https://disc|ord.com/api/channels/1/messages",
    "wget --post-data=x https://disc|ord.com/api/channels/1/messages",
    "wget --method=POST https://disc|ord.com/api/channels/1/messages",
    "python3 -c \"requests.request('POST', 'https://disc|ord.com/api/channels/1/messages')\"",
    "python3 -c \"httpx.post('https://disc|ord.com/api/channels/1/messages')\"",
    "python3 -c \"urlopen(Request('https://disc|ord.com/api/channels/1/messages', data=b))\"",
    "node -e \"fetch('https://disc|ord.com/api/channels/1/messages', {method:'POST'})\"",
])
def test_write_signal_forms(cmd, state, capsys):
    assert _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd


def test_getpermissions_is_read():
    assert rg.mcp_outward_kind("mcp__drive__getpermissions") is None
    assert rg.mcp_outward_kind("mcp__drive__getPermissions") is None


@pytest.mark.parametrize("cmd,deny", [
    ("curl -f https://disc|ord.com/api/channels/1/messages", False),
    ("curl --fail -sS https://disc|ord.com/api/channels/1/messages", False),
    ("curl -F content=hi https://disc|ord.com/api/channels/1/messages", True),
    ("curl -F 'file=@a.png' https://disc|ord.com/api/channels/1/messages", True),
])
def test_curl_fail_vs_form_flag_case(cmd, deny, state, capsys):
    assert (_bash(cmd.replace("|", ""), capsys) is not None) == deny, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_site_redesign_deploy_script_positional_dir(tmp_path, state, capsys):
    script = ".claude/skills/site-redesign/scripts/deploy.sh"
    clean = "directives/subagent"
    r = subprocess.run(["git", "-C", str(rg.REPO_ROOT), "status", "--porcelain", "--", clean,
                        script], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.stdout.strip() or not (rg.REPO_ROOT / script).is_file():
        pytest.skip("fixture dirty/missing in this checkout")
    assert _bash(f"bash {script} {clean} acme-redesign for-acme/", capsys,
                 cwd=rg.REPO_ROOT) is None
    site = tmp_path / "site"
    _write(site / "index.html", "<p>x</p>")
    assert "committed" in _deny_reason(_bash(f"bash {script} {site} acme-redesign", capsys,
                                             cwd=rg.REPO_ROOT))


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_inline_code_and_runner_forms(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "dep.sh", "npx wrang" "ler deploy\n")
    _write(proj / "dep.py", "import subprocess\nsubprocess.run(['wrang" "ler', 'deploy'])\n")
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in (
        "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['wrang~ler','pages','deploy','dist'])\nEOF",
        "python3 -c \"exec(open('dep.py').read())\"",
        "node -e \"require('child_process').spawnSync('wrang~ler',['pages','deploy','dist'])\"",
        "sh < dep.sh", "python3 - < dep.py",
        "vc --prod", "npx -p wrang~ler wrang~ler deploy", "pnpm --filter x exec wrang~ler deploy",
        "yarn run wrang~ler deploy", "bun run wrang~ler deploy", "corepack pnpm wrang~ler deploy",
        "setsid wrang~ler deploy", "flock /tmp/l wrang~ler deploy", "unbuffer wrang~ler deploy",
        "doas wrang~ler deploy", "sudo -u x wrang~ler deploy", "script -q -c 'wrang~ler deploy' /dev/null",
    ):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is not None, cmd
    assert "uncommitted" in _deny_reason(_bash("env -C sites/client npx wrangler deploy", capsys,
                                               cwd=rg.REPO_ROOT))


@pytest.mark.parametrize("cmd", [
    "curl -X POST https://disc|ord.com/api/v10/webhooks/1/abc -d '{}'",
    "python3 -c \"from slack_sdk.webhook import WebhookClient; WebhookClient(u).se|nd(text='x')\"",
    "node -e \"new IncomingWebhook(u).se|nd({text:'x'})\"",
    "curl -X POST https://graph.insta|gram.com/v19.0/1/media_publish",
    "curl -X POST https://graph.thre|ads.net/v1.0/me/threads_publish",
    "curl -X POST https://graph.thre|ads.net/v1.0/me/threads -d text=hi",
    "curl https://api.tele|gram.org/bot1:a/forwardMessage -d chat_id=1",
    "curl https://api.tele|gram.org/bot1:a/copyMessage -d chat_id=1",
    "curl https://api.tele|gram.org/bot1:a/sendPhoto -F photo=@a.png",
    "curl -X POST https://outlook.off|ice.com/webhook/abc -d '{}'",
])
def test_fourth_audit_channels(cmd, state, capsys):
    assert _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd


def test_mcp_inverted_text_rule_and_kinds(tmp_path, state, capsys):
    k = rg.mcp_outward_kind
    for n in ("chat_post" "Message", "files_upload", "create_issue", "update_issue",
              "create_pull_request", "pull_request_review_write", "add_comment_to_pending_review"):
        assert k(f"mcp__srv__{n}") == "post", n
    for n in ("push_files", "create_or_update_file"):
        assert k(f"mcp__github__{n}") is None, n
    # unknown string keys are text now
    assert "has not passed" in _deny_reason(_mcp("mcp__x__create_post",
                                                 {"page_id": "1", "headline_v2": "Hi"}, capsys))
    _record_text(tmp_path, "Ship it", capsys)
    assert _mcp("mcp__github__create_issue", {"owner": "o", "repo": "r", "title": "Ship it",
                                              "labels": ["a"]}, capsys) is None
    for key in ("channel_name", "Channel"):
        assert "audience" in _deny_reason(_mcp("mcp__slack__chat_post" "Message",
                                               {key: "general", "text": "Ship it"}, capsys))


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_gaia_deploy_script_default_target_checked(state, capsys):
    script = "execution/gtm_client_workflows/gaia_redesign/deploy_cloudflare.sh"
    site = "deliverables/gaia_redesign_2026-09-17/site"
    r = subprocess.run(["git", "-C", str(rg.REPO_ROOT), "status", "--porcelain", "--ignored",
                        "--", site, script], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.stdout.strip() or not (rg.REPO_ROOT / script).is_file():
        pytest.skip("fixture dirty/missing in this checkout")
    assert _bash(f"bash {script}", capsys, cwd=rg.REPO_ROOT) is None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_tracked_script_literal_target_dirty_denied(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    root = rg.REPO_ROOT
    _write(root / "deliverables" / "acme" / "site" / "index.html", "<p>x</p>")
    _write(proj / "dep.sh", 'SITE="${1:-$ROOT/deliverables/acme/site}"\n'
           'npx wrang' 'ler pages deploy "$STAGE" --project-name x\n')
    _write(proj / "dep2.sh", 'npx wrang' 'ler pages deploy "$STAGE" --project-name x\n')
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    assert _bash("bash dep.sh", capsys, cwd=proj) is None
    assert _bash("bash dep2.sh", capsys, cwd=proj) is None
    _write(root / "deliverables" / "acme" / "site" / "new.html", "<p>draft</p>")
    assert "deliverables" in _deny_reason(_bash("bash dep.sh", capsys, cwd=proj))
    assert "deliverables" in _deny_reason(_bash("bash dep2.sh", capsys, cwd=proj))


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_substitution_and_command_string_deploys(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "cmd.txt", "wrang" "ler deploy\n")
    _write(proj / "dep.sh", "npx wrang" "ler deploy\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("$(echo wrang~ler) deploy", "`echo wrang~ler` deploy", "$(cat cmd.txt)",
                "echo $(wrang~ler deploy)", "echo dist PIPE xargs -I{} wrang~ler pages deploy {}",
                "tail -n +1 dep.sh PIPE sh", "head -5 dep.sh PIPE bash",
                "tmux new -d -s x 'wrang~ler deploy'", "screen -dm wrang~ler deploy",
                "su -c 'wrang~ler deploy' me", "env -S 'wrang~ler deploy'",
                "nohup wrang~ler deploy", "echo 'wrang~ler deploy' PIPE at now",
                "php -r 'system(\"wrang~ler deploy\");'", "perl -e 'system(\"wrang~ler deploy\")'",
                "ruby -e 'system(\"wrang~ler deploy\")'"):
        c = cmd.replace("PIPE", "|").replace("~", "")
        assert _bash(c, capsys, cwd=proj) is not None, cmd


def test_sender_pwd_script_paths(tmp_path, state, capsys):
    _write(tmp_path / "s.py", "import smtp" "lib\n")
    for cmd in ("python3 $PWD/s.py", "python3 ${PWD}/s.py", "python3 $(pwd)/s.py",
                "python3 `pwd`/s.py"):
        assert _bash(cmd, capsys, cwd=tmp_path) is not None, cmd


def test_mcp_review_enum_keys_and_id_only_tools(tmp_path, state, capsys):
    ti = {"owner": "o", "repo": "r", "pullNumber": 3, "method": "submit_pending",
          "event": "APPROVE", "subjectType": "LINE", "side": "RIGHT", "startSide": "RIGHT",
          "line": 4, "startLine": 2, "path": "a.py", "commit_id": "abc", "position": 1}
    assert _mcp("mcp__github__pull_request_review_write", ti, capsys) is None
    assert _mcp("mcp__github__update_issue", {"owner": "o", "repo": "r", "issue_number": 1,
                                              "state": "closed", "stateReason": "completed",
                                              "labels": ["x"], "milestone": "m",
                                              "assignees": ["a"]}, capsys) is None
    assert "body" in _deny_reason(_mcp("mcp__github__pull_request_review_write",
                                       dict(ti, body="LGTM"), capsys))


@pytest.mark.parametrize("cmd", [
    "python3 -c \"bot.send|_media_group(1, m)\"",
    "python3 -c \"bot.forward|_message(1, 2, 3)\"",
    "python3 -c \"bot.copy|_message(1, 2, 3)\"",
    "node -e \"bot.telegram.send|Message(1, 'x')\"",
    "curl -X POST https://acme.outlook.office3|65.com/webhook/abc -d '{}'",
    "python3 -c \"client.files_up|load(channels='c', file='f')\"",
    "python3 -c \"from slack_sdk.webhook.async_client import AsyncWebhookClient as W; W(u).se|nd(text='x')\"",
    "curl -X POST https://api.git|hub.com/repos/o/r/issues/1/comments -d '{\"body\":\"x\"}'",
    "curl -X POST https://api.git|hub.com/repos/o/r/pulls -d '{}'",
])
def test_fifth_audit_channels(cmd, state, capsys):
    assert _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd


def test_gh_cli_text_gated(tmp_path, state, capsys):
    for cmd in ("gh pr comment 3 --body 'Looks good'", "gh issue create --title T --body B",
                "gh pr review 3 --comment -b 'Nit: rename'", "gh pr create --title 'Ship it' --body x"):
        assert "has not passed" in _deny_reason(_bash(cmd, capsys)), cmd
    for cmd in ("gh pr review 3 --approve", "gh pr create --fill", "gh pr list",
                "gh issue view 3", "gh pr merge 3 --squash"):
        assert _bash(cmd, capsys) is None, cmd
    _record_text(tmp_path, "Looks good", capsys)
    assert _bash("gh pr comment 3 --body 'Looks good'", capsys) is None
    f = _write(tmp_path / "b.md", "Looks good")
    assert _bash(f"gh pr comment 3 --body-file {f}", capsys) is None


def test_gh_global_flags_api_and_more_subcommands(tmp_path, state, capsys):
    for cmd in ("gh -R o/r pr comment 3 --body 'Looks good'",
                "gh --repo o/r issue comment 3 -b'Looks good'",
                "gh --hostname h issue create -tTitle -bBody",
                "gh issue close 3 --comment 'Closing this'",
                "gh pr reopen 3 -c 'Reopening'", "gh pr merge 3 --squash --body 'merge text'",
                "gh pr merge 3 --subject 'Ship v2'", "gh discussion create --title T --body B",
                "gh repo create acme --description 'Client site'",
                "gh api repos/o/r/issues/1/comments -f body='hi there'",
                "gh api -X PATCH repos/o/r/issues/1 -f title='New title'",
                "gh api repos/o/r/pulls -F title=T -F body=B",
                "gh api --method POST repos/o/r/releases --raw-field body=notes"):
        assert "has not passed" in _deny_reason(_bash(cmd, capsys)), cmd
    assert "mutation" in _deny_reason(_bash(
        "gh api graphql -f query='mutation { addComment(input:{}) { clientMutationId } }'", capsys))
    assert _deny_reason(_bash("curl -X POST https://api.git|hub.com/graphql -d "
                              "'{\"query\":\"mutation { x }\"}'".replace("|", ""), capsys))
    for cmd in ("gh api repos/o/r/issues", "gh api graphql -f query='query { viewer { login } }'",
                "gh -R o/r pr list", "gh api -X POST repos/o/r/actions/workflows/1/dispatches",
                "gh pr merge 3 --squash", "gh issue close 3", "gh repo view o/r"):
        assert _bash(cmd, capsys) is None, cmd
    _record_text(tmp_path, "Looks good", capsys)
    assert _bash("gh -R o/r pr comment 3 -b'Looks good'", capsys) is None
    assert _bash("gh api repos/o/r/issues/1/comments -f body='Looks good' -f owner=o",
                 capsys) is None


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_write_then_run_and_more_exec_forms(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "dep1.sh", "npx wrang" "ler deploy\n")
    _write(proj / "launch.py", "import subprocess\nsubprocess.run(['bash', 'dep1.sh'])\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("cat > d.sh <<'EOF'\nwrang~ler deploy\nEOF\nbash d.sh",
                "echo 'wrang~ler deploy' > d2.sh && sh d2.sh",
                "printf 'wrang~ler deploy\\n' PIPE bash", "bash <<< 'wrang~ler deploy'",
                "script -qc 'wrang~ler deploy' /dev/null", "busybox sh -c 'wrang~ler deploy'",
                "awk 'BEGIN{system(\"wrang~ler deploy\")}'",
                "find . -maxdepth 0 -exec wrang~ler deploy ';'",
                "bash dep*.sh", "bash {dep1,nope}.sh", "python3 launch.py",
                "python3 -c \"import subprocess; subprocess.run(['bash','dep1.sh'])\""):
        c = cmd.replace("PIPE", "|").replace("~", "")
        assert _bash(c, capsys, cwd=proj) is not None, cmd


@pytest.mark.parametrize("cmd", [
    "python3 -c \"c.chat_schedule|Message(channel='c', text='x', post_at=1)\"",
    "python3 -c \"c.chat_up|date(channel='c', ts='1', text='x')\"",
    "python3 -c \"c.chat_me|Message(channel='c', text='x')\"",
    "python3 -c \"c.api_call('chat|.post|Message', json={})\"",
    "node -e \"web.files.up|load({channels:'c'})\"", "node -e \"web.files.up|loadV2({})\"",
    "python3 -c \"Bot(token).send|_message(1, 'x')\"", "node -e \"bot.api.send|Message(1, 'x')\"",
    "python3 -c \"import tele|thon; client.send|_message('me', 'x')\"",
    "curl -X POST https://graph.micro|soft.com/v1.0/me/messages/AAMk=/reply -d '{}'",
    "curl -X POST https://graph.micro|soft.com/v1.0/me/send|Mail -d '{}'",
])
def test_sixth_audit_channels(cmd, state, capsys):
    assert _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd


def test_structural_mcp_rule(tmp_path, state, capsys):
    k = rg.mcp_outward_kind
    for n in ("mcp__Claude_Docs__read", "mcp__Claude_Docs__guide", "mcp__Wispr_Flow__get_meeting",
              "mcp__Google_Drive__search_files",
              "mcp__Google_Drive__get_file_permissions", "mcp__Google_Drive__create_file",
              "mcp__Gmail__trash_thread", "mcp__Gmail__unlabel_thread",
              "mcp__Google_Calendar__delete_event", "mcp__Google_Calendar__suggest_time",
              "mcp__github__issue_read", "mcp__github__pull_request_read",
              "mcp__github__push_files", "mcp__claude-code-remote__send_message",
              "mcp__ccd_session__spawn_task", "mcp__x__view_thing", "mcp__x__count_rows"):
        assert k(n) is None, n
    for n in ("mcp__github__merge_pull_request", "mcp__github__issue_write",
              "mcp__Claude_Docs__batch", "mcp__acme__do_anything", "mcp__x__notify"):
        assert k(n) == "post", n
    # outward tool with only ids/enums passes; any free string must pass red-team
    assert _mcp("mcp__github__merge_pull_request", {"owner": "o", "repo": "r", "pullNumber": 1,
                                                    "merge_method": "squash"}, capsys) is None
    assert "commit_message" in _deny_reason(_mcp(
        "mcp__github__merge_pull_request", {"owner": "o", "repo": "r", "pullNumber": 1,
                                            "commit_message": "Ship it to the client"}, capsys))
    assert "has not passed" in _deny_reason(_mcp("mcp__acme__notify", {"note_v9": "Hi Marc"},
                                                 capsys))
    assert _mcp("mcp__claude-code-remote__send_message", {"message": "anything"}, capsys) is None
    assert rg._is_outward({"tool_name": "mcp__acme__notify"}, "")


def test_mcp_anchored_read_verbs(tmp_path, state, capsys):
    k = rg.mcp_outward_kind
    for n in ("get_then_send_message", "getAndPublish", "list_and_send", "readAndReply",
              "fetch_post", "check_and_invite", "mark_and_forward", "labelThenShare_x",
              "getter_send", "gettweet"):
        assert k(f"mcp__srv__{n}") is not None, n
    for n in ("getItems", "listFiles", "get_file", "fetchPage", "pull_request_read",
              "getpermissions", "unlabel_thread", "trash_file"):
        assert k(f"mcp__srv__{n}") is None, n
    # read verb + outward word: gated by the text rule, ids-only passes
    assert k("mcp__Wispr_Flow__resolve_share_link") == "post"
    assert _mcp("mcp__Wispr_Flow__resolve_share_link", {"url": "https://x/y"}, capsys) is None
    assert _mcp("mcp__Gmail__label_message", {"messageId": "1", "labelIds": ["a"]},
                capsys) is None
    assert "has not passed" in _deny_reason(_mcp("mcp__srv__get_then_send_message",
                                                 {"body": "Hi Marc"}, capsys))


def test_gh_graphql_and_more_gh_text(tmp_path, state, capsys):
    q = _write(tmp_path / "q.graphql", "mutation { addComment(input: {}) { x } }")
    for cmd in (f"gh api graphql -F query=@{q}", f"gh api graphql --input {q}",
                f"gh api /graphql -f query='mutation {{ x }}'",
                "gh api graphql -F query=@/nonexistent/q",
                "gh workflow run deploy.yml -f message='Hello client'",
                "gh label create urgent --description 'Client escalation'",
                "gh project item-create 1 --title 'Call Marc'",
                "echo 3 | xargs -I{} gh pr comment {} -b 'Looks good'",
                "gh release create v1 --title 'Big launch'"):
        assert _deny_reason(_bash(cmd, capsys)), cmd
    assert _mcp("mcp__github__create_release", {"owner": "o", "repo": "r",
                                                "tag_name": "v1"}, capsys) is not None
    assert rg._mcp_recipients({"username": "marc"})[2] == ["username=marc"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_seventh_audit_deploy_forms(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "dep1.sh", "npx wrang" "ler deploy\n")
    _write(proj / "launch.py", "import os\nos.system('bash dep1.sh')\n")
    _write(proj / "launch.js", "require('child_process').execSync('bash dep1.sh')\n")
    _write(proj / "depmod.py", "import subprocess\nsubprocess.run(['wrang" "ler', 'deploy'])\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("find . -name dep1.sh -exec bash {} ';'", "python3 launch.py", "node launch.js",
                "python3 -m depmod", "cat depmod.py PIPE python3", "env bash dep1.sh",
                "busybox ash dep1.sh", "python3 -c \"import os; os.system('bash dep1.sh')\""):
        c = cmd.replace("PIPE", "|")
        assert _bash(c, capsys, cwd=proj) is not None, cmd
    for cmd in ("npx wrang~ler deploy --help", "wrang~ler pages deploy -h", "vercel --help",
                "bash -n dep1.sh", "sh -n dep1.sh"):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_here_string_does_not_short_circuit(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("wrang~ler pages deploy dist <<< x", "vercel --prod <<< x",
                "npx wrang~ler deploy <<< ''"):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is not None, cmd
    assert "has not passed" in _deny_reason(_bash("gh pr comment 1 -b hostile <<< ''", capsys))


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_shell_keywords_skipped(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("for i in 1; do wrang~ler deploy; done", "if true; then wrang~ler deploy; fi",
                "while false; do :; done; until true; do vercel --prod; done",
                "! wrang~ler deploy", "{ wrang~ler deploy; }", "if wrang~ler deploy; then :; fi",
                "for i in 1; do gh pr comment 1 -b hostile; done"):
        assert _bash(cmd.replace("~", ""), capsys, cwd=proj) is not None, cmd


def test_hook_paths_named_not_executed_allowed(state, capsys):
    hook = ".claude/hooks/redteam-outward-" "gate.sh"
    for cmd in (f"cat {hook} && python3 -c 'print(1)'", f"git diff {hook}; python3 x.py",
                f"grep -n pre {hook} && node -e '1'", f"ls -la {hook} && curl -s https://x.org",
                f"diff {hook} /tmp/old.sh; python3 -V"):
        assert _bash(cmd, capsys) is None, cmd
    for cmd in (f"bash {hook} pre", f"sh -c 'bash {hook} pre'", f"cat {hook} | sh",
                f"source {hook}", f". {hook}"):
        assert _deny_reason(_bash(cmd, capsys)), cmd


def test_gist_invites_and_mcp_ids(tmp_path, state, capsys):
    f = _write(tmp_path / "note.md", "Hi Marc, here is the plan")
    for cmd in (f"gh gist create {f}", f"gh gist create --public {f} -d 'Plan'",
                "gh gist create -", "gh api -X PUT repos/o/r/collaborators/marc",
                "gh api -X POST orgs/o/invitations -f email=x@y.z",
                "gh api -X PUT orgs/o/memberships/marc"):
        assert _deny_reason(_bash(cmd, capsys)), cmd
    _record_text(tmp_path, "Hi Marc, here is the plan", capsys)
    assert _bash(f"gh gist create {f}", capsys) is None
    assert _mcp("mcp__Google_Calendar__move_event", {"calendarId": "a", "eventId": "e",
                                                     "destination": "b",
                                                     "destinationCalendarId": "b"},
                capsys) is None or rg.mcp_outward_kind("mcp__Google_Calendar__move_event") == "post"
    assert _mcp("mcp__x__move_event", {"eventId": "e", "destination": "cal2"}, capsys) is None
    assert rg.mcp_outward_kind("mcp__ide__search_replace") is None
    assert rg.mcp_outward_kind("mcp__team__check_in") == "post"
    assert "has not passed" in _deny_reason(_mcp("mcp__team__check_in",
                                                 {"status_text": "Done with Marc"}, capsys))


def test_env_absolute_path_and_binary_no_crash(tmp_path, state, capsys):
    _write(tmp_path / "send.py", "import smtp" "lib\n")
    assert _deny_reason(_bash("/usr/bin/env python3 send.py", capsys, cwd=tmp_path))
    (tmp_path / "bin.sh").write_bytes(b"\x00\x01wrang" b"ler deploy\x00")
    _bash("bash bin.sh", capsys, cwd=tmp_path)  # binary script: no crash (rc 0 asserted)


def test_scanner_crash_denies_risky_allows_benign(state, capsys, monkeypatch):
    def boom(*_a, **_k):
        raise ValueError("injected")
    monkeypatch.setattr(rg, "_bash_decision", boom)
    for cmd in ("python3 send.py", "npx wrang|ler deploy", "gh pr comment 1 -b x",
                "curl -X POST https://hooks.sla|ck.com/x"):
        assert "gate error" in _deny_reason(_bash(cmd.replace("|", ""), capsys)), cmd
    for cmd in ("ls -la", "git status", "python3 -V", "pytest -q"):
        assert _bash(cmd, capsys) is None, cmd


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_ninth_audit_deploy_forms(tmp_path, state, capsys, monkeypatch):
    proj = _deploy_repo(tmp_path, monkeypatch)
    _write(proj / "dep.sh", "npx wrang" "ler deploy\n")
    _write(proj / "other.sh", "echo hi\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(rg.REPO_ROOT), *args], check=True, capture_output=True)
    _write(proj / "src" / "draft.md", "uncommitted\n")
    for cmd in ("bash -o pipefail dep.sh", "bash -eo pipefail dep.sh", "bash -O extglob dep.sh",
                "for f in dep.sh; do bash $f; done", "for f in other.sh dep.sh; do sh ${f}; done",
                "bash $(echo dep.sh)", "cp dep.sh run.sh && bash run.sh",
                "cat dep.sh > run2.sh && sh run2.sh", "builtin eval 'wrang|ler deploy'"):
        assert _bash(cmd.replace("|", ""), capsys, cwd=proj) is not None, cmd


def test_ninth_audit_sender_and_gh(tmp_path, state, capsys):
    _write(tmp_path / "send.py", "import smtp" "lib\n")
    _write(tmp_path / "wrap.sh", "python3 send.py\n")
    for cmd in ("python3 $(echo send.py)", "python3 `echo send.py`", "sh wrap.sh"):
        assert _deny_reason(_bash(cmd, capsys, cwd=tmp_path)), cmd
    for cmd in ("gh repo edit --visibility public", "gh repo edit o/r --visibility=public",
                "gh repo create x --public", "gh api -X PATCH repos/o/r -f description='Client X'"):
        assert _deny_reason(_bash(cmd, capsys)), cmd
    assert _bash("gh repo edit --visibility private", capsys) is None


def test_huge_commands_fast_and_bounded(state, capsys):
    import time as _t
    n = 300_000
    t0 = _t.time()
    assert "too large" in _deny_reason(_bash("python3 " + "a/" * (n // 2), capsys))
    assert "too large" in _deny_reason(_bash("bash -c '" + "x " * (n // 2) + "'", capsys))
    for cmd in ("echo " + "a/" * (n // 2) + " > f.txt", "cat " + "x" * n,
                "ls " + "$a" * (n // 2)):
        assert _bash(cmd, capsys) is None
    assert _t.time() - t0 < 5
    t0 = _t.time()
    rg.hook_text_hit("a/" * 150_000)
    assert _t.time() - t0 < 1


def test_time_budget_denies_exec_allows_plain(state, capsys, monkeypatch):
    import time as _t

    def slow(*_a, **_k):
        _t.sleep(3)
    monkeypatch.setattr(rg, "_bash_decision", slow)
    monkeypatch.setattr(rg, "BASH_BUDGET_S", 0.2)
    assert "exceeded" in _deny_reason(_bash("python3 x.py", capsys))
    assert _bash("ls -la", capsys) is None


def test_copy_then_run_sender_scan(tmp_path, state, capsys):
    _write(tmp_path / "src.py", "import smtp" "lib\n")
    for cmd in ("cp src.py run.py && python3 run.py", "mv src.py run2.py; python3 run2.py",
                "cat src.py > run3.py && python3 run3.py",
                "cat src.py | tee run4.py >/dev/null && python3 run4.py"):
        assert _deny_reason(_bash(cmd, capsys, cwd=tmp_path)), cmd


def test_outward_mcp_unparseable_inputs(state, capsys):
    for name, ti in (("mcp__Gmail__send_message", {"to": None, "body": "x"}),
                     ("mcp__Gmail__send_message", {"to": [1, 2], "body": "x"}),
                     ("mcp__Gmail__send_message", {"to": "a@b.co", "body": None}),
                     ("mcp__Gmail__send_message", {"to": "a@b.co", "body": 42}),
                     ("mcp__slack__send_message", {"channel": "c", "text": None}),
                     ("mcp__x__send_dm", {"recipients": [{"id": 3}], "text": "x"})):
        assert "unparseable" in _deny_reason(_mcp(name, ti, capsys)) or \
            "null" in _deny_reason(_mcp(name, ti, capsys)), (name, ti)


# ------------------------------------------- false positives from the 2026-11-05 session

def _fake_path(tmp_path, monkeypatch) -> Path:
    """A PATH holding a shell `which` that names more files than the gate scans (like Debian's
    /usr/bin/which) and an extensionless node console script `playwright`."""
    bin_ = tmp_path / "bin"
    for i in range(rg.MAX_ARG_FILES + 5):
        _write(bin_ / f"f{i}.sh", "echo hi\n")
    names = " ".join(str(bin_ / f"f{i}.sh") for i in range(rg.MAX_ARG_FILES + 5))
    for name in ("which", "whereis"):
        _write(bin_ / name, f"#!/bin/sh\nset -e\nfor f in {names}; do test -f \"$f\"; done\n")
        (bin_ / name).chmod(0o755)
    _write(bin_ / "playwright", "#!/usr/bin/env node\nrequire('./cli.js');\n" + " ".join(
        f"require('{bin_ / f'f{i}.sh'}');" for i in range(rg.MAX_ARG_FILES + 5)) + "\n")
    (bin_ / "playwright").chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_) + os.pathsep + os.environ.get("PATH", ""))
    return bin_


def test_readonly_lookups_not_scanned_as_scripts(tmp_path, state, capsys, monkeypatch):
    _fake_path(tmp_path, monkeypatch)
    for cmd in ("which php mysql node npm docker git", "command -v playwright node",
                "command -V playwright", "type -a node playwright", "whereis php",
                "which playwright && command -v node", "npx playwright --version",
                "ls node_modules/.bin/playwright; which playwright"):
        assert _bash(cmd, capsys, tmp_path) is None, cmd


def test_readonly_lookups_keep_true_positives(tmp_path, state, capsys, monkeypatch):
    _fake_path(tmp_path, monkeypatch)
    _write(tmp_path / "send.py", f"import {SMTP}\n")
    for cmd in ("which python3 && python3 send.py", "command python3 send.py",
                f"command -v node; python3 -c 'import {SMTP}'", "type sh; sh -c 'python3 send.py'"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd


_SM = "send" "Mail"
_SE = "send" "-email"
_PW_BODY = (
    "import { test } from '@playwright/test';\n"
    "test('monkey', async ({ page }) => {\n"
    "  await page.fill('input[name=email]', 'a@b.co');\n"
    "  await page.fill('#msg', '=HYPERLINK(\"http://evil\")');\n"
    f"  await page.click('button#{_SE}');\n"
    f"  await page.click('[data-action=\"{_SM}\"]');\n"
    "  await page.fill('#cmd', 'rm -rf /; mail -s x a@b.co');\n"
    "});\n")


def test_heredoc_test_files_with_form_words_allowed(tmp_path, state, capsys):
    for target in ("qa/A/monkey_A.mjs", "tests/e2e/form.spec.ts", "e2e/form.test.js",
                   "checkout.spec.mjs"):
        for tail in ("", "\nnpx playwright test", f"\nnode {target}"):
            cmd = f"mkdir -p qa/A && cat > {target} <<'EOF'\n{_PW_BODY}EOF{tail}"
            assert _bash(cmd, capsys, tmp_path) is None, (target, tail)
    assert _bash(f"cat <<'EOF' | tee qa/x.spec.mjs\n{_PW_BODY}EOF\nnpx playwright test",
                 capsys, tmp_path) is None
    # an existing test file run later is scanned the same way
    _write(tmp_path / "qa" / "B" / "monkey_B.mjs", _PW_BODY)
    assert _bash("node qa/B/monkey_B.mjs", capsys, tmp_path) is None


def test_heredoc_test_files_keep_true_positives(tmp_path, state, capsys):
    sg = "api.send" "grid.com"
    bodies = (f"const t = nodemailer.createTransport({{}});\nawait t.{_SM}({{ to: 'x' }});\n",
              f"import {SMTP}\n",
              f"await fetch('https://{sg}/v3/mail/send', {{ method: 'POST' }});\n",
              "import sg from '@sendgrid/" "mail';\n",
              f"page.goto('smtp" "://relay.example.com');\n")
    for body in bodies:
        for target in ("qa/s.mjs", "tests/test_x.py"):
            cmd = f"cat > {target} <<'EOF'\n{body}EOF\nnode {target}"
            assert _deny_reason(_bash(cmd, capsys, tmp_path)), (body, target)
    # not a test path, or the body is fed to a program: no masking
    for cmd in (f"cat > tool.mjs <<'EOF'\n{_PW_BODY}EOF\nnode tool.mjs",
                f"cat <<'EOF' | tee qa/x.mjs | node\n{_PW_BODY}EOF",
                f"cat <<'EOF' | node\n{_PW_BODY}EOF",
                f"node <<'EOF'\n{_PW_BODY}EOF",
                f"cat > qa/x.sh <<'EOF' && bash qa/x.sh\n{_PW_BODY}EOF"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd


def test_mask_test_literals_unit():
    assert rg.is_test_path("qa/A/x.mjs") and rg.is_test_path("a/b.spec.ts")
    assert rg.is_test_path("tests\\test_x.py") and not rg.is_test_path("execution/x/send.py")
    assert not rg.is_test_path("qa/run.sh") and not rg.is_test_path("tests/fixture.txt")
    masked = rg.mask_test_literals(
        f"page.click('#{_SE}'); t.{_SM}(x); f('https://a.io/x'); run('{_SE}')")
    assert f"page.click('#{_SE}')" not in masked and f"t.{_SM}(" in masked and "https://a.io/x" in masked
    assert f"run('{_SE}')" in masked  # a sender word outside selector position stays


def test_false_positive_guards_audit_bypasses_stay_denied(tmp_path, state, capsys):
    """Adversarial audit of the false-positive guards (2026-11-05): each was old-deny."""
    sm, smp, se = "send" "Mail", "send" "mail", "send" "-email"
    files = {
        "qa/t_literal.mjs": f"t['{sm}']({{ to: 'x' }});\n",
        "qa/t_exec.mjs": f"execSync('{smp} -t < msg.txt');\n",
        "tests/test_sub.py": f"import subprocess\nsubprocess.run(['{smp}', '-t'], input=b'x')\n",
        "tests/test_ga.py": f"import os\nos.system('aws ses {se} --to a@b.co')\n",
        "qa/x.spec.ts": f"t['{sm}']();\n",
    }
    for rel, body in files.items():
        _write(tmp_path / rel, body)
        run = "python3" if rel.endswith(".py") else "node"
        assert _deny_reason(_bash(f"{run} {rel}", capsys, tmp_path)), rel
    for cmd in (f"cat > qa/x.py <<'EOF'\nimport os; os.system('{smp} -t < msg')\nEOF\npython3 qa/x.py",
                f"cat > qa/y.mjs <<'EOF'\nconst c = 'x';\nnode -e \"{smp} -t\"\nEOF\nbash qa/y.mjs",
                f"cat <<'EOF' | tee qa/z.mjs\nsh -c '{smp} -t < m'\nEOF\nsh qa/z.mjs",
                f"cat > qa\\w.spec.ts <<'EOF'\nt['{sm}']()\nEOF\nnpx playwright test"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    # a script path that merely shares a lookup's name is still a script
    _write(tmp_path / "send.py", f"import {SMTP}\n")
    for name in ("which", "type"):
        _write(tmp_path / "qa" / name, "#!/bin/bash\npython3 send.py\n").chmod(0o755)
        assert _deny_reason(_bash(f"./qa/{name} x", capsys, tmp_path)), name
    # shell shebangs with busybox / env assignments, and node children, are still followed
    for name, shebang in (("bb", "#!/bin/busybox sh"), ("envsh", "#!/usr/bin/env FOO=1 bash")):
        _write(tmp_path / "bin" / name, f"{shebang}\npython3 send.py\n").chmod(0o755)
        assert _deny_reason(_bash(f"./bin/{name}", capsys, tmp_path)), name
    _write(tmp_path / "lib" / "mailer.js", f"require('nodemailer').createTransport().{sm}({{}});\n")
    _write(tmp_path / "bin" / "tool", "#!/usr/bin/env node\nrequire('../lib/mailer.js');\n").chmod(0o755)
    assert _deny_reason(_bash("./bin/tool", capsys, tmp_path))


def test_false_positive_guards_second_audit_stay_denied(tmp_path, state, capsys):
    """Second audit (2026-11-05): shell-shebang test files, shells inside quoted -e strings,
    `$(...)` dispatch and `.type(` dispatch keep their sender literals visible."""
    smp, sm = "send" "mail", "send" "Mail"
    _write(tmp_path / "qa" / "sh.mjs", f"#!/bin/bash\n$(\"{smp}\") -t < msg\n").chmod(0o755)
    _write(tmp_path / "qa" / "t_jq.mjs",
           f"const $ = (x) => cp.execSync(x);\n$(\"{smp}\");\n")
    _write(tmp_path / "qa" / "t_type.mjs", f"const f = t.type(\"{sm}\");\nt[f]({{}});\n")
    for cmd in ("./qa/sh.mjs", "node -e \"require('child_process').execSync('bash qa/sh.mjs')\"",
                "perl -e 'system(\"bash qa/sh.mjs\")'", "node qa/t_jq.mjs", "node qa/t_type.mjs",
                f"cat > qa/h.mjs <<'EOF'\n#!/bin/sh\n$(\"{smp}\") -t\nEOF\nnode qa/h.mjs"):
        assert _deny_reason(_bash(cmd, capsys, tmp_path)), cmd
    # a node-shebang test file with selector words still passes
    _write(tmp_path / "qa" / "ok.mjs", "#!/usr/bin/env node\n" + _PW_BODY)
    assert _bash("node qa/ok.mjs", capsys, tmp_path) is None


# Instantly: GET reads of /emails pass; reply/forward/send and HTTP writes to /emails block (2026-11-09).
_INST = "https://api.instan" "tly.ai/api/v2"
INSTANTLY_READS = [
    f"curl -sS -H 'Authorization: Bearer x' '{_INST}/emails?email_type=received&limit=50'",
    f"curl -fsS '{_INST}/emails/abc-123'",
    f"python3 -c \"import requests; requests.get('{_INST}/emails', params={{'limit': 5}})\"",
]
INSTANTLY_SENDS = [
    f"curl -X POST {_INST}/emails/reply -d '{{}}'",
    f"curl {_INST}/emails/reply",
    f"curl --request POST '{_INST}/emails' --json '{{}}'",
    f"curl {_INST}/emails/forward",
    f"python3 -c \"import requests; requests.post('{_INST}/emails', json={{}})\"",
    f"python3 -c \"import requests; requests.request('POST', '{_INST}/emails')\"",
]


@pytest.mark.parametrize("cmd", INSTANTLY_READS)
def test_instantly_email_reads_allowed(cmd, state, capsys):
    assert rg.sender_hit(cmd.lower(), cmd) is None, cmd
    assert _bash(cmd, capsys) is None, cmd


@pytest.mark.parametrize("cmd", INSTANTLY_SENDS)
def test_instantly_email_sends_denied(cmd, state, capsys):
    assert rg.sender_hit(cmd.lower(), cmd), cmd
    assert _deny_reason(_bash(cmd, capsys)), cmd


def test_instantly_get_only_script_runs_uncommitted(tmp_path, state, capsys):
    _write(tmp_path / "read.py", "import requests\nAPI = 'https://api.instan" "tly.ai/api/v2'\n"
           "r = requests.get(f'{API}/emails', params={'lead': 'x'}, timeout=30)\nprint(r.json())\n")
    assert _bash("python3 read.py", capsys, tmp_path) is None


def test_instantly_module_send_reply_still_denied(tmp_path, state, capsys):
    src = (ROOT / "execution" / "modules" / "outputs" / "instantly.py").read_text(encoding="utf-8")
    assert "def send_reply(" in src
    # An uncommitted copy of the module (fetch_replies GET + send_reply POST) is scanned and denied.
    _write(tmp_path / "s.py", src + "\nAPI = 'https://api.instan" "tly.ai/api/v2'\n")
    assert _deny_reason(_bash("python3 s.py", capsys, tmp_path))
    send_only = src[src.index("def send_reply("):src.index("def fetch_step_analytics(")]
    assert rg.sender_hit(("https://api.instan" "tly.ai/api/v2\n" + send_only).lower())


def _names(text):
    return [c["text"] for c in rg.extract_names(text)]


def test_names_sentence_initial_after_slash_break_and_label():
    # (1) " / " line break: Come is sentence-initial, Jeevana still checked.
    got = _names("Title: I’m Jeevana. / Come to the mat in Paris, as you are.")
    assert "Come" not in got and "Jeevana" in got and "Paris" in got
    got = _names("Title: Je suis Jeevana. / Venez sur le tapis, à Paris, comme vous êtes.")
    assert "Venez" not in got and "Jeevana" in got
    # (2) line-start label.
    assert "Pour" not in _names("Body: Pour moi")
    # Ellipsis ends a sentence.
    assert "Then" not in _names("We waited… Then it rained.")
    # (3) mid-sentence multi-word names still flagged; a bare slash is not a break.
    assert "Sarah Lee" in _names("met with Sarah Lee yesterday")
    assert "Lee" in _names("call Anna/Lee today")
    # A spaced slash used as "or" mid-sentence is not a break.
    assert "Lee" in _names("Anna / Lee met me")
    assert "Acme" in _names("price 10 / Acme")
    assert "Sarah Lee" in _names("Email me / Sarah Lee will call")


def test_slash_break_draft_grounds_and_records(tmp_path, state, capsys):
    text = "Title: I’m Jeevana. / Come to the mat in Paris, as you are."
    _record_text(tmp_path, text, capsys, source="Jeevana teaches yoga in Paris.\n")


# ------------------------------------------------------------------ round cap (operator rule 2026-11-25)

def _ground_round(tmp_path, capsys, text, name="cap.txt", extra=None):
    draft = _write(tmp_path / name, text)
    src = _write(tmp_path / "src" / "notes.md", "Thread with Marc and Anna.\n")
    return _run(["ground", "--draft", str(draft), "--sources", str(src), *(extra or [])], capsys)


def test_round_cap_default_refuses_third_sha(tmp_path, state, capsys):
    assert _ground_round(tmp_path, capsys, "Hello Marc, draft one.")[0] == 0
    assert _ground_round(tmp_path, capsys, "Hello Marc, draft two.")[0] == 0
    rc, out = _ground_round(tmp_path, capsys, "Hello Marc, draft three.")
    assert rc == 3 and "Round cap reached (2 rounds on this draft)" in out
    assert "hand the operator the open BLOCKER/MAJOR findings" in out
    assert len(rg._read_jsonl(state / "rounds.jsonl")) == 2
    # Only an operator waiver on that exact sha lets it through.
    sha12 = rg.sha_of("Hello Marc, draft three.")[:12]
    assert _stdin_main(["prompt-hook"], json.dumps(_prompt_payload(
        f"redteam waive {sha12} operator accepts round 3"))) == 0
    capsys.readouterr()
    assert _ground_round(tmp_path, capsys, "Hello Marc, draft three.")[0] == 0


def test_round_cap_same_sha_counts_once(tmp_path, state, capsys):
    for _ in range(3):
        assert _ground_round(tmp_path, capsys, "Hello Marc, same text.")[0] == 0
    rows = rg._read_jsonl(state / "rounds.jsonl")
    assert len(rows) == 1 and rows[0]["mac"]
    assert _ground_round(tmp_path, capsys, "Hello Marc, second text.")[0] == 0


def test_round_cap_complex_allows_three(tmp_path, state, capsys):
    for i in range(3):
        assert _ground_round(tmp_path, capsys, f"Hello Marc, v{i}.",
                             extra=["--class", "complex"])[0] == 0
    rc, out = _ground_round(tmp_path, capsys, "Hello Marc, v3.", extra=["--class", "complex"])
    assert rc == 3 and "Round cap reached (3 rounds" in out


def test_round_cap_above_three_is_usage_error(tmp_path, state, capsys):
    draft = _write(tmp_path / "cap.txt", "Hello Marc.")
    src = _write(tmp_path / "src" / "notes.md", "Thread with Marc.\n")
    rc = rg.main(["ground", "--draft", str(draft), "--sources", str(src), "--max-rounds", "4"])
    err = capsys.readouterr().err
    assert rc == 2 and "operator rule 2026-11-25" in err
    assert not (state / "rounds.jsonl").exists()


def test_round_cap_paths_counted_independently(tmp_path, state, capsys):
    for name in ("a.txt", "b.txt"):
        assert _ground_round(tmp_path, capsys, "Hello Marc, one.", name=name)[0] == 0
        assert _ground_round(tmp_path, capsys, "Hello Marc, two.", name=name)[0] == 0
    assert _ground_round(tmp_path, capsys, "Hello Marc, three.", name="a.txt")[0] == 3
    assert _ground_round(tmp_path, capsys, "Hello Marc, three.", name="b.txt")[0] == 3


def test_record_prints_round_count(tmp_path, state, capsys):
    draft, src, sha12 = _av_setup(tmp_path)
    assert _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)[0] == 0
    rc, out = _run(["record", "--draft", str(draft), "--sources", str(src), "--verdicts",
                    *_verdicts(tmp_path, sha12)], capsys)
    assert rc == 0 and "Lenses 4/4 PASS in 1 rounds" in out
# ------------------------------------------------------------------ brain lessons (action-time, 2026-12-06)


def _brain_with_promised_gate(tmp_path: Path, monkeypatch) -> None:
    """The real promised-count lesson with its draft-level gate, in a sandbox brain; Jev offline (no key)."""
    lessons = tmp_path / "brain" / "lessons"
    lessons.mkdir(parents=True)
    real = (
        ROOT
        / ".claude"
        / "brain"
        / "lessons"
        / "2026-11-29-promised-count-client-met-items-still.md"
    )
    text = "\n".join(
        ln
        for ln in real.read_text(encoding="utf-8").splitlines()
        if not ln.startswith("gate:")
    )
    text = text.replace(
        "source:",
        "gate: cmd: python3 execution/gtm_client_workflows/jt_campaign.py count-check "
        "--email {draft} --expect 10 --if-batch\nsource:",
        1,
    )
    (lessons / real.name).write_text(text + "\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_DIR", str(tmp_path / "brain"))
    monkeypatch.setenv("BRAIN_TMP", str(tmp_path / "btmp"))
    monkeypatch.setenv("REDTEAM_LESSONS", "1")
    for k in ("OPENROUTER_API_KEY", "OPENROUTER_API_TOKEN", "OPENROUTER_API_TOEKN"):
        monkeypatch.delenv(k, raising=False)


def _jt_batch(n: int) -> str:
    sep = "~~~~~~~~~~~~~~~~~~~~"
    secs = [
        f"{i}. COMPANY {i} (tx)\n\nEmail 1\nSubject: hi\n\nBob,\n\nBody.\n\nFollow-up, five days later\n\n"
        f"Bob,\n\nSecond.\n"
        for i in range(1, n + 1)
    ]
    return (
        "Les, here is the next set for verification.\n\n"
        + sep
        + "\n"
        + f"\n{sep}\n".join(secs)
    )


def test_record_refuses_when_brain_lesson_gate_fails(tmp_path, capsys, monkeypatch):
    _brain_with_promised_gate(tmp_path, monkeypatch)
    text = _jt_batch(7)  # the real JT miss: 7 of the 10 promised companies
    draft = _write(tmp_path / "batch.txt", text)
    src = _write(tmp_path / "src" / "notes.md", text)
    rc, out = _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)
    assert (
        "Brain must-check lessons" in out
        and "[fail] promised-count-client-met-items-still" in out
    )
    sha12 = rg.sha_of(text, False)[:12]
    rc, out = _run(
        [
            "record",
            "--draft",
            str(draft),
            "--sources",
            str(src),
            "--verdicts",
            *_verdicts(tmp_path, sha12),
        ],
        capsys,
    )
    assert (
        rc == rg.EXIT_REFUSED
        and "brain lesson gate failed: promised-count-client-met-items-still" in out
    )


def test_record_passes_brain_gate_on_promised_count(tmp_path, capsys, monkeypatch):
    _brain_with_promised_gate(tmp_path, monkeypatch)
    text = _jt_batch(10)
    _record_text(
        tmp_path, text, capsys, name="batch10.txt", source=text
    )  # asserts rc == 0
    assert rg.lesson_check(tmp_path / "batch10.txt")["failed"] == []


def test_lesson_check_fails_open(tmp_path, monkeypatch):
    monkeypatch.setenv("REDTEAM_LESSONS", "1")
    monkeypatch.setattr(rg, "BRAIN_SCRIPT", tmp_path / "missing.py")
    assert rg.lesson_check(tmp_path / "x.txt") == {"lessons": [], "failed": []}


def test_record_fails_closed_when_brain_gate_run_errors(tmp_path, capsys, monkeypatch):
    """Audit 2026-12-06: a crashed/timed-out check-draft must refuse record, not pass as 'no gate failed'."""
    _brain_with_promised_gate(tmp_path, monkeypatch)
    text = _jt_batch(10)
    draft = _write(tmp_path / "batch.txt", text)
    src = _write(tmp_path / "src" / "notes.md", text)
    _run(["ground", "--draft", str(draft), "--sources", str(src)], capsys)
    sha12 = rg.sha_of(text, False)[:12]
    args = ["record", "--draft", str(draft), "--sources", str(src), "--verdicts", *_verdicts(tmp_path, sha12)]
    monkeypatch.setattr(rg, "lesson_check", lambda d: {"lessons": [], "failed": [], "error": "check-draft exit 2: boom"})
    rc, out = _run(args, capsys)
    assert rc == rg.EXIT_REFUSED and "brain lesson gates did not run" in out
    monkeypatch.setattr(rg, "lesson_check", lambda d: {"lessons": [], "failed": []})
    rc, out = _run(args, capsys)
    assert "brain lesson gates did not run" not in out


def test_lesson_check_reports_error_on_nonzero_exit(tmp_path, monkeypatch):
    class R:
        returncode, stdout, stderr = 2, "", "Traceback: boom"
    monkeypatch.setenv("REDTEAM_LESSONS", "1")
    monkeypatch.setattr(rg, "BRAIN_SCRIPT", _write(tmp_path / "brain.py", "# stub"))
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **k: R())
    rec = rg.lesson_check(_write(tmp_path / "d.txt", "x"))
    assert rec["error"].startswith("check-draft exit 2") and rec["lessons"] == []
