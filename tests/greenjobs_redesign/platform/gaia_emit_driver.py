"""Test driver: run the real Gaia emitter path on synthetic WordPress pages and print the Worker payloads.

description: Drive gaia_feed_sync (fetch, run) and gaia_d1_sync (build_batches, api_payload) with a fake HTTP source.
inputs: argv[1] = mode: complete | headerless | offline_partial. No network, no env vars, no keys.
outputs: stdout = JSON {"ie": payload, "uk": payload} for POST /api/admin/import. Exit 1 when the emitter refuses.
         Work files go to a temporary directory. The Gaia URL is never contacted (every fetch is a fake).
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PKG = ROOT / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
FIXTURE = (
    ROOT
    / "tests"
    / "greenjobs_redesign"
    / "fixtures"
    / "gaia_eval"
    / "gaia_snapshot_2026-11-20.json"
)
sys.path.insert(0, str(PKG))
import gaia_d1_sync as gd1  # noqa: E402
import gaia_feed_sync as gfs  # noqa: E402
import job_classifier as jc  # noqa: E402

TODAY = date(2026, 11, 7)


def _vocab() -> dict:
    """Taxonomy vocabulary (public terms) taken from the committed eval fixture; no job data is read."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["taxonomies"]


def _row(i: int, ids: dict) -> dict:
    """One synthetic WordPress job row (the shape fetch_paged returns). Test data only."""
    return {
        "id": i,
        "date_gmt": "2026-11-01T09:00:00",
        "modified_gmt": "2026-11-01T09:00:00",
        "slug": f"synthetic-job-{i}",
        "status": "publish",
        "link": f"https://example.invalid/jobs/synthetic-job-{i}",
        "title": {"rendered": f"Synthetic wind technician {i}"},
        "content": {
            "rendered": "<p>Synthetic role maintaining onshore wind turbines. Test data only.</p>"
        },
        "acf": {
            "hdt_jobs_overview": {
                "overview_salary": "",
                "overview_closing_date": "2026-12-31",
                "overview_start_date": "",
                "overview_ref": f"SYN-{i}",
            }
        },
        "job_location": [ids["job_location"]],
        "job_category": [ids["job_category"]],
        "job_type": [ids["job_type"]],
        "job_sector": [ids["job_sector"]],
    }


def _ids(vocab: dict) -> dict:
    return {
        t: vocab[t][0]["id"]
        for t in ("job_location", "job_category", "job_type", "job_sector")
    }


def _fake_get(
    rows_by_page: dict[int, list[dict]],
    total: int | None,
    pages: int | None,
    vocab: dict,
):
    """Fake WP GET. Taxonomy endpoints answer with the full vocabulary on one page."""

    def get(url: str):
        path = url.split("/wp/v2/", 1)[1].split("?", 1)[0]
        query = url.split("?", 1)[1] if "?" in url else ""
        params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        if path != "jobs":
            return vocab[path], (
                {"x-wp-total": str(len(vocab[path])), "x-wp-totalpages": "1"}
            )
        hdrs = {}
        if total is not None:
            hdrs["x-wp-total"] = str(total)
        if pages is not None:
            hdrs["x-wp-totalpages"] = str(pages)
        return rows_by_page[int(params.get("page", "1"))], hdrs

    return get


def main(mode: str) -> int:
    vocab = _vocab()
    ids = _ids(vocab)
    tax = jc.load_taxonomy(jc.TAXONOMY_PATH)
    jc.assert_canonical(tax)
    with tempfile.TemporaryDirectory() as work_dir:
        work = Path(work_dir)
        if mode == "complete":
            # Authoritative catalogue of 9 jobs over one page, headers present: job 10 is genuinely gone.
            rows = [_row(i, ids) for i in range(1, 10)]
            get = _fake_get({1: rows}, total=9, pages=1, vocab=vocab)
            snap = gfs.fetch_live(get=get, sleep_s=0)
            gfs.run(snap, [], work, use_jev=False)
        elif mode == "headerless":
            # The source returns page 1 only (6 of 10 jobs) with no pagination headers at all.
            rows = [_row(i, ids) for i in range(1, 7)]
            get = _fake_get({1: rows}, total=None, pages=None, vocab=vocab)
            snap = gfs.fetch_live(get=get, sleep_s=0)
            gfs.run(snap, [], work, use_jev=False)
        elif mode == "offline_partial":
            # An unmarked offline snapshot holding 6 of 10 jobs (the --offline path, no completeness marker).
            rows = [_row(i, ids) for i in range(1, 7)]
            snap = gfs.snapshot(rows, {t: vocab[t] for t in gfs.TAXONOMIES})
            gfs.run(snap, [], work, use_jev=False)
        else:
            print(f"unknown mode: {mode}", file=sys.stderr)
            return 2
        feed = json.loads((work / "feed.json").read_text(encoding="utf-8"))
        batches = gd1.build_batches(feed, tax=tax, today=TODAY)
        out = {s: gd1.api_payload(b) for s, b in batches.items()}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
    except gfs.GateError as exc:
        print(f"emitter refused: {exc}", file=sys.stderr)
        sys.exit(1)
