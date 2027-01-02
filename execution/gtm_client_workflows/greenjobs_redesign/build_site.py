"""Render the GreenJobs (greenjobs.ie + greenjobs.co.uk) redesign into a static site.

description: Reads the scraped edition datasets, normalises them (canonical
  sector taxonomy from keywords, free-text regions resolved against the map's
  region table, dd/mm/yyyy dates, local logos with measured dimensions,
  sanitised employer descriptions), renders the two editions plus the root
  chooser from string templates in src/templates/, embeds the dataset where a
  page needs it, writes one page per job, sitemap, manifest and JSON-LD, runs
  `node --check` on every shipped script and `node --test` on the pure module,
  measures CSS/JS bytes against the budgets and calls validate_site before
  exiting non-zero on any breach.
inputs: --src <src dir> (templates, css, js, assets, data/{ie,uk}.json,
  data/regions_{ie,uk}.json, data/brief.md optional), --out <site dir>,
  --edition ie|uk|both, --data-fixture <json> (tests only: renders the fixture
  as both editions instead of the real files), --today YYYY-MM-DD (the build
  date; default = the dataset's "fetched" date, so a build is reproducible:
  every "ago" label, footer year, closing-date window and the closed-role
  drop are computed against it and exposed to the browser as data.today)
outputs: <out>/index.html chooser, <out>/{ie,uk}/… pages, <out>/{css,js,assets},
  <out>/.greenjobs-build marker; PASS/FAIL lines on stdout/stderr

CLI:
  python3 execution/gtm_client_workflows/greenjobs_redesign/build_site.py \
      --src deliverables/greenjobs_redesign_2026-09-22/src \
      --out deliverables/greenjobs_redesign_2026-09-22/site --edition both
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_site  # noqa: E402
from ops import legacy_pages  # noqa: E402  (account / contact / report-a-concern bodies + site-verification meta, GAP J12/J17/O3)
from ops import cms_pages  # noqa: E402  (about / testimonials / privacy / terms / cookies text from the live boards, D-49)

MARKER = ".greenjobs-build"
BUILD_ID_FILE = "gj-build.txt"  # served at /gj-build.txt: the build id release.py waits for after a Pages deploy
BUILD_ID_RE = re.compile(r"[A-Za-z0-9._-]{8,96}")
OK_MARKER = ".greenjobs-build-ok"  # written only after validate passes; holds the sha256 of the site tree (deploy gate)
PROJECT = "greenjobs_redesign_2026-09-22"
DATASET_RECORD = ".greenjobs-dataset.json"  # --data-dir builds: which dataset + date the pages came from (validate_site re-reads it; never deployed)
WORKER_PAGES_FILE = ".greenjobs-worker-pages.json"  # --latest-json builds: job pages the home links that the Worker serves
STATS_OVERLAY = ".greenjobs-stats.json"  # --stats-json builds: the /api/stats bodies written into the data-stat slots

EDITIONS = {
    "ie": {"domain": "greenjobs.ie", "lang": "en-IE", "currency": "EUR", "sym": "€", "unit": "county",
           "name": "Ireland", "short": "IE", "other": "uk", "elsewhere": "Elsewhere (UK & abroad)", "none": "Nationwide",
           "remote": "Remote", "legacy_none": "Nationwide / remote",  # GRE-1: the one combined region, now two (split_regions)
           "outside_words": ["united kingdom", "uk", "england", "scotland", "wales", "northern ireland", "london"]},
    "uk": {"domain": "greenjobs.co.uk", "lang": "en-GB", "currency": "GBP", "sym": "£", "unit": "region",
           "name": "the UK", "short": "UK", "other": "ie", "elsewhere": "Ireland & abroad", "none": "UK-wide",
           "remote": "Remote", "legacy_none": "UK-wide / remote",
           "outside_words": ["ireland", "dublin", "cork", "galway", "limerick"]},
}

# Canonical sector taxonomy. Order = priority; keywords are matched as whole
# words (case-insensitive) against the raw sector labels, title, summary and
# description. Colours: the warm-earth data set (sky, honey, sage, clay,
# terracotta and their deeper cuts); the third field says the swatch is dark
# enough to carry light text.
# The vocabularies (sectors + keywords + colours, job-type canon, contract,
# workplace and level labels) are FROZEN in one versioned file shared with the
# platform Worker, the staff console and the import classifier (2026-11-20):
# platform_worker/src/taxonomy.json. Edit that file, never a copy here.
TAXONOMY_PATH = Path(__file__).resolve().parent / "platform_worker" / "src" / "taxonomy.json"
# Release E: the one definition of a test / internal company (name prefix), shared with the Worker (render/lib.js).
TEST_EMPLOYER_RE = re.compile(json.loads((TAXONOMY_PATH.parent / "test_employers.json").read_text(encoding="utf-8"))["name_prefix_re"], re.I)


def is_test_employer(name: Any) -> bool:
    """A test / internal company: never in a public strip, list, link or company page."""
    return bool(TEST_EMPLOYER_RE.search(str(name or "")))
FROZEN_TAXONOMY: dict[str, Any] = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
TAXONOMY: list[tuple[str, str, bool, list[str]]] = [(s["name"], s["color"], bool(s["dark"]), list(s["keywords"])) for s in FROZEN_TAXONOMY["sectors"]]
BUILT_ENV = "Built environment & energy efficiency"
PRIMARY_MIN = 2  # score a sector needs before a job carries it
# Secondary tags (R010/R087, 2026-09-28): a civil/highways role was carrying
# "Built environment", "Sustainability & ESG" or "Policy" on two stray body
# hits. A secondary now needs SECONDARY_MIN and at least a third of the
# primary's score, and a job carries at most MAX_SECONDARY of them.
SECONDARY_MIN = 3
SECONDARY_RATIO = 3  # secondary * SECONDARY_RATIO >= primary
MAX_SECONDARY = 2
# Scoring weights (panel 08, 2026-09-28): the raw site sector labels are the
# weakest signal (the IE site tags roles with up to nine labels, the UK site
# with none, and the two editions must agree), the title the strongest, and
# the employer name counts double so "Grundon Waste Management" reads as Waste.
SECTOR_W = {"raw": 0, "title": 3, "employer": 2, "summary": 2, "body": 1}  # raw labels break ties only

# Currency (Keith B2, 2026-09-28). Salaries are always shown in the currency the
# employer advertised. When that differs from the edition's currency a label
# "advertised in euros/sterling" plus an approximate equivalent is added, using this
# fixed rate. Comparisons (salary filter, medians, bands) annualise into the
# edition currency at the same rate. Mirrored in lib.js (FX).
FX_GBP_EUR = 1.17  # 1 GBP = 1.17 EUR, fixed 2026-09-28
CUR_NAME = {"EUR": "euros", "GBP": "sterling", "USD": "US dollars"}
CUR_SYM = {"EUR": "€", "GBP": "£", "USD": "$"}

# Location class (Keith B3). Derived from the location/region text only; the
# word "remote" may also come from title, summary or job type.
LOC_LABEL = {"ie": "Ireland", "uk": "UK", "ni": "Northern Ireland", "remote": "Remote", "cross": "Ireland & UK", "intl": "International", "unspecified": "Location not stated"}
# Which classes an edition's board carries (B5). Keith, 2026-09-28: "UK-only
# roles also appear prominently on the Irish board with salaries converted
# into euros. I would: retain salaries in their original advertised currency;
# clearly label UK, Ireland, remote and cross-border positions; allow users to
# exclude UK opportunities." So the IE board keeps everything (UK roles carry
# a "UK" badge, sterling figures come from the greenjobs.co.uk twin, see
# sterling_twins(), and the "Hide UK/abroad-only roles" toggle hides them);
# the UK board excludes Ireland-only and international roles outright.
EDITION_INCLUDES = {"ie": {"ie", "uk", "ni", "remote", "cross", "intl", "unspecified"}, "uk": {"uk", "ni", "remote", "cross", "unspecified"}}
# "Hide UK/abroad-only" / "Hide Ireland/abroad-only" toggle keeps these classes (B4).
EDITION_HOME = {"ie": ["ie", "cross", "remote"], "uk": ["uk", "ni", "cross", "remote"]}
EDITION_HOST = {"ie": "greenjobs.ie", "uk": "greenjobs.co.uk"}
STERLING_SOURCE = "greenjobs.co.uk listing"
STERLING_NOTE = "Salary figure taken from the same advert on greenjobs.co.uk, where it is advertised in sterling."
UNVERIFIED_SOURCE = "greenjobs.ie listing (UK-located role)"  # visual N6 / R011: euro figures scraped from greenjobs.ie for a UK-only role with no sterling twin
UNVERIFIED_NOTE = "Salary as listed on greenjobs.ie; the advertiser may pay in sterling"


def salary_source_line(j: dict[str, Any]) -> str:
    """The visitor-facing 'Salary source' sentence for a role, or ''."""
    src = j.get("currency_source") or ""
    if src == UNVERIFIED_SOURCE:
        return UNVERIFIED_NOTE
    if src == STERLING_SOURCE:
        return STERLING_NOTE
    return f"Advertised in sterling on the {src}" if src else ""
UK_WORDS = ["united kingdom", "uk", "england", "scotland", "wales", "great britain", "britain", "london", "manchester", "birmingham", "leeds", "bristol", "glasgow", "edinburgh", "cardiff"]
# Northern Ireland place words: the full alias list of the "Northern Ireland"
# row in regions_uk.json (Enniskillen, Bangor NI, Co. Down …) when that file
# is readable at import, else this seed. Aliases that collide with a Welsh or
# English town (Bangor, Newport) are only accepted in their qualified form.
_NI_SEED = ["northern ireland", "belfast", "derry", "londonderry", "antrim", "armagh", "fermanagh", "tyrone", "lisburn", "newry", "co. down", "county down", "enniskillen", "bangor ni", "bangor co. down", "bangor, co. down"]
_NI_AMBIGUOUS = {"down", "ni", "bangor", "newport"}


def _load_ni_words() -> list[str]:
    path = Path(__file__).resolve().parents[3] / "deliverables" / PROJECT / "src" / "data" / "regions_uk.json"
    words = list(_NI_SEED)
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
        for alias in table["regions"].get("Northern Ireland", []):
            w = alias.lower()
            if w not in _NI_AMBIGUOUS and w not in words:
                words.append(w)
    except (OSError, ValueError, KeyError):
        pass  # the seed list is enough; loc_class also receives ni_places from the src tree at build time
    return words


NI_WORDS = _load_ni_words()
FOREIGN_WORDS = ["switzerland", "zurich", "germany", "berlin", "france", "paris", "netherlands", "amsterdam", "belgium", "brussels", "spain", "italy", "denmark", "copenhagen", "norway", "sweden", "finland", "austria", "portugal", "poland", "usa", "united states", "canada", "australia", "new zealand", "india", "singapore", "europe", "worldwide", "international", "global", "ukraine", "kyiv"]
REMOTE_WORDS = ["remote", "home based", "home-based", "work from home", "working from home", "wfh"]

# Recruitment agencies (Keith D1). Rule: the named agencies plus any employer
# whose name contains a staffing word. "Consultancy" alone is not a staffing
# word (environmental consultancies are direct employers).
AGENCY_NAMES: set[str] = set(FROZEN_TAXONOMY["agency"]["names"])
AGENCY_DISPLAY = {"chm recruit": "CHM Recruit", "gaia talent": "Gaia Talent", "mattinson partnership": "Mattinson Partnership"}  # real casing when no live role carries the name (visual 25)
AGENCY_WORDS: list[str] = list(
    FROZEN_TAXONOMY["agency"]["words"]
)  # "partnership" dropped 2026-09-28 (Mattinson is in AGENCY_NAMES)

WORKPLACE_LABEL: dict[str, str] = dict(FROZEN_TAXONOMY["workplace"])
LEVEL_ORDER: list[str] = list(FROZEN_TAXONOMY["levels"])  # level_of() labels, facet order
# One "Contract" facet (visual 31, 2026-09-28): the scraped job type folds into
# these tags (Home Based -> workplace=remote via REMOTE_WORDS); the URL param
# `type` stays as an alias in lib.js normaliseState().
CONTRACT_LABEL: dict[str, str] = dict(FROZEN_TAXONOMY["contract"])

# 3 Dec cutover: every member signs in by an emailed link at /{ed}/account/ (the Worker's /ie/account*, /uk/account*
# routes; the static build ships account/index.html, the sign-in form, at the same path). _shell.html carries the header
# "Sign in" link literally ({{home}}account/index.html) so the Worker's job pages get it too.
SIGNIN_PATH = "account/index.html"
# The optional site-wide "we have moved" notice: OFF unless --moved-notice or src/config.json "moved_notice": true
# (nothing ships until the client approves the wording). Neutral, factual placeholder text.
MOVED_NOTICE_TEXT = "GreenJobs has a new website. Your account has moved with you: sign in with your email address."
MOVED_NOTICE = False  # set by build()

NAV = [("jobs/index.html", "Jobs"), ("sectors/index.html", "Sectors"), ("insights/index.html", "Salary explorer"),
       ("compass/index.html", "Career compass"), ("employers/index.html", "Employers")]
PAGES_FOR_SITEMAP = ["index.html", "jobs/index.html", "sectors/index.html", "insights/index.html", "compass/index.html", "employers/index.html", "guides/index.html", "guides/salary-guide/index.html"] + [f"{s}/index.html" for s in cms_pages.PAGES]  # + about/testimonials/privacy/terms/cookies (D-49)
# Pages that exist at the same path in both editions get hreflang pairs (G1).
SHARED_PATHS = set(PAGES_FOR_SITEMAP)

# Every page path that exists in both editions gets an hreflang pair; landing
# slugs differ per edition and job ids differ, so those carry a canonical only.
PAIRED_PATHS = SHARED_PATHS | {"dashboard/index.html", "for-keith/index.html"}

# SEO landing pages (G2): slug per edition, heading, and a predicate over the
# normalised job. A page with no matching live role is not built.
RENEWABLE_SECTORS = {"Wind energy", "Solar energy", "Renewable energy & storage"}
SUSTAINABILITY_SECTORS = {"Sustainability & ESG", "Climate & carbon"}
ECOLOGY_SECTOR = "Ecology, nature recovery & biodiversity"
LANDINGS: dict[str, list[dict[str, Any]]] = {
    "ie": [
        {"slug": "ecology-jobs-ireland", "h1": "Ecology jobs in Ireland", "kind": "sector", "sectors": {ECOLOGY_SECTOR}, "topic": "ecology, nature recovery and biodiversity"},
        {"slug": "environmental-jobs-dublin", "h1": "Environmental jobs in Dublin", "kind": "region", "region": "Dublin", "topic": "environmental"},
        {"slug": "renewable-energy-jobs-ireland", "h1": "Renewable energy jobs in Ireland", "kind": "sector", "sectors": RENEWABLE_SECTORS, "topic": "renewable energy"},
        {"slug": "sustainability-jobs-ireland", "h1": "Sustainability jobs in Ireland", "kind": "sector", "sectors": SUSTAINABILITY_SECTORS, "topic": "sustainability, climate and carbon"},
    ],
    "uk": [
        {"slug": "ecology-jobs-uk", "h1": "Ecology jobs in the UK", "kind": "sector", "sectors": {ECOLOGY_SECTOR}, "topic": "ecology, nature recovery and biodiversity"},
        {"slug": "environmental-jobs-london", "h1": "Environmental jobs in London", "kind": "region", "region": "London", "topic": "environmental"},
        {"slug": "renewable-energy-jobs-uk", "h1": "Renewable energy jobs in the UK", "kind": "sector", "sectors": RENEWABLE_SECTORS, "topic": "renewable energy"},
        {"slug": "sustainability-jobs-uk", "h1": "Sustainability jobs in the UK", "kind": "sector", "sectors": SUSTAINABILITY_SECTORS, "topic": "sustainability, climate and carbon"},
    ],
}
# Landing pages exist under an edition-specific slug; these are the hreflang
# twins (R055). Every other paired path is the same path in both editions.
# A landing page named "… in Ireland" / "… in Dublin" lists only the roles the board's "Hide UK/abroad-only"
# toggle keeps (IE: ie/cross/remote; UK: uk/ni/cross/remote); a London role never sits under "Ecology jobs in Ireland" (round 4).
LANDING_LOC = {k: set(v) for k, v in EDITION_HOME.items()}  # the board's "only" toggle set, so "Open these N roles" shows the same N
LANDING_PAIRS = {"ecology-jobs-ireland": "ecology-jobs-uk", "renewable-energy-jobs-ireland": "renewable-energy-jobs-uk",
                 "sustainability-jobs-ireland": "sustainability-jobs-uk", "environmental-jobs-dublin": "environmental-jobs-london"}


def paired_paths(paths_by_ed: dict[str, set[str]]) -> dict[str, dict[str, str]]:
    """{edition: {own path: twin path in the other edition}} for every path
    built in both editions, plus the landing slug pairs when both twins are built."""
    if len(paths_by_ed) != 2:
        return {k: {} for k in paths_by_ed}
    ie, uk = paths_by_ed["ie"], paths_by_ed["uk"]
    out: dict[str, dict[str, str]] = {"ie": {p: p for p in ie & uk}, "uk": {p: p for p in ie & uk}}
    for ie_slug, uk_slug in LANDING_PAIRS.items():
        a, b = f"{ie_slug}/index.html", f"{uk_slug}/index.html"
        if a in ie and b in uk:
            out["ie"][a] = b
            out["uk"][b] = a
    return out


MULTI_COUNT_NOTE = "A role advertised in several {units} or sectors is counted in each, so totals can exceed the number of live roles."

_MEASURED: dict[Path, tuple[int, int]] = {}


# ------------------------------------------------------------------ helpers

def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def qs(value: str) -> str:
    return esc(quote(str(value), safe=""))


def json_ld(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def json_embed(payload: Any) -> str:
    """JSON inside a <script type=application/json>: only `<` needs neutralising."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


# E06 / D-06: Strategies' HideContactDetails. Mirrors platform_worker/src/render/sanitise.js redactContacts(): every
# e-mail address, mailto:/tel: link and phone number (a run from +, 0 or (0 with 9-15 digits) leaves the advert.
CONTACT_WITHHELD = "[contact details withheld: apply through GreenJobs]"
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+|\(?0)[\d\s().-]{8,22}\d")
_CONTACT_LINK_RE = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']?\s*(?:mailto|tel):[^>]*>[\s\S]*?</a\s*>""", re.I)


def redact_contacts(markup: str) -> str:
    out = _CONTACT_LINK_RE.sub(CONTACT_WITHHELD, str(markup or ""))
    out = _EMAIL_RE.sub(CONTACT_WITHHELD, out)
    return _PHONE_RE.sub(lambda m: CONTACT_WITHHELD if 9 <= sum(c.isdigit() for c in m.group(0)) <= 15 else m.group(0), out)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s or "x"


def parse_date(raw: Any) -> str:
    """dd/mm/yyyy, yyyy-mm-dd or ISO datetime -> yyyy-mm-dd; '' when unknown."""
    if not raw:
        return ""
    s = str(raw).strip()
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return m.group(0)
    return ""


def strip_tags(markup: str) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", markup or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


_ATTR = re.compile(r"""\s+([a-zA-Z:-]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?""")


_KEEP_TAGS = {
    "p",
    "br",
    "ul",
    "ol",
    "li",
    "b",
    "strong",
    "i",
    "em",
    "u",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "a",
    "div",
    "span",
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
    "blockquote",
    "hr",
    "sup",
    "sub",
}
_DROP_WITH_CONTENT = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "form",
    "input",
    "button",
    "svg",
    "video",
    "audio",
    "math",
    "textarea",
    "select",
    "noscript",
    "template",
    "title",
    "xmp",
    "noembed",
    "noframes",
    "plaintext",
    "applet",
    "frameset",
}
_RAW_TEXT = {
    "script",
    "style",
    "textarea",
    "title",
    "xmp",
    "noembed",
    "noframes",
    "plaintext",
    "noscript",
}
_TAG_OPEN = re.compile(r"<(/?)((?:(?:[ovwxmOVWXM]|[sS][tT]1):)?[a-zA-Z][a-zA-Z0-9]*)(?=[\s/>]|<)")
# Unknown INLINE tags are dropped without a space (a browser shows their text inline, in the same word); every other
# unknown tag is a block or a break and still becomes a space so words never glue across it. Same set as sanitise.js.
_INLINE_UNKNOWN = {"font", "small", "big", "s", "strike", "del", "ins", "mark", "code", "tt", "abbr", "acronym", "cite",
                   "q", "label", "kbd", "samp", "var", "time", "nobr", "bdi", "bdo", "wbr", "dfn", "data", "ruby", "rt", "rp",
                   "o:p", "st1:place"}


def _safe_href(body: str, base_url: str) -> str:
    href = ""
    for am in _ATTR.finditer(body or ""):
        if am.group(1).lower() == "href":
            href = (
                am.group(0).split("=", 1)[1].strip().strip("\"'")
                if "=" in am.group(0)
                else ""
            )
    if not href or re.match(r"^\s*(javascript|data|vbscript|file):", href, re.I):
        return ""
    absu = urljoin(base_url, html.unescape(href))
    try:
        scheme = urlsplit(absu).scheme.lower()
    except ValueError:
        return ""
    return (
        absu
        if scheme in {"http", "https", "mailto", "tel"}
        and absu.startswith(("http://", "https://", "mailto:", "tel:"))
        else ""
    )


def rebuild_allowed(markup: str, base_url: str) -> str:
    """B3 R2-01 (stored XSS, QA round 2): the output is REBUILT from a tokenizer over the allow-list, never edited
    in place. Every "<" either becomes one of our own normalised tags (allow-listed name, no attribute but a parsed
    http(s)/mailto/tel href) or is emitted as "&lt;"; text never carries a "<", so no removal can splice a tag back
    together ("<script/x>", "<scr<b></b>ipt>"). Same algorithm as platform_worker/src/render/sanitise.js.
    """
    s = (markup or "").replace("\0", "")
    lower = s.lower()
    n = len(s)
    out: list[str] = []
    i = 0
    while i < n:
        lt = s.find("<", i)
        if lt < 0:
            out.append(s[i:])
            break
        out.append(s[i:lt])
        i = lt
        if s.startswith("<!--", i):
            e = s.find("-->", i + 4)
            out.append(" " if e >= 0 else "&lt;")
            i = e + 3 if e >= 0 else i + 1
            continue
        m = _TAG_OPEN.match(s, i)
        # "<scr<b>" stays text (a hostile split); only a CLOSING "</b</p>" is the malformed end tag a browser swallows whole
        gt = s.find(">", m.end()) if m and (m.group(1) == "/" or s[m.end()] != "<") else -1
        if not m or gt < 0:  # a "<" that never forms a tag is text
            out.append("&lt;")
            i += 1
            continue
        if s[m.end()] == "<":  # "</b</p>": a browser reads this as ONE malformed tag up to the next ">" and shows nothing
            i = gt + 1
            continue
        closing, tag, body = m.group(1) == "/", m.group(2).lower(), s[m.end() : gt]
        i = gt + 1
        if not closing and tag in _DROP_WITH_CONTENT:
            c = lower.find("</" + tag, i)
            if c >= 0:
                e = s.find(">", c)
                i = n if e < 0 else e + 1
            elif tag in _RAW_TEXT:
                i = n
            out.append(" ")
            continue
        if tag in _INLINE_UNKNOWN or tag.startswith("st1:"):  # <font>W</font><font>elcome</font> is one word: a space here split it on the page
            continue
        if tag not in _KEEP_TAGS:
            out.append(" ")
            continue
        if tag in {"h1", "h2"}:
            tag = "h3"
        if closing:
            out.append(f"</{tag}>")
            continue
        href = _safe_href(body, base_url) if tag == "a" else ""
        out.append(
            f'<a href="{esc(href)}" rel="noopener nofollow">' if href else f"<{tag}>"
        )
    return "".join(out)


def sanitise_html(markup: str, base_url: str) -> str:
    """Employer-authored HTML: keep structure, drop scripts, media, event
    handlers, styles and every attribute except a safe absolute href."""
    editor = has_editor_mark(markup)
    out = rebuild_allowed(markup, base_url)
    out = re.sub(r"[ \t]+", " ", out)
    out = divs_to_paragraphs(out)
    if not editor:
        out = unwrap_bold_lines(out)
    out = bullets_to_lists(out)
    out = collapse_blank_lines(out).strip()
    out = facts_list(out)
    return out if editor else plain_headings(out)


# Mirror of render/sanitise.js EDITOR_MARK / hasEditorMark: an edited console Save prefixes the description with this
# comment (provenance, not markup shape). Its bold lines and headings are deliberate, so the import clean-ups
# (unwrap_bold_lines, plain_headings) skip it; rebuild_allowed drops the comment, so it never reaches a page.
EDITOR_MARK = "<!--gje-->"


def has_editor_mark(markup: str) -> bool:
    return str(markup or "").lstrip(" \t\r\n").startswith(EDITOR_MARK)


def divs_to_paragraphs(markup: str) -> str:
    """Editors that emit one <div> per line (human-eye r2 #7) become one <p>
    per line; a <p> that only wraps <div>s collapses into them."""
    # A sentence the editor wrapped across two <div>s ("...joined-up arboricultural and</div><div>ecological advice")
    # is one line: a <div> ending in a lowercase letter or comma, followed by one starting lowercase (eye r2 m4).
    # Only editor <div> lines: separate <p>s ("<p>• two</p><p>a - b</p>") stay separate.
    out = MID_SENTENCE_BREAK.sub(r"\1 ", markup or "")
    out = re.sub(r"</?div>", lambda m: "</p>" if m.group(0).startswith("</") else "<p>", out)
    for pat, rep in ((r"<p>(?:\s|&nbsp;|&#160;)*<p>", "<p>"), (r"</p>(?:\s|&nbsp;|&#160;)*</p>", "</p>")):
        while re.search(pat, out):
            out = re.sub(pat, rep, out)
    return out


MID_SENTENCE_BREAK = re.compile(r"([a-z,])[ \t]*</div>[ \t]*<div>[ \t]*(?=[a-z])")


_SHORT_LINE = re.compile(r"<p>((?:(?!</p>|<br>|<ul|<h3).){1,90}?)</p>", re.S)


def facts_list(markup: str) -> str:
    """An advert that opens with three or more short lines, at least one of them
    'Label: value' ('Location: Remote', '32-40 hours per week', human-eye r2 #7),
    renders them as one compact list."""
    pos, items = 0, []
    while True:
        m = _SHORT_LINE.match(markup, pos)
        if not m or "<" in re.sub(r"</?(?:strong|b|em|i)>", "", m.group(1)):
            break
        # a sentence of body copy (no 'Label:', ends . ! ?) ends the block; it is never a fact (test_build r2 #7)
        if ":" not in m.group(1) and re.search(r"[.!?]\s*$", re.sub(r"<[^>]+>", "", m.group(1))):
            break
        items.append(m.group(1).strip())
        pos = m.end()
    if len(items) < 3 or not any(":" in i for i in items):  # a 'Label: value' block, not three short sentences
        return markup
    return '<ul class="facts">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>" + markup[pos:]


_HEADING_LINE = re.compile(r"<p>((?:[A-Z][A-Za-z'&/-]*)(?: (?:[A-Za-z'&/-]+)){0,4})</p>(?=\s*(?:<[uo]l>|<p>[^<]{20,}))")


def plain_headings(markup: str) -> str:
    """'The Role', 'About You': a short capitalised line without end punctuation,
    followed by body copy, is a heading (human-eye r2 #14)."""
    return _HEADING_LINE.sub(lambda m: f"<h3>{m.group(1)}</h3>", markup)


_BULLET_LINE = re.compile(r"^\s*(?:[*\u2022\u00b7\u25aa\u2013-]|&bull;|&#8226;)\s+(.*\S)\s*$", re.S)
_LINE_SEPS = {"<p>", "</p>", "<br>", "<div>", "</div>"}


def bullets_to_lists(markup: str) -> str:
    """Lines that start with '* ', '• ' or '- ' (employers paste plain-text
    bullets, human-eye r1 #4/#9) become a real <ul>; consecutive bullet lines
    join one list whether they are separated by <br> or by their own <p>."""
    tokens = re.split(r"(</?p>|<br>|</?div>)", markup or "")
    out: list[str] = []
    items: list[str] = []
    held: list[str] = []

    def flush() -> None:
        if not items:
            return
        if out and out[-1] == "<p>":
            out.pop()  # the list replaces the paragraph that held the bullets
            if held and held[0] == "</p>":
                held.pop(0)
        out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
        items.clear()

    for t in tokens:
        if t in _LINE_SEPS:
            (held if items else out).append(t)
            continue
        m = _BULLET_LINE.match(t)
        if m:
            items.append(m.group(1).strip())
            held.clear()  # separators between two bullet lines are dropped
            continue
        if not t.strip() and items:
            continue
        flush()
        out.extend(held)
        held.clear()
        out.append(t)
    flush()
    out.extend(held)
    return "".join(out)


def unwrap_bold_lines(markup: str) -> str:
    """<strong>/<b> wrapping a whole line (every line of some adverts arrives
    bold, human-eye r1 #32) is dropped; emphasis inside a line stays."""
    line = r"(?<=<p>)|(?<=<br>)|(?<=<li>)|^"
    out = re.sub(r"<(strong|b)>((?:\s|<br>|&nbsp;|&#160;)*)</\1>", r"\2", markup or "")  # bold wrapping only a line break
    return re.sub(rf"(?:{line})\s*<(strong|b)>((?:(?!</?(?:strong|b)>).)*?)</\1>\s*(?=<br>|</p>|</li>|$)", r"\2", out, flags=re.S)


def collapse_blank_lines(markup: str) -> str:
    """No empty paragraphs, no run of more than two <br>, no blank line
    between paragraphs (human-eye r1 #32)."""
    # an empty <p></p> between two bare text runs (uk:strat:11351936) is the only thing separating them: keep it as a
    # blank line (same rule as sanitise.js collapseBlankLines)
    out = re.sub(r"([^>\s])[ \t]*<p>(?:\s|&nbsp;|&#160;|<br>)*</p>[ \t]*(?=[^<\s])", r"\1<br><br>", markup or "")
    out = re.sub(r"<p>(?:\s|&nbsp;|&#160;|<br>)*</p>", "", out)
    out = re.sub(r"(<p>)(?:\s*<br>)+\s*", r"\1", out)
    out = re.sub(r"\s*(?:<br>\s*)+(</p>)", r"\1", out)
    out = re.sub(r"(</p>|</ul>|</ol>|</h3>)(?:\s*<br>)+\s*", r"\1", out)
    return re.sub(r"(\s*<br>\s*){3,}", "<br><br>", out)


