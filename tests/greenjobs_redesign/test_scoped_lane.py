"""Scoped release lane (operator 22 Dec 2026): a release runs, and is blocked by, only the cases its change can affect.

Positive tests on real input: the 20 files of the erase release (0257fcc4..3e14b529) resolve to the expected case ids,
an unmapped file refuses, only the required cases are asked of the matrix, and the full lane's workflow text is intact.
"""

import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GJ = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(GJ))
import release_impact_gate as g  # noqa: E402
import release_scope_gate as rsg  # noqa: E402

IMAP = json.loads(g.IMPACT_MAP.read_text(encoding="utf-8"))
CASES = json.loads(g.CASES.read_text(encoding="utf-8"))
SHA, BASE = (
    "3e14b529914f332073870449295acf7aa32cbe7b",
    "0257fcc43531ca6bdfcdde117d567376c73e78c5",
)
P = "execution/gtm_client_workflows/greenjobs_redesign/"
# git diff --name-only 0257fcc4..3e14b529 (the erase release), 20 files
ERASE_FILES = [
    "directives/gtm_client_workflows/greenjobs_redesign.md",
    "docs/continuity/greenjobs.md",
    P + "deploy/release.py",
    P + "deploy/release_count_gate.py",
    P + "deploy/release_impact.json",
    P + "deploy/smoke.py",
    P + "deploy/smoke_expected.json",
    P + "deploy/staging_gj.py",
    P + "platform_worker/src/accounts/erase.js",
    P + "platform_worker/src/accounts/routes.js",
    P + "platform_worker/src/index.js",
    P + "platform_worker/wrangler.toml",
    "tests/greenjobs_matrix/cases.json",
]
EXPECTED = [
    "J1-PERM-003",
    "J1-PERM-004",
    "J1-SIGNIN-013",
    "J3-PROFILE-002",
    "J3-SEARCH-001",
    "J3-SEARCH-003",
]
EXPECTED_BY_NEEDS = {
    "live_ro": ["J1-PERM-003", "J3-SEARCH-001", "J3-SEARCH-003"],
    "ci": ["J1-SIGNIN-013"],
    "staging_write": ["J3-PROFILE-002"],
    "live_signin": ["J1-PERM-004"],
}


def erase_files():
    return ERASE_FILES + [
        f"tests/greenjobs_redesign/platform/t{i}.test.mjs" for i in range(7)
    ]


def plan(files=None):
    return g.plan(files if files is not None else erase_files(), IMAP, CASES)


def matrices(pl, over=None, extra=()):
    rows = [
        {"case_id": c, "site": s, "status": (over or {}).get(c, "PASS")}
        for c in pl["required_cases"]
        for s in (pl["sites"][c] or ["-"])
    ]
    return [
        {"rows": rows + [{"case_id": c, "site": "ie", "status": "PASS"} for c in extra]}
    ]


def maint(problems):
    return {
        "gate": "staging_evidence_maintenance",
        "sha": SHA,
        "evaluated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "problems": problems,
    }


# ---------------------------------------------------------------- map + plan
def test_the_erase_release_resolves_to_exactly_the_expected_cases():
    pl = plan()
    assert len(pl["files"]) == 20
    assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == []
    assert pl["required_cases"] == EXPECTED
    assert {k: sorted(v) for k, v in pl["by_needs"].items()} == EXPECTED_BY_NEEDS


def test_erase_feature_alone_requires_the_account_delete_case():
    pl = plan([P + "platform_worker/src/accounts/erase.js"])
    assert pl["ok"] and pl["required_cases"] == ["J3-PROFILE-002"]
    assert pl["by_needs"] == {"staging_write": ["J3-PROFILE-002"]}


def test_an_unmapped_file_refuses_the_lane():
    pl = plan(erase_files() + [P + "platform_worker/src/apply/routes.js"])
    assert not pl["ok"]
    assert pl["unmapped_files"] == [P + "platform_worker/src/apply/routes.js"]
    assert any(r.startswith("[unmapped]") for r in pl["refusals"])


def test_a_worker_src_change_with_no_case_and_an_empty_diff_refuse():
    imap = json.loads(json.dumps(IMAP))
    imap["features"]["erase"]["cases"] = []
    pl = g.plan([P + "platform_worker/src/accounts/erase.js"], imap, CASES)
    assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"])
    assert not plan([])["ok"]
    # docs / tooling only (audit round 1): an empty required set refuses, whatever the files are
    pl = plan(["docs/x.md", P + "deploy/smoke.py"])
    assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"])
    assert not plan([P + "deploy/pages_proxy/worker.js"])["ok"]


def test_a_required_id_missing_from_the_registry_refuses():
    imap = json.loads(json.dumps(IMAP))
    imap["features"]["erase"]["cases"] = ["J9-NOPE-001"]
    pl = g.plan([P + "platform_worker/src/accounts/erase.js"], imap, CASES)
    assert not pl["ok"] and any(r.startswith("[registry]") for r in pl["refusals"])


def test_deploy_tooling_maps_to_no_case_and_says_why():
    f = IMAP["features"]["deploy_tooling"]
    assert f["cases"] == [] and "PINNED tooling" in f["comment"]
    assert IMAP["features"]["erase"]["cases"] == ["J3-PROFILE-002"]


# ---------------------------------------------------------------- scoped judge + record
def test_scoped_record_passes_only_when_every_required_case_passes():
    pl = plan()
    rec = g.scoped_judge(pl, matrices(pl), SHA, BASE)
    assert rec["verdict"] == "PASS" and rec["lane"] == "scoped" and rec["sha"] == SHA
    assert rec["executed_cases"] == EXPECTED == rec["required_cases"]
    assert g.verify_scoped_record(rec, SHA, IMAP, CASES) == []


