"""ask_lint: asks for steps the client already did are flagged; the operator's 15:40 reply passes as of its send time."""

from __future__ import annotations

import ask_lint as A
import common as C


def test_self_test_passes():
    assert A.self_test() == 0


def test_bad_case_quotes_the_sentence():
    hits = A.lint(A.BAD_DRAFT, A.load_steps())
    assert any("add a card for R2" in h["sentence"] for h in hits)
    assert any("Step 1 for Hosting Ireland and 123 Reg" in h["sentence"] for h in hits)


def test_todo_and_unknown_steps_never_flag():
    steps = A.load_steps()
    assert not A.lint("Please chase Hosting Ireland for the zone file on ticket 081720.", steps)
    assert not A.lint("Please do Step 2 at 123 Reg for the remaining domains.", steps)


def test_as_of_before_a_step_was_done():
    steps = A.load_steps()
    s = "Please do Step 2 for Hosting Ireland."
    assert A.lint(s, steps) and not A.lint(s, steps, C.parse_iso("2026-11-26T15:00:00Z"))


def test_main_exit_codes(tmp_path):
    d = tmp_path / "d.txt"
    d.write_text("Hi,\n\nCould you add a card for R2?\n")
    assert A.main([str(d)]) == 1
    d.write_text("Hi,\n\nThanks for the screenshots.\n")
    assert A.main([str(d)]) == 0
    assert A.main([str(tmp_path / "missing.txt")]) == 2