def tidy_text(text: str) -> str:
    """Import normalisation of a title or place: 'UK/ Ireland' -> 'UK/Ireland'
    (human-eye r1 #19), one space between words."""
    text = re.sub(r"(\w)/\s+(\w)", r"\1/\2", str(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def image_size(path: Path) -> tuple[int, int]:
    """Intrinsic pixel size for png/gif/jpeg/svg; a sane default otherwise."""
    try:
        head = path.read_bytes()
    except OSError:
        return (200, 80)
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        w, h = struct.unpack(">II", head[16:24])
        return (w, h)
    if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
        w, h = struct.unpack("<HH", head[6:10])
        return (w, h)
    if head[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                i += 1
                continue
            marker = head[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", head[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", head[i + 5:i + 9])
                return (w, h)
            i += 2 + seg
    if path.suffix.lower() == ".svg":
        text = head[:2000].decode("utf-8", "replace")
        vb = re.search(r'viewBox="[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', text)
        if vb:
            return (max(1, int(float(vb.group(1)))), max(1, int(float(vb.group(2)))))
    return (200, 80)


def _measure(path: Path) -> tuple[int, int]:
    hit = _MEASURED.get(path)
    if hit is None:
        raw = path.read_bytes()
        hit = (len(raw), len(gzip.compress(raw, 9)))
        _MEASURED[path] = hit
    return hit


def _kb(n: int) -> str:
    return f"{n / 1024:.1f}&nbsp;KB"


# ------------------------------------------------------------------ normalisation

def _word_hits(text: str, words: list[str], phrase_weight: int = 1) -> int:
    """Number of keywords present as whole words. A multi-word keyword is a
    more specific signal ("environmental engineer" vs "environmental"), so
    callers may weight phrase hits higher."""
    hits = 0
    for w in words:
        if _whole_word(text, w):
            hits += phrase_weight if " " in w else 1
    return hits


_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")


def _whole_word(text: str, w: str) -> bool:
    """Same answer as re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text), without a regex.
    The per-call regex (one per keyword, ~220 taxonomy words plus geo/remote words) overflowed re's cache and,
    even compiled, the lookbehind scanned every position: a real jobs import took >30 min per site (2026-11-28)."""
    n, i = len(w), text.find(w)
    while i != -1:
        j = i + n
        if (i == 0 or text[i - 1] not in _ALNUM) and (j == len(text) or text[j] not in _ALNUM):
            return True
        i = text.find(w, i + 1)
    return False


def assign_sectors(job: dict[str, Any]) -> list[str]:
    """Up to three canonical sectors, best first. Title, employer name and
    summary carry the weight (SECTOR_W); the raw site labels count once so
    the IE and UK copies of one advert land in the same sector."""
    raw = " ".join(job.get("sectors") or []).lower()
    title = str(job.get("title") or "").lower()
    employer = str(job.get("employer") or "").lower()
    summary = str(job.get("summary") or "").lower()
    body = strip_tags(str(job.get("description_html") or ""))[:3000].lower()
    scored: list[tuple[int, int, int, str]] = []
    raw_named: dict[str, int] = {}
    for pos, (name, _, _, words) in enumerate(TAXONOMY):
        raw_hits = _word_hits(raw, words)
        raw_named[name] = raw_hits
        score = (SECTOR_W["raw"] * raw_hits + SECTOR_W["title"] * _word_hits(title, words, 2) + SECTOR_W["employer"] * _word_hits(employer, words, 2)
                 + SECTOR_W["summary"] * _word_hits(summary, words, 2) + SECTOR_W["body"] * _word_hits(body, words))
        if score >= PRIMARY_MIN:
            scored.append((-score, -raw_hits, pos, name))
    scored.sort()
    if not scored:
        return ["Environmental science & consulting"]
    primary = -scored[0][0]
    # Round 4 (panel v2): a sector whose keyword sits in the TITLE stays a
    # secondary whatever the ratio ("Coastal Engineering PM" keeps Water,
    # "Solar PV Designer" keeps Renewable); the ratio guard only prunes
    # body-only hits.
    top = scored[0][3]

    def keep(name: str, score: int) -> bool:
        if _title_hit(name, title):
            return True  # the title names it
        if name in ENERGY_FAMILY and raw_named.get(name) and score >= SECONDARY_MIN:
            return True  # the source site's own energy label names it (IE adverts; the generic Sustainable/Policy labels stay ratio-gated)
        if top in ENERGY_FAMILY and name in ENERGY_FAMILY:
            return True  # wind / solar / renewable / networks roles overlap by nature
        return score >= SECONDARY_MIN and score * SECONDARY_RATIO >= primary and _secondary_ok(name, title, summary, body)
    return [top] + [name for neg, _, _, name in scored[1:] if keep(name, -neg)][:MAX_SECONDARY]


ENERGY_FAMILY = {"Wind energy", "Solar energy", "Renewable energy & storage", "Energy networks & utilities"}


def _title_hit(name: str, title: str) -> bool:
    words = next(w for n, _, _, w in TAXONOMY if n == name)
    return _word_hits(title, words) > 0


def _secondary_ok(name: str, title: str, summary: str, body: str) -> bool:
    """Built environment as a secondary needs a title hit or at least three
    distinct keywords in the description (summary + body); "an engineering and
    built environment consultancy" describes the employer, not the role (R010)."""
    if name != BUILT_ENV:
        return True
    words = next(w for n, _, _, w in TAXONOMY if n == name)
    return bool(_word_hits(title, words) or _word_hits(summary + " " + body, words) >= 3)


def _job_text(job: dict[str, Any], body_chars: int = 2500) -> str:
    return " ".join(str(job.get(k) or "") for k in ("title", "type", "summary")).lower() + " " + strip_tags(str(job.get("description_html") or ""))[:body_chars].lower()


_IRELAND_RE = re.compile(r"(?<![a-z])(?:republic of )?ireland(?![a-z])")
# "UK/Ireland", "UK & Ireland", "Ireland/UK", "remote from the UK or Ireland"
# in the title or summary name both islands, whatever the scraped region says (R012).
_CROSS_SEP = r"\s*(?:/|&|and|or|\+|,|-|–|—)\s*"  # "UK/Ireland", "UK, Ireland", "UK-Ireland", "Ireland – UK"
CROSS_RE = re.compile(r"(?<![a-z])(?:uk|united kingdom|britain|great britain)" + _CROSS_SEP + r"(?:the\s+)?(?:republic of\s+)?ireland(?![a-z])"
                      r"|(?<![a-z])(?:republic of\s+)?ireland" + _CROSS_SEP + r"(?:the\s+)?(?:uk|united kingdom|britain|great britain)(?![a-z])", re.I)
CROSS_SUMMARY_CHARS = 300  # only the title and the opening of the summary count: "offices in the UK and Ireland" is employer boilerplate


def cross_text(job: dict[str, Any]) -> str:
    return str(job.get("title") or "") + " | " + str(job.get("summary") or "")[:CROSS_SUMMARY_CHARS]


def loc_class(job: dict[str, Any], ie_places: list[str] | None = None, uk_places: list[str] | None = None, ed_key: str = "", ni_places: list[str] | None = None) -> str:
    """ie | uk | ni | remote | cross | intl | unspecified, from the location
    and region fields (plus 'remote' anywhere). Both islands named -> cross.
    Neither named -> remote if the role says so, else the scraped country;
    nothing at all -> unspecified (kept on both boards, labelled as such).

    On the IE edition the scraped region is the site's own facet ("Ireland" or
    "Ireland, United Kingdom" on nearly every advert), so it is not a UK
    signal there: a UK signal must come from the location text (panel 08)."""
    loc = str(job.get("location") or "").lower()
    reg = str(job.get("region") or "").lower()
    if CROSS_RE.search(cross_text(job)):
        return "cross"
    ni_words = NI_WORDS + [w for w in (ni_places or []) if w not in NI_WORDS]
    uk_words = UK_WORDS + list(uk_places or [])
    ie_words = ["dublin", "cork", "galway", "limerick", "waterford"] + list(ie_places or [])
    if ed_key == "ie":
        reg_for_uk = ""  # the IE facet string never names a UK place on purpose
        reg_for_ie = ""  # and a bare "Ireland" there says nothing about the advert
    else:
        reg_for_uk = reg_for_ie = reg
    has_ni = _word_hits(loc + " , " + reg, ni_words) > 0
    # NI phrases are blanked before the GB check so "Bangor, Co. Down" is not
    # also the Welsh Bangor (the ambiguous bare aliases live in _NI_AMBIGUOUS).
    uk_text = loc + " , " + reg_for_uk
    for w in sorted(ni_words, key=len, reverse=True):
        uk_text = re.sub(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", " ", uk_text)
    has_uk = _word_hits(uk_text, uk_words) > 0
    geo_ie = re.sub(r"northern\s+ireland", " ", loc + " , " + reg_for_ie)
    has_ie = bool(_IRELAND_RE.search(geo_ie)) or _word_hits(geo_ie, ie_words) > 0
    has_remote = _word_hits(loc + " " + reg + " " + _job_text(job, 0), REMOTE_WORDS) > 0
    country = str(job.get("country") or "").lower()
    foreign = _word_hits(loc + " , " + reg + " , " + country, FOREIGN_WORDS) > 0
    if has_ie and (has_uk or has_ni):
        return "cross"
    if has_ni and not has_uk:
        return "ni"
    if has_uk:
        return "uk"
    if has_ie:
        return "ie"
    # GRE-1: the edition's nationwide bucket named as the location or a region; ticked with Remote it stays home
    home = str((EDITIONS.get(ed_key) or {}).get("none") or "").lower()
    named = {x.strip() for x in reg.split(",")}
    if home and home in named and "remote" in named:
        return ed_key
    if has_remote:
        return "remote"
    if home and (home in named or loc.strip() == home):
        return ed_key
    if foreign:
        return "intl"
    if not loc.strip() and not country.strip():
        return "unspecified"
    if "ireland" in country and "northern" not in country:
        return "ie"
    if _word_hits(country, ["united kingdom", "uk", "britain", "great britain", "england", "scotland", "wales"]):
        return "uk"
    return "intl"


def workplace_of(job: dict[str, Any]) -> str:
    """office | hybrid | remote | site | unspecified, from keywords in the text."""
    t = _NOT_OFFICE_RE.sub(" ", _job_text(job))
    if _word_hits(t, ["hybrid"]):
        return "hybrid"
    if _word_hits(t, REMOTE_WORDS + ["fully remote"]):
        return "remote"
    if _word_hits(t, SITE_WORDS):
        return "site"
    if _word_hits(t, OFFICE_WORDS) or _OFFICE_RE.search(t):
        return "office"
    return "unspecified"


# "Microsoft Office", "Office of …" and "head office" are not workplaces
# (panel 08: five roles incl. an EHS Site Manager read as office-based).
_NOT_OFFICE_RE = re.compile(r"\b(?:microsoft office|ms office|office of\b|head office|office 365|box office|office suite)", re.I)
# Round 4: bare "onsite" ("supplier onsite audit") and "reserve(s)" ("energy
# market reserves") are not workplace signals; "nature reserve" still is.
SITE_WORDS = ["site-based", "site based", "on-site", "on site", "site manager", "site managers", "nature reserve", "nature reserves", "patrol", "patrols", "resident engineer", "clerk of works", "field-based", "field based", "fieldwork", "field work"]
_OFFICE_RE = re.compile(r"\bbased (?:in|at|from) (?:our|the) (?:\w+[ -]){0,2}offices?\b")  # "based in our Cork office"
OFFICE_WORDS = ["office-based", "office based", "in the office", "in our office", "in office", "based in our office", "based at our office", "based in the office", "our offices in", "our office in"]  # bare "office" is not a signal


TYPE_CANON: dict[str, str] = dict(FROZEN_TAXONOMY["job_types"]["canon"])


def canon_type(raw: Any) -> str:
    """One spelling per scraped job type ("Full Time" -> "Full-time") so data, chips and CONTRACT_LABEL agree (round 4)."""
    t = str(raw or "").strip()
    return TYPE_CANON.get(t.lower(), t)


def contract_of(job: dict[str, Any]) -> list[str]:
    """Contract tags from the scraped type plus the text; a role can carry
    several. Round 4: on the permanent / contract / fixed-term axis the
    scraped type wins outright (a "Contract" advert whose body says
    "permanent" is Contract only); the text decides only when the type names
    none of them. Hours (part/full-time) and volunteer come from either."""
    typ = str(job.get("type") or "").lower()
    t = _job_text(job, 1500)
    tags: list[str] = []

    def add(tag: str) -> None:
        if tag not in tags:
            tags.append(tag)
    typed_perm = "permanent" in typ
    typed_ctr = any(w in typ for w in ("contract", "fixed term", "fixed-term", "temporary", "interim"))
    if typed_perm or (not typed_ctr and _word_hits(t, ["permanent"])):
        add("permanent")
    if "fixed term" in typ or "fixed-term" in typ or (not typed_perm and _word_hits(t, ["fixed term", "fixed-term", "maternity cover", "ftc"])):
        add("fixed-term")  # a refinement of Contract, so a "Contract" type still takes it from the text
    # "contractor" (an employer describing its business) is not a contract role (panel 08).
    if typed_ctr or (not typed_perm and (_word_hits(t, ["day rate", "freelance", "contract role", "contract position", "contract basis", "fixed-term contract", "fixed term contract", "temporary contract", "interim"])
                                        or re.search(r"\b\d+[- ](?:month|week|year)s?\s+(?:fixed[- ]term\s+)?contract\b", t))):
        add("contract")
    if _word_hits(t, ["part time", "part-time"]) or "part" in typ:
        add("part-time")
    if "full" in typ or _word_hits(t, ["full time", "full-time"]):
        add("full-time")
    if "volunteer" in typ:
        add("volunteer")
    return tags


def is_agency(employer: str) -> bool:
    name = str(employer or "").lower().strip()
    return name in AGENCY_NAMES or _word_hits(name, AGENCY_WORDS) > 0


def fx_convert(amount: float, from_cur: str, to_cur: str) -> float:
    if from_cur == to_cur:
        return amount
    if from_cur == "GBP" and to_cur == "EUR":
        return amount * FX_GBP_EUR
    if from_cur == "EUR" and to_cur == "GBP":
        return amount / FX_GBP_EUR
    return amount  # USD etc.: no fixed rate published, so no equivalent is shown


def load_region_table(src: Path, ed: str) -> dict[str, Any]:
    path = src / "data" / f"regions_{ed}.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    index_path = src / "assets" / "maps" / "regions_index.json"
    if index_path.exists():
        on_map = set(json.loads(index_path.read_text(encoding="utf-8")).get(ed, []))
        missing = on_map - set(table["regions"])
        if missing:
            raise SystemExit(f"FAIL  regions_{ed}.json lacks map regions: {sorted(missing)}")
    return table


# A compass region followed by a nation is that nation: "South West Wales" is
# Wales, not the South West of England (panel 08).
_NATION_TAIL = r"(?!\s+(?:wales|scotland|ireland))"
# Words that mean "the whole edition": the role goes to the nationwide bucket
# rather than the "elsewhere" one ("United Kingdom (UK)" on the UK board).
HOME_WORDS = {"ie": ["ireland", "republic of ireland", "nationwide", "all ireland", "countrywide"],
              "uk": ["united kingdom", "uk", "uk-wide", "uk wide", "great britain", "nationwide", "countrywide"]}


def staff_regions(raw: Any) -> list[str]:
    """Request 4: the regions staff or the employer chose (job_facets.regions_json), distinct, order kept; [] when
    absent or unreadable (the text fallback then applies)."""
    try:
        v = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    if not isinstance(v, list):
        return []
    return list(dict.fromkeys(x.strip() for x in v if isinstance(x, str) and x.strip()))


def split_regions(ed: dict[str, Any], regions: list[str], workplace: Any = None, lc: Any = None) -> list[str]:
    """GRE-1 (mirror of splitRegions in platform_worker/src/render/lib.js): the old combined label reads as Remote when
    the job's workplace or loc_class is remote, else as the nationwide bucket; every other name is unchanged."""
    to = ed["remote"] if "remote" in (workplace, lc) else ed["none"]
    return list(dict.fromkeys(to if x.strip().lower() == ed["legacy_none"].lower() else x for x in regions))


def loc_options(top_regions: list[dict[str, Any]], ed: dict[str, Any]) -> str:
    """The board's location suggestions: the regions with jobs, then the nationwide bucket and Remote (render/pages.js)."""
    return "".join(f'<option value="{esc(n)}">' for n in [r["name"] for r in top_regions] + [ed["none"], ed["remote"]])


def resolve_regions(job: dict[str, Any], table: dict[str, Any], ed: dict[str, Any]) -> list[str]:
    # Request 4: a live job carries every region it was posted to; use those that name this edition's regions or its
    # none / remote / elsewhere bucket, so a Dublin + Cork job is listed under both. Unknown names fall back to the text match.
    chosen = job.get("staff_regions") or []
    if chosen:
        valid = set(table["regions"]) | {ed["none"], ed["remote"], ed["elsewhere"]}
        picked = [x for x in chosen if x in valid]
        if picked:
            return picked
    text = " , ".join(str(job.get(k) or "") for k in ("region", "location")).lower()
    text = text.replace(ed["legacy_none"].lower(), ed["none"].lower())  # its "remote" says nothing about the job
    found: list[str] = []
    for name, aliases in table["regions"].items():
        for alias in [name] + list(aliases):
            a = alias.lower()
            tail = "" if any(n in a for n in ("wales", "scotland", "ireland")) else _NATION_TAIL
            if re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])" + tail, text):
                if name not in found:
                    found.append(name)
                break
    if found:
        return found
    ed_key = "ie" if ed["short"] == "IE" else "uk"
    home_text = re.sub(r"northern\s+ireland", " ", text)
    bucket = ed["remote"] if _word_hits(text, REMOTE_WORDS) or workplace_of(job) == "remote" else ed["none"]
    if _word_hits(home_text, HOME_WORDS[ed_key]):
        return [bucket]
    if _word_hits(text, ed["outside_words"]):
        return [ed["elsewhere"]]
    return [bucket]


LINKEDIN_COMPANY = "https://www.linkedin.com/company/365837"


def social_links(src: Path, ed_key: str) -> list[str]:
    """This edition's own social profiles, read from the scraped social page."""
    path = src / "data" / f"pages_{ed_key}.json"
    if not path.exists():
        return []
    pages = json.loads(path.read_text(encoding="utf-8"))
    want = "greenjobsireland" if ed_key == "ie" else "greenjobsuk"
    out: list[str] = []
    for key, page in pages.items():
        if "social" not in key:
            continue
        for link in page.get("links") or []:
            url = link if isinstance(link, str) else str(link.get("href") or link.get("url") or "")
            if re.search(r"(facebook|linkedin|twitter|x)\.com", url, re.I) and want in url.lower().replace("irl", "ireland").replace("?ref=hl", ""):
                clean = url.split("?")[0]
                if clean not in out:
                    out.append(clean)
    # Rashieda, 11 Dec 2026: the footer LinkedIn link is the GreenJobs company page on both editions (it replaces
    # the LinkedIn group of GRE-10). It goes first so the four-link cap can never drop it.
    out = [LINKEDIN_COMPANY] + [u for u in out if "linkedin.com" not in u.lower()]
    return out[:4]


# The source site serves some adverts in the wrong encoding, so "£" arrives
# as U+FFFD (or "Â£"). Only a replacement character right before a figure
# (optionally spaced) or a "k" amount is repaired; "�Competitive" is left.
_GARBLED_POUND_RE = re.compile(r"(?:\ufffd|\u00c2\u00a3|\u00c2\ufffd)(?=\s?(?:\d|k\b))")


def repair_pounds(text: str) -> str:
    return _GARBLED_POUND_RE.sub("\u00a3", text or "")


def build_today(raw: dict[str, Any], today: date | None = None) -> date:
    """The build date: the --today flag, else the dataset's fetched date, else
    the wall clock (only when the dataset carries no date)."""
    if today:
        return today
    try:
        return date.fromisoformat(str(raw.get("fetched") or "")[:10])
    except ValueError:
        return date.today()


def days_until(iso: str, today: date) -> int | None:
    """Whole calendar days from `today` to an ISO date (negative = past), or
    None when unknown. The one closing-date rule, mirrored by lib.js daysUntil."""
    try:
        return (date.fromisoformat(iso) - today).days if iso else None
    except ValueError:
        return None


def is_closed(j: dict[str, Any], today: date) -> bool:
    """A role whose closing date is before the build date is closed."""
    d = days_until(j.get("closing") or "", today)
    return d is not None and d < 0


def is_live(j: dict[str, Any], today: date) -> bool:
    """THE live rule (eye review 2026-11-20 B1), shared with platform_worker/src/live.js isLive() and the
    D1 predicate liveWhere(): status 'live' (a dataset row without a status is live) AND the closing date
    has not passed, compared as UTC calendar days (the closing day itself is live)."""
    return str(j.get("status") or "live") == "live" and not is_closed(j, today)


def closing_within(j: dict[str, Any], today: date, n: int = 7) -> bool:
    """Closing date within the next n days: 0..n inclusive (today counts)."""
    d = days_until(j.get("closing") or "", today)
    return d is not None and 0 <= d <= n


def new_this_week(j: dict[str, Any], today: date) -> bool:
    """Posted in the last 7 days: 0..6 days ago (today counts, day 7 does not)."""
    d = days_until(j.get("posted") or "", today)
    return d is not None and -6 <= d <= 0


def sterling_twins(src: Path, data_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Index of the greenjobs.co.uk dataset (src/data/uk.json) for
    sterling_correction(): by id, by slug and by (title, employer), lower-cased.
    Empty when the file is absent (fixture builds)."""
    path = (data_dir or src / "data") / "uk.json"
    if not path.is_file():
        return {}
    try:
        jobs = json.loads(path.read_text(encoding="utf-8")).get("jobs") or []
    except (OSError, ValueError):
        return {}
    idx: dict[str, Any] = {}
    for j in jobs:
        if j.get("currency") != "GBP" or not isinstance(j.get("salary_min"), (int, float)) and not isinstance(j.get("salary_max"), (int, float)):
            continue
        for key in (f"id:{str(j.get('id') or '').strip()}", f"slug:{str(j.get('slug') or '').strip().lower()}",
                    f"te:{str(j.get('title') or '').strip().lower()}|{str(j.get('employer') or '').strip().lower()}"):
            if not key.endswith((":", "|")):
                idx.setdefault(key, []).append(j)  # slugs collide (3x senior-health-and-safety-consultant): keep every candidate
    return idx


def _pick_twin(cands: list[dict[str, Any]], j: dict[str, Any]) -> dict[str, Any] | None:
    """The candidate whose (salary_min, salary_max) equals the IE figures
    numerically (the source site relabels 1:1), nearest posted date first."""
    same = [t for t in cands if (t.get("salary_min"), t.get("salary_max")) == (j.get("salary_min"), j.get("salary_max"))]
    if not same:
        return None
    mine = parse_date(j.get("posted"))

    def gap(t: dict[str, Any]) -> int:
        theirs = parse_date(t.get("posted"))
        if not mine or not theirs:
            return 10 ** 6
        return abs((date.fromisoformat(mine) - date.fromisoformat(theirs)).days)
    return min(same, key=gap)


def sterling_correction(j: dict[str, Any], lc: str, twins: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Keith B2: a UK-only role on greenjobs.ie is scraped with its sterling
    figures relabelled as euros. Return the greenjobs.co.uk twin's advertised
    figures ({salary_min, salary_max, currency, salary_text}) when the IE job
    is loc_class uk, priced in EUR, and a twin exists by id, slug or
    title + employer with the same (salary_min, salary_max) numerically (the
    source relabels 1:1); where several share a slug the nearest posted date
    wins (round 4: IE 11495292 €55-60k -> UK 11495291 £55-60k, not the
    £62-67k namesake). None when no twin is found: the scraped euros stay."""
    if lc != "uk" or j.get("currency") != "EUR" or not twins:
        return None
    twin = None
    for key in (f"id:{str(j.get('id') or '').strip()}", f"slug:{str(j.get('slug') or '').strip().lower()}",
                f"te:{str(j.get('title') or '').strip().lower()}|{str(j.get('employer') or '').strip().lower()}"):
        twin = _pick_twin(twins.get(key) or [], j)
        if twin is not None:
            break
    if twin is None:
        return None
    return {"salary_min": twin.get("salary_min"), "salary_max": twin.get("salary_max"), "currency": "GBP",
            "salary_text": repair_pounds(str(twin.get("salary_text") or "")) or "", "period": twin.get("period") or j.get("period")}


def normalise(raw: dict[str, Any], ed_key: str, src: Path, logos_dir: Path, today: date | None = None, data_dir: Path | None = None) -> dict[str, Any]:
    ed = EDITIONS[ed_key]
    table = load_region_table(src, ed_key)
    ie_places, uk_places = place_words(src)
    ni_places = ni_place_words(src)
    today = build_today(raw, today)
    twins = sterling_twins(src, data_dir) if ed_key == "ie" else {}
    brand = load_brand(src)
    lmaps = logo_maps(src, ed_key, logos_dir)
    jobs_out: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    closed: list[dict[str, str]] = []
    corrected: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for j in raw.get("jobs") or []:
        jid = str(j.get("id") or "").strip() or slugify(j.get("slug") or j.get("title") or "")
        if jid in seen_ids or not j.get("title") or not str(j.get("url") or "").startswith(("http://", "https://")):
            continue
        seen_ids.add(jid)
        j = {**j, "description_html": repair_pounds(str(j.get("description_html") or "")), "summary": tidy_text(repair_pounds(str(j.get("summary") or ""))),
             "salary_text": repair_pounds(str(j.get("salary_text") or "")), "title": tidy_text(repair_pounds(str(j.get("title") or ""))),
             "location": tidy_text(j.get("location") or "")}
        closing = parse_date(j.get("closing"))
        if not is_live({"status": j.get("status"), "closing": closing}, today):
            closed.append({"id": jid, "title": str(j["title"]).strip(), "closing": closing})
            continue
        tax_names = {n for n, _, _, _ in TAXONOMY}
        live_sec = [x for x in (j.get("sectors") or []) if x in tax_names] if j.get("live_sectors") else []
        sectors = live_sec[:5] or assign_sectors(j)  # D1 sectors_json (the Worker's own) when they are canonical
        color = next(c for n, c, _, _ in TAXONOMY if n == sectors[0])
        # ONE matcher over ONE data set with the Worker (render/brand.js logoFor over export_site_assets' BRAND maps):
        # the job's own logo by public id, else the employer's by normalised name (eye r5 R5-1).
        logo, lw, lh = logo_lookup(lmaps, jid, str(j.get("employer") or ""))
        desc = sanitise_html(str(j.get("description_html") or ""), str(j.get("url")))
        if j.get("hide_contact") in (1, True, "1"):  # E06: the employer chose HideContactDetails (job_promotions)
            desc = redact_contacts(desc)
            j = {**j, "summary": redact_contacts(str(j.get("summary") or ""))}
        text = strip_tags(desc)
        lc = loc_class(j, ie_places, uk_places, ed_key, ni_places)
        if lc not in EDITION_INCLUDES[ed_key]:
            excluded.append({"id": jid, "title": str(j["title"]).strip(), "loc_class": lc, "location": str(j.get("location") or "")})
            continue
        fix = sterling_correction(j, lc, twins)
        currency_source = ""
        if fix:
            j = {**j, **fix}
            currency_source = STERLING_SOURCE
            corrected.append({"id": jid, "title": str(j["title"]).strip(), "salary_text": fix["salary_text"]})
        elif ed_key == "ie" and lc == "uk" and j.get("currency") == "EUR" and (isinstance(j.get("salary_min"), (int, float)) or isinstance(j.get("salary_max"), (int, float))):
            currency_source = UNVERIFIED_SOURCE  # never invent sterling: say where the figure came from
        if no_salary(j.get("salary_min"), j.get("salary_max")):
            j = {**j, "salary_min": None, "salary_max": None}
        jobs_out.append({
            "id": jid, "slug": slugify(j.get("slug") or j.get("title")), "title": str(j["title"]).strip(),
            "employer": str(j.get("employer") or "Confidential employer").strip(), "location": display_location(str(j.get("location") or ed["none"]).strip()),
            "regions": resolve_regions(j, table, ed), "type": canon_type(j.get("type")),
            "sal_min": j.get("salary_min") if isinstance(j.get("salary_min"), (int, float)) else None,
            "sal_max": j.get("salary_max") if isinstance(j.get("salary_max"), (int, float)) else None,
            "cur": j.get("currency") or None, "period": j.get("period") or None, "sal_text": str(j.get("salary_text") or "").strip(),
            "sectors": sectors, "color": color, "posted": parse_date(j.get("posted")), "closing": closing,
            "summary": str(j.get("summary") or "").strip() or text[:180], "text": text[:1500], "description_html": desc,
            "logo": logo, "lw": lw, "lh": lh, "url": str(j["url"]).strip(), "href": f"{jid}/index.html",
            "loc_class": lc, "workplace": workplace_of(j), "level": level_of(j["title"]), "contract": contract_of(j),
            "agency": is_agency(j.get("employer") or ""), "currency_source": currency_source,
            # GAP 7: the live board's featured flag (captured today), else the snapshot's featuredJob card class
            "featured": bool(live_feat if (live_feat := brand_featured(brand, ed_key, jid)) is not None else j.get("featured")),
            **apply_of(j),
        })
    jobs_out.sort(key=lambda x: (x["posted"], x["title"]), reverse=True)
    jobs_out.sort(key=lambda x: not x["featured"])  # featured first, as the live search results (stable: newest within)
    sector_counts = Counter(s for j in jobs_out for s in j["sectors"])
    sectors = [{"name": n, "n": sector_counts.get(n, 0), "color": c, "dark": d} for n, c, d, _ in TAXONOMY]
    sectors.sort(key=lambda s: (-s["n"], s["name"]))
    region_counts = Counter(r for j in jobs_out for r in j["regions"])
    # Every mapped region is listed, at 0 when empty (R072/R077: Northern
    # Ireland and East Midlands stay a location option on the UK edition).
    for name in table["regions"]:
        region_counts.setdefault(name, 0)
    regions = [{"name": n, "n": c, "on_map": n in table["regions"]} for n, c in sorted(region_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    types = [{"name": n, "n": c} for n, c in Counter(j["type"] for j in jobs_out if j["type"]).most_common()]
    employers: dict[str, dict[str, Any]] = {}
    for e in raw.get("employers") or []:
        name = str(e.get("name") or "").strip()
        if name:
            employers[name] = {"name": name, "url": str(e.get("url") or ""), "logo": "", "lw": 0, "lh": 0}
    for j in jobs_out:
        rec = employers.setdefault(j["employer"], {"name": j["employer"], "url": "", "logo": "", "lw": 0, "lh": 0})
        if j["logo"] and not rec["logo"]:
            rec.update(logo=j["logo"], lw=j["lw"], lh=j["lh"])
    # Employers whose adverts carry no logo may still have one in the scraper's
    # manifest (assets/logos/logos.json, keyed by employer name) — visual 7.
    manifest = logo_manifest(logos_dir)
    for rec in employers.values():
        if not rec["logo"]:
            cand = manifest.get(rec["name"].lower())
            if cand and (logos_dir / cand).is_file():
                rec.update(logo=cand)
                rec["lw"], rec["lh"] = image_size(logos_dir / cand)
    # A job whose own logo file never downloaded borrows its employer's logo
    # (another advert or the manifest); without one the page shows a monogram
    # (human-eye r1 #32).
    for j in jobs_out:
        rec = employers.get(j["employer"])
        if not j["logo"] and rec and rec["logo"]:
            j.update(logo=rec["logo"], lw=rec["lw"], lh=rec["lh"])
    return {
        "ed": ed_key,
        "site": str(raw.get("site") or ed["domain"]),
        "fetched": str(raw.get("fetched") or today.isoformat())[:10],
        "today": today.isoformat(),
        "jobs": jobs_out,
        "sectors": sectors,
        "regions": regions,
        "types": types,
        "employers": list(employers.values()),
        "clients": load_clients(src, ed_key, logos_dir, jobs_out),
        "proof": load_employer_proof(src, ed_key),
        "about": str(raw.get("about") or "").strip(),
        "contact": raw.get("contact") or {},
        "network_sites": raw.get("network_sites") or [],
        "region_table": table,
        "social": social_links(src, ed_key),
        "excluded": excluded,
        "closed": closed,
        "corrected": corrected,
        "brand": {
            "sites": {ed_key: (brand.get("sites") or {}).get(ed_key) or {}},
            "files": brand.get("files") or {},
            "advertisers": brand.get("advertisers") or {},
            "ad_ends": {ed_key: (brand.get("ad_ends") or {}).get(ed_key) or {}},
        },
    }


norm_org = validate_site.norm_org  # shared with the validator's badge rule


SAFE_APPLY_URL_RE = re.compile(r"https://[^\s\x00-\x1f\x7f<>\"'`]+", re.I)

# Links into the retired Strategies platform (eye review 2026-11-20 M3): once greenjobs.ie / greenjobs.co.uk
# serve the new board, every *.asp page, /browse-jobs/<employer> page and /jobboard/ asset is gone, and the
# strategies hosts go with the contract. Never rendered: an apply link becomes email mode (the job's own
# address, else the site default inbox), an employer link becomes the new employer page. Mirrors
# platform_worker/src/oldplatform.js (tests/greenjobs_redesign/test_eye_review_fixes.py proves both agree).
is_old_platform_url = validate_site.is_old_platform_url  # one rule, shared with the validator's no-old-link gate


def apply_of(j: dict[str, Any]) -> dict[str, Any]:
    """Per-job apply mode from the platform export (client answer Q8: per client, an email or an ATS link).
    'link' needs an https URL (javascript:, data:, http: fall back to email); 'email' = the on-site form;
    a row without apply_mode (a scrape) keeps the link to its own job URL, unless that URL (or the ATS link)
    is on the retired Strategies platform: then it is email mode (import-time guard, eye review M3)."""
    mode = str(j.get("apply_mode") or "").strip().lower()
    url = str(j.get("apply_url") or "").strip()
    if mode == "link" and SAFE_APPLY_URL_RE.fullmatch(url) and urlsplit(url).hostname and not is_old_platform_url(url):
        return {"apply_mode": "link", "apply_url": url}
    if mode in ("link", "email"):
        return {"apply_mode": "email", "apply_url": ""}
    if is_old_platform_url(j.get("url")) or not SAFE_APPLY_URL_RE.fullmatch(str(j.get("url") or "")):
        return {"apply_mode": "email", "apply_url": ""}
    return {"apply_mode": "legacy", "apply_url": ""}


# The on-site application form (email-mode jobs). Labels sit above their inputs (.field), every control is at least
# 44 px tall, errors are per field (aria-invalid + .field__err, filled by api.js from the Worker's invalid_input
# fields), and the form posts to the edition's API base: same origin in production, the Worker origin on staging
# (eye review r2 N1/N2). Same markup as the Worker's pages.js APPLY_FORM.
APPLY_FORM = """<form class="job__apply-form" id="apply-form" method="post" action="{action}" enctype="multipart/form-data" data-apply-form data-ev="apply_submit" data-ev-job="{id}">
<h2 class="job__apply-h">Apply for this role</h2>
<input type="hidden" name="job_id" value="{id}"><input type="hidden" name="ts" value="" data-apply-ts>
<div hidden aria-hidden="true"><label for="ap-website">Leave blank <input id="ap-website" name="website" tabindex="-1" autocomplete="off"></label></div>
<div class="field"><label for="ap-name">Name</label><input class="in" id="ap-name" name="name" required maxlength="120" autocomplete="name" aria-describedby="ap-name-err"><p class="field__err" id="ap-name-err" data-apply-err="name" hidden></p></div>
<div class="field"><label for="ap-email">Email</label><input class="in" id="ap-email" name="email" type="email" required maxlength="254" autocomplete="email" aria-describedby="ap-email-err"><p class="field__err" id="ap-email-err" data-apply-err="email" hidden></p></div>
<div class="field"><label for="ap-phone">Phone <span class="field__opt">(optional)</span></label><input class="in" id="ap-phone" name="phone" type="tel" maxlength="40" autocomplete="tel" aria-describedby="ap-phone-err"><p class="field__err" id="ap-phone-err" data-apply-err="phone" hidden></p></div>
<div class="field"><label for="ap-cover">Cover note <span class="field__opt">(optional)</span></label><textarea class="in" id="ap-cover" name="cover_note" maxlength="5000" rows="4" aria-describedby="ap-cover-err"></textarea><p class="field__err" id="ap-cover-err" data-apply-err="cover_note" hidden></p></div>
<div class="field"><label for="ap-cv">CV <span class="field__opt">(PDF or Word, up to 5 MB)</span></label><input class="in in--file" id="ap-cv" name="cv" type="file" accept=".pdf,.doc,.docx" required aria-describedby="ap-cv-err"><p class="field__err" id="ap-cv-err" data-apply-err="cv" hidden></p></div>
<label class="check check--apply" for="ap-consent"><input id="ap-consent" type="checkbox" name="consent" value="yes" required aria-describedby="ap-consent-err"><span>Send my application to the advertiser of this job</span></label><p class="field__err" id="ap-consent-err" data-apply-err="consent" hidden></p>
<button class="btn btn--lime" type="submit">Send application</button>
<p class="note note--live" role="status" data-apply-status hidden></p>
</form>"""


def source_line(j: dict[str, Any], domain: str) -> str:
    """Where the description comes from: a link-apply role is published (and applied for) on the employer's or
    recruiter's own site, never "on greenjobs.ie" (eye review r2 N9)."""
    host = urlsplit(str(j.get("apply_url") or "")).hostname or "" if j.get("apply_mode") == "link" else ""
    where = f"on {esc(host)}" if host else f"by the employer on {domain}"
    return f"Description as published {where}; reference {esc(j['id'])}."


def apply_action(ed_key: str) -> str:
    """Where the apply form posts: the Worker origin with ?site= when the API is on another host (staging), else the
    board's own /api/apply (production routes it to the Worker). api.js computes the same URL from data-api-base."""
    return f"{API_BASE}/api/apply?site={ed_key}" if API_BASE else "/api/apply"


def apply_ctx(j: dict[str, Any], domain: str, ed_key: str = "ie") -> dict[str, str]:
    """Template fields for the job page's two apply buttons and the on-site form (email mode only)."""
    mode = j.get("apply_mode", "legacy")
    # Render-time guard (eye review M3): a link into the retired Strategies platform is never rendered.
    if (mode == "link" and is_old_platform_url(j.get("apply_url"))) or (mode == "legacy" and is_old_platform_url(j.get("url"))):
        mode = "email"
    if mode == "link":
        host = urlsplit(j["apply_url"]).hostname or ""
        return {"apply_url": esc(j["apply_url"]), "apply_rel": "noopener nofollow", "apply_label": f"Apply on {esc(host)}", "apply_form": "", "apply_ev": ' data-ev="apply_click"'}
    if mode == "email":
        # The button scrolls to the on-page form, so it says so (eye review r2 N4: never "Apply on greenjobs.ie").
        return {"apply_url": "#apply-form", "apply_rel": "noopener", "apply_label": "Apply now", "apply_form": APPLY_FORM.format(id=esc(j["id"]), action=esc(apply_action(ed_key))), "apply_ev": ""}
    return {"apply_url": esc(j["url"]), "apply_rel": "noopener", "apply_label": f"Apply on {domain}", "apply_form": "", "apply_ev": ' data-ev="apply_click"'}


def load_clients(src: Path, ed_key: str, logos_dir: Path, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The client-logo wall the board publishes on /for-employers.asp, from the
    scraper's data/clients_{ed}.json: [{name, file, source, lw, lh, live}] for
    every entry whose file exists under assets/logos/clients/. `live` marks an
    organisation with at least one live role in this edition (by norm_org).
    [] when the scrape has not run, so callers fall back to the live strip."""
    path = src / "data" / f"clients_{ed_key}.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    live = {norm_org(j["employer"]) for j in jobs}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        name, file = str(item.get("name") or "").strip(), str(item.get("file") or "").strip()
        if not name or not file or file in seen or not (logos_dir / "clients" / file).is_file():
            continue
        seen.add(file)
        w, h = image_size(logos_dir / "clients" / file)
        out.append(
            {
                "name": name,
                "file": file,
                "source": str(item.get("source") or ""),
                "lw": w,
                "lh": h,
                "live": norm_org(name) in live,
            }
        )
    return out


# Employer-page proof (Keith E2/E7, rule promised 2026-11-21): an audience tile,
# testimonial or placement block is rendered ONLY when a real value exists in
# data/employer_proof_{ed}.json. No file, no key, or an empty value = no block;
# a placeholder-looking value is a data defect and fails the build loudly.
AUDIENCE_KEYS = ("candidates", "newsletter", "network")
PROOF_PLACEHOLDER = re.compile(
    r"supplied at launch|published at launch|\btbc\b|\btbd\b|ask us|available on request|lorem|placeholder|x{3,}",
    re.I,
)


def load_employer_proof(src: Path, ed_key: str) -> dict[str, Any]:
    """{"audience": {key: figure}, "testimonials": [{quote, name, org}]} from
    data/employer_proof_{ed}.json, keeping only real values. Shape of the file:
    {"audience": {"candidates": "12,400 registered candidates", "newsletter": "...",
    "network": "..."}, "testimonials": [{"quote": "...", "name": "...", "org": "..."}]}.
    Testimonials need a quote and an attribution (name or org): anonymous quotes
    are not reproduced. Raises ValueError on placeholder text or bad JSON."""
    empty: dict[str, Any] = {"audience": {}, "testimonials": []}
    path = src / "data" / f"employer_proof_{ed_key}.json"
    if not path.is_file():
        return empty
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"{path.name}: unreadable ({e})") from e
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: top level must be an object")

    def real(v: Any, where: str) -> str:
        s = re.sub(r"\s+", " ", str(v or "")).strip()
        if s and PROOF_PLACEHOLDER.search(s):
            raise ValueError(
                f"{path.name}: {where} is placeholder text, not a real value: {s!r}"
            )
        return s[:400]

    aud_raw = raw.get("audience") or {}
    audience = {
        k: v
        for k in AUDIENCE_KEYS
        if isinstance(aud_raw, dict) and (v := real(aud_raw.get(k), f"audience.{k}"))
    }
    tests = []
    for i, t in enumerate(raw.get("testimonials") or []):
        if not isinstance(t, dict):
            continue
        q, n, o = (
            real(t.get(f), f"testimonials[{i}].{f}") for f in ("quote", "name", "org")
        )
        if q and (n or o):
            tests.append({"quote": q, "name": n, "org": o})
    return {"audience": audience, "testimonials": tests[:6]}


AUDIENCE_TILES = (
    (
        "candidates",
        "Candidate audience",
        "Candidates register for saved roles, alerts and one-tap applications.",
    ),
    (
        "newsletter",
        "Weekly newsletter reach",
        "Every posting is featured in one weekly jobs newsletter emailed to registered candidates, plus job alerts by email to matching candidates for up to six weeks.",
    ),
    (
        "network",
        "Network and LinkedIn distribution",
        "Shown on the relevant sites in the {n_sites}-site network, on the Talent Finder Network and across the GreenJobs social media network: Facebook, LinkedIn groups and X for each brand.",
    ),
)


def audience_block(data: dict[str, Any]) -> str:
    """The employers page's Audience and reach section: one tile per figure
    present in data["proof"]["audience"]; "" when no figure exists."""
    aud = (data.get("proof") or {}).get("audience") or {}
    tiles = "".join(
        f'<div class="fact reveal"><h3>{esc(h)}</h3><p>{esc(p.format(n_sites=len(data["network_sites"])))}</p><p class="fact__fig"><b>{esc(aud[k])}</b></p></div>'
        for k, h, p in AUDIENCE_TILES
        if aud.get(k)
    )
    if not tiles:
        return ""
    return (
        '<section class="wrap band--tight" aria-labelledby="h-reach"><h2 id="h-reach" style="margin-bottom:28px">Audience and reach</h2>'
        f'<div class="facts">{tiles}</div></section>'
    )


def testimonials_html(data: dict[str, Any]) -> str:
    """Attributed client quotes from data["proof"]["testimonials"]; "" when none."""
    items = (data.get("proof") or {}).get("testimonials") or []
    if not items:
        return ""
    return (
        '<div class="facts" style="margin-top:24px">'
        + "".join(
            f'<figure class="fact"><blockquote><p>{esc(t["quote"])}</p></blockquote><figcaption>{esc(", ".join(x for x in (t["name"], t["org"]) if x))}</figcaption></figure>'
            for t in items
        )
        + "</div>"
    )


BRAND_FILE = Path("data") / "brand_live.json"  # capture_live_brand.py: live logos, banners, featured flags (ruling 2026-11-21)
BANNER_SLOTS = ("top", "responsive", "featured")


def name_norm(name: str) -> str:
    """Employer-name key: strategies_import.name_norm (D1 employers.name_norm) = render/brand.js pyNameNorm."""
    s = unicodedata.normalize("NFKC", str(name or "")).lower().lstrip("'")
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(ltd|limited|plc)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def load_brand(src: Path) -> dict[str, Any]:
    """src/data/brand_live.json ({} when absent): per site the job -> logo and employer -> logo maps, the featured
    flags and the banner slots captured from the live boards; per file the source URL, sha256 and pixel size."""
    path = src / BRAND_FILE
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"WARN  {path}: {e}", file=sys.stderr)
        return {}
    if not isinstance(raw, dict):
        return {}
    return {**raw, "ad_ends": load_ad_ends(src)}


AD_SCHEDULE_FILE = (
    Path("data") / "ad_schedule.json"
)  # E23/E24 end dates (Diana 26 Nov 10:45: until end Dec 2027)


def ad_end_instant(day: str, tz: str) -> str:
    """The UTC instant ('YYYY-MM-DDTHH:MM:SSZ') an ad stops showing: the midnight after `day` (its last day, inclusive)
    in `tz`. Without a tz database (Windows lacks tzdata) it falls back to UTC with a warning; Europe/Dublin is UTC+0
    from late October to late March, so a December end date is the same instant either way.
    """
    from datetime import datetime, timedelta, timezone  # noqa: PLC0415

    nxt = date.fromisoformat(day) + timedelta(days=1)
    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415

        zone: Any = ZoneInfo(tz)
    except (
        Exception
    ) as e:  # noqa: BLE001  (ZoneInfoNotFoundError / no tzdata: logged, UTC is the documented fallback)
        print(
            f"WARN  ad end dates: timezone {tz!r} unavailable ({e}); using UTC",
            file=sys.stderr,
        )
        zone = timezone.utc
    return (
        datetime(nxt.year, nxt.month, nxt.day, tzinfo=zone)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def load_ad_ends(src: Path) -> dict[str, dict[str, str]]:
    """{board: {banner id: UTC instant it stops}} from src/data/ad_schedule.json ({} when absent: no end dates).
    A malformed date fails the build loudly (a paid slot must never silently run forever or vanish).
    """
    path = src / AD_SCHEDULE_FILE
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    tz = str(raw.get("timezone") or "Europe/Dublin")
    return {
        str(ed): {str(i): ad_end_instant(str(d), tz) for i, d in (ids or {}).items()}
        for ed, ids in (raw.get("ends") or {}).items()
    }


def utc_now_iso() -> str:
    from datetime import datetime, timezone  # noqa: PLC0415

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def brand_logo(brand: dict[str, Any], ed_key: str, job_id: str, employer: str) -> tuple[str, int, int]:
    """(file, w, h) of the live board's logo for a job: by Strategies job id first, then by normalised employer
    name; ("", 0, 0) when the live boards showed none. Only files the manifest lists (downloaded, hashed)."""
    site = (brand.get("sites") or {}).get(ed_key) or {}
    files = brand.get("files") or {}
    cand = ((site.get("jobs") or {}).get(str(job_id)) or {}).get("logo") or ((site.get("employers") or {}).get(name_norm(employer)) or {}).get("logo") or ""
    meta = files.get(f"assets/logos/{cand}") if cand else None
    if not meta:
        return "", 0, 0
    return cand, int(meta.get("w") or 0), int(meta.get("h") or 0)


_LOGO_MAPS: dict[tuple[str, str, str], dict[str, Any]] = {}


def logo_maps(src: Path, ed_key: str, logos_dir: Path | None = None) -> dict[str, Any]:
    """The ONE job/employer -> logo data both renderers use (eye r5 R5-1: the Worker showed monograms where the static
    board showed the snapshot's logo_url file). {"by_job": {public job id: file}, "by_name": {name_norm: file},
    "dims": {file: [w, h]}}, built from, in priority order: the live capture (brand_live.json jobs / employers), the
    snapshot adverts' own logo files (src/data/{ed}.json logo_url, downloaded into assets/logos/) and the scraper's
    logos.json manifest. Only files present on disk are listed, so a listed logo always ships.
    export_site_assets.py freezes this into site_assets.gen.js BRAND[ed]; build_site.normalise() reads it directly.
    """
    logos_dir = logos_dir or (src / "assets" / "logos")
    key = (str(src.resolve()), ed_key, str(logos_dir.resolve()))
    if key in _LOGO_MAPS:
        return _LOGO_MAPS[key]
    brand = load_brand(src)
    site = (brand.get("sites") or {}).get(ed_key) or {}
    files = brand.get("files") or {}
    by_job: dict[str, str] = {}
    by_name: dict[str, str] = {}
    dims: dict[str, list[int]] = {}

    def ok(f: str) -> bool:
        if not f or "/" in f or not (logos_dir / f).is_file():
            return False
        if f not in dims:
            meta = files.get(f"assets/logos/{f}")
            dims[f] = (
                [int(meta.get("w") or 0), int(meta.get("h") or 0)]
                if meta
                else list(image_size(logos_dir / f))
            )
        return True

    for jid, j in sorted((site.get("jobs") or {}).items()):
        if ok(str(j.get("logo") or "")):
            by_job[str(jid)] = j["logo"]
    for n, e in sorted((site.get("employers") or {}).items()):
        if ok(str(e.get("logo") or "")):
            by_name.setdefault(n, e["logo"])
    snap = src / "data" / f"{ed_key}.json"
    raw_jobs: list[dict[str, Any]] = []
    if snap.is_file():
        try:
            raw_jobs = json.loads(snap.read_text(encoding="utf-8")).get("jobs") or []
        except (OSError, ValueError) as e:
            print(f"WARN  {snap}: {e}", file=sys.stderr)
    for j in raw_jobs:
        f = Path(str(j.get("logo_url") or "").split("?")[0]).name
        jid = str(j.get("id") or "").strip()
        if jid and ok(f):
            by_job.setdefault(jid, f)
            n = name_norm(j.get("employer") or "")
            if n:
                by_name.setdefault(n, f)
    for name, f in sorted(logo_manifest(logos_dir).items()):
        n = name_norm(name)
        if n and ok(f):
            by_name.setdefault(n, f)
    used = sorted(set(by_job.values()) | set(by_name.values()))
    out = {"by_job": by_job, "by_name": by_name, "dims": {f: dims[f] for f in used}}
    _LOGO_MAPS[key] = out
    return out


def logo_lookup(
    maps: dict[str, Any], job_id: str, employer: str
) -> tuple[str, int, int]:
    """(file, w, h) for a job: by public job id, then by normalised employer name. render/brand.js logoFor runs the
    same two lookups over the same maps (frozen by export_site_assets.py)."""
    f = (
        (maps.get("by_job") or {}).get(str(job_id))
        or (maps.get("by_name") or {}).get(name_norm(employer))
        or ""
    )
    w, h = (maps.get("dims") or {}).get(f) or [0, 0]
    return (f, int(w), int(h)) if f else ("", 0, 0)


def brand_featured(brand: dict[str, Any], ed_key: str, job_id: str) -> bool | None:
    """The live board's featured flag for a job (featuredJob card / /featured-jobs/), None when not captured."""
    job = (((brand.get("sites") or {}).get(ed_key) or {}).get("jobs") or {}).get(str(job_id))
    return None if job is None else bool(job.get("featured"))


AD_HREF = "__GJ_AD_HREF_{}__"  # placeholder in the slot markup; resolve_ad_hrefs() fills it from live data at render time


def https_href(href: str) -> str:
    """An advertiser's plain-http link upgraded to https (eye r5 R5-8; the only one, cv-writers.org.uk, serves https)."""
    return "https://" + href[len("http://") :] if href.startswith("http://") else href


def banner_targets(b: dict[str, Any], ed_key: str, root: str) -> dict[str, str]:
    """A banner's two possible click-throughs (eye r5 R5-3, decided at render time by resolve_ad_hrefs):
    norm   = the advertiser's normalised employer name when the live ad pointed at its employer page, else "";
    search = this board's search for that employer (used only while it has live roles);
    away   = the advertiser's own site: brand_live "website", else the ad's external href (never the retired
             platform), else this edition's home. Never an empty result page."""
    alt = str(b.get("alt") or "")
    href = str(b.get("href") or "")
    site = str(b.get("website") or "")
    if site.startswith(("https://", "http://")) and not is_old_platform_url(site):
        away = https_href(site)
    elif href.startswith(("https://", "http://")) and not is_old_platform_url(href):
        away = https_href(href)
    else:
        away = f"{root}{ed_key}/index.html"
    employer = b.get("href_rule") == "employer_search"
    return {
        "norm": name_norm(alt) if employer else "",
        "search": f"{root}{ed_key}/jobs/index.html?q={quote(alt)}" if employer else "",
        "away": away,
    }


def tile_targets(b: dict[str, Any], ed_key: str, root: str) -> dict[str, str]:
    """A Featured Employers tile's click-throughs (operator 3 Dec 2026: the tiles stay on GreenJobs). Both targets are
    on this board: the employer's search on the board (live roles or not), so a tile never sends a visitor off-site.
    An unnamed tile falls back to this edition's employers page. Leaderboards keep banner_targets (paid ads)."""
    alt = str(b.get("alt") or "").strip()
    onsite = f"{root}{ed_key}/jobs/index.html?q={quote(alt)}" if alt else f"{root}{ed_key}/employers/index.html"
    return {"norm": name_norm(alt) if alt else "", "search": onsite, "away": onsite}


BANNER_PAGE_DIR = "promoted"  # /{ed}/promoted/<slug>/; "ads", "banner" or "advertiser" in a path is what ad blockers hide


def banner_name(b: dict[str, Any]) -> str:
    """The name a banner's own page carries: its alt text without a trailing "Banner"."""
    return re.sub(r"\s+banner$", "", str(b.get("alt") or "").strip(), flags=re.I) or "Advertiser"


def banner_page_path(b: dict[str, Any]) -> str:
    """A leaderboard's page on this board, relative to the edition root (one page per name)."""
    return f"{BANNER_PAGE_DIR}/{slugify(banner_name(b))}/index.html"


def leaderboard_targets(b: dict[str, Any], ed_key: str, root: str) -> dict[str, str]:
    """banner_targets on every page of the board (client 3 Dec 2026 on banners: "just GJ site"): the banner opens its own
    page on this board where it used to open the advertiser's site; the outside link sits on that page. An ad with no
    employer search (norm "") carries that page as "search" too, so neither target is empty or leaves the board."""
    t, own = banner_targets(b, ed_key, root), f"{root}{ed_key}/{banner_page_path(b)}"
    return {**t, "search": t["search"] or own, "away": own}


def banner_href(
    b: dict[str, Any],
    ed_key: str,
    root: str,
    live_norms: set[str] | frozenset[str] = frozenset(),
) -> str:
    """The click-through for one banner given the employer names (name_norm) that have live roles right now."""
    t = banner_targets(b, ed_key, root)
    return t["search"] if t["norm"] and t["norm"] in live_norms else t["away"]


def is_employer_ad(b: dict[str, Any]) -> bool:
    """A Featured Employers tile is an employer's ad; the boards' own social links and the CV-writing partner are not
    (eye r5 R5-4): those stay in the leaderboard pools only."""
    return b.get("href_rule") == "employer_search" or bool(b.get("website"))


def active_banners(brand: dict[str, Any], ed_key: str, now: str | None) -> dict[str, list[dict[str, Any]]]:
    """This board's banner pools without the ads whose end instant is <= now (now=None keeps every ad)."""
    site = (brand.get("sites") or {}).get(ed_key) or {}
    ends = (brand.get("ad_ends") or {}).get(ed_key) or {}
    return {
        k: [
            b
            for b in (v or [])
            if not (
                now
                and ends.get(str(b.get("id") or ""))
                and ends[str(b.get("id"))] <= now
            )
        ]
        for k, v in (site.get("banners") or {}).items()
    }


def with_website(brand: dict[str, Any], ed_key: str, b: dict[str, Any]) -> dict[str, Any]:
    """The banner with its advertiser's own site: the ad's, else brand_live "advertisers"."""
    own = (((brand.get("advertisers") or {}).get(ed_key) or {}).get(name_norm(b.get("alt") or "")) or {}).get("website")
    return {**b, "website": b.get("website") or own or ""}


def banner_pages(brand: dict[str, Any], ed_key: str, now: str | None = None) -> dict[str, dict[str, Any]]:
    """{page path: banner} for every leaderboard shown on this board; the same ad in both slots shares one page."""
    slots = active_banners(brand, ed_key, now or utc_now_iso())
    files = brand.get("files") or {}
    out: dict[str, dict[str, Any]] = {}
    for b in [*(slots.get("top") or []), *(slots.get("responsive") or [])]:
        if files.get(f"assets/banners/{b.get('file')}"):
            kept = out.setdefault(banner_page_path(b), with_website(brand, ed_key, b))
            if name_norm(banner_name(kept)) != name_norm(banner_name(b)):
                raise ValueError(f"two advertisers share {ed_key}/{banner_page_path(b)}: {banner_name(kept)!r}, {banner_name(b)!r}")
    return out


def banner_slot_parts(
    brand: dict[str, Any], ed_key: str, root: str, now: str | None = None
) -> dict[str, Any]:
    """The live boards' paid banner slots, run of site (operator ruling 2026-11-21: same images): slot markup with an
    href placeholder per ad, plus each ad's targets. banner_top = the 468x60 header leaderboard (rotates per page view,
    as live), banner_fea = the 120x60 Featured Employers tiles (shuffled per view, employers only) plus the second
    468x60 slot. main.js does the rotation; without JS the first banner of each pool shows. Links are
    rel="sponsored noopener"; each leaderboard carries a visible "Advertisement" label (R5-4).
    The Worker gets this from export_site_assets.py and resolves the hrefs per request (render/brand.js bannerSlots);
    the static build resolves them at build time (banner_slots). One markup, one rule.
    End dates (E23/E24, src/data/ad_schedule.json via load_brand "ad_ends"): with `now` (a UTC ISO instant) an ad
    whose end instant is <= now is left out of its pool before the first-visible choice; now=None shows every ad.
    A leaderboard's "away" is its own page on this board (leaderboard_targets), in the static build and in the Worker.
    """

    slots = active_banners(brand, ed_key, now)
    files = brand.get("files") or {}
    ads: list[dict[str, str]] = []

    def ad(b: dict[str, Any], cls: str, hidden: bool) -> str:
        meta = files.get(f"assets/banners/{b.get('file')}") or {}
        if not meta:
            return ""
        b = with_website(brand, ed_key, b)
        w, h = int(b.get("w") or meta.get("w") or 0), int(
            b.get("h") or meta.get("h") or 0
        )
        alt = esc(b.get("alt") or "Advertiser")
        key = AD_HREF.format(len(ads))
        targets = tile_targets(b, ed_key, root) if cls == "ad--fea" else leaderboard_targets(b, ed_key, root)
        ads.append({"key": key, **targets})
        return (
            f'<a class="ad {cls}" href="{key}" rel="sponsored noopener" data-ad="{esc(b.get("id") or "")}"'
            f'{" hidden" if hidden else ""}><img src="{root}assets/banners/{esc(b["file"])}" alt="{alt}" width="{w}" height="{h}" loading="lazy"></a>'
        )

    def pool(name: str, cls: str) -> str:
        return "".join(ad(b, cls, i > 0) for i, b in enumerate(slots.get(name) or []))

    label = '<p class="ads__lbl">Advertisement</p>'
    top = pool("top", "ad--ban")
    resp = pool("responsive", "ad--ban")
    fea = "".join(
        ad(b, "ad--fea", False)
        for b in slots.get("featured") or []
        if is_employer_ad(b)
    )
    out_top = (
        f'<aside class="ads ads--top" aria-label="Advertisement"><div class="wrap">{label}<div class="ads__in" data-ad-rotate>{top}</div></div></aside>'
        if top
        else ""
    )
    out_fea = ""
    if fea or resp:
        out_fea = (
            '<aside class="ads ads--fea" aria-labelledby="h-fea-emp"><div class="wrap">'
            + (
                f'<h2 class="ads__h" id="h-fea-emp">Featured employers</h2><div class="ads__tiles" data-ad-shuffle>{fea}</div>'
                if fea
                else '<h2 class="vh" id="h-fea-emp">Advertisement</h2>'
            )
            + (
                f'{label}<div class="ads__in" data-ad-rotate>{resp}</div>'
                if resp
                else ""
            )
            + "</div></aside>"
        )
    return {"banner_top": out_top, "banner_fea": out_fea, "ads": ads}


def banner_phases(
    brand: dict[str, Any], ed_key: str, root: str
) -> list[dict[str, Any]]:
    """The slot markup per period between end dates, for the Worker to pick per request (render/brand.js
    bannerSlots): [{"until": UTC instant or "" (open-ended), banner_top, banner_fea, ads}], in time order; a phase
    applies while now < until. Phase i is banner_slot_parts evaluated at the previous phase's end.
    """
    cuts = sorted(
        {e for e in ((brand.get("ad_ends") or {}).get(ed_key) or {}).values() if e}
    )
    out, prev = [], None
    for until in [*cuts, ""]:
        out.append({"until": until, **banner_slot_parts(brand, ed_key, root, prev)})
        prev = until
    return out


def resolve_ad_hrefs(
    parts: dict[str, Any], live_norms: set[str] | frozenset[str]
) -> dict[str, str]:
    """Fill each ad's href: its employer search while that employer has live roles, else the advertiser's own site.
    render/brand.js bannerSlots is the same loop."""
    out = {
        "banner_top": parts.get("banner_top") or "",
        "banner_fea": parts.get("banner_fea") or "",
    }
    for a in parts.get("ads") or []:
        href = esc(a["search"] if a["norm"] and a["norm"] in live_norms else a["away"])
        out = {k: v.replace(a["key"], href) for k, v in out.items()}
    return out


def banner_slots(
    brand: dict[str, Any],
    ed_key: str,
    root: str,
    live_norms: set[str] | frozenset[str] = frozenset(),
    now: str | None = None,
) -> dict[str, str]:
    """Slot markup with hrefs resolved against `live_norms` (the name_norm of every employer with a live role);
    ads past their end date (as of `now`, default the build's wall clock) are left out. No link leaves the board.
    """
    return resolve_ad_hrefs(
        banner_slot_parts(brand, ed_key, root, now or utc_now_iso()), live_norms
    )


BANNER_MAX_BYTES = 64 * 1024


def ship_banner(src_file: Path, dst: Path) -> None:
    """Copy a captured banner; a PNG over BANNER_MAX_BYTES (eye r5 R5-10: a 120x60 tile at 490 KB, an embedded colour
    profile) is re-encoded losslessly at the same pixels without metadata. The source keeps its captured sha256.
    """
    if src_file.suffix.lower() == ".png" and src_file.stat().st_size > BANNER_MAX_BYTES:
        try:
            from PIL import (
                Image,
            )  # noqa: PLC0415  (optional: without Pillow the captured file ships as is)
        except ImportError:
            print(
                f"WARN  {src_file.name}: {src_file.stat().st_size} bytes, Pillow missing: shipped unoptimised",
                file=sys.stderr,
            )
        else:
            with Image.open(src_file) as im:
                im.load()
                clean = Image.new(im.mode, im.size)
                clean.putdata(list(im.getdata()))
                clean.save(dst, format="PNG", optimize=True)
            if dst.stat().st_size < src_file.stat().st_size:
                return
    shutil.copy2(src_file, dst)


def logo_manifest(logos_dir: Path) -> dict[str, str]:
    """{employer name lower: file} from the scraper's logos.json; {} when absent."""
    path = logos_dir / "logos.json"
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k).lower(): str(v.get("file") or "") for k, v in raw.items() if isinstance(v, dict) and v.get("file") and not str(k).startswith(("site:", "client:"))}


def place_words(src: Path) -> tuple[list[str], list[str]]:
    """(Irish place words, British place words) from the two region tables,
    for loc_class. Northern Ireland's aliases are left out of the British list
    (NI_WORDS covers them) and ambiguous short aliases are dropped."""
    def words(ed: str, skip: set[str]) -> list[str]:
        path = src / "data" / f"regions_{ed}.json"
        if not path.exists():
            return []
        table = json.loads(path.read_text(encoding="utf-8"))
        out: list[str] = []
        for name, aliases in table["regions"].items():
            if name in skip:
                continue
            for w in [name] + list(aliases):
                w = w.lower()
                if len(w) > 3 and w not in ("down", "country", "nationwide"):
                    out.append(w)
        return out
    return words("ie", set()), words("uk", {"Northern Ireland"})


def ni_place_words(src: Path) -> list[str]:
    """Northern Ireland aliases from the src region table (lower-case, the
    ambiguous short ones dropped), for loc_class."""
    path = src / "data" / "regions_uk.json"
    if not path.exists():
        return []
    table = json.loads(path.read_text(encoding="utf-8"))
    return [w.lower() for w in table["regions"].get("Northern Ireland", []) if w.lower() not in _NI_AMBIGUOUS]


def rnd(x: float, ndigits: int = 0) -> float:
    """Round half away from zero like JavaScript's Math.round (Python's
    round() is banker's: round(324.5) == 324, Math.round(324.5) == 325)."""
    q = Decimal(1).scaleb(-ndigits)
    v = float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))
    return int(v) if ndigits <= 0 else v


def fx_round(v: float) -> int:
    """Round a converted equivalent by its magnitude (mirror of lib.js fxRound): < 100 to the whole unit,
    < 1,000 to the nearest 10, else the nearest 100, so 'about £17/hr' never collapses to '£0/hr'."""
    a = abs(v)
    return rnd(v, -2 if a >= 1000 else -1 if a >= 100 else 0)


JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def check_dataset(data: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if not data["jobs"]:
        problems.append("no usable jobs after normalisation")
    for j in data["jobs"]:
        if not JOB_ID_RE.match(j["id"]):
            problems.append(f"job id is not a safe path segment (^[A-Za-z0-9_-]+$): {j['id']!r}")
        if any(ch in j["title"] for ch in "<>"):
            problems.append(f"title contains angle brackets: {j['title']!r}")
        if "|" in " ".join(j["sectors"]):
            problems.append(f"sector contains '|': {j['sectors']}")
    return problems


# ------------------------------------------------------------------ brief.md facts

def read_brief(src: Path) -> dict[str, Any]:
    """brief.md is written by the research worker. Facts are its bullet lines;
    a heading containing 'fact' narrows the list. Nothing else is inferred."""
    path = src / "data" / "brief.md"
    if not path.exists():
        return {"facts": [], "b_corp": False, "employer_points": [], "text": "", "social": []}
    text = path.read_text(encoding="utf-8")
    facts: list[str] = []
    employer_points: list[str] = []
    section = ""
    for line in text.splitlines():
        if line.startswith("#"):
            section = line.lower()
            continue
        m = re.match(r"^\s*[-*]\s+(.+)", line)
        if not m:
            continue
        item = re.sub(r"\s+", " ", m.group(1)).strip()
        if "employer" in section or "advertis" in section:
            employer_points.append(item)
        elif "fact" in section or "why" in section or not section:
            facts.append(item)
    social = re.findall(r"https?://(?:www\.)?(?:linkedin\.com|twitter\.com|x\.com|facebook\.com|instagram\.com|bsky\.app)/[^\s)>\]]+", text)
    return {"facts": facts, "b_corp": bool(re.search(r"\bB[\s-]?Corp\b", text)), "employer_points": employer_points,
            "text": text, "social": sorted(set(social))}


def derived_facts(data: dict[str, Any]) -> list[tuple[str, str]]:
    facts: list[tuple[str, str]] = []
    n_sites = len(data["network_sites"])
    if n_sites:
        facts.append((f"One of {n_sites} specialist boards", "GreenJobs is part of a network of sites, each dedicated to one corner of the green economy — so a role posted here reaches the right readers."))
    m = re.search(r"\b(19|20)\d{2}\b", data["about"])
    if m:
        facts.append((f"Green recruitment since {m.group(0)}", "Wholly dedicated to environmental and renewable energy roles — not a general board with a green filter."))
    contact = data["contact"] or {}
    addr = str(contact.get("address") or "")
    if addr:
        town = "Ennis, Co. Clare" if "ennis" in addr.lower() else addr.split(",")[0]
        facts.append((f"Real people in {town}", "Phone and email support in local hours, for candidates and employers alike."))
    return facts[:3]


# ------------------------------------------------------------------ rendering primitives

def render(template: str, ctx: dict[str, str]) -> str:
    """{{key}} substitution. Values are already HTML. Unknown keys fail loudly."""
    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in ctx:
            raise KeyError(f"template key {{{{{key}}}}} has no value")
        return ctx[key]
    return re.sub(r"\{\{([a-zA-Z0-9_:]+)\}\}", sub, template)


def sparkline_weeks(jobs: list[dict[str, Any]], today: date, weeks: int = 8) -> list[int]:
    counts = [0] * weeks
    for j in jobs:
        if not j["posted"]:
            continue
        try:
            d = date.fromisoformat(j["posted"])
        except ValueError:
            continue
        idx = weeks - 1 - (today - d).days // 7
        if 0 <= idx < weeks:
            counts[idx] += 1
    return counts


def sparkline_svg(vals: list[int], w: int = 120, h: int = 34) -> str:
    mx = max(vals) or 1
    n = len(vals)
    pad = 3
    pts = [((pad + i * (w - 2 * pad) / max(1, n - 1)), (h - pad - (v / mx) * (h - 2 * pad))) for i, v in enumerate(vals)]
    line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    lx, ly = pts[-1]
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" aria-hidden="true" focusable="false"><path class="fill" d="{line} L{lx:.1f},{h} L{pts[0][0]:.1f},{h}Z"/>'
            f'<path d="{line}" pathLength="1"/><circle cx="{lx:.1f}" cy="{ly:.1f}" r="3"/></svg>')


def no_salary(lo: Any, hi: Any) -> bool:
    """No figure above 0: "0 to 0" is an unfilled form, not a salary. Mirror of lib.js noSalary."""
    return not any(isinstance(v, (int, float)) and v > 0 for v in (lo, hi))


def salary_label(j: dict[str, Any], ed_cur: str = "") -> str:
    """Mirror of lib.js salaryLabel for server-rendered cards. Always in the
    advertised currency; with ed_cur given and different from the job's, the
    label gains "(advertised in euros, about £…)" at the fixed rate (B2)."""
    cur = j.get("cur") or ""
    sym = CUR_SYM.get(cur, "")

    def money(n: float, s: str = sym) -> str:
        if n >= 1000:
            return f"{s}{int(n / 1000)}k" if n % 1000 == 0 else f"{s}{rnd(n / 100) / 10:g}k"
        return f"{s}{n:g}"
    lo, hi = j.get("sal_min"), j.get("sal_max")
    if no_salary(lo, hi):
        return ""
    per = {"year": "", "month": "/mo", "hour": "/hr", "day": "/day", "week": "/wk"}.get(j.get("period") or "year", "")
    prefix = "up to " if (hi is None and lo is not None and re.search(r"up to", j.get("sal_text") or "", re.I)) else ""

    def fmt(a: float | None, b: float | None, s: str) -> str:
        if a is not None and b is not None and a != b:
            return f"{money(a, s)}–{money(b, s).lstrip(s)}{per}"
        return f"{prefix}{money(a if a is not None else b, s)}{per}"  # type: ignore[arg-type]
    label = fmt(lo, hi, sym)
    if ed_cur and cur and cur != ed_cur and fx_convert(1, cur, ed_cur) != 1:
        eq_lo = fx_round(fx_convert(lo, cur, ed_cur)) if lo is not None else None
        eq_hi = fx_round(fx_convert(hi, cur, ed_cur)) if hi is not None else None
        label += f" (advertised in {CUR_NAME.get(cur, cur)}, about {fmt(eq_lo, eq_hi, CUR_SYM.get(ed_cur, ''))})"
    return label


def currency_note(j: dict[str, Any], ed_cur: str) -> str:
    """'Advertised in euros' when the advertised currency differs from the edition's, else ''."""
    cur = j.get("cur") or ""
    if not cur or cur == ed_cur or (j.get("sal_min") is None and j.get("sal_max") is None):
        return ""
    return f"Advertised in {CUR_NAME.get(cur, cur)}"


ANNUAL_MULT = {"year": 1, "month": 12, "week": 52, "day": 230, "hour": 1950}  # mirrors lib.js annual()
COMPARABLE_CURRENCIES = {"EUR", "GBP"}  # the only currencies with a fixed rate; anything else is shown but never compared


def median_salary(jobs: list[dict[str, Any]], sym: str, ed_cur: str = "") -> str:
    """Median of annualised range midpoints in the edition currency, formatted
    like lib.js money(); the same figure JavaScript recomputes, so the page is
    right before JS runs."""
    mids: list[float] = []
    for j in jobs:
        a = annual_mid(j, ed_cur)
        if a:
            mids.append(a[2])
    if not mids:
        return "n/a"
    mids.sort()
    k = len(mids) // 2
    med = mids[k] if len(mids) % 2 else (mids[k - 1] + mids[k]) / 2
    return money_k(med, sym)


def date_long(iso: str) -> str:
    """'2026-09-22' -> '22 September 2026'. Every date a visitor reads goes
    through here (visual N4); ISO stays only in datetime= attributes and JSON-LD."""
    if not iso:
        return ""
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


def snapshot_label(iso: str) -> str:
    """'2026-09-22' -> 'Snapshot of 22 September 2026'."""
    return f"Snapshot of {date_long(iso)}"


def ago(iso: str, today: date) -> str:
    if not iso:
        return ""
    try:
        d = (today - date.fromisoformat(iso)).days
    except ValueError:
        return ""
    if d <= 0:
        return "Today"
    if d == 1:
        return "Yesterday"
    if d < 7:
        return f"{d} days ago"
    if d < 30:
        return f"{rnd(d / 7)} wk ago"
    return f"{rnd(d / 30)} mo ago"


FEATURED_TAG = '<span class="tag tag--feat">Featured</span>'  # GAP 7: live marks a featured advert (featuredJob card)
SAVE_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4z"/></svg>'


def logo_img(j: dict[str, Any], root: str, cls: str = "role__logo") -> str:
    if j.get("logo"):
        return (f'<img class="{cls}" src="{root}assets/logos/{esc(j["logo"])}" alt="{esc(j.get("employer") or "Employer logo")}" width="{j["lw"] or 200}" height="{j["lh"] or 80}" loading="lazy" decoding="async">')
    initial = esc((j.get("employer") or "?")[:1])
    return f'<div class="{cls} role__logo--t" aria-hidden="true">{initial}</div>'


# Display form of a multi-select location (eye review r2 m3). The old platform stores every ticked box, so a
# role reads "West Yorkshire, Scotland (nationwide)" or "London Central, West Yorkshire, England". When a list names
# real places, the country-wide ticks ("England", "United Kingdom (UK)", "Ireland", "Country") add nothing and go,
# "(nationwide)" is dropped, London's sub-areas read the usual way round and duplicates collapse. A location that is
# only country ticks is left as it is (the loc badge and Location row word those). Idempotent; same as the Worker's
# render/lib.js displayLocation.
LOC_BROAD = {"england", "united kingdom", "united kingdom (uk)", "uk", "great britain", "ireland", "republic of ireland", "country"}
LOC_RENAME = {"london central": "Central London", "london city": "City of London", "london north": "North London", "london south": "South London",
              "london east": "East London", "london west": "West London", "london south east": "South East London",
              "london south west": "South West London", "london north west": "North West London", "london north east": "North East London",
              "monagahan": "Monaghan"}


# Eye review r3 m3: a UK nation tick ("Scotland (nationwide)", "Wales", "Northern Ireland") next to real places is
# checked against the places' own nation (regions_uk.json: the Scotland / Wales / Northern Ireland rows, every other
# region is England). Same nation: redundant, dropped. Another nation: a second area, shown "anywhere in Scotland",
# so "West Yorkshire, Scotland (nationwide)" never reads as if West Yorkshire were in Scotland; the importer queues
# that job for staff (location_review_reason). UK_NATION_PLACES is exported to the Worker (site_assets.gen.js NATIONS).
NATION_NAMES = {"england": "England", "scotland": "Scotland", "wales": "Wales", "northern ireland": "Northern Ireland"}


def _uk_nation_places() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in NATION_NAMES}
    path = Path(__file__).resolve().parents[3] / "deliverables" / PROJECT / "src" / "data" / "regions_uk.json"
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out  # no table: no place has a nation, so every tick stays as written
    for name, aliases in table["regions"].items():
        n = name.lower() if name.lower() in out else "england"
        for a in [name, *aliases]:
            w = a.lower()
            if w not in _NI_AMBIGUOUS and w not in out[n]:
                out[n].append(w)
    return out


UK_NATION_PLACES = _uk_nation_places()


def _tick_nation(name: str) -> str | None:
    m = re.fullmatch(r"(?:anywhere in\s+)?(england|scotland|wales|northern ireland)", name.strip(), flags=re.I)
    return m.group(1).lower() if m else None


def place_nation(name: str) -> str | None:
    low = name.lower()
    for n, words in UK_NATION_PLACES.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low) for w in words):
            return n
    return None


