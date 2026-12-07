"""strategies_cv_fetch: Strategies' Cands<id> folder names and --dedupe latest (one CV per member), synthetic only."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign"))
import strategies_cv_fetch as f  # noqa: E402


def test_member_of_cands_prefix():
    assert f.member_of(["Cands123", "a.pdf"], "ie") == "123"
    assert f.member_of(["ie", "Cands9", "a.pdf"], "ie") == "9"
    assert f.member_of(["123", "a.pdf"], "ie") == "123"
    assert f.member_of(["Candsx", "a.pdf"], "ie") is None


def test_pick_latest_date_then_size(tmp_path):
    zp = tmp_path / "cv.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr(zipfile.ZipInfo("Cands1/old.pdf", (2020, 1, 1, 0, 0, 0)), b"%PDF" + b"x" * 50)
        z.writestr(zipfile.ZipInfo("Cands1/new.pdf", (2024, 1, 1, 0, 0, 0)), b"%PDF")
        z.writestr(zipfile.ZipInfo("Cands2/a.pdf", (2022, 1, 1, 0, 0, 0)), b"%PDF")
        z.writestr(zipfile.ZipInfo("Cands2/b.pdf", (2022, 1, 1, 0, 0, 0)), b"%PDF" + b"y" * 9)
        z.writestr(zipfile.ZipInfo("Cands3/only.pdf", (2021, 1, 1, 0, 0, 0)), b"%PDF")
        z.writestr(zipfile.ZipInfo("Nobody/x.pdf", (2021, 1, 1, 0, 0, 0)), b"%PDF")
        z.writestr(zipfile.ZipInfo("Nobody/y.pdf", (2021, 1, 1, 0, 0, 0)), b"%PDF")
        z.writestr(zipfile.ZipInfo("Cands3/notes.exe", (2021, 1, 1, 0, 0, 0)), b"MZ")
    meta, skipped = {}, []
    files = f.extract(zp, tmp_path / "x", None, meta, skipped)
    assert len(files) == 7 and len(skipped) == 1
    members = {p: f.member_of(list(p.relative_to(tmp_path / "x").parts), "ie") for p in files}
    kept, dropped = f.pick_latest(files, members, meta)
    names = sorted(p.name for p in kept)
    assert names == ["b.pdf", "new.pdf", "only.pdf", "x.pdf", "y.pdf"]  # unmatched files are never dropped
    assert dropped == {"1": 1, "2": 1}
    assert f.pick_latest(kept, members, meta)[1] == {}  # idempotent


def test_member_of_flat_cands_folder_cv_file():
    # 3 Dec IE zip layout (7 Dec): one Cands/ folder, files named CV_<CandidatePK>.<ext>.
    assert f.member_of(["Cands", "CV_123.pdf"], "ie") == "123"
    assert f.member_of(["Cands", "notes.pdf"], "ie") is None
    assert f.member_of(["Cands77", "x.pdf"], "ie") == "77"
