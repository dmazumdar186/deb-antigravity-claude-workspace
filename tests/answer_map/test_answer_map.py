"""Offline tests for execution/infrastructure/answer_map.py (no network, no spend; Jev is injected)."""

import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from execution.infrastructure import answer_map as am  # noqa: E402

OURS_1 = """Subject: GreenJobs: 4 items before the 3 December switch

Hi Keith,

1. Full copy of our data from Strategies.
   Could you send the request on Mon 23 Nov? It asks Strategies to reply by Tue 24 Nov.

2. Multi-posting. Does any recruiter post jobs through idibu or another multi-posting service?

Which inbox should applications go to when a job has no address of its own?

Thanks,
Debanjan
"""

INLINE_REPLY = """Hi Debanjan,

> Which inbox should applications go to when a job has no address of its own?
rashieda.ely@greenjobs.ie, main person diana@greenjobs.ie

Multi-posting. Does any recruiter post jobs through idibu or another multi-posting service? - No

Regards,
Diana
"""


def msg(mid, author, date, body, subject=""):
    return {"id": mid, "author": author, "date": date, "subject": subject, "body": body}


def thread(*replies):
    return {
        "project": "demo",
        "messages": [msg("out1", "us", "2026-11-22", OURS_1), *replies],
    }


def fake_res(pick, conf, cost=0.0001, error=None):
    return SimpleNamespace(
        error=error,
        cost_usd=cost,
        choice=lambda name, default="": pick,
        confidence=lambda name, default=0.0: conf,
    )


# ------------------------------------------------------------------ questions
def test_question_extraction_numbered_and_question_marks():
    qs = am.extract_questions(msg("out1", "us", "2026-11-22", OURS_1))
    assert [q["qid"] for q in qs] == [
        "2026-11-22-out1-1",
        "2026-11-22-out1-2",
        "2026-11-22-out1-3",
    ]
    assert (
        qs[0]["text"].startswith("1. Full copy") and "Mon 23 Nov?" in qs[0]["text"]
    )  # continuation kept
    assert (
        qs[2]["text"]
        == "Which inbox should applications go to when a job has no address of its own?"
    )
    assert all(q["to"] == "Keith" for q in qs)


# ------------------------------------------------------------------ mapping
def test_quoted_inline_mapping_by_position():
    amap = am.build(thread(msg("r1", "diana", "2026-11-23", INLINE_REPLY)))
    inline = [s for s in amap["segments"] if s["method"] == "inline"]
    assert len(inline) == 2
    by_q = {s["qid"]: s for s in inline}
    assert (
        by_q["2026-11-22-out1-3"]["text"]
        == "rashieda.ely@greenjobs.ie, main person diana@greenjobs.ie"
    )
    assert by_q["2026-11-22-out1-2"]["text"] == "No"
    assert all(s["confidence"] == 1.0 and s["status"] == "mapped" for s in inline)
    assert amap["counts"]["answered_questions"] == 2
    assert not any(
        "Regards" in s["text"] or s["text"] == "Diana" for s in amap["segments"]
    )


def test_lexical_is_always_needs_confirm_and_terse_reply_goes_to_latest_ask():
    reply = msg(
        "r2",
        "keith",
        "2026-11-23",
        "Hi Deb,\n\nYes but my guess is it'll be Wed as I haven't heard back yet.\n\nBest,\nKeith\n",
    )
    long_reply = msg(
        "r3",
        "keith",
        "2026-11-24",
        "The idibu multi-posting service is not used by any recruiter we know of, as far as I can tell from the account list we hold today.",
    )
    amap = am.build(thread(reply, long_reply))
    segs = {s["sid"]: s for s in amap["segments"]}
    assert (
        segs["r2-s1"]["method"] == "lexical"
        and segs["r2-s1"]["status"] == "needs_confirm"
    )
    assert segs["r2-s1"]["proposed"] == "2026-11-22-out1-1"
    assert (
        segs["r3-s1"]["proposed"] == "2026-11-22-out1-2"
        and segs["r3-s1"]["status"] == "needs_confirm"
    )
    assert amap["counts"]["answered_questions"] == 0
    md = am.render_md(amap)
    assert "Needs operator confirmation" in md and "UNANSWERED" in md
    assert (
        "> Yes but my guess is it'll be Wed as I haven't heard back yet." in md
    )  # verbatim


def test_same_day_question_is_not_a_lexical_candidate():
    late = msg(
        "r4",
        "keith",
        "2026-11-22",
        "No recruiter uses idibu or any multi-posting service.",
    )
    amap = am.build(thread(late))
    assert amap["segments"][0]["proposed"] == "none"


