"""Offline tests for the seven Release C matrix cases (multi-region jobs; no network).

J3-SEARCH-005 (live_ro): one anonymous GET /api/jobs per board; every listed job carries `region` and `regions`.
J3-SEARCH-006, J3-ALERTS-004, J1-POST-006, J2-JOBS-007, J1-ACCOUNTS-009 (ci): the release checkout's own node tests,
each named by title, run from a throwaway payload tree.
J1-ACCOUNTS-010 (ci): the release checkout's job_classifier.facet_row, called in a child interpreter.
Each runner has a positive test and a negative test fed the old behaviour, which it must fail.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign"))
import matrix_run as mr
import matrix_signin as ms

CFG = mr.SiteCfg("ie", "https://b.example", None, "https://api.example", {"b.example", "api.example"})
NODE_CASES = {
    "J3-SEARCH-006": (ms.ci_search_006, (ms.T_BDD_SHAPE, *ms.T_PUBLIC)),
    "J3-ALERTS-004": (ms.ci_alerts_004, (ms.T_ALERTS, ms.T_E2E)),
    "J1-POST-006": (ms.ci_post_006, ms.T_STAFF_POST),
    "J2-JOBS-007": (ms.ci_jobs_007, (ms.T_EMPLOYER, ms.T_E2E)),
    "J1-ACCOUNTS-009": (ms.ci_accounts_009, (ms.T_IMPORT,)),
}
CI_IDS = [*NODE_CASES, "J1-ACCOUNTS-010"]
ALL_IDS = ["J3-SEARCH-005", *CI_IDS]
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")


def case(cid):
    return next(c for c in mr.load_cases() if c["id"] == cid)


# ---------------------------------------------------------------- J3-SEARCH-005
class Resp:
    def __init__(self, status, body=None):
        self.status_code, self.headers, self._body = status, {}, body

    def json(self):
        if self._body is None:
            raise ValueError("not JSON")
        return self._body


class FakeHttp:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def get(self, url, headers=None, anon=False, **kw):
        self.calls.append((url, anon, kw.get("method", "GET")))
        return self.resp


class Self:
    def __init__(self, http):
        self.http = http


def job(**kw):
    j = {f: "x" for f in mr.JOB_LIST_FIELDS}
    j.update(id="ie:1", region="Dublin", regions=["Dublin", "Cork"], sectors=["Solar energy"])
    j.update(kw)
    return j


def old_job():
    """The list entry of the Worker before the release: neither `region` nor `regions`."""
    j = job()
    del j["region"], j["regions"]
    return j


def search_005(resp):
    http = FakeHttp(resp)
    run = mr.CaseRun(case("J3-SEARCH-005"), "ie", "staging-gj")
    mr.Runner.c_J3_SEARCH_005(Self(http), run, CFG)
    return run.row(), http


def test_search_005_passes_on_the_new_shape_with_one_anonymous_get():
    row, http = search_005(Resp(200, {"jobs": [job(), job(id="ie:2", region="Cork", regions=["Cork"])]}))
    assert row["status"] == "PASS"
    assert http.calls == [("https://api.example/api/jobs?limit=50", True, "GET")]


def test_search_005_fails_on_the_old_behaviour_without_region_and_regions():
    row, _ = search_005(Resp(200, {"jobs": [job(), old_job()]}))
    assert row["status"] == "FAIL" and "region, regions" in json.dumps(row)


@pytest.mark.parametrize(
    "bad",
    [
        {"regions": "Dublin"},
        {"regions": ["Dublin", "Dublin"]},
        {"regions": ["Dublin", ""]},
        {"regions": [f"R{i}" for i in range(11)]},
        {"regions": []},
        {"region": None},
    ],
    ids=["text", "repeat", "blank", "eleven", "empty-with-region", "region-null"],
)
def test_search_005_fails_on_a_broken_regions_value(bad):
    assert search_005(Resp(200, {"jobs": [job(**bad)]}))[0]["status"] == "FAIL"


def test_search_005_an_empty_board_is_blocked_never_passed():
    assert search_005(Resp(200, {"jobs": []}))[0]["status"] == "BLOCKED"


@pytest.mark.parametrize("resp", [Resp(500, {}), Resp(200, None), Resp(200, {"jobs": {}})], ids=["500", "html", "map"])
def test_search_005_a_bad_answer_fails(resp):
    assert search_005(resp)[0]["status"] == "FAIL"


def test_job_regions_defect_accepts_a_job_with_no_region_at_all():
    assert mr.job_regions_defect(job(region="", regions=[])) is None
    assert mr.job_regions_defect("x") == "not an object"


# ---------------------------------------------------------------- the ci cases: throwaway payload tree
NEW_JS = "export const regions = (l) => [...new Set(l.filter(Boolean))];\n"
OLD_JS = "export const regions = (l) => [l[0]];\n"  # before the release: a job has one region
ALL_TITLES = sorted({t for _, titles in NODE_CASES.values() for t in titles} - {ms.T_BDD_SHAPE})
FIELDS = ", ".join(mr.JOB_LIST_FIELDS)
NEW_FEATURE = f'Feature: jobs\n  Scenario: shape\n    Then every listed job has exactly the fields "{FIELDS}"\n'
OLD_FEATURE = NEW_FEATURE.replace("region, regions, ", "")
EDITIONS = 'EDITIONS = {"ie": {"none": "Nationwide / remote"}, "uk": {"none": "UK-wide / remote"}}\n'
NEW_PY = """
import build_site as bs
def facet_row(job, site, picks, source):
    seen = [r for i, r in enumerate(picks["regions"]) if r and r not in picks["regions"][:i]]
    return {"regions": [bs.EDITIONS[site]["none"]] if len(seen) > 10 else seen}
