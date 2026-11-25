"""Offline tests for execution/infrastructure/fact_register.py (no network, no spend)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from execution.infrastructure import fact_register as fr  # noqa: E402

FACTS = {
    "project": "demo",
    "facts": [
        {
            "id": "F1_signin_password",
            "statement": "Members sign in with their password.",
            "topics": [r"sign(s|ing)? in"],
            "contradicts": [],
            "source": "a:1",
            "since": "2026-11-01",
            "until": "2026-11-24",
        },
        {
            "id": "F2_signin_link",
            "statement": "Sign-in is by an emailed link; no passwords move.",
            "topics": [r"sign(s|ing)? in", r"password"],
            "contradicts": [r"(sign in|log in) with (your|a|their) password"],
            "source": "b:2",
            "since": "2026-11-24",
            "until": None,
        },
        {
            "id": "F3_alerts",
            "statement": "Job alerts are held at the switch.",
            "topics": [r"job alert"],
            "contradicts": [r"alerts? (are|is) (on|live)"],
            "source": "c:3",
            "since": "2026-11-20",
        },
    ],
}


def write_reg(tmp: Path, facts: dict = FACTS) -> Path:
    d = tmp / "evals" / "demo"
    d.mkdir(parents=True, exist_ok=True)
    (d / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    return tmp / "evals"


def test_contradiction_fails_and_names_fact(tmp_path):
    facts = fr.load_register("demo", write_reg(tmp_path))
    res = fr.check_text(
        "Hi.\nPlease sign in with your password. Job alerts are on from day one.",
        facts,
        "2026-11-25",
    )
    assert {c["fact"] for c in res["contradictions"]} == {"F2_signin_link", "F3_alerts"}
    assert all(c["line"] == 2 for c in res["contradictions"])


def test_date_window_superseded_fact_not_active(tmp_path):
    facts = fr.load_register("demo", write_reg(tmp_path))
    early = fr.check_text("Please sign in with your password.", facts, "2026-11-10")
    assert (
        early["contradictions"] == []
    )  # the link fact did not exist yet: a late fact is not a miss
    assert [m["fact"] for m in early["must_check"]] == ["F1_signin_password"]
    late = fr.check_text("Please sign in with your password.", facts, "2026-11-24")
    assert [c["fact"] for c in late["contradictions"]] == [
        "F2_signin_link"
    ]  # until is exclusive


def test_topic_hit_is_must_check_not_failure(tmp_path):
    facts = fr.load_register("demo", write_reg(tmp_path))
    res = fr.check_text("Job alerts restart in small batches.", facts, "2026-11-25")
    assert res["contradictions"] == [] and [m["fact"] for m in res["must_check"]] == [
        "F3_alerts"
    ]


def test_clean_text_no_findings(tmp_path):
    facts = fr.load_register("demo", write_reg(tmp_path))
    res = fr.check_text(
        "Subject: x\n\nHi Keith,\n\n1. The DPA is attached.\n\nThanks,",
        facts,
        "2026-11-25",
    )
    assert res["contradictions"] == res["format"] == res["must_check"] == []


def test_email_format_signature_and_bullets():
    text = "Subject: hi\n\nHi Diana,\n\n- open Cloudflare\n\nThanks,\nDebanjan\nFounder, ProdCraft\n"
    rules = {f["rule"] for f in fr.format_findings(text)}
    assert rules == {"dash_bullet", "signature_block"}
    assert (
        fr.format_findings("Not an email\n- a bullet\nThanks,\nName") == []
    )  # only emails are format-checked


@pytest.mark.parametrize(
    "bad",
    [
        {"facts": []},
        {
            "facts": [
                {
                    "id": "x",
                    "statement": "s",
                    "source": "s",
                    "since": "2026-01-01",
                    "topics": ["("],
                }
            ]
        },
        {
            "facts": [
                {"id": "x", "statement": "s", "source": "s", "since": "2026-01-01"}
            ]
        },
        {
            "facts": [
                {
                    "id": "x",
                    "statement": "s",
                    "source": "s",
                    "since": "2026-01-01",
                    "topics": ["a"],
                },
                {
                    "id": "x",
                    "statement": "s",
                    "source": "s",
                    "since": "2026-01-01",
                    "topics": ["a"],
                },
            ]
        },
    ],
)
def test_bad_register_exit_3(tmp_path, bad):
    root = write_reg(tmp_path, bad)
    d = tmp_path / "d.txt"
    d.write_text("x", encoding="utf-8")
    assert (
        fr.main(["check", "--project", "demo", "--draft", str(d), "--root", str(root)])
        == 3
    )


def test_cli_exit_codes_and_brief(tmp_path):
    root = write_reg(tmp_path)
    good, bad = tmp_path / "g.txt", tmp_path / "b.txt"
    good.write_text("Job alerts restart in small batches.", encoding="utf-8")
    bad.write_text("Job alerts are live now.", encoding="utf-8")
    brief = tmp_path / "brief.md"
    assert (
        fr.main(
            [
                "check",
                "--project",
                "demo",
                "--draft",
                str(good),
                "--root",
                str(root),
                "--as-of",
                "2026-11-25",
                "--brief",
                str(brief),
            ]
        )
        == 0
    )
    assert "F3_alerts" in brief.read_text(encoding="utf-8")
    assert (
        fr.main(
            [
                "check",
                "--project",
                "demo",
                "--draft",
                str(bad),
                "--root",
                str(root),
                "--as-of",
                "2026-11-25",
            ]
        )
        == 1
    )
    assert (
        fr.main(
            [
                "check",
                "--project",
                "demo",
                "--draft",
                str(tmp_path / "none.txt"),
                "--root",
                str(root),
            ]
        )
        == 3
    )
    assert (
        fr.main(
            ["check", "--project", "../x", "--draft", str(good), "--root", str(root)]
        )
        == 3
    )


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout.strip()


def test_replay_caught_flagged_missed(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    f = repo / "mail.txt"
    shas = {}
    for name, before, after in [
        ("caught", "Job alerts are on.\nHello.", "Job alerts are held.\nHello."),
        (
            "flagged",
            "Job alerts start Monday.\nHello.",
            "Job alerts start Tuesday.\nHello.",
        ),
        (
            "missed",
            "Job alerts start Tuesday.\nHello.",
            "Job alerts start Tuesday.\nHello there.",
        ),
    ]:
        f.write_text(before, encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", f"{name} before", "--allow-empty")
        f.write_text(after, encoding="utf-8")
        _git(repo, "commit", "-qam", f"{name} fix")
        shas[name] = _git(repo, "rev-parse", "--short=10", "HEAD")
    facts = fr.load_register("demo", write_reg(tmp_path))
    for name, sha in shas.items():
        row = {
            "id": name,
            "deliverable": "mail.txt",
            "evidence": f"{sha} fix",
            "category": "wrong_fact",
        }
        assert fr.replay_row(row, facts, repo)["result"] == name
    assert (
        fr.replay_row(
            {"id": "n", "deliverable": "mail.txt", "evidence": "operator said so"},
            facts,
            repo,
        )["result"]
        == "no_diff"
    )


def test_retraction_sentence_is_must_check_not_fail(tmp_path):
    facts = fr.load_register("demo", write_reg(tmp_path))
    res = fr.check_text("My email of Mon said job alerts are on; that no longer applies.", facts, "2026-11-25")
    assert res["contradictions"] == [] and "F3_alerts" in [m["fact"] for m in res["must_check"]]


def test_replay_label_scopes_catch_to_its_fact(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    f = repo / "mail.txt"
    f.write_text("Job alerts are on.\nPlease sign in with your password.", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "before")
    f.write_text("Job alerts are held.\nUse the emailed link.", encoding="utf-8")
    _git(repo, "commit", "-qam", "fix both")
    sha = _git(repo, "rev-parse", "--short=10", "HEAD")
    facts = fr.load_register("demo", write_reg(tmp_path))
    row = {"id": "a", "deliverable": "mail.txt", "evidence": sha, "category": "wrong_fact"}
    assert fr.replay_row(row, facts, repo, label=["F3_alerts"])["result"] == "caught"
    assert fr.replay_row(row, facts, repo, label=["F9_unrelated"])["result"] == "missed"  # a hit on another fact is not a catch
    assert fr.replay_row(row, facts, repo, label=[])["result"] == "out_of_scope"


def test_never_fixed_format_escape_judged_on_current_file(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "m.txt").write_text("Subject: x\n\nHi,\n\nThanks,\nName\n", encoding="utf-8")
    facts = fr.load_register("demo", write_reg(tmp_path))
    row = {"id": "f", "deliverable": "m.txt", "evidence": "operator", "date": "2026-11-25"}
    assert fr.replay_row(row, facts, repo, label=["FORMAT"])["result"] == "caught"
    assert fr.replay_row(row, facts, repo, label=["F3_alerts"])["result"] == "no_diff"


GJ = fr.load_register("greenjobs")


@pytest.mark.parametrize("text", [
    "Nobody needs to re-register; every account keeps working access.",
    "You will not need your email and password; the link does it.",
    "Please reply within 2 business days if anything is unclear.",
    "We are not using Cavuno; the site is our own build.",
    "Sign-in works on the test site and no real email goes out.",
    "EUR 600 a month plus VAT.",
])
def test_greenjobs_correct_sentences_do_not_fail(text):
    assert fr.check_text(text, GJ, "2026-11-25")["contradictions"] == []  # audit round 1 false positives


@pytest.mark.parametrize("text", [
    "As I said last week, if the accounts open later the switch moves day for day.",
    "Correction: sign in with your email and password as before.",
    "I told you the switch moves day for day, and that still stands.",
])
def test_greenjobs_reported_but_not_withdrawn_still_fails(text):
    assert fr.check_text(text, GJ, "2026-11-25")["contradictions"]


def test_signoff_needs_a_short_line():
    assert fr.format_findings("Subject: x\n\nBest case, the accounts open Monday.\n\nMore body.") == []


@pytest.mark.parametrize("bad", [{"since": "2026-1-5"}, {"since": "2026-11-24", "until": "2026-11-20"}])
def test_bad_dates_exit_3(tmp_path, bad):
    fact = {"id": "x", "statement": "s", "source": "s", "topics": ["a"], **bad}
    root = write_reg(tmp_path, {"facts": [fact]})
    d = tmp_path / "d.txt"
    d.write_text("a", encoding="utf-8")
    assert fr.main(["check", "--project", "demo", "--draft", str(d), "--root", str(root)]) == 3
