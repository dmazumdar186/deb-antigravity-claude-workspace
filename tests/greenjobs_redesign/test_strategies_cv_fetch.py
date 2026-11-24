"""strategies_cv_fetch.py: Strategies' CV link -> the Controller's R2 through one run folder (DPA 8.1, 8.2, 8.4, 1.4).

Offline: the link is a file:// URL to a synthetic zip; R2 is the export-bot tests' mock (SigV4 re-checked).
"""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

import pytest

import dpa_guard
import strategies_cv_fetch as cvf

from test_strategies_export_bot import (
    mock,
)  # noqa: F401  (mock admin + mock R2 + R2 env)

PREFIX = "greenjobs-archive/cv_inbox/"


def _zip(path: Path, entries: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return path.as_uri()


def _keys(mock) -> set[str]:
    return {unquote(k[len(PREFIX) :]) for k in mock.s3 if k.startswith(PREFIX)}


def test_zip_is_extracted_in_the_run_folder_keyed_by_member_and_wiped(
    mock, tmp_path, monkeypatch, capsys
):
    url = _zip(
        tmp_path / "cvs.zip",
        {
            "ie/12345/cv.pdf": b"%PDF-1 a",
            "67890.docx": b"PK-docx",
            "jane.doe@example.ie/My CV.pdf": b"%PDF-1 b",
            "Mary Smith CV.pdf": b"%PDF-1 c",  # no member id or email: kept, under _unmatched/
            "notes.exe": b"MZ",  # not a CV type: skipped
        },
    )
    made: list[Path] = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        made.append(Path(real(*a, **k)))
        return str(made[-1])

    monkeypatch.setattr(dpa_guard.tempfile, "mkdtemp", spy)
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 0
    keys = _keys(mock)
    assert {
        "ie/12345/cv.pdf",
        "ie/67890/67890.docx",
        "ie/jane.doe@example.ie/My CV.pdf",
    } <= keys
    assert sum(k.startswith("ie/_unmatched/") for k in keys) == 1 and len(keys) == 4
    assert mock.s3_bad_sig == 0
    out = capsys.readouterr().out
    assert "4 CV file(s)" in out and "3 keyed by member, 1 under _unmatched/" in out
    for leak in ("jane.doe", "Mary", "Smith", "My CV"):
        assert leak not in out
    assert len(made) == 1 and not made[0].exists(), "the run folder is wiped"


def test_live_needs_the_signed_marker_and_r2_before_any_upload(
    mock, tmp_path, monkeypatch, capsys
):
    url = _zip(tmp_path / "cvs.zip", {"12345.pdf": b"%PDF"})
    monkeypatch.setattr(dpa_guard, "DPA_MARKER", tmp_path / "absent.json")
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 2
    assert "DPA is signed" in capsys.readouterr().out
    assert cvf.main(["--url", url, "--site", "ie", "--live"]) == 2  # no --r2
    assert cvf.main(["--url", url, "--site", "ie"]) == 0  # dry run: plan only
    assert not mock.s3 and mock.requests == 0


def test_unsafe_zip_and_bad_urls_are_refused(mock, tmp_path, monkeypatch):
    evil = _zip(tmp_path / "evil.zip", {"../../escape.pdf": b"%PDF"})
    assert cvf.main(["--url", evil, "--site", "ie", "--live", "--r2"]) == 3
    assert not mock.s3
    for bad in ("http://example.com/cvs.zip", "ftp://x/y.zip"):
        assert cvf.main(["--url", bad, "--site", "ie"]) == 2
    monkeypatch.setattr(
        dpa_guard, "TEST_ROOTS", []
    )  # a file outside the run folder is member data elsewhere
    stray = _zip(tmp_path / "stray.zip", {"12345.pdf": b"%PDF"})
    assert cvf.main(["--url", stray, "--site", "ie"]) == 2


def test_single_cv_needs_a_member_and_is_keyed_by_it(mock, tmp_path):
    p = tmp_path / "one.pdf"
    p.write_bytes(b"%PDF-1.7 single")
    assert cvf.main(["--url", p.as_uri(), "--site", "uk", "--live", "--r2"]) == 2
    assert (
        cvf.main(
            ["--url", p.as_uri(), "--site", "uk", "--live", "--r2", "--member", "4321"]
        )
        == 0
    )
    assert _keys(mock) == {"uk/4321/cv.pdf"}