def _named_parts(loc: str) -> tuple[list[str], list[str]]:
    # B5.1: old-platform multi-selects are stored "Dublin|| Louth"; "||" splits like "," (Worker displayLocations).
    parts = [p.strip() for p in re.split(r",|\|\|", str(loc or "")) if p.strip()]

    def bare(p: str) -> str:
        return re.sub(r"\s*\(nationwide\)$", "", p, flags=re.I).strip()

    out: list[str] = []
    for p in parts:
        if bare(p).lower() in LOC_BROAD:
            continue
        name = LOC_RENAME.get(bare(p).lower(), bare(p))
        if name.lower() not in (o.lower() for o in out):
            out.append(name)
    return parts, out


def display_location(loc: str) -> str:
    parts, names = _named_parts(loc)
    if len(parts) < 2:
        return LOC_RENAME.get(parts[0].lower(), parts[0]) if parts else str(loc or "").strip()
    if not names:
        return ", ".join(parts)
    places = [n for n in names if _tick_nation(n) is None]
    if not places:
        return ", ".join(names)
    home = {place_nation(n) for n in places}
    out: list[str] = []
    for n in names:
        t = _tick_nation(n)
        if t is None:
            out.append(n)
        elif t not in home:
            out.append(f"anywhere in {NATION_NAMES[t]}")
    return ", ".join(out)