def test_blocked_skip_fail_and_a_missing_site_are_not_pass():
    pl = plan()
    for st in ("BLOCKED", "FAIL", "NOT_AUTOMATED"):
        rec = g.scoped_judge(pl, matrices(pl, {"J3-PROFILE-002": st}), SHA, BASE)
        assert rec["verdict"] == "FAIL" and any(
            "J3-PROFILE-002" in b for b in rec["blocking"]
        ), st
    m = matrices(pl)
    m[0]["rows"] = [r for r in m[0]["rows"] if r["case_id"] != "J1-PERM-004"]
    rec = g.scoped_judge(pl, m, SHA, BASE)
    assert rec["verdict"] == "FAIL" and any(
        "J1-PERM-004: SKIP" in b for b in rec["blocking"]
    )
    m = matrices(pl)
    m[0]["rows"] = [
        r
        for r in m[0]["rows"]
        if not (r["case_id"] == "J3-PROFILE-002" and r["site"] == "uk")
    ]
    rec = g.scoped_judge(pl, m, SHA, BASE)
    assert rec["verdict"] == "FAIL" and any(
        "no PASS row for site(s) ['uk']" in b for b in rec["blocking"]
    )


def test_a_case_outside_the_required_set_in_the_run_blocks():
    pl = plan()
    rec = g.scoped_judge(pl, matrices(pl, extra=["J5-NEG-003"]), SHA, BASE)
    assert rec["verdict"] == "FAIL" and any(
        b.startswith("[scope]") for b in rec["blocking"]
    )


def test_record_for_another_sha_or_a_narrowed_required_set_is_refused():
    pl = plan()
    rec = g.scoped_judge(pl, matrices(pl), SHA, BASE)
    assert g.verify_scoped_record(rec, BASE, IMAP, CASES)
    assert g.verify_scoped_record(None, SHA, IMAP, CASES)
    forged = dict(
        rec, required_cases=["J1-SIGNIN-013"], executed_cases=["J1-SIGNIN-013"]
    )
    assert g.verify_scoped_record(forged, SHA, IMAP, CASES)
    assert g.verify_scoped_record(dict(rec, verdict="FAIL"), SHA, IMAP, CASES)


# ---------------------------------------------------------------- blocking judge (staging + promote)
NOT_RUN_OUTSIDE = [
    "[failed] J5-NEG-003 required: NOT_RUN (baseline safety case)",
    "[failed] J1-LIST-001 required: NOT_RUN",
    "[failed] J1-COMPANY-004 required: NOT-BUILT",
    "[protection] J7-PROD-001 protection missing or not PASS: ['staging case J1-LIST-002=NOT_RUN']",
    "[failed] J2-APPS-001 NOT_RUN and not COVERED_BY_TEST: ['x']",
]
# what release_count_gate really emits for a row absent from a subset matrix (audit round 1): str(None)
ABSENT_ROW_OUTSIDE = [
    "[protection] J1-SIGNIN-006 protection missing or not PASS: ['staging case J1-SIGNIN-011=None', 'staging case J1-PERM-002=None']",
]


def scoped_inputs():
    pl = plan()
    return g.scoped_judge(pl, matrices(pl), SHA, BASE), pl


def test_a_protection_row_absent_from_the_subset_matrix_does_not_block_but_a_required_one_does():
    rec, pl = scoped_inputs()
    assert rsg.judge(
        None, maint(NOT_RUN_OUTSIDE + ABSENT_ROW_OUTSIDE), SHA, 1, scoped=rec, scoped_plan=pl, lane="scoped"
    ) == (True, [])
    inside = ["[protection] J7-PROD-001 protection missing or not PASS: ['staging case J3-PROFILE-002=None']"]
    ok, why = rsg.judge(None, maint(inside), SHA, 1, scoped=rec, scoped_plan=pl, lane="scoped")
    assert not ok and why


def test_judge_passes_a_scoped_release_and_never_counts_unrun_cases_as_blocking():
    rec, pl = scoped_inputs()
    assert rsg.judge(
        None, maint(NOT_RUN_OUTSIDE), SHA, 1, scoped=rec, scoped_plan=pl, lane="scoped"
    ) == (True, [])


def test_the_same_problems_still_block_the_full_lane():
    rel = {"gate": "greenjobs_release_scope", "sha": SHA, "verdict": "PASS"}
    ok, why = rsg.judge(rel, maint(NOT_RUN_OUTSIDE), SHA, 1)
    assert not ok and len(why) == 3


def test_judge_blocks_a_required_case_problem_and_every_other_class():
    rec, pl = scoped_inputs()
    for p in (
        "[failed] J3-PROFILE-002 required: NOT_RUN",
        "[failed] J5-NEG-003 required: FAIL (baseline safety case)",
        "[incomplete] J5-NEG-003 required: PASS missing sites ['uk']",
        "[protection] J7-PROD-001 protection missing or not PASS: ['staging smoke apply=fail']",
        "[protection] J7-PROD-001 protection missing or not PASS: ['staging case J3-PROFILE-002=NOT_RUN']",
        "[protection] J7-PROD-001 protection missing or not PASS: ['staging case J1-LIST-002=NOT_RUN', 'protections incomplete (needs pre and post)']",
        "[sha] evidence is for another sha",
        "[artifact] payload digest mismatch",
        "[ci] greenjobs-ci not green",
        "[smoke] staging smoke not full",
        "[unverifiable] J7-PROD-002: production_only",
        "[baseline] baseline is not the lkg",
    ):
        ok, why = rsg.judge(
            None, maint([p]), SHA, 1, scoped=rec, scoped_plan=pl, lane="scoped"
        )
        assert not ok and len(why) == 1, p


