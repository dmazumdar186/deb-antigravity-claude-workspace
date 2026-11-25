"""
description: Offline tests for execution/lead_sourcing/fda_trigger_feed.py (openFDA mocked with a fixture).
inputs: tests/fixtures/openfda_510k_sample.json (fictional companies)
outputs: pytest results
"""

import csv
import datetime as dt
import importlib.util
import json
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "fda_trigger_feed", ROOT / "execution" / "lead_sourcing" / "fda_trigger_feed.py"
)
feed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(feed)
FIXTURE = json.loads(
    (ROOT / "tests" / "fixtures" / "openfda_510k_sample.json").read_text(
        encoding="utf-8"
    )
)


def fixture_fetch(url, cache_dir, refresh=False):
    skip = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["skip"][0])
    return FIXTURE if skip == 0 else {"meta": FIXTURE["meta"], "results": []}


def run(tmp_path, *extra, fetch=fixture_fetch):
    out = tmp_path / "feed.csv"
    rc = feed.main(
        [
            "--start",
            "2026-10-01",
            "--end",
            "2026-11-30",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path / "cache"),
            *extra,
        ],
        fetch=fetch,
    )
    rows = list(csv.DictReader(out.open(encoding="utf-8"))) if out.exists() else []
    return rc, rows, out


@pytest.mark.parametrize(
    "raw,key",
    [
        ("Brightwell Ortho, Inc.", "brightwell ortho"),
        ("BRIGHTWELL ORTHO INC", "brightwell ortho"),
        ("Quillfeather Diagnostics LLC", "quillfeather diagnostics"),
        ("The Tidewater Medical Company", "tidewater medical"),
        ("Acme & Sons Corp.", "acme and sons"),
        ("Kestrel Labs, L.L.C.", "kestrel labs"),
        ("Holdco Inc. dba Brightline", "holdco"),
        ("", ""),
    ],
)
def test_norm_name(raw, key):
    assert feed.norm_name(raw) == key


def test_norm_domain_and_stem():
    assert (
        feed.norm_domain("https://www.Brightwell-Ortho.com/about")
        == "brightwell-ortho.com"
    )
    assert feed.norm_domain("jane@quillfeather.co.uk") == "quillfeather.co.uk"
    assert feed.norm_domain("not a domain") == ""
    assert feed.domain_stem("brightwell-ortho.com") == "brightwellortho"
    assert feed.domain_stem("quillfeather.co.uk") == "quillfeather"


def test_feed_groups_dedupes_filters(tmp_path):
    rc, rows, _ = run(tmp_path)
    assert rc == 0
    by = {r["company_key"]: r for r in rows}
    assert set(by) == {
        "brightwell ortho",
        "quillfeather diagnostics",
        "tidewater medical",
    }  # DE applicant dropped
    b = by["brightwell ortho"]
    assert (
        b["clearance_count"] == "2" and b["k_numbers"] == "K269001; K269002"
    )  # duplicate K269001 collapsed
    assert (
        b["trigger_date"] == "2026-11-10" and b["trigger_quote"] == "Lumen Spinal Cage"
    )  # latest clearance
    assert b["trigger_url"].endswith("pmn.cfm?ID=K269001") and b["hq"] == "Fresno, CA"
    assert (
        b["finder_status"] == "" and b["verifier_status"] == ""
    )  # feed never pre-qualifies
    assert list(rows[0].keys())[:18] == feed.PACK_COLS


def test_window_and_state_filter(tmp_path):
    rc, rows, _ = run(tmp_path, "--state", "ma")
    assert rc == 0 and [r["company_key"] for r in rows] == ["quillfeather diagnostics"]
    out = tmp_path / "w.csv"
    feed.main(
        [
            "--start",
            "2026-11-01",
            "--end",
            "2026-11-30",
            "--out",
            str(out),
            "--cache-dir",
            str(tmp_path),
        ],
        fetch=fixture_fetch,
    )
    keys = [r["company_key"] for r in csv.DictReader(out.open(encoding="utf-8"))]
    b = [
        r
        for r in csv.DictReader(out.open(encoding="utf-8"))
        if r["company_key"] == "brightwell ortho"
    ][0]
    assert (
        "brightwell ortho" in keys and b["clearance_count"] == "1"
    )  # Oct clearance outside window dropped


def test_query_shape():
    url = feed.page_url(dt.date(2026, 10, 1), dt.date(2026, 10, 31), ["CA", "NY"], 1000)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert q["search"] == [
        "decision_date:[20261001 TO 20261031] AND country_code:US AND (state:CA state:NY)"
    ]
    assert (
        q["skip"] == ["1000"]
        and q["limit"] == ["1000"]
        and q["sort"] == ["k_number.exact:asc"]
    )


