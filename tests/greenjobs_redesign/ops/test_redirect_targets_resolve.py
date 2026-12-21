"""Every redirect target resolves on the BUILT site (no 404 target), filters use keys the board reads,
sector-domain forwards cover bare + www, and the account / contact / concern pages render (GAPs X3, J12, J14, J17, O3).
"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path

import pytest

import common as C
import legacy_pages as LP
import redirects as R

SITE = R.SITE_OUT
HOST_ED = {urllib.parse.urlsplit(u).hostname: ed for ed, u in C.CANONICAL.items()}


def resolve(url: str, site: Path = SITE) -> str | None:
    """None when the URL is a real page on the built site, else why it would 404 (or drop its filter)."""
    u = urllib.parse.urlsplit(url)
    ed = HOST_ED.get(u.hostname or "")
    if u.scheme != "https" or not ed:
        return f"not a board host: {url}"
    if not u.path.startswith(f"/{ed}/") or not u.path.endswith("/"):
        return f"no /{ed}/ prefix or trailing slash: {url}"
    page = site / u.path.strip("/") / "index.html"
    if not page.is_file():
        return f"404 on the built site ({page.relative_to(site)} missing): {url}"
    if u.query:
        if u.path != f"/{ed}/jobs/":
            return f"query on a non-board page: {url}"
        vocab = C.vocab(ed)
        for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items():
            if k not in C.QUERY_KEYS or len(v) != 1 or v[0] not in vocab[k]:
                return f"filter the board would drop ({k}={v}): {url}"
    return None


@pytest.fixture(scope="module")
def gen(tmp_path_factory):
    out = tmp_path_factory.mktemp("gen")
    R.build(C.REDIRECT_MAP, None, None, out)
    return out


def test_built_site_present():
    assert (SITE / "uk" / "jobs" / "index.html").is_file() and (
        SITE / "ie" / "jobs" / "index.html"
    ).is_file()


def test_every_bulk_target_resolves_on_the_built_site(gen):
    items = C.read_json(gen / "bulk_redirects.json")["items"]
    assert len(items) >= 1000  # floor: the list is not silently empty
    bad = sorted({e for i in items if (e := resolve(i["redirect"]["target_url"]))})
    assert bad == [], f"{len(bad)} targets 404 or lose their filter:\n" + "\n".join(
        bad[:20]
    )


def test_committed_lists_resolve_too():
    """What would actually be loaded: the committed bulk list and the committed network map."""
    bulk = C.read_json(C.GENERATED / "bulk_redirects.json")["items"]
    net = C.read_json(R.NETWORK_MAP)["cloudflare_bulk_redirect_list"]["items"]
    bad = sorted(
        {e for i in [*bulk, *net] if (e := resolve(i["redirect"]["target_url"]))}
    )
    assert bad == [], "\n".join(bad[:20])


def test_worker_table_targets_resolve(gen):
    wt = C.read_json(gen / "worker_redirects.json")
    for ed, base in wt["canonical"].items():
        pre = base + wt["prefix"][ed]
        assert resolve(pre + "/") is None and resolve(pre + "/jobs/") is None
        for name in set(
            wt["regions"][ed].values()
        ):  # jobresults.asp?lstRegion=<r> -> ?loc=<name>
            assert resolve(f"{pre}/jobs/?loc={urllib.parse.quote(name)}") is None, name
        for i in wt["live_ids"][ed]:
            assert resolve(f"{pre}/jobs/{i}/") is None, i
        for old, tgt in wt["pages"][ed].items():
            assert resolve(tgt) is None, (old, tgt)


def test_resolver_catches_the_x3_and_j14_failures():
    for bad in (
        "https://www.greenjobs.co.uk/jobs/",  # unprefixed (X3)
        "https://www.greenjobs.co.uk/employers/",
        "https://www.greenjobs.co.uk/sectors/ecology-nature-recovery-biodiversity/",
        "https://www.greenjobs.co.uk/uk/sectors/ecology-nature-recovery-biodiversity/",  # Worker-only
        "https://www.greenjobs.ie/ie/jobs/?region=dublin",  # dropped key (J14)
        "https://www.greenjobs.co.uk/uk/jobs/?employer=mattinson-partnership",
        "https://www.greenjobs.co.uk/uk/jobs/?sector=wind-energy",  # slug, not name
        "https://www.greenjobs.ie/uk/jobs/",  # wrong edition for the host
    ):
        assert resolve(bad), bad
    assert resolve("https://www.greenjobs.ie/ie/jobs/?loc=Dublin") is None


def test_board_reads_every_filter_key():
    """Build-time assertion: each key we emit is read by the static board (lib.js KEYS) and the Worker (board.js)."""
    lib = (C.SITE_SRC / "js" / "lib.js").read_text(encoding="utf-8")
    keys = re.findall(
        r"'([a-z]+)'", re.search(r"var KEYS = \[([^\]]*)\]", lib).group(1)
    )
    board = (C.REDESIGN / "platform_worker" / "src" / "routes" / "board.js").read_text(
        encoding="utf-8"
    )
    read = set(re.findall(r"q\.get\('([a-z]+)'\)", board))
    for k in C.FILTER_KEYS:
        assert k in keys, f"lib.js KEYS lacks {k}"
        assert k in read, f"board.js does not read ?{k}="


def test_board_keys_are_logos_the_site_has():
    """Request 9: every ?board= value a redirect emits is a key of main.js BOARDS, so the header shows its logo."""
    main = (C.SITE_SRC / "js" / "main.js").read_text(encoding="utf-8")
    block = re.search(r"var BOARDS = \{(.*?)\n  \};", main, re.S).group(1)
    site = set(re.findall(r"^\s+([a-z]+): \[", block, re.M))
    assert C.vocab("uk")["board"] == site and len(site) == 8
    assert C.vocab("ie")["board"] == set()


def test_old_county_and_employer_urls_keep_their_filter(gen):
    cov = C.read_json(gen / "redirect_coverage.json")
    by_old = {
        (r["site"], r["old"]): r
        for r in R.plan(
            C.read_json(C.REDIRECT_MAP),
            R.load_live_ids(None, C.read_json(C.REDIRECT_MAP))[0],
        )["rows"]
    }
    assert (
        by_old[("uk", "/browse-jobs/mattinson-partnership/")]["target"]
        == "/uk/jobs/?q=Mattinson%20Partnership"
    )
    dublin = by_old[("ie", "/browse-jobs/Dublin/")]["target"]
    assert dublin in ("/ie/jobs/?loc=Dublin", "/ie/environmental-jobs-dublin/"), dublin
    assert (
        cov["by_class"].get("filter:region", 0) >= 50
        and cov["by_class"].get("filter:employer", 0) >= 5
    )


def test_sector_forwards_cover_bare_and_www_for_all_8(gen):
    nf = R.network_forwards(C.read_json(gen / "bulk_redirects.json"), "x")
    committed = C.read_json(R.NETWORK_MAP)
    assert {
        **committed,
        "generated": "x",
    } == nf, "re-run: python3 ops/redirects.py build"
    assert len(nf["domains"]) == 8
    for d in nf["domains"]:
        assert d["hosts"] == [d["domain"], "www." + d["domain"]]
        assert {(r["name"], r["proxied"]) for r in d["dns_records"]} == {
            ("@", True),
            ("www", True),
        }
    for it in nf["cloudflare_bulk_redirect_list"]["items"]:
        r = it["redirect"]
        assert (
            r["include_subdomains"]
            and r["subpath_matching"]
            and not r["preserve_path_suffix"]
        )
    assert {d["domain"] for d in nf["domains"]} >= {
        "wastejobsuk.com",
        "waterjobsuk.com",
    }


def test_account_urls_go_to_the_new_pages_once_built():
    rmap = C.read_json(C.REDIRECT_MAP)
    pages = {ed: {"/" + p for p in C.NEW_PAGES} for ed in C.BOARDS}
    rows = {
        (r["site"], r["old"]): r
        for r in R.plan(rmap, {"ie": set(), "uk": set()}, pages=pages)["rows"]
    }
    assert rows[("uk", "/jobboard/cands/candLogin.asp")]["target"] == "/uk/account/"
    assert rows[("ie", "/jobboard/cands/jobWishList.asp")]["target"] == "/ie/account/"
    assert rows[("ie", "/jobboard/clients/clientLogin.asp")]["target"] == "/ie/account/"  # employer login
    # B5 (panel 3 Dec): registration URLs land on the create page; the old advertising form on the employers page
    for old in ("/jobboard/cands/candRegister.asp", "/jobboard/cands/candregister.asp", "/jobboard/cands/candregisteredit.asp"):
        assert rows[("ie", old)]["target"] == "/ie/account/register/"
        assert rows[("uk", old)]["target"] == "/uk/account/register/"
    assert rows[("uk", "/recruiter-zone-advertising-form.asp")]["target"] == "/uk/employers/"
    assert rows[("ie", "/contact-us.cms.asp")]["target"] == "/ie/contact/"
    assert rows[("uk", "/grievance-form.asp")]["target"] == "/uk/report-a-concern/"
    assert all(r["served"] for r in rows.values())
    # not built yet -> the edition home, never a 404
    none = {
        (r["site"], r["old"]): r
        for r in R.plan(
            rmap, {"ie": set(), "uk": set()}, pages={"ie": set(), "uk": set()}
        )["rows"]
    }
    assert none[("uk", "/jobboard/cands/candLogin.asp")]["target"] == "/uk/"


@pytest.mark.parametrize("ed", ["ie", "uk"])
def test_new_page_templates_render_with_live_contact_details(ed):
    import build_site as B  # noqa: PLC0415

    tpl = B.load_templates(C.SITE_SRC)
    for name, (rel, title, desc, body) in LP.bodies(ed, ed.upper()).items():
        html = B.render(tpl[name], {"home": f"../../{ed}/", **body})
        assert rel.endswith("/index.html") and title and desc
        assert "{{" not in html
        if name == "contact":
            assert (
                "+44 28 4303 2055" in html
                and "(01) 912 5247" in html
                and "V95 VW74" in html
            )
            assert f"info@greenjobs.{'ie' if ed == 'ie' else 'co.uk'}" in html
        if name == "report_concern":
            assert f"grievance@greenjobs.{'ie' if ed == 'ie' else 'co.uk'}" in html
        if name == "account":
            assert "#h-alert" in html and "jobs/index.html" in html
            assert 'action="sign-in"' in html and 'name="email"' in html
    assert set(LP.PAGES) == {Path(t).stem for t in C.NEW_PAGES.values()}
    assert all((C.SITE_SRC / "templates" / t).is_file() for t in C.NEW_PAGES.values())


def test_verification_meta_tags_match_the_live_capture():
    ie, uk = LP.verification_meta("ie"), LP.verification_meta("uk")
    assert ie.count('name="google-site-verification"') == 2
    assert uk.count('name="google-site-verification"') == 4 and 'name="verify-v1"' in uk
    assert (
        "ZEUDHG3aZ7w_xjbp3k1Zs3lbxDZqz9LPGa2jUw1FIw8" in ie
        and "M2W2uFhrCHTSpt0S_a7H0s_AwHKHup3iwDK2RWSxV6g" in uk
    )
    with pytest.raises(ValueError):
        LP.verification_meta("fr")
