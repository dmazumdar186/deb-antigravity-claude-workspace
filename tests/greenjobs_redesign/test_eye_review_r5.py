"""pytest: eye review r5 (2026-11-21) fixes on the static side and in the staging seed.

description: R5-2 the staging seed writes the featured flag into job_flags (idempotent, never over a console flag) and
  both seed gates accept it; R5-3 banner targets: employer search only while that employer has live roles, else the
  advertiser's own site, never the retired board, never plain http; R5-4 employer-only tiles + visible ad label;
  R5-6 the home "latest" strip is newest first; R5-9 the hero count and its sentence wrap as one item; R5-10 an
  oversized banner PNG ships re-encoded (same pixels, < 64 KB) while the source keeps its captured sha256.
  Worker side: platform/eye_review_r5.test.mjs (runs against the staging seed).
inputs: none (offline)
outputs: pass/fail
Run: python3 -m pytest -q tests/greenjobs_redesign/test_eye_review_r5.py
"""

from __future__ import annotations

import json
import re
from html import unescape
from urllib.parse import quote
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "deploy"))
import build_site as bs  # noqa: E402
import staging_seed as ss  # noqa: E402

BRAND = json.loads((SRC / "data" / "brand_live.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def seed():
    out = REPO / ".tmp" / "test_eye_r5_seed"
    shutil.rmtree(out, ignore_errors=True)
    ss.prepare("staging", date(2026, 11, 20), out)
    yield out
    shutil.rmtree(out, ignore_errors=True)


def _db(sql: str) -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        c.executescript(m.read_text(encoding="utf-8"))
    c.executescript(sql)
    c.executescript(sql)  # idempotent
    return c


def test_seed_carries_featured_into_job_flags(seed):
    sql = (seed / "seed.sql").read_text(encoding="utf-8")
    ss.assert_seed_safe(sql)
    import release  # noqa: PLC0415

    release.assert_seed_safe(sql)
    c = _db(sql)
    for ed in ("ie", "uk"):
        raw = json.loads((seed / "data" / f"{ed}.json").read_text(encoding="utf-8"))
        data = bs.normalise(
            raw, ed, SRC, SRC / "assets" / "logos", date(2026, 11, 20), seed / "data"
        )
        want = {ss.d1_id(ed, j["id"])[0] for j in data["jobs"] if j["featured"]}
        got = {
            r[0]
            for r in c.execute(
                "SELECT job_id FROM job_flags WHERE featured = 1 AND job_id LIKE ?",
                (f"{ed}:%",),
            )
        }
        assert want and got == want, ed
    # a console (staff) flag is never overridden by a seed re-run
    jid = next(iter(want))
    c.execute(
        "UPDATE job_flags SET featured = 0, source = 'console' WHERE job_id = ?", (jid,)
    )
    c.executescript(sql)
    assert c.execute(
        "SELECT featured, source FROM job_flags WHERE job_id = ?", (jid,)
    ).fetchone() == (0, "console")


def test_banner_target_rule():
    b = next(
        x
        for x in BRAND["sites"]["uk"]["banners"]["featured"]
        if x["alt"] == "Thomson Environmental Consultants"
    )
    parts = bs.banner_slot_parts(BRAND, "uk", "/")
    none = bs.resolve_ad_hrefs(parts, set())
    some = bs.resolve_ad_hrefs(
        parts, {bs.name_norm("Thomson Environmental Consultants Ltd")}
    )
    html_none = none["banner_top"] + none["banner_fea"]
    html_some = some["banner_top"] + some["banner_fea"]
    img = f'src="/assets/banners/{b["file"]}"'
    a = lambda h: re.search(
        r'href="([^"]+)"[^>]*>' + re.escape("<img " + img), h
    ).group(
        1
    )  # noqa: E731
    q = "/uk/jobs/index.html?q=Thomson%20Environmental%20Consultants"
    search = f"/go/ad/{b['id']}?to=" + quote(q, safe="")
    # operator 3 Dec 2026: the Featured Employers tile stays on GreenJobs (the board's search), live roles or not;
    # B5.5 item 3: counted through the Worker's /go/ad redirect
    assert unescape(a(none["banner_fea"])) == search
    assert unescape(a(some["banner_fea"])) == search
    # B5.5 decision C (Keith 3 Dec): the leaderboards link to the advertiser's GreenJobs company page, never off-site
    tops = re.findall(r'href="([^"]+)"[^>]*><img src="/assets/banners/[^"]+" alt="Thomson Environmental Consultants"', none["banner_top"] + none["banner_fea"].split("ads__tiles")[0])
    assert tops and all(unescape(h).endswith("?to=" + quote("/uk/employers/thomson-environmental-consultants/", safe="")) for h in tops), tops
    for h in (html_none, html_some):
        assert "__GJ_AD_HREF_" not in h and 'href="http://' not in h
        assert '<p class="ads__lbl">Advertisement</p>' in h
        tiles = h[h.index("ads__tiles") :]
        tiles = tiles[: tiles.index("</div>")]
        assert not re.search(r'alt="(Facebook|X|LinkedIn|CV Writers)"', tiles)
        for href in re.findall(r'class="ad [^"]+" href="([^"]+)"', h):
            assert not bs.is_old_platform_url(href) and "/browse-jobs/" not in href
    # every employer advertiser has its own site on file, so "no roles" never falls back to a non-advertiser page
    for ed in ("ie", "uk"):
        for slot in ("top", "responsive", "featured"):
            for x in BRAND["sites"][ed]["banners"][slot]:
                if x.get("href_rule") == "employer_search":
                    site = (
                        BRAND["advertisers"][ed].get(bs.name_norm(x["alt"])) or {}
                    ).get("website", "")
                    assert site.startswith("https://"), (ed, x["alt"])


def test_home_latest_newest_first_and_hero_pill():
    out = REPO / ".tmp" / "test_eye_r5_site"
    assert bs.build(SRC, out, editions=["ie", "uk"]) == 0
    home = (out / "uk" / "index.html").read_text(encoding="utf-8")
    raw = json.loads((SRC / "data" / "uk.json").read_text(encoding="utf-8"))
    jobs = bs.normalise(raw, "uk", SRC, SRC / "assets" / "logos")["jobs"]
    newest = sorted(jobs, key=lambda j: (j["posted"], j["title"]), reverse=True)[:8]
    hrefs = re.findall(
        r'href="jobs/([^/"]+)/index\.html"', home[home.index("latest") :]
    )
    assert [j["id"] for j in newest] == list(dict.fromkeys(hrefs))[:8]
    assert re.search(
        r'<p class="hero__eyebrow"><i class="dot" aria-hidden="true"></i><span class="hero__eyebrow-t"><span data-live="n_jobs"',
        home,
    )
    big = out / "assets" / "banners" / "BANNER_fea_22545.png"
    assert big.stat().st_size < bs.BANNER_MAX_BYTES
    from PIL import Image  # noqa: PLC0415

    with Image.open(big) as a, Image.open(SRC / "assets" / "banners" / big.name) as b:
        assert a.size == b.size and list(a.convert("RGB").getdata()) == list(
            b.convert("RGB").getdata()
        )
