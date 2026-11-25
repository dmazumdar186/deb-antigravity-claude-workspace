"""
description: Tests for execution/gtm_icp_filters/trigger_first_line.py (template build + source-token validator).
inputs: none (fictional companies in temp CSVs)
outputs: pytest results
"""

import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "trigger_first_line",
    ROOT / "execution" / "gtm_icp_filters" / "trigger_first_line.py",
)
tfl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tfl)
FDA = "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=K269001"


def row(**over):
    r = {
        "qualified": "True",
        "company": "Brightwell Ortho, Inc.",
        "url": "https://brightwell.example",
        "trigger_date": "2026-11-10",
        "trigger_quote": "Lumen Spinal Cage",
        "trigger_url": FDA,
        "markers": "© 2019; jQuery 1.7",
    }
    r.update(over)
    return r


def test_fda_template_with_marker():
    tid, line, why = tfl.build(row())
    assert why == [] and tid == "fda_510k"
    assert line == (
        "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on November 10, 2026."
        ' Your site footer still shows "© 2019".'
    )


def test_generic_template_without_marker():
    tid, line, why = tfl.build(
        row(
            trigger_url="https://news.example/a",
            markers="jQuery 1.7",
            company="HARBORLINE FABRICATION LLC",
            trigger_quote="opened a second plant",
        )
    )
    assert why == [] and tid == "dated_news"
    assert (
        line
        == 'Saw the November 10, 2026 news from Harborline Fabrication: "opened a second plant".'
    )


@pytest.mark.parametrize(
    "over,needle",
    [
        ({"qualified": "False"}, "not QUALIFIED"),
        ({"qualified": ""}, "not QUALIFIED"),
        ({"company": ""}, "company empty"),
        ({"trigger_quote": ""}, "trigger_quote empty"),
        ({"trigger_quote": "x" * 120}, "longer than"),
        ({"trigger_quote": "A;B;C"}, "list separator"),
        ({"trigger_quote": "{{first_name}} device"}, "list separator"),
        ({"trigger_quote": "see https://a.example"}, "URL"),
        ({"trigger_date": "Nov 2026"}, "unparseable"),
        ({"trigger_date": ""}, "unparseable"),
    ],
)
def test_build_rejects(over, needle):
    _, line, why = tfl.build(row(**over))
    assert line == "" and any(needle in w for w in why)


@pytest.mark.parametrize(
    "line,needle",
    [
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on November 11, 2026.",
            "number '11'",
        ),
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on October 10, 2026.",
            "month 'october'",
        ),
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Hip Stem on November 10, 2026.",
            "token 'hip'",
        ),
        (
            "Saw Acme Ortho received FDA 510(k) clearance for Lumen Spinal Cage on November 10, 2026.",
            "token 'acme'",
        ),
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage.",
            "not rendered",
        ),
        ("Hi {{first_name}}", "brace"),
        ("", "empty"),
    ],
)
def test_validator_catches_hand_edits(line, needle):
    assert any(needle in w for w in tfl.validate(line, row()))


def test_validator_passes_generated_line():
    _, line, _ = tfl.build(row())
    assert tfl.validate(line, row()) == []


def write(path, rows):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def test_cli_split_and_exit_codes(tmp_path, capsys):
    src = tmp_path / "pack.csv"
    write(
        src,
        [
            row(),
            row(company="Quillfeather Diagnostics", qualified="False"),
            row(company="Tidewater Medical", trigger_quote=""),
        ],
    )
    rc = tfl.main(["--in", str(src)])
    assert rc == 1  # a QUALIFIED row failed: loud
    good = list(csv.DictReader((tmp_path / "first_lines.csv").open(encoding="utf-8")))
    bad = list(
        csv.DictReader((tmp_path / "first_lines_rejects.csv").open(encoding="utf-8"))
    )
    assert [g["company"] for g in good] == ["Brightwell Ortho, Inc."]
    assert {b["company"] for b in bad} == {
        "Quillfeather Diagnostics",
        "Tidewater Medical",
    }
    assert all(b["reject_reason"] for b in bad)
    first = (tmp_path / "first_lines.csv").read_bytes()
    tfl.main(["--in", str(src)])
    assert (tmp_path / "first_lines.csv").read_bytes() == first


