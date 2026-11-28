"""3 Dec cutover: members can find sign-in, and the optional "we have moved" notice is off unless asked for.

1. Every page of both boards with the site header carries a "Sign in" link (desktop header + phone menu) to
   {ed}/account/index.html, a file the static build ships (the Worker serves /{ed}/account* in production).
2. The notice strip is absent by default, present with --moved-notice / config.json "moved_notice": true,
   and links to the same sign-in page.
3. The Worker's frozen shell (site_assets.gen.js) carries the same header link, so Worker-rendered pages have it too.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GJ = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
FIXTURE = SRC / "data" / "_fixture.json"
sys.path.insert(0, str(GJ))

import build_site  # noqa: E402

NOTICE = "GreenJobs has a new website. Your account has moved with you: sign in with your email address."
HDR = re.compile(r'<div class="nav hdr__signin"><a href="([^"]+)">Sign in</a></div>')
MENU = re.compile(r'<dialog class="menu".*?</dialog>', re.S)


def _tmp() -> Path:
    """Builds may only write under the repo's .tmp/ (build_site.guard_output)."""
    base = REPO / ".tmp"
    base.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="gj_signin_", dir=str(base)))


@pytest.fixture
def tmp_path():
    d = _tmp()
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture(scope="module")
def site():
    root = _tmp()
    out = root / "site"
    assert build_site.build(SRC, out, editions=["ie", "uk"], fixture=FIXTURE) == 0
    yield out
    shutil.rmtree(root, ignore_errors=True)


def _pages(out: Path, ed: str):
    for p in sorted((out / ed).rglob("index.html")):
        text = p.read_text(encoding="utf-8")
        if '<header class="hdr' in text:
            yield p, text


@pytest.mark.parametrize("ed", ["ie", "uk"])
def test_every_page_has_header_and_menu_signin(site, ed):
    pages = list(_pages(site, ed))
    assert len(pages) > 10
    for p, text in pages:
        hrefs = HDR.findall(text)
        assert len(hrefs) == 1, f"{p}: one header Sign in link"
        target = (p.parent / hrefs[0]).resolve()
        assert (
            target == (site / ed / "account" / "index.html").resolve()
        ), f"{p}: Sign in goes to {ed}/account/"
        assert target.is_file(), "the static build ships the sign-in page"
        menu = MENU.search(text)
        assert menu and f'href="{hrefs[0]}">Sign in' in menu.group(
            0
        ), f"{p}: phone menu has Sign in"


def test_signin_hidden_on_phone_shown_on_desktop():
    css = (SRC / "css" / "styles.css").read_text(encoding="utf-8")
    # the header link reuses the primary-nav style: hidden below 1024px (the phone menu has it), shown above
    assert ".nav{display:none" in css and "@media (min-width:1024px){.nav{display:flex}" in css


def test_notice_off_by_default(site):
    for ed in ("ie", "uk"):
        for _p, text in _pages(site, ed):
            assert "movednote" not in text and NOTICE not in text


def test_notice_on_with_flag(tmp_path):
    out = tmp_path / "site"
    try:
        assert (
            build_site.build(
                SRC, out, editions=["ie", "uk"], fixture=FIXTURE, moved_notice=True
            )
            == 0
        )
    finally:
        build_site.MOVED_NOTICE = False
    for ed in ("ie", "uk"):
        pages = list(_pages(out, ed))
        for p, text in pages:
            m = re.search(
                r'<div class="movednote" role="note"><div class="wrap"><p>([^<]+) <a href="([^"]+)">Sign in</a></p></div></div>',
                text,
            )
            assert m, f"{p}: notice shown"
            assert m.group(1) == NOTICE
            assert (p.parent / m.group(2)).resolve() == (
                out / ed / "account" / "index.html"
            ).resolve()
            assert text.count("movednote") == 1


def test_notice_on_with_config_value(tmp_path):
    src = tmp_path / "src"
    shutil.copytree(SRC, src)
    cfg = json.loads((src / "config.json").read_text(encoding="utf-8"))
    cfg["moved_notice"] = True
    (src / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "site"
    try:
        assert build_site.build(src, out, editions=["ie", "uk"], fixture=FIXTURE) == 0
    finally:
        build_site.MOVED_NOTICE = False
    assert NOTICE in (out / "ie" / "index.html").read_text(encoding="utf-8")
    # a truthy non-boolean is not "on" (no accidental ship)
    cfg["moved_notice"] = "yes"
    (src / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    out2 = tmp_path / "site2"
    assert build_site.build(src, out2, editions=["ie", "uk"], fixture=FIXTURE) == 0
    assert NOTICE not in (out2 / "ie" / "index.html").read_text(encoding="utf-8")


def test_worker_shell_has_signin():
    gen = (GJ / "platform_worker" / "src" / "site_assets.gen.js").read_text(
        encoding="utf-8"
    )
    assert (
        'class=\\"nav hdr__signin\\"><a href=\\"{{home}}account/index.html\\">Sign in</a>'
        in gen
    )
