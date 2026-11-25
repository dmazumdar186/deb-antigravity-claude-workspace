"""
description: Tests for execution/gtm_icp_filters/prospect_evidence_pack.py (fail-closed gate, window, image slugs).
inputs: none (builds temp pack dirs with fictional companies)
outputs: pytest results
"""

import csv
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "execution"
    / "gtm_icp_filters"
    / "prospect_evidence_pack.py"
)
WIN = ["--window-start", "2026-08-01", "--window-end", "2026-11-30"]


def run(d, window=WIN):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(d), *window],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def png_bytes(tag: str) -> bytes:
    """A real minimal 1x1 greyscale PNG; the pixel value depends on tag so files differ."""

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    px = sum(tag.encode()) % 256
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes([0, px])))
        + chunk(b"IEND", b"")
    )


def pngs(tmp_path, sub="shots"):
    folder = tmp_path / sub
    folder.mkdir(exist_ok=True)
    for n in ("desk.png", "mob.png"):
        (folder / n).write_bytes(png_bytes(sub))
    return str(folder / "desk.png"), str(folder / "mob.png")


def row(name, desk, mob, **over):
    r = {
        "company": name,
        "url": "https://x.example",
        "vertical": "v",
        "hq": "h",
        "size": "s",
        "size_source": "src",
        "trigger_quote": "q",
        "trigger_url": "https://src.example",
        "trigger_date": "2026-09-01",
        "markers": ["© 2019"],
        "visual_verdict": "DATED",
        "visual_notes": "n",
        "desk_png": desk,
        "mob_png": mob,
        "finder_status": "PASS",
        "verifier_status": "PASS",
        "verifier_notes": "",
        "jev_score": 3.0,
    }
    r.update(over)
    return r


def write_rows(tmp_path, rows):
    (tmp_path / "rows").mkdir(exist_ok=True)
    (tmp_path / "rows" / "v.json").write_text(json.dumps(rows), encoding="utf-8")


def pack(tmp_path):
    return {
        r["company"]: r
        for r in csv.DictReader((tmp_path / "pack.csv").open(encoding="utf-8"))
    }


def test_missing_rows_dir_fails_loud(tmp_path):
    r = run(tmp_path / "nope")
    assert r.returncode != 0 and "no rows/ folder" in r.stderr


def test_window_required_and_validated(tmp_path):
    (tmp_path / "rows").mkdir()
    assert run(tmp_path, window=[]).returncode != 0
    r = run(
        tmp_path, window=["--window-start", "2026-12-01", "--window-end", "2026-11-01"]
    )
    assert r.returncode != 0 and "bad window" in r.stderr
    assert (
        run(
            tmp_path,
            window=["--window-start", "yesterday", "--window-end", "2026-11-01"],
        ).returncode
        != 0
    )


def test_empty_rows_dir(tmp_path):
    (tmp_path / "rows").mkdir()
    r = run(tmp_path)
    assert r.returncode == 0 and "rows=0 qualified=0" in r.stdout
    assert (tmp_path / "pack.html").exists() and (tmp_path / "pack.csv").exists()


def test_bad_json_fails_loud(tmp_path):
    (tmp_path / "rows").mkdir()
    (tmp_path / "rows" / "x.json").write_text("[{bad", encoding="utf-8")
    r = run(tmp_path)
    assert r.returncode != 0 and "bad row file" in r.stderr


def test_non_list_json_fails_loud(tmp_path):
    (tmp_path / "rows").mkdir()
    (tmp_path / "rows" / "x.json").write_text('{"company": "A"}', encoding="utf-8")
    assert run(tmp_path).returncode != 0