def location_review_reason(loc: str) -> str | None:
    """Why staff should confirm a location, or None: a nation-wide tick for a nation none of the named places is in
    (old-platform multi-select, e.g. "West Yorkshire, Scotland (nationwide)"). The quote is the source value."""
    parts, names = _named_parts(loc)
    places = [n for n in names if _tick_nation(n) is None]
    home = {place_nation(n) for n in places}
    odd = [NATION_NAMES[t] for t in (_tick_nation(n) for n in names) if t and t not in home]
    if len(parts) >= 2:  # eye r4: other multi-region strings go to staff too (never silently shown as written)
        nations = sorted({NATION_NAMES[x] for x in home if x})
        if len(nations) > 1 and not odd:
            return f'location "{str(loc).strip()[:80]}": places in {" and ".join(nations)} on one advert'[:150]
        low = [re.sub(r"\s*\(nationwide\)$", "", p, flags=re.I).strip().lower() for p in parts]
        if any(re.match(r"ireland\b|republic of ireland", p) for p in low) and any(re.match(r"united kingdom|uk\b|great britain", p) for p in low):
            return f'location "{str(loc).strip()[:80]}": both the UK and Ireland ticked'[:150]
    if len(parts) < 2 or not places or not odd:
        return None
    where = ", ".join(f"{p} ({NATION_NAMES.get(place_nation(p) or '', 'nation unknown')})" for p in places)
    return f'location "{str(loc).strip()[:80]}": {where} listed with {", ".join(odd)}-wide'[:150]


def loc_badge(j: dict[str, Any]) -> str:
    lc = j.get("loc_class") or ""
    return f'<span class="tag tag--loc" data-loc="{esc(lc)}">{esc(LOC_LABEL.get(lc, ""))}</span>' if lc in LOC_LABEL else ""


def sep_pair(text: str, who: str = "") -> str:
    """'Dacorum Borough [Council · Hertfordshire]': the separator is nowrap with the
    employer's last word and the location's first word, so it never starts a line (r3 #4); mirrors lib.js sepPair."""
    words = esc(str(text or "")).split(" ")
    head = words.pop(0)
    emp = esc(str(who or "")).split(" ")
    last = emp.pop()
    return (f'<span class="row__emp">{(" ".join(emp) + " ") if emp else ""}<span class="row__pair">{(last + " ") if last else ""}'
            f'<span class="row__sep" aria-hidden="true">· </span>{head}</span>{(" " + " ".join(words)) if words else ""}</span>')


def role_card(j: dict[str, Any], root: str, jobs_dir: str, today: date, ed_cur: str = "") -> str:
    sal = salary_label(j, ed_cur)
    chips = FEATURED_TAG * bool(j.get("featured")) + (f'<span class="tag tag--sal">{esc(sal)}</span>' if sal else "") + (f'<span class="tag tag--type">{esc(j["type"])}</span>' if j["type"] else "") + loc_badge(j)
    return (f'<article class="role reveal{" role--feat" if j.get("featured") else ""}">'
            f'<div class="role__top">{logo_img(j, root)}<button class="save" type="button" data-save="{esc(j["id"])}" data-title="{esc(j["title"])}" aria-pressed="false" aria-label="Save: {esc(j["title"])}">{SAVE_ICON}</button></div>'
            f'<h3><a href="{jobs_dir}{esc(j["href"])}">{esc(j["title"])}</a></h3>'
            f'<p class="role__emp">{sep_pair(j["location"], j["employer"])}</p>'
            f'<div class="role__meta">{chips}<time datetime="{esc(j["posted"])}">{esc(ago(j["posted"], today))}</time></div>'
            + (f'<p class="role__note">{esc(UNVERIFIED_NOTE)}.</p>' if j.get("currency_source") == UNVERIFIED_SOURCE else "") + '</article>')


LEVELS: list[tuple[str, re.Pattern[str]]] = [
    ("Director/Associate", re.compile(r"\b(director|associate director|head of|chief|partner|vice president|vp)\b", re.I)),
    ("Senior/Principal", re.compile(r"\b(senior|principal|lead(?!-free)|chartered)\b", re.I)),  # "lead-free" is a material, not a rank
    # "Assistant Project Manager" / "Assistant Director" are mid-level titles, not early-career ones.
    ("Graduate/Early career", re.compile(r"\b(graduate|junior|trainee|intern|internship|apprentice|entry[- ]level|assistant(?!(?:\s+\w+){0,2}\s+(?:manager|director|head|lead|engineer|ecologist|consultant)\b)|placement|student)\b", re.I)),
]


def contract_row(j: dict[str, Any]) -> str:
    """One facts-panel row for the pattern of employment (visual 24): the
    contract tags, with the scraped type folded in only when it adds a value
    the tags do not already say (e.g. 'Home Based')."""
    labels = [CONTRACT_LABEL[c] for c in j.get("contract") or []]
    typ = str(j.get("type") or "").strip()
    if typ and typ.lower().replace(" ", "-") not in {lb.lower() for lb in labels} and typ.lower() not in {"home based", "home-based"}:
        labels.append(typ)
    return ", ".join(labels)


def no_break_dash(title: str) -> str:
    """'Landscape Developer – UK & Ireland' keeps its dash but never wraps
    before it: the space before an en/em dash becomes a no-break space."""
    return re.sub(r" ([\u2013\u2014])", "\u00a0\\1", title)


def level_of(title: str) -> str:
    """Career level read from the title alone (a rule, labelled as such on the
    page): Director/Associate > Senior/Principal > Graduate/Early career, else Mid-level."""
    for name, pat in LEVELS:
        if pat.search(title):
            return name
    return "Mid-level"


LATEST_JOBS: dict[str, list[dict[str, Any]]] = {}  # set by --latest-json ED=PATH: the live export's newest jobs per edition
LATEST_N = 8


def slug_of(job_id: str) -> str:
    """D1 id -> public slug (routes/board.js slugOf): ie:strat:115 -> 115, ie:gaia:93 -> gaia-93."""
    _, source, ref = (str(job_id).split(":", 2) + ["", "", ""])[:3]
    return ref if source == "strat" else f"{source}-{ref}"


def is_open(closing: Any, today: date) -> bool:
    """Open on `today`: no closing date, or a closing date (YYYY-MM-DD[...]) on or after today."""
    return not closing or str(closing)[:10] >= today.isoformat()


# ---------------------------------------------------------------- rule A: the live D1 set is the only job source
# Operator 4 Dec 2026: a board build (staging or production) takes its jobs ONLY from the live D1 rows the Worker
# serves (release.py fetch_live_dataset: read-only SELECT with the Worker's LIVE_SQL columns, keyset-paginated).
# The September snapshot (src/data/{ie,uk}.json) is never a job source of a board build: build() refuses a
# --board-site build whose datasets are not marked live_source = "d1". The snapshot stays a test fixture and the
# source of non-job metadata (about, contact, network sites, employer directory).
LIVE_SOURCE = "d1"
LIVE_META_KEYS = ("site", "base_url", "employers", "about", "about_source", "contact", "network_sites")


# sanitise.js NAMED: the named entities employer adverts use (unescapeHtml / decodePlainEntities); others stay as typed.
_NAMED = {"amp": "&", "lt": "<", "gt": ">", "colon": ":", "Tab": "\t", "NewLine": "\n", "quot": '"', "apos": "'", "nbsp": "\u00a0",
          "bull": "\u2022", "ndash": "\u2013", "mdash": "\u2014", "pound": "\u00a3", "euro": "\u20ac", "hellip": "\u2026",
          "rsquo": "\u2019", "lsquo": "\u2018", "rdquo": "\u201d", "ldquo": "\u201c", "middot": "\u00b7", "copy": "\u00a9", "reg": "\u00ae"}
_FMT_BREAK = re.compile(r"</?(?:br|p|div|li|ul|ol|h[1-6]|tr|table)\s*/?>", re.I)
_FMT_DROP = re.compile(r"</?(?:b|strong|i|em|u|span|font|html|body|a)\s*/?>", re.I)


def _entity(m: re.Match[str]) -> str:
    e = m.group(1)
    if e[0] != "#":
        return _NAMED.get(e, m.group(0))
    n = int(e[2:], 16) if e[1] in "xX" else int(e[1:])
    return "\ufffd" if n == 0 or n > 0x10FFFF or 0xD800 <= n <= 0xDFFF else chr(n)


def decode_plain_entities(s: str) -> str:
    """Plain text that holds entity codes (&nbsp; &lt; &#x2019; ...) from an HTML-to-text export shows the characters,
    not the codes: decoded ONCE (semicolon required), then escaped by the caller, so a decoded < or > is text, never
    markup. Double-encoded formatting tokens (&lt;br&gt; &lt;/b&gt;) are layout: break tokens -> newline, inline ones
    dropped. Same rule as sanitise.js decodePlainEntities (A2 fix 1, static/Worker parity)."""
    s = str(s)
    t = re.sub(r"&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z]+);", _entity, s)
    return t if t == s else _FMT_DROP.sub("", _FMT_BREAK.sub("\n", t))


def d1_description_html(text: str) -> str:
    """D1 description: imported adverts keep the employer's HTML (normalise() sanitises it, as the Worker's job page
    does); console-written ones are plain text -> entity codes decoded once, then escaped paragraphs on blank lines."""
    if re.search(r"<(p|div|br|ul|ol|li|strong|b|em|i|h[1-6]|a|span|table|/?o:p|/?st1:[a-z]+)\b", str(text or ""), re.I):
        return str(text)
    plain = decode_plain_entities(str(text or ""))
    paras = [p.strip() for p in re.split(r"\n\s*\n", plain.replace("\r\n", "\n")) if p.strip()]
    return "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in paras)


def d1_row_to_raw(r: dict[str, Any], ed_key: str) -> dict[str, Any]:
    """One D1 row (LIVE_SQL columns) -> the dataset job normalise() reads. Field mapping (each D1 column is the
    closest live field; nothing is invented):
      id <- slug_of(jobs.id) (the public slug the Worker routes, /{ed}/jobs/<slug>/)
      url <- https://{edition domain}/{ed}/jobs/<slug>/ (D1 keeps no source URL for a public job; apply never uses it:
             apply_mode is always email|link in D1)
      description_html <- description (escaped, paragraphs); salary_min/max <- sal_min/max; currency, period;
      salary_text <- sal_text; type <- job_type; posted <- posted_at (else created_at); closing <- closing_at;
      region (all of regions_json when present), location (old-platform "||" lists -> ", "); sectors <- sectors_json; hide_contact <- job_promotions;
      featured <- the live brand capture (normalise: brand_featured); regions / loc_class / level / contract <- derived
      by normalise from region + location + title, exactly as for every other dataset row."""
    slug = slug_of(str(r.get("id") or ""))
    try:
        sectors = json.loads(r.get("sectors_json") or "[]")
    except ValueError:
        sectors = []
    loc = " ".join(str(r.get("location") or "").split())
    ed = EDITIONS[ed_key]
    split = lambda names: split_regions(ed, names, r.get("f_workplace"), r.get("f_loc"))  # noqa: E731
    loc = split([loc])[0]
    chosen = split(staff_regions(r.get("regions_json")))
    region = split([str(r.get("region") or "")])[0]
    if not chosen and region in (ed["none"], ed["remote"]):
        chosen = [region]
    return {
        "id": slug, "slug": slug, "title": str(r.get("title") or ""), "employer": str(r.get("employer") or ""),
        "location": ", ".join(x.strip() for x in loc.split("||") if x.strip()) if "||" in loc else loc,
        # request 4: every chosen region feeds the region text (loc_class sees a London + abroad job as cross, not
        # as abroad-only) and resolve_regions lists the job under each one; no facets row -> the legacy region
        "region": ", ".join(chosen) if chosen else region, "staff_regions": chosen,
        "type": str(r.get("job_type") or ""),
        "salary_min": r.get("sal_min"), "salary_max": r.get("sal_max"), "currency": r.get("currency") or None,
        "period": r.get("period") or None, "salary_text": str(r.get("sal_text") or ""),
        "sectors": [x for x in sectors if isinstance(x, str)], "live_sectors": True,
        "posted": str(r.get("posted_at") or r.get("created_at") or "")[:10], "closing": str(r.get("closing_at") or "")[:10],
        "status": "live", "summary": str(r.get("summary") or ""), "description_html": d1_description_html(r.get("description") or ""),
        "url": f"https://{EDITIONS[ed_key]['domain']}/{ed_key}/jobs/{slug}/",
        "apply_mode": str(r.get("apply_mode") or "email"), "apply_url": str(r.get("apply_url") or ""),
        "hide_contact": 1 if r.get("hide_contact") in (1, True, "1") else 0,
    }


def d1_dataset(rows: list[dict[str, Any]], ed_key: str, meta: dict[str, Any], today_iso: str) -> dict[str, Any]:
    """The board dataset for one edition: the live D1 rows as jobs + the snapshot's non-job metadata only."""
    if not rows:
        raise ValueError(f"{ed_key}: the live D1 source returned 0 jobs; a board build never falls back to the snapshot")
    out = {k: meta[k] for k in LIVE_META_KEYS if k in meta}
    out.update({"fetched": today_iso[:10], "live_source": LIVE_SOURCE, "jobs": [d1_row_to_raw(r, ed_key) for r in rows]})
    return out


def live_floor_problem(ed_key: str, n_rows: int, stats: dict[str, Any] | None) -> str:
    """Floor: 0 live rows, or fewer than half of /api/stats live_jobs, fails the build (a partial read)."""
    if n_rows <= 0:
        return f"{ed_key}: the live job source returned 0 jobs"
    want = (stats or {}).get("live_jobs")
    if isinstance(want, int) and want > 0 and n_rows * 2 < want:
        return f"{ed_key}: the live job source returned {n_rows} jobs, under 50% of /api/stats live_jobs {want}"
    return ""


_CLOSING_KEYS = ("closing", "closing_at")


def closed_jobs_in_tree(out: Path, today: date) -> list[str]:
    """Rule A build-time assertion: every shipped .json file and every JSON block / data-closing attribute in every
    shipped .html file holds 0 jobs whose closing date is before `today`. Returns 'file: id closing' lines."""
    t = today.isoformat()
    found: list[str] = []

    def walk(node: Any, where: str) -> None:
        if isinstance(node, dict):
            c = next((str(node[k])[:10] for k in _CLOSING_KEYS if node.get(k)), "")
            if c and "title" in node and re.fullmatch(r"\d{4}-\d{2}-\d{2}", c) and c < t:
                found.append(f"{where}: {node.get('id')} closing {c}")
            for v in node.values():
                walk(v, where)
        elif isinstance(node, list):
            for v in node:
                walk(v, where)

    for f in sorted(out.rglob("*")):
        if not f.is_file() or f.suffix not in (".json", ".html"):
            continue
        rel = str(f.relative_to(out))
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix == ".json":
            try:
                walk(json.loads(text), rel)
            except ValueError:
                continue
            continue
        for m in re.finditer(r'<script type="application/(?:ld\+)?json"[^>]*>(.*?)</script>', text, re.S):
            try:
                walk(json.loads(m.group(1)), rel)
            except ValueError:
                continue
        for m in re.finditer(r'data-closing="(\d{4}-\d{2}-\d{2})"', text):
            if m.group(1) < t:
                found.append(f"{rel}: data-closing {m.group(1)}")
    return found


def latest_jobs(src: Path, ed_key: str, jobs: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    """The home "Latest roles": the live export's rows (LATEST_JOBS, from the deployed Worker's /api/jobs) when the
    build has them, else this build's jobs; either way only jobs still open today, newest first, at most LATEST_N."""
    if ed_key not in LATEST_JOBS:
        open_jobs = [j for j in jobs if is_open(j.get("closing"), today)]
        return sorted(open_jobs, key=lambda x: (x["posted"], x["title"]), reverse=True)[:LATEST_N]
    lmaps = logo_maps(src, ed_key)
    brand = load_brand(src)
    out: list[dict[str, Any]] = []
    for r in LATEST_JOBS[ed_key]:
        slug = slug_of(r.get("id") or "")
        if not SLUG_PUBLIC_RE.match(slug) or not is_open(r.get("closing"), today):
            continue
        sectors = [s for s in (r.get("sectors") or []) if isinstance(s, str)]
        color = next((c for n, c, _, _ in TAXONOMY if sectors and n == sectors[0]), "")
        employer = str(r.get("employer") or "Confidential employer").strip()
        logo, lw, lh = logo_lookup(lmaps, slug, employer)
        out.append({"id": slug, "href": f"{slug}/index.html", "title": str(r.get("title") or "").strip(), "employer": employer,
                    "location": display_location(str(r.get("location") or EDITIONS[ed_key]["none"]).strip()),
                    "type": canon_type(r.get("type")), "posted": str(r.get("posted") or "")[:10], "closing": str(r.get("closing") or "")[:10] or None,
                    "sectors": sectors, "color": color, "sal_label": str(r.get("sal_text") or "").strip()[:60],
                    "logo": logo, "lw": lw, "lh": lh, "featured": bool(brand_featured(brand, ed_key, slug))})
        if len(out) == LATEST_N:
            break
    return out


SLUG_PUBLIC_RE = re.compile(r"^(?:\d{1,20}|(gj|gaia|broadbean|idibu|logicmelon)-[A-Za-z0-9-]{1,64})$")  # routes/board.js SLUG_RE


def home_row(j: dict[str, Any], root: str, jobs_dir: str, today: date, ed_cur: str = "") -> str:
    """The jobs-page row (jobs.js row()) rendered at build time for the home
    listing, plus a career-level chip and the location badge (B3)."""
    sal = salary_label(j, ed_cur) or str(j.get("sal_label") or "")  # live-export rows carry only the advertised text
    lvl = level_of(j["title"])
    # same chip as jobs.js row(): the label sits in .tag__t so a long sector wraps inside the pill at two lines,
    # not as a bare text node squeezed to three beside the Featured/level/location chips (layout R2 at 390px)
    sec = (
        f'<span class="tag tag--sec"><i style="background:{esc(j["color"] or "")}"></i><span class="tag__t">{esc(j["sectors"][0])}</span></span>'
        if j["sectors"]
        else ""
    )
    salc = (f'<span class="tag tag--sal">{esc(sal)}</span>' if sal else "") + loc_badge(j)
    return (
        f'<article class="row{" row--feat" if j.get("featured") else ""}" data-id="{esc(j["id"])}"'
        + (f' data-closing="{esc(j["closing"])}"' if j.get("closing") else "")  # live.js drops a row once its date passes
        + f'>{logo_img(j, root)}'
        # the job's own page as the Worker serves it, /{ed}/jobs/<id>/ (live test 4 Dec: ".../jobs/<n>/index.html" 410'd)
        f'<div class="row__body"><h3><a href="{jobs_dir}{esc(j["href"].removesuffix("index.html"))}">{esc(j["title"])}</a></h3>'
        f'<div class="row__meta"><span>{esc(j["employer"])}</span><span aria-hidden="true">·</span><span>{esc(j["location"])}</span>'
        + FEATURED_TAG * bool(j.get("featured"))
        + f'<span class="tag tag--lvl" title="Career level">{esc(lvl)}</span>'
        f"{salc}{sec}</div></div>"
        f'<div class="row__r"><time datetime="{esc(j["posted"])}">{esc(ago(j["posted"], today))}</time><span>{esc(j["type"])}</span></div>'
        f'<button class="save" type="button" data-save="{esc(j["id"])}" data-title="{esc(j["title"])}" aria-pressed="false" aria-label="Save: {esc(j["title"])}">{SAVE_ICON}</button></article>'
    )


def sector_stat(in_sector: list[dict[str, Any]], sym: str) -> str:
    """One real figure per sector tile: the median disclosed salary when at
    least three roles disclose one, otherwise how many disclose pay."""
    ed_cur = {"€": "EUR", "£": "GBP"}.get(sym, "")
    disclosed = sum(1 for j in in_sector if annual_mid(j, ed_cur))  # same rule as salary_stats()
    med = median_salary(in_sector, sym, ed_cur) if disclosed >= 3 else "n/a"
    if med != "n/a":
        return f"median disclosed {med}"
    if disclosed == 0:
        return "no disclosed salaries yet"
    return f"{disclosed} disclosed {'salary' if disclosed == 1 else 'salaries'}"


def sector_tiles(data: dict[str, Any], jobs_href: str, today: date, sym: str = "€") -> str:
    out = []
    live = [s for s in data["sectors"] if s["n"] > 0][:9]
    for i, s in enumerate(live):
        in_sector = [j for j in data["jobs"] if s["name"] in j["sectors"]]
        spark = sparkline_svg(sparkline_weeks(in_sector, today))
        out.append(
            f'<a class="sect reveal{" sect--lead" if i == 0 else ""}" data-live-sector="{esc(s["name"])}" href="{jobs_href}?sector={qs(s["name"])}" style="--sc:{s["color"]}">'
            f'<span class="arw" aria-hidden="true">&#8599;</span><h3>{esc(s["name"])}</h3>'
            f'<p class="n num">{s["n"]}<small>{"role" if s["n"] == 1 else "roles"} · {esc(sector_stat(in_sector, sym))}</small></p>'
            f'{spark}<span class="vh">Postings over the last eight weeks</span></a>')
    return "".join(out)


def plural(unit: str) -> str:
    """'county' -> 'counties', 'region' -> 'regions'."""
    return unit[:-1] + "ies" if unit.endswith("y") and unit[-2:-1] not in "aeiou" else unit + "s"


def employers_strip(data: dict[str, Any], root: str, cap: int | None = 12) -> dict[str, str]:
    """The home-page logo strip. Only employers with at least one live role in
    this edition may appear under "Employers hiring now"; when fewer than six
    have live roles the strip is retitled to the network and may include the
    featured recruiters honestly. `cap` limits the home strip; the employers
    page passes None so every live employer is listed. Returns html/title/sub;
    html is '' when empty."""
    live_names = {j["employer"] for j in data["jobs"]}
    live = sorted((e for e in data["employers"] if e["name"] in live_names and not is_test_employer(e["name"])), key=lambda e: (not e["logo"], e["name"]))
    if len(live) >= 6:
        mode, items = "hiring", live[:cap] if cap else live
        title, sub = "Employers hiring now", f"Organisations with live roles on {esc(data['site'])} this week."
    else:
        mode = "network"
        items = live  # never padded with names that have no live role (R041 / visual 7)
        n = len(live)
        title = "Employers on the GreenJobs network"
        # No employer count on IE (Keith A2 / visual N5); the UK edition may say it when n >= 10.
        sub = (f"{n} organisations with live roles on {esc(data['site'])} this week." if data.get("ed") == "uk" and n >= 10
               else f"Organisations with live roles on {esc(data['site'])} this week.")
    if not items:
        return {"html": "", "title": title, "sub": sub, "mode": mode}
    cells = []
    for i, e in enumerate(items):
        # The first eight tiles load eagerly so the strip never opens on blank boxes (visual N3);
        # an employer without a logo gets a monogram disc so text and logo tiles align (visual 7).
        inner = (f'<img src="{root}assets/logos/{esc(e["logo"])}" alt="{esc(e["name"])}" width="{e["lw"] or 200}" height="{e["lh"] or 80}" loading="{"eager" if i < 8 else "lazy"}" decoding="async">'
                 if e["logo"] else f'<span class="mono" aria-hidden="true">{esc(e["name"][:1].upper())}</span><span>{esc(e["name"])}</span>')
        url = e["url"] if str(e["url"]).startswith("http") and not is_old_platform_url(e["url"]) else ""  # eye M3: no old .asp / browse-jobs pages
        cells.append(f'<a class="emp" href="{esc(url)}" rel="noopener">{inner}</a>' if url else f'<div class="emp">{inner}</div>')
    track = "".join(cells)
    if len(items) < 6:
        # A short strip (the IE board has three live employers) is a static row: no duplicated
        # logos, no scrolling, no Pause button.
        return {"html": f'<div class="marq marq--static" data-strip="{mode}"><div class="marq__track">{track}</div></div>', "title": title, "sub": sub, "mode": mode}
    html_out = (f'<div class="marq" data-marq data-strip="{mode}"><div class="marq__track">{track}<span class="marq__dup" aria-hidden="true" inert style="display:contents">{track}</span></div></div>'
                f'<p style="text-align:right;margin-top:8px"><button class="btn btn--sm btn--ghost" type="button" data-marq-pause aria-pressed="false">Pause</button></p>')
    return {"html": html_out, "title": title, "sub": sub, "mode": mode}


CLIENT_WALL_TITLE = "Organisations GreenJobs has helped with talent attraction"
CLIENT_WALL_EAGER = 10_000  # a carousel must be fully pre-loaded (752 KB total): every tile eager, never lazy


def client_wall(data: dict[str, Any], root: str) -> dict[str, str]:
    """The full client-logo wall (Keith E3 / A4): every organisation the board
    itself publishes on /for-employers.asp, as a grid of uniform white tiles.
    Each tile links to the new board's employer page (never the old .asp page);
    the employer name is the alt text; a "Hiring this week" badge marks any
    organisation with a live role in this edition's dataset. Same return shape
    as employers_strip(); html is '' when data["clients"] is empty."""
    clients = data.get("clients") or []
    sub = f"Logos as shown on {esc(data['site'])}, {esc(date_long(data.get('today') or data['fetched']))}."
    if not clients:
        return {"html": "", "title": CLIENT_WALL_TITLE, "sub": sub, "mode": "clients"}
    href = f"{root}{data['ed'] + '/' if data.get('ed') else ''}employers/index.html"  # eye M3: the new employer page, never the old /for-employers.asp
    cells = []
    for i, c in enumerate(clients):
        badge = '<span class="emp__badge">Hiring this week</span>' if c["live"] else ""
        cells.append(f'<a class="emp emp--c{" emp--live" if c["live"] else ""}" href="{esc(href)}" rel="noopener">'
                     f'<img src="{root}assets/logos/clients/{esc(c["file"])}" alt="{esc(c["name"])}" width="{c["lw"] or 200}" height="{c["lh"] or 80}" '
                     f'loading="{"eager" if i < CLIENT_WALL_EAGER else "lazy"}" decoding="async">{badge}</a>')
    n_live = sum(1 for c in clients if c["live"])
    # Two counter-scrolling marquee rows (the carousel pattern of the first
    # cut), each duplicated once for a seamless loop; spans keep the outer
    # <div class="cwall"> the only div so validator/test regexes still match.
    half = (len(cells) + 1) // 2
    rows = []
    for idx, chunk in enumerate((cells[:half], cells[half:])):
        track = "".join(chunk)
        rows.append(f'<span class="marq{" marq--rev" if idx else ""}" data-marq><span class="marq__track">{track}'
                    f'<span class="marq__dup" aria-hidden="true" inert style="display:contents">{track}</span></span></span>')
    html_out = (f'<div class="cwall" data-strip="clients" data-tiles="{len(clients)}" data-live="{n_live}">{"".join(rows)}</div>'
                f'<p class="cwall__ctl"><button class="btn btn--sm btn--ghost" type="button" data-marq-pause aria-pressed="false">Pause</button></p>')
    return {"html": html_out, "title": CLIENT_WALL_TITLE, "sub": sub, "mode": "clients"}


# Three facts for the home page, each traceable to a row in src/data/brief.md
# (sections 1, 2/4 and 5). Used only when brief.md is present; otherwise the
# facts are derived from the dataset itself.
BRIEF_FACTS = [
    ("Specialist green job network since 2008", "A job board wholly dedicated to the environmental and renewable energy market, not a general board with a green filter."),
    ("One posting, the whole network", "Each job is shown across the relevant sites in the GreenJobs Network of Websites at no additional cost, so it reaches the readers who want it."),
    ("Alerts that do the searching", "Up to ten job alerts by email, a weekly jobs newsletter, saved roles and one-tap applications on any device."),
]


# B Corp: brief.md section 3 supports only the mark with its alt text. The
# explainer (Keith A3) describes what certification means; no date or score.
BCORP_ALT = "Certified B Corporation"
BCORP_URL = "https://www.bcorporation.net/en-us/"  # the address Rashieda gave, 11 Dec 2026
BCORP_NOTE = "B Corp Certification is a globally recognised benchmark for businesses that meet independently verified standards of social and environmental performance, accountability and transparency."


def bcorp_line(brief: dict[str, Any] | None, root: str, where: str = "footer") -> str:
    """The B Corp mark plus its one-line explainer, or '' when brief.md does
    not carry the mark. `where` picks the wrapper class."""
    if not (brief and brief.get("b_corp") and brief.get("bcorp_size")):
        return ""
    w, h = brief["bcorp_size"]
    img = (f'<img class="bcorp" src="{root}assets/logos/b-corp-logo.svg" alt="{BCORP_ALT}" title="{BCORP_NOTE}" '
           f'width="{w}" height="{h}" loading="lazy">')
    return f'<p class="bcorp-line bcorp-line--{where}">{img}<span>B Corp Certification: {BCORP_NOTE}</span></p>'


def hero_facts(data: dict[str, Any], n_emp: int) -> str:
    """Credibility markers for the hero facts row (Keith A2). The IE edition
    never shows an employer count; the UK edition keeps it. Every number is
    read from the dataset or brief-derived data."""
    parts: list[str] = []
    if data["ed"] == "uk" and n_emp:
        parts.append(f'<span><b class="num">{n_emp}</b> employers hiring now</span>')
    m = re.search(r"\b(19|20)\d{2}\b", data.get("about") or "")
    if m:
        parts.append(f"<span>Specialist green job network since {m.group(0)}</span>")
    n_sites = len(data.get("network_sites") or [])
    if n_sites:
        parts.append(f'<span><b class="num">{n_sites}</b> specialist job sites</span>')
    n_sectors = sum(1 for s in data["sectors"] if s["n"])
    parts.append(f'<span data-live-sectors>Roles across <b class="num">{n_sectors}</b> sectors</span>')
    return "".join(parts)


def network_inline(data: dict[str, Any]) -> str:
    return ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["name"])}</a>' for s in data["network_sites"] if str(s.get("url", "")).startswith("http"))


def keith_changes(src: Path) -> str:
    """Render the working checklist (KEITH_CHANGES_CHECKLIST.md beside src/) as
    a status list for the evidence page. Parses '- [ ] / [x] / [~] / [-]'
    lines under '## ' headings; missing file -> ''."""
    path = src.parent / "KEITH_CHANGES_CHECKLIST.md"
    if not path.exists():
        return ""
    status = {" ": ("open", "Open"), "x": ("done", "Done"), "~": ("partial", "Partial"), "-": ("notdone", "Not done")}
    out: list[str] = []
    open_ul = False
    for line in path.read_text(encoding="utf-8").splitlines():
        h = re.match(r"^##\s+(.+)", line)
        if h:
            if open_ul:
                out.append("</ul>")
            out.append(f'<h3>{esc(h.group(1))}</h3><ul class="changes">')
            open_ul = True
            continue
        m = re.match(r"^\s*-\s+\[([ x~-])\]\s+(.+)", line)
        if m and open_ul:
            cls, label = status[m.group(1)]
            out.append(f'<li class="chg chg--{cls}"><b>{label}</b> {esc(m.group(2))}</li>')
    if open_ul:
        out.append("</ul>")
    return "".join(out)


def facts_block(brief: dict[str, Any], data: dict[str, Any]) -> str:
    items: list[tuple[str, str]] = list(BRIEF_FACTS) if brief.get("text") else []
    if len(items) < 3:
        for fact in derived_facts(data):
            if len(items) >= 3:
                break
            if fact[0] not in [i[0] for i in items]:
                items.append(fact)
    return "".join(f'<div class="fact reveal"><h3>{esc(h)}</h3><p>{esc(p)}</p></div>' for h, p in items[:3])


MAP_HIT_R = 42  # eye r4: invisible tap disc, 84 user units = 44+ px at the narrowest phone map (viewBox 600 wide)


def vt_name(job_id: Any) -> str:
    """Unique view-transition-name for one job's title (eye r4 R4-3); mirrors motion.js vtName."""
    return "jt-" + re.sub(r"[^A-Za-z0-9_-]", "-", str(job_id))


def map_svg(src: Path, ed: str, counts: dict[str, int] | None = None) -> str:
    """The edition map. When counts are given, every region carries data-n,
    data-lvl (0-3 colour ramp), a stagger index and its count numeral at build
    time, so the choropleth is coloured on first paint without JavaScript."""
    svg = (src / "assets" / "maps" / f"{ed}.svg").read_text(encoding="utf-8").strip()
    if counts is None:
        return svg
    mx = max(counts.values(), default=0)
    idx = {"i": 0}

    def region(m: re.Match[str]) -> str:
        attrs, body = m.group(1), m.group(2)
        name_m = re.search(r'data-region="([^"]*)"', attrs)
        n = counts.get(html.unescape(name_m.group(1)), 0) if name_m else 0
        lvl = "0" if n == 0 else "3" if n >= mx * 0.6 else "2" if n >= mx * 0.25 else "1"
        cx = re.search(r'data-cx="([^"]*)"', attrs)
        cy = re.search(r'data-cy="([^"]*)"', attrs)
        zero_cls = "" if n else ' class="is-zero"'
        label = f'<text x="{cx.group(1)}" y="{cy.group(1)}" dy="4"{zero_cls}>{n}</text>' if cx and cy else ""
        i = idx["i"]
        idx["i"] += 1
        if not n:  # zero-count regions take the muted is-zero fill instead of reading as holes (visual 12)
            attrs = attrs.replace('class="gmap__r"', 'class="gmap__r is-zero"', 1)
        hit = f'<circle class="gmap__hit" cx="{cx.group(1)}" cy="{cy.group(1)}" r="{MAP_HIT_R}"/>' if cx and cy else ""
        return f'<g{attrs} data-n="{n}" data-lvl="{lvl}" style="--i:{i}">{hit}{body}{label}</g>'
    return re.sub(r'<g(\s+class="gmap__r"[^>]*)>(.*?)</g>', region, svg, flags=re.S)


