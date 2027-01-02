"""Offline tests for the five ci cases of the release of 28 Dec 2026 (no network, no session, no write).

J3-SEARCH-008 (live counts), J6-EMAIL-004 (mail), J2-APPS-003 (member applications), J1-COMPANY-009 (companies) and
J1-ACCOUNTS-011 (region split) run the release checkout's own node tests by title; the last one also calls its Python
classifier. Each runner is fed a throwaway payload it must pass and broken payloads it must refuse.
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

FILES = {
    "J3-SEARCH-008": ((ms.LIVE_COUNTS, ms.EDGE_CACHE, ms.OLD_SECTOR), ms.T2_COUNTS),
    "J6-EMAIL-004": ((ms.CAND_MAIL, ms.SENDER, ms.LIST_RAMP, ms.UPTIME), ms.T2_MAIL),
    "J2-APPS-003": ((ms.MEMBER_APPLY,), ms.T2_APPLY),
    "J1-COMPANY-009": ((ms.COMPANY_EDGE, ms.REG_DUP), ms.T2_COMPANY),
    "J1-ACCOUNTS-011": ((ms.REGION_SPLIT,), ms.T2_REGIONS),
    # Release 3 of the same day: staff sign-out and the uptime check, run by the same rules.
    "J1-SIGNIN-014": ((ms.STAFF_SIGNOUT, ms.UPTIME), ms.T3_STAFF),
    # Bot check on the account forms, failed database reads, imported alerts.
    "J1-SIGNIN-015": ((ms.FORM_GUARD,), ms.T3_GUARD),
    "J3-SEARCH-009": ((ms.PAGE_FALLBACK,), ms.T3_FALLBACK),
    "J3-ALERTS-005": ((ms.ALERT_LISTS, ms.ALERT_UNITS), ms.T3_ALERTS),
    "J3-ALERTS-006": ((ms.LISTMAIL,), ms.T3_REMINDER_CAP),
    "J1-COMPANY-010": ((ms.COMPANIES,), ms.T4_ACCENTS),
    "J2-JOBS-008": ((ms.JOB_FILES,), ms.T5_JOB_FILES),
    "J1-COMPANY-011": ((ms.CLICK_REPORT,), ms.T6_CLICK_REPORT),
    "J1-POST-008": ((ms.SECTORS_REF,), ms.T6_SECTORS_REF),
}
BROWSER = ms.T2_REGIONS_BROWSER
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
SITES = {"ie": ("Nationwide", "Ireland"), "uk": ("UK-wide", "United Kingdom")}
BUILD = """
from pathlib import Path
TAXONOMY_PATH = Path(__file__).with_name("tax.json")
EDITIONS = {"ie": {"none": "Nationwide", "remote": "Remote"}, "uk": {"none": "UK-wide", "remote": "Remote"}}
"""
FACET_ROW = """
def facet_row(job, site, c, set_by):
    return {"regions": list(c.get("regions") or [])}
"""
CLASSIFIER = """
def classify(job, site):
    wide = {"ie": "Nationwide", "uk": "UK-wide"}[site]
    return {"regions": ["Remote" if job["location"].startswith("Remote") else wide]}
""" + FACET_ROW
OLD_CLASSIFIER = """
def classify(job, site):
    return {"regions": [{"ie": "Nationwide", "uk": "UK-wide"}[site]]}
