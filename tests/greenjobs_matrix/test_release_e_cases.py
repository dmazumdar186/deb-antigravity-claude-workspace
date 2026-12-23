"""Offline tests for the two Release E matrix cases (no network).

J3-SEARCH-007 (ci): the release checkout's own "Release E: ..." node tests (test companies stay out of public pages).
J1-POST-007 (ci): the release checkout's own "GRE-5 B: ..." node tests (text written in the editor keeps its format).
Each case names its tests by title and runs them from a throwaway payload tree. Each has a positive test and
negative tests (a failing test, a dropped or renamed title, a missing file, no node) that must not come out PASS.
"""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)
import matrix_run as mr
import matrix_signin as ms

CASES_E = {
    "J3-SEARCH-007": (ms.ci_search_007, ms.RELE_EMP, ms.T_E_TEST_COMPANIES),
    "J1-POST-007": (ms.ci_post_007, ms.RELE_SAN, ms.T_E_EDITOR),
}
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")


def case(cid):
    return next(c for c in mr.load_cases() if c["id"] == cid)


def stub(titles, failing=None):
    lines = [
        "import test from 'node:test';",
        "import assert from 'node:assert/strict';",
    ]
    for t in titles:
        body = "assert.equal(1, 2);" if t == failing else ""
        lines.append(f"test({t!r}, () => {{ {body} }});")
    return "\n".join(lines) + "\n"


@pytest.fixture
def payload(tmp_path, monkeypatch):
    def make(drop=None, rename=None, failing=None, missing=()):
        root = tmp_path / "payload"
        tests = root.joinpath(*ms.PAYLOAD_TESTS)
        tests.mkdir(parents=True, exist_ok=True)
        for _, name, titles in CASES_E.values():
            path = tests / name
            if name in missing:
                path.unlink(missing_ok=True)
                continue
            shown = [
                ("renamed " + t if t == rename else t) for t in titles if t != drop
            ]
            path.write_text(stub(shown, failing), encoding="utf-8")
        monkeypatch.setattr(mr, "_PAYLOAD", root)
        return root

    return make


def ci(cid):
    return ms.run_one(case(cid), "-", "staging-gj", None)


def test_the_release_e_cases_are_registered():
    for cid, (fn, _, _) in CASES_E.items():
        assert ms.CI[cid] is fn
        c = case(cid)
        assert c["needs"] == "ci" and c["sites"] == ["-"] and c["phase"] == "pre_deploy"


def test_the_required_titles_are_distinct_and_counted():
    assert len(ms.T_E_TEST_COMPANIES) == 4 and len(ms.T_E_EDITOR) == 8
    for _, _, titles in CASES_E.values():
        assert len(set(titles)) == len(titles)
    assert all(t.startswith("Release E: ") for t in ms.T_E_TEST_COMPANIES)
    assert all(t.startswith("GRE-5 B: ") for t in ms.T_E_EDITOR)


@node
@pytest.mark.parametrize("cid", list(CASES_E))
def test_case_passes_when_every_named_test_passes(payload, cid):
    payload()
    row = ci(cid)
    assert row["status"] == "PASS", row


@node
@pytest.mark.parametrize("cid", list(CASES_E))
def test_case_fails_when_a_named_test_fails(payload, cid):
    for title in CASES_E[cid][2]:
        payload(failing=title)
        row = ci(cid)
        assert row["status"] == "FAIL", (title, row)


@node
@pytest.mark.parametrize("cid", list(CASES_E))
@pytest.mark.parametrize("how", ["drop", "rename"])
def test_case_fails_when_a_named_test_is_dropped_or_renamed(payload, cid, how):
    """`renamed <title>` still contains the title: a prefix or substring match must not count."""
    for title in CASES_E[cid][2]:
        payload(**{how: title})
        row = ci(cid)
        assert row["status"] == "FAIL", (how, title, row)


@node
def test_a_broken_test_fails_only_the_case_that_names_it(payload):
    payload(failing=ms.T_E_TEST_COMPANIES[0])
    assert (
        ci("J3-SEARCH-007")["status"] == "FAIL"
        and ci("J1-POST-007")["status"] == "PASS"
    )


@pytest.mark.parametrize("cid", list(CASES_E))
def test_case_without_its_test_file_is_blocked(payload, cid):
    """A checkout without the release's test file ran nothing: BLOCKED, never a PASS."""
    gone = CASES_E[cid][1]
    payload(missing=(gone,))
    row = ci(cid)
    assert row["status"] == "BLOCKED" and gone in row["reason"]


@pytest.mark.parametrize("cid", list(CASES_E))
def test_cases_are_blocked_without_node(payload, monkeypatch, cid):
    payload()
    monkeypatch.setattr(ms.shutil, "which", lambda name: None)
    assert ci(cid)["status"] == "BLOCKED"


def test_no_release_e_runner_can_post_an_application():
    import release_impact_gate as g

    assert not set(CASES_E) & set(g.apply_posting_cases())
