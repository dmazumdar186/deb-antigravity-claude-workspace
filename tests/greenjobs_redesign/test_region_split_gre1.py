"""pytest: GRE-1, the nationwide bucket and Remote are two regions in the static build, classifier, feed and release
read (offline). Stored rows with the old combined label read as Remote when remote, else as the nationwide bucket.
Run: python3 -m pytest tests/greenjobs_redesign/test_region_split_gre1.py -q
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_multi_region_req4 import CODE, SRC, bs, build, jc, release, row

OLD = {"ie": "Nationwide / remote", "uk": "UK-wide / remote"}
NEW = {"ie": "Nationwide", "uk": "UK-wide"}
HOME = {"ie": "Ireland", "uk": "United Kingdom"}
CITY = {"ie": "Dublin", "uk": "London"}
EDS = ("ie", "uk")


def job(**kw) -> dict:
    return {"title": "Engineer", "summary": "", "description": "", **kw}


def table(ed: str) -> dict:
    return json.loads((SRC / "data" / f"regions_{ed}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("ed", EDS)
def test_labels_agree_across_edition_taxonomy_and_region_table(ed):
    e = bs.EDITIONS[ed]
    site = json.loads(bs.TAXONOMY_PATH.read_text(encoding="utf-8"))["sites"][ed]
    assert (e["none"], e["remote"], e["legacy_none"]) == (NEW[ed], "Remote", OLD[ed])
    assert (site["none"], site["remote"], site["legacy_none"]) == (
        NEW[ed],
        "Remote",
        OLD[ed],
    )
    assert table(ed)["none_label"] == NEW[ed]


@pytest.mark.parametrize("ed", EDS)
def test_classifier_and_feed_emit_the_right_new_label(ed):
    e, t = bs.EDITIONS[ed], table(ed)
    got = lambda **kw: bs.resolve_regions(job(**kw), t, e)  # noqa: E731
    assert got(location=HOME[ed]) == [NEW[ed]]
    assert got(location="") == [NEW[ed]]
    assert got(location="Remote") == ["Remote"]
    assert got(location=f"Remote, {HOME[ed]}") == ["Remote"]
    assert got(location=HOME[ed], title="Engineer (fully remote)") == ["Remote"]
    assert got(location=HOME[ed], title="Engineer, hybrid") == [NEW[ed]]
    assert got(location=CITY[ed], title="Engineer (remote)") == [CITY[ed]]
    # an old label in the text is not itself a remote signal
    assert got(location=HOME[ed], region=OLD[ed]) == [NEW[ed]]
    assert jc.facet_regions([f"r{i}" for i in range(11)], ed) == [NEW[ed]]


@pytest.mark.parametrize("ed", EDS)
def test_static_build_reads_old_rows_as_the_right_new_region(ed, tmp_path):
    old = json.dumps([CITY[ed], OLD[ed]])
    rows = [
        {
            **row(ed, 1, "Remote old", OLD[ed], OLD[ed], json.dumps([OLD[ed]])),
            "f_workplace": "remote",
            "f_loc": ed,
        },
        {
            **row(ed, 2, "Loc old", CITY[ed], "Various", old),
            "f_workplace": "unspecified",
            "f_loc": "remote",
        },
        {
            **row(ed, 3, "Wide old", CITY[ed], "Various", old),
            "f_workplace": "office",
            "f_loc": ed,
        },
        row(ed, 4, "No facets old", OLD[ed], "Various"),
        row(
            ed, 5, "Both new", NEW[ed], HOME[ed], json.dumps([NEW[ed], "Remote"])
        ),
    ]
    got = {k: v["regions"] for k, v in build(ed, rows, tmp_path).items()}
    assert got == {
        "Remote old": ["Remote"],
        "Loc old": [CITY[ed], "Remote"],
        "Wide old": [CITY[ed], NEW[ed]],
        "No facets old": [NEW[ed]],
        "Both new": [NEW[ed], "Remote"],
    }
    assert build(ed, rows, tmp_path)["Remote old"]["location"] == "Remote"


def test_loc_class_of_the_new_labels():
    lc = lambda ed, **kw: bs.loc_class(job(**kw), ed_key=ed)  # noqa: E731
    for ed in EDS:
        assert lc(ed, location=NEW[ed], region=NEW[ed]) == ed  # IE read as abroad
        assert lc(ed, location="Remote", region="Remote") == "remote"
        assert lc(ed, location="Various", region=f"{NEW[ed]}, Remote") == ed


def test_release_reads_the_two_columns_the_worker_reads():
    js = (CODE / "platform_worker/src/routes/public.js").read_text(encoding="utf-8")
    for col in ("f.workplace AS f_workplace", "f.loc_class AS f_loc"):
        assert col in release.LIVE_COLUMNS and re.search(re.escape(col) + r"\b", js)


@pytest.mark.parametrize("ed", EDS)
def test_static_location_list_offers_both(ed):
    opts = bs.loc_options(
        [{"name": CITY[ed], "on_map": True}], bs.EDITIONS[ed]
    )
    assert re.findall(r'value="([^"]+)"', opts) == [CITY[ed], NEW[ed], "Remote"]
