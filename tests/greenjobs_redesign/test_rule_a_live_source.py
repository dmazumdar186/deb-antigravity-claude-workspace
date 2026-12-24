"""Rule A (operator 4 Dec 2026): a board build takes jobs only from the live D1 set and ships no closed job.

description: build_site.d1_row_to_raw / d1_dataset (the live D1 rows -> the board dataset), the board-build refusal of
  the September snapshot, the live-source floor (0 rows, < 50% of /api/stats), and the whole-dist scan: every shipped
  HTML and JSON file of a board built from live rows holds 0 jobs whose closing date is before the build date.
inputs: none (offline; D1-shaped rows derived from the snapshot fixture)
outputs: pytest results; scratch trees under .tmp/test_rule_a_*
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
sys.path.insert(0, str(CODE))
import build_site as bs  # noqa: E402

TODAY = date(2026, 12, 4)
BUILD_ID = "0123456789ab-20261204T000000Z-ie"


def d1_rows(ed: str, n: int = 40, closed: int = 3) -> list[dict]:
    """D1 rows in the Worker's LIVE_SQL shape, from the snapshot fixture's adverts (titles, employers, places, text).
    The last `closed` rows carry a closing date before TODAY (defence: the SELECT excludes them already).
    """
    snap = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))[
        "jobs"
    ][:n]
    rows = []
    for i, j in enumerate(snap):
        rows.append(
            {
                "id": f"{ed}:strat:{j['id']}",
                "title": j["title"],
                "employer": j.get("employer") or "Acme",
                "location": j.get("location") or "",
                "region": j.get("region") or "",
                "job_type": j.get("type") or "",
                "sal_min": j.get("salary_min"),
                "sal_max": j.get("salary_max"),
                "currency": j.get("currency"),
                "period": j.get("period"),
                "sal_text": j.get("salary_text") or "",
                "sectors_json": json.dumps(j.get("sectors") or []),
                "posted_at": "2026-12-01",
                "closing_at": "2026-11-01" if i >= len(snap) - closed else "2027-01-31",
                "created_at": "2026-12-01T00:00:00Z",
                "summary": j.get("summary") or "",
                "description": re.sub(r"<[^>]+>", " ", j.get("description_html") or "")
                or "A role in the green economy.",
                "apply_mode": "email",
                "apply_url": None,
                "hide_contact": 0,
            }
        )
    return rows


def write_live(data_dir: Path, n: int = 40, closed: int = 3) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for ed in ("ie", "uk"):
        meta = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))
        (data_dir / f"{ed}.json").write_text(
            json.dumps(
                bs.d1_dataset(d1_rows(ed, n, closed), ed, meta, TODAY.isoformat())
            ),
            encoding="utf-8",
        )


@pytest.fixture(scope="module")
def live_board():
    data = REPO / ".tmp" / "test_rule_a_data"
    site = REPO / ".tmp" / "test_rule_a_board"
    shutil.rmtree(data, ignore_errors=True)
    shutil.rmtree(site, ignore_errors=True)
    write_live(data)
    assert (
        bs.build(
            SRC,
            site,
            editions=["ie", "uk"],
            data_dir=data,
            today=TODAY,
            board_site="ie",
            build_id=BUILD_ID,
        )
        == 0
    )
    yield site
    shutil.rmtree(site, ignore_errors=True)
    shutil.rmtree(data, ignore_errors=True)


def test_d1_row_mapping_uses_only_live_fields():
    r = d1_rows("ie", 1, 0)[0] | {
        "location": "Cork||Dublin",
        "hide_contact": 1,
        "description": "Line one\n\nLine <two>",
    }
    raw = bs.d1_row_to_raw(r, "ie")
    assert (
        raw["id"] == r["id"].split(":", 2)[2]
        and raw["status"] == "live"
        and raw["closing"] == "2027-01-31"
    )
    assert raw["location"] == "Cork, Dublin" and raw["hide_contact"] == 1
    assert raw["description_html"] == "<p>Line one</p><p>Line &lt;two&gt;</p>"
    assert bs.d1_row_to_raw(r | {"description": "<div>Imported <strong>HTML</strong></div>"}, "ie")["description_html"].startswith("<div>")
    assert raw["url"] == f"https://{bs.EDITIONS['ie']['domain']}/ie/jobs/{raw['id']}/"
    ds = bs.d1_dataset(
        [r],
        "ie",
        {"about": "x", "jobs": [{"id": "snapshot"}], "stats": {}},
        "2026-12-04",
    )
    assert (
        ds["live_source"] == "d1"
        and ds["fetched"] == "2026-12-04"
        and "stats" not in ds
    )
    assert [j["id"] for j in ds["jobs"]] == [
        raw["id"]
    ]  # the snapshot's jobs never come through
    with pytest.raises(ValueError):
        bs.d1_dataset([], "ie", {}, "2026-12-04")


def test_live_source_floor_zero_and_under_half_of_api_stats():
    assert "0 jobs" in bs.live_floor_problem("ie", 0, {"live_jobs": 105})
    assert "under 50%" in bs.live_floor_problem("ie", 52, {"live_jobs": 105})
    assert bs.live_floor_problem("ie", 53, {"live_jobs": 105}) == ""
    assert bs.live_floor_problem("uk", 10, None) == ""


def test_board_build_refuses_the_snapshot_and_a_short_live_read(tmp_path):
    site = REPO / ".tmp" / "test_rule_a_refuse"
    shutil.rmtree(site, ignore_errors=True)
    try:
        # the September snapshot as a board dataset: refused
        assert (
            bs.build(SRC, site, editions=["ie", "uk"], today=TODAY, board_site="ie")
            == 2
        )
        data = tmp_path / "live"
        write_live(data, n=10, closed=0)
        stats = {"ie": {"live_jobs": 105}, "uk": {"live_jobs": 81}}
        assert (
            bs.build(
                SRC,
                site,
                editions=["ie", "uk"],
                data_dir=data,
                today=TODAY,
                board_site="ie",
                stats=stats,
            )
            == 2
        )
        assert not (site / bs.OK_MARKER).exists()
    finally:
        shutil.rmtree(site, ignore_errors=True)


def test_built_jobs_json_holds_no_closed_job(live_board):
    for ed in ("ie", "uk"):
        d = json.loads(
            (live_board / ed / "data" / "jobs.json").read_text(encoding="utf-8")
        )
        assert d["today"] == TODAY.isoformat() and d["jobs"]
        assert [
            j["id"]
            for j in d["jobs"]
            if j.get("closing") and j["closing"] < TODAY.isoformat()
        ] == []


def test_no_shipped_html_or_json_file_holds_a_closed_job(live_board):
    """Grep-style scan of the whole dist: JSON files, JSON blocks in HTML and data-closing attributes."""
    assert bs.closed_jobs_in_tree(live_board, TODAY) == []
    closed_ids = {
        r["id"].split(":", 2)[2]
        for ed in ("ie", "uk")
        for r in d1_rows(ed)
        if r["closing_at"] < TODAY.isoformat()
    }
    for f in list(live_board.rglob("*.json")) + list(live_board.rglob("*.html")):
        text = f.read_text(encoding="utf-8", errors="replace")
        for jid in closed_ids:
            assert (
                f'"id":"{jid}"' not in text.replace(" ", "")
                and f"/jobs/{jid}/" not in text
            ), (f, jid)


def test_dist_scan_catches_a_closed_job(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "jobs.json").write_text(
        json.dumps({"jobs": [{"id": "1", "title": "T", "closing": "2026-11-01"}]}),
        encoding="utf-8",
    )
    (tmp_path / "b.html").write_text(
        '<script type="application/json" id="gj-data">{"jobs":[{"id":"2","title":"U","closing":"2026-12-03"}]}</script>'
        '<article data-closing="2026-10-01"></article>',
        encoding="utf-8",
    )
    found = bs.closed_jobs_in_tree(tmp_path, TODAY)
    assert len(found) == 3, found
    (tmp_path / "c.json").write_text(
        json.dumps({"jobs": [{"id": "3", "title": "V", "closing": "2026-12-04"}]}),
        encoding="utf-8",
    )
    assert (
        len(bs.closed_jobs_in_tree(tmp_path, TODAY)) == 3
    )  # the closing day itself is live


ECIU = ["Energy & Climate Intelligence Unit", "Energy and Climate Intelligence Unit", "ECIU", "Energy & Climate Intelligence Unit (ECIU)"]


@pytest.mark.parametrize("ed", ["ie", "uk"])
@pytest.mark.parametrize("name", ECIU)
def test_eciu_staff_posted_job_gets_the_client_logo_in_the_build(ed, name):
    """Client logo (Rashieda Ely, 4 Dec): a live D1 row typed in admin "Post a job" with this employer resolves to
    Logo_eciu.jpg on the static board too (same map as the Worker: name_norm)."""
    row = d1_rows(ed, 1, 0)[0] | {"id": f"{ed}:gj:00000000-0000-4000-8000-000000000000", "employer": name}
    raw = bs.d1_row_to_raw(row, ed)
    assert bs.logo_lookup(bs.logo_maps(SRC, ed), raw["id"], raw["employer"])[0] == "Logo_eciu.jpg"


def test_board_serves_its_build_id_marker(live_board):
    """Operator 4 Dec race fix: /gj-build.txt carries the id release.py waits for after the Pages deploy."""
    assert (live_board / bs.BUILD_ID_FILE).read_text(encoding="utf-8").strip() == BUILD_ID


@pytest.mark.parametrize("board,other", [("ie", "uk"), ("uk", "ie")])
def test_board_sitemaps_list_only_their_own_board(tmp_path, board, other):
    # F28: each board host served the other board's pages in its sitemap under its own host
    data = REPO / ".tmp" / f"test_f28_data_{board}"
    site = REPO / ".tmp" / f"test_f28_board_{board}"
    shutil.rmtree(data, ignore_errors=True)
    shutil.rmtree(site, ignore_errors=True)
    write_live(data)
    base = "https://board.example/"
    try:
        assert (
            bs.build(
                SRC,
                site,
                editions=["ie", "uk"],
                data_dir=data,
                today=TODAY,
                board_site=board,
                site_base=base,
                build_id=BUILD_ID,
            )
            == 0
        )
        for name in ("sitemap.xml", "sitemap-jobs.xml"):
            xml = (site / name).read_text(encoding="utf-8")
            assert xml.count(f"<loc>{base}{board}/") > 0, name
            assert xml.count(f"<loc>{base}{other}/") == 0, name
            assert xml.count("<loc>") == xml.count(f"<loc>{base}{board}/"), name
    finally:
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(site, ignore_errors=True)