ZERO_CLS = ' class="is-zero"'


def map_list(data: dict[str, Any], jobs_href: str) -> str:
    """Every mapped region, busiest first; regions with no live role are kept
    at 0 (class is-zero) so Northern Ireland and East Midlands stay offered."""
    rows = [r for r in data["regions"] if r["on_map"]]
    return "".join(f'<a href="{jobs_href}?loc={qs(r["name"])}"{"" if r["n"] else ZERO_CLS}><span>{esc(r["name"])}</span><b class="num">{r["n"]}</b></a>' for r in rows)


def off_map_note(data: dict[str, Any], jobs_href: str) -> str:
    """States the roles the map cannot place (e.g. 'Elsewhere (UK & abroad)'),
    each linked to the jobs list filtered to that bucket. Empty when none."""
    rows = [r for r in data["regions"] if not r["on_map"] and r["n"] > 0]
    if not rows:
        return ""
    total = sum(r["n"] for r in rows)
    links = ", ".join(f'<a href="{jobs_href}?loc={qs(r["name"])}">{esc(r["name"])} ({r["n"]})</a>' for r in rows)
    return f' {total} {"role is" if total == 1 else "roles are"} not on the map: {links}.'


def select(field_id: str, label: str, values: list[str], any_label: str) -> str:
    return select_pairs(field_id, label, [(v, v) for v in values], any_label)


def select_pairs(field_id: str, label: str, pairs: list[tuple[str, str]], any_label: str) -> str:
    opts = "".join(f'<option value="{esc(v)}">{esc(t)}</option>' for v, t in pairs)
    return f'<div class="field"><label for="{field_id}">{label}</label><select class="in" id="{field_id}" name="{field_id[2:]}"><option value="">{any_label}</option>{opts}</select></div>'


def jobs_jsonld(data: dict[str, Any], site_base: str) -> str:
    items = [{"@type": "ListItem", "position": i + 1, "url": f"{site_base}{data['ed']}/jobs/{j['href']}", "name": j["title"]}
             for i, j in enumerate(data["jobs"][:50])]
    return f'<script type="application/ld+json">{json_ld({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items})}</script>'