def test_judge_fails_closed_on_a_missing_failed_or_other_sha_record_and_on_plan_drift():
    rec, pl = scoped_inputs()
    j = lambda r, p, sha=SHA: rsg.judge(
        None, maint([]), sha, 0, scoped=r, scoped_plan=p, lane="scoped"
    )[
        0
    ]  # noqa: E731
    assert j(rec, pl)
    assert not j(None, pl)
    assert not j(rec, None)
    assert not j(dict(rec, verdict="FAIL", blocking=["x"]), pl)
    assert not j(dict(rec, sha=BASE), pl)
    assert not j(rec, pl, BASE)
    # the plan recomputed at promote sees one more changed file than the record: refused
    assert not j(rec, plan(erase_files() + ["docs/late.md"]))
    # a refused plan never vouches
    assert not j(rec, plan(erase_files() + [P + "platform_worker/src/apply/routes.js"]))
    # a release-scope PASS report cannot stand in for the scoped record, and a scoped record cannot ride the full lane
    rel = {"gate": "greenjobs_release_scope", "sha": SHA, "verdict": "PASS"}
    assert not rsg.judge(rel, maint([]), SHA, 0, lane="scoped")[0]
    assert not rsg.judge(rel, maint([]), SHA, 0, scoped=rec, scoped_plan=pl)[0]
    assert rsg.judge(rel, maint([]), SHA, 0) == (True, [])


def test_cli_judge_scoped_exit_codes(tmp_path, capsys):
    rec, pl = scoped_inputs()
    (tmp_path / "r.json").write_text(json.dumps(rec))
    (tmp_path / "p.json").write_text(json.dumps(pl))
    (tmp_path / "m.json").write_text(json.dumps(maint(NOT_RUN_OUTSIDE)))
    args = [
        "judge",
        "--lane",
        "scoped",
        "--sha",
        SHA,
        "--scoped-plan",
        str(tmp_path / "p.json"),
        "--maintenance",
        str(tmp_path / "m.json"),
        "--maintenance-rc",
        "1",
    ]
    assert rsg._cli(args + ["--scoped", str(tmp_path / "r.json")]) == 0
    out = capsys.readouterr().out
    assert "[NOT RUN, scoped lane, not passed] 4 case(s)" in out and "J5-NEG-003" in out
    assert rsg._cli(args + ["--scoped", str(tmp_path / "absent.json")]) == 1
    assert (
        rsg._cli(["judge", "--sha", SHA, "--maintenance", str(tmp_path / "m.json")])
        == 2
    )


def judge_cli(tmp_path, capsys, rec, pl, problems):
    """(exit code, ::error:: lines, ::warning::[tolerated] lines, last line) of the judge CLI in the scoped lane."""
    for n, o in (("r", rec), ("p", pl), ("m", maint(problems))):
        (tmp_path / f"{n}.json").write_text(json.dumps(o), encoding="utf-8")
    rc = rsg._cli(["judge", "--lane", "scoped", "--sha", SHA, "--scoped-plan", str(tmp_path / "p.json"), "--maintenance",
                   str(tmp_path / "m.json"), "--maintenance-rc", "1", "--scoped", str(tmp_path / "r.json")])
    out = capsys.readouterr().out.strip().splitlines()
    return (rc, [x for x in out if x.startswith("::error::")], [x for x in out if x.startswith("::warning::[tolerated")],
            out[-1])


REAL = "[artifact] payload digest mismatch"
REQUIRED_NOT_RUN = "[failed] J3-PROFILE-002 required: NOT_RUN"
COUNTED = 3  # of the 5 NOT_RUN_OUTSIDE lines: judge() skips the 2 acceptance ones in every lane, so they never print


def test_a_failed_record_prints_the_tolerated_lines_as_warnings_and_the_real_reasons_as_errors(tmp_path, capsys):
    """RCA D-6: with a failed record every not-run case outside the release was printed as a blocking error, so the
    one real reason was lost among them."""
    rec, pl = scoped_inputs()
    bad = dict(rec, verdict="FAIL", blocking=["x"])
    tolerable = NOT_RUN_OUTSIDE + ABSENT_ROW_OUTSIDE
    rc, errors, tolerated, last = judge_cli(tmp_path, capsys, bad, pl, tolerable + [REAL, REQUIRED_NOT_RUN])
    assert rc == 1 and len(tolerated) == COUNTED + len(ABSENT_ROW_OUTSIDE), (
        errors,
        tolerated,
    )
    assert (
        len(errors) == 3
    ), errors  # the failed record, the digest and the required case
    assert any("[scoped]" in e for e in errors)
    assert any("payload digest mismatch" in e for e in errors) and any("J3-PROFILE-002" in e for e in errors)
    assert not any("J5-NEG-003" in e for e in errors)  # not run, outside the required set
    assert last == f"release-scope judge: FAIL ({len(errors) + len(tolerated)} blocking)"  # the count is unchanged


def test_tolerated_lines_after_a_real_reason_are_labelled_too(tmp_path, capsys):
    rec, pl = scoped_inputs()
    rc, errors, tolerated, _ = judge_cli(tmp_path, capsys, rec, pl, [REAL] + NOT_RUN_OUTSIDE)
    assert rc == 1 and len(errors) == 1 and "payload digest mismatch" in errors[0]
    assert len(tolerated) == COUNTED


