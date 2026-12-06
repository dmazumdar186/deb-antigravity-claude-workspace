"""build_site.sanitise_html + static CSP: B3 fix for QA round 2 R2-01 (stored XSS).

description: Every payload in tests/greenjobs_redesign/xss_payloads_r2.json ("<script/x>", "<scr<b></b>ipt>",
    event handlers, javascript:/data: URLs, entity-encoded schemes, svg/math/style, unclosed and split tags, null
    bytes) comes out of the static build's sanitiser with only allow-listed, attribute-free tags (bar a safe href).
    The Pages CSP hashes only the templates' own inline scripts, never a script found elsewhere in a built page.
inputs: none
outputs: pytest result
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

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
