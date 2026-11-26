"""Unit tests for execution/infrastructure/value_effort.py (pure math + verdict)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "execution" / "infrastructure"))
import value_effort as ve


def test_tokens_quadratic_in_session_length():
    # per-prompt injections persist, so doubling N more than doubles the injected share
    t1 = ve.tokens(0, 0, 100, 0, 10, 1)
    t2 = ve.tokens(0, 0, 100, 0, 20, 1)
    assert t2 / t1 > 3.5


def test_fixed_prefix_linear():
    assert ve.tokens(400, 0, 0, 0, 10, 2) == 2 * 10 * 400 / 4


def test_verdicts():
    assert ve.verdict(0.0, 0.0, 0.0, 0.0) == "NOOP"
    assert ve.verdict(0.99, 0.01, -100, 0.02) == "DEPLOY"
    assert ve.verdict(0.99, -0.05, -100, -0.02) == "HOLD"  # cheaper but loses value: never auto-deploy
    assert ve.verdict(0.01, -0.05, 100, -0.02) == "REVERT"
    assert ve.verdict(0.5, -0.01, 50, 0.0) == "HOLD"


def test_cache_aware_cost_below_raw_tokens():
    t = ve.tokens(2000, 0, 500, 0, 30, 10)
    assert ve.cost_units(t, 2000, 0, 500, 30) < t


def test_crash_reads_unmeasured(monkeypatch):
    def boom(*_a, **_k):
        raise ZeroDivisionError("x")
    monkeypatch.setattr(ve, "load_state", boom)
    monkeypatch.setattr(sys, "argv", ["value_effort.py", "--base", "HEAD"])
    assert ve.main() == 3


def test_folded_description_counted(tmp_path, monkeypatch):
    sk = tmp_path / ".claude" / "skills" / "x"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: x\ndescription: >\n  hello world\n  again\n---\nbody\n", encoding="utf-8")
    monkeypatch.setattr(ve, "ROOT", tmp_path)
    assert ve.skill_desc_chars(None) == len("hello world again")


def test_folded_description_stops_at_next_key(tmp_path, monkeypatch):
    sk = tmp_path / ".claude" / "skills" / "y"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: y\ndescription: >\n  hello world\n  again\nallowed-tools:\n  - Bash\n"
                                 "  - Read\n---\nbody\n", encoding="utf-8")
    monkeypatch.setattr(ve, "ROOT", tmp_path)
    assert ve.skill_desc_chars(None) == len("hello world again")


def test_reworded_lesson_withholds_deploy():
    assert ve.withhold_if_reworded("DEPLOY", ["lesson-a"]) == "HOLD"
    assert ve.withhold_if_reworded("DEPLOY", []) == "DEPLOY"
    assert ve.withhold_if_reworded("REVERT", ["lesson-a"]) == "REVERT"