def test_nothing_is_labelled_tolerated_without_a_usable_plan(tmp_path, capsys):
    rec, pl = scoped_inputs()
    rc, errors, tolerated, _ = judge_cli(tmp_path, capsys, rec, dict(pl, ok=False), NOT_RUN_OUTSIDE)
    assert rc == 1 and tolerated == [] and len(errors) == 1 + COUNTED


def test_the_tolerated_label_changes_no_verdict_and_no_exit_code(tmp_path, capsys):
    """Exit codes for pass and fail records equal the recorded ones of the version before the label (28 Dec) and
    judge()'s own verdict, which release.py and the promote read."""
    rec, pl = scoped_inputs()
    bad = dict(rec, verdict="FAIL", blocking=["x"])
    before = [
        (rec, pl, NOT_RUN_OUTSIDE, 0),
        (rec, pl, [], 1),  # maintenance gate exited 1 with no problems: crash
        (rec, pl, [REAL], 1),
        (rec, pl, [REQUIRED_NOT_RUN], 1),
        (rec, pl, NOT_RUN_OUTSIDE + [REAL], 1),
        (bad, pl, NOT_RUN_OUTSIDE, 1),  # only tolerated lines beside the failed record: still a FAIL
        (bad, pl, [REAL], 1),
        (dict(rec, sha=BASE), pl, NOT_RUN_OUTSIDE, 1),
        (rec, dict(pl, ok=False), NOT_RUN_OUTSIDE, 1),
        (None, pl, NOT_RUN_OUTSIDE, 1),
    ]
    for r, p, problems, want in before:
        rc, errors, _, last = judge_cli(tmp_path, capsys, r, p, problems)
        ok, why = rsg.judge(None, maint(problems), SHA, 1, scoped=r, scoped_plan=p, lane="scoped")
        assert rc == want == (0 if ok else 1), (problems, last)
        assert last == ("release-scope judge: PASS" if ok else f"release-scope judge: FAIL ({len(why)} blocking)")
        assert bool(errors) is (rc == 1), "a FAIL always names at least one error"


# ---------------------------------------------------------------- the case filter (matrix_run --ids per needs group)
def test_the_lane_asks_the_matrix_for_only_the_required_ids_of_each_group():
    import matrix_run

    reg = {c["id"]: c for c in CASES["cases"]}
    pl = plan()
    assert set(pl["by_needs"]) <= set(g.NEEDS_ORDER)
    for needs, ids in pl["by_needs"].items():
        assert ids and all(
            reg[i]["needs"] == needs and reg[i]["phase"] == "pre_deploy" for i in ids
        )
        # what `matrix_run.py --needs <needs> --ids <ids>` selects: exactly these cases, nothing else
        sel = [c["id"] for c in CASES["cases"] if c["id"] in set(ids)]
        assert sorted(sel) == sorted(ids)
    assert "--ids" in Path(matrix_run.__file__).read_text(encoding="utf-8")
    assert sorted(i for v in pl["by_needs"].values() for i in v) == pl["required_cases"]


# ---------------------------------------------------------------- workflow text: the full lane is untouched
WF = ROOT / ".github/workflows"
BEGIN, END = "# scoped-lane begin", "# scoped-lane end"
UNGUARDED_OK = (
    "LANE=\"${{ github.event_name == 'workflow_dispatch' && inputs.lane || 'full' }}\"",
    "IG=_gate/execution/gtm_client_workflows/greenjobs_redesign/release_impact_gate.py",
    "LANE: ${{ inputs.lane }}",
    "BASE: ${{ inputs.baseline_sha }}",
    "fi",
    '[ -n "${SCOPED_RECORD:-}" ] && extra+=(--scoped-record "$SCOPED_RECORD" --scoped-plan "$SCOPED_PLAN")',
)


def split(name):
    """(lines outside the scoped blocks, [block lines])"""
    outside, blocks, cur = [], [], None
    for ln in (WF / name).read_text(encoding="utf-8").splitlines():
        t = ln.strip()
        if t == BEGIN:
            assert cur is None, "nested scoped-lane block"
            cur = []
        elif t == END:
            assert cur is not None, "scoped-lane end without begin"
            blocks.append(cur)
            cur = None
        elif cur is not None:
            cur.append(t)
        else:
            outside.append(ln)
    assert cur is None, "unterminated scoped-lane block"
    return outside, blocks


def test_every_scoped_line_sits_in_a_marked_guarded_block():
    for name, n_blocks in (
        ("greenjobs_cd_staging.yml", 5),
        ("greenjobs_promote.yml", 4),
    ):
        outside, blocks = split(name)
        assert len(blocks) == n_blocks, name
        hits = [
            ln
            for ln in outside
            if not ln.strip().startswith("#")
                and re.search(r"(?<!release-)\bscoped\b|SCOPED_|\$LANE|SPLAN|SREC|\$IG\b|release_impact_gate", ln)
        ]
        assert hits == ["        options: [full, presentation, scoped]"], (name, hits)
        for b in blocks:
            code = [x for x in b if x and not x.startswith("#")]
            guarded = code[0] == 'if [ "$LANE" = scoped ]; then' or any(
                "inputs.lane == 'scoped'" in x for x in code
            )
            assert guarded or all(x in UNGUARDED_OK for x in code), (name, code[:2])


