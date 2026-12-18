"""Bodies for the candidate-account, contact and report-a-concern pages, and the site-verification meta tags.

description: GAP J12 (returning candidates), J17 (Contact / Report a Concern) and O3 (Search Console meta
  verification). Pure data -> HTML-escaped template values; build_site.py renders src/templates/account.html,
  contact.html and report_concern.html with them (one hook line, see bodies()) and puts verification_meta()
  in the shell <head>. ops/redirects.py points the old URLs at these pages once they are in the built site.
inputs: ops/legacy_pages.json, ops/site_verification.json (copied from the live sites, URL + date inside)
outputs: none (library)
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CONTACT = HERE / "legacy_pages.json"
VERIFICATION = HERE / "site_verification.json"
EDITIONS = ("ie", "uk")
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_META_NAMES = {
    "google-site-verification",
    "verify-v1",
    "msvalidate.01",
    "facebook-domain-verification",
    "p:domain_verify",
    "yandex-verification",
}


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def _tel(num: str) -> str:
    digits = re.sub(r"[^+0-9]", "", num)
    if not digits.startswith("+"):  # an Irish national number dialled from abroad
        digits = "+353" + digits.lstrip("0")
    return digits


def context(ed: str) -> dict[str, str]:
    """Template values shared by the three pages (every value already HTML-escaped)."""
    if ed not in EDITIONS:
        raise ValueError(f"edition must be ie|uk, got {ed!r}")
    c = _read(CONTACT)[ed]
    for key in ("company", "address", "phones", "email", "grievance_email", "hours"):
        if not c.get(key):
            raise ValueError(f"legacy_pages.json {ed}: {key} is empty")
    return {
        "lp_company": _esc(c["company"]),
        "lp_address": "<br>".join(_esc(x) for x in c["address"]),
        "lp_phones": "".join(
            f'<li>{_esc(lbl)}: <a href="tel:{_tel(num)}">{_esc(num)}</a></li>'
            for lbl, num in c["phones"]
        ),
        "lp_email": _esc(c["email"]),
        "lp_grievance_email": _esc(c["grievance_email"]),
        "lp_hours": "".join(f"<li>{_esc(d)}: {_esc(h)}</li>" for d, h in c["hours"]),
        "lp_hours_zone": _esc(c.get("hours_zone") or ""),
    }


# template name -> (path under the edition, page title, description)
PAGES = {
    "account": (
        "account/index.html",
        "Sign in to your account",
        "Sign in to your GreenJobs candidate or employer account with a one-time email link: saved jobs, alerts, CV.",
    ),
    "register": (
        "account/register/index.html",
        "Create an account",
        "Create a GreenJobs candidate account: save jobs, set up job alerts, store your CV and apply in one click.",
    ),
    "register_company": (
        "account/register-company/index.html",
        "Register your company",
        "Register your company with GreenJobs to post and manage your own green jobs.",
    ),
    "contact": (
        "contact/index.html",
        "Contact GreenJobs",
        "Phone, email, address and opening hours for GreenJobs.",
    ),
    "report_concern": (
        "report-a-concern/index.html",
        "Report a concern",
        "How to raise a concern or grievance with GreenJobs, confidentially.",
    ),
}


def bodies(ed: str, short: str = "") -> dict[str, tuple[str, str, str, dict[str, str]]]:
    """{template: (rel path, title, description, body values)} for build_site.page(); short = 'IE' | 'UK'."""
    ctx = context(ed)
    tail = f" | GreenJobs {short}" if short else " | GreenJobs"
    return {
        name: (rel, title + tail, desc, dict(ctx))
        for name, (rel, title, desc) in PAGES.items()
    }


def verification_meta(ed: str) -> str:
    """The live site's verification <meta> tags for one edition; tokens checked against a strict pattern."""
    if ed not in EDITIONS:
        raise ValueError(f"edition must be ie|uk, got {ed!r}")
    out = []
    for m in _read(VERIFICATION)[ed]["meta"]:
        name, content = m["name"], m["content"]
        if name not in _META_NAMES or not _TOKEN.match(content):
            raise ValueError(f"site_verification.json {ed}: bad tag {name!r}")
        out.append(f'<meta name="{name}" content="{content}">')
    return "".join(dict.fromkeys(out))
