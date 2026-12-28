"""pytest: request 4 (multi-region) in the static build, the classifier and the release live read (offline).

The static board lists a live job under every region staff chose (job_facets.regions_json), not only the first; a row
with no facets keeps the legacy single-region text match; the classifier never cuts a long region list silently.
Run: python3 -m pytest tests/greenjobs_redesign/test_multi_region_req4.py -q
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "deploy"))
import build_site as bs  # noqa: E402
import job_classifier as jc  # noqa: E402
import release  # noqa: E402

TODAY = date(2026, 12, 4)


def row(
    ed: str,
    n: int,
    title: str,
    region: str,
    location: str = "",
    regions_json: str | None = None,
) -> dict:
    r = {
        "id": f"{ed}:gj:{n:04d}",
        "title": title,
        "employer": "Acme Environmental",
        "location": location,
        "region": region,
        "job_type": "Permanent",
        "sal_min": None,
        "sal_max": None,
        "currency": None,
        "period": None,
        "sal_text": "",
        "sectors_json": "[]",
        "posted_at": "2026-12-01",
        "closing_at": "2027-01-31",
        "created_at": "2026-12-01T00:00:00Z",
        "summary": "",
        "description": "A role in the green economy, working across the region with partners.",
        "apply_mode": "email",
        "apply_url": None,
        "hide_contact": 0,
    }
    if regions_json is not None:
        r["regions_json"] = regions_json
    return r


def build(ed: str, rows: list[dict], tmp_path: Path) -> dict[str, dict]:
    meta = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))
    raw = bs.d1_dataset(rows, ed, meta, TODAY.isoformat())
    out = bs.normalise(raw, ed, SRC, tmp_path / "logos", today=TODAY)
    return {j["title"]: j for j in out["jobs"]}


def test_staff_regions_parsing():
    assert bs.staff_regions('["Dublin", "Cork", "Dublin", " ", 7]') == [
        "Dublin",
        "Cork",
    ]
    assert bs.staff_regions(["Cork"]) == ["Cork"]
    for bad in (None, "", "{oops", '"Cork"', "{}", 5):
        assert bs.staff_regions(bad) == []


def test_d1_row_carries_every_region_and_falls_back_without_facets():
    raw = bs.d1_row_to_raw(
        row("ie", 1, "Ecologist", "Dublin", regions_json='["Dublin","Cork"]'), "ie"
    )
    assert raw["region"] == "Dublin, Cork" and raw["staff_regions"] == [
        "Dublin",
        "Cork",
    ]
    legacy = bs.d1_row_to_raw(row("ie", 2, "Planner", "Galway"), "ie")
    assert legacy["region"] == "Galway" and legacy["staff_regions"] == []
    empty = bs.d1_row_to_raw(row("ie", 3, "Planner", "Galway", regions_json="[]"), "ie")
    assert empty["region"] == "Galway"


def test_static_board_lists_a_dublin_and_cork_job_under_both(tmp_path):
    jobs = build(
        "ie",
        [
            row(
                "ie",
                1,
                "Multi Region Ecologist",
                "Dublin",
                regions_json='["Dublin","Cork"]',
            ),
            row("ie", 2, "One Region Planner", "Galway", location="Galway city"),
            row("ie", 3, "Legacy Surveyor", "Kerry"),
        ],
        tmp_path,
    )
    assert jobs["Multi Region Ecologist"]["regions"] == ["Dublin", "Cork"]
    assert jobs["One Region Planner"]["regions"] == ["Galway"]
    assert jobs["Legacy Surveyor"]["regions"] == ["Kerry"]
    assert (
        "staff_regions" not in jobs["Multi Region Ecologist"]
    ), "internal field never ships"


def test_uk_job_in_london_and_abroad_stays_on_the_uk_board_as_cross(tmp_path):
    abroad = bs.EDITIONS["uk"]["elsewhere"]
    jobs = build(
        "uk",
        [
            row(
                "uk",
                1,
                "Cross Border Analyst",
                "London",
                regions_json=json.dumps(["London", abroad]),
            ),
            row(
                "uk",
                2,
                "Reversed Order Analyst",
                abroad,
                regions_json=json.dumps([abroad, "London"]),
            ),
            row("uk", 3, "London Only Analyst", "London"),
        ],
        tmp_path,
    )
    for t in ("Cross Border Analyst", "Reversed Order Analyst"):
        assert t in jobs, f"{t} kept on the UK board"
        assert set(jobs[t]["regions"]) == {"London", abroad}
        assert jobs[t]["loc_class"] == "cross"
    assert jobs["London Only Analyst"]["regions"] == ["London"]


def test_unknown_staff_regions_fall_back_to_the_text_match():
    ed = bs.EDITIONS["ie"]
    table = bs.load_region_table(SRC, "ie")
    job = {"region": "Cork", "location": "", "staff_regions": ["Atlantis"]}
    assert bs.resolve_regions(job, table, ed) == ["Cork"]
    job = {"region": "", "location": "", "staff_regions": ["Atlantis", "Kerry"]}
    assert bs.resolve_regions(job, table, ed) == ["Kerry"]


def test_classifier_regions_dedupe_and_never_cut_silently():
    assert jc.facet_regions(["Cork", "Kerry", "Cork"], "ie") == ["Cork", "Kerry"]
    ten = [f"R{i}" for i in range(10)]
    assert jc.facet_regions(ten, "ie") == ten
    assert jc.facet_regions(ten + ["R10"], "ie") == [bs.EDITIONS["ie"]["none"]]
    assert jc.facet_regions([f"R{i}" for i in range(12)], "uk") == [
        bs.EDITIONS["uk"]["none"]
    ]
    assert jc.facet_regions(None, "ie") == []


def test_release_live_read_joins_facets_once_per_job():
    sql = release.live_jobs_sql("ie", "2026-12-04T12:00:00Z", None)
    assert "f.regions_json AS regions_json" in sql
    # The static build tells "remote" from "nationwide" with these two (GRE-1).
    assert "f.workplace AS f_workplace" in sql and "f.loc_class AS f_loc" in sql
    assert "LEFT JOIN job_facets f ON f.job_id = j.id" in sql
