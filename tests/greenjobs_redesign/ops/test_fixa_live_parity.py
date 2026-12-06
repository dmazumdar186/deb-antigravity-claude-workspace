"""pytest: live-board parity fixes E49 (CMS pages), E06 (HideContactDetails), E15 (company profile), P7 / U-A5b / U-J14b.

description: Offline. E49: ops/cms_pages.json holds the five live pages for both boards (source URL + fetch date),
  the parser keeps text only, bodies() escapes it, the footer links them, the built site has every page.
  E06: build_site.redact_contacts mirrors the Worker's redactContacts (same cases). E15: migration 0011 applies twice,
  the full import reads profile text from a profiles table or a Clients column, the gate passes on it, and the emitted
  upsert is guarded (no orphan, never overwrites a console edit). P7: /featured-jobs/, /latest-jobs/, /job-index/,
  JobResults.asp?lstVicinity= and the CMS URLs are in redirect_coverage.json, all served, and the Pages _redirects
  carries a path rule for each (Pages matches paths only).
inputs: none
outputs: pass / fail
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PKG = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG / "ops"))

import build_site as B  # noqa: E402
import cms_pages as CP  # noqa: E402
import redirects as R  # noqa: E402
import strategies_full_import as fi  # noqa: E402
import strategies_import as si  # noqa: E402

D1 = REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
SITE = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "site"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"


# ---------------------------------------------------------------- E49


def test_cms_store_has_every_page_with_source_and_date():
    store = json.loads(CP.STORE.read_text(encoding="utf-8"))
    assert store["fetched"] >= "2026-11-22"
    for ed, origin in CP.EDITIONS.items():
        for slug, (old, *_r) in CP.PAGES.items():
            page = store[ed][slug]
            assert page["source"] == origin + old
            assert CP.MIN_BLOCKS <= len(page["blocks"]) <= CP.MAX_BLOCKS, (ed, slug)
    # spot facts copied from the live text (www.greenjobs.ie / .co.uk, fetched 2026-11-22)
    about = " ".join(b["text"] for b in store["ie"]["about"]["blocks"])
    assert "Launched in 2008" in about
    assert any(b["t"] == "quote" and b.get("by") == "aecom.com" for b in store["uk"]["testimonials"]["blocks"])
    assert any(b["text"] == "What are Cookies?" for b in store["uk"]["cookies"]["blocks"])


def test_cms_parser_keeps_text_only_and_container_only():
    html_in = (
        '<div id="nav"><p>menu</p></div><div id="content" class="aboutus"><h1>About</h1><p>Hi <b>there</b>'
        '<script>x</script></p><ul><li>One</li></ul><div><p>nested</p></div></div><div id="right"><p>side</p></div>'
    )
    blocks = CP.parse(html_in)
    assert [b["t"] for b in blocks] == ["h1", "p", "li", "p"]
    assert blocks[1]["text"].startswith("Hi there")
    assert all("menu" not in b["text"] and "side" not in b["text"] for b in blocks)


def test_cms_render_escapes_and_links_email():
    out = CP.render_blocks([{"t": "p", "text": "<img src=x onerror=alert(1)> mail info@greenjobs.ie"}, {"t": "li", "text": "a"}])
    assert "<img" not in out and "&lt;img" in out
    assert '<a href="mailto:info@greenjobs.ie">' in out
    assert out.endswith("</ul>")


def test_cms_capture_is_polite_and_bounded(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(CP.time, "sleep", lambda s: slept.append(s))
    page = '<div id="content"><h1>T</h1><p>a</p><p>b</p></div>'
    out = CP.capture(["ie"], fetch=lambda url: page, today="2026-11-22")
    assert len(out["ie"]) == len(CP.PAGES)
    assert slept and all(s >= 5 for s in slept) and len(slept) == len(CP.PAGES) - 1
    try:
        CP.capture(["ie"], fetch=lambda url: "<html></html>", delay=0)
    except SystemExit as e:
        assert "floor" in str(e)
    else:
        raise AssertionError("an empty parse must fail loud")


def test_cms_pages_built_and_linked_in_every_footer():
    assert "{{legal_links}}" in (SRC / "templates" / "_shell.html").read_text(encoding="utf-8")
    for ed in ("ie", "uk"):
        for slug in CP.PAGES:
            f = SITE / ed / slug / "index.html"
            assert f.is_file(), f
        home = (SITE / ed / "index.html").read_text(encoding="utf-8")
        for slug in CP.PAGES:
            assert f'href="{slug}/index.html"' in home or f'href="../{ed}/{slug}/index.html"' in home, (ed, slug)
        priv = (SITE / ed / "privacy" / "index.html").read_text(encoding="utf-8")
        assert "<h1>Privacy policy</h1>" in priv and "information we collect" in priv.lower()


# ---------------------------------------------------------------- E06


def test_redact_contacts_matches_worker_cases():
    text = ("<p>Contact Jane on 087 123 4567 or +44 20 7946 0958, email jane.doe@acme.example.com. Salary 30000 - 40000, "
            'start 2026-12-01.</p><p><a href="mailto:x@y.ie">Email us</a> <a href="tel:+35312345678">Call</a></p><p>Founded 2008, 2019-2024.</p>')
    out = B.redact_contacts(text)
    for gone in ("087 123 4567", "+44 20 7946 0958", "jane.doe@acme.example.com", "mailto:", "tel:", "Email us"):
        assert gone not in out, gone
    for kept in ("30000 - 40000", "2026-12-01", "Founded 2008, 2019-2024."):
        assert kept in out, kept
    js = (PKG / "platform_worker" / "src" / "render" / "sanitise.js").read_text(encoding="utf-8")
    assert f"'{B.CONTACT_WITHHELD}'" in js  # the same wording on both renderers


# ---------------------------------------------------------------- E15


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.isolation_level = None
    c.executescript((D1 / "schema.sql").read_text(encoding="utf-8"))
    mig = (D1 / "migrations" / "0011_employer_profiles.sql").read_text(encoding="utf-8")
    c.executescript(mig)
    c.executescript(mig)  # idempotent
    return c


def _table(name: str, cols: list[str], rows: list[list[str]]) -> fi.Table:
    return fi.Table(name=name, columns=cols, rows=rows)


def test_full_import_company_profiles_table_and_clients_column():
    fmap = fi.load_full_mapping(fi.DEFAULT_FULL_MAPPING)
    tables = {
        fi.tkey("ClientProfiles"): _table("ClientProfiles", ["ProfilePK", "ClientFK", "ProfileText"], [["1", "501", "<p>We are &amp; green</p><p>Since 1998</p>"]]),
        fi.tkey("Clients"): _table("Clients", ["ClientPK", "CompanyProfile"], [["502", "Water people."], ["503", ""]]),
    }
    got = fi.company_profiles(tables, fmap, "uk")
    assert got == [{"employer_id": "uk:strat:501", "text": "We are & green\nSince 1998"}, {"employer_id": "uk:strat:502", "text": "Water people."}]
    # the gate counts the Clients profile column as mapped (it is imported, not dropped)
    assert si.norm_header("CompanyProfile") in fi.client_profile_columns(fmap, fi.tkey("Clients"))
    assert fi.client_profile_columns(fmap, fi.tkey("Candidates")) == set()


def test_employer_profile_upsert_guarded_and_idempotent():
    c = _db()
    ts = "2026-11-01T00:00:00Z"
    c.execute("INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('uk:strat:501','uk','strategies','501','Acme','acme',?,?)", (ts, ts))
    stmts = [si.render(fi.EMPLOYER_PROFILE_UPSERT, [e, t, ts]) for e, t in (("uk:strat:501", "Hello"), ("uk:strat:999", "Orphan"))]
    for _ in range(2):
        for s in stmts:
            c.execute(s)
    assert c.execute("SELECT employer_id, profile_text, source FROM employer_profiles").fetchall() == [("uk:strat:501", "Hello", "import")]
    c.execute("UPDATE employer_profiles SET source='console', profile_text='Staff edit'")
    c.execute(si.render(fi.EMPLOYER_PROFILE_UPSERT, ["uk:strat:501", "Import again", ts]))
    assert c.execute("SELECT profile_text FROM employer_profiles").fetchone() == ("Staff edit",)


def test_static_employer_profile_pages_and_paragraphs():
    assert B.profile_paragraphs("A <b>\n\nB\nC") == "<p>A &lt;b&gt;</p><p>B<br>C</p>"
    for ed in ("ie", "uk"):
        data = json.loads((SITE / ed / "data" / "jobs.json").read_text(encoding="utf-8"))
        names = {j["employer"] for j in data["jobs"]}
        assert names
        for n in names:
            f = SITE / ed / "employers" / B.slugify(n) / "index.html"
            assert f.is_file(), f
            assert ">" + B.esc(n) + "</h1>" in f.read_text(encoding="utf-8")


# ---------------------------------------------------------------- P7 / U-A5b / U-J14b


def test_live_urls_in_coverage_and_served():
    cov = json.loads((PKG / "ops" / "generated" / "redirect_coverage.json").read_text(encoding="utf-8"))
    assert cov["served_pct"] == 100.0 and not cov["unserved"]
    rows = R.plan(R.C.read_json(R.C.REDIRECT_MAP), R.load_live_ids(None, R.C.read_json(R.C.REDIRECT_MAP))[0])["rows"]
    by = {(r["site"], r["old"]): r for r in rows}
    for ed in ("ie", "uk"):
        for old in ("/featured-jobs/", "/latest-jobs/", "/job-index/", "/JobResults.asp?lstVicinity=Dublin", *R.CMS_PAGES):
            r = by[(ed, old)]
            assert r["served"], (ed, old)
        assert by[(ed, "/privacy.cms.asp")]["target"] == f"/{ed}/privacy/"
        assert by[(ed, "/featured-jobs/")]["target"] == f"/{ed}/jobs/"
    assert by[("ie", "/JobResults.asp?lstVicinity=Dublin")]["target"].startswith("/ie/jobs/?loc=")
    assert by[("ie", "/JobResults.asp")]["via"] == "pages"  # kept out of the Bulk list: the Worker maps the query


def test_pages_redirects_cover_live_urls():
    bulk = json.loads(B.OPS_BULK_REDIRECTS.read_text(encoding="utf-8"))
    assert set(R.PAGES_PATH_ONLY) <= set(B.PAGES_QUERY_PATHS)
    for ed in ("ie", "uk"):
        rules = dict(B.pages_redirect_rules(bulk, ed, None, B.PAGES_QUERY_PATHS))
        assert rules["/featured-jobs/"] == f"/{ed}/jobs/"
        assert rules["/latest-jobs/"] == f"/{ed}/jobs/"
        for p in B.PAGES_QUERY_PATHS:
            assert rules[p] == f"/{ed}/jobs/"
        for old, new in R.CMS_PAGES.items():
            assert rules[old] == f"/{ed}{new}"
            assert (SITE / ed / new.strip("/") / "index.html").is_file()