def test_the_full_and_presentation_lanes_keep_their_steps():
    outside, _ = split("greenjobs_cd_staging.yml")
    text = "\n".join(outside)
    for needle in (
        "for needs in live_ro ci live_write staging_write live_signin; do",
        "live_signin) release_scope_run; stage_sessions; extra=(--session-final) ;;",
        'python "$M" --env "$STAGE_ENV" --needs "$needs" --run-id "$RUN_ID" --out "$LEDGER/matrix_$needs" "${extra[@]}" \\',
        'python "$GJ/release_count_gate.py" build-evidence --sha "$SHA" --env "$STAGE_ENV" --run-id "$RUN_ID" \\',
        'python "$GJ/release_count_gate.py" check-evidence --mode maintenance --evidence "$LEDGER/staging_evidence.json" \\',
        'python "$GJ/trusted_ci.py" verify --dir .tmp/trusted_ci --repo "$GITHUB_REPOSITORY" --app-sha "$SHA" \\',
        'python "$RSG" judge --sha "$SHA" --release "$LEDGER/gate/release_scope_gate_${SHA:0:12}.json" \\',
        'presentation_lane_guard.py check --repo . --baseline "$BASE" --sha "$CAND"',
        "inputs.lane == 'presentation'",
    ):
        assert text.count(needle) >= 1, needle
    # the scoped path keeps the same maintenance evidence check and trusted-CI verdict: it ends after them
    full = (WF / "greenjobs_cd_staging.yml").read_text(encoding="utf-8")
    assert (
        full.index("check-evidence --mode maintenance")
        < full.index("judge --lane scoped")
        < full.index('python "$RSG" judge --sha "$SHA" --release')
    )
    pro_out, _ = split("greenjobs_promote.yml")
    ptext = "\n".join(pro_out)
    for needle in (
        'rel="staging_evidence/gate/release_scope_gate_${SHA:0:12}.json"',
        "verify-promotable --record staging_ledger/deploy_record.json",
        "'.tooling_sha == $t' staging_evidence/staging_evidence.json",
        '--run-prefix "$STAGING_RUN_PREFIX" --release-scope-report "$REL_SCOPE_REPORT" \\',
        "phase-ids --phase production_only",
    ):
        assert ptext.count(needle) == 1, needle
    pro = (WF / "greenjobs_promote.yml").read_text(encoding="utf-8")
    # in promote, the scoped branch sits after the maintenance check and before the provenance checks both lanes share
    assert (
        pro.index("check-evidence --mode maintenance")
        < pro.index("judge --lane scoped")
        < pro.index("'.tooling_sha == $t' staging_evidence/staging_evidence.json")
    )


# ---------------------------------------------------------------- shared apply budget (smoke full spends it first)
def test_a_required_case_that_posts_to_apply_refuses_the_lane():
    hot = g.apply_posting_cases()
    assert "J5-NEG-003" in hot and hot.isdisjoint(EXPECTED)
    assert not {"J1-LIST-001", "J1-LIST-002"} & set(EXPECTED)
    imap = json.loads(json.dumps(IMAP))
    imap["features"]["erase"]["cases"] = ["J3-PROFILE-002", "J5-NEG-003"]
    pl = g.plan([P + "platform_worker/src/accounts/erase.js"], imap, CASES)
    assert not pl["ok"]
    assert [r for r in pl["refusals"] if r.startswith("[apply-limit]")] and "J5-NEG-003" in pl["refusals"][0]
    # the erase release itself posts no application, so it fits
    assert not any(r.startswith("[apply-limit]") for r in plan()["refusals"])


def test_apply_detection_follows_helpers_and_late_registrations(tmp_path):
    src = tmp_path / "r.py"
    src.write_text(
        "def _apply(c): pass\ndef helper(c): return _apply(c)\ndef a(c): helper(c)\ndef b(c): pass\n"
        "def d(c): _apply(c)\nRUN = {'X-1': a, 'X-2': b}\nRUN['X-3'] = d\n"
    )
    assert g.apply_posting_cases(src) == {"X-1", "X-3"}


# ---------------------------------------------------------------- Release B (23 Dec): the four Worker files
RELEASE_B_FILES = {
    "platform_worker/src/security_headers.js": ["J6-SEC-001", "J6-SEC-003"],
    "platform_worker/src/accounts/companies.js": ["J1-COMPANY-008"],
    "platform_worker/src/mail.js": ["J6-EMAIL-003"],
    "platform_worker/src/routes/apply.js": ["J6-EMAIL-003"],
}


def test_each_release_b_file_is_mapped_to_its_own_cases():
    for rel, want in RELEASE_B_FILES.items():
        pl = plan([P + rel])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], rel
        assert pl["required_cases"] == want, rel


def test_the_release_b_files_resolve_to_exactly_four_cases_and_never_post_to_apply():
    pl = plan([P + rel for rel in RELEASE_B_FILES])
    assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == []
    assert pl["required_cases"] == ["J1-COMPANY-008", "J6-EMAIL-003", "J6-SEC-001", "J6-SEC-003"]
    assert {k: sorted(v) for k, v in pl["by_needs"].items()} == {
        "ci": ["J1-COMPANY-008", "J6-EMAIL-003"],
        "live_ro": ["J6-SEC-001", "J6-SEC-003"],
    }
    assert not set(pl["required_cases"]) & set(g.apply_posting_cases())
    by_id = {c["id"]: c for c in CASES["cases"]}
    assert all(by_id[i]["phase"] == "pre_deploy" for i in pl["required_cases"])


