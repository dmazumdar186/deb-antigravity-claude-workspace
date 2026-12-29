"""journeys_on_release.verdict: only a run in which every journey passed counts. Input: node TAP text. Offline."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy"))
import journeys_on_release as jr  # noqa: E402


def tap(tests, passed, fail=0, skipped=0):
    return f"TAP version 13\n# tests {tests}\n# pass {passed}\n# fail {fail}\n# cancelled 0\n# skipped {skipped}\n"


@pytest.mark.parametrize(
    "text, code, want",
    [
        (tap(12, 12), 0, True),
        (tap(12, 8, fail=4), 1, False),
        (tap(12, 11, skipped=1), 0, False),  # no browser = a skipped journey, never a pass
        (tap(12, 12), 1, False),
        (tap(0, 0), 0, False),
        ("", 0, False),
    ],
)
def test_verdict(text, code, want):
    assert jr.verdict(text, code)[0] is want
