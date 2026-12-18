"""Regression: build_site.run_node_tests must read the node --test counts whatever Node's default reporter is.

CI (python-pytest, 11 Dec 2026) failed four stat-marker tests with "FAIL 1 node test(s) failing" although all 38
lib.test.js tests passed. Cause: run_node_tests parses TAP lines ("# pass 38"). Node 24's default reporter for a
piped stdout is "spec" ("ℹ pass 38"), so no counts were read and the build counted 0 passed as a failure.

Run this file under Node 22 (TAP default) and Node 24 (spec default) to see both behaviours:
    PATH=/opt/node24/bin:$PATH python3 -m pytest tests/greenjobs_redesign/smoke/test_run_node_tests_reporter.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)

import build_site  # noqa: E402

THREE_PASSING = """\
const test = require('node:test');
const assert = require('node:assert/strict');
test('one', () => assert.equal(1, 1));
test('two', () => assert.equal(2, 2));
test('three', () => assert.ok(true));
"""

ONE_FAILING = """\
const test = require('node:test');
const assert = require('node:assert/strict');
test('ok', () => assert.equal(1, 1));
test('broken', () => assert.equal(1, 2));
"""


def _src_with(tmp_path: Path, body: str) -> Path:
    src = tmp_path / "src"
    (src / "js").mkdir(parents=True)
    (src / "js" / "lib.test.js").write_text(body, encoding="utf-8")
    return src


def test_passing_node_tests_are_counted_not_reported_as_failing(tmp_path):
    result = build_site.run_node_tests(_src_with(tmp_path, THREE_PASSING))
    assert result == (3, 0), f"expected 3 passed and 0 failed, got {result}"


def test_a_failing_node_test_is_counted_as_failing(tmp_path):
    result = build_site.run_node_tests(_src_with(tmp_path, ONE_FAILING))
    assert result == (1, 1), f"expected 1 passed and 1 failed, got {result}"