def test_release_b_globs_are_exact_files_and_a_neighbour_stays_unmapped():
    for name in ("release_b_security_headers", "release_b_companies_console", "release_b_application_email"):
        f = IMAP["features"][name]
        assert f["cases"] and not any(ch in gl for gl in f["globs"] for ch in "*?[")
    pl = plan([P + "platform_worker/src/routes/applications.js"])
    assert not pl["ok"] and any(r.startswith("[unmapped]") for r in pl["refusals"])


def test_a_release_b_feature_stripped_of_its_cases_refuses():
    imap = json.loads(json.dumps(IMAP))
    imap["features"]["release_b_application_email"]["cases"] = []
    pl = g.plan([P + "platform_worker/src/mail.js"], imap, CASES)
    assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"])


# ---------------------------------------------------------------- Release C (multi-region jobs): the nine files
FEATURE_FILE = "deliverables/greenjobs_migration_2026-11-06/build/features/boards_current_jobs.feature"
RELEASE_C_FILES = {
    FEATURE_FILE: ["J3-SEARCH-005", "J3-SEARCH-006"],
    P + "platform_worker/src/routes/public.js": ["J3-SEARCH-005", "J3-SEARCH-006"],
    P + "platform_worker/src/listmail/alerts.js": ["J3-ALERTS-004", "J3-ALERTS-005"],
    P + "platform_worker/src/facets.js": ["J1-POST-006"],
    P + "platform_worker/src/routes/admin.js": ["J1-POST-006"],
    P + "platform_worker/src/routes/console.js": ["J1-POST-006"],
    P + "platform_worker/src/routes/employer.js": ["J2-JOBS-007"],
    P + "platform_worker/src/routes/import.js": ["J1-ACCOUNTS-009"],
    P + "job_classifier.py": ["J1-ACCOUNTS-010"],
}
RELEASE_C_FEATURES = sorted(n for n in IMAP["features"] if n.startswith("release_c_"))


def test_each_release_c_file_is_mapped_to_its_own_cases():
    assert len(RELEASE_C_FILES) == 9
    for path, want in RELEASE_C_FILES.items():
        pl = plan([path])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], path
        assert pl["required_cases"] == want, path


def test_the_release_c_files_resolve_to_exactly_eight_cases_and_never_post_to_apply():
    pl = plan(list(RELEASE_C_FILES))
    assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == []
    ci_ids = ["J1-ACCOUNTS-009", "J1-ACCOUNTS-010", "J1-POST-006", "J2-JOBS-007", "J3-ALERTS-004"]
    ci_ids += ["J3-ALERTS-005", "J3-SEARCH-006"]
    assert pl["required_cases"] == sorted([*ci_ids, "J3-SEARCH-005"])
    assert {k: sorted(v) for k, v in pl["by_needs"].items()} == {"ci": ci_ids, "live_ro": ["J3-SEARCH-005"]}
    assert not set(pl["required_cases"]) & set(g.apply_posting_cases())
    by_id = {c["id"]: c for c in CASES["cases"]}
    assert all(by_id[i]["phase"] == "pre_deploy" for i in pl["required_cases"])


def test_release_c_globs_are_exact_files_and_a_neighbour_stays_unmapped():
    assert len(RELEASE_C_FEATURES) == 6
    globs = [gl for n in RELEASE_C_FEATURES for gl in IMAP["features"][n]["globs"]]
    assert sorted(globs) == sorted(RELEASE_C_FILES) and not any(ch in gl for gl in globs for ch in "*?[")
    assert all(IMAP["features"][n]["cases"] for n in RELEASE_C_FEATURES)
    pl = plan([P + "platform_worker/src/routes/signups.js"])
    assert not pl["ok"] and any(r.startswith("[unmapped]") for r in pl["refusals"])


def test_a_release_c_feature_stripped_of_its_cases_refuses():
    for name in RELEASE_C_FEATURES:
        imap = json.loads(json.dumps(IMAP))
        imap["features"][name]["cases"] = []
        pl = g.plan(imap["features"][name]["globs"][:1], imap, CASES)
        assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"]), name


def test_the_release_c_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2027-01-07-rel-c-on-b"] == ["bff7ad24b2913f9ba367713573802012c8bcb544"]


def test_the_release_d_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2026-12-23-rel-d-on-c"] == ["68c23b9472cd00e8dda93217fea0f45f4f7742c1"]


# ---------------------------------------------------------------- Release E (test companies hidden, editor text): five files
RELEASE_E_FILES = {
    P + "platform_worker/src/render/lib.js": ["J3-SEARCH-007"],
    P + "platform_worker/src/routes/board.js": ["J3-SEARCH-007"],
    P + "platform_worker/src/test_employers.json": ["J3-SEARCH-007"],
    P + "platform_worker/src/render/sanitise.js": ["J1-POST-007"],
    P + "platform_worker/src/validate.js": ["J1-POST-007"],
}
RELEASE_E_FEATURES = sorted(n for n in IMAP["features"] if n.startswith("release_e_"))


def test_each_release_e_file_is_mapped_to_its_own_case():
    assert len(RELEASE_E_FILES) == 5
    for path, want in RELEASE_E_FILES.items():
        pl = plan([path])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], path
        assert pl["required_cases"] == want, path


def test_the_release_e_files_resolve_to_exactly_two_ci_cases_and_never_post_to_apply():
    pl = plan(list(RELEASE_E_FILES))
    assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == []
    ids = ["J1-POST-007", "J3-SEARCH-007"]
    assert pl["required_cases"] == ids
    assert {k: sorted(v) for k, v in pl["by_needs"].items()} == {"ci": ids}
    assert not set(ids) & set(g.apply_posting_cases())
    by_id = {c["id"]: c for c in CASES["cases"]}
    assert all(by_id[i]["phase"] == "pre_deploy" for i in ids)