def test_cli_only_unqualified_rejects_exit_zero(tmp_path):
    src = tmp_path / "pack.csv"
    write(src, [row(), row(company="Quillfeather Diagnostics", qualified="False")])
    assert tfl.main(["--in", str(src)]) == 0


def test_validate_only_mode(tmp_path):
    src = tmp_path / "edited.csv"
    _, line, _ = tfl.build(row())
    write(
        src,
        [
            row(first_line=line),
            row(company="Tidewater Medical", first_line=line.replace("Lumen", "Apex")),
        ],
    )
    assert tfl.main(["--in", str(src), "--validate-only"]) == 1
    bad = list(
        csv.DictReader((tmp_path / "first_lines_rejects.csv").open(encoding="utf-8"))
    )
    assert len(bad) == 1 and "apex" in bad[0]["reject_reason"]


def test_missing_input(tmp_path):
    assert tfl.main(["--in", str(tmp_path / "none.csv")]) == 2


def test_validate_only_rejects_unqualified_row(tmp_path):
    """Review finding 1: a hand first_line on a qualified=False row must not land in first_lines.csv."""
    src = tmp_path / "edited.csv"
    _, line, _ = tfl.build(row())
    write(src, [row(qualified="False", first_line=line)])
    assert (
        tfl.main(["--in", str(src), "--validate-only"]) == 0
    )  # no QUALIFIED row failed
    good = list(csv.DictReader((tmp_path / "first_lines.csv").open(encoding="utf-8")))
    bad = list(
        csv.DictReader((tmp_path / "first_lines_rejects.csv").open(encoding="utf-8"))
    )
    assert good == [] and "not QUALIFIED" in bad[0]["reject_reason"]


@pytest.mark.parametrize(
    "line,needle",
    [
        # digits lifted from a non-copyright marker ("jQuery 1.7")
        (
            (
                "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on November 10, 2026."
                ' Your site footer still shows "1.7".'
            ),
            "number '1'",
        ),
        # year lifted from the copyright marker but not inside the exact marker span
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage 2019 on November 10, 2026.",
            "number '2019'",
        ),
        # invented product name composed of source words (token-bag bypass)
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Spinal Lumen Cage on November 10, 2026.",
            "trigger_quote not rendered verbatim",
        ),
        # date words present but not contiguous
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on 10 November 2026.",
            "not rendered",
        ),
        # ISO date is no longer accepted in place of the human date
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on 2026-11-10.",
            "not rendered",
        ),
        # source word re-used outside its span
        (
            "Saw Brightwell Ortho received FDA 510(k) clearance for Lumen Spinal Cage on November 10, 2026. Cage",
            "token 'cage'",
        ),
    ],
)
def test_validator_contiguous_spans_and_digits(line, needle):
    """Review finding 2: numbers only from trigger_date/company/quote; quote and date must be contiguous."""
    assert any(needle in w for w in tfl.validate(line, row())), tfl.validate(
        line, row()
    )


def test_digits_in_quote_and_company_allowed():
    r = row(company="Model 3 Medical LLC", trigger_quote="Vertex X200 Plate")
    _, line, why = tfl.build(r)
    assert why == [] and "Model 3 Medical" in line and "Vertex X200 Plate" in line


def test_neutralised_pack_cell_is_restored(tmp_path):
    src = tmp_path / "pack.csv"
    write(src, [row(trigger_quote="'-Lumen Spinal Cage")])
    assert tfl.main(["--in", str(src)]) == 0
    good = list(csv.DictReader((tmp_path / "first_lines.csv").open(encoding="utf-8")))
    assert "for -Lumen Spinal Cage on" in good[0]["first_line"]
