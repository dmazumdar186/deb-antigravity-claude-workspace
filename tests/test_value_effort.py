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