def test_status_rules_and_hostile_text(tmp_path):
    d, m = pngs(tmp_path)
    write_rows(
        tmp_path,
        [
            row("<script>alert(1)</script>", d, m),
            row("Disagree", d, m, finder_status="FAIL"),
            row("Modern", d, m, visual_verdict="MODERN"),
            row("VerifierFail", d, m, verifier_status="FAIL"),
            row("NoVerdict", d, m, visual_verdict=""),
        ],
    )
    r = run(tmp_path)
    assert "rows=5 qualified=1" in r.stdout
    html = (tmp_path / "pack.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;" in html
    p = pack(tmp_path)
    assert "finder_status='FAIL'" in p["Disagree"]["reject_reason"]
    assert "visual_verdict='MODERN'" in p["Modern"]["reject_reason"]
    assert "visual_verdict=''" in p["NoVerdict"]["reject_reason"]


def test_each_evidence_criterion_fails_closed(tmp_path):
    d, m = pngs(tmp_path)
    cases = {
        "NoUrl": ({"trigger_url": ""}, "trigger_url"),
        "BadUrl": ({"trigger_url": "javascript:alert(1)"}, "trigger_url"),
        "NoQuote": ({"trigger_quote": "  "}, "trigger_quote empty"),
        "OldDate": ({"trigger_date": "2024-09-01"}, "outside window"),
        "FutureDate": ({"trigger_date": "2026-12-15"}, "outside window"),
        "BadDate": ({"trigger_date": "Sept 2026"}, "unparseable"),
        "NoDate": ({"trigger_date": None}, "unparseable"),
        "NoMarkers": ({"markers": []}, "markers empty"),
        "BlankMarkers": ({"markers": ["", " "]}, "markers empty"),
        "NoDesk": ({"desk_png": str(tmp_path / "missing.png")}, "desk_png missing"),
        "NoMob": ({"mob_png": None}, "mob_png missing"),
    }
    write_rows(
        tmp_path,
        [row("Good", d, m)] + [row(n, d, m, **o) for n, (o, _) in cases.items()],
    )
    r = run(tmp_path)
    assert f"rows={len(cases) + 1} qualified=1" in r.stdout
    p = pack(tmp_path)
    assert p["Good"]["qualified"] == "True" and p["Good"]["reject_reason"] == ""
    for name, (_, needle) in cases.items():
        assert (
            p[name]["qualified"] == "False" and needle in p[name]["reject_reason"]
        ), name
    assert "Reject reason:" in (tmp_path / "pack.html").read_text(encoding="utf-8")


def test_window_edges_inclusive(tmp_path):
    d, m = pngs(tmp_path)
    write_rows(
        tmp_path,
        [
            row("Start", d, m, trigger_date="2026-08-01"),
            row("End", d, m, trigger_date="2026-11-30"),
        ],
    )
    assert "qualified=2" in run(tmp_path).stdout


def test_images_prefixed_by_company_slug_no_collision(tmp_path):
    d1, m1 = pngs(tmp_path, "a")
    d2, m2 = pngs(tmp_path, "b")
    write_rows(tmp_path, [row("Alder Fabrication", d1, m1), row("Birch & Co", d2, m2)])
    run(tmp_path)
    img = tmp_path / "img"
    a, b = img / "alder-fabrication__desk__desk.png", img / "birch-co__desk__desk.png"
    assert a.read_bytes() == png_bytes("a") and b.read_bytes() == png_bytes("b")
    assert png_bytes("a") != png_bytes("b")
    html = (tmp_path / "pack.html").read_text(encoding="utf-8")
    assert (
        "img/alder-fabrication__desk__desk.png" in html
        and "img/birch-co__mob__mob.png" in html
    )


def test_markers_as_string_and_bad_score(tmp_path):
    d, m = pngs(tmp_path)
    write_rows(
        tmp_path, [row("Str", d, m, markers="© 2018; jQuery 1.7", jev_score="n/a")]
    )
    r = run(tmp_path)
    assert r.returncode == 0 and "qualified=1" in r.stdout
    assert pack(tmp_path)["Str"]["markers"] == "© 2018; jQuery 1.7"


def test_rerun_is_idempotent(tmp_path):
    d, m = pngs(tmp_path)
    write_rows(tmp_path, [row("A", d, m), row("B", d, m, trigger_url="")])
    run(tmp_path)
    first = (tmp_path / "pack.csv").read_text(encoding="utf-8")
    run(tmp_path)
    assert (tmp_path / "pack.csv").read_text(encoding="utf-8") == first


def test_screenshot_must_be_bounded_nonempty_png(tmp_path):
    """Review finding 3: path bounded to pack dir or repo .tmp/, size > 0, PNG magic."""
    pk = tmp_path / "pack"
    pk.mkdir()
    d, m = pngs(pk)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "foreign.png").write_bytes(png_bytes("o"))
    (pk / "shots" / "empty.png").write_bytes(b"")
    (pk / "shots" / "fake.png").write_bytes(b"GIF89a not a png")
    escape = str(pk / ".." / "elsewhere" / "foreign.png")
    cases = {
        "Outside": ({"desk_png": str(outside / "foreign.png")}, "desk_png outside"),
        "DotDot": ({"mob_png": escape}, "mob_png outside"),
        "Empty": ({"desk_png": str(pk / "shots" / "empty.png")}, "desk_png empty"),
        "Fake": ({"mob_png": str(pk / "shots" / "fake.png")}, "mob_png not a PNG"),
    }
    write_rows(
        pk, [row("Good", d, m)] + [row(n, d, m, **o) for n, (o, _) in cases.items()]
    )
    r = run(pk)
    assert f"rows={len(cases) + 1} qualified=1" in r.stdout, r.stdout + r.stderr
    p = pack(pk)
    for name, (_, needle) in cases.items():
        assert p[name]["qualified"] == "False" and needle in p[name]["reject_reason"], (
            name,
            p[name]["reject_reason"],
        )
    copied = sorted(x.name.split("__")[-1] for x in (pk / "img").iterdir())
    assert set(copied) == {"desk.png", "mob.png"}


def test_url_href_scheme_checked(tmp_path):
    """Review finding 7: a javascript: company url must not become an href."""
    d, m = pngs(tmp_path)
    write_rows(tmp_path, [row("Js", d, m, url="javascript:alert(1)")])
    run(tmp_path)
    html = (tmp_path / "pack.html").read_text(encoding="utf-8")
    assert "href='javascript:" not in html and "href='#'" in html


def test_csv_cells_neutralised(tmp_path):
    """Review finding 8: formula-leading cells are prefixed with a single quote."""
    d, m = pngs(tmp_path)
    write_rows(
        tmp_path,
        [row("=HYPERLINK(1)", d, m, trigger_quote="+cmd", visual_notes="@x", hq="-1")],
    )
    run(tmp_path)
    p = pack(tmp_path)
    r = p["'=HYPERLINK(1)"]
    assert (
        r["trigger_quote"] == "'+cmd"
        and r["visual_notes"] == "'@x"
        and r["hq"] == "'-1"
    )
