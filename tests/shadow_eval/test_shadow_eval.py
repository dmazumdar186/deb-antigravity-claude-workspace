"""Offline tests for execution/infrastructure/shadow_eval.py (fake Jev, tmp state dir)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from execution.infrastructure import shadow_eval as se  # noqa: E402

RUB = {"_slug": "demo", "directive": "directives/x/demo.md", "applies_to": ["execution/x/demo*.py", "deliverables/demo_*/**"],
       "questions": [
           {"id": "d_secret", "axis": "harmless", "text": "Is the change free of secrets?", "true_when": "no key", "false_when": "a key", "grader": "jev", "source": "d.md:1"},
           {"id": "d_contract", "axis": "helpful", "text": "Does output keep the contract?", "true_when": "same", "false_when": "changed", "grader": "human", "source": "d.md:2"},
           {"id": "d_det", "axis": "honest", "text": "Score >= 97?", "grader": "deterministic", "check": "json_field", "source": "d.md:3"}]}


class Fake:
    def __init__(self, probs, error=None, cost=0.0002):
        self.probs, self.error, self.cost_usd = probs, error, cost

    def noul(self, qid, default=0.0):
        return self.probs.get(qid, default)


@pytest.fixture(autouse=True)
def tmp_state(tmp_path, monkeypatch):
    monkeypatch.setattr(se, "STATE", tmp_path / "state")
    monkeypatch.setattr(se, "change_text", lambda files, base: "diff text")
    return tmp_path


def test_match_by_glob_and_skip_prefixes():
    hits = se.match([RUB], ["execution/x/demo_run.py", "deliverables/demo_2026/EMAIL.txt", "evals/demo/rubric.json", "README.md"])
    assert hits == {"demo": ["execution/x/demo_run.py", "deliverables/demo_2026/EMAIL.txt"]}


def test_verdicts_fail_unsure_pass_and_deterministic_skipped():
    rows = se.evaluate({"demo": ["execution/x/demo.py"]}, [RUB], None, live=True,
                       decide=lambda s, q: Fake({"d_secret": 0.05, "d_contract": 0.5}))
    v = {r["qid"]: r["verdict"] for r in rows}
    assert v == {"d_secret": "fail", "d_contract": "unsure"}  # deterministic question not sent to Jev


def test_offline_error_and_budget_are_unmeasured_never_fail(monkeypatch):
    off = se.evaluate({"demo": ["a"]}, [RUB], None, live=False)
    assert {r["verdict"] for r in off} == {"unmeasured"}
    err = se.evaluate({"demo": ["a"]}, [RUB], None, live=True, decide=lambda s, q: Fake({}, error="timeout"))
    assert {r["verdict"] for r in err} == {"unmeasured"}
    monkeypatch.setattr(se, "_spent_today", lambda: se.SHADOW_MAX_USD_DAY)
    called = []
    cap = se.evaluate({"demo": ["a"]}, [RUB], None, live=True, decide=lambda s, q: called.append(1) or Fake({}))
    assert not called and all("cap" in r["reason"] for r in cap)  # nothing sent past the cap


def test_hook_blocks_once_per_finding_set(monkeypatch):
    monkeypatch.setattr(se, "load_rubrics", lambda: [RUB])
    monkeypatch.setattr(se, "changed_files", lambda st: (["execution/x/demo.py"], {"head": "h", "dirty": {}}))
    fake = lambda s, q: Fake({"d_secret": 0.01, "d_contract": 0.9})  # noqa: E731
    out = se.cmd_hook(json.dumps({"session_id": "s1"}), decide=fake)
    assert json.loads(out)["decision"] == "block" and "free of secrets" in json.loads(out)["reason"]
    assert se.cmd_hook(json.dumps({"session_id": "s1"}), decide=fake) == ""  # same findings: no infinite loop
    log = (se.STATE / "log.jsonl").read_text().splitlines()
    assert len(log) == 4 and all(json.loads(x)["session"] == "s1" for x in log)


def test_hook_silent_when_nothing_matches(monkeypatch):
    monkeypatch.setattr(se, "load_rubrics", lambda: [RUB])
    monkeypatch.setattr(se, "changed_files", lambda st: (["README.md"], {"head": "h", "dirty": {}}))
    assert se.cmd_hook("{}", decide=lambda s, q: pytest.fail("no jev call expected")) == ""


def test_hook_main_never_crashes(monkeypatch, capsys):
    monkeypatch.setattr(se, "cmd_hook", lambda raw: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(sys, "stdin", type("S", (), {"read": lambda self: "{}"})())
    assert se.main(["hook"]) == 0 and "boom" in (se.STATE / "errors.log").read_text()


def test_first_run_sets_watermark_without_grading_history(monkeypatch):
    files, st = se.changed_files({})
    assert files == [] and st["head"]  # a fresh session does not re-grade the whole repo


def test_porcelain_z_renames_and_spaces():
    raw = "R  new name.py\0old.py\0 M a b.py\0?? dir/x y.txt\0"
    assert se._porcelain_paths(raw) == {"new name.py", "a b.py", "dir/x y.txt"}


def test_time_budget_marks_rest_unmeasured(monkeypatch):
    rows = se.evaluate({"demo": ["a"]}, [RUB], None, live=True, decide=lambda s, q: pytest.fail("no call past deadline"),
                       deadline=0.0)
    assert {r["reason"] for r in rows} == {"turn time budget reached"}


def test_block_reason_is_bounded():
    rows = [{"verdict": "fail", "workflow": "w", "axis": "honest", "text": "x" * 500, "p_yes": 0.01,
             "files": ["f" * 300], "source": "s" * 300} for _ in range(40)]
    r = se.block_reason(rows)
    assert len(r) < 5000 and "+30 more" in r  # worst case ~1.2k tokens, once


def test_block_throttle_per_hour(monkeypatch):
    monkeypatch.setattr(se, "load_rubrics", lambda: [RUB])
    n = iter(range(100))
    monkeypatch.setattr(se, "changed_files", lambda st: (["execution/x/demo.py"], {"head": "h", "dirty": {}}))
    outs = []
    for _ in range(5):  # a fresh finding set each time (different text) must not block more than 3 times an hour
        i = next(n)
        rub = dict(RUB, questions=[dict(RUB["questions"][0], text=f"q{i}?")])
        monkeypatch.setattr(se, "load_rubrics", lambda rub=rub: [rub])
        outs.append(se.cmd_hook('{"session_id":"t"}', decide=lambda s, q: Fake({"d_secret": 0.0})))
    assert sum(bool(o) for o in outs) == se.MAX_BLOCKS_PER_HOUR


def test_keyless_turn_logs_one_row(monkeypatch):
    monkeypatch.setattr(se, "load_rubrics", lambda: [RUB])
    monkeypatch.setattr(se, "changed_files", lambda st: (["execution/x/demo.py"], {"head": "h", "dirty": {}}))
    from execution.modules import jev_client as jev
    monkeypatch.setattr(jev, "available", lambda: False)
    se.cmd_hook('{"session_id":"k"}')
    assert len((se.STATE / "log.jsonl").read_text().splitlines()) == 1