def test_release_e_globs_are_exact_files():
    assert len(RELEASE_E_FEATURES) == 2
    globs = [gl for n in RELEASE_E_FEATURES for gl in IMAP["features"][n]["globs"]]
    assert sorted(globs) == sorted(RELEASE_E_FILES) and not any(ch in gl for gl in globs for ch in "*?[")
    assert all(IMAP["features"][n]["cases"] for n in RELEASE_E_FEATURES)


def test_a_release_e_feature_stripped_of_its_cases_refuses():
    for name in RELEASE_E_FEATURES:
        imap = json.loads(json.dumps(IMAP))
        imap["features"][name]["cases"] = []
        pl = g.plan(imap["features"][name]["globs"][:1], imap, CASES)
        assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"]), name


def test_the_release_e_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2026-12-23-rel-e-on-d"] == ["3bfc9093dedf15dbded73739f9ca6cc767ad2803"]


# ---------------------------------------------------------------- R18: duplicate / unexpected result rows
def test_a_duplicate_row_cannot_hide_an_earlier_failure():
    pl = plan()
    cid = "J3-PROFILE-002"
    site = (pl["sites"][cid] or ["-"])[0]
    for first, second in (("FAIL", "PASS"), ("PASS", "FAIL"), ("PASS", "PASS")):
        m = matrices(pl, {cid: first})
        m.append({"rows": [{"case_id": cid, "site": site, "status": second}]})
        rec = g.scoped_judge(pl, m, SHA, BASE)
        assert rec["verdict"] == "FAIL", (first, second)
        assert any(b.startswith("[rows] duplicate") and cid in b for b in rec["blocking"])
        worst = "FAIL" if "FAIL" in (first, second) else "PASS"
        assert rec["cases"][cid]["sites"][site] == worst, (first, second)
        assert g.verify_scoped_record(rec, SHA, IMAP, CASES)


def test_a_row_for_an_unregistered_site_or_without_a_case_id_blocks():
    pl = plan()
    m = matrices(pl)
    m[0]["rows"].append({"case_id": "J3-PROFILE-002", "site": "zz", "status": "PASS"})
    rec = g.scoped_judge(pl, m, SHA, BASE)
    assert rec["verdict"] == "FAIL" and any("unexpected site 'zz'" in b for b in rec["blocking"])
    m = matrices(pl)
    m[0]["rows"].append({"site": "ie", "status": "PASS"})
    rec = g.scoped_judge(pl, m, SHA, BASE)
    assert rec["verdict"] == "FAIL" and any("without a case id" in b for b in rec["blocking"])


def test_the_sitemap_host_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2026-12-24-sitemap-host"] == ["747aa0745c68cf586816344b4aeb0267cdd7f10c"]


def test_the_alert_wording_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2026-12-24-alert-wording"] == ["f4fee8e852772f6838ac986695c277f60ffe7a4e"]


def test_the_font_sizes_branch_is_allowlisted_at_its_sha():
    rel = json.loads((GJ / "deploy/release_branches.json").read_text(encoding="utf-8"))["releases"]
    assert rel["release/2026-12-25-font-sizes"] == ["ab5554e71f53b2944668f08e8ecda6cd82db18ab"]


# ---------------------------------------------------------------- Release 2 of 28 Dec 2026
W2 = P + "platform_worker/src/"
TIME_LIMIT_CASES = ["J1-PERM-003", "J1-PERM-004", "J1-SIGNIN-013", "J3-PROFILE-002", "J3-SEARCH-001", "J3-SEARCH-003"]
STAFF_SIGNOUT_CASES = ["J1-SIGNIN-007", "J1-SIGNIN-014"]
RELEASE_2_FILES = {
    **{W2 + f: TIME_LIMIT_CASES for f in ("within.js", "rate_counter.js", "ratelimit.js")},
    # changed by release 2 (time limits) and release 3 (staff sign-out): it owes the cases of both
    W2 + "auth.js": sorted([*TIME_LIMIT_CASES, *STAFF_SIGNOUT_CASES]),
    W2 + "live_stamp.js": ["J3-SEARCH-008"],
    W2 + "edge_cache.js": ["J3-SEARCH-008"],
    W2 + "routes/landing.js": ["J3-SEARCH-001", "J3-SEARCH-008"],
    P + "ops/board_counts.py": ["J3-SEARCH-008"],
    W2 + "candidate_mail.js": ["J6-EMAIL-004"],
    W2 + "accounts/member_apply.js": ["J2-APPS-003", "J6-EMAIL-004"],
    W2 + "accounts/admin.js": ["J1-COMPANY-009"],
    W2 + "routes/logos.js": ["J1-COMPANY-009"],
    W2 + "taxonomy.json": ["J1-ACCOUNTS-011"],
    P + "validate_site.py": ["J6-UX-001", "J6-UX-002"],
}
RELEASE_2_CI = ["J1-ACCOUNTS-011", "J1-COMPANY-009", "J2-APPS-003", "J3-SEARCH-008", "J6-EMAIL-004"]
RELEASE_2_FEATURES = sorted(n for n in IMAP["features"] if n.startswith("release_2_"))


def test_each_release_2_file_is_mapped_to_its_own_cases():
    for path, want in RELEASE_2_FILES.items():
        pl = plan([path])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], path
        assert pl["required_cases"] == want, path


