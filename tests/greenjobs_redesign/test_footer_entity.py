"""Diana 17 Dec (operator-approved 18 Dec): footer entity "Gaia Talent Ltd, trading as GreenJobs" on both boards.

Covers the canonical templates (_shell, chooser, 404root) and the Worker's frozen copy (site_assets.gen.js), and
keeps the 404 page's dynamic year working: its script replaces the literal "2008– " prefix with "2008–<year> ".
Revert = this file plus the template commit.
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TPL = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "templates"
GEN = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign" / "platform_worker" / "src" / "site_assets.gen.js"
ENTITY = "Gaia Talent Ltd, trading as GreenJobs"
ADDRESS = "Head Office: Ennis Digital Hub, Quin Road Business Park, Quin Road, Ennis, Co. Clare, V95 VW74, Ireland"


def _t(name: str) -> str:
    return (TPL / name).read_text(encoding="utf-8")


def test_shell_footer_entity_and_copyright():
    shell = _t("_shell.html")
    assert f"<li>{ENTITY}, {ADDRESS}</li>" in shell
    assert f"© 2008–{{{{year}}}} {ENTITY}{{{{demo_note}}}}" in shell  # dynamic year kept
    assert "{{phones}}{{emails}}" in shell  # contact details kept
    assert "GreenJobs Limited, Head Office" not in shell and "GreenJobs Ltd." not in shell


def test_chooser_copyright():
    chooser = _t("chooser.html")
    assert f"© 2008–{{{{year}}}} {ENTITY}{{{{demo_note}}}}" in chooser and "GreenJobs Ltd{{" not in chooser


def test_404root_copyright_and_dynamic_year():
    page = _t("404root.html")
    span = re.search(r'<div class="ftr__bottom">\s*<span>([^<]*)</span>', page)
    assert span, "404root footer span missing"
    assert span.group(1) == f"© 2008– {ENTITY}{{{{demo_note}}}}"
    # the inline script's replace target must still be present exactly once in the rendered span
    assert "replace('2008– ', '2008–' + new Date().getFullYear() + ' ')" in page
    rendered = span.group(1).replace("{{demo_note}}", "")
    assert rendered.count("2008– ") == 1
    assert rendered.replace("2008– ", "2008–2026 ") == f"© 2008–2026 {ENTITY}"


def test_worker_frozen_shell_matches():
    gen = GEN.read_text(encoding="utf-8")
    assert f"<li>{ENTITY}, {ADDRESS}</li>" in gen
    assert f"© 2008–{{{{year}}}} {ENTITY}{{{{demo_note}}}}" in gen
    assert "GreenJobs Limited, Head Office" not in gen