""" + FACET_ROW


def js(titles, skipped=(), failing=()):
    out = ["import test from 'node:test';"]
    for t in titles:
        opt = "{ skip: 'no browser' }, " if t in skipped else ""
        body = "throw new Error('broken');" if t in failing else ""
        out.append(f"test({json.dumps(t)}, {opt}() => {{ {body} }});")
    return "\n".join(out) + "\n"


@pytest.fixture
def payload(tmp_path, monkeypatch):
    def make(cid, drop=None, skipped=(), failing=(), gone=None, py=CLASSIFIER, extra=()):
        root = tmp_path / "payload"
        shutil.rmtree(root, ignore_errors=True)
        tests, gj = root.joinpath(*ms.PAYLOAD_TESTS), root.joinpath(*ms.PAYLOAD_GJ)
        tests.mkdir(parents=True)
        gj.mkdir(parents=True, exist_ok=True)
        files, titles = FILES[cid]
        keep = [t for t in (*titles, *extra) if t != drop]
        for i, name in enumerate(files):
            if name != gone:
                (tests / name).write_text(js(keep if i == 0 else [], skipped, failing), encoding="utf-8")
        tax = {"sites": {s: {"none": w, "remote": "Remote"} for s, (w, _) in SITES.items()}}
        (gj / "tax.json").write_text(json.dumps(tax), encoding="utf-8")
        (gj / "build_site.py").write_text(BUILD, encoding="utf-8")
        if py:
            (gj / "job_classifier.py").write_text(py, encoding="utf-8")
        monkeypatch.setattr(mr, "_PAYLOAD", root)
        return ms.run_one(next(c for c in mr.load_cases() if c["id"] == cid), "-", "staging-gj", None)

    return make


def test_the_cases_are_registered_offline_before_the_deploy():
    by_id = {c["id"]: c for c in mr.load_cases()}
    for cid, (_, titles) in FILES.items():
        c = by_id[cid]
        assert callable(ms.CI[cid]) and len(set(titles)) == len(titles) > 0
        assert (c["needs"], c["sites"], c["phase"]) == ("ci", ["-"], "pre_deploy"), cid


@node
@pytest.mark.parametrize("cid", list(FILES))
def test_a_case_passes_when_every_named_test_passes(payload, cid):
    row = payload(cid)
    assert row["status"] == "PASS", row


@node
@pytest.mark.parametrize("cid", list(FILES))
def test_a_case_fails_when_a_named_test_is_gone_fails_or_is_skipped(payload, cid):
    """Every other test still passes, so only the by-title rule can notice a dropped one."""
    title = FILES[cid][1][-1]
    for how in ({"drop": title}, {"failing": (title,)}, {"skipped": (title,)}):
        assert payload(cid, **how)["status"] == "FAIL", how


@pytest.mark.parametrize("cid", list(FILES))
def test_a_case_without_a_test_file_or_without_node_is_blocked(payload, monkeypatch, cid):
    gone = FILES[cid][0][-1]
    row = payload(cid, gone=gone)
    assert row["status"] == "BLOCKED" and gone in row["reason"]
    monkeypatch.setattr(ms.shutil, "which", lambda name: None)
    assert payload(cid)["status"] == "BLOCKED"


@node
def test_only_the_named_browser_test_may_skip_itself_and_the_skip_is_reported(payload):
    row = payload("J1-ACCOUNTS-011", extra=(BROWSER,), skipped=(BROWSER,))
    assert row["status"] == "PASS" and BROWSER in json.dumps(row)
    assert payload("J1-ACCOUNTS-011", extra=(BROWSER,), failing=(BROWSER,))["status"] == "FAIL"
    assert payload("J1-ACCOUNTS-011", extra=("another test",), skipped=("another test",))["status"] == "FAIL"
    assert payload("J1-COMPANY-009", extra=(BROWSER,), skipped=(BROWSER,))["status"] == "FAIL"


@node
def test_the_region_case_fails_on_the_old_single_label_and_blocks_without_the_classifier(payload):
    row = payload("J1-ACCOUNTS-011", py=OLD_CLASSIFIER)
    assert row["status"] == "FAIL" and "a remote job is filed under Remote" in json.dumps(row)
    assert payload("J1-ACCOUNTS-011", py="raise SystemExit(3)\n")["status"] == "FAIL"
    assert payload("J1-ACCOUNTS-011", py=None)["status"] == "BLOCKED"
