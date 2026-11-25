"""ops/design_snapshot.py: the Fri 27 Nov sign-off screenshots land in a folder named with the date, never in the repo."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

import common as C
import design_snapshot as DS


def fake_capture(site: Path, out: Path, port: int) -> int:
    (out / "home-1440.png").write_bytes(b"\x89PNG fake 1")
    (out / "home-390.png").write_bytes(b"\x89PNG fake 2")
    return 0


def test_output_folder_is_named_with_the_date_and_logged(tmp_path):
    r = DS.snapshot(
        date(2026, 11, 27),
        tmp_path / "archive",
        tmp_path / "site",
        0,
        tmp_path / "state",
        fake_capture,
    )
    out = tmp_path / "archive" / "greenjobs_design_signoff_2026-11-27"
    assert Path(r["path"]) == out.resolve() and r["ok"] and r["pngs"] == 2
    man = json.loads((out / "manifest.json").read_text())
    assert (
        man["date"] == "2026-11-27"
        and len(man["files"]) == 2
        and man["test_boards"] == DS.TEST_BOARDS
    )
    (line,) = C.read_jsonl(tmp_path / "state" / "design_snapshots.jsonl")
    assert (
        line["folder"] == "greenjobs_design_signoff_2026-11-27"
        and line["pngs"] == 2
        and line["ok"]
    )


def test_no_png_or_a_failed_capture_is_not_ok(tmp_path):
    r = DS.snapshot(
        date(2026, 11, 27),
        tmp_path / "a",
        tmp_path / "site",
        0,
        tmp_path / "s",
        lambda s, o, p: 1,
    )
    assert r["ok"] is False and r["pngs"] == 0


def test_refuses_an_out_root_inside_the_repo(tmp_path):
    with pytest.raises(ValueError, match="outside the git checkout"):
        DS.snapshot(
            date(2026, 11, 27),
            DS.REPO / ".tmp",
            tmp_path,
            0,
            tmp_path / "s",
            fake_capture,
        )
    assert (
        DS.main(
            ["--out-root", str(DS.REPO / ".tmp"), "--state-dir", str(tmp_path / "s")]
        )
        == 2
    )