def test_the_release_2_features_are_exact_files_that_need_cases_and_never_post_to_apply():
    assert len(RELEASE_2_FEATURES) == 8
    globs = [gl for n in RELEASE_2_FEATURES for gl in IMAP["features"][n]["globs"]]
    assert set(RELEASE_2_FILES) <= set(globs) and not any(ch in gl for gl in globs for ch in "*?[")
    pl = plan(globs)
    assert pl["ok"] and pl["unmapped_files"] == []
    assert pl["required_cases"] == sorted([*RELEASE_2_CI, *TIME_LIMIT_CASES, *STAFF_SIGNOUT_CASES, "J6-UX-001", "J6-UX-002"])
    assert not set(pl["required_cases"]) & set(g.apply_posting_cases())
    by_id = {c["id"]: c for c in CASES["cases"]}
    assert all(by_id[i]["needs"] == "ci" and by_id[i]["phase"] == "pre_deploy" for i in RELEASE_2_CI)


def test_a_release_2_feature_stripped_of_its_cases_refuses():
    for name in RELEASE_2_FEATURES:
        imap = json.loads(json.dumps(IMAP))
        imap["features"][name]["cases"] = []
        pl = g.plan(imap["features"][name]["globs"][:1], imap, CASES)
        assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"]), name


# ---------------------------------------------------------------- Release 3: staff sign-out (H31)
RELEASE_3_FILES = [W2 + "auth.js", W2 + "staff_signout.js"]
# Release 4 (H40): the accent-aware filter; util.js is shared by the whole Worker.
# Release 5 (F5): the job description file.
F5_CASES = ["J1-PERM-003", "J1-PERM-004", "J1-POST-006", "J2-JOBS-007", "J2-JOBS-008"]
H40_CASES = ["J1-COMPANY-010", "J1-PERM-003", "J1-PERM-004", "J1-SIGNIN-013", "J3-SEARCH-001", "J3-SEARCH-003"]
# Release 2027-01-02 (A11): click counts and report, job reference, and the two tables the operator allowed.
CLICK_CASES = ["J1-COMPANY-011", "J1-PERM-003", "J1-PERM-004", "J3-SEARCH-001", "J3-SEARCH-003"]
TABLE_CASES = ["J1-COMPANY-011", "J1-POST-008", "J3-SEARCH-001", "J3-SEARCH-003"]
D1 = "deliverables/greenjobs_migration_2026-11-06/build/d1/"
RELEASE_3_CI = {
    W2 + "accounts/formguard.js": ["J1-SIGNIN-015"],
    W2 + "page_fallback.js": ["J3-SEARCH-001", "J3-SEARCH-009"],
    W2 + "listmail/alerts.js": ["J3-ALERTS-004", "J3-ALERTS-005"],
    W2 + "listmail/expiry.js": ["J3-ALERTS-006"],
    W2 + "accounts/entitlements.js": H40_CASES,
    W2 + "util.js": H40_CASES,
    W2 + "job_file.js": F5_CASES,
    W2 + "routes/jobfile.js": F5_CASES,
    W2 + "clicks.js": CLICK_CASES,
    W2 + "routes/report.js": CLICK_CASES,
    W2 + "job_ref.js": ["J1-PERM-003", "J1-PERM-004", "J1-POST-006", "J1-POST-008", "J2-JOBS-007"],
    D1 + "schema.sql": TABLE_CASES,
    D1 + "migrations/0022_job_auto_closures.sql": TABLE_CASES,
    D1 + "migrations/0023_daily_counts.sql": TABLE_CASES,
    D1 + "migrations_down/0022_job_auto_closures.down.sql": TABLE_CASES,
    D1 + "migrations_down/0023_daily_counts.down.sql": TABLE_CASES,
}


def test_any_other_migration_still_refuses_the_scoped_lane():
    for name in ("migrations/0024_x.sql", "migrations/0021_x.sql", "migrations_down/0024_x.down.sql", "migrations/0023_daily_counts_2.sql"):
        pl = plan([D1 + name])
        assert not pl["ok"] and pl["unmapped_files"] == [D1 + name], name


def test_form_guard_page_fallback_and_alert_matcher_need_their_own_tests():
    for path, cases in RELEASE_3_CI.items():
        pl = plan([path])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], path
        assert pl["required_cases"] == cases, path


def test_each_release_3_file_needs_the_unit_tests_and_a_real_staff_sign_out():
    owes = {W2 + "auth.js": RELEASE_2_FILES[W2 + "auth.js"], W2 + "staff_signout.js": STAFF_SIGNOUT_CASES}
    assert sorted(owes) == RELEASE_3_FILES
    for path in RELEASE_3_FILES:
        pl = plan([path])
        assert pl["ok"] and pl["refusals"] == [] and pl["unmapped_files"] == [], path
        assert pl["required_cases"] == owes[path], path
    assert sorted(IMAP["features"]["release_3_staff_signout"]["globs"]) == RELEASE_3_FILES
    imap = json.loads(json.dumps(IMAP))
    imap["features"]["release_3_staff_signout"]["cases"] = []
    # auth.js alone still owes the time-limit cases; the sign-out module must refuse
    pl = g.plan([W2 + "staff_signout.js"], imap, CASES)
    assert not pl["ok"] and any(r.startswith("[empty]") for r in pl["refusals"])


def test_the_matrix_runner_copy_alone_is_not_a_release():
    for name in ("matrix_run.py", "matrix_signin.py"):
        pl = plan([P + name])
        assert not pl["ok"] and pl["unmapped_files"] == [] and any(r.startswith("[empty]") for r in pl["refusals"]), name
