"""CMS pages as on the live boards: about, client testimonials, privacy, terms, cookie policy (defect D-49 / E49).

description: `capture` fetches the five pages from each live board (read-only GETs, a browser User-Agent, one
  request every CAPTURE_DELAY_S seconds: greenjobs.ie bans fast crawlers) and stores their text as blocks
  (heading / paragraph / list item / attributed quote) with the source URL and fetch date in ops/cms_pages.json.
  The library side (bodies()) turns the stored blocks into HTML-escaped template values for src/templates/cms.html;
  build_site.py renders /{ed}/<slug>/ for each page and links them in the footer, and ops/redirects.py points the
  old *.cms.asp / cookie-policy.asp URLs at them. No markup from the live page is ever copied: text only.
inputs: capture [--out ops/cms_pages.json] [--editions ie,uk]   (network, read-only; 10 GETs, ~60 s)
outputs: ops/cms_pages.json (capture); none (library)
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

try:  # imported as ops.cms_pages (build_site.py) or as cms_pages with ops/ on sys.path (tests, CLI)
    from . import privacy_notice
except ImportError:
    import privacy_notice  # type: ignore[no-redef]

HERE = Path(__file__).resolve().parent
STORE = HERE / "cms_pages.json"
EDITIONS = {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}
CAPTURE_DELAY_S = (
    6  # greenjobs.ie bans fast crawlers: never more than one request every 5 s
)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

# slug (new path under /{ed}/) -> (old live path, page title, description, footer label)
PAGES: dict[str, tuple[str, str, str, str]] = {
    "about": (
        "/about-us.cms.asp",
        "About GreenJobs",
        "About GreenJobs, the job board for the green economy since 2008.",
        "About us",
    ),
    "testimonials": (
        "/client-testimonials.cms.asp",
        "Client testimonials",
        "What employers say about advertising on GreenJobs.",
        "Testimonials",
    ),
    "privacy": (
        "/privacy.cms.asp",
        "Privacy policy",
        "How GreenJobs collects, uses and protects your personal data.",
        "Privacy",
    ),
    "terms": (
        "/terms.cms.asp",
        "Terms and conditions",
        "The terms of use for the GreenJobs website.",
        "Terms",
    ),
    "cookies": (
        "/jobboard/cands/cookie-policy.asp",
        "Cookie policy",
        "The cookies GreenJobs uses and how to control them.",
        "Cookies",
    ),
}
# Floor / ceiling on stored text per page (bounded gate): a capture outside it is a broken parse, not content.
MIN_BLOCKS, MAX_BLOCKS = 2, 600


class _Blocks(HTMLParser):
    """Text blocks inside the live page's content container (div#content or div#JBcontent), nothing outside it."""

    HEAD = {"h1": "h1", "h2": "h2", "h3": "h3", "h4": "h3", "h5": "h3"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0  # div depth inside the container; 0 = outside
        self.blocks: list[dict[str, str]] = []
        self.cur: list[str] | None = None
        self.kind = ""
        self.href = ""

    def _flush(self) -> None:
        if self.cur is not None:
            text = re.sub(r"\s+", " ", "".join(self.cur)).strip()
            if text and text not in ("-",):
                b = {"t": self.kind, "text": text}
                if self.kind == "quote" and self.href:
                    b["by"] = self.href
                self.blocks.append(b)
        self.cur = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif a.get("id") in ("content", "JBcontent"):
                self.depth = 1
                self.testimonials = "testimonial" in (a.get("class") or "")
            return
        if not self.depth:
            return
        if tag == "a" and a.get("href", "").startswith("http"):
            host = urllib.parse.urlsplit(a["href"]).netloc.lower()
            self.href = host[4:] if host.startswith("www.") else host
        if tag in self.HEAD or tag in ("p", "li", "td", "th"):
            self._flush()
            self.kind = self.HEAD.get(tag) or ("li" if tag == "li" else "p")
            if self.kind == "p" and getattr(self, "testimonials", False) and self.href:
                self.kind = "quote"
            self.cur = []
        elif tag == "br" and self.cur is not None:
            self.cur.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
            if self.kind == "quote":
                self._flush()
                self.href = ""
            if not self.depth:
                self._flush()
            return
        if tag in self.HEAD or tag in ("p", "li", "td", "th"):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.depth and self.cur is not None:
            self.cur.append(data)


def parse(page_html: str) -> list[dict[str, str]]:
    p = _Blocks()
    p.feed(page_html)
    p.close()
    return p.blocks


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(
        req, timeout=30
    ) as r:  # noqa: S310 (fixed https hosts above)
        return r.read().decode("utf-8", errors="replace")


def capture(
    editions: list[str],
    fetch=_get,
    delay: float = CAPTURE_DELAY_S,
    today: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "about": "Text of the live CMS pages (ops/cms_pages.py capture). Re-capture before go-live.",
        "fetched": today or date.today().isoformat(),
    }
    first = True
    for ed in editions:
        out[ed] = {}
        for slug, (old, *_rest) in PAGES.items():
            if not first:
                time.sleep(delay)
            first = False
            url = EDITIONS[ed] + old
            blocks = parse(fetch(url))
            if not MIN_BLOCKS <= len(blocks) <= MAX_BLOCKS:
                raise SystemExit(
                    f"FAIL  {url}: {len(blocks)} text blocks (floor {MIN_BLOCKS}, ceiling {MAX_BLOCKS}); parse broke"
                )
            out[ed][slug] = {"source": url, "blocks": blocks}
    return out


# ---------------------------------------------------------------- library: template values


def _read() -> dict[str, Any]:
    return json.loads(STORE.read_text(encoding="utf-8"))


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _inline(text: str) -> str:
    """Escaped text with e-mail addresses linked (the only markup added)."""
    out, last = [], 0
    for m in _EMAIL.finditer(text):
        out.append(html.escape(text[last : m.start()]))
        e = html.escape(m.group(0))
        out.append(f'<a href="mailto:{e}">{e}</a>')
        last = m.end()
    out.append(html.escape(text[last:]))
    return "".join(out)


def render_blocks(blocks: list[dict[str, str]]) -> str:
    parts: list[str] = []
    in_list = False
    for b in blocks:
        t = b.get("t")
        if t == "h1":
            continue  # the template's own <h1> carries the title
        if t == "li" and not in_list:
            parts.append("<ul>")
            in_list = True
        elif t != "li" and in_list:
            parts.append("</ul>")
            in_list = False
        if t in ("h2", "h3"):
            parts.append(f"<{t}>{_inline(b['text'])}</{t}>")
        elif t == "li":
            parts.append(f"<li>{_inline(b['text'])}</li>")
        elif t == "quote":
            by = (
                f'<figcaption>{html.escape(b["by"])}</figcaption>'
                if b.get("by")
                else ""
            )
            parts.append(
                f'<figure class="quote"><blockquote><p>{_inline(b["text"])}</p></blockquote>{by}</figure>'
            )
        else:
            parts.append(f"<p>{_inline(b['text'])}</p>")
    if in_list:
        parts.append("</ul>")
    return "".join(parts)


def bodies(ed: str, short: str = "") -> dict[str, tuple[str, str, str, dict[str, str]]]:
    """{slug: (rel path, title, description, body values)} for build_site.page('cms', ...)."""
    if ed not in EDITIONS:
        raise ValueError(f"edition must be ie|uk, got {ed!r}")
    store = _read()
    tail = f" | GreenJobs {short}" if short else " | GreenJobs"
    out = {}
    for slug, (_old, title, desc, _label) in PAGES.items():
        if slug == "privacy":
            # B5.2: the captured Strategies-era privacy text described the retired site; the new platform's own
            # notice (every sentence traced to code / DPA in ops/privacy_notice.py) replaces it.
            out[slug] = (
                f"{slug}/index.html",
                title + tail,
                desc,
                {
                    "cms_h1": html.escape(title),
                    "cms_body": render_blocks(privacy_notice.blocks(ed)),
                    "cms_source": html.escape(privacy_notice.SOURCE_LABEL),
                    "cms_fetched": html.escape(privacy_notice.UPDATED),
                },
            )
            continue
        page = (store.get(ed) or {}).get(slug)
        if not page or not page.get("blocks"):
            raise ValueError(
                f"cms_pages.json {ed}: {slug} has no text (run ops/cms_pages.py capture)"
            )
        out[slug] = (
            f"{slug}/index.html",
            title + tail,
            desc,
            {
                "cms_h1": html.escape(title),
                "cms_body": render_blocks(page["blocks"]),
                "cms_source": html.escape(page["source"]),
                "cms_fetched": html.escape(store.get("fetched") or ""),
            },
        )
    return out


def footer_links(home: str) -> str:
    """Footer <a> list for the five pages; home = the relative edition root ('../', '../../', ...)."""
    return "".join(
        f'<a href="{home}{slug}/index.html">{html.escape(label)}</a>'
        for slug, (*_x, label) in PAGES.items()
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser(
        "capture", help="fetch the live pages (read-only, slow) into ops/cms_pages.json"
    )
    c.add_argument("--out", type=Path, default=STORE)
    c.add_argument("--editions", default="ie,uk")
    a = ap.parse_args(argv)
    data = capture([e for e in a.editions.split(",") if e in EDITIONS])
    a.out.write_text(
        json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"ok: {sum(len(v['blocks']) for ed in EDITIONS if ed in data for v in data[ed].values())} blocks -> {a.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