def test_live_path_with_fake_jev_and_low_confidence(tmp_path):
    r = msg(
        "r5", "keith", "2026-11-23", "Sent it this morning.\n\nNobody uses idibu here."
    )
    seen = {}

    def fake_decide_many(states, questions):
        seen["states"], seen["questions"] = states, questions
        return [
            fake_res("2026-11-22-out1-1", 0.92),
            fake_res("2026-11-22-out1-2", 0.55),
        ]

    ledger = tmp_path / "ledger.jsonl"
    amap = am.build(
        thread(r), live=True, max_usd=0.05, decide_many=fake_decide_many, ledger=ledger
    )
    s1, s2 = amap["segments"]
    assert (s1["method"], s1["status"], s1["qid"]) == (
        "jev",
        "mapped",
        "2026-11-22-out1-1",
    )
    assert (s2["method"], s2["status"]) == ("jev", "needs_confirm")
    opts = seen["questions"]["maps_to"]["criteria"]
    assert {"new_point", "none", "2026-11-22-out1-1"} <= set(opts)
    assert all(len(v) <= am.OPT_DESC_CHARS for v in opts.values())
    row = json.loads(ledger.read_text().strip())
    assert row["caller"] == "answer_map" and row["calls"] == 2
    assert amap["jev"]["ran"] is True


def test_live_jev_error_and_new_point():
    r = msg(
        "r6",
        "keith",
        "2026-11-23",
        "We are also rebranding in January.\n\nSomething else entirely here.",
    )
    res = [fake_res("new_point", 0.9), fake_res("", 0.0, error="HTTP 500")]
    amap = am.build(thread(r), live=True, decide_many=lambda s, q: res, ledger=None)
    s1, s2 = amap["segments"]
    assert (
        s1["qid"] is None and s1["status"] == "mapped" and s1["proposed"] == "new_point"
    )
    assert s2["status"] == "needs_confirm" and "jev error" in s2["note"]
    assert (
        "We are also rebranding in January."
        in am.render_md(amap).split("answer no question")[1]
    )


def test_budget_refusal_sends_nothing():
    r = msg("r7", "keith", "2026-11-23", "Some reply text that maps to nothing at all.")
    called = []
    with pytest.raises(am.BudgetError):
        am.build(
            thread(r),
            live=True,
            max_usd=0.0,
            decide_many=lambda s, q: called.append(1) or [],
            ledger=None,
        )
    assert not called


def test_operator_confirmation_applies():
    r = msg("r8", "keith", "2026-11-23", "Yes, done.")
    sha = am.text_sha("Yes, done.")
    amap = am.build(thread(r), confirmations={"r8-s1": {"choice": "2026-11-22-out1-1", "text_sha": sha}})
    s = amap["segments"][0]
    assert (s["status"], s["method"], s["qid"]) == (
        "confirmed",
        "operator",
        "2026-11-22-out1-1",
    )
    with pytest.raises(am.AnswerMapError):
        am.build(thread(r), confirmations={"r8-s1": {"choice": "bogus", "text_sha": sha}})
    with pytest.raises(am.AnswerMapError):  # legacy unbound form refused
        am.build(thread(r), confirmations={"r8-s1": "2026-11-22-out1-1"})
    with pytest.raises(am.AnswerMapError):  # unknown segment id is loud, not ignored
        am.build(thread(r), confirmations={"ghost-s9": {"choice": "none", "text_sha": sha}})
    changed = msg("r8", "keith", "2026-11-23", "Actually, no.")
    with pytest.raises(am.AnswerMapError):  # source text changed since confirmation
        am.build(thread(changed), confirmations={"r8-s1": {"choice": "2026-11-22-out1-1", "text_sha": sha}})


@pytest.mark.parametrize("body", ["Yes.", "Hi Debanjan,\n\nDone.\n\nThanks,\nKeith", "Agreed Keith"])
def test_terse_answers_are_never_dropped(body):
    amap = am.build(thread(msg("r9", "keith", "2026-11-23", body)))
    assert len(amap["segments"]) == 1


# ------------------------------------------------------------------ check
@pytest.fixture
def answered_map():
    return am.build(thread(msg("r1", "diana", "2026-11-23", INLINE_REPLY)))


def test_check_reask_fails_with_earlier_answer(answered_map):
    draft = "Hi Diana,\n\nWhich inbox should applications go to when a job has no address?\n"
    res = am.check(answered_map, {"d.txt": draft})
    assert not res["ok"]
    f = res["fails"][0]
    assert f["kind"] == "re-ask" and f["answers"][0]["author"] == "diana"
    assert "rashieda.ely@greenjobs.ie" in f["answers"][0]["quote"]


def test_check_says_missing_fails(answered_map):
    draft = "I have not heard which inbox should get applications when a job has no address.\n"
    res = am.check(answered_map, {"d.txt": draft})
    assert [f["kind"] for f in res["fails"]] == ["says-missing"]


