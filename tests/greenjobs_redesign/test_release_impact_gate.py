"""Positive tests for the per-release impact-scoped gate."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign"))
import release_impact_gate as g  # noqa: E402

IMAP = json.loads(g.IMPACT_MAP.read_text(encoding="utf-8"))
TICKETS = json.loads(g.TICKETS.read_text(encoding="utf-8"))
PRES = "execution/gtm_client_workflows/greenjobs_redesign/build_site.py"
# The presentation case ids are read from the real map (never hard-coded here): P1 is the first one.
PRES_CASES = list(IMAP["features"]["presentation"]["cases"])
P1 = PRES_CASES[0]
REGISTRY = {c["id"]: c for c in json.loads(g.CASES.read_text(encoding="utf-8"))["cases"]}


def pres(drop=(), **over):
    """Every presentation case PASS, with overrides (keyword J9_X_001="FAIL") and optional drops."""
    st = {c: "PASS" for c in PRES_CASES if c not in drop}
    st.update({k.replace("_", "-"): v for k, v in over.items()})
    return st


def m(_d=None, **st):
    st = {**(_d or {}), **st}
    return {"rows": [{"case_id": k.replace("_", "-"), "site": "a", "status": v} for k, v in st.items()]}


def base_with_pre(_d=None, **st):
    d = m(_d, **st)
    d["rows"] += [{"case_id": c, "site": "a", "status": "FAIL"} for c in TICKETS["tickets"]]
    return d


def test_tickets_file_matches_ceiling_of_ten():
    assert TICKETS["ceiling"] == 10 and len(TICKETS["tickets"]) == 10


def test_a_live_pass_to_fail_regression_blocks():
    r = g.judge([PRES], [m({**pres(), P1: "FAIL"})], [m(pres())], IMAP, TICKETS)
    assert r["verdict"] == "FAIL" and any(f"[regression] {P1}" in b for b in r["blocking"])


def test_a_regression_on_a_ticketed_case_still_blocks():
    cid = next(iter(TICKETS["tickets"]))
    r = g.judge(["unmapped/x.py"], [{"rows": [{"case_id": cid, "status": "FAIL"}]}],
                [{"rows": [{"case_id": cid, "status": "PASS"}]}], IMAP, TICKETS)
    assert r["verdict"] == "FAIL" and any("[regression]" in b for b in r["blocking"])


def test_mapped_case_skip_blocks():
    r = g.judge([PRES], [m(pres(drop=(P1,)))], [m(pres(drop=(P1,)))], IMAP, TICKETS)
    assert r["verdict"] == "FAIL" and r["cases"][P1]["release"] == "SKIP"


def test_b_unmapped_file_requires_all_cases():
    rel = base = m(pres(J9_OTHER_001="PASS"))
    r = g.judge(["platform_worker/src/auth.js"], [rel], [base], IMAP, TICKETS, all_cases=["J9-NEVER-RUN"])
    assert r["all_cases_required"] and r["unmapped_files"] == ["platform_worker/src/auth.js"]
    assert set(PRES_CASES) | {"J9-OTHER-001", "J9-NEVER-RUN"} <= set(r["required_cases"])
    assert r["verdict"] == "FAIL"  # J9-NEVER-RUN is SKIP on both: untracked, blocks


def test_mapped_only_does_not_require_unrelated_cases():
    r = g.judge([PRES], [m(pres(J9_OTHER_001="FAIL"))],
                [m(pres(J9_OTHER_001="PASS"))], IMAP, TICKETS)
    assert r["verdict"] == "PASS" and "J9-OTHER-001" not in r["required_cases"]


def test_c_preexisting_failure_does_not_block():
    rel = base_with_pre(pres())
    r = g.judge(["unmapped/x.py"], [rel], [rel], IMAP, TICKETS)
    assert r["verdict"] == "PASS", r["blocking"]
    assert sorted(r["preexisting_not_blocking"]) == sorted(TICKETS["tickets"])


def test_d_ceiling_exceeded_blocks():
    t = {**TICKETS, "tickets": {**TICKETS["tickets"], "J3-NEW-001": "new"}}
    rel = base_with_pre(pres())
    r = g.judge([PRES], [rel], [rel], IMAP, t)
    assert r["verdict"] == "FAIL" and any(b.startswith("[ceiling]") for b in r["blocking"])


def test_d_new_untracked_preexisting_blocks():
    rel = base_with_pre(pres(J3_NEW_001="FAIL"))
    r = g.judge(["unmapped/x.py"], [rel], [rel], IMAP, TICKETS)
    assert r["verdict"] == "FAIL" and any("J3-NEW-001" in b for b in r["blocking"])


def test_unknown_status_never_passes():
    assert g.case_status([{"rows": [{"case_id": "X", "status": "pass"}]}]) == {"X": "FAIL"}


def test_cli_writes_record(tmp_path):
    rel = tmp_path / "r.json"
    rel.write_text(json.dumps(m(pres())))
    ch = tmp_path / "c.txt"
    ch.write_text(PRES + "\n")
    out = tmp_path / "rec.json"
    p = subprocess.run([sys.executable, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/release_impact_gate.py"),
                        "judge", "--changed", str(ch), "--release", str(rel), "--baseline", str(rel),
                        "--minutes", "41", "--rollback-minutes", "3", "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr
    rec = json.loads(out.read_text())
    assert rec["files"] == [PRES] and rec["minutes"] == 41 and rec["spend_usd"] == 0.0 and rec["rollback_minutes"] == 3


def test_every_map_case_exists_in_the_registry_and_can_run_on_staging():
    """Guard (23 Dec 2026): the map named two ids that were in no registry, so `plan` refused every
    presentation release. A mapped id must be a real pre-deploy case with a staging-runnable need."""
    bad = []
    for feat, spec in IMAP["features"].items():
        for cid in spec.get("cases", []):
            c = REGISTRY.get(cid)
            if c is None:
                bad.append(f"{feat}: {cid} is not in cases.json")
            elif c.get("phase") != "pre_deploy" or c.get("needs") not in g.NEEDS_ORDER:
                bad.append(f"{feat}: {cid} cannot run on staging ({c.get('phase')}, {c.get('needs')})")
    assert not bad, bad


def test_presentation_feature_requires_at_least_one_case():
    assert PRES_CASES, "an empty list would let a visual release through with nothing run"
