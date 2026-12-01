"""ask_lint: asks for steps the client already did are flagged; the operator's 15:40 reply passes as of its send time.

The 26 Nov cases read the frozen register (A.FIXTURE_STEPS); only the live-register tests read A.STEPS."""

from __future__ import annotations

import ask_lint as A
import common as C


def frozen():
    return A.load_steps(A.FIXTURE_STEPS)


def test_self_test_passes():
    assert A.self_test() == 0


def test_bad_case_quotes_the_sentence():
    hits = A.lint(A.BAD_DRAFT, frozen())
    assert any("add a card for R2" in h["sentence"] for h in hits)
    assert any("Step 1 for Hosting Ireland and 123 Reg" in h["sentence"] for h in hits)


def test_todo_and_unknown_steps_never_flag():
    steps = frozen()
    assert not A.lint("Please chase Hosting Ireland for the zone file on ticket 081720.", steps)
    assert not A.lint("Please do Step 2 at 123 Reg for the remaining domains.", steps)


def test_as_of_before_a_step_was_done():
    steps = frozen()
    s = "Please do Step 2 for Hosting Ireland."
    assert A.lint(s, steps) and not A.lint(s, steps, C.parse_iso("2026-11-26T15:00:00Z"))


def test_main_exit_codes(tmp_path):
    d = tmp_path / "d.txt"
    fx = ["--steps", str(A.FIXTURE_STEPS)]
    d.write_text("Hi,\n\nCould you add a card for R2?\n")
    assert A.main([str(d), *fx]) == 1
    d.write_text("Hi,\n\nThanks for the screenshots.\n")
    assert A.main([str(d), *fx]) == 0
    assert A.main([str(tmp_path / "missing.txt"), *fx]) == 2


def test_live_register_loads_and_now_flags_123reg_step2():
    steps = A.load_steps()  # the live register must stay valid (statuses, triggers)
    for s in ("Please do Step 2 at 123 Reg for the remaining domains.",
              "Could you change the nameservers at 123 Reg?"):
        assert [h["step"] for h in A.lint(s, steps)] == ["step2_123reg"], s
    # done at 16:23: an ask sent before that was not a re-ask
    assert not A.lint("Please do Step 2 at 123 Reg.", steps, C.parse_iso("2026-11-26T16:00:00Z"))


def test_live_register_blocks_reasks_of_answered_questions():
    steps = A.load_steps()
    cases = {
        "Could you tell me which inbox applications should go to when a job gives no address?": "default_apply_inbox",
        "Could you tell me the end dates of the banners and sponsorships?": "banner_end_dates",
        "Can you confirm where the contact form messages go?": "form_routing",
        "Could you check whether anyone uses an email address on the sector domains?": "sector_mailboxes",
        "Could you send the company registration number?": "company_details",
        "Please pay the November invoice.": "nov_payment",
        "Could you ask Strategies for an admin login?": "strategies_admin_login",
        "Can you get the CV export date from Strategies?": "cv_export_date",
        "Please forward the CHM Recruit and Mattinson notices.": "rashieda_notices",
    }
    for text, sid in cases.items():
        assert sid in [h["step"] for h in A.lint(text, steps)], text
    assert not A.lint("Could you cover the staff console on Thu 3 Dec from 09:30?", steps)
    ids = {s["id"]: s for s in steps}
    # done 1 Dec 2026: no '1% for the Planet' text in source or on staging; old URL 301s home
    assert ids["one_percent_planet_removal"]["status"] == "done"
    assert ids["one_percent_planet_removal"]["owner"] == "operator"


def test_answered_status_counts_as_done():
    steps = [{"id": "q", "status": "answered", "date": "2026-11-26T10:45:00Z", "evidence": "e",
              "triggers": [["banner", "end date"]]}]
    assert A.lint("Could you send the banner end dates?", steps)
    assert not A.lint("Could you send the banner end dates?", steps, C.parse_iso("2026-11-26T10:00:00Z"))
