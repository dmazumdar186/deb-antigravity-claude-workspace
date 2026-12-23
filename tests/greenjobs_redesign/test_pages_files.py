"""Static boards: _redirects, _headers and the indexing policy (integration gap e, 2026-11-20).

description: build_site.py writes Cloudflare Pages `_redirects` (one board's legacy URLs, from the ops Bulk
    Redirects list) and `_headers` (CSP with the inline-script hashes, HSTS, nosniff, Referrer-Policy,
    frame-ancestors, and X-Robots-Tag noindex unless the build is the indexed production one). Unit tests on
    the helpers plus one check that every rule the IE board would ship lands on a path the static tree or the
    platform Worker serves.
inputs: none (reads ops/generated/bulk_redirects.json read-only)
outputs: pytest result
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)
import build_site as b  # noqa: E402
import validate_site  # noqa: E402

BULK = json.loads(b.OPS_BULK_REDIRECTS.read_text(encoding="utf-8"))


def item(src: str, tgt: str, subpath: bool = False) -> dict:
    return {
        "redirect": {
            "source_url": src,
            "target_url": tgt,
            "status_code": 301,
            "subpath_matching": subpath,
        }
    }


def test_rules_prefix_the_edition_and_skip_what_pages_cannot_match() -> None:
    bulk = {
        "items": [
            item("greenjobs.ie/", "https://www.greenjobs.ie/"),
            item(
                "greenjobs.ie/browse-jobs/dublin/",
                "https://www.greenjobs.ie/jobs/?region=dublin",
            ),
            item("greenjobs.ie/x/", "https://www.greenjobs.ie/ie/already/"),
            item(
                "greenjobs.ie/jobview.asp?v=1", "https://www.greenjobs.ie/jobs/1/"
            ),  # query: Worker table
            item("greenjobs.co.uk/", "https://www.greenjobs.co.uk/"),  # other board
            item(
                "windjobsuk.com/", "https://www.greenjobs.co.uk/sectors/wind/", True
            ),  # sector domain
            item("greenjobs.ie/evil/", "javascript:alert(1)"),
        ]
    }
    assert b.pages_redirect_rules(bulk, "ie") == [
        ("/", "/ie/"),
        ("/browse-jobs/dublin/", "/ie/jobs/?region=dublin"),
        ("/x/", "/ie/already/"),
    ]
    assert b.pages_redirect_rules(bulk, "uk") == [("/", "/uk/")]


def test_job_rules_fall_back_to_the_list_when_the_board_does_not_serve_the_job() -> (
    None
):
    bulk = {
        "items": [
            item("greenjobs.ie/jobs/111/a.asp", "https://www.greenjobs.ie/jobs/111/"),
            item("greenjobs.ie/jobs/222/b.asp", "https://www.greenjobs.ie/jobs/222/"),
        ]
    }
    assert b.pages_redirect_rules(bulk, "ie", {"111"}) == [
        ("/jobs/111/a.asp", "/ie/jobs/111/"),
        ("/jobs/222/b.asp", "/ie/jobs/"),
    ]
    assert b.pages_redirect_rules(bulk, "ie") == [
        ("/jobs/111/a.asp", "/ie/jobs/111/"),
        ("/jobs/222/b.asp", "/ie/jobs/222/"),
    ]


def test_rules_have_a_floor_and_a_ceiling() -> None:
    with pytest.raises(ValueError):
        b.pages_redirect_rules({"items": []}, "ie")
    many = {
        "items": [
            item(f"greenjobs.ie/p{i}/", "https://www.greenjobs.ie/")
            for i in range(b.PAGES_MAX_REDIRECTS + 1)
        ]
    }
    with pytest.raises(ValueError):
        b.pages_redirect_rules(many, "ie")
    with pytest.raises(ValueError):
        b.pages_redirect_rules(BULK, "fr")


@pytest.mark.parametrize("site", ["ie", "uk"])
def test_real_ops_list_gives_well_formed_rules(site: str) -> None:
    rules = b.pages_redirect_rules(BULK, site)
    assert 50 <= len(rules) <= b.PAGES_MAX_REDIRECTS
    for old, new in rules:
        assert old.startswith("/") and " " not in old and "?" not in old
        assert new.startswith(f"/{site}/") or new == f"/{site}"
        assert old != new


def test_ie_rules_land_on_served_paths() -> None:
    """Every IE target is either a static page the build writes (validate_site + common.Routes' static set)
    or a Worker board path (/ie/jobs/, /ie/jobs/<id>/, /ie/sectors/<slug>/)."""
    sys.path.insert(
        0,
        str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "ops"),
    )
    import common as C  # noqa: PLC0415

    static = {"/ie" + p for p in C.static_routes("ie")} | {"/ie/"}
    # account / contact / report-a-concern (GAP J12/J17): served once the committed build has the page
    site = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "site" / "ie"
    static |= {
        "/ie/" + rel for rel in C.NEW_PAGES if (site / rel / "index.html").is_file()
    }
    for _old, new in b.pages_redirect_rules(BULK, "ie"):
        path = new.split("?", 1)[0]
        assert path in static or re.fullmatch(
            r"/ie/(jobs/([0-9]+/)?|sectors/[a-z0-9-]+/)", path
        ), new


def test_headers_carry_every_security_header_and_hash_inline_scripts(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.html").write_text(
        '<html><head><script>var x=1;</script><script src="js/m.js"></script>'
        '<script type="application/ld+json">{"@type":"JobPosting"}</script></head></html>',
        encoding="utf-8",
    )
    h = b.pages_headers(tmp_path, robots_index=False)
    assert h.startswith("/*\n")
    for need in (
        "Content-Security-Policy:",
        "frame-ancestors 'none'",
        "Strict-Transport-Security: max-age=31536000",
        "X-Content-Type-Options: nosniff",
        "Referrer-Policy:",
        "X-Frame-Options: DENY",
        "X-Robots-Tag: noindex",
    ):
        assert need in h, need
    csp = re.search(r"Content-Security-Policy: (.*)", h).group(1)
    assert (
        csp.count("'sha256-") == 1
        and "'unsafe-inline'" not in csp.split("style-src")[0]
    )
    assert "X-Robots-Tag" not in b.pages_headers(tmp_path, robots_index=True)


def test_robots_policy_staging_noindex_production_index(tmp_path: Path) -> None:
    page = tmp_path / "ie" / "index.html"
    page.parent.mkdir()
    page.write_text('<meta name="robots" content="noindex,nofollow">', encoding="utf-8")
    (tmp_path / "robots.txt").write_text(
        "User-agent: *\nDisallow: /\n", encoding="utf-8"
    )
    b.apply_robots_policy(tmp_path, False, "https://x.pages.dev/")
    assert "noindex" in page.read_text(encoding="utf-8") and "Disallow: /" in (
        tmp_path / "robots.txt"
    ).read_text(encoding="utf-8")
    b.apply_robots_policy(tmp_path, True, "https://www.greenjobs.ie/")
    assert 'content="index,follow"' in page.read_text(encoding="utf-8")
    robots = (tmp_path / "robots.txt").read_text(encoding="utf-8")
    assert (
        "Allow: /" in robots
        and "Sitemap: https://www.greenjobs.ie/sitemap.xml" in robots
        and "Disallow" not in robots
    )


def test_shell_template_has_no_dead_strategies_signup_link() -> None:
    src = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "templates"
    for name in ("_shell.html", "home.html"):
        assert "newsletter-signup.asp" not in (src / name).read_text(
            encoding="utf-8"
        ), name
    assert 'data-live-api="{{live_api}}"' in (src / "_shell.html").read_text(
        encoding="utf-8"
    )


def test_validator_knows_the_indexed_build() -> None:
    src = Path(validate_site.__file__).read_text(encoding="utf-8")
    assert (
        "indexed build (production) but no <meta name=robots content=index,follow>"
        in src
    )


def test_headers_html_cache_control_has_no_edge_ttl(tmp_path: Path) -> None:
    h = b.pages_headers(tmp_path, robots_index=False)
    assert "  Cache-Control: public, max-age=0, must-revalidate\n" in h
    assert "s-maxage" not in h and h.count("Cache-Control") == 1


def test_internal_pages_404_rules_and_build_assertion(tmp_path: Path) -> None:
    rules = b.internal_page_rules()
    for p in ("/for-keith/", "/ie/for-keith/", "/uk/for-keith/", "/ie/pitch/", "/uk/evidence/"):
        assert p in rules, p
    (tmp_path / "ie" / "jobs").mkdir(parents=True)
    (tmp_path / "ie" / "jobs" / "index.html").write_text("x", encoding="utf-8")
    (tmp_path / "ie" / "data").mkdir()
    (tmp_path / "ie" / "data" / "jobs.json").write_text('{"jobs": []}', encoding="utf-8")
    assert b.internal_page_paths(tmp_path) == []
    (tmp_path / "ie" / "for-keith").mkdir()
    (tmp_path / "ie" / "for-keith" / "index.html").write_text("pitch", encoding="utf-8")
    assert b.internal_page_paths(tmp_path) == ["ie/for-keith/index.html"]
    with pytest.raises(ValueError, match="internal page"):
        b.write_pages_files(tmp_path, "ie", False, "")


def test_board_redirects_file_has_no_unsupported_rule_and_names_internal_paths(tmp_path: Path) -> None:
    (tmp_path / "ie" / "data").mkdir(parents=True)
    (tmp_path / "ie" / "data" / "jobs.json").write_text('{"jobs": []}', encoding="utf-8")
    b.write_pages_files(tmp_path, "ie", False, "")
    text = (tmp_path / "_redirects").read_text(encoding="utf-8")
    assert "/ie/for-keith/" in text.splitlines()[1]
    rules = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert rules and all(ln.endswith(" 301") for ln in rules)  # a 200 rewrite to a missing path broke the file


def test_old_staff_admin_bookmarks_redirect_to_the_console(tmp_path: Path) -> None:
    """B4 (3 Dec): /jobboard/admin/... (Diana's old admin bookmark) answers 301 /admin/ on the board, after the exact rules."""
    (tmp_path / "uk" / "data").mkdir(parents=True)
    (tmp_path / "uk" / "data" / "jobs.json").write_text('{"jobs": []}', encoding="utf-8")
    b.write_pages_files(tmp_path, "uk", False, "")
    rules = [ln for ln in (tmp_path / "_redirects").read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    assert "/jobboard/admin/* /admin/ 301" in rules and "/jobboard/admin /admin/ 301" in rules
    assert rules.index("/jobboard/admin/* /admin/ 301") == len(rules) - 1  # the splat is last: exact rules win


def test_release_e_cloudflare_beacon_origin_only_in_script_src_elem(tmp_path: Path) -> None:
    """Release E: the Cloudflare Web Analytics beacon <script> was blocked by the CSP on every page load. The live
    build allows exactly its origin for script elements; script-src and every other directive stay as they were,
    and a build without the extra (staging) has the policy it always had."""
    cf = "https://static.cloudflareinsights.com"
    assert b.CF_INSIGHTS_ORIGIN == cf
    line = lambda h: re.search(r"Content-Security-Policy: (.*)", h).group(1)  # noqa: E731
    parse = lambda c: {d.split()[0]: d.split()[1:] for d in c.split("; ")}  # noqa: E731
    ga = {"script-src": ["https://www.googletagmanager.com"]}
    before = line(b.pages_headers(tmp_path, robots_index=True, extra=ga))
    after = line(b.pages_headers(tmp_path, robots_index=True, extra={**ga, "script-src-elem": [cf]}))
    assert "script-src-elem" not in before and cf not in before
    pb, pa = parse(before), parse(after)
    assert pa["script-src-elem"] == pb["script-src"][:2] + [cf] + pb["script-src"][2:]
    assert {k: v for k, v in pa.items() if k != "script-src-elem"} == pb, "nothing else changes"
    assert after.count(cf) == 1 and "*" not in after
    assert "script-src-elem" not in line(b.pages_headers(tmp_path, robots_index=False))
