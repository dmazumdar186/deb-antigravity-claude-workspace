"""ops/design_snapshot.py: the Fri 27 Nov sign-off screenshots of the real test boards, in a folder named with the
date, with each board's deployed version recorded, never in the repo. Offline: capture and fetch are injected.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

import common as C
import design_snapshot as DS


def fake_capture(out: Path) -> int:
    (out / "greenjobs-stg-ie.pages.dev-1440.png").write_bytes(b"\x89PNG fake 1")
    (out / "greenjobs-stg-uk.pages.dev-1440.png").write_bytes(b"\x89PNG fake 2")
    return 0


def fake_fetch(url: str) -> dict:
    return {
        "url": url,
        "fetched_at": "2026-11-27T10:00:00+00:00",
        "status": 200,
        "version": None,
        "etag": f'"etag-{len(url)}"',
        "last_modified": "Thu, 26 Nov 2026 18:00:00 GMT",
        "cf_ray": "x",
        "html_sha256": "0" * 64,
    }


def test_default_captures_the_test_boards_keith_was_given_and_records_their_version(
    tmp_path,
):
    keith = (
        DS.REPO
        / "deliverables/greenjobs_migration_2026-11-06/keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt"
    )
    for url in DS.TEST_BOARDS:
        assert url in keith.read_text(encoding="utf-8")
    r = DS.snapshot(
        date(2026, 11, 27),
        tmp_path / "archive",
        tmp_path / "state",
        fake_capture,
        fetch=fake_fetch,
    )
    out = tmp_path / "archive" / "greenjobs_design_signoff_2026-11-27"
    assert (
        Path(r["path"]) == out.resolve()
        and r["ok"]
        and r["pngs"] == 2
        and r["source"] == "test boards"
    )
    man = json.loads((out / "manifest.json").read_text())
    assert man["date"] == "2026-11-27" and len(man["files"]) == 2
    assert [b["url"] for b in man["deployed"]] == DS.TEST_BOARDS
    assert all(
        b["etag"] and b["last_modified"] and b["fetched_at"] for b in man["deployed"]
    )
    (line,) = C.read_jsonl(tmp_path / "state" / "design_snapshots.jsonl")
    assert (
        line["folder"] == "greenjobs_design_signoff_2026-11-27"
        and line["pngs"] == 2
        and line["ok"]
    )


def test_unreachable_board_or_failed_capture_is_not_ok(tmp_path):
    down = lambda url: {
        "url": url,
        "fetched_at": "t",
        "status": None,
        "error": "URLError",
    }  # noqa: E731
    assert (
        DS.snapshot(
            date(2026, 11, 27), tmp_path / "a", tmp_path / "s", fake_capture, fetch=down
        )["ok"]
        is False
    )
    r = DS.snapshot(
        date(2026, 11, 28),
        tmp_path / "a",
        tmp_path / "s",
        lambda o: 1,
        fetch=fake_fetch,
    )
    assert r["ok"] is False and r["pngs"] == 0


def test_local_build_only_as_an_explicit_fallback(tmp_path):
    called = []
    r = DS.snapshot(
        date(2026, 11, 27),
        tmp_path / "a",
        tmp_path / "s",
        fake_capture,
        local=True,
        fetch=lambda u: called.append(u) or {},
    )
    man = json.loads((Path(r["path"]) / "manifest.json").read_text())
    assert (
        man["source"].startswith("local build")
        and man["build_git_sha"]
        and man["deployed"] == []
        and not called
    )


def test_refuses_an_out_root_inside_the_repo(tmp_path):
    with pytest.raises(ValueError, match="outside the git checkout"):
        DS.snapshot(
            date(2026, 11, 27),
            DS.REPO / ".tmp",
            tmp_path / "s",
            fake_capture,
            fetch=fake_fetch,
        )
    assert (
        DS.main(
            ["--out-root", str(DS.REPO / ".tmp"), "--state-dir", str(tmp_path / "s")]
        )
        == 2
    )
