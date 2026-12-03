"""pytest: B5.2 privacy page describes the new platform, not the retired Strategies site.

description: Offline. Builds both editions from the fixture (into .tmp/) and checks the built /{ed}/privacy/ page:
  no "password", no "CV database" (old-site claims), names every service provider actually live (ProdCraft,
  Cloudflare, Resend, Google Analytics), the controller's legal name, and the edition's GDPR contact address
  (gdpr@greenjobs.ie / gdpr@greenjobs.co.uk, Diana's 25 Nov mailbox list); never AWS. Every text block of
  ops/privacy_notice.py carries an evidence reference.
inputs: none
outputs: pass / fail
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PKG = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG / "ops"))

import build_site  # noqa: E402
import privacy_notice as PN  # noqa: E402

SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
CONTACT = {"ie": "gdpr@greenjobs.ie", "uk": "gdpr@greenjobs.co.uk"}


def _text(page_html: str) -> str:
    body = page_html.split('class="wrap doc"', 1)[1]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


def test_built_privacy_pages_describe_the_new_platform():
    (REPO / ".tmp").mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="privacy_b52_", dir=REPO / ".tmp"))
    try:
        out = root / "site"
        assert (
            build_site.build(
                SRC, out, editions=["ie", "uk"], fixture=SRC / "data" / "_fixture.json"
            )
            == 0
        )
        for ed in ("ie", "uk"):
            page = (out / ed / "privacy" / "index.html").read_text(encoding="utf-8")
            low = page.lower()
            assert "password" not in low, ed
            assert "cv database" not in low, ed
            text = _text(page)
            for name in (
                "ProdCraft",
                "Cloudflare",
                "Resend",
                "Google Analytics",
                "Gaia Talent Ltd, trading as GreenJobs",
            ):
                assert name in text, (ed, name)
            assert f'<a href="mailto:{CONTACT[ed]}">{CONTACT[ed]}</a>' in page, ed
            other = CONTACT["uk" if ed == "ie" else "ie"]
            assert other not in page, (ed, other)
            assert "Last updated: 3 December 2026" in text
            assert "AWS" not in text and "Amazon" not in text
            assert (
                "<h1>Privacy policy</h1>" in page and "Information We Collect" in page
            )
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_every_block_is_sourced_and_free_of_old_site_claims():
    for t, text, src in PN.BLOCKS:
        assert t in {"p", "li", "h2", "h3"}
        assert src.strip(), text
        assert (
            "password" not in text.lower() and "cv database" not in text.lower()
        ), text
    for ed in ("ie", "uk"):
        assert all("{" not in b["text"] for b in PN.blocks(ed))
    md = PN.sources_markdown()
    assert md.count("\n| ") >= len(PN.BLOCKS)
