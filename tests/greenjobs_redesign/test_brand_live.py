"""pytest: GAP 4 / 5 / 7 on the static boards (USER_IMPACT_DIFF 2026-11-21; operator ruling: the job posters' logos and
banners stay on, exactly as on the live sites).

description: the captured manifest (src/data/brand_live.json) is complete and hash-true; a static build ships every
  captured logo and banner; no job card or job page shows a monogram when the live boards had a logo for that job or
  employer, and every logo carries the employer's name as alt text; every banner slot renders on every page with its
  image, its click-through and rel="sponsored noopener"; featured adverts sort first with a Featured tag; the importer
  carries FeaturedAdvert (else the live flag) into job_flags. Worker side: platform/brand_featured.test.mjs.
inputs: none (offline)
outputs: pass/fail
Run: python3 -m pytest -q tests/greenjobs_redesign/test_brand_live.py
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
from datetime import date
from html import unescape
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
sys.path.insert(0, str(CODE))
import build_site as bs  # noqa: E402
import strategies_import as si  # noqa: E402

BRAND = json.loads((SRC / "data" / "brand_live.json").read_text(encoding="utf-8"))
TODAY = date(2026, 11, 21)


@pytest.fixture(scope="module")
def site():
    out = REPO / ".tmp" / "test_brand_live_site"
    shutil.rmtree(out, ignore_errors=True)
    assert bs.build(SRC, out, editions=["ie", "uk"]) == 0  # the snapshot's own date (its jobs are live then)
    yield out
    shutil.rmtree(out, ignore_errors=True)


def test_manifest_complete_and_hash_true():
    assert BRAND["files"], "nothing captured"
    for rel, meta in BRAND["files"].items():
        data = (SRC / rel).read_bytes()
        assert hashlib.sha256(data).hexdigest() == meta["sha256"], rel
        assert meta["w"] > 0 and meta["h"] > 0, rel
        # captured from the live boards, or (4 Dec, the Strategies host unreachable) from the employer's own site
        assert re.match(
            r"^https://www\.greenjobs\.(ie|co\.uk)/jobboard/public/510[45]/(clientlogos|banners)/",
            meta["source"],
        ) or (meta.get("page") and meta["source"].startswith("https://") and rel.startswith("assets/logos/Logo_")) or (
            # 4 Dec: a client logo sent by email (Rashieda Ely), the original file's sha256 kept
            meta["source"].startswith("client email, ") and re.fullmatch(r"[0-9a-f]{64}", meta["original"]["sha256"])
        ), rel
    for ed in ("ie", "uk"):
        s = BRAND["sites"][ed]
        assert len(s["jobs"]) == s["live_jobs"], f"{ed}: every live job captured"
        assert (
            sum(j["featured"] for j in s["jobs"].values()) == s["featured_total"]
        ), f"{ed}: featured count = /featured-jobs/"
        for j in s["jobs"].values():
            if j["logo"]:
                assert f"assets/logos/{j['logo']}" in BRAND["files"]
        for slot in ("top", "responsive", "featured"):
            for b in s["banners"][slot]:
                assert f"assets/banners/{b['file']}" in BRAND["files"]
                assert b["alt"] and b["href"] and b["href_live"], b
    assert not BRAND["unfetched"], BRAND["unfetched"]


def test_logo_lookup_by_job_then_employer():
    jid, job = next(
        (k, v) for k, v in BRAND["sites"]["uk"]["jobs"].items() if v["logo"]
    )
    assert bs.brand_logo(BRAND, "uk", jid, "anything")[0] == job["logo"]
    emp = next(iter(BRAND["sites"]["uk"]["employers"].values()))
    file, w, h = bs.brand_logo(BRAND, "uk", "no-such-job", emp["name"].upper() + " Ltd")
    assert file == emp["logo"] and w > 0 and h > 0
    assert bs.brand_logo(BRAND, "uk", "no-such-job", "Nobody Of Note") == ("", 0, 0)
    for ed in ("ie", "uk"):
        for norm, e in BRAND["sites"][ed]["employers"].items():
            assert bs.name_norm(e["name"]) == si.name_norm(e["name"]) == norm


def test_build_ships_every_captured_file(site):
    for rel in BRAND["files"]:
        if rel.startswith(("assets/logos/clients/",)):
            continue
        assert (site / rel).is_file(), rel


def _articles(html: str) -> list[str]:
    return re.findall(
        r'<article class="(?:row|role)[^"]*"[^>]*>.*?</article>', html, re.S
    )


def test_no_monogram_when_a_logo_exists_and_alt_is_the_employer(site):
    seen = 0
    for ed in ("ie", "uk"):
        data = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))
        emps_with_logo = {
            bs.name_norm(e["name"]) for e in BRAND["sites"][ed]["employers"].values()
        }
        for page in [
            site / ed / "index.html",
            *sorted((site / ed / "jobs").glob("*/index.html")),
        ]:
            html = page.read_text(encoding="utf-8")
            for art in _articles(html):
                who = re.search(
                    r'<span class="row__emp">(.*?)<span class="row__pair">(.*?)<span class="row__sep"',
                    art,
                    re.S,
                )
                imgs = re.findall(r'<img class="role__logo" [^>]*>', art)
                for img in imgs:
                    alt = re.search(r'alt="([^"]*)"', img).group(1)
                    assert alt, f"{page}: empty alt on a job-card logo"
                    seen += 1
                if "role__logo--t" in art:
                    emp = (
                        unescape(
                            re.sub(r"<[^>]+>", "", who.group(1) + who.group(2))
                        ).strip()
                        if who
                        else ""
                    )
                    assert (
                        bs.name_norm(emp) not in emps_with_logo
                    ), f"{page}: monogram for {emp}, who has a live logo"
            m = re.search(r'<(?:img|div) class="job__logo[^"]*"[^>]*>', html)
            if m and page.parent.name != "jobs":
                jid = page.parent.name
                if (BRAND["sites"][ed]["jobs"].get(jid) or {}).get("logo"):
                    assert m.group(0).startswith(
                        "<img"
                    ), f"{page}: monogram on a job page with a live logo"
                    assert re.search(
                        r'alt="[^"]+"', m.group(0)
                    ), f"{page}: job logo alt"
        assert data["jobs"]
    assert seen > 20


def test_every_banner_slot_renders_with_its_link(site):
    for ed in ("ie", "uk"):
        pages = [
            site / ed / "index.html",
            site / ed / "jobs" / "index.html",
            site / ed / "employers" / "index.html",
        ]
        pages += sorted((site / ed / "jobs").glob("*/index.html"))[:3]
        raw = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))
        live = {
            bs.name_norm(j["employer"])
            for j in bs.normalise(raw, ed, SRC, SRC / "assets" / "logos")["jobs"]
        }
        for page in pages:
            html = page.read_text(encoding="utf-8")
            assert "__GJ_AD_HREF_" not in html
            for slot in ("top", "responsive", "featured"):
                for b in BRAND["sites"][ed]["banners"][slot]:
                    img = f'assets/banners/{b["file"]}" alt="{bs.esc(b["alt"])}" width="{b["w"]}" height="{b["h"]}"'
                    if slot == "featured" and not bs.is_employer_ad(b):
                        continue  # eye r5 R5-4: social / CV-writing tiles are not "Featured employers"
                    assert img in html, f"{page}: {slot} {b['id']}"
                    a = html[html.rfind("<a ", 0, html.index(img)) : html.index(img)]
                    assert 'rel="sponsored noopener"' in a
                    href = unescape(re.search(r'href="([^"]+)"', a).group(1))
                    t = bs.banner_targets(
                        {
                            **b,
                            "website": ((BRAND.get("advertisers") or {}).get(ed) or {})
                            .get(bs.name_norm(b["alt"]), {})
                            .get("website", ""),
                        },
                        ed,
                        "",
                    )
                    # operator 3 Dec 2026: a Featured Employers tile stays on GreenJobs (the board's employer search),
                    # live roles or not; never the employer's own site
                    if slot == "featured":
                        assert href.endswith(f"{ed}/jobs/index.html?q=" + bs.quote(b["alt"])), (b["alt"], href)
                        assert not href.startswith(("https://", "http://")), href
                    # eye r5 R5-3: the employer's search only while it has live roles, else the advertiser's own site
                    elif (
                        b["href_rule"] == "employer_search"
                        and bs.name_norm(b["alt"]) in live
                    ):
                        assert href.endswith(
                            f"{ed}/jobs/index.html?q=" + bs.quote(b["alt"])
                        ), href
                    else:
                        assert href == t["away"] and href.startswith("https://"), (
                            b["alt"],
                            href,
                        )
                    assert not bs.is_old_platform_url(href) and "adredirect" not in href


def test_featured_first_with_tag():
    for ed in ("ie", "uk"):
        raw = json.loads((SRC / "data" / f"{ed}.json").read_text(encoding="utf-8"))
        data = bs.normalise(raw, ed, SRC, SRC / "assets" / "logos")
        flags = [j["featured"] for j in data["jobs"]]
        assert flags == sorted(flags, reverse=True), f"{ed}: featured first"
        for j in data["jobs"]:
            live = bs.brand_featured(BRAND, ed, j["id"])
            if live is not None:
                assert j["featured"] is live
            card = bs.role_card(j, "../", "jobs/", TODAY)
            assert ("tag--feat" in card) is j["featured"]
            assert ("tag--feat" in bs.home_row(j, "../", "jobs/", TODAY)) is j[
                "featured"
            ]
            assert bs.slim(j, False).get("featured", False) is j["featured"]


def test_import_carries_featured_into_job_flags():
    c = sqlite3.connect(":memory:")
    c.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((D1 / "migrations").glob("*.sql")):
        c.executescript("BEGIN;\n" + m.read_text(encoding="utf-8") + "\nCOMMIT;")
    t3 = si.load_named(D1 / "upserts_0003.sql")  # what the importer renders
    assert "job_flags_upsert" in t3
    c.execute(
        "INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('uk:strat:e1','uk','strategies','e1','A','a','t','t')"
    )
    c.execute(
        """INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, description, status, created_by, created_at, updated_at)
                 VALUES ('uk:strat:1','uk','strategies','1','uk:strat:e1','Ecologist','Leeds','Lead habitat surveys across Yorkshire.','live','import','t','t')"""
    )
    sql = si.render(
        t3["job_flags_upsert"], ["uk:strat:1", 1, "import", "2026-11-21T00:00:00Z"]
    )
    c.executescript(sql)
    c.executescript(sql)  # idempotent
    assert c.execute("SELECT featured, source FROM job_flags").fetchall() == [
        (1, "import")
    ]
    # live fallback: a job the capture saw as featured
    fid = next(k for k, v in BRAND["sites"]["uk"]["jobs"].items() if v["featured"])
    pid = next(k for k, v in BRAND["sites"]["uk"]["jobs"].items() if not v["featured"])
    assert (
        si.live_featured("uk", fid) == 1
        and si.live_featured("uk", pid) == 0
        and si.live_featured("uk", "0") == 0
    )
    mapping = json.loads((CODE / "strategies_mapping.json").read_text(encoding="utf-8"))
    f = mapping["reports"]["jobs"]["fields"]["featured"]
    assert f["aliases"] == ["FeaturedAdvert"] and f["type"] == "bool"
    assert "FeaturedAdvert" not in mapping["reports"]["jobs"]["ignored_headers"]


# E23 / E24 end dates (Diana 26 Nov 10:45, CLIENT_ASKS_MINIMISED D13: "until the end of December 2027").
SCHEDULE = json.loads((SRC / "data" / "ad_schedule.json").read_text(encoding="utf-8"))
HOUSE = {
    "social_profile"
}  # the boards' own social-network banners/tiles: not paid, no end date


def test_every_paid_captured_banner_ends_2027_12_31_dublin():
    assert SCHEDULE["timezone"] == "Europe/Dublin"
    for ed in ("ie", "uk"):
        captured = {
            str(b["id"]): b
            for slot in ("top", "responsive", "featured")
            for b in BRAND["sites"][ed]["banners"][slot]
        }
        paid = {i for i, b in captured.items() if b["href_rule"] not in HOUSE}
        listed = SCHEDULE["ends"][ed]
        assert set(listed) == paid, (
            ed,
            set(listed) ^ paid,
        )  # every paid slot, nothing invented
        assert set(listed.values()) == {"2027-12-31"}
    assert bs.ad_end_instant("2027-12-31", "Europe/Dublin") == "2028-01-01T00:00:00Z"


def test_banner_shows_before_its_end_date_and_hides_after():
    brand = bs.load_brand(SRC)
    img = "BANNER_ban_10565.png"  # Mattinson Partnership, IE leaderboard (paid, ends 2027-12-31)
    house = "BANNER_ban_10473.gif"  # GreenJobs social banner (house ad, no end date)
    before = bs.banner_slots(brand, "ie", "", now="2027-12-31T23:59:59Z")
    after = bs.banner_slots(brand, "ie", "", now="2028-01-01T00:00:00Z")
    assert img in before["banner_top"] and img in before["banner_fea"]
    assert img not in after["banner_top"] + after["banner_fea"]
    assert (
        "Featured employers" not in after["banner_fea"]
    )  # every IE tile was paid: the heading goes with them
    # the house ad left in the pool is the visible one (not hidden) once the paid ad ahead of it ends
    a = after["banner_top"]
    tag = a[a.rfind("<a ", 0, a.index(house)) : a.index(house)]
    assert " hidden" not in tag
    phases = bs.banner_phases(brand, "ie", "/")
    assert [p["until"] for p in phases] == ["2028-01-01T00:00:00Z", ""]
    assert img in phases[0]["banner_top"] and img not in phases[1]["banner_top"]


def test_featured_tile_never_off_site():
    """Operator 3 Dec 2026: a Featured Employers tile with no live roles links to the board's employer search, not the
    employer's own website; the leaderboards keep the advertiser's site (paid ads)."""
    brand = {
        "sites": {"ie": {"banners": {
            "top": [{"id": "t1", "file": "x.png", "alt": "Acme Energy", "website": "https://acme.example/"}],
            "featured": [{"id": "f1", "file": "x.png", "alt": "Acme Energy", "website": "https://acme.example/", "href_rule": "employer_search"},
                         {"id": "f2", "file": "x.png", "alt": "Beta & Co", "website": "https://beta.example/"}],
        }}},
        "files": {"assets/banners/x.png": {"w": 120, "h": 60}},
    }
    out = bs.banner_slots(brand, "ie", "/", live_norms=frozenset())
    tiles = re.findall(r'<a class="ad ad--fea" href="([^"]+)"', out["banner_fea"])
    assert [unescape(h) for h in tiles] == ["/ie/jobs/index.html?q=Acme%20Energy", "/ie/jobs/index.html?q=Beta%20%26%20Co"]
    assert 'href="https://acme.example/"' in out["banner_top"]


LINKEDIN_GROUP = "https://www.linkedin.com/groups/2052280/"  # the live boards' own LinkedIn tile (brand_live.json)
LINKEDIN = "https://www.linkedin.com/company/365837"  # Rashieda, 11 Dec 2026: the footer links the company page


def test_footer_links_linkedin_on_both_editions(site):
    """GRE-10 (ticket 179), changed by Rashieda on 11 Dec 2026: the static footer links the GreenJobs LinkedIn company
    page on IE and UK, and no other LinkedIn URL (the group stays only as the boards' own tile). The Worker side: tests/greenjobs_redesign/platform/footer_linkedin.test.mjs."""
    for ed in ("ie", "uk"):
        tiles = [b["href"] for slot in BRAND["sites"][ed]["banners"].values() for b in slot
                 if b.get("href_rule") == "social_profile" and "linkedin.com" in b.get("href", "")]
        assert tiles == [LINKEDIN_GROUP], ed
        assert [u for u in bs.social_links(SRC, ed) if "linkedin" in u] == [LINKEDIN], ed
        for page in ("index.html", "employers/index.html", "jobs/index.html"):
            html = (site / ed / page).read_text(encoding="utf-8")
            social = re.search(r'<div class="ftr__social">(.*?)</div>', html, re.S)
            assert social, (ed, page)
            links = re.findall(r'href="([^"]+)"', social.group(1))
            assert [u for u in links if "linkedin" in u] == [LINKEDIN], (ed, page, links)
            assert 2 <= len(links) <= 4, (ed, page, links)


def test_employer_mailto_links_show_the_address_with_a_copy_button(site):
    """GRE-9 (ticket 178): "Request advertising rates" and "Email your job details" keep their mailto and show the
    address as text with a Copy button next to each; the copy runs from main.js (no inline script, CSP 'self')."""
    for ed in ("ie", "uk"):
        html = (site / ed / "employers" / "index.html").read_text(encoding="utf-8")
        groups = re.findall(r'<span class="mailcopy">(.*?</button>)</span>', html, re.S)
        kinds = [("rates" if "Advertising%20rates" in g else "details" if "Job%20posting" in g else "?") for g in groups]
        assert kinds.count("details") == 1 and kinds.count("rates") >= 2 and "?" not in kinds, (ed, kinds)
        for g in groups:
            to = re.search(r'href="mailto:([^"?]+)\?subject=', g).group(1)
            assert "@" in to, g
            assert f'<span class="mailcopy__to">{to}</span>' in g, g
            assert f'<button type="button" class="mailcopy__btn" data-copy="{to}">Copy email address</button>' in g, g
            # Rashieda 11 Dec 2026: a webmail route for Gmail / Google Workspace users, same address and subject.
            subj = re.search(r'href="mailto:[^"?]+\?subject=([^"]+)"', g).group(1)
            gm = f'href="https://mail.google.com/mail/?view=cm&amp;fs=1&amp;to={to}&amp;su={subj}" target="_blank" rel="noopener"'
            assert g.count(gm) == 1 and "Open in Gmail" in g, g
        assert "onclick" not in html and html.count("<script>") <= 1, ed  # CSP: the one hashed inline script only
    js = (site / "js" / "main.js").read_text(encoding="utf-8")
    assert "[data-copy]" in js and "clipboard" in js
    assert "Email address copied: " in js and "Could not copy. The address is " in js  # both outcomes are announced
    handler = js.split("[data-copy]")[1].split("else no();")[0]
    assert "blur" not in handler and "visibilitychange" not in handler and "setTimeout" not in handler  # no guessing whether a mail app opened
