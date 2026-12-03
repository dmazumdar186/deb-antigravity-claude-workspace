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
HELP = {"ie": "gdpr@greenjobs.ie", "uk": "info@greenjobs.co.uk"}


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
                "<h1>Privacy policy</h1>" in page and "<h2>Information we collect</h2>" in page
            )
            # B5.2 fix pass: role addresses only, edition complaint authority, logs claim, no internal labels
            assert "rashieda" not in low, ed
            assert f"If you need help signing in, email {HELP[ed]}" in text, ed
            if ed == "uk":
                assert (
                    "the UK supervisory authority, the Information Commissioner's Office (ICO), "
                    "or to the Data Protection Commission in Ireland." in text.replace("&#x27;", "'").replace("&#39;", "'")
                )
            else:
                assert "ICO" not in text and "Information Commissioner" not in text
                assert "the supervisory authority in Ireland, the Data Protection Commission." in text
            assert (
                "Our code does not write your email address, sign-in links or the contents of your CV to its logs." in text
            ), ed
            assert "(ie)" not in text and "(uk)" not in text, ed
            for h in re.findall(r"<h[23]>([^<]+)</h[23]>", page.split('class="wrap doc"', 1)[1]):
                words = h.replace("CV", "cv").split()
                assert all(w[:1].islower() or i == 0 for i, w in enumerate(words[1:], 1)), (ed, h)
            # operator decisions 3 Dec 2026: employer CV search disclosed, backups kept 45 days
            assert "<h3>Employer CV search</h3>" in page, ed
            assert "to let employers with CV search access find them." in text, ed
            assert "backup copies of the database for up to 45 days." in text, ed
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


def test_no_personal_mailbox_and_variants_switch_with_one_constant():
    for ed in ("ie", "uk"):
        assert "rashieda" not in PN.plain_text(ed).lower()
    assert "rashieda" not in PN.sources_markdown().lower()
    assert PN.CV_SEARCH_IMPORTED == "legitimate_interests" and PN.BACKUP_RETENTION_DAYS == 45  # operator, 3 Dec 2026
    for ed in ("ie", "uk"):  # the shipped page names employer CV search and the 45-day backup period
        txt = PN.plain_text(ed)
        assert "### Employer CV search" in txt
        assert "Employers whose GreenJobs account includes CV search access" in txt
        assert "to let employers with CV search access find them." in txt
        assert "through employer CV search as described above." in txt
        assert "and in backup copies of the database for up to 45 days." in txt
    li = [x for _t, x, _s in PN.build_blocks("legitimate_interests", None) if x.startswith("Legitimate interests")]
    assert li and li[0].endswith(
        ", and, for members of the old website who have not hidden their profile, to let employers with CV search access find them."
    )
    assert any(x == "Employer CV search" for _t, x, _s in PN.build_blocks("legitimate_interests", None))
    assert not any("CV search" in x for _t, x, _s in PN.build_blocks("off", None))
    assert any(
        x.endswith("and in backup copies of the database for up to 35 days.") for _t, x, _s in PN.build_blocks("off", 35)
    )
    for bad in ("on", ""):
        try:
            PN.build_blocks(bad, None)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    for bad in (0, -1, True, "30"):
        try:
            PN.build_blocks("off", bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
