"""build_site.sanitise_html + static CSP: B3 fix for QA round 2 R2-01 (stored XSS).

description: Every payload in tests/greenjobs_redesign/xss_payloads_r2.json ("<script/x>", "<scr<b></b>ipt>",
    event handlers, javascript:/data: URLs, entity-encoded schemes, svg/math/style, unclosed and split tags, null
    bytes) comes out of the static build's sanitiser with only allow-listed, attribute-free tags (bar a safe href).
    The Pages CSP hashes only the templates' own inline scripts, never a script found elsewhere in a built page.
inputs: none
outputs: pytest result
"""

from __future__ import annotations

import gzip
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(
    0, str(REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign")
)
import build_site as b  # noqa: E402

PAYLOADS = json.loads(
    (REPO / "tests/greenjobs_redesign/xss_payloads_r2.json").read_text(encoding="utf-8")
)["payloads"]
BASE = "https://www.greenjobs.ie/ie/jobs/x/"
KEEP = "p|br|ul|ol|li|b|strong|i|em|u|h3|h4|h5|h6|div|span|table|thead|tbody|tr|td|th|blockquote|hr|sup|sub|a"
OWN_TAG = re.compile(
    rf'</?(?:{KEEP})>|<ul class="facts">|<a href="(?:https?://|mailto:|tel:)[^"<>]*" rel="noopener nofollow">'
)


def test_every_payload_comes_out_with_allow_listed_tags_only() -> None:
    assert len(PAYLOADS) >= 80
    for p in PAYLOADS:
        out = b.sanitise_html(p, BASE)
        assert "<" not in OWN_TAG.sub("", out), (p, out)
        assert not re.search(
            r'href="\s*(?:javascript|data|vbscript|file):', out, re.I
        ), (p, out)


def test_reported_payloads() -> None:
    assert b.sanitise_html("<script/x>alert(1)</script<b></b>>", BASE) == "</b>>"
    assert (
        b.sanitise_html("<scr<b></b>ipt>alert(1)</script>", BASE)
        == "&lt;script>alert(1)"
    )


def test_formatting_kept() -> None:
    html = '<p>A <strong>Senior Ecologist</strong>.</p><ul><li>Surveys</li><li>Reports</li></ul><p><a href="https://example.ie/a">Apply</a></p>'
    assert b.sanitise_html(html, BASE) == (
        "<p>A <strong>Senior Ecologist</strong>.</p><ul><li>Surveys</li><li>Reports</li></ul>"
        '<p><a href="https://example.ie/a" rel="noopener nofollow">Apply</a></p>'
    )


def test_csp_hashes_only_template_scripts(tmp_path: Path) -> None:
    src = REPO / "deliverables/greenjobs_redesign_2026-09-22/src"
    allowed = b.template_script_bodies(src)
    assert allowed, "the _shell theme bootstrap is a template script"
    boot = sorted(allowed)[0]
    (tmp_path / "a.html").write_text(
        f"<html><head><script>{boot}</script></head><body><script>alert(1)</script></body></html>",
        encoding="utf-8",
    )
    assert len(b.inline_script_hashes(tmp_path, allowed)) == 1
    assert (
        len(b.inline_script_hashes(tmp_path)) == 2
    )  # None = every script (header-shape unit tests only)
    assert "'sha256-" in b.pages_headers(tmp_path, False, None, allowed)


# GRE-5 defect B (14 Dec 2026): an edited console Save prefixes the description with EDITOR_MARK, so provenance (not
# markup shape) keeps its bold lines and headings; every unmarked description, imported HTML included, keeps the old
# clean-up (unwrap_bold_lines + plain_headings). Mirror of render/sanitise.js hasEditorMark, checked for parity.
LONG = "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor."
EDITOR = [
    f"<p><b>Senior Tree Surgeon Wanted</b></p>\n<p>{LONG}</p>",
    "<p><b>Key Duties:</b></p>\n<ul><li>alpha task</li><li>beta task</li></ul>",
    f"<h3>Key Duties</h3>\n<p>{LONG}</p>",
    f"<p>About Us</p>\n<p>{LONG}</p>",
    "<p>Must hold a <b>full licence</b> and PPE.</p>",
]
LEGACY = {
    f"<p><strong>Senior Tree Surgeon Wanted</strong></p><p>{LONG}</p>": f"<h3>Senior Tree Surgeon Wanted</h3><p>{LONG}</p>",
    f'<p class="x"><b>Permanent</b></p><p>{LONG}</p>': f"<h3>Permanent</h3><p>{LONG}</p>",
    f"<div><p><b>About Us</b></p><p>{LONG}</p></div>": f"<h3>About Us</h3><p>{LONG}</p>",
    f"<P><B>About Us</B></P><P>{LONG}</P>": f"<h3>About Us</h3><p>{LONG}</p>",
    # the audit case: plain imported <p> markup looks like editor output, but carries no mark
    f"<p>Energy Consultant</p><p>{LONG}</p>": f"<h3>Energy Consultant</h3><p>{LONG}</p>",
    f"<p><b>Senior Tree Surgeon Wanted</b></p>\n<p>{LONG}</p>": f"<h3>Senior Tree Surgeon Wanted</h3>\n<p>{LONG}</p>",
}
GOLDEN = REPO / "tests/greenjobs_redesign/fixtures/sanitise_golden_seed.json.gz"


def test_editor_html_keeps_bold_lines_and_headings() -> None:
    for x in EDITOR:
        for saved in (b.EDITOR_MARK + x, "\n  " + b.EDITOR_MARK + x):
            assert b.has_editor_mark(saved), saved
            once = b.sanitise_html(saved, BASE)
            assert once == x  # mark dropped, markup kept
            assert b.sanitise_html(b.EDITOR_MARK + once, BASE) == once  # idempotent on re-save
    assert "<h3>About Us</h3>" not in b.sanitise_html(b.EDITOR_MARK + EDITOR[3], BASE)


def test_imported_html_keeps_the_old_cleanup() -> None:
    for x, want in LEGACY.items():
        assert not b.has_editor_mark(x), x
        assert b.sanitise_html(x, BASE) == want
    for x in ["", None, "a <b>b</b>", f"<p>x</p>{b.EDITOR_MARK}", "<!--gj-->", "<!-- gje -->"]:
        assert not b.has_editor_mark(x), x
    assert "<!--" not in b.sanitise_html(f"<p>About Us</p>{b.EDITOR_MARK}<p>{LONG}</p>", BASE)


def test_golden_seed_descriptions_render_as_base() -> None:
    # Frozen outputs of base c3b3ca84 sanitise.js over the 170 seed D1 descriptions and 192 feed imports.
    data = json.loads(gzip.decompress(GOLDEN.read_bytes()).decode("utf-8"))
    assert data["base"] == "c3b3ca84"
    sets: dict[str, int] = {}
    bad = []
    for r in data["rows"]:
        sets[r["set"]] = sets.get(r["set"], 0) + 1
        if b.sanitise_html(r["in"], r["base_url"]) != r["out"]:
            bad.append((r["set"], r["id"]))
    assert bad == []
    assert sets == {"d1": 170, "feed": 192}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")
def test_editor_rule_matches_the_worker() -> None:
    mod = (
        REPO
        / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/sanitise.js"
    ).as_uri()
    xs = (
        EDITOR
        + [b.EDITOR_MARK + x for x in EDITOR]
        + list(LEGACY)
        + ["  <p><b>x</b></p>\r\n", "\r\n" + b.EDITOR_MARK + "<p><b>x</b></p>", f"<p>a</p>{b.EDITOR_MARK}<p>b</p>"]
    )
    script = (
        f"import {{ sanitiseHtml, hasEditorMark, EDITOR_MARK }} from {json.dumps(mod)};"
        "const xs = JSON.parse(process.argv[1]);"
        f"process.stdout.write(JSON.stringify([EDITOR_MARK, xs.map((x) => [hasEditorMark(x), sanitiseHtml(x, {json.dumps(BASE)})])]));"
    )
    r = subprocess.run(
        ["node", "--input-type=module", "-e", script, json.dumps(xs)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=True,
    )
    assert [b.EDITOR_MARK, [[b.has_editor_mark(x), b.sanitise_html(x, BASE)] for x in xs]] == json.loads(r.stdout)
