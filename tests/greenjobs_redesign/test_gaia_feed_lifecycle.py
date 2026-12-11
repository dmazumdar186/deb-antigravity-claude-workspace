"""Offline lifecycle tests: a Gaia feed may close jobs only when it is the complete catalogue.

Covers requirements 1 and 2 of the 2026-12-11 brief: full_feed is derived from the fetch result, a
partial or unmarked feed sends full_feed false and close_missing false, and nothing is closed.

Run: python3 -m pytest tests/greenjobs_redesign/test_gaia_feed_lifecycle.py -q
No network, no keys, no Jev (use_jev=False). The Gaia URL is never contacted: every fetch is a fake.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(PKG))
import gaia_d1_sync as gd1  # noqa: E402
import gaia_feed_sync as gfs  # noqa: E402
import job_classifier as jc  # noqa: E402

SNAP = (
    ROOT
    / "tests"
    / "greenjobs_redesign"
    / "fixtures"
    / "gaia_eval"
    / "gaia_snapshot_2026-11-20.json"
)
TODAY = date(2026, 11, 7)


def _tax():
    return jc.load_taxonomy(jc.TAXONOMY_PATH)


# ---------------------------------------------------------------- req 2: a page with no pagination headers is not a full catalogue


def test_headerless_response_fails_loud_instead_of_reading_as_complete():
    """A response without X-WP-Total / X-WP-TotalPages cannot prove it is the whole catalogue."""

    def get(url):
        return [{"id": 1}, {"id": 2}], {}

    with pytest.raises(gfs.GateError):
        gfs.fetch_paged(get, "jobs", {}, sleep_s=0)


# ---------------------------------------------------------------- req 1: full_feed comes from the fetch result


def _wp_get(jobs_pages: dict[int, list[dict]], total: int, pages: int):
    tax = {"job_location": [], "job_category": [], "job_type": [], "job_sector": []}

    def get(url):
        q = url.split("?", 1)[1] if "?" in url else ""
        path = url.split("/wp/v2/", 1)[1].split("?", 1)[0]
        page = int(
            dict(p.split("=", 1) for p in q.split("&") if "=" in p).get("page", "1")
        )
        if path == "jobs":
            return jobs_pages[page], {
                "x-wp-total": str(total),
                "x-wp-totalpages": str(pages),
            }
        # each collection reports its own total: a taxonomy list is never paged with the jobs' header
        return tax[path], {"x-wp-total": str(len(tax[path])), "x-wp-totalpages": "1"}

    return get


def test_fetch_live_marks_a_complete_fetch_as_complete():
    page1 = [
        {"id": i, "status": "publish", "title": {"rendered": "t"}} for i in range(1, 3)
    ]
    snap = gfs.fetch_live(get=_wp_get({1: page1}, total=2, pages=1), sleep_s=0)
    assert snap.get("complete") is True


def test_offline_snapshot_without_completeness_marker_is_partial():
    """The committed fixture predates the marker: it must not be trusted as the whole catalogue."""
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    assert "complete" not in snap


def test_run_writes_full_feed_false_for_unmarked_snapshot(tmp_path):
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    gfs.run(snap, [], tmp_path, use_jev=False)
    feed = json.loads((tmp_path / "feed.json").read_text(encoding="utf-8"))
    assert feed.get("full_feed") is False


def test_run_writes_full_feed_true_only_for_complete_snapshot(tmp_path):
    snap = json.loads(SNAP.read_text(encoding="utf-8"))
    snap["complete"] = True
    gfs.run(snap, [], tmp_path, use_jev=False)
    feed = json.loads((tmp_path / "feed.json").read_text(encoding="utf-8"))
    assert feed.get("full_feed") is True


def test_batches_send_full_feed_false_and_close_nothing_for_partial_feed():
    feed = {"source": "gaiatalent.com", "full_feed": False, "jobs": []}
    b = gd1.build_batches(feed, tax=_tax(), today=TODAY)
    for site in ("ie", "uk"):
        assert b[site]["full_feed"] is False, site
        assert b[site]["close_missing"] is False, site


def test_batches_treat_a_feed_without_the_flag_as_partial():
    feed = {"source": "gaiatalent.com", "jobs": []}
    b = gd1.build_batches(feed, tax=_tax(), today=TODAY)
    assert b["ie"]["full_feed"] is False and b["ie"]["close_missing"] is False


def test_batches_keep_full_feed_for_a_complete_feed_control():
    feed = {"source": "gaiatalent.com", "full_feed": True, "jobs": []}
    b = gd1.build_batches(feed, tax=_tax(), today=TODAY)
    assert b["ie"]["full_feed"] is True and b["ie"]["close_missing"] is True