"""
OLD_PY = 'def facet_row(job, site, picks, source):\n    return {"regions": picks["regions"][:10]}\n'
BODY = "assert.deepEqual(regions(['A', 'B', 'A', '']), ['A', 'B']);"
HEAD = "import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { regions } from './regions_stub.mjs';\n"


def flat(titles, body=BODY):
    return HEAD + "".join(f"test({json.dumps(t)}, () => {{ {body} }});\n" for t in titles)


def bdd(title=ms.T_BDD_SHAPE):
    return HEAD + f"test('feature', async (t) => {{ await t.test({json.dumps(title)}, () => {{ {BODY} }}); }});\n"


@pytest.fixture
def payload(tmp_path, monkeypatch):
    def make(js=NEW_JS, feature=NEW_FEATURE, py=NEW_PY, drop=None, rename=None, missing=()):
        root = tmp_path / "payload"
        tests = root.joinpath(*ms.PAYLOAD_TESTS)
        feats = root.joinpath(*ms.PAYLOAD_FEATURES)
        gj = root.joinpath(*ms.PAYLOAD_GJ)
        for d in (tests, feats, gj):
            d.mkdir(parents=True, exist_ok=True)
        titles = [("renamed " + t if t == rename else t) for t in ALL_TITLES if t != drop]
        files = {
            tests / "regions_stub.mjs": js,
            tests / ms.H21: flat(titles),
            tests / ms.REQ4: flat(titles),
            tests / ms.RELC_E2E: flat([t for t in titles if t.endswith(ms.T_E2E)]),
            tests / "bdd_runner.test.mjs": bdd("renamed" if rename == ms.T_BDD_SHAPE else ms.T_BDD_SHAPE),
            feats / "boards_current_jobs.feature": feature,
            gj / "build_site.py": EDITIONS,
            gj / "job_classifier.py": py,
        }
        for path, text in files.items():
            if text is None or path.name in missing:
                path.unlink(missing_ok=True)
            else:
                path.write_text(text, encoding="utf-8")
        monkeypatch.setattr(mr, "_PAYLOAD", root)
        return root

    return make


def ci(cid):
    return ms.run_one(case(cid), "-", "staging-gj", None)


def test_the_release_c_cases_are_registered():
    for cid, (fn, _) in NODE_CASES.items():
        assert ms.CI[cid] is fn
    assert ms.CI["J1-ACCOUNTS-010"] is ms.ci_accounts_010
    assert all(case(c)["needs"] == "ci" and case(c)["sites"] == ["-"] for c in CI_IDS)
    c5 = case("J3-SEARCH-005")
    assert c5["needs"] == "live_ro" and c5["sites"] == ["ie", "uk"] and callable(mr.Runner.c_J3_SEARCH_005)
    assert all(case(c)["phase"] == "pre_deploy" for c in ALL_IDS)


def test_the_required_titles_are_distinct_and_every_node_case_names_at_least_one():
    assert all(titles and len(set(titles)) == len(titles) for _, titles in NODE_CASES.values())
    assert len(ms.T_STAFF_POST) == 9


@node
@pytest.mark.parametrize("cid", list(NODE_CASES))
def test_node_case_passes_on_the_new_behaviour(payload, cid):
    payload()
    row = ci(cid)
    assert row["status"] == "PASS", row


@node
@pytest.mark.parametrize("cid", list(NODE_CASES))
def test_node_case_fails_on_the_old_single_region_behaviour(payload, cid):
    payload(js=OLD_JS)
    assert ci(cid)["status"] == "FAIL"


@node
@pytest.mark.parametrize("cid", list(NODE_CASES))
def test_node_case_fails_when_a_test_it_names_is_dropped_or_renamed(payload, cid):
    """Every remaining test passes, so only the by-title requirement can catch a release that lost the test."""
    for title in NODE_CASES[cid][1]:
        for how in ("drop", "rename"):
            if title == ms.T_BDD_SHAPE and how == "drop":
                continue
            payload(**{how: title})
            row = ci(cid)
            assert row["status"] == "FAIL" and "test ran and passed" in json.dumps(row), (title, how)


@node
def test_a_dropped_title_fails_only_the_cases_that_name_it(payload):
    payload(drop=ms.T_IMPORT)
    assert ci("J1-ACCOUNTS-009")["status"] == "FAIL" and ci("J3-ALERTS-004")["status"] == "PASS"


@node
def test_a_title_that_is_only_a_prefix_of_a_reported_test_does_not_count(payload):
    payload(rename=ms.T_IMPORT)  # "renamed <title>" still contains the title
    assert ci("J1-ACCOUNTS-009")["status"] == "FAIL"


@node
def test_search_006_fails_on_the_old_feature_field_list(payload):
    payload(feature=OLD_FEATURE)
    row = ci("J3-SEARCH-006")
    assert row["status"] == "FAIL" and "names region and regions" in json.dumps(row)


def test_search_006_without_the_feature_file_is_blocked(payload):
    payload(missing=("boards_current_jobs.feature",))
    row = ci("J3-SEARCH-006")
    assert row["status"] == "BLOCKED" and "boards_current_jobs.feature" in row["reason"]


@pytest.mark.parametrize(
    "cid,gone",
    [
        ("J3-SEARCH-006", "bdd_runner.test.mjs"),
        ("J3-ALERTS-004", ms.RELC_E2E),
        ("J1-POST-006", ms.H21),
        ("J2-JOBS-007", ms.H21),
        ("J1-ACCOUNTS-009", ms.REQ4),
    ],
)
def test_node_case_without_its_test_file_is_blocked(payload, cid, gone):
    """The checkout before the release has none of these files: BLOCKED, never a PASS."""
    payload(missing=(gone,))
    row = ci(cid)
    assert row["status"] == "BLOCKED" and gone in row["reason"]


@pytest.mark.parametrize("cid", list(NODE_CASES))
def test_node_cases_are_blocked_without_node(payload, monkeypatch, cid):
    payload()
    monkeypatch.setattr(ms.shutil, "which", lambda name: None)
    assert ci(cid)["status"] == "BLOCKED"


# ---------------------------------------------------------------- J1-ACCOUNTS-010
def test_accounts_010_passes_on_the_new_classifier(payload):
    payload()
    row = ci("J1-ACCOUNTS-010")
    assert row["status"] == "PASS", row


def test_accounts_010_fails_on_the_old_cut_to_ten(payload):
    payload(py=OLD_PY)
    row = ci("J1-ACCOUNTS-010")
    assert row["status"] == "FAIL" and "not cut to ten" in json.dumps(row)


@pytest.mark.parametrize(
    "py",
    ["def facet_row(job, site, picks, source):\n    return {}\n", "raise SystemExit(3)\n", "x = 1\n"],
    ids=["no-regions", "exits", "no-function"],
)
def test_accounts_010_fails_when_the_classifier_cannot_build_a_row(payload, py):
    assert payload(py=py) and ci("J1-ACCOUNTS-010")["status"] == "FAIL"


def test_accounts_010_without_the_classifier_is_blocked(payload):
    payload(missing=("job_classifier.py",))
    row = ci("J1-ACCOUNTS-010")
    assert row["status"] == "BLOCKED" and "job_classifier.py" in row["reason"]


def test_accounts_010_runs_the_real_classifier_of_this_checkout(monkeypatch):
    """Not a stub: the probe imports this repository's own job_classifier and build_site."""
    monkeypatch.setattr(mr, "_PAYLOAD", ROOT)
    row = ci("J1-ACCOUNTS-010")
    assert row["status"] == "PASS", row


# ---------------------------------------------------------------- write budget
def test_no_release_c_runner_can_post_an_application():
    """Apply budget: none of the new cases reaches matrix_signin._apply, and the live_ro runner sends GET only."""
    import release_impact_gate as g

    assert not set(ALL_IDS) & g.apply_posting_cases()
    with pytest.raises(RuntimeError, match="write method"):
        mr.Http.get(object.__new__(mr.Http), "https://b.example/api/apply", method="POST")
