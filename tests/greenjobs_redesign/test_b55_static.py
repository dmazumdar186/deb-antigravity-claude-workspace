"""B5.5 static-board tests: item 12 (the static export uses the Worker's live rule on the full instant) and items 3/5
(banner and tile clicks go through /go/ad and stay on GreenJobs).

description: unit tests for build_site.closing_instant / is_live_at / resolve_live_at, normalise() under LIVE_AT, and
  banner_targets / tile_targets.
inputs: none (pytest)
outputs: pass/fail
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)
import build_site as bs  # noqa: E402

SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"


def test_closing_instant_mirrors_live_js_inputs():
    assert bs.closing_instant("2026-12-02T12:00:00Z") == "2026-12-02T12:00:00Z"
    assert bs.closing_instant("2026-12-02T13:00:00+01:00") == "2026-12-02T12:00:00Z"
    assert bs.closing_instant("2026-12-02 23:59") == "2026-12-02T23:59:00Z"
    assert bs.closing_instant("02/12/2026") == "2026-12-02"
    assert bs.closing_instant("") == "" and bs.closing_instant(None) == ""


@pytest.mark.parametrize(
    "status,closing,at,live",
    [
        (
            "live",
            "2026-12-02T12:00:00Z",
            "2026-12-03T10:00:00Z",
            False,
        ),  # closed yesterday noon
        (
            "live",
            "2026-12-03T02:00:00Z",
            "2026-12-03T10:00:00Z",
            False,
        ),  # closed at 02:00 today (B5.3 S3)
        (
            "live",
            "2026-12-03",
            "2026-12-03T10:00:00Z",
            True,
        ),  # date-only: the whole closing day
        ("live", "", "2026-12-03T10:00:00Z", True),
        ("closed", "2027-01-01", "2026-12-03T10:00:00Z", False),
        (
            None,
            "2027-01-01T00:00:00Z",
            "2026-12-03T10:00:00Z",
            True,
        ),  # a dataset row without status is live
    ],
)
def test_is_live_at_is_live_js_isLive(status, closing, at, live):
    assert bs.is_live_at(status, closing, at) is live


def test_resolve_live_at():
    assert bs.resolve_live_at("") == ""
    assert bs.LIVE_AT_RE.match(bs.resolve_live_at("now"))
    assert bs.resolve_live_at("2026-12-03T10:00:00Z") == "2026-12-03T10:00:00Z"
    with pytest.raises(ValueError):
        bs.resolve_live_at("2026-12-03")


def _raw(jobs):
    return {"fetched": "2026-12-01", "jobs": jobs}


def _job(i, closing):
    return {
        "id": str(9000 + i),
        "title": f"Ecologist {i}",
        "url": f"https://example.org/{i}",
        "employer": "Acme",
        "location": "Cork",
        "closing": closing,
        "description_html": "<p>Survey work across Munster.</p>",
    }


def test_normalise_drops_jobs_closed_by_the_live_instant(monkeypatch):
    """The 2 Dec case: built with the dataset's fetched date (1 Dec) both jobs closing on 2 Dec were kept; with the
    live instant (3 Dec 10:00) they drop, exactly as the Worker 301s them, and a later closing stays.
    """
    raw = _raw(
        [
            _job(1, "2026-12-02T12:00:00Z"),
            _job(2, "02/12/2026"),
            _job(3, "2026-12-03T02:00:00Z"),
            _job(4, "2026-12-20"),
        ]
    )
    logos = SRC / "assets" / "logos"
    monkeypatch.setattr(bs, "LIVE_AT", "")
    kept = [
        j["id"] for j in bs.normalise(raw, "ie", SRC, logos, date(2026, 12, 1))["jobs"]
    ]
    assert {"9001", "9002", "9003", "9004"} <= set(kept), kept
    monkeypatch.setattr(bs, "LIVE_AT", "2026-12-03T10:00:00Z")
    data = bs.normalise(raw, "ie", SRC, logos, date(2026, 12, 1))
    assert [j["id"] for j in data["jobs"]] == ["9004"]
    assert sorted(c["id"] for c in data["closed"]) == ["9001", "9002", "9003"]
    assert (
        bs.check_dataset({**data, "jobs": []}) == []
    ), "an all-closed snapshot under --live-at is a valid empty set"
    monkeypatch.setattr(bs, "LIVE_AT", "")
    assert "no usable jobs after normalisation" in bs.check_dataset(
        {**data, "jobs": []}
    )


def test_banner_and_tile_targets_stay_on_greenjobs_through_go_ad():
    emp = {
        "id": "10565",
        "alt": "Mattinson Partnership",
        "href_rule": "employer_search",
        "website": "https://mattinson.example/",
    }
    social = {
        "id": "10473",
        "alt": "Join Our Social Media Network Banner",
        "href_rule": "social_profile",
        "href": "https://facebook.com/x",
    }
    t = bs.banner_targets(emp, "ie", "../")
    assert (
        t["search"]
        == t["away"]
        == "../go/ad/10565?to=" + quote("/ie/employers/mattinson-partnership/", safe="")
    )
    assert (
        bs.banner_targets(social, "ie", "/")["away"]
        == "/go/ad/10473?to=%2Fie%2Fjobs%2F"
    )
    tile = bs.tile_targets(emp, "uk", "/")
    assert tile["away"] == "/go/ad/10565?to=" + quote(
        "/uk/jobs/index.html?q=Mattinson%20Partnership", safe=""
    )
    assert (
        bs.go_ad({"id": "bad id/../x"}, "/ie/jobs/", "../") == "../ie/jobs/"
    ), "an unsafe ad id is not counted, still on-site"
    for b in (emp, social):
        for v in bs.banner_targets(b, "ie", "/").values():
            assert "http" not in v