def _job_locations(loc: str, country: str) -> Any:
    """B5.1, same as the Worker's render/lib.js jobLocations: Google's JobPosting guidance takes a job in several
    places as an array of jobLocation Places (one PostalAddress each), not a comma list in one addressLocality.
    "anywhere in <nation>" ticks are reach, not a place; one place keeps the single-object shape."""
    def place(l: str) -> dict[str, Any]:
        return {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": l, **({"addressCountry": country} if country else {})}}
    norm = ", ".join(dict.fromkeys(p.strip() for p in re.split(r"\s*\|\|\s*", str(loc or "")) if p.strip()))
    parts = [p for p in re.split(r"\s*,\s*", norm) if p]
    named = [p for p in parts if not re.match(r"anywhere in ", p, re.I)]
    use = named or parts
    return [place(p) for p in use] if len(use) > 1 else place(use[0] if use else norm)


def job_jsonld_payload(j: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """schema.org JobPosting (G1). baseSalary only with numeric values AND the
    job's own currency code; validThrough from the closing date; TELECOMMUTE
    for remote roles; applicantLocationRequirements for cross-border roles."""
    lc = j.get("loc_class") or ""
    # intl: the country is not known, so none is claimed (same as the Worker's jobJsonLdPayload)
    country = {"ie": "IE", "uk": "GB", "ni": "GB", "intl": ""}.get(lc, "IE" if data["ed"] == "ie" else "GB")
    payload: dict[str, Any] = {
        "@context": "https://schema.org", "@type": "JobPosting", "title": j["title"], "description": j["text"][:1000] or j["summary"],
        "hiringOrganization": {"@type": "Organization", "name": j["employer"]},
        "jobLocation": _job_locations(j["location"], country),
        "url": j["url"], "directApply": j.get("apply_mode") == "email",
    }
    if is_old_platform_url(j["url"]):
        payload.pop("url")  # eye M3: never point a crawler at the retired .asp page (the page's canonical names it)
    if j["posted"]:
        payload["datePosted"] = j["posted"]
    if j["closing"]:
        payload["validThrough"] = j["closing"] + "T23:59:59"
    if j["type"]:
        payload["employmentType"] = j["type"].upper().replace(" ", "_")
    if lc == "remote" or j.get("workplace") == "remote":
        payload["jobLocationType"] = "TELECOMMUTE"
    if lc == "cross":
        payload["applicantLocationRequirements"] = [{"@type": "Country", "name": "Ireland"}, {"@type": "Country", "name": "United Kingdom"}]
    elif lc == "remote" or (j.get("workplace") == "remote" and lc in ("ie", "uk", "ni")):
        payload["applicantLocationRequirements"] = {"@type": "Country", "name": {"IE": "Ireland", "GB": "United Kingdom"}[country]}
    if j.get("cur") in ("EUR", "GBP", "USD") and (isinstance(j["sal_min"], (int, float)) or isinstance(j["sal_max"], (int, float))):
        value: dict[str, Any] = {"@type": "QuantitativeValue", "unitText": (j["period"] or "year").upper()}
        if j["sal_min"] is not None:
            value["minValue"] = j["sal_min"]
        if j["sal_max"] is not None:
            value["maxValue"] = j["sal_max"]
        payload["baseSalary"] = {"@type": "MonetaryAmount", "currency": j["cur"], "value": value}
    return payload


def job_jsonld(j: dict[str, Any], data: dict[str, Any]) -> str:
    return f'<script type="application/ld+json">{json_ld(job_jsonld_payload(j, data))}</script>'


def similar_jobs(j: dict[str, Any], jobs: list[dict[str, Any]], ed_cur: str = "", limit: int = 4) -> list[dict[str, Any]]:
    """Up to `limit` other live roles sharing a sector or a region: same primary
    sector first, then a shared region, then closeness of annualised salary
    (D2). Deterministic. The job page hides the block when this is empty."""
    mine = annual_mid(j, ed_cur)
    my_regions = set(j.get("regions") or [])
    my_sectors = set(j.get("sectors") or [])
    my_key = (str(j.get("title") or "").strip().lower(), str(j.get("employer") or "").strip().lower())
    seen_keys: set[tuple[str, str]] = {my_key}
    scored: list[tuple[float, int, str, str, dict[str, Any]]] = []
    for o in sorted(jobs, key=lambda o: (not o.get("posted"), "".join(chr(255 - ord(c)) for c in (o.get("posted") or "")), o.get("title") or "")):
        if o["id"] == j["id"]:
            continue
        key = (str(o.get("title") or "").strip().lower(), str(o.get("employer") or "").strip().lower())
        shares_sector = bool(my_sectors & set(o.get("sectors") or []))
        if key in seen_keys or not (shares_sector or my_regions & set(o.get("regions") or [])):
            continue  # one card per (title, employer); a similar role shares a sector or a region (eye M5)
        seen_keys.add(key)
        score = 0.0
        if o["sectors"] and j["sectors"] and o["sectors"][0] == j["sectors"][0]:
            score += 4
        elif shares_sector:
            score += 1.5
        if my_regions & set(o.get("regions") or []):
            score += 2
        if o.get("loc_class") == j.get("loc_class"):
            score += 0.5
        theirs = annual_mid(o, ed_cur)
        if mine and theirs:
            score += max(0.0, 1 - abs(mine[2] - theirs[2]) / max(mine[2], theirs[2], 1))
        posted = o.get("posted") or ""
        scored.append((-score, 0 if posted else 1, "".join(chr(255 - ord(c)) for c in posted), o["title"], o))
    scored.sort(key=lambda t: t[:4])  # best score, then newest first, roles without a posted date last
    return [o for *_, o in scored[:limit]]


def slim(j: dict[str, Any], with_text: bool) -> dict[str, Any]:
    keys = ["id", "title", "employer", "location", "regions", "type", "sal_min", "sal_max", "cur", "period", "sal_text", "sectors", "color", "posted", "closing", "summary", "logo", "lw", "lh", "href",
            "loc_class", "workplace", "level", "contract", "agency"]
    out = {k: j[k] for k in keys}
    if j.get("currency_source") == UNVERIFIED_SOURCE:
        out["unverified_cur"] = (
            True  # jobs.js prints the "as listed on greenjobs.ie" note (R011)
        )
    if j.get("featured"):
        out["featured"] = True  # GAP 7: jobs.js tags the card and sorts it first
    if with_text:
        out["text"] = j["text"]
    return out


def contract_facet(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The one Contract facet (visual 31): [{k, name, n}] in CONTRACT_LABEL
    order, only the values at least one live role carries."""
    counts = Counter(c for j in jobs for c in j.get("contract") or [])
    return [{"k": k, "name": lb, "n": counts[k]} for k, lb in CONTRACT_LABEL.items() if counts.get(k)]


def dataset_script(data: dict[str, Any], jobs_href: str, with_text: bool) -> str:
    payload = {
        "today": data["today"],  # the build date: lib.js uses it for "ago" and closing-date windows, never the browser clock
        "jobs": [slim(j, with_text) for j in data["jobs"]],
        "sectors": [s for s in data["sectors"] if s["n"] > 0],
        "regions": [r for r in data["regions"] if r["on_map"]],
        "types": data["types"], "contracts": contract_facet(data["jobs"]), "currency": EDITIONS[data["ed"]]["currency"], "regionUnit": EDITIONS[data["ed"]]["unit"].title(), "jobsHref": jobs_href,
        "home": EDITION_HOME[data["ed"]], "edition": data["ed"],
    }
    return f'<script type="application/json" id="gj-data">{json_embed(payload)}</script>'


# ------------------------------------------------------------------ film hero data (build-time geometry)

_PATH_CMD = re.compile(r"([MLZ])\s*([^MLZ]*)", re.I)
_NUM = re.compile(r"[-+]?\d*\.?\d+(?:e[-+]?\d+)?")


def svg_polygons(d: str) -> list[list[tuple[float, float]]]:
    """Absolute M/L/Z path data (what make_maps.py writes) -> list of rings."""
    rings: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    for cmd, args in _PATH_CMD.findall(d):
        nums = [float(x) for x in _NUM.findall(args)]
        if cmd.upper() == "M":
            if len(cur) > 2:
                rings.append(cur)
            cur = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        elif cmd.upper() == "L":
            cur += [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
        else:
            if len(cur) > 2:
                rings.append(cur)
            cur = []
    if len(cur) > 2:
        rings.append(cur)
    return rings


def ring_area(ring: list[tuple[float, float]]) -> float:
    a = 0.0
    for i, (x1, y1) in enumerate(ring):
        x2, y2 = ring[(i + 1) % len(ring)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2


def point_in_rings(x: float, y: float, rings: list[list[tuple[float, float]]]) -> bool:
    """Even-odd rule across every ring (holes and islands both handled)."""
    inside = False
    for ring in rings:
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i]
            x2, y2 = ring[(i + 1) % n]
            if (y1 > y) != (y2 > y):
                xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < xi:
                    inside = not inside
    return inside


def sample_map_points(svg_text: str, n: int = 2500, seed: int = 7) -> dict[str, Any]:
    """Deterministic rejection sampling inside every region path, points
    allotted by area (at least 6 per region so small counties still show).
    Returns viewBox size, an ordered region list and a flat [x, y, region
    index, ...] array of integer coordinates the film canvas can use as-is."""
    import random
    vb = re.search(r'viewBox="[\d.\-]+\s+[\d.\-]+\s+([\d.]+)\s+([\d.]+)"', svg_text)
    w, h = (float(vb.group(1)), float(vb.group(2))) if vb else (600.0, 800.0)
    regions: list[dict[str, Any]] = []
    for m in re.finditer(r'<g\s+class="gmap__r"([^>]*)>(.*?)</g>', svg_text, re.S):
        attrs, body = m.group(1), m.group(2)
        name = re.search(r'data-region="([^"]*)"', attrs)
        cx = re.search(r'data-cx="([^"]*)"', attrs)
        cy = re.search(r'data-cy="([^"]*)"', attrs)
        rings: list[list[tuple[float, float]]] = []
        for pm in re.finditer(r'<path[^>]*\sd="([^"]*)"', body):
            rings += svg_polygons(pm.group(1))
        if not rings or not name:
            continue
        xs = [x for r in rings for x, _ in r]
        ys = [y for r in rings for _, y in r]
        regions.append({"name": html.unescape(name.group(1)), "cx": float(cx.group(1)) if cx else 0.0, "cy": float(cy.group(1)) if cy else 0.0,
                        "rings": rings, "area": sum(ring_area(r) for r in rings), "bbox": (min(xs), min(ys), max(xs), max(ys))})
    total_area = sum(r["area"] for r in regions) or 1.0
    rng = random.Random(seed)
    pts: list[int] = []
    for ri, r in enumerate(regions):
        want = max(6, round(n * r["area"] / total_area))
        x0, y0, x1, y1 = r["bbox"]
        got = tries = 0
        while got < want and tries < want * 60:
            tries += 1
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if point_in_rings(x, y, r["rings"]):
                pts += [round(x), round(y), ri]
                got += 1
    return {"vb": [round(w), round(h)], "regions": [{"n": r["name"], "x": round(r["cx"]), "y": round(r["cy"])} for r in regions], "pts": pts}


def annual_mid(j: dict[str, Any], ed_cur: str = "") -> tuple[float, float, float] | None:
    """(lo, hi, mid) per year, or None; mirrors lib.js annual(). With ed_cur,
    the figures are converted into the edition currency at the fixed rate so
    that filters and medians compare like with like (the label never is)."""
    m = ANNUAL_MULT.get(j.get("period") or "year")
    if not m or (j.get("sal_min") is None and j.get("sal_max") is None):
        return None
    if is_unverified(j):
        return None  # round 4 (Dario): a UK-located role whose euro figure is unconfirmed never enters a median, band or guide
    if j.get("cur") not in COMPARABLE_CURRENCIES:
        return None  # USD or an unknown currency has no fixed rate: it never enters a median, band or salary filter
    lo = (j["sal_min"] if j["sal_min"] is not None else j["sal_max"]) * m
    hi = j["sal_max"] * m if j["sal_max"] is not None else lo
    if ed_cur and j.get("cur") and j["cur"] != ed_cur:
        lo, hi = fx_convert(lo, j["cur"], ed_cur), fx_convert(hi, j["cur"], ed_cur)
    if lo < 8000 or hi > 400000:
        return None
    return (lo, hi, (lo + hi) / 2)


def is_unverified(j: dict[str, Any]) -> bool:
    """True for the UK-located IE roles whose scraped euro figure has no
    sterling twin (normalised jobs carry currency_source, jobs.json the
    unverified_cur flag)."""
    return bool(j.get("unverified_cur")) or j.get("currency_source") == UNVERIFIED_SOURCE


def money_k(n: float, sym: str) -> str:
    """Mirror of lib.js money(): '€62.5k', '£30k', '€900'. Half-up rounding."""
    if n >= 1000:
        return f"{sym}{int(n // 1000)}k" if n % 1000 == 0 else f"{sym}{rnd(n / 100) / 10:g}k"
    return f"{sym}{n:g}"


SALARY_EDGES = [20000, 30000, 40000, 50000, 60000, 75000, 100000]


def salary_bands(jobs: list[dict[str, Any]], sym: str, ed_cur: str = "") -> list[dict[str, Any]]:
    """Histogram of annualised midpoints (edition currency) on the insights page's edges."""
    bands = [{"l": (money_k(e, "") + "–" + money_k(SALARY_EDGES[i + 1], "")) if i + 1 < len(SALARY_EDGES) else money_k(e, "") + "+", "lo": e, "n": 0} for i, e in enumerate(SALARY_EDGES)]
    for j in jobs:
        a = annual_mid(j, ed_cur)
        if not a:
            continue
        for b in reversed(bands):
            if a[2] >= b["lo"]:
                b["n"] += 1
                break
    return [{"l": b["l"], "n": b["n"]} for b in bands]


def salary_stats(jobs: list[dict[str, Any]], ed: dict[str, Any]) -> dict[str, Any]:
    """The one salary computation every page shares (human-eye r1 #3). A role
    is "disclosed" only when annual_mid() accepts its figure, so unverified
    currency, a non-comparable currency and junk amounts are excluded from the
    count, the share, the median and the bands alike: home band, insights,
    salary guide, guides index, dashboard and the for-keith table all read
    this. lib.js annual() applies the same rule client-side."""
    cur, sym = ed["currency"], ed["sym"]
    disclosed = [j for j in jobs if annual_mid(j, cur)]
    return {"n_jobs": len(jobs), "n_disc": len(disclosed), "disc_pct": round(100 * len(disclosed) / max(1, len(jobs))),
            "median": median_salary(jobs, sym, cur), "bands": salary_bands(jobs, sym, cur), "disclosed": disclosed}


def film_payload(data: dict[str, Any], src: Path) -> dict[str, Any]:
    ed = EDITIONS[data["ed"]]
    geo = sample_map_points((src / "assets" / "maps" / f"{data['ed']}.svg").read_text(encoding="utf-8"))
    counts = {r["name"]: r["n"] for r in data["regions"]}
    for r in geo["regions"]:
        r["c"] = counts.get(r["n"], 0)
    jobs = data["jobs"]
    st = salary_stats(jobs, ed)  # one rule with the home band, insights and the guide (human-eye r1 #3)
    return {
        "vb": geo["vb"], "regions": geo["regions"], "pts": geo["pts"],
        "bands": st["bands"], "n_sal": st["n_disc"], "n_jobs": len(jobs), "sym": ed["sym"],
        "sectors": [{"n": s["name"], "c": s["n"], "col": s["color"]} for s in data["sectors"] if s["n"] > 0][:8],
    }


# ------------------------------------------------------------------ "Where this role sits" (job page salary strip)

def salary_strip(j: dict[str, Any], jobs: list[dict[str, Any]], sym: str, unit: str, on_map: set[str] | None = None, ed_cur: str = "") -> str:
    """This role's range against the board's disclosed distribution, overall
    and within its first sector: an SVG with keyboard-focusable marks and a
    table alternative. Without a disclosed salary: one plain line. Positions
    are annualised in the edition currency; labels stay in the advertised one."""
    sector = j["sectors"][0]
    overall = [(o, annual_mid(o, ed_cur)) for o in jobs if annual_mid(o, ed_cur)]
    in_sector = [(o, a) for o, a in overall if sector in o["sectors"]]
    mine = annual_mid(j, ed_cur)
    same_county = [o for o in jobs if o["id"] != j["id"] and set(o["regions"]) & set(j["regions"]) and set(o["sectors"]) & set(j["sectors"])]
    county = j["regions"][0] if j["regions"] else ""
    where = f"within {esc(county)}" if (on_map is None or county in on_map) else ("outside Ireland" if unit == "county" else "outside the UK")  # visitor wording for the off-map bucket
    # No headline zero: "0 similar roles" in display type reads as a bug (eye review r2 N9).
    sim = (f'<p class="sits__sim"><b class="num">{len(same_county)}</b> similar {"role" if len(same_county) == 1 else "roles"} {where}'
           f' — <a href="../index.html?loc={qs(county)}&amp;sector={qs(sector)}">see them</a></p>' if same_county
           else f'<p class="sits__sim sits__sim--none">No other live roles like this {where} right now.</p>')
    if not mine:
        # F30 (Gaia, 9 Dec): a salary given only as text (or figures the chart cannot place) IS published: never say
        # it is not, and never offer a sector range as a stand-in. Only a job with no salary at all gets the line.
        has_salary = (
            bool(str(j.get("sal_text") or "").strip())
            or j.get("sal_min") is not None
            or j.get("sal_max") is not None
        )
        line = ""
        if has_salary:
            pass  # the similar-roles line below stays; the Salary fact above shows the text as typed
        elif in_sector:
            lo = min(a[0] for _, a in in_sector)
            hi = max(a[1] for _, a in in_sector)
            line = f"This employer hasn't published a salary. {esc(sector)} roles that do: {money_k(lo, sym)}–{money_k(hi, sym)} ({len(in_sector)})."
        else:
            line = f"This employer hasn't published a salary, and no other live {esc(sector)} role does either."
        line_html = f'<p class="sits__line">{line}</p>' if line else ""
        return f'<section class="sits sits--none" aria-labelledby="h-sits"><div class="wrap"><h2 id="h-sits">Where this role sits</h2>{line_html}{sim}</div></section>'
    vals = [a[2] for _, a in overall] + [mine[0], mine[1]]
    lo_ax, hi_ax = min(vals), max(vals)
    lo_ax = (lo_ax // 10000) * 10000
    hi_ax = ((hi_ax // 10000) + 1) * 10000
    W, LH = 720, 44
    PL, PR = 8, 8

    def X(v: float) -> float:
        return PL + (W - PL - PR) * (v - lo_ax) / max(1, hi_ax - lo_ax)
    lanes = [("Overall", overall), (sector, in_sector)]
    rows_svg = []
    table_rows = []
    y = 26
    for label, group in lanes:
        med = sorted(a[2] for _, a in group)
        median = med[len(med) // 2] if len(med) % 2 else (med[len(med) // 2 - 1] + med[len(med) // 2]) / 2 if med else None
        marks = "".join(
            f'<g class="sits__mark" tabindex="0" role="listitem" aria-label="{esc(o["title"])}, {esc(o["employer"])}: {esc(salary_label(o, ed_cur))}"><circle cx="{X(a[2]):.1f}" cy="{y + 14}" r="5"/></g>'
            for o, a in sorted(group, key=lambda t: t[1][2]))
        medl = f'<line class="sits__med" x1="{X(median):.1f}" x2="{X(median):.1f}" y1="{y + 2}" y2="{y + 26}"/>' if median is not None else ""
        rows_svg.append(f'<text class="sits__lbl" x="{PL}" y="{y - 6}">{esc(label)} · {len(group)} disclosed' + (f" · median {money_k(median, sym)}" if median is not None else "") + f'</text><g role="list">{marks}</g>{medl}')
        table_rows.append(f'<tr><th scope="row">{esc(label)}</th><td class="num">{len(group)}</td><td class="num">{money_k(median, sym) if median is not None else "—"}</td></tr>')
        y += LH + 16
    mine_y = y
    bar = (f'<rect class="sits__me" x="{X(mine[0]):.1f}" y="{mine_y + 6}" width="{max(6, X(mine[1]) - X(mine[0])):.1f}" height="16" rx="8"/>'
           f'<text class="sits__lbl sits__lbl--me" x="{PL}" y="{mine_y - 6}">This role · {esc(salary_label(j, ed_cur))}</text>')
    ticks = "".join(f'<text class="sits__tick" x="{X(v):.1f}" y="{mine_y + 44}" text-anchor="{"start" if v == lo_ax else "end" if v == hi_ax else "middle"}">{money_k(v, sym)}</text>'
                    for v in sorted({lo_ax, hi_ax, (lo_ax + hi_ax) / 2}))
    H = mine_y + 52
    svg = (f'<svg class="sits__svg" viewBox="0 0 {W} {H}" role="img" aria-label="Salary of this role against {len(overall)} disclosed salaries on the board">'
           f'{"".join(rows_svg)}{bar}<line class="sits__axis" x1="{PL}" x2="{W - PR}" y1="{mine_y + 30}" y2="{mine_y + 30}"/>{ticks}</svg>')
    table = (f'<details class="sits__table"><summary>As a table</summary><table><thead><tr><th>Group</th><th class="num">Disclosed</th><th class="num">Median</th></tr></thead><tbody>{"".join(table_rows)}'
             f'<tr><th scope="row">This role</th><td class="num">1</td><td class="num">{money_k(mine[2], sym)} (midpoint)</td></tr></tbody></table></details>')
    return (f'<section class="sits" aria-labelledby="h-sits"><div class="wrap"><div class="sec-head"><div><h2 id="h-sits">Where this role sits</h2>'
            f'<p>Its published range against every disclosed salary on the board, overall and in {esc(sector)}. Midpoints per role, annualised; tab through the dots.</p></div></div>'
            f'<p class="sits__hint">Swipe sideways to see the whole range.</p><div class="sits__scroll">{svg}</div>{table}{sim}</div></section>')


def reach_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Per-sector live count and median disclosed salary for the ad builder."""
    ed = EDITIONS[data["ed"]]
    out: dict[str, Any] = {}
    for s in data["sectors"]:
        if not s["n"]:
            continue
        mids = sorted(a[2] for j in data["jobs"] if s["name"] in j["sectors"] for a in [annual_mid(j, ed["currency"])] if a)
        med = (mids[len(mids) // 2] if len(mids) % 2 else (mids[len(mids) // 2 - 1] + mids[len(mids) // 2]) / 2) if mids else None
        out[s["name"]] = {"n": s["n"], "disc": len(mids), "med": money_k(med, ed["sym"]) if med is not None else "", "col": s["color"]}
    return out


# ------------------------------------------------------------------ pages
def job_is_agency(j: dict[str, Any]) -> bool:
    """j["agency"] as normalise() stored it (one rule for the whole site);
    derived from the employer name when the record has no such field."""
    return bool(j["agency"]) if "agency" in j else is_agency(j.get("employer") or "")


def job_is_remote_or_hybrid(j: dict[str, Any]) -> bool:
    """j["workplace"] in (remote, hybrid) as normalise() stored it; derived
    from the record's text otherwise."""
    wp = j.get("workplace") or workplace_of({**j, "description_html": j.get("description_html") or j.get("text") or "", "summary": j.get("summary") or j.get("location") or ""})
    return wp in ("remote", "hybrid")


def _median_int(vals: list[float]) -> float | None:
    if not vals:
        return None
    vals = sorted(vals)
    h = len(vals) // 2
    return vals[h] if len(vals) % 2 else (vals[h - 1] + vals[h]) / 2


def dashboard_kpis(data: dict[str, Any]) -> dict[str, Any]:
    """Live-now KPIs for the client dashboard, computed from the normalised dataset
    relative to the build date (so the build is deterministic). Agency and
    remote/hybrid shares come from the stored j["agency"] / j["workplace"]
    fields (one rule, shared with the board's facets); the median uses
    annual_mid() in the edition currency so euro and sterling roles compare."""
    jobs = data["jobs"]
    ed_cur = EDITIONS.get(data.get("ed") or "", {}).get("currency", "")
    n = len(jobs)
    asof = date.fromisoformat(data.get("today") or data["fetched"])

    def d(iso: str) -> date | None:
        try:
            return date.fromisoformat(iso) if iso else None
        except ValueError:
            return None

    new7 = sum(1 for j in jobs if new_this_week(j, asof))  # 0..6 days, shared rule
    closing7 = sum(1 for j in jobs if closing_within(j, asof, 7))  # 0..7 days, shared rule
    stats = salary_stats(jobs, EDITIONS.get(data.get("ed") or "", {"currency": ed_cur, "sym": ""}))
    sal_n = stats["n_disc"]  # one rule with the home band, insights and the guide (human-eye r1 #3)
    med = _median_int([a[2] for j in jobs if (a := annual_mid(j, ed_cur))])
    emp: dict[str, int] = {}
    for j in jobs:
        emp[j["employer"]] = emp.get(j["employer"], 0) + 1
    top = max(emp.items(), key=lambda kv: (kv[1], kv[0])) if emp else ("", 0)
    agency = sum(1 for j in jobs if (j["agency"] if "agency" in j else is_agency(j.get("employer") or "")))
    days_close = _median_int([(c - p).days for j in jobs if (p := d(j["posted"])) and (c := d(j["closing"])) and c >= p])
    remote = sum(1 for j in jobs if (j["workplace"] if "workplace" in j else workplace_of(j)) in ("remote", "hybrid"))
    quality = [0, 0, 0, 0, 0]
    for j in jobs:
        score = int(j["sal_min"] is not None or j["sal_max"] is not None) + int(bool(j["closing"])) + int(bool(j["logo"])) + int(len(j["text"]) >= 400)
        quality[score] += 1
    return {
        "asof": data.get("today") or data["fetched"], "live": n, "new7": new7, "weeks": sparkline_weeks(jobs, asof, 4), "closing7": closing7,
        "sal_n": sal_n, "sal_pct": round(100 * sal_n / max(1, n)), "sal_median": round(med) if med is not None else None,
        "sectors": [{"l": s["name"], "v": s["n"]} for s in data["sectors"] if s["n"]],
        "regions": [{"l": r["name"], "v": r["n"]} for r in data["regions"] if r["on_map"]][:12],
        "top_employer": top[0], "top_share": round(100 * top[1] / max(1, n)), "employers": len(emp),
        "agency_pct": round(100 * agency / max(1, n)), "days_to_close": round(days_close) if days_close is not None else None,
        "remote_pct": round(100 * remote / max(1, n)), "quality": quality,
    }


# Visitor-voice dashboard copy (round 4). The template owner takes these as
# {{dash_lede}} and {{dash_events}}; DASHBOARD_REWRITES maps the retired
# developer phrasing onto them so the built page is right in the meantime.
DASHBOARD_COPY = {
    "dash_lede": "What the board is worth this week, and how each number is measured. Live figures from this week's listings.",
    "dash_events": "Nothing below is a live number. Each tile names the event the site records and the target it is measured against. Events are sent once analytics is switched on and you allow it; values fill in from launch day and a dash means \"collected from launch\".",
}
DASHBOARD_REWRITES = [
    ("The top half is computed from the live listings at build time; the bottom half lists the measures the analytics provider will report once it is switched on through the cookie consent's Analytics toggle.",
     "Live figures from this week's listings. Reported once analytics is switched on."),
    ("computed from the live listings at build time", "Live figures from this week's listings."),
    ("the analytics provider will report once it is switched on", "Reported once analytics is switched on."),
    ("reported once an analytics provider is connected", "Reported once analytics is switched on"),
    (" · edition switch in the header keeps you on this page.", "."),
    ("Events are only sent once the visitor switches Analytics on in the cookie settings and a provider is connected;",
     "Events are sent once analytics is switched on and you allow it;"),
    ("sent once the visitor switches Analytics on", "sent once analytics is switched on and you allow it"),
    (" (target we propose; no ", " (proposed target; no "),
    (" (target we propose)", " (proposed target)"),
    (", target we propose)", ", proposed target)"),
]


# The eight live-now tiles in render order; one list with dashboard.js TILE_KEYS (parity.test.mjs pins the order).
DASH_TILE_KEYS = ("live", "new7", "closing7", "sal_pct", "days_to_close", "remote_pct", "top_share", "agency_pct")

# ---- data-stat figure slots (2026-11-20). Every live figure on the home page and the KPI dashboard carries
# data-stat="<path into GET /api/stats>" (salary.n_jobs, kpis.live, ...). The live scripts write the API value
# into it; release.py can pass the deployed Worker's /api/stats (--stats-json) so the static HTML carries the
# same figures; the release smoke compares every marked figure with /api/stats (zero markers = fail).
STAT_MARKER_RE = re.compile(r'<([a-z0-9]+)\b([^>]*\bdata-stat="([a-z0-9_.]+)"[^>]*)>([^<]*)</\1>')


def stat_lookup(stats: dict[str, Any], path: str) -> tuple[bool, Any]:
    """(found, value) for a dotted /api/stats path."""
    cur: Any = stats
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def stat_text(value: Any, pct: bool = False) -> str:
    """A figure as the pages print it: n/a for null, the plain value otherwise, '%' kept when the slot has one."""
    if value is None:
        return "n/a"
    return f"{value}%" if pct else str(value)


def fill_stat_markers(html_text: str, stats: dict[str, Any]) -> tuple[str, int, list[str]]:
    """Write each data-stat slot (and its data-count) with its /api/stats value. Returns (html, filled, unknown keys)."""
    filled, unknown = 0, []

    def sub(m: re.Match[str]) -> str:
        nonlocal filled
        tag, attrs, key, text = m.group(1), m.group(2), m.group(3), m.group(4)
        ok, v = stat_lookup(stats, key)
        if not ok or isinstance(v, (dict, list)):
            unknown.append(key)
            return m.group(0)
        new = stat_text(v, text.strip().endswith("%"))
        attrs = re.sub(r'\bdata-count="[^"]*"', f'data-count="{esc(str(v))}"', attrs) if v is not None else attrs
        filled += 1
        return f"<{tag}{attrs}>{esc(new)}</{tag}>"

    return STAT_MARKER_RE.sub(sub, html_text), filled, unknown


def overlay_kpis(stats_by_ed: dict[str, dict[str, Any]] | None) -> Any:
    """dashboard_kpis as a --stats-json build embeds it: the dataset's KPIs with the API's KPIs on top."""
    def kpis(data: dict[str, Any]) -> dict[str, Any]:
        k = dashboard_kpis(data)
        extra = ((stats_by_ed or {}).get(data.get("ed") or "") or {}).get("kpis")
        return {**k, **extra} if isinstance(extra, dict) else k
    return kpis


STAT_TEXT_RE = re.compile(r'data-stat="([a-z0-9_.]+)"[^>]*>([^<]*)<')
_HEAD_COUNT_ATTR = re.compile(r'(<meta (?:name|property)="(?:description|og:title|og:description|twitter:title|twitter:description)" content=")([^"]*)(")')


def retitle_counts(html_text: str, built_n: str | None, stats: dict[str, Any]) -> str:
    """B5 (panel 3 Dec): the <title> and the description / social meta print the live-role count as plain text (no
    data-stat slot fits there). A --stats-json build rewrites "<built count> live" to the API's salary.n_jobs, so a
    page never says 88 live roles in its title and 164 in its body. Only the exact build-time figure is replaced."""
    ok, v = stat_lookup(stats, "salary.n_jobs")
    if not built_n or not ok or v is None or not str(built_n).strip().isdigit():
        return html_text
    pat = re.compile(r"(?<![\d.,])" + re.escape(str(built_n).strip()) + r"(?= live\b)")
    swap = lambda s: pat.sub(str(v), s)  # noqa: E731
    html_text = re.sub(r"(<title>)([^<]*)(</title>)", lambda m: m.group(1) + swap(m.group(2)) + m.group(3), html_text, count=1)
    return _HEAD_COUNT_ATTR.sub(lambda m: m.group(1) + swap(m.group(2)) + m.group(3), html_text)


def apply_stats_overlay(out: Path, stats_by_ed: dict[str, dict[str, Any]]) -> list[str]:
    """--stats-json: write the deployed Worker's figures into every data-stat slot of each edition, and its KPI
    payload into the dashboard's gj-dash block (the charts and CSV), after validation (which checks the build's
    own dataset). Problems (a marker key /api/stats lacks, an edition with no marker) fail the build."""
    problems = []
    for ed_key, stats in sorted(stats_by_ed.items()):
        if stats.get("site") != ed_key:
            problems.append(f"--stats-json {ed_key}: the file is for site {stats.get('site')!r}")
            continue
        total = 0
        for f in sorted((out / ed_key).rglob("*.html")):
            raw = f.read_text(encoding="utf-8")
            if "data-stat=" not in raw:
                continue
            built_n = next((t for k, t in STAT_TEXT_RE.findall(raw) if k == "salary.n_jobs"), None)
            new, n, unknown = fill_stat_markers(raw, stats)
            new = retitle_counts(new, built_n, stats)
            problems += [f"{f.relative_to(out)}: data-stat={k!r} is not a figure of /api/stats" for k in sorted(set(unknown))]
            if f.parent.name == "dashboard" and isinstance(stats.get("kpis"), dict):
                m = re.search(r'(<script type="application/json" id="gj-dash">)(.*?)(</script>)', new, re.S)
                if m:
                    merged = {**json.loads(m.group(2)), **stats["kpis"]}
                    new = new[: m.start(2)] + json_embed(merged) + new[m.end(2):]
            total += n
            f.write_text(new, encoding="utf-8")
        if not total:
            problems.append(f"--stats-json {ed_key}: no data-stat figure slot in the {ed_key} pages")
    return problems

def kpi_notes(k: dict[str, Any], sym: str) -> list[str]:
    """The eight "Live now" tile notes, in tile order, as plain text; dashboard.js tileNotes() is the same."""
    med = f'{sym}{k["sal_median"]:,}' if k.get("sal_median") is not None else "n/a"
    return [
        "Listings with a page in this edition today.",
        "Roles posted within the last 7 days. Line: roles posted per week over the last 4 weeks.",
        "Roles whose closing date falls within the next 7 days.",
        f'Roles publishing a figure ({k["sal_n"]} of {k["live"]}); median of the disclosed annualised midpoints {med}.',
        "Median of closing date minus posted date across roles that publish both: how long a listing is advertised, not how long it takes to fill.",
        "Roles whose advert mentions remote or hybrid working.",
        f'{k["top_employer"]} holds this share of live roles across {k["employers"]} employers.' + (" Most roles come from one employer." if k["top_share"] > 50 else ""),
        "Roles posted by recruitment agencies rather than the employer directly.",
    ]


def render_dashboard(data: dict[str, Any], src: Path, out: Path, tpl: dict[str, str], brief: dict[str, Any], site_base: str) -> None:
    """Client KPI dashboard at /{ed}/dashboard/: live-now tiles from the dataset plus
    the event spec for launch. Not in the primary nav; linked from for-keith."""
    ed = EDITIONS[data["ed"]]
    k = dashboard_kpis(data)
    sym = ed["sym"]
    flag = k["top_share"] > 50
    real_case = {j["employer"].lower(): j["employer"] for j in data["jobs"]}
    agency_names = ", ".join(real_case.get(n) or AGENCY_DISPLAY.get(n) or n.title() for n in sorted(AGENCY_NAMES))
    agency_words = ", ".join(w for w in AGENCY_WORDS if " " not in w)
    # The notes come from kpi_notes(), which dashboard.js tileNotes() mirrors: when /api/stats refreshes a
    # tile value it rewrites the note from the same payload, so a value never sits over another dataset's
    # numbers (eye review B3: "7%" over "27 of 88").
    notes = kpi_notes(k, sym)
    vals = [str(k["live"]), str(k["new7"]), str(k["closing7"]), f'{k["sal_pct"]}%',
            str(k["days_to_close"]) if k["days_to_close"] is not None else "n/a", f'{k["remote_pct"]}%', f'{k["top_share"]}%', f'{k["agency_pct"]}%']
    labels = ["Live roles", "New this week", "Closing within 7 days", "Salary disclosure", "Advertised window, days", "Remote or hybrid option", "Top employer share", "Agency share"]
    tiles = [(lbl, val, esc(note), sparkline_svg(k["weeks"], 120, 34) if lbl == "New this week" else "") for lbl, val, note in zip(labels, vals, notes)]
    tile_html = "".join(
        f'<div class="kpi{" kpi--flag" if flag and lbl == "Top employer share" else ""}"><span class="kpi__l">{lbl}</span><b class="kpi__v num" data-stat="kpis.{key}">{val}</b>{spark}<p class="kpi__d" title="{how}">{how}</p></div>'
        for (lbl, val, how, spark), key in zip(tiles, DASH_TILE_KEYS, strict=True))
    root = "../../"
    ctx = shell_ctx(data, 2, "dashboard", f"KPI dashboard — what GreenJobs {ed['short']} measures | GreenJobs {ed['short']}",
                    "Live figures from this week's listings, and the measures reported once analytics is switched on.", brief=brief, site_base=site_base, same_path="dashboard/index.html")
    ctx["scripts"] = "".join(f'<script src="{root}js/{s}.js" defer></script>' for s in ("charts", "dashboard"))
    content = render(tpl["dashboard"], {**ctx, "tiles": tile_html, "unit": ed["unit"], "units": plural(ed["unit"]), "sym": sym,
                                        "kpis": f'<script type="application/json" id="gj-dash">{json_embed(k)}</script>',
                                        # the internal evidence page exists on the demo only (eye review r2 N6)
                                        "keith_link": "" if BOARD_BUILD else f'<p style="margin-top:32px"><a class="btn btn--ghost" href="{root}{data["ed"]}/for-keith/index.html">Back to the evidence page</a></p>',
                                        **DASHBOARD_COPY})
    # Round 4 (trace 3, P2): the page is a public URL, so the developer voice
    # goes. The template may still carry the old sentences until it takes the
    # {{dash_lede}} / {{dash_events}} placeholders; the bridge below rewrites them either way.
    for old, new in DASHBOARD_REWRITES:
        content = content.replace(old, new)
    ctx["content"] = content
    (out / data["ed"] / "dashboard").mkdir(parents=True, exist_ok=True)
    (out / data["ed"] / "dashboard" / "index.html").write_text(render(tpl["_shell"], ctx), encoding="utf-8")


def _host(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]


HERO_DIR = "assets/hero"


def hero_files(src: Path, ed: str) -> dict[str, str]:
    """Drop-in hero footage for an edition: <ed>.mp4 (landscape), optional
    <ed>-m.mp4 (portrait, under 800px) and <ed>-poster.webp|jpg. Files are
    optional; the canvas landscape is the hero when they are absent."""
    d = src / HERO_DIR
    out: dict[str, str] = {}
    if (d / f"{ed}.mp4").exists():
        out["video"] = f"{ed}.mp4"
    if (d / f"{ed}-m.mp4").exists():
        out["mobile"] = f"{ed}-m.mp4"
    for ext in ("webp", "jpg"):
        if (d / f"{ed}-poster.{ext}").exists():
            out["poster"] = f"{ed}-poster.{ext}"
            break
    return out


def hero_video(src: Path, ed: str, root: str) -> str:
    """The <video> for the hero scene when footage has been dropped in
    (muted, looped, inline, poster, preload="auto"). landscape.js keeps the
    canvas playing until the clip can play (canplay), then fades it in, pauses it
    off-screen and shows the poster only on Save-Data / reduced motion."""
    f = hero_files(src, ed)
    if not f.get("video"):
        return ""
    poster = f' poster="{root}{HERO_DIR}/{f["poster"]}"' if f.get("poster") else ""
    sources = ""
    if f.get("mobile"):
        sources += f'<source src="{root}{HERO_DIR}/{f["mobile"]}" type="video/mp4" media="(max-width: 799px)">'
    sources += f'<source src="{root}{HERO_DIR}/{f["video"]}" type="video/mp4">'
    return f'<video class="hero__video" data-hero-video muted loop playsinline autoplay preload="auto"{poster} aria-hidden="true" tabindex="-1">{sources}</video>'


def hero_bcorp(brief: dict[str, Any], root: str) -> str:
    """The B Corp mark for the home hero (owner confirmed the wording
    "Certified B Corporation" on 2026-09-24; no further claim is made)."""
    if not (brief and brief.get("b_corp") and brief.get("bcorp_size")):
        return ""
    w, h = brief["bcorp_size"]
    # B5.3: the old boards linked the mark to their own B Lab page (UK: 404 on 2026-09-22, brief.md section 3);
    # the new board links B Lab's own site, in a new tab.
    return (f'<a class="hero__bcorp-link" href="{BCORP_URL}" target="_blank" rel="noopener" aria-label="{BCORP_ALT} (opens bcorporation.net in a new tab)">'
            f'<img class="hero__bcorp" src="{root}assets/logos/b-corp-logo.svg" alt="{BCORP_ALT}" title="{BCORP_NOTE}" width="{w}" height="{h}"></a>')


GA_ID_RE = re.compile(r"^G-[A-Z0-9]{6,14}$")


def load_analytics(src: Path, mode: str) -> dict[str, Any]:
    """Resolve src/analytics.json. mode 'off' (staging, default) -> {} (no tag, meta or script);
    'production' -> {ed: {ga4, gsc_token, hosts, sitemap_origin}}."""
    if mode != "production":
        return {}
    f = src / "analytics.json"
    cfg = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    out: dict[str, Any] = {}
    for ed_key, e in (cfg.get("editions") or {}).items():
        if not GA_ID_RE.match(str(e.get("ga4", ""))):
            raise SystemExit(f"analytics.json: edition {ed_key} has no valid GA4 id")
        out[ed_key] = {"ga4": e["ga4"], "gsc_token": re.sub(r"[^A-Za-z0-9_-]", "", str(e.get("gsc_token") or "")),
                       "hosts": list((cfg.get("production_hosts") or {}).get(ed_key, [])), "sitemap_origin": str(e.get("sitemap_origin") or "").rstrip("/")}
    return out


def analytics_ctx(data: dict[str, Any], root: str) -> dict[str, str]:
    a = (data.get("analytics") or {}).get(data["ed"])
    if not a:
        return {"analytics_head": "", "analytics_script": "", "cookie_attr": "", "cookie_reject": "", "cookie_accept": "Accept",
                "cookie_text": "This site uses only essential storage (your theme, saved roles, and this choice). No tracking."}
    head = f'<meta name="gj-ga4" content="{esc(a["ga4"])}" data-hosts="{esc(",".join(a["hosts"]))}">'
    if a["gsc_token"]:
        head = f'<meta name="google-site-verification" content="{esc(a["gsc_token"])}">' + head
    return {"analytics_head": head, "analytics_script": f'<script src="{root}js/analytics.js" defer></script>',
            "cookie_attr": " data-cookie-ga", "cookie_accept": "Accept analytics",
            "cookie_reject": '<button class="btn" type="button" data-cookie-reject>Essential only</button>',
            "cookie_text": "We use essential storage, and with your OK Google Analytics to see which pages help. Nothing analytics-related loads until you accept."}


def shell_ctx(data: dict[str, Any], depth: int, page: str, title: str, desc: str, *, dark_header: bool = False,
              body_attrs: str = "", brief: dict[str, Any] | None = None, same_path: str = "", site_base: str = "", switch_path: str = "") -> dict[str, str]:
    ed = EDITIONS[data["ed"]]
    root = "../" * depth
    home = f"{root}{data['ed']}/"
    other = ed["other"]
    other_path = switch_path or same_path or "index.html"  # where the edition switch lands in the other edition
    cur = ' aria-current="page"'
    nav = "".join(f'<a href="{home}{href}"{cur if page == href.split("/")[0] else ""}>{label}</a>' for href, label in NAV)
    menu_links = nav
    notice = moved_notice_html(home)
    # Eye r3 R3-6: with --edition-origin (release.py: the environment's board_urls) the switch to the OTHER edition
    # goes to that edition's own board host (staging -> staging, production -> production), never this host's copy.
    def ed_root(e: str) -> str:
        return EDITION_ORIGINS[e] if e != data["ed"] and e in EDITION_ORIGINS else root
    edsw = (f'<a href="{ed_root("ie")}ie/{other_path if other == "ie" else same_path or "index.html"}" data-edswitch="ie" aria-current="{"true" if data["ed"] == "ie" else "false"}" hreflang="en-IE">IE</a>'
            f'<a href="{ed_root("uk")}uk/{other_path if other == "uk" else same_path or "index.html"}" data-edswitch="uk" aria-current="{"true" if data["ed"] == "uk" else "false"}" hreflang="en-GB">UK</a>')
    net = "".join(f'<li><a href="{esc(s["url"])}" rel="noopener">{esc(s["name"])}</a></li>' for s in data["network_sites"] if str(s.get("url", "")).startswith("http"))
    contact = data["contact"] or {}
    # Keith F3: the UK footer lists the UK number first, IE the Irish one; the
    # numbers themselves come from brief.md / <ed>.json contact (never typed here).
    raw_phones = [(str(lbl), str(num)) for lbl, num in (contact.get("phones") or []) if num]
    uk_nums = [n for lbl, n in raw_phones if "outside" in lbl.lower() or n.strip().startswith("+44")]
    ie_nums = [n for lbl, n in raw_phones if n not in uk_nums]
    ordered = [("Calling from the UK", n) for n in uk_nums[:1]] + [("Calling from Ireland", n) for n in ie_nums[:1]]
    if data["ed"] == "ie":
        ordered.reverse()
    phones = "".join(f'<li>{esc(lbl)}: <a href="tel:{esc(re.sub(r"[^+0-9]", "", num))}">{esc(num)}</a></li>' for lbl, num in ordered)
    emails = "".join(f'<li><a href="mailto:{esc(e)}">{esc(e)}</a></li>' for e in dict.fromkeys(contact.get("emails") or []))
    bcorp = hdr_bcorp = ""
    if brief and brief.get("b_corp") and brief.get("bcorp_size"):
        w, h = brief["bcorp_size"]
        bcorp = f'<img class="bcorp" src="{root}assets/logos/b-corp-logo.svg" alt="{BCORP_ALT}" title="{BCORP_NOTE}" width="{w}" height="{h}" loading="lazy">'
        hdr_bcorp = f'<span class="hdr__bcorp" title="{BCORP_NOTE}"><img src="{root}assets/logos/b-corp-logo.svg" alt="{BCORP_ALT}" width="{w}" height="{h}"></span>'
    social = "".join(
        f'<a href="{esc(u)}" rel="noopener" aria-label="{esc(_host(u))}"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/></svg></a>'
        for u in (data.get("social") or [])[:4])
    head_extra = ""
    if site_base:
        site_base = EDITION_ORIGINS.get(data["ed"], site_base)  # an edition's canonical is its own board (R3-6)
        mine = f"{site_base}{data['ed']}/{same_path or 'index.html'}"
        head_extra = f'<link rel="canonical" href="{esc(mine)}">'
        # An hreflang pair only when the same path is built in the other
        # edition (data["paired_paths"], computed by build()); absolute URLs,
        # en-IE + en-GB + one x-default (the IE page).
        pairs = data.get("paired_paths")
        if pairs is None or isinstance(pairs, (set, frozenset)):
            pairs = {p: p for p in (PAIRED_PATHS if pairs is None else pairs)}
        twin = pairs.get(same_path or "index.html")
        if twin:
            mine_path, other_path_ = same_path or "index.html", twin
            ie_url = f"{EDITION_ORIGINS.get('ie', site_base)}ie/{mine_path if data['ed'] == 'ie' else other_path_}"
            uk_url = f"{EDITION_ORIGINS.get('uk', site_base)}uk/{mine_path if data['ed'] == 'uk' else other_path_}"
            head_extra += (f'<link rel="alternate" hreflang="en-IE" href="{esc(ie_url)}"><link rel="alternate" hreflang="en-GB" href="{esc(uk_url)}">'
                           f'<link rel="alternate" hreflang="x-default" href="{esc(ie_url)}">')
    return {
        "head_extra": head_extra,
        "site_verification": site_verification(data),
        **analytics_ctx(data, root),
        "lang": ed["lang"], "title": esc(title), "desc": esc(desc), "root": root, "home": home, "ed": data["ed"], "ED": ed["short"],
        "domain": esc(data["site"]), "nav": nav, "menu_links": menu_links, "edsw": edsw, "hdr_cls": " hdr--dark" if dark_header else "",
        "body_attrs": body_attrs, "live_api": "1" if (LIVE_API or API_BASE) else "0", "api_base": esc(API_BASE), "net_sites": net, "phones": phones, "emails": emails, "bcorp": bcorp, "hdr_bcorp": hdr_bcorp, "social": social,
        "year": str(data.get("today", data["fetched"])[:4]), "n_jobs": str(len(data["jobs"])), "fetched": esc(data["today"]), "fetched_long": esc(date_long(data["today"])),  # the build date = the live data's date (eye B3)
        "social_wrap": f'<div class="ftr__social">{social}</div>' if social else "",
        "demo_note": demo_note(),
        "canonical": esc(f"{site_base}{data['ed']}/{same_path or 'index.html'}") if site_base else "",
        "nav_list": "".join(f'<li><a href="{home}{href}">{label}</a></li>' for href, label in NAV),
        "legal_links": cms_pages.footer_links(home),
        "scripts": "", "page": page, "country": esc(ed["name"]),
        "bcorp_footer": bcorp_line(brief, root, "footer"),
        **with_notice(banner_slots(data.get("brand") or {}, data["ed"], root, {name_norm(j["employer"]) for j in data["jobs"]}), notice),
    }


def moved_notice_html(home: str) -> str:
    """The "we have moved" notice strip (MOVED_NOTICE), or "" while it is off (the default)."""
    if not MOVED_NOTICE:
        return ""
    return (f'<div class="movednote" role="note"><div class="wrap"><p>{esc(MOVED_NOTICE_TEXT)} '
            f'<a href="{home}{SIGNIN_PATH}">Sign in</a></p></div></div>')


def with_notice(slots: dict[str, str], notice: str) -> dict[str, str]:
    """The notice sits in the {{banner_top}} slot, above the header leaderboard (no new shell key: the Worker's
    renderer fails on an unknown one)."""
    return {**slots, "banner_top": notice + slots.get("banner_top", "")} if notice else slots


def site_verification(data: dict[str, Any]) -> str:
    """GAP O3: the live sites' ownership-verification meta tags (ops/site_verification.json), production builds only
    (the same gate as the analytics.json gsc_token; staging stays tag-free). A tag analytics_head already carries is skipped."""
    if not data.get("analytics"):
        return ""
    head = analytics_ctx(data, "")["analytics_head"]
    return "".join(t for t in re.findall(r"<meta [^>]*>", legacy_pages.verification_meta(data["ed"])) if t not in head)


def with_head_extra(html_text: str, shell_tpl: str, head_extra: str) -> str:
    """Canonical + hreflang links (G1). _shell.html should carry {{head_extra}}
    inside <head> (see .tmp/head_extra.patch); until it does, the links are
    inserted before </head> here so every page still ships them."""
    if not head_extra or "{{head_extra}}" in shell_tpl:
        return html_text
    return html_text.replace("</head>", head_extra + "\n</head>", 1)


def emp_count_phrase(ed_key: str, n_emp: int) -> str:
    """' from N employers' for the UK edition when the count is worth saying
    (five or more); '' otherwise (Keith asked for no employer count on IE)."""
    if ed_key != "uk" or n_emp < 5:
        return ""
    return f" from {n_emp} employers"


def landing_search_href(spec: dict[str, Any], jobs_href: str = "../jobs/index.html") -> str:
    """The 'open these N roles' link: every sector of a multi-sector landing
    joined with '|' (lib.js filterJobs accepts any-of), or the region. `only=1`
    ticks the board's "Hide UK/abroad-only roles" toggle so the board opens the
    same set the landing page lists (LANDING_LOC)."""
    if spec["kind"] == "sector":
        return f"{jobs_href}?sector={qs('|'.join(sorted(spec['sectors'])))}&only=1"
    return f"{jobs_href}?loc={qs(spec['region'])}&only=1"


def landing_intro(spec: dict[str, Any], jobs: list[dict[str, Any]], ed: dict[str, Any], data: dict[str, Any]) -> str:
    """Plain language, at most 60 words (human-eye r1 #25), every figure from
    the live data; no build talk ("rebuilt", "in EUR", "led by")."""
    n = len(jobs)
    n_emp = len({j["employer"] for j in jobs})
    stats = salary_stats(jobs, ed)
    disclosed, med = stats["disclosed"], stats["median"]
    top = [name for name, _ in Counter(j["employer"] for j in jobs).most_common(2)]
    regions = Counter(r for j in jobs for r in j["regions"] if r in data["region_table"]["regions"])
    place = spec.get("region") or ed["name"]
    unit = ed["unit"]
    sectors = Counter(s for j in jobs for s in j["sectors"])
    roles = "role" if n == 1 else "roles"
    emp_phrase = emp_count_phrase(data["ed"], n_emp)
    p1 = (f"GreenJobs {ed['short']} lists {n} live {spec['topic']} {roles} in {place} this week{emp_phrase}"
          f"{(' including ' if emp_phrase else ' from ') + ' and '.join(top) if top else ''}. ")
    if disclosed:
        p1 += f"{len(disclosed)} of them publish a salary; the median is {med} a year. "
    else:
        p1 += "None of them publishes a salary yet. "
    if spec["kind"] == "sector" and regions:
        top_r = [r for r, _ in regions.most_common(2)]
        p1 += f"Most are in {' and '.join(top_r)}. " if len(regions) > 1 else f"All are in {top_r[0]}. "
    elif spec["kind"] != "sector" and sectors:
        p1 += "Mainly " + ", ".join(s.lower() for s, _ in sectors.most_common(3)) + ". "
    p1 += f"Every listing links to the original advert on {data['site']}."
    return esc(p1)


def landing_jsonld(jobs: list[dict[str, Any]], data: dict[str, Any], site_base: str) -> str:
    """ItemList of JobPosting entries (G2)."""
    items = []
    for i, j in enumerate(jobs[:50]):
        jp = job_jsonld_payload(j, data)
        jp.pop("@context", None)
        items.append({"@type": "ListItem", "position": i + 1, "url": f"{site_base}{data['ed']}/jobs/{j['href']}" if site_base or is_old_platform_url(j["url"]) else j["url"], "item": jp})
    return f'<script type="application/ld+json">{json_ld({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items})}</script>'


def landing_pages(data: dict[str, Any]) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """(spec, matching jobs) for every landing page of this edition that has at least one role."""
    out = []
    pool = [j for j in data["jobs"] if j.get("loc_class", "ie" if data["ed"] == "ie" else "uk") in LANDING_LOC[data["ed"]]]
    for spec in LANDINGS[data["ed"]]:
        if spec["kind"] == "sector":
            jobs = [j for j in pool if set(j["sectors"]) & spec["sectors"]]
        else:
            jobs = [j for j in pool if spec["region"] in j["regions"]]
        if jobs:
            out.append((spec, jobs))
    return out


def guide_salary_body(data: dict[str, Any], ed: dict[str, Any]) -> dict[str, str]:
    """Bands, medians by sector, disclosure rate: the salary guide (G3)."""
    jobs = data["jobs"]
    cur = ed["currency"]
    stats = salary_stats(jobs, ed)
    disclosed, bands = stats["disclosed"], stats["bands"]
    band_rows = "".join(f'<tr><th scope="row">{esc(ed["sym"])}{esc(b["l"])}</th><td class="num">{b["n"]}</td></tr>' for b in bands)
    sec_rows = []
    for s in data["sectors"]:
        if not s["n"]:
            continue
        in_s = [j for j in jobs if s["name"] in j["sectors"]]
        mids = sorted(a[2] for j in in_s for a in [annual_mid(j, cur)] if a)
        med = (mids[len(mids) // 2] if len(mids) % 2 else (mids[len(mids) // 2 - 1] + mids[len(mids) // 2]) / 2) if mids else None
        rate = round(100 * len(mids) / len(in_s))
        sec_rows.append((s["name"], s["n"], len(mids), rate, money_k(med, ed["sym"]) if med is not None and len(mids) >= 3 else "—"))
    sec_html = "".join(f'<tr><th scope="row">{esc(n)}</th><td class="num">{c}</td><td class="num">{d}</td><td class="num">{r}%</td><td class="num">{m}</td></tr>' for n, c, d, r, m in sec_rows)
    foreign = sum(1 for j in disclosed if j.get("cur") and j["cur"] != cur)
    unverified = sum(1 for j in jobs if is_unverified(j) and (j.get("sal_min") is not None or j.get("sal_max") is not None))
    unv_note = f" {unverified} UK-located role{'' if unverified == 1 else 's'} with unconfirmed currency {'is' if unverified == 1 else 'are'} excluded from medians." if unverified else ""
    return {
        "n_jobs": str(len(jobs)), "n_disc": str(stats["n_disc"]), "disc_pct": str(stats["disc_pct"]),
        "median": esc(stats["median"]), "cur": cur, "sym": ed["sym"], "band_rows": band_rows, "sector_rows": sec_html,
        "updated": esc(snapshot_label(data["fetched"]).replace("Snapshot of ", "")), "country": esc(ed["name"]),
        "fx_note": (f"{foreign} of the disclosed salaries {'is' if foreign == 1 else 'are'} advertised in another currency; for the figures on this page they are converted at a fixed rate of 1 GBP = {FX_GBP_EUR} EUR. On role cards and job pages every salary stays in the currency the employer advertised."
                    if foreign else f"Every disclosed salary on this board is advertised in {cur}, so no conversion was needed.") + unv_note,
        "top_sector": esc(max(sec_rows, key=lambda r: (r[2], r[1]))[0]) if sec_rows else "",
    }


# Quick job match panel examples (module level so the platform Worker's asset export reads the same strings).
FIT_EXAMPLES = {
    "ie": ["ecologist Dublin", "solar project manager", "water engineer flood risk"],
    "uk": [
        "ecologist Bristol",
        "sustainability consultant London",
        "flood risk engineer Manchester",
        "renewable energy Scotland",
    ],
}
FIT_PLACEHOLDER = {
    "ie": "e.g. Ecologist, five years of Phase 1 habitat surveys and EIA chapters, Dublin",
    "uk": "e.g. Ecologist, five years of Phase 1 habitat surveys and EIA chapters, Bristol",
}


def build_edition(
    data: dict[str, Any],
    src: Path,
    out: Path,
    tpl: dict[str, str],
    brief: dict[str, Any],
    site_base: str,
    today: date,
    evidence: dict[str, Any],
) -> None:
    ed_key = data["ed"]
    ed = EDITIONS[ed_key]
    edir = out / ed_key
    edir.mkdir(parents=True, exist_ok=True)
    jobs = data["jobs"]
    n_emp = len({j["employer"] for j in jobs})
    sal_st = salary_stats(jobs, ed)  # shared rule: home band, insights, guide, dashboard (human-eye r1 #3)
    n_sal = sal_st["n_disc"]
    top_regions = [r for r in data["regions"] if r["on_map"]]
    colors = json_embed([s["color"] for s in data["sectors"][:5]])

    def write(rel: str, html_text: str) -> None:
        path = edir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html_text, encoding="utf-8")

    # "live": GET /api/stats replaces the build-time figures ([data-live]) once jobs come from the platform Worker.
    # B5 (panel 3 Dec): every page that prints the live-role count refreshes it (and its <title>) from /api/stats
    SCRIPTS = {"home": ["landscape", "live"], "jobs": ["jobs", "fit"], "sectors": ["charts", "explore", "live"], "insights": ["charts", "explore", "live"], "guide_salary": ["live"], "guides": ["live"], "compass": ["compass"], "employers": ["adbuilder", "live"]}

    def page(name: str, depth: int, page_key: str, title: str, desc: str, body: dict[str, str], **kw: Any) -> str:
        ctx = shell_ctx(data, depth, page_key, title, desc, brief=brief, site_base=site_base, **kw)
        ctx["scripts"] = "".join(f'<script src="{ctx["root"]}js/{s}.js" defer></script>' for s in SCRIPTS.get(name, []))
        ctx["content"] = render(tpl[name], {**ctx, **body})
        return with_head_extra(render(tpl["_shell"], ctx), tpl["_shell"], ctx["head_extra"])

    # ---- home
    map_counts = {r["name"]: r["n"] for r in top_regions}
    # Keith E3: the client wall replaces the 3-tile live strip whenever the
    # /for-employers.asp scrape is present; the strip stays as the fallback.
    strip = client_wall(data, "../") if data.get("clients") else employers_strip(data, "../")
    n_sectors_live = sum(1 for s in data["sectors"] if s["n"])
    n_regions_live = sum(1 for r in top_regions if r["n"])
    hero_sub = ("Find environmental, sustainability, renewable-energy and nature careers across Ireland." if ed_key == "ie"
                else "Search environmental, ecology, sustainability, renewable-energy and low-carbon careers across the UK.")
    # Keith C1/C4: the region map band is a home section on the UK edition only;
    # the IE home reaches the county map through the Salary-insight tile.
    region_band = "" if ed_key == "ie" else (
        '<section class="band band--alt" aria-labelledby="h-map">'
        f'<div class="wrap mapband" data-home-map data-counts="{esc(json_embed(map_counts))}" data-jobs="jobs/index.html"><div>'
        '<h2 id="h-map">See where green employers are hiring</h2>'
        '<p class="muted" style="margin:14px 0 24px;max-width:44ch">Explore current vacancies by UK region, including nationwide and remote opportunities. '
        f'Hover or tab through the map for counts; choose one to open the filtered list.<span data-live-rows="off_map">{off_map_note(data, "jobs/index.html")}</span></p>'
        f'<div class="maplist" data-live-rows="regions">{map_list(data, "jobs/index.html")}</div></div><div class="reveal" data-live-map>{map_svg(src, ed_key, map_counts)}</div></div></section>')

    def fit_panel(jobs_href: str, fit_id: str) -> str:
        return render(tpl["_fit"], {"jobs_href": jobs_href, "sym": ed["sym"], "fit_id": fit_id, "n_jobs": str(len(jobs)), "fit_map": map_svg(src, ed_key),
                                    "fit_examples": "".join(f'<button type="button" data-fit-eg="{esc(x)}">{esc(x)}</button>' for x in FIT_EXAMPLES[ed_key]),
                                    "fit_placeholder": esc(FIT_PLACEHOLDER[ed_key])})
    home = page(
        "home",
        1,
        "index",
        f"GreenJobs {ed['short']} — {len(jobs)} live green roles across {ed['name']}",
        f"Environmental, renewable energy and sustainability jobs across {ed['name']}: {len(jobs)} live roles{emp_count_phrase(ed_key, n_emp)}, searchable in a second.",
        {
            "n_jobs": str(len(jobs)),
            "n_emp": str(n_emp),
            "n_sal": str(n_sal),
            "country": esc(ed["name"]),
            "unit": ed["unit"],
            "units": plural(ed["unit"]),
            "colors": esc(colors),
            "sector_tiles": sector_tiles(data, "jobs/index.html", today, ed["sym"]),
            # "The newest vacancies on the board" (eye r5 R5-6): newest first, featured or not (each keeps its tag)
            # rule A (client 3 Dec): a closed job never shows. From the live export (release.py --latest-json: the
            # deployed Worker's GET /api/jobs, newest first) when given, else this build's own jobs still open today.
            "latest_rows": "".join(
                home_row(j, "../", f"../{ed_key}/jobs/", today, ed["currency"])
                for j in latest_jobs(src, ed_key, jobs, today)
            ),
            "hero_bcorp": hero_bcorp(brief, "../"),
            "hero_video": hero_video(src, ed_key, "../"),
            "bcorp_note": BCORP_NOTE,
            "hero_sub": hero_sub,
            "hero_facts": hero_facts(data, n_emp),
            "region_band": region_band,
            "latest_title": "Latest roles" if ed_key == "ie" else "Latest UK roles",
            "snapshot_short": esc(
                snapshot_label(data["fetched"]).replace("Snapshot of", "snapshot of")
            ),
            "emp_heading": (
                "Employer proposition"
                if ed_key == "ie"
                else "Employers and advertising"
            ),
            "alert_title": (
                "Email alerts: the week's green roles, in your inbox"
                if ed_key == "ie"
                else "Job alerts: the week's green roles, in your inbox"
            ),
            "n_disc": str(n_sal),
            "disc_pct": str(sal_st["disc_pct"]),
            "median": esc(sal_st["median"]),
            "inside_net": "".join(
                f'<li><a href="{esc(s["url"])}" rel="noopener">{esc(s["name"])}<span class="arw" aria-hidden="true">↗</span></a></li>'
                for s in data["network_sites"]
                if str(s.get("url", "")).startswith("http")
            ),
            "n_regions": str(n_regions_live),
            "employers": strip["html"],
            "emp_title": strip["title"],
            "emp_sub": strip["sub"],
            "snapshot": esc(snapshot_label(data["fetched"])),
            "facts": facts_block(brief, data),
            "sector_options": "".join(
                f'<option value="{esc(s["name"])}">{esc(s["name"])}</option>'
                for s in data["sectors"]
                if s["n"]
            ),
            "n_sectors": str(n_sectors_live),
        },
        body_attrs=' data-data="data/jobs.json"',
        same_path="index.html",
    )
    write("index.html", home)
    (edir / "data").mkdir(exist_ok=True)
    (edir / "data" / "jobs.json").write_text(json.dumps({"today": data["today"], "jobs": [slim(j, True) for j in jobs]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ---- jobs board
    pages_for_palette = json_embed([{"t": lbl, "h": "../" + href} for href, lbl in NAV] + [{"t": "Home", "h": "../index.html"}])
    board = page("jobs", 2, "jobs", f"Green jobs across {ed['name']} — search {len(jobs)} live roles | GreenJobs {ed['short']}",
                 f"Filter {len(jobs)} live environmental and renewable energy roles by {ed['unit']}, sector, type and salary.",
                 {
                     "dataset": dataset_script(data, "index.html", True), "jsonld": jobs_jsonld(data, site_base) if site_base else "",
                     "loc_options": loc_options(top_regions, ed),
                     "sector_select": select("f-sector", "Sector", [s["name"] for s in data["sectors"] if s["n"]], "All sectors"),
                     # Job type is folded into Contract + Workplace (visual 31); the hidden field keeps ?type= working as an alias.
                     "type_select": '<input type="hidden" id="f-type" name="type" value="">',
                     "wp_select": select_pairs("f-wp", "Workplace", [(k, WORKPLACE_LABEL[k]) for k in ("office", "hybrid", "remote", "site", "unspecified") if any(j["workplace"] == k for j in jobs)], "Any workplace"),
                     "level_select": select_pairs("f-level", "Career level", [(lv, lv) for lv in LEVEL_ORDER if any(j["level"] == lv for j in jobs)], "Any level"),
                     "ct_select": select_pairs("f-ct", "Contract", [(k, CONTRACT_LABEL[k]) for k in CONTRACT_LABEL if any(k in j["contract"] for j in jobs)], "Any contract"),
                     "close_select": select_pairs("f-close", "Closing date", [("7", "Closing within 7 days"), ("14", "Closing within 14 days"), ("30", "Closing within 30 days")], "Any closing date"),
                     "emp_select": select_pairs("f-emp", "Advertised by", [("direct", "Direct employer"), ("agency", "Recruitment agency")], "Employers and agencies"),
                     "only_label": esc("Hide UK/abroad-only roles" if ed_key == "ie" else "Hide Ireland/abroad-only roles"),
                     "only_hint": esc("Keeps Ireland, Northern Ireland, remote and Ireland-and-UK roles; hides roles advertised only in the UK or abroad." if ed_key == "ie" else "Keeps UK, Northern Ireland, remote and Ireland-and-UK roles; hides roles advertised only in Ireland or abroad."),
                     "cur": ed["currency"], "sym": ed["sym"], "units": plural(ed["unit"]),
                     "multi_note": esc(MULTI_COUNT_NOTE.format(units=plural(ed["unit"]))),
                     "unit": ed["unit"].title(), "map": map_svg(src, ed_key), "map_counts": map_list(data, "index.html"), "pages": esc(pages_for_palette), "n_jobs": str(len(jobs)),
                     "fit_panel": fit_panel("index.html", "fit-q"),
                 }, same_path="jobs/index.html")
    write("jobs/index.html", board)

    # ---- one page per job
    for j in jobs:
        similar = similar_jobs(j, jobs, ed["currency"], 4)
        sal = salary_label(j, ed["currency"])
        note = currency_note(j, ed["currency"])
        loc_dup = j["location"].strip().lower() == LOC_LABEL.get(j["loc_class"], "").lower()  # "UK" + UK badge: one chip (r1 #32)
        badge_dup = j["loc_class"] == "cross" and re.search(r"\bUK\b|United Kingdom", j["location"]) and "Ireland" in j["location"]  # "UK, Ireland" + "Ireland & UK": one chip, worded like the Location row (r2 #7, r4)
        loc_chip = "" if loc_dup else f"{LOC_LABEL[j['loc_class']]} (nationwide)" if badge_dup else re.sub(r",?\s*\b(United Kingdom \(UK\)|United Kingdom|UK|Ireland|Republic of Ireland)\s*(\(nationwide\))?$", "", j["location"]).strip(" ,") or j["location"]  # r3 #5: the loc badge already says the country
        meta_tags = ("".join(f'<span class="tag">{esc(x)}</span>' for x in [loc_chip, j["type"]] if x) + ("" if badge_dup else loc_badge(j))
                     + (f'<span class="tag tag--sal">{esc(sal)}</span>' if sal else "")
                     + (f'<span class="tag tag--wp">{esc(WORKPLACE_LABEL[j["workplace"]])}</span>' if j["workplace"] != "unspecified" else ""))
        dl = ""
        where = LOC_LABEL.get(j["loc_class"], "")
        country_only = re.fullmatch(r"(UK|United Kingdom( \(UK\))?|Ireland|Republic of Ireland|Northern Ireland|Remote)", j["location"].strip(), re.I) is not None
        names_country = re.search(r"\b(UK|United Kingdom|Ireland)\b", j["location"], re.I) is not None
        country_only = country_only or (j["loc_class"] == "cross" and badge_dup)
        loc_row = ((f"{where} (nationwide)" if j["loc_class"] in ("ie", "uk", "ni", "cross") else where) if (loc_dup or country_only) and where
                   else j["location"] + (f" ({where})" if where and not names_country and "(nationwide)" not in j["location"] and j["loc_class"] != "unspecified" else "")) if j["location"].strip() else where  # r3 #5: one row
        for k, v in (("Location", loc_row), ("Workplace", WORKPLACE_LABEL[j["workplace"]] if j["workplace"] != "unspecified" else ""),
                     ("Contract", contract_row(j)), ("Level", j["level"]),
                     ("Salary", (j["sal_text"] or (sal or "Not disclosed")) + (f" ({note.lower()}, about {sal.split('about ', 1)[1].rstrip(')')})" if note and "about " in sal else "")),
                     ("Salary source", salary_source_line(j)),
                     ("Advertised by", "Recruitment agency" if j["agency"] else "Direct employer"),
                     ("Posted", date_long(j["posted"]) if j["posted"] else ""), ("Closes", date_long(j["closing"]) if j["closing"] else ""), ("Sector", ", ".join(j["sectors"]))):
            if v:
                dl += f"<dt>{k}</dt><dd>{esc(v)}</dd>"
        body_html = j["description_html"] or f"<p>{esc(j['summary'])}</p>"
        # human-eye r1 #4: the unverified-currency caveat sits under the salary chip
        # in the header ({{sal_caveat}}); {{closed_chip}} is a "Closed" chip main.js
        # un-hides once the closing date has passed (closed roles never build).
        sal_caveat = (f'<p class="job__sal-caveat muted" data-sal-caveat>{esc(UNVERIFIED_NOTE)}.</p>' if sal and is_unverified(j) else "")
        closed_chip = f'<span class="tag tag--closed" data-closed-chip{"" if is_closed(j, today) else " hidden"}>Closed</span>'
        # the employer's company page (written below for every employer with a live role; the Worker serves the same
        # slug, pages.js employerLink()); a slug the Worker route refuses (> 120 chars) stays plain text
        eslug = slugify(j["employer"])
        employer_link = f'<a href="../../employers/{esc(eslug)}/index.html">{esc(j["employer"])}</a>' if len(eslug) <= 120 and not is_test_employer(j["employer"]) else esc(j["employer"])
        jp = page("job", 3, "jobs", f"{j['title']} — {j['employer']} | GreenJobs {ed['short']}", (j["summary"] or j["title"])[:155],
                  {
                      "jsonld": job_jsonld(j, data), "vt_name": vt_name(j["id"]), "title": esc(no_break_dash(j["title"])), "employer": esc(j["employer"]), "employer_link": employer_link, "logo": logo_img(j, "../../../", "job__logo"), "sal_caveat": sal_caveat, "closed_chip": closed_chip,
                      "meta": meta_tags, "dl": dl, "desc_html": body_html, **apply_ctx(j, esc(data["site"]), data["ed"]), "domain": esc(data["site"]), "source_line": source_line(j, esc(data["site"])), "id": esc(j["id"]), "region": esc((j.get("regions") or [""])[0]), "closing": esc(j.get("closing") or ""), "sal_sticky": f'<span class="job__sticky-sal">{esc(sal or str(j.get("sal_text") or "").strip() or "Salary not disclosed")}</span>',
                      "similar": "".join(role_card(s, "../../../", "../", today, ed["currency"]) for s in similar),
                      "similar_hidden": "" if similar else " hidden",  # eye M5: no empty block when nothing is similar
                      "sector_link": f'../index.html?sector={qs(j["sectors"][0])}', "sector": esc(j["sectors"][0]),
                      "posted_line": esc(f"Posted {date_long(j['posted'])}" + (f" · closes {date_long(j['closing'])}" if j["closing"] else "")) if j["posted"] else "",
                      "sits": salary_strip(j, jobs, ed["sym"], ed["unit"], set(data["region_table"]["regions"]), ed["currency"]),
                  }, same_path=f"jobs/{j['href']}", switch_path="jobs/index.html")
        write(f"jobs/{j['id']}/index.html", jp)

    # ---- SEO landing pages (G2) and the content hub (G3)
    built_landings = landing_pages(data)
    data["landings"] = [spec["slug"] for spec, _ in built_landings]
    for spec, in_page in built_landings:
        related = "".join(f'<li><a href="../{o["slug"]}/index.html">{esc(o["h1"])}</a></li>' for o, _ in built_landings if o["slug"] != spec["slug"])
        related += '<li><a href="../guides/salary-guide/index.html">Green salary guide</a></li>'
        write(f"{spec['slug']}/index.html", page("landing", 2, "jobs", f"{spec['h1']} — {len(in_page)} live {'role' if len(in_page) == 1 else 'roles'} | GreenJobs {ed['short']}",
                                                  f"{len(in_page)} live {spec['topic']} roles in {spec.get('region') or ed['name']} on GreenJobs {ed['short']}, with disclosed salaries and employers.",
                                                  {"h1": esc(spec["h1"]), "intro": landing_intro(spec, in_page, ed, data), "n": str(len(in_page)),
                                                   "roles": "".join(role_card(j, "../../", "../jobs/", today, ed["currency"]) for j in in_page),
                                                   "related": related, "jsonld": landing_jsonld(in_page, data, site_base), "search_href": landing_search_href(spec),
                                                   "updated": esc(snapshot_label(data["fetched"]))}, same_path=f"{spec['slug']}/index.html", switch_path="jobs/index.html"))
    guide = guide_salary_body(data, ed)
    write("guides/salary-guide/index.html", page("guide_salary", 3, "guides", f"Green salary guide {ed['short']} — what {ed['name']}'s green roles pay | GreenJobs {ed['short']}",
                                                  f"Salary bands, medians by sector and disclosure rates from {len(jobs)} live green roles on GreenJobs {ed['short']}.",
                                                  guide, same_path="guides/salary-guide/index.html"))
    write("guides/index.html", page("guides", 2, "guides", f"Guides — green careers in {ed['name']} | GreenJobs {ed['short']}",
                                    f"Salary guides and market pages built from the live GreenJobs {ed['short']} board.",
                                    {"updated": esc(snapshot_label(data["fetched"])), "n_jobs": str(len(jobs)), "n_disc": guide["n_disc"], "median": guide["median"], "country": esc(ed["name"]),
                                     "landing_links": "".join(f'<li><a href="../{spec["slug"]}/index.html">{esc(spec["h1"])}</a> <span class="muted" data-live-landing="{spec["slug"]}">· {len(in_page)} live</span></li>' for spec, in_page in built_landings)},
                                    same_path="guides/index.html"))
    # GAP J12/J17: candidate-account, contact and report-a-concern pages (ops/redirects.py points the old URLs here)
    for name, (rel, title, desc, body) in legacy_pages.bodies(ed_key, ed["short"]).items():
        write(rel, page(name, rel.count("/") + 1, "info", title, desc, body, same_path=rel))  # B5: account/register/ is one level deeper
    # D-49 / E49: the live boards' CMS pages (about, testimonials, privacy, terms, cookies), linked in every footer
    for _slug, (rel, title, desc, body) in cms_pages.bodies(ed_key, ed["short"]).items():
        write(rel, page("cms", 2, "info", title, desc, body, same_path=rel))

    # ---- sectors, insights, compass, employers
    sec_rows = "".join(
        f'<a class="secrow" data-secrow="{esc(s["name"])}" href="../jobs/index.html?sector={qs(s["name"])}"><span><i style="background:{s["color"]}"></i>{esc(s["name"])}</span><b class="num">{s["n"]}</b></a>'
        for s in data["sectors"] if s["n"] > 0)
    write("sectors/index.html", page("sectors", 2, "sectors", f"Sectors — where the green work is | GreenJobs {ed['short']}",
                                     f"Every sector with live roles on GreenJobs {ed['short']}, sized by count.",
                                     {"dataset": dataset_script(data, "../jobs/index.html", False), "rows": sec_rows,
                                      "multi_note": esc(MULTI_COUNT_NOTE.format(units=plural(ed["unit"]))),
                                      "n_sectors": str(sum(1 for s in data["sectors"] if s["n"])), "n_jobs": str(len(jobs))}, same_path="sectors/index.html"))
    write("insights/index.html", page("insights", 2, "insights", f"Green salary explorer — what {ed['name']}'s green roles pay | GreenJobs {ed['short']}",
                                      f"Disclosed salaries on GreenJobs {ed['short']}: bands, medians by sector, disclosure rates and roles by {ed['unit']}.",
                                      {"dataset": dataset_script(data, "../jobs/index.html", False), "cur": ed["sym"], "unit": ed["unit"], "n_jobs": str(len(jobs)), "n_sal": str(n_sal),
                                       "disc_pct": str(sal_st["disc_pct"]), "median": esc(sal_st["median"]),
                                       "fetched": esc(data["fetched"])}, same_path="insights/index.html"))
    write("compass/index.html", page("compass", 2, "compass", f"Green Career Compass — find your sector in seven questions | GreenJobs {ed['short']}",
                                     "Seven quick questions, three sectors that fit, live roles to match.",
                                     {"dataset": dataset_script(data, "../jobs/index.html", False)}, same_path="compass/index.html"))
    render_dashboard(data, src, out, tpl, brief, site_base)
    emp_strip = client_wall(data, "../../") if data.get("clients") else employers_strip(data, "../../", cap=None)  # client wall, else every live employer
    # Keith E7: UK-only credibility block. Testimonials render only when real,
    # attributed ones exist in data/employer_proof_uk.json (brief.md's are
    # anonymous; none is reproduced); otherwise no testimonial line at all.
    _emp_email = esc(
        next(
            iter(dict.fromkeys((data["contact"] or {}).get("emails") or [])),
            f"info@{data['site']}",
        )
    )
    trust_block = (
        ""
        if ed_key != "uk"
        else (
            '<section class="wrap band--tight" aria-labelledby="h-trust"><div class="sec-head"><div><h2 id="h-trust">Trusted across the UK</h2></div>'
            f'<span class="mailcopy"><a class="btn btn--lime" href="mailto:{_emp_email}?subject=Advertising%20rates%20request" data-ev="request_rates">Request advertising rates<span class="arw" aria-hidden="true">→</span></a>'
            f'<span class="mailcopy__to">{_emp_email}</span><a class="mailcopy__gmail" href="https://mail.google.com/mail/?view=cm&amp;fs=1&amp;to={_emp_email}&amp;su=Advertising%20rates%20request" target="_blank" rel="noopener" data-ev="open_gmail">Open in Gmail<span class="vh"> (opens in a new tab)</span></a>'
            f'<button type="button" class="mailcopy__btn" data-copy="{_emp_email}">Copy email address</button></span></div>'
            f"{testimonials_html(data)}"
            f'<p class="netline" style="margin-top:24px"><b>Network coverage:</b> {network_inline(data)}</p></section>'
        )
    )
    write(
        "employers/index.html",
        page(
            "employers",
            2,
            "employers",
            f"Advertise a green role | GreenJobs {ed['short']}",
            f"Reach candidates who only want green work. What GreenJobs {ed['short']} offers employers.",
            {
                "n_jobs": str(len(jobs)),
                "n_emp": str(n_emp),
                "emp_count_phrase": esc(emp_count_phrase(ed_key, n_emp)),
                "n_sites": str(len(data["network_sites"])),
                "about": esc(data["about"].split("\n")[0]),
                "email": esc(
                    next(
                        iter(
                            dict.fromkeys((data["contact"] or {}).get("emails") or [])
                        ),
                        f"info@{data['site']}",
                    )
                ),
                "net_inline": network_inline(data),
                "employers": emp_strip["html"],
                "emp_sub": emp_strip["sub"],
                "trust_block": trust_block,
                "audience_block": audience_block(data),
                "country": esc(ed["name"]),
                "reach": esc(json_embed(reach_payload(data))),
                "sym": ed["sym"],
                "unit": ed["unit"],
                "fetched": esc(data["fetched"]),
                "sector_options": "".join(
                    f'<option value="{esc(s["name"])}">{esc(s["name"])}</option>'
                    for s in data["sectors"]
                    if s["n"]
                ),
            },
            same_path="employers/index.html",
        ),
    )
    # E15 / D-15: a public profile page per employer with live roles (live: /browse-jobs/<employer>/), plus the
    # company profile text when the data carries it (data["employer_profiles"]: name -> text; D1 employer_profiles).
    profiles = {name_norm(k): str(v) for k, v in (data.get("employer_profiles") or {}).items() if str(v).strip()}
    by_emp: dict[str, list[dict[str, Any]]] = {}
    for j in jobs:
        by_emp.setdefault(slugify(j["employer"]), []).append(j)
    for eslug, ejobs in sorted(by_emp.items()):
        if any(is_test_employer(j["employer"]) for j in ejobs):
            continue  # Release E: a test company has no public page (the Worker answers 404 too)
        rel = f"employers/{eslug}/index.html"
        write(rel, employer_profile_page(page, ejobs, profiles.get(name_norm(ejobs[0]["employer"]), ""), ed, today, len(jobs), rel))

    for rel, b in banner_pages(data.get("brand") or {}, ed_key).items():
        write(rel, banner_page(page, b, data, rel))

    # ---- evidence page (rendered after measuring; filled in by build())
    evidence[ed_key] = {"n_jobs": len(jobs), "n_emp": n_emp, "n_sal": n_sal, "n_sectors": sum(1 for s in data["sectors"] if s["n"]), "n_regions": len(top_regions),
                        "excluded": data.get("excluded") or [], "closed": len(data.get("closed") or []), "landings": len(built_landings)}

    # No per-edition 404: GitHub Pages and Cloudflare Pages only ever serve the
    # root 404.html (src/templates/404root.html), which is self-contained.


def profile_paragraphs(text: str) -> str:
    """Plain profile text -> escaped paragraphs (blank line = new paragraph, newline = <br>); pages.js profileParagraphs()."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", str(text or "")) if b.strip()]
    return "".join("<p>" + "<br>".join(esc(ln.strip()) for ln in b.split("\n")) + "</p>" for b in blocks)


def employer_profile_page(page: Any, ejobs: list[dict[str, Any]], profile: str, ed: dict[str, Any], today: date, n_all: int, rel: str) -> str:
    """E15: one employer's public page: name, company profile text (when known), its live roles (role cards)."""
    name = ejobs[0]["employer"]
    n = len(ejobs)
    about = f'<section class="emp-profile__about" aria-label="About {esc(name)}">{profile_paragraphs(profile)}</section>' if profile else ""
    return page("employer_profile", 3, "employers", f"{name} jobs | GreenJobs {ed['short']}",
                f"{name}: company profile and live green jobs on GreenJobs {ed['short']}.",
                {"emp_name": esc(name), "n": str(n), "n_label": "role" if n == 1 else "roles", "short": esc(ed["short"]), "profile": about,
                 "roles": "".join(role_card(j, "../../../", "../../jobs/", today, ed["currency"]) for j in ejobs), "n_all": str(n_all)},
                same_path=rel, switch_path="employers/index.html")


def banner_page(page: Any, b: dict[str, Any], data: dict[str, Any], rel: str) -> str:
    """A leaderboard's own page: the banner, its name, plain outside link(s) and a way to the jobs. Only what the banner
    data carries is shown. The GreenJobs social banner lists the board's social profiles (its tiles in the same data)."""
    ed_key, short, name = data["ed"], EDITIONS[data["ed"]]["short"], banner_name(b)
    if b.get("href_rule") == "social_profile":
        tiles = (((data["brand"].get("sites") or {}).get(ed_key) or {}).get("banners") or {}).get("featured") or []
        links = {t["href"]: f"GreenJobs on {t['alt']}" for t in tiles if t.get("href_rule") == "social_profile" and str(t.get("href")).startswith("https://")}
        links = links or {b["href"]: f"GreenJobs on {_host(b['href'])}"}
        lede = f"GreenJobs {short} on social media."
    else:
        away = banner_targets(b, ed_key, "")["away"]
        links = {away: f"Visit {_host(away)}"} if away.startswith("https://") else {}
        lede = f"Advertiser on GreenJobs {short}."
    employer = b.get("href_rule") == "employer_search"
    meta = (data["brand"].get("files") or {}).get(f"assets/banners/{b['file']}") or {}
    return page("banner_page", 3, "", f"{name} | GreenJobs {short}", f"{name}. {lede}",
                {"name": esc(name), "lede": esc(lede), "file": esc(b["file"]), "alt": esc(f"{name} banner"),
                 "w": str(int(b.get("w") or meta.get("w") or 0)), "h": str(int(b.get("h") or meta.get("h") or 0)),
                 "links": "".join(f'<li><a href="{esc(u)}" rel="noopener" style="display:inline-block;padding:10px 0">{esc(label)}</a></li>' for u, label in links.items()),
                 "jobs_href": f"../../jobs/index.html{'?q=' + quote(str(b['alt'])) if employer else ''}",
                 "jobs_label": "Search this employer’s jobs" if employer else "See all live jobs"},
                same_path=rel, switch_path="" if rel in (data.get("paired_paths") or {}) else "index.html")


def render_evidence(out: Path, src: Path, data_by_ed: dict[str, dict[str, Any]], tests: tuple[int, int] | None, today: date) -> dict[str, str]:
    """Before/after rows from perf_<ed>.json (scraped by the research worker)
    and the built site's own measured bytes. Nothing here is typed by hand."""
    rows: dict[str, str] = {}
    css = sorted((out / "css").glob("*.css"))
    js = sorted((out / "js").glob("*.js"))
    css_raw = sum(_measure(p)[0] for p in css)
    js_raw = sum(_measure(p)[0] for p in js)
    js_gz = sum(_measure(p)[1] for p in js)
    css_gz = sum(_measure(p)[1] for p in css)
    for ed_key, data in data_by_ed.items():
        perf_path = src / "data" / f"perf_{ed_key}.json"
        perf = json.loads(perf_path.read_text(encoding="utf-8")) if perf_path.exists() else {}
        home = out / ed_key / "index.html"
        home_raw, home_gz = _measure(home)
        home_html = home.read_text(encoding="utf-8")
        local_refs = len(set(re.findall(r'(?:href|src)="([^"#?]+\.(?:css|js|woff2|png|jpg|jpeg|gif|svg|webp|json))', home_html)))
        third = len(re.findall(r'<(?:link|script|img|iframe|source)\b[^>]*(?:href|src)="(?:https?:)?//', home_html))
        before_html = perf.get("html_bytes")
        before_req = perf.get("total_requests_estimate")
        before_scripts = perf.get("script_tags_external")
        stack_before = ", ".join(x for x in [f"jQuery {perf['jquery']}" if perf.get("jquery") else "", "Bootstrap 3" if perf.get("bootstrap") else "", "html5shiv" if perf.get("html5shiv") else "", "vendor CDN" if perf.get("platform_cdn") else ""] if x) or "not measured"

        def cell(v: Any, unit: str = "") -> str:
            return f"{v:,}{unit}" if isinstance(v, (int, float)) else "not measured"
        rows[ed_key] = (
            f"<tr><td>Home page HTML</td><td class=\"n\">{cell(before_html, ' B')}</td><td class=\"n good\">{home_raw:,} B ({home_gz:,} B gzipped)</td></tr>"
            f"<tr><td>Requests on the home page <small class=\"muted\">estimated (live) / measured (demo)</small></td><td class=\"n\">{cell(before_req)} (estimated)</td><td class=\"n good\">{local_refs + 1} measured, all first-party</td></tr>"
            f"<tr><td>External script tags</td><td class=\"n\">{cell(before_scripts)}</td><td class=\"n good\">{len(js)} own files, {js_raw / 1024:.1f} KB ({js_gz / 1024:.1f} KB gzipped)</td></tr>"
            f"<tr><td>Third-party requests</td><td class=\"n\">{'yes (analytics, CDN fonts/scripts)' if perf.get('ga4') or perf.get('platform_cdn') else 'not measured'}</td><td class=\"n good\">{third}</td></tr>"
            f"<tr><td>Stylesheet</td><td class=\"n\">{len(perf.get('stylesheets') or []) or 'not measured'} files</td><td class=\"n good\">1 file, {css_raw / 1024:.1f} KB ({css_gz / 1024:.1f} KB gzipped)</td></tr>"
            f"<tr><td>Front-end stack</td><td>{esc(stack_before)}</td><td class=\"good\">Vanilla ES2020, no framework, no build-time packages</td></tr>"
            f"<tr><td>Pages rendered</td><td>server-side, per request</td><td class=\"good\">{len(list((out / ed_key).rglob('*.html')))} static pages, {len(data['jobs'])} of them job pages</td></tr>"
            + excluded_row(data)
        )
        rows[ed_key + "_score"] = scoreboard(before_html, home_raw, before_req, local_refs + 1, before_scripts, len(js), len(data["jobs"]))
        rows[ed_key + "_waterfall"] = waterfall(perf, home_html)
    rows["tests"] = f"{tests[0]} passing, {tests[1]} failing" if tests else "not run (node unavailable)"
    rows["built"] = today.isoformat()
    rows["css_kb"] = f"{css_raw / 1024:.1f}"
    rows["js_kb"] = f"{js_raw / 1024:.1f}"
    return rows


def excluded_row(data: dict[str, Any]) -> str:
    """Evidence-table row for the edition inclusion rule (B5): what each board
    leaves off. UK: how many scraped roles were kept off greenjobs.co.uk and
    why. IE: nothing is excluded (Keith: "allow users to exclude UK
    opportunities"); UK-only roles are shown with a UK label, sterling figures
    restored from the greenjobs.co.uk twin, and the hide toggle."""
    ex = data.get("excluded") or []
    ed_key = data["ed"]
    ed = EDITIONS[ed_key]
    if ed_key == "ie":
        uk_only = sum(1 for j in data["jobs"] if j["loc_class"] == "uk")
        fixed = len(data.get("corrected") or [])
        return (f"<tr><td>Roles outside {esc(ed['name'])} <small class=\"muted\">Keith: retain the advertised currency, label UK / Ireland / remote / cross-border, let users exclude UK opportunities</small></td>"
                f"<td class=\"n\">shown, unlabelled, sterling relabelled as euros</td>"
                f"<td class=\"n good\">0 roles excluded; {uk_only} UK-only role{'' if uk_only == 1 else 's'} shown with a UK label and the \"Hide UK/abroad-only roles\" toggle; "
                f"{fixed} of them carry the sterling figures from the greenjobs.co.uk listing (the rest keep the scraped figures)</td></tr>")
    by = Counter(x["loc_class"] for x in ex)
    detail = ", ".join(f"{n} {LOC_LABEL.get(k, k)}" for k, n in by.most_common()) or "none"
    titles = "; ".join(f"{esc(x['title'])} ({esc(x['location'])})" for x in ex[:6])
    single = by.get("ie", 0)
    headline = f"{single} Ireland-only role{'' if single == 1 else 's'} kept off {EDITION_HOST[ed_key]}" + (f", {by['intl']} international" if by.get("intl") else "")
    return (f"<tr><td>Roles excluded by the UK inclusion rule <small class=\"muted\">shown only if located in the UK or NI, fully remote, or advertised for Ireland and the UK</small></td>"
            f"<td class=\"n\">{len(data['jobs']) + len(ex)} listed, all counted</td><td class=\"n good\">{esc(headline)}: {len(ex)} excluded ({detail}){'; ' + titles if titles else ''}{'…' if len(ex) > 6 else ''}</td></tr>")


def scoreboard(before_html: Any, after_html: int, before_req: Any, after_req: int, before_scripts: Any, after_scripts: int, n_jobs: int) -> str:
    """Count-up tiles; a live-site figure that was not measured is shown as such, never invented."""
    def tile(label: str, before: Any, after: int, unit: str = "") -> str:
        b = f'<b class="num" data-count="{before}">{before:,}</b>{unit}' if isinstance(before, (int, float)) else '<span class="muted">not measured</span>'
        return (f'<div class="score__t"><span class="score__l">{label}</span><span class="score__v">{b}</span>'
                f'<span class="score__v score__v--after"><b class="num" data-count="{after}">{after:,}</b>{unit}</span></div>')
    return (tile("Home page HTML, bytes", before_html, after_html) + tile("Requests on the home page", before_req, after_req)
            + tile("Script files", before_scripts, after_scripts) + tile("Job pages with structured data", 0, n_jobs))


def waterfall(perf: dict[str, Any], home_html: str) -> str:
    """Two stacked bars from measured counts: the live home page's requests
    by type (from its HTML, an estimate) and this demo's first-party requests
    by type (counted in the built page). Same scale, no screenshots."""
    live = [("scripts", len(perf.get("scripts") or [])), ("stylesheets", len(perf.get("stylesheets") or [])), ("images", int(perf.get("img_tags") or 0))]
    total = int(perf.get("total_requests_estimate") or 0)
    counted = sum(n for _, n in live)
    other = max(0, total - counted)
    live.append(("other", other))
    total = max(total, counted)
    refs = set(re.findall(r'(?:href|src)="([^"#?]+\.(?:css|js|woff2|png|jpg|jpeg|gif|svg|webp|json|webmanifest))', home_html))
    demo = [("scripts", sum(1 for r in refs if r.endswith(".js"))), ("stylesheets", sum(1 for r in refs if r.endswith(".css"))),
            ("images", sum(1 for r in refs if re.search(r"\.(png|jpe?g|gif|svg|webp)$", r) and "favicon" not in r)),
            ("other", 1 + sum(1 for r in refs if re.search(r"\.(woff2|json|webmanifest)$", r) or "favicon" in r))]
    mx = max(total, sum(n for _, n in demo), 1)

    def bar(label: str, parts: list[tuple[str, int]], note: str) -> str:
        tot = sum(n for _, n in parts)
        segs = "".join(f'<i class="wf__s wf__s--{k}" style="--w:{100 * n / mx:.2f}%" title="{k}: {n}"></i>' for k, n in parts if n)
        legend = ", ".join(f"{n} {k}" for k, n in parts if n)
        return (f'<div class="wf__row"><span class="wf__l">{label}</span><span class="wf__bar" role="img" aria-label="{label}: {tot} requests ({legend})">{segs}</span>'
                f'<b class="wf__n num" data-count="{tot}">{tot}</b></div><p class="wf__note">{legend}. {note}</p>')
    if not total:
        return '<p class="muted">Live-site request counts were not measured for this edition.</p>'
    return ('<div class="wf">' + bar("Live site", live, "Tags counted in the page's HTML on 2026-09-22, not a network trace: the table's request estimate is lower because repeated images are fetched once. \"Other\" is fonts, XHR and tracking where the estimate exceeds the tag count.")
            + bar("This demo", demo, "Counted in the built home page: every request is first-party; logos load lazily and are not in this count.") + "</div>")


# ------------------------------------------------------------------ build plumbing

# B5.4.1 (S1): the old `re.sub(r"/\*.*?\*/", "", text)` opened a "block comment" at the `/*` of `/api/*` written
# inside a `//` comment in live.js and deleted init() down to the next `*/`, so the built page never called
# /api/stats. strip_comments() scans strings, template literals, regex literals and line comments, so only real
# `/* ... */` comments are removed.
_REGEX_PREV_WORDS = frozenset(
    {
        "return",
        "typeof",
        "instanceof",
        "in",
        "of",
        "new",
        "delete",
        "void",
        "throw",
        "case",
        "do",
        "else",
        "yield",
        "await",
    }
)


def _regex_allowed(out: list[str]) -> bool:
    """True when a '/' here starts a regex literal rather than a division, judged from the code emitted so far."""
    tail = "".join(out[-64:]).rstrip()
    if not tail:
        return True
    ch = tail[-1]
    if ch.isalnum() or ch in "_$":
        m = re.search(r"[A-Za-z0-9_$]+$", tail)
        return bool(m) and m.group(0) in _REGEX_PREV_WORDS
    return ch not in ")]}\"'`"


def strip_comments(text: str, css: bool = False) -> tuple[str, set[int]]:
    """Remove real block comments only (never inside a string, template, regex or // comment). In JS a block
    comment becomes one space, or a newline when it spanned lines (ASI unchanged); in CSS it becomes nothing.
    // comments are kept here (publish_text drops whole-line ones). Returns (text, protected) where protected holds
    the 0-based output line numbers that begin inside a multi-line template literal (kept verbatim).
    """
    out: list[str] = []
    protected: set[int] = set()
    newlines = 0
    i, n = 0, len(text)
    braces: list[int] = (
        []
    )  # open-brace depth inside each active ${ ... } of a template literal

    def push(s: str, in_template: bool = False) -> None:
        nonlocal newlines
        out.append(s)
        for _ in range(s.count("\n")):
            newlines += 1
            if in_template:
                protected.add(newlines)

    def template(i: int) -> int:
        while i < n:
            c = text[i]
            if c == "\\":
                push(text[i : i + 2], True)
                i += 2
            elif c == "`":
                push(c)
                return i + 1
            elif c == "$" and text[i + 1 : i + 2] == "{":
                push("${")
                braces.append(0)
                return i + 2
            else:
                push(c, True)
                i += 1
        return i

    while i < n:
        c, nxt = text[i], text[i + 1 : i + 2]
        if c == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            end = n if end < 0 else end + 2
            if not css:
                push("\n" if "\n" in text[i:end] else " ")
            i = end
        elif not css and c == "/" and nxt == "/":
            end = text.find("\n", i)
            end = n if end < 0 else end
            push(text[i:end])
            i = end
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] not in (c, "\n"):
                j += 2 if text[j] == "\\" else 1
            push(text[i : j + 1])
            i = j + 1
        elif not css and c == "`":
            push(c)
            i = template(i + 1)
        elif not css and c == "/" and _regex_allowed(out):
            j, in_class = i + 1, False
            while j < n and text[j] != "\n":
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "[":
                    in_class = True
                elif text[j] == "]":
                    in_class = False
                elif text[j] == "/" and not in_class:
                    break
                j += 1
            push(text[i : j + 1])
            i = j + 1
        elif not css and braces and c == "}" and braces[-1] == 0:
            braces.pop()
            push(c)
            i = template(i + 1)
        else:
            if not css and braces and c in "{}":
                braces[-1] += 1 if c == "{" else -1
            push(c)
            i += 1
    return "".join(out), protected


def publish_text(text: str, css: bool = False) -> str:
    """Strip real block comments, whole-line // comments and indentation from CSS/JS (a line inside a multi-line
    template literal stays verbatim); CSS also loses the line breaks after '{', '}', ';' and ',' (no meaning there).
    """
    out, protected = strip_comments(text, css=css)
    kept = []
    for k, line in enumerate(out.split("\n")):
        if k in protected:
            kept.append(line)
            continue
        if (
            k + 1
        ) in protected:  # this line's newline sits inside a template literal: keep the line and its tail
            kept.append(line.lstrip())
            continue
        bare = line.strip()
        if not bare or bare.startswith("//"):
            continue
        kept.append(bare)
    joined = "\n".join(kept) + "\n"
    return re.sub(r"(?<=[{};,])\n", "", joined) if css else joined


def run_node_tests(src: Path) -> tuple[int, int] | None:
    test = src / "js" / "lib.test.js"
    if not test.exists():
        return None
    try:
        # A build started from inside `node --test` (tests/greenjobs_redesign/dashboard_dom.test.mjs) inherits
        # NODE_TEST_CONTEXT, which turns this child runner into a reporter-less subtest and its counts unreadable.
        child_env = {k: v for k, v in os.environ.items() if k != "NODE_TEST_CONTEXT"}
        proc = subprocess.run(["node", "--test", "lib.test.js"], cwd=str(src / "js"), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=180, env=child_env)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"      node tests not run: {type(exc).__name__}: {exc}")
        return None
    passed = failed = 0
    for line in proc.stdout.splitlines():
        if line.startswith("# pass "):
            passed = int(line.split()[-1])
        elif line.startswith("# fail "):
            failed = int(line.split()[-1])
    if proc.returncode != 0 and failed == 0:
        failed = 1
    if passed == 0 and failed == 0:
        failed = 1
    return passed, failed


def check_built_js(site: Path) -> list[str]:
    problems: list[str] = []
    for script in sorted((site / "js").glob("*.js")):
        try:
            proc = subprocess.run(["node", "--check", script.name], cwd=str(script.parent), capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            problems.append(f"{script.name}: node --check could not run: {type(exc).__name__}: {exc}")
            continue
        if proc.returncode != 0:
            problems.append(f"{script.name} does not parse after the publish pass: {proc.stderr.strip()[:200]}")
        if "'use strict'" not in script.read_text(encoding="utf-8")[:200]:
            problems.append(f"{script.name} does not start with 'use strict'")
    return problems


def site_tree_sha(site: Path) -> str:
    """sha256 over every file in the site tree (path + bytes), markers and
    screenshot scratch excluded, so deploy_cloudflare.sh can prove the
    validated tree is the one it ships."""
    import hashlib
    h = hashlib.sha256()
    for p in sorted(site.rglob("*")):
        if not p.is_file() or p.name in (MARKER, OK_MARKER) or p.name.startswith("_shot-"):
            continue
        h.update(p.relative_to(site).as_posix().encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def guard_output(src: Path, out: Path) -> str:
    repo = Path(__file__).resolve().parents[3]
    allowed = [repo / "deliverables", repo / ".tmp"]
    scratch = os.environ.get("CLAUDE_SCRATCHPAD")
    if scratch:
        allowed.append(Path(scratch).resolve())
    if not any(_within(out, base) for base in allowed):
        return f"--out {out} is outside the build areas ({', '.join(str(b) for b in allowed)}); refusing to delete it"
    if out == src or _within(src, out) or _within(out, src):
        return f"--out {out} overlaps --src {src}; refusing to delete it"
    if out.parent == out:
        return f"--out {out} is a filesystem root; refusing to delete it"
    if out.exists():
        if not out.is_dir():
            return f"--out {out} exists and is not a directory"
        if not (out / MARKER).exists() and any(out.iterdir()):
            return (f"--out {out} is not empty and was not created by this build (no {MARKER} marker); refusing to delete it. "
                    f"Remove it manually or create an empty {MARKER} file in it, then re-run.")
    return ""


def _within(child: Path, parent: Path) -> bool:
    try:
        return child.resolve().is_relative_to(parent.resolve())
    except (OSError, ValueError):
        return False


def load_templates(src: Path) -> dict[str, str]:
    return {p.stem: p.read_text(encoding="utf-8") for p in (src / "templates").glob("*.html")}


def dataset_ref(data_dir: Path) -> str:
    """A --data-dir as the dataset record stores it: repo-relative when inside the repo (portable), else absolute."""
    repo = Path(__file__).resolve().parents[3]
    d = data_dir.resolve()
    return str(d.relative_to(repo)) if d.is_relative_to(repo) else str(d)


def demo_note() -> str:
    """The footer's demo disclaimer: on the redesign demo only, never on a client board (eye review r2 m1)."""
    return "" if BOARD_BUILD else ". Demo redesign, not the live site."


def build(src: Path, out: Path, *, editions: list[str], fixture: Path | None = None, site_base: str = "", today: date | None = None,
          board_site: str | None = None, robots_index: bool = False, analytics: str = "off", data_dir: Path | None = None,
          stats: dict[str, dict[str, Any]] | None = None, moved_notice: bool = False, build_id: str = "") -> int:
    global BOARD_BUILD, MOVED_NOTICE
    BOARD_BUILD = bool(board_site)  # eye review r2 m1/N6: a client board build is not the demo
    if not src.is_dir():
        print(f"FAIL  source directory not found: {src}", file=sys.stderr)
        return 2
    refusal = guard_output(src, out)
    if refusal:
        print(f"FAIL  {refusal}", file=sys.stderr)
        return 2
    (out / OK_MARKER).unlink(missing_ok=True)  # a failed build must never leave a deployable marker behind
    config = json.loads((src / "config.json").read_text(encoding="utf-8")) if (src / "config.json").exists() else {}
    site_base = (site_base or str(config.get("site_base") or "")).rstrip("/") + "/" if (site_base or config.get("site_base")) else ""
    MOVED_NOTICE = bool(moved_notice) or config.get("moved_notice") is True  # default OFF (client approves the wording first)
    tpl = load_templates(src)
    ga = load_analytics(src, analytics)
    brief = read_brief(src)
    logos_dir = src / "assets" / "logos"
    for key, name in (("bcorp_size", "b-corp-logo.svg"),):
        if (logos_dir / name).is_file():
            brief[key] = image_size(logos_dir / name)

    data_by_ed: dict[str, dict[str, Any]] = {}
    for ed_key in editions:
        path = fixture if fixture else (data_dir or src / "data") / f"{ed_key}.json"
        if not path.exists():
            print(f"FAIL  dataset missing: {path}", file=sys.stderr)
            return 2
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("test_data") and (robots_index or analytics == "production"):
            # staging_seed.py flags re-based September jobs as test data: they never reach a production build
            print(f"FAIL  {path} is flagged test_data (staging seed only); refusing a production build", file=sys.stderr)
            return 2
        if board_site and raw.get("live_source") != LIVE_SOURCE:
            # rule A (operator 4 Dec): a board build takes jobs only from the live D1 set, never the snapshot
            print(f"FAIL  {path} is not the live D1 dataset (live_source={raw.get('live_source')!r}); a board build "
                  "(--board-site) needs release.py's live dataset (--data-dir), never the snapshot", file=sys.stderr)
            return 2
        if raw.get("live_source") == LIVE_SOURCE:
            floor = live_floor_problem(ed_key, len(raw.get("jobs") or []), (stats or {}).get(ed_key))
            if floor:
                print(f"FAIL  {floor}", file=sys.stderr)
                return 2
        today = build_today(raw, today)  # first dataset's fetched date unless --today was given
        data = normalise(raw, ed_key, src, logos_dir, today, data_dir)
        problems = check_dataset(data)
        if problems:
            print(f"FAIL  {ed_key}.json has {len(problems)} problem(s):", file=sys.stderr)
            for line in problems:
                print(f"  - {line}", file=sys.stderr)
            return 2
        data["analytics"] = ga
        data_by_ed[ed_key] = data
        unresolved = sum(1 for j in data["jobs"] if not any(r in data["region_table"]["regions"] for r in j["regions"]))
        off_map = ", ".join(f"{r['name']} {r['n']}" for r in data["regions"] if not r["on_map"])
        print(f"…  {ed_key}: {len(data['jobs'])} jobs, {sum(1 for s in data['sectors'] if s['n'])} sectors live, {unresolved} jobs off-map ({off_map}), {len(data['excluded'])} excluded by the edition rule, {len(data.get('corrected') or [])} sterling salaries restored from greenjobs.co.uk, {len(data['closed'])} closed before {today}")
    assert today is not None
    # hreflang pairs: only paths built in both editions (landing slugs differ per edition)
    paths_by_ed = {k: PAIRED_PATHS | {f"{spec['slug']}/index.html" for spec, _ in landing_pages(d)} | set(banner_pages(d.get("brand") or {}, k)) for k, d in data_by_ed.items()}
    paired = paired_paths(paths_by_ed)
    for k, d in data_by_ed.items():
        d["paired_paths"] = paired.get(k, {})

    # ---- copy the static tree
    if out.exists():
        shutil.rmtree(out)  # also drops any stale OK_MARKER: nothing is deployable until validate passes again
    out.mkdir(parents=True)
    (out / MARKER).write_text("generated by build_site.py\n", encoding="utf-8")
    for name in ("css", "js"):
        shutil.copytree(src / name, out / name, ignore=shutil.ignore_patterns("*.test.js", "__pycache__"))
        for path in (out / name).glob("*"):
            if path.suffix in (".css", ".js"):
                path.write_text(publish_text(path.read_text(encoding="utf-8"), css=path.suffix == ".css"), encoding="utf-8")
    (out / "assets").mkdir()
    for sub in ("fonts",):
        shutil.copytree(src / "assets" / sub, out / "assets" / sub)
    for f in (src / "assets").glob("*.*"):
        shutil.copy2(f, out / "assets" / f.name)
    hero_src = src / HERO_DIR
    if hero_src.is_dir():
        used = {name for ed_key in ("ie", "uk") for name in hero_files(src, ed_key).values()}
        if used:
            (out / HERO_DIR).mkdir(parents=True, exist_ok=True)
            for name in sorted(used):
                shutil.copy2(hero_src / name, out / HERO_DIR / name)
    used_logos = {
        j["logo"] for d in data_by_ed.values() for j in d["jobs"] if j["logo"]
    } | {e["logo"] for d in data_by_ed.values() for e in d["employers"] if e["logo"]}
    # every file the shared logo maps list ships: the Worker renders D1 jobs the static build may not carry (R5-1)
    used_logos |= {
        f for ed_key in ("ie", "uk") for f in logo_maps(src, ed_key, logos_dir)["dims"]
    }
    used_logos |= {
        n
        for k, n in (
            ("bcorp_size", "b-corp-logo.svg"),
        )
        if brief.get(k)
    }
    # GAP 4/5: every logo and banner captured from the live boards ships, because the Worker renders D1 jobs
    # (which the static snapshot may not carry) with these files (render/brand.js); a listed file that is missing
    # or whose bytes changed fails the build loudly (the manifest's sha256).
    brand_files = load_brand(src).get("files") or {}
    for rel, meta in sorted(brand_files.items()):
        p = src / rel
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != meta.get(
            "sha256"
        ):
            raise SystemExit(
                f"FAIL  {rel}: missing or not the file captured from {meta.get('source')} (re-run capture_live_brand.py)"
            )
        if rel.startswith("assets/logos/") and "/" not in rel[len("assets/logos/") :]:
            used_logos.add(rel[len("assets/logos/") :])
    (out / "assets" / "logos").mkdir()
    for name in sorted(used_logos):
        shutil.copy2(logos_dir / name, out / "assets" / "logos" / name)
    # request 9: the eight specialist board logos the client supplied (content hash in each file name; main.js names them)
    if (src / "assets" / "boards").is_dir():
        shutil.copytree(src / "assets" / "boards", out / "assets" / "boards")
    banners = sorted(rel for rel in brand_files if rel.startswith("assets/banners/"))
    if banners:
        (out / "assets" / "banners").mkdir()
        for rel in banners:
            ship_banner(src / rel, out / rel)
    used_clients = {c["file"] for d in data_by_ed.values() for c in d.get("clients") or []}
    if used_clients:
        (out / "assets" / "logos" / "clients").mkdir()
        for name in sorted(used_clients):
            shutil.copy2(logos_dir / "clients" / name, out / "assets" / "logos" / "clients" / name)
    for static in ("robots.txt",):
        if (src / static).exists():
            shutil.copy2(src / static, out / static)
    if ga:  # production: list both editions' sitemaps (Disallow flips at the DNS cutover, a separate decision)
        extra = "".join(f"\nSitemap: {e['sitemap_origin']}/sitemap.xml\nSitemap: {e['sitemap_origin']}/sitemap-jobs.xml" for e in ga.values() if e["sitemap_origin"])
        with open(out / "robots.txt", "a", encoding="utf-8") as fh:
            fh.write(extra + "\n")
    if not ga:
        (out / "js" / "analytics.js").unlink(missing_ok=True)

    evidence: dict[str, Any] = {}
    for ed_key, data in data_by_ed.items():
        build_edition(data, src, out, tpl, brief, site_base, today, evidence)

    # ---- root chooser + 404 + manifest + sitemap
    tiles = []
    for ed_key in ("ie", "uk"):
        d = data_by_ed.get(ed_key)
        ed = EDITIONS[ed_key]
        n = len(d["jobs"]) if d else 0
        tiles.append(f'<a class="tile" href="{ed_key}/index.html" data-edswitch="{ed_key}" hreflang="{ed["lang"]}"><span class="flag" aria-hidden="true">'
                     + ('<i style="background:#169b62"></i><i style="background:#fff"></i><i style="background:#ff883e"></i>' if ed_key == "ie" else '<i style="background:#012169"></i><i style="background:#c8102e"></i><i style="background:#012169"></i>')
                     + f'</span><h2>GreenJobs {ed["short"]}</h2><p>{esc(ed["domain"])} — green roles across {esc(ed["name"])}, in {ed["sym"]}.</p><span class="n num">{n} live roles →</span></a>')
    # GAP O3: Google verifies the root homepage, so the chooser carries both editions' tags (deduped)
    root_verification = "".join(dict.fromkeys(re.findall(r"<meta [^>]*>", "".join(site_verification(d) for d in data_by_ed.values()))))
    chooser = render(tpl["chooser"], {"tiles": "".join(tiles), "year": str(today.year), "site_verification": root_verification, "demo_note": demo_note().replace(". Demo", " · Demo").rstrip(".")})
    (out / "index.html").write_text(chooser, encoding="utf-8")
    (out / "404.html").write_text(render(tpl["404root"], {"demo_note": demo_note()}), encoding="utf-8")
    manifest = {"name": "GreenJobs", "short_name": "GreenJobs", "start_url": "./index.html", "display": "standalone",
                "background_color": "#f6f0e6", "theme_color": "#f6f0e6", "icons": [{"src": "assets/favicon.svg", "sizes": "any", "type": "image/svg+xml"}]}
    (out / "manifest.webmanifest").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    if site_base:
        # F28: a board build (--board-site) is served on that board's own host, so its sitemaps list that board only
        sm_eds = {k: d for k, d in data_by_ed.items() if not board_site or k == board_site} or data_by_ed
        urls = "".join(f"<url><loc>{esc(site_base)}{ed_key}/{p}</loc></url>" for ed_key in sm_eds for p in PAGES_FOR_SITEMAP)
        urls += "".join(f"<url><loc>{esc(site_base)}{ed_key}/{slug}/index.html</loc></url>" for ed_key, d in sm_eds.items() for slug in d.get("landings") or [])
        urls += "".join(f"<url><loc>{esc(site_base)}{ed_key}/{rel}</loc></url>" for ed_key, d in sm_eds.items() for rel in banner_pages(d.get("brand") or {}, ed_key))
        jobs_urls = "".join(f"<url><loc>{esc(site_base)}{ed_key}/jobs/{j['href']}</loc></url>" for ed_key, d in sm_eds.items() for j in d["jobs"])
    else:
        urls = jobs_urls = ""
    (out / "sitemap-jobs.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{jobs_urls}</urlset>\n', encoding="utf-8")
    (out / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n', encoding="utf-8")

    # ---- evidence page last (it measures the files written above)
    tests = run_node_tests(src)
    if tests is None:
        print("FAIL  node tests could not run (node missing or lib.test.js absent); the build is not verified", file=sys.stderr)
        return 1
    if tests[1]:
        print(f"FAIL  {tests[1]} node test(s) failing", file=sys.stderr)
        return 1
    ev = render_evidence(out, src, data_by_ed, tests, today)
    for ed_key, data in ({} if BOARD_BUILD else data_by_ed).items():  # never shipped to a client board (eye review r2 N6)
        ctx = shell_ctx(data, 2, "for-keith", "For Keith — the evidence behind the GreenJobs redesign demo",
                        "What was measured, what was built, what comes next.", brief=brief, site_base=site_base, same_path="for-keith/index.html")
        e = evidence[ed_key]
        ctx["content"] = render(tpl["for-keith"], {**ctx, "rows": ev[ed_key], "tests": esc(ev["tests"]), "built": esc(ev["built"]), "css_kb": ev["css_kb"], "js_kb": ev["js_kb"],
                                                    "n_jobs": str(e["n_jobs"]), "n_emp": str(e["n_emp"]), "n_sal": str(e["n_sal"]), "n_sectors": str(e["n_sectors"]),
                                                    "n_regions": str(e["n_regions"]), "other_ed": EDITIONS[ed_key]["other"], "domain": esc(data["site"]),
                                                    "score": ev[ed_key + "_score"], "waterfall": ev[ed_key + "_waterfall"],
                                                    "css_budget": str(validate_site.CSS_BUDGET // 1024), "js_budget": str(validate_site.JS_BUDGET // 1024),
                                                    "n_regions_unit": EDITIONS[ed_key]["unit"], "changes": keith_changes(src)})
        (out / ed_key / "for-keith").mkdir(exist_ok=True)
        (out / ed_key / "for-keith" / "index.html").write_text(with_head_extra(render(tpl["_shell"], ctx), tpl["_shell"], ctx["head_extra"]), encoding="utf-8")

    # ---- validate
    if build_id:
        # served build marker (operator 4 Dec): release.py waits until the production domain serves THIS file's id
        # before the smoke runs, so an edge still serving the previous build is never mistaken for this one
        if not BUILD_ID_RE.fullmatch(build_id):
            print(f"FAIL  --build-id must match {BUILD_ID_RE.pattern}", file=sys.stderr)
            return 2
        (out / BUILD_ID_FILE).write_text(build_id + "\n", encoding="utf-8")
    print("…  validating")
    failures = check_built_js(out)
    # live-export Latest rows (rule A) link Worker-served job pages the static build need not contain
    worker_pages = sorted({f"{ed_key}/jobs/{slug_of(r.get('id') or '')}" for ed_key, rows in LATEST_JOBS.items() for r in rows})
    (out / WORKER_PAGES_FILE).unlink(missing_ok=True)
    if worker_pages:  # the deploy's own validate_site run (deploy_cloudflare.sh) reads the same list back
        (out / WORKER_PAGES_FILE).write_text(json.dumps(worker_pages) + "\n", encoding="utf-8")
    validate_site.WORKER_PAGES.clear()
    validate_site.WORKER_PAGES.update((out / rel).resolve() for rel in worker_pages)
    failures += validate_site.validate(out, {k: d["jobs"] for k, d in data_by_ed.items()}, data_by_ed, dashboard_kpis)
    if failures:
        print(f"FAIL  {len(failures)} validation problem(s):", file=sys.stderr)
        for line in failures[:80]:
            print(f"  - {line}", file=sys.stderr)
        return 1
    if stats:
        problems = apply_stats_overlay(out, {k: v for k, v in stats.items() if k in data_by_ed})
        if problems:
            print(f"FAIL  {len(problems)} --stats-json problem(s):", file=sys.stderr)
            for line in problems[:40]:
                print(f"  - {line}", file=sys.stderr)
            return 1
        print(f"…  figure slots written from /api/stats for {', '.join(sorted(k for k in stats if k in data_by_ed))}")
        # the record validate_site.py (deploy_cloudflare.sh) reads to check the overlaid dashboard; covered by the tree sha
        (out / STATS_OVERLAY).write_text(json.dumps({k: v for k, v in sorted(stats.items()) if k in data_by_ed}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    css = sum(p.stat().st_size for p in (out / "css").glob("*.css"))
    js = sum(p.stat().st_size for p in (out / "js").glob("*.js"))
    pages = len(list(out.rglob("*.html")))
    try:
        csp_extra = analytics_csp(src, ga)
        if API_BASE:
            csp_extra["connect-src"] = sorted(set(csp_extra.get("connect-src", [])) | {API_BASE})
            csp_extra["form-action"] = [API_BASE]  # the apply form posts to the Worker origin (no-JS fallback, eye r2 N1)
        write_pages_files(out, board_site, robots_index, site_base, csp_extra, template_script_bodies(src))  # B3 R2-01: template scripts only
    except (OSError, ValueError) as e:
        print(f"FAIL  Pages files (_redirects/_headers): {e}", file=sys.stderr)
        return 1
    if data_dir is not None:
        # staging seed builds: the deploy gate (validate_site.py) must check the pages against the SAME dataset and
        # date, not src/data; the file hashes pin it (a re-seed after the build fails the gate). Inside the tree sha.
        rec = {"data_dir": dataset_ref(data_dir), "today": today.isoformat() if today else None,
               "sha256": {k: hashlib.sha256((data_dir / f"{k}.json").read_bytes()).hexdigest() for k in sorted(data_by_ed)}}
        (out / DATASET_RECORD).write_text(json.dumps(rec, sort_keys=True) + "\n", encoding="utf-8")
    closed_left = closed_jobs_in_tree(out, today)
    if closed_left:  # rule A build-time assertion: the shipped tree holds no job closed before the build date
        print(f"FAIL  {len(closed_left)} closed job(s) in the built output (rule A): " + "; ".join(closed_left[:5]), file=sys.stderr)
        return 1
    (out / OK_MARKER).write_text(site_tree_sha(out) + "\n", encoding="utf-8")
    print("PASS  all checks green")
    print(f"      {sum(len(d['jobs']) for d in data_by_ed.values())} roles · {pages} pages · css {css / 1024:.1f} KB (budget {validate_site.CSS_BUDGET // 1024}) · js {js / 1024:.1f} KB (budget {validate_site.JS_BUDGET // 1024})")
    if tests:
        print(f"      node tests: {tests[0]} passed, {tests[1]} failed")
    print(f"      site: {out}")
    return 0


# ---------------------------------------------------------------- Pages: _redirects, _headers, robots (2026-11-20)
# One Pages project serves one board's domain (deploy/environments.json "pages"); the build is the same
# two-edition tree for both, so the legacy redirects are chosen per board (--board-site) and the indexing
# policy per environment (--robots-index / ROBOTS_INDEX=1: production only; staging stays noindex).
LIVE_API = False  # set by --live-api: the Worker answers /api/* on the board's own host (production routes)
BOARD_BUILD = False  # set by build(board_site=...): a client board (staging/production) has no demo note and no for-keith page
API_BASE = ""  # set by --api-base: the Worker's origin when it is NOT the board's host (staging: workers.dev); "" = same origin
API_BASE_RE = re.compile(r"^https://[a-z0-9.-]+$")
EDITION_ORIGINS: dict[str, str] = {}  # set by --edition-origin ED=URL: each edition's board origin ("https://host/")
GA_CSP_DIRECTIVES = ("script-src", "connect-src", "img-src")
# Google's documented GA4 endpoints (gtag.js loader + collection). Nothing wider: no wildcard, no *.google.com.
GA4_CSP_ORIGINS = frozenset(
    {
        "https://www.googletagmanager.com",
        "https://www.google-analytics.com",
        "https://region1.google-analytics.com",
        "https://analytics.google.com",
    }
)


def analytics_csp(src: Path, ga: dict[str, Any]) -> dict[str, list[str]]:
    """The exact GA4 hosts (analytics.json csp_hosts) for the _headers CSP, only for an analytics build. Each host
    must be one of GA4_CSP_ORIGINS; anything else fails the build (bounded gate)."""
    if not ga:
        return {}
    cfg = json.loads((src / "analytics.json").read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for d, hosts in (cfg.get("csp_hosts") or {}).items():
        if d not in GA_CSP_DIRECTIVES:
            raise ValueError(f"analytics.json csp_hosts: directive {d!r} not allowed")
        for h in hosts:
            if h not in GA4_CSP_ORIGINS:
                raise ValueError(f"analytics.json csp_hosts: {h!r} is not an exact GA4 origin")
        out[d] = sorted(set(hosts))
    return out


OPS_BULK_REDIRECTS = Path(__file__).resolve().parent / "ops" / "generated" / "bulk_redirects.json"
BOARD_APEX = {"ie": "greenjobs.ie", "uk": "greenjobs.co.uk"}
PAGES_MAX_REDIRECTS = 2000  # Cloudflare Pages static redirect ceiling (_redirects)
# Old search-results scripts whose live links carry a query (JobResults.asp?lstVicinity=Dublin, county lists on both
# live homepages). Pages _redirects matches the path only, so one path rule per spelling sends every such link to the
# board list (ops/redirects.py PAGES_PATH_ONLY, via "pages"); on production the Worker maps the query to ?loc= first.
PAGES_QUERY_PATHS = ("/JobResults.asp", "/jobresults.asp", "/jobboard/cands/JobResults.asp", "/jobboard/cands/jobresults.asp")
# Internal-only pages (the Keith pitch / evidence pages): demo builds only, never on a client board. Matched on the
# first one or two path segments ([ie|uk]/<name>/...). Cache fix 2026-11-21: a stale edge copy of /ie/for-keith/ kept
# answering 200 after the page left the deploy, so the board also answers 404 on these paths explicitly.
INTERNAL_PAGE_NAMES = ("for-keith", "pitch", "evidence", "internal")
# HTML must revalidate on every request at the browser AND the edge (no s-maxage): a deleted page, a closed job or a
# correction is live within one request, never after a week. No asset URL carries a content hash today (css/js/images
# are plain paths), so every asset gets the same revalidating policy (ETag 304s keep it cheap); long immutable
# caching is for hashed URLs only (IMMUTABLE_CACHE_CONTROL, unused until the build hashes them).
HTML_CACHE_CONTROL = "public, max-age=0, must-revalidate"
IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"


def internal_page_paths(out: Path) -> list[str]:
    """Files under `out` that sit on an internal-only path (for-keith, pitch, evidence, internal)."""
    pat = re.compile(rf"^(?:(?:ie|uk)/)?(?:{'|'.join(INTERNAL_PAGE_NAMES)})(?:/|$)")
    return sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and pat.match(p.relative_to(out).as_posix()))


def internal_page_rules() -> list[str]:
    """The internal paths (both editions and the bare root) the board must answer 404 for. Cloudflare Pages
    _redirects cannot emit a 404 (only 200/301/302/303/307/308) and 200 rewrites to a missing path broke the whole
    file on staging (2026-11-21: every legacy 301 went 404), so the 404 is the absence of the file, enforced
    by internal_page_paths() at build time and smoke-checked live; _redirects carries these as a comment."""
    return [f"{prefix}/{name}/" for name in INTERNAL_PAGE_NAMES for prefix in ("", "/ie", "/uk")]


def pages_redirect_rules(bulk: dict[str, Any], site: str, job_ids: set[str] | None = None,
                         query_paths: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """(old path, board path) pairs for one board from ops/redirects.py's Bulk Redirects list.

    The ops list is written for the production zone (targets drop the edition prefix: www.greenjobs.ie/jobs/);
    the Pages tree keeps it (/ie/jobs/), so a target gains /{site} unless it already has it. Sources with a
    query string are the Worker table's job (Pages matches paths only); other hosts (the sector domains) are
    zone rules, not this board's. Floor: at least one rule; ceiling: PAGES_MAX_REDIRECTS.
    job_ids: the job pages this board actually serves; a legacy job URL whose job is not among them goes to the
    board list instead (the ops rule "/jobs/<id>/ when live, else /jobs/"), never to a 404.
    query_paths: old script paths whose links carry a query (PAGES_QUERY_PATHS) -> the board list, one path rule each.
    """
    if site not in BOARD_APEX:
        raise ValueError(f"site must be ie|uk, got {site!r}")
    out: dict[str, str] = {}
    for item in bulk.get("items") or []:
        r = item.get("redirect") or {}
        host, _, rest = str(r.get("source_url") or "").partition("/")
        if host != BOARD_APEX[site] or r.get("subpath_matching"):
            continue
        old = "/" + rest
        if "?" in old or re.search(r"[\s#]", old):
            continue
        t = urlsplit(str(r.get("target_url") or ""))
        if t.scheme != "https" or not t.path.startswith("/"):
            continue
        path = t.path if t.path == f"/{site}" or t.path.startswith(f"/{site}/") else f"/{site}{t.path}"
        jm = re.fullmatch(rf"/{site}/jobs/([A-Za-z0-9_-]+)/", path)
        if jm and job_ids is not None and jm.group(1) not in job_ids:
            path = f"/{site}/jobs/"
        target = path + (f"?{t.query}" if t.query else "")
        if target != old:
            out.setdefault(old, target)
    for old in query_paths:
        out.setdefault(old, f"/{site}/jobs/")
    rules = sorted(out.items())
    if not rules or len(rules) > PAGES_MAX_REDIRECTS:
        raise ValueError(f"{site}: {len(rules)} Pages redirect rules (floor 1, ceiling {PAGES_MAX_REDIRECTS})")
    return rules


# B4 (3 Dec): the old Strategies staff admin bookmarks (/jobboard/admin/..., any page) land on the new staff console;
# a Pages splat, after the exact rules (Pages applies the first match). /admin/ is the Worker's route (Access).
STAFF_ADMIN_REDIRECTS = (("/jobboard/admin", "/admin/"), ("/jobboard/admin/*", "/admin/"))


_SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S | re.I)


def _executable(attrs: str) -> bool:
    return not (
        re.search(r"\bsrc\s*=", attrs, re.I)
        or re.search(r"type\s*=\s*[\"']?application/(ld\+)?json", attrs, re.I)
    )


def template_script_bodies(src: Path) -> set[str]:
    """B3 R2-01: the inline executable scripts the page templates themselves carry (the only ones the CSP may allow)."""
    return {
        body
        for text in load_templates(src).values()
        for attrs, body in _SCRIPT_RE.findall(text)
        if _executable(attrs)
    }


def inline_script_hashes(out: Path, allowed: set[str] | None = None) -> list[str]:
    """CSP 'sha256-...' sources for the inline executable <script>s in the built pages (JSON-LD is data, not code).
    allowed (the build passes template_script_bodies): only those bodies are hashed, so a script that reached a page
    through content is never allowed to run. None = every inline script (unit tests of the header shape).
    """
    found: set[str] = set()
    for page in out.rglob("*.html"):
        for attrs, body in _SCRIPT_RE.findall(page.read_text(encoding="utf-8")):
            if not _executable(attrs) or (allowed is not None and body not in allowed):
                continue
            found.add(
                "'sha256-"
                + base64.b64encode(
                    hashlib.sha256(body.encode("utf-8")).digest()
                ).decode("ascii")
                + "'"
            )
    return sorted(found)


def pages_headers(
    out: Path,
    robots_index: bool,
    extra: dict[str, list[str]] | None = None,
    allowed_scripts: set[str] | None = None,
) -> str:
    """The Pages _headers file: security headers on every path, noindex unless this build is the indexed one.
    extra: {directive: [origin, ...]} appended to script-src / connect-src / img-src (GA4 hosts in an analytics
    build; the Worker origin when the API is on another host). Nothing else is ever widened."""
    ex = extra or {}
    add = lambda d: "".join(" " + h for h in ex.get(d, []))  # noqa: E731
    csp = "; ".join([
        "default-src 'self'", "script-src 'self'" + add("script-src") + " " + " ".join(inline_script_hashes(out, allowed_scripts)), "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:" + add("img-src"), "font-src 'self'", "media-src 'self'", "connect-src 'self'" + add("connect-src"), "manifest-src 'self'",
        "form-action 'self'" + add("form-action"), "frame-ancestors 'none'", "base-uri 'self'", "object-src 'none'", "upgrade-insecure-requests",
    ])
    lines = ["/*", f"  Cache-Control: {HTML_CACHE_CONTROL}", f"  Content-Security-Policy: {csp}", "  Strict-Transport-Security: max-age=31536000; includeSubDomains",
             "  X-Content-Type-Options: nosniff", "  X-Frame-Options: DENY", "  Referrer-Policy: strict-origin-when-cross-origin",
             "  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()"]
    if not robots_index:
        lines.append("  X-Robots-Tag: noindex, nofollow")
    return "\n".join(lines) + "\n"


def apply_robots_policy(out: Path, robots_index: bool, site_base: str) -> None:
    """Indexed build: pages say index,follow and robots.txt allows crawling + names the sitemaps. Otherwise
    the validated noindex tree is left exactly as validate_site checked it."""
    if not robots_index:
        return
    for page in out.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        new = re.sub(r'<meta name="robots" content="noindex,nofollow">', '<meta name="robots" content="index,follow">', text)
        if new != text:
            page.write_text(new, encoding="utf-8")
    robots = "User-agent: *\nAllow: /\n"
    if site_base:
        robots += f"Sitemap: {site_base}sitemap.xml\nSitemap: {site_base}sitemap-jobs.xml\n"
    (out / "robots.txt").write_text(robots, encoding="utf-8")


def write_pages_files(out: Path, board_site: str | None, robots_index: bool, site_base: str, csp_extra: dict[str, list[str]] | None = None,
                      allowed_scripts: set[str] | None = None) -> None:
    """_redirects (when the build is for one board's domain) and _headers, after validation."""
    apply_robots_policy(out, robots_index, site_base)
    if board_site:
        leaked = internal_page_paths(out)
        if leaked:  # build-time assertion: an internal page never ships to a client board
            raise ValueError(f"internal page(s) in the board output: {', '.join(leaked[:5])}")
        bulk = json.loads(OPS_BULK_REDIRECTS.read_text(encoding="utf-8"))
        jobs_json = out / board_site / "data" / "jobs.json"
        ids = {str(j["id"]) for j in json.loads(jobs_json.read_text(encoding="utf-8")).get("jobs", [])} if jobs_json.exists() else None
        rules = pages_redirect_rules(bulk, board_site, ids, PAGES_QUERY_PATHS)
        (out / "_redirects").write_text(
            f"# generated by build_site.py from ops/generated/bulk_redirects.json ({board_site}); {len(rules)} rules\n"
            + "# internal-only paths (no file ships; Pages answers 404): " + " ".join(internal_page_rules()) + "\n"
            + "".join(f"{old} {new} 301\n" for old, new in rules)
            + "".join(f"{old} {new} 301\n" for old, new in STAFF_ADMIN_REDIRECTS), encoding="utf-8")
    (out / "_headers").write_text(pages_headers(out, robots_index, csp_extra, allowed_scripts), encoding="utf-8")


def main() -> int:
    here = Path(__file__).resolve().parents[3] / "deliverables" / PROJECT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--src", type=Path, default=here / "src")
    parser.add_argument("--out", type=Path, default=here / "site")
    parser.add_argument("--edition", choices=["ie", "uk", "both"], default="both",
                        help="a single edition renders a partial site (cross-edition links dangle); ship 'both'")
    parser.add_argument("--data-fixture", type=Path, default=None, help="tests only: render this JSON as every edition")
    parser.add_argument("--data-dir", type=Path, default=None,
                        help="read {ie,uk}.json from this directory instead of <src>/data (staging: the staging_seed.py "
                             "output, so the static fallback equals the seeded D1 live set; pass --today with it)")
    parser.add_argument("--site-base", default="", help="absolute base URL for sitemap/canonical (overrides config.json)")
    parser.add_argument("--today", type=date.fromisoformat, default=None, help="build date YYYY-MM-DD (default: the dataset's fetched date); closed roles are dropped relative to it")
    parser.add_argument("--moved-notice", action="store_true",
                        help="show the site-wide 'GreenJobs has a new website' sign-in notice (default off; or config.json moved_notice: true)")
    parser.add_argument("--live-api", action="store_true",
                        help="the platform Worker serves /api/* on the board host: pages refresh figures from /api/stats")
    parser.add_argument("--api-base", default="",
                        help="the platform Worker's https origin when it is not the board's own host (staging): live data, sign-ups")
    parser.add_argument("--board-site", choices=["ie", "uk"], default=None,
                        help="the board domain this build is deployed to: writes its legacy-URL _redirects")
    parser.add_argument("--robots-index", action="store_true", default=os.environ.get("ROBOTS_INDEX") == "1",
                        help="production only: pages index,follow and robots.txt allows crawling (default: noindex; env ROBOTS_INDEX=1)")
    parser.add_argument("--analytics", choices=["off", "production"], default=os.environ.get("GJ_ANALYTICS", "off"), help="production: GA4 tag + Search Console meta + robots sitemaps (default off = staging)")
    parser.add_argument("--edition-origin", action="append", default=[], metavar="ED=URL",
                        help="an edition's board origin (release.py: environments.json board_urls); the IE/UK switch and "
                             "that edition's canonical go there")
    parser.add_argument("--build-id", default="", help="served build marker written to /gj-build.txt (release.py)")
    parser.add_argument("--latest-json", action="append", default=[], metavar="ED=PATH",
                        help="an edition's GET /api/jobs?site=ED&limit=8 body (release.py): the home Latest roles are those live jobs")
    parser.add_argument("--stats-json", action="append", default=[], metavar="ED=PATH",
                        help="an edition's GET /api/stats body (release.py, staging): the data-stat figure slots carry its values")
    args = parser.parse_args()
    stats: dict[str, dict[str, Any]] = {}
    for item in args.stats_json:
        ed_key, _, path = item.partition("=")
        if ed_key not in ("ie", "uk") or not path:
            parser.error(f"--stats-json takes ED=PATH with ED ie|uk, got {item!r}")
        try:
            stats[ed_key] = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            parser.error(f"--stats-json {ed_key}: {type(e).__name__}")
        if not isinstance(stats[ed_key], dict):
            parser.error(f"--stats-json {ed_key}: not a JSON object")
    for item in args.latest_json:
        ed_key, _, path = item.partition("=")
        if ed_key not in ("ie", "uk") or not path:
            parser.error(f"--latest-json takes ED=PATH with ED ie|uk, got {item!r}")
        try:
            body = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            parser.error(f"--latest-json {ed_key}: {type(e).__name__}")
        if not isinstance(body, dict) or not isinstance(body.get("jobs"), list) or not body["jobs"]:
            parser.error(f"--latest-json {ed_key}: no jobs list (GET /api/jobs body expected)")
        LATEST_JOBS[ed_key] = [r for r in body["jobs"] if isinstance(r, dict)]
    global LIVE_API, API_BASE
    for item in args.edition_origin:
        ed_key, _, url = item.partition("=")
        url = url.rstrip("/")
        if ed_key not in ("ie", "uk") or not API_BASE_RE.match(url):
            parser.error(f"--edition-origin takes ED=https://host with ED ie|uk, got {item!r}")
        EDITION_ORIGINS[ed_key] = url + "/"
    LIVE_API = bool(args.live_api)
    API_BASE = args.api_base.rstrip("/")
    if API_BASE and not API_BASE_RE.match(API_BASE):
        parser.error(f"--api-base must be an https origin, got {args.api_base!r}")
    editions = ["ie", "uk"] if args.edition == "both" else [args.edition]
    return build(args.src.resolve(), args.out.resolve(), editions=editions, fixture=args.data_fixture.resolve() if args.data_fixture else None, site_base=args.site_base, today=args.today,
                 board_site=args.board_site, robots_index=args.robots_index, analytics=args.analytics,
                 data_dir=args.data_dir.resolve() if args.data_dir else None, stats=stats or None,
                 moved_notice=args.moved_notice, build_id=args.build_id)


if __name__ == "__main__":
    raise SystemExit(main())