def test_rerun_idempotent(tmp_path):
    _, _, out = run(tmp_path)
    first = out.read_bytes()
    run(tmp_path)
    assert out.read_bytes() == first


def test_bad_args(tmp_path):
    assert (
        feed.main(["--start", "2026-12-01", "--end", "2026-11-01"], fetch=fixture_fetch)
        == 2
    )
    assert (
        feed.main(["--days", "30", "--state", "California"], fetch=fixture_fetch) == 2
    )
    assert feed.main([], fetch=fixture_fetch) == 2


def test_api_failure_fails_loud(tmp_path, capsys):
    def boom(url, cache_dir, refresh=False):
        raise RuntimeError("openFDA HTTP 500")

    rc, rows, out = run(tmp_path, fetch=boom)
    assert rc == 1 and not out.exists() and "FEED FAILED" in capsys.readouterr().err


def test_empty_window_is_empty_csv(tmp_path):
    def empty(url, cache_dir, refresh=False):
        return {"meta": {"results": {"total": 0}}, "results": []}

    rc, rows, out = run(tmp_path, fetch=empty)
    assert rc == 0 and out.exists() and rows == []


def test_short_pagination_fails_loud(tmp_path):
    def short(url, cache_dir, refresh=False):
        return {"meta": {"results": {"total": 2500}}, "results": FIXTURE["results"]}

    rc, _, _ = run(tmp_path, fetch=short)
    assert rc == 1


def test_skip_cap_splits_window():
    calls = []

    def fake(url, cache_dir, refresh=False):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        calls.append(q["search"][0])
        whole = "20260101 TO 20261231" in q["search"][0]
        return {"meta": {"results": {"total": 30000 if whole else 0}}, "results": []}

    feed.fetch_window(
        dt.date(2026, 1, 1), dt.date(2026, 12, 31), [], "/nonexistent", fetch=fake
    )
    assert (
        len(calls) == 3
        and "20260101 TO 20260702" in calls[1]
        and "20260703 TO 20261231" in calls[2]
    )


def test_fetch_json_cache_and_404(tmp_path, monkeypatch):
    hits = []

    def fake_get(url, timeout=30):
        hits.append(url)
        return 404, b'{"error": {"code": "NOT_FOUND", "message": "No matches found!"}}'

    monkeypatch.setattr(feed, "_http_get", fake_get)
    a = feed.fetch_json("https://api.fda.gov/x", str(tmp_path))
    b = feed.fetch_json("https://api.fda.gov/x", str(tmp_path))
    assert a["results"] == [] == b["results"] and len(hits) == 1


def test_fetch_json_bad_request_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(
        feed,
        "_http_get",
        lambda url, timeout=30: (400, b'{"error":{"code":"BAD_REQUEST"}}'),
    )
    with pytest.raises(RuntimeError):
        feed.fetch_json("https://api.fda.gov/y", str(tmp_path))


def test_join_name_domain_ambiguous(tmp_path, capsys):
    j = tmp_path / "contacts.csv"
    with j.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Company Name", "Email"])
        w.writerow(["Brightwell Ortho Inc", "pat@brightwellortho.example"])
        w.writerow(
            ["Quillfeather Diag", "sam@quillfeatherdiagnostics.example"]
        )  # name differs; domain stem matches
        w.writerow(["Tidewater Medical", "a@tidewater-one.example"])
        w.writerow(
            ["Tidewater Medical LLC", "b@tidewater-two.example"]
        )  # two domains -> ambiguous
    rc, rows, _ = run(tmp_path, "--join", str(j))
    by = {r["company_key"]: r for r in rows}
    assert rc == 0
    assert (
        by["brightwell ortho"]["join_match"] == "name"
        and by["brightwell ortho"]["url"] == "https://brightwellortho.example"
    )
    assert by["quillfeather diagnostics"]["join_match"] == "domain"
    assert (
        by["tidewater medical"]["join_match"] == "ambiguous"
        and by["tidewater medical"]["url"] == ""
    )
    out = capsys.readouterr().out
    assert (
        "matched_name=1" in out and "matched_domain=1" in out and "ambiguous=1" in out
    )


def test_join_without_usable_columns(tmp_path):
    j = tmp_path / "bad.csv"
    j.write_text("foo,bar\n1,2\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        run(tmp_path, "--join", str(j))