def test_check_must_check_brief_never_fails(answered_map, tmp_path):
    draft = "From 3 Dec, applications for a job with no address go to the inbox Diana named.\n"
    res = am.check(answered_map, {"d.txt": draft})
    assert res["ok"] and res["must_check"]
    brief = am.render_brief(res)
    assert "rashieda.ely@greenjobs.ie, main person diana@greenjobs.ie" in brief


def test_check_unrelated_draft_clean(answered_map):
    res = am.check(
        answered_map, {"d.txt": "The test site is ready for your sign-off on Friday.\n"}
    )
    assert res["ok"] and not res["must_check"]


# ------------------------------------------------------------------ CLI + files
def test_exit_codes(tmp_path, answered_map, capsys):
    mp = tmp_path / "answer_map.json"
    mp.write_text(json.dumps(answered_map))
    clean, bad = tmp_path / "clean.txt", tmp_path / "bad.txt"
    clean.write_text("The test site is ready.\n")
    bad.write_text("Which inbox should applications go to when a job has no address?\n")
    assert am.main(["check", "--map", str(mp), "--draft", str(clean)]) == 0
    assert (
        am.main(
            [
                "check",
                "--map",
                str(mp),
                "--draft",
                str(bad),
                "--brief",
                str(tmp_path / "b.md"),
            ]
        )
        == 1
    )
    assert (tmp_path / "b.md").exists()
    out = capsys.readouterr().out
    assert "already answered by diana" in out
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert am.main(["check", "--map", str(broken), "--draft", str(clean)]) == 3
    assert (
        am.main(["check", "--map", str(mp), "--draft", str(tmp_path / "missing.txt")])
        == 3
    )
    assert am.main(["build", "--thread", str(tmp_path / "nope.json")]) == 3


def test_path_boundary_refuses_outside(tmp_path):
    assert am.resolve_out(tmp_path / "x.json")  # system temp is allowed
    with pytest.raises(am.AnswerMapError):
        am.resolve_out("/etc/answer_map_test.json")


def test_from_files_on_tmp_copy_then_build(tmp_path):
    src = ROOT / "deliverables/greenjobs_migration_2026-11-06"
    ob = tmp_path / "proj_2026-11-06" / "outbound_2026-11-24b"
    rp = tmp_path / "proj_2026-11-06" / "replies_2026-11-20"
    ob.mkdir(parents=True)
    rp.mkdir(parents=True)
    ours = src / "outbound_2026-11-24b" / "EMAIL_KEITH_STRATEGIES.txt"
    theirs = src / "replies_2026-11-20" / "SOURCE_keith_2026-11-23.txt"
    if not ours.exists() or not theirs.exists():
        (ob / "EMAIL_KEITH_STRATEGIES.txt").write_text(OURS_1)
        (rp / "SOURCE_keith_2026-11-23.txt").write_text(
            "Hi Deb,\n\nYes.\n\nBest,\nKeith\n"
        )
    else:
        shutil.copy(ours, ob)
        shutil.copy(theirs, rp)
    out = tmp_path / "thread.json"
    rc = am.main(
        [
            "from-files",
            "--project",
            "p",
            "--ours",
            str(ob / "EMAIL_KEITH_STRATEGIES.txt"),
            "--theirs",
            str(rp / "SOURCE_keith_2026-11-23.txt"),
            "--out",
            str(out),
        ]
    )
    assert rc == 0
    t = json.loads(out.read_text())
    us = next(m for m in t["messages"] if m["author"] == "us")
    them = next(m for m in t["messages"] if m["author"] != "us")
    assert (us["author"], us["date"]) == (
        "us",
        "2026-11-24",
    )  # nearest folder date, not the project's
    assert us["subject"] and not us["body"].startswith("Subject:")
    assert (them["author"], them["date"]) == ("keith", "2026-11-23")
    assert (
        am.main(["build", "--thread", str(out), "--out-dir", str(tmp_path / "map")])
        == 0
    )
    amap = json.loads((tmp_path / "map" / "answer_map.json").read_text())
    texts = [s["text"] for s in amap["segments"]]
    assert not any(
        "Pasted by the operator" in x or x.startswith("Mapping (") for x in texts
    )
    assert (tmp_path / "map" / "ANSWER_MAP.md").exists()


def test_from_files_rejects_bad_source_name(tmp_path):
    f = tmp_path / "reply_2026-11-20.txt"
    f.write_text("x")
    assert (
        am.main(
            [
                "from-files",
                "--project",
                "p",
                "--theirs",
                str(f),
                "--out",
                str(tmp_path / "t.json"),
            ]
        )
        == 3
    )


def test_short_still_waiting_sentence_fails(answered_map):
    q = next(q for q in answered_map["questions"] if q.get("answered"))
    words = [w for w in am.tokens(q["text"])][:2]
    draft = f"Still waiting on Keith about {' '.join(words)}."
    res = am.check(answered_map, {"d.txt": draft})
    assert any(f["kind"] == "says-missing" for f in res["fails"])
