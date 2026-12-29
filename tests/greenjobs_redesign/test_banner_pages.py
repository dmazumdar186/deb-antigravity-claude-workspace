"""A banner click stays on GreenJobs (client, 3 Dec 2026, on the banners: "just GJ site").

description: Builds both boards from the committed snapshot and checks that no home-page (or other static page)
  banner links off the site, that every leaderboard has its own page on its board, and that page's links, canonical,
  hreflang and sitemap entries.
inputs: deliverables/greenjobs_redesign_2026-09-22/src (committed)
outputs: none (a throwaway build under .tmp, removed afterwards)
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from html import unescape
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"))
import build_site as bs  # noqa: E402

SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
BRAND = json.loads((SRC / "data" / "brand_live.json").read_text(encoding="utf-8"))
BASE = "https://example.test/"
PAGES = {
    "ie": {"mattinson-partnership", "join-our-social-media-network"},
    "uk": {"thomson-environmental-consultants", "mattinson-partnership", "cv-writers", "join-our-social-media-network"},
}


@pytest.fixture(scope="module")
def site():
    out = REPO / ".tmp" / "test_banner_pages_site"
    shutil.rmtree(out, ignore_errors=True)
    assert bs.build(SRC, out, editions=["ie", "uk"], site_base=BASE) == 0
    yield out
    shutil.rmtree(out, ignore_errors=True)


def ad_hrefs(html: str) -> list[str]:
    return [unescape(h) for h in re.findall(r'<a class="ad [^"]*" href="([^"]*)"', html)]


def main_of(html: str) -> str:
    return re.search(r"<main\b.*?</main>", html, re.S).group(0)


@pytest.mark.parametrize("ed", ["ie", "uk"])
def test_no_home_banner_leaves_the_site(site, ed):
    home = site / ed / "index.html"
    hrefs = ad_hrefs(home.read_text(encoding="utf-8"))
    banners = BRAND["sites"][ed]["banners"]
    assert len(hrefs) >= len(banners["top"]) + len(banners["responsive"])
    for href in hrefs:
        assert not re.match(r"(?i)[a-z][a-z0-9+.-]*:|//", href), href
        target = (home.parent / href.split("?")[0]).resolve()
        assert target.is_file() and target.is_relative_to((site / ed).resolve()), href


def test_no_static_page_banner_leaves_the_site(site):
    seen = 0
    for page in site.rglob("*.html"):
        for href in ad_hrefs(page.read_text(encoding="utf-8")):
            seen += 1
            assert not re.match(r"(?i)[a-z][a-z0-9+.-]*:|//", href), (page, href)
    assert seen > 100


@pytest.mark.parametrize("ed", ["ie", "uk"])
def test_every_leaderboard_has_its_page(site, ed):
    assert {p.name for p in (site / ed / "promoted").iterdir()} == PAGES[ed]
    for b in BRAND["sites"][ed]["banners"]["top"]:
        html = (site / ed / bs.banner_page_path(b)).read_text(encoding="utf-8")
        body = main_of(html)
        assert f"<h1>{bs.esc(bs.banner_name(b))}</h1>" in body
        img = re.search(r"<img [^>]*>", body).group(0)
        assert f'assets/banners/{b["file"]}"' in img and re.search(r'alt="[^"]+"', img)
        outside = re.findall(r'<a ([^>]*href="https?://[^>]*)>', body)
        assert outside, "the outside link sits on the page"
        for attrs in outside:
            assert re.fullmatch(r'href="https://[^"]+" rel="noopener"(?: style="[^"]*")?', attrs), attrs
        assert re.search(r'<a class="btn btn--lime" href="\.\./\.\./jobs/index\.html', body)


def test_outside_links_come_from_the_banner_data(site):
    def links(ed: str, slug: str) -> list[str]:
        body = main_of((site / ed / "promoted" / slug / "index.html").read_text(encoding="utf-8"))
        return [unescape(u) for u in re.findall(r'href="(https://[^"]+)"', body)]

    assert links("uk", "thomson-environmental-consultants") == ["https://www.thomsonec.com/"]
    assert links("uk", "cv-writers") == ["https://www.cv-writers.org.uk/aap.php?exec=Greenjobs&site=1"]
    for ed in ("ie", "uk"):
        tiles = [t["href"] for t in BRAND["sites"][ed]["banners"]["featured"] if t["href_rule"] == "social_profile"]
        assert links(ed, "join-our-social-media-network") == tiles


def test_canonical_hreflang_and_sitemap(site):
    sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
    for ed, slugs in PAGES.items():
        for slug in slugs:
            url = f"{BASE}{ed}/promoted/{slug}/index.html"
            html = (site / ed / "promoted" / slug / "index.html").read_text(encoding="utf-8")
            assert f'<link rel="canonical" href="{url}">' in html
            assert sitemap.count(f"<loc>{url}</loc>") == 1
            paired = slug in PAGES["ie"] & PAGES["uk"]
            assert ('hreflang="x-default"' in html) is paired, slug
            other = "uk" if ed == "ie" else "ie"
            switch = f'{other}/promoted/{slug}/index.html"' if paired else f'{other}/index.html"'
            assert f'href="../../../{switch} data-edswitch="{other}"' in html, slug


def test_ended_ad_loses_its_page_and_the_house_banner_keeps_it():
    brand = bs.load_brand(SRC)
    assert "promoted/mattinson-partnership/index.html" in bs.banner_pages(brand, "ie", "2027-12-31T23:59:59Z")
    assert list(bs.banner_pages(brand, "ie", "2028-01-01T00:00:00Z")) == ["promoted/join-our-social-media-network/index.html"]


def test_hostile_banner_data_is_escaped_and_never_a_script_link():
    b = {"id": "1", "file": "x.png", "alt": '"><script>x</script>', "href": "javascript:alert(1)", "w": 468, "h": 60}
    brand = {"sites": {"ie": {"banners": {"top": [b]}}}, "files": {"assets/banners/x.png": {"w": 468, "h": 60}}}
    got: dict = {}
    bs.banner_page(lambda *a, **kw: got.update(a[5]) or "", b, {"ed": "ie", "brand": brand}, bs.banner_page_path(b))
    assert "<script" not in "".join(got.values()) and got["links"] == ""
    assert bs.banner_page_path(b) == "promoted/script-x-script/index.html"
    assert "javascript:" not in bs.banner_slots(brand, "ie", "../")["banner_top"]
