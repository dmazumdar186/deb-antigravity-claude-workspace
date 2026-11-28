"""pytest: P16 importer fixes of 2026-11-28 (word matcher speed, LastChange as action text).

description: (1) build_site._word_hits compiled a new regex per keyword per call; with ~220 taxonomy keywords plus
  the geo and remote words it overflowed Python's regex cache and a real jobs import took >30 min per site. The
  matcher now compiles each keyword once. Tests: results identical to the old per-call regex on synthetic text
  (hostile characters included), and a rough timing guard on 3,000 synthetic jobs through assign_sectors.
  (2) The Strategies jobs column "LastChange" holds action text ("Job edited", ...), not a date, so the date-typed
  mapping dropped it on almost every job. It is now read as text: a value that parses as a date stays the event
  time (old behaviour), any other value becomes the job_history action (<= 40 chars), with no time.
inputs: none (synthetic, tmp_path)
outputs: pass / fail
"""

from __future__ import annotations

import random
import re
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(PKG))

import build_site as bs  # noqa: E402
import test_jobs_applications_history as tj  # noqa: E402


def _old_word_hits(text: str, words: list[str], phrase_weight: int = 1) -> int:
    """The pre-fix matcher, kept verbatim as the oracle."""
    hits = 0
    for w in words:
        if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text):
            hits += phrase_weight if " " in w else 1
    return hits


def _vocab() -> list[str]:
    words = sorted({w for t in bs.TAXONOMY for w in t[3]})
    return (
        words
        + bs.REMOTE_WORDS
        + [
            "the",
            "and",
            "manager",
            "cork",
            "london",
            "c++",
            "(senior)",
            "a.b",
            "*",
            "\\",
        ]
    )


def _jobs(n: int, seed: int = 7) -> list[dict]:
    rnd = random.Random(seed)
    v = _vocab()
    return [
        {
            "title": " ".join(rnd.choices(v, k=4)),
            "employer": "Acme " + rnd.choice(v),
            "summary": " ".join(rnd.choices(v, k=20)),
            "description_html": "<p>" + " ".join(rnd.choices(v, k=300)) + "</p>",
            "sectors": [rnd.choice(v)],
        }
        for _ in range(n)
    ]


def test_word_hits_unchanged():
    rnd = random.Random(3)
    v = _vocab()
    lists = [t[3] for t in bs.TAXONOMY] + [
        bs.REMOTE_WORDS,
        ["c++", "a.b", "(senior)", "*", "\\", "x"],
        [],
    ]
    for _ in range(3000):
        text = " ".join(rnd.choices(v, k=rnd.randint(0, 40))).lower()
        text = rnd.choice(["", "-", "1", "_"]) + text + rnd.choice(["", ".", "9", "x"])
        words = rnd.choice(lists)
        for pw in (1, 2):
            assert bs._word_hits(text, words, pw) == _old_word_hits(text, words, pw), (
                text,
                words,
            )


def test_assign_sectors_fast_on_thousands_of_rows():
    jobs = _jobs(3000)
    t = time.perf_counter()
    for j in jobs:
        bs.assign_sectors(j)
    took = time.perf_counter() - t
    # Old matcher: ~21 s on this set (2026-11-28). Generous guard so a slow CI box does not flake.
    assert took < 8.0, f"assign_sectors on 3,000 rows took {took:.1f}s"


def _history(capsys, tmp_path: Path, last_change: str):
    jobs_csv = tj.write_csv(
        tmp_path / "jobs.csv", tj.JOBS_H, [tj.job("9001", LastChange=last_change)]
    )
    apps_csv = tj.write_csv(
        tmp_path / "apps.csv",
        tj.APPS_H,
        [tj.app("9001", "one@example.com", "10/10/2026")],
    )
    db = tj.import_reports(capsys, tmp_path, jobs_csv, apps_csv)
    hist = tj.q(
        db, "SELECT action, actor, at FROM job_history WHERE job_id='ie:strat:9001'"
    )
    meta = tj.q(
        db,
        "SELECT last_change_at, edited_by FROM job_strategies_meta WHERE job_id='ie:strat:9001'",
    )
    return hist, meta


def test_last_change_action_text_kept(capsys, tmp_path):
    hist, meta = _history(capsys, tmp_path, "Job edited by recruiter")
    assert hist == [("Job edited by recruiter", "poster@employer.example", None)]
    assert meta == [(None, "poster@employer.example")]


def test_last_change_long_text_truncated_to_action_limit(capsys, tmp_path):
    hist, _ = _history(capsys, tmp_path, "Renewed " + "x" * 80)
    assert (
        len(hist) == 1 and len(hist[0][0]) <= 40 and hist[0][0].startswith("Renewed x")
    )


def test_last_change_date_still_the_event_time(capsys, tmp_path):
    hist, meta = _history(capsys, tmp_path, "02/10/2026")
    assert hist == [("edited", "poster@employer.example", "2026-10-02T00:00:00Z")]
    assert meta == [("2026-10-02T00:00:00Z", "poster@employer.example")]
