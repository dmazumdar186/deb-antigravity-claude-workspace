"""Render a GreenJobs contract Markdown file (agreement or DPA) to an A4 PDF with Chromium.

description: Converts the Markdown (tables, line breaks kept) to HTML with print CSS that keeps headings with
  the content after them, keeps table rows and signature blocks unsplit and hides the "---" dividers, then
  prints it to PDF with the preinstalled Playwright Chromium. Re-runs overwrite the same PDF (idempotent).
inputs: SRC.md OUT.pdf --title "GreenJobs - Proposal and Agreement"; needs the `markdown` package and Node playwright
outputs: OUT.pdf; stdout page count. No network.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

CSS = """
@page { size: A4; margin: 18mm 18mm 20mm; }
body { font-family: Georgia, 'Times New Roman', serif; font-size: 10.5pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 18pt; margin: 0 0 10pt; }
h2 { font-size: 12.5pt; margin: 16pt 0 6pt; border-bottom: 1px solid #ccc; padding-bottom: 2pt;
     break-after: avoid; page-break-after: avoid; }
h2 + * { break-before: avoid; }
hr { display: none; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; }
td, th { border: 1px solid #d0d0d0; padding: 4pt 6pt; vertical-align: top; text-align: left; }
tr { break-inside: avoid; }
p { orphans: 3; widows: 3; }
p.sig { break-inside: avoid; margin: 14pt 0; }
a { color: #1a5d38; }
"""

JS = """
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  await p.goto('file://' + process.argv[2]);
  await p.pdf({ path: process.argv[3], format: 'A4', printBackground: true,
    margin: { top: '18mm', bottom: '20mm', left: '18mm', right: '18mm' } });
  await b.close();
})();
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--title", required=True)
    a = ap.parse_args()

    md = Path(a.src).read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables", "nl2br"])
    # A header row whose cells are all empty (markdown "| | |" key-value tables) is dropped, not printed blank.
    body = re.sub(
        r"<thead>\s*<tr>(?:\s*<th[^>]*>\s*</th>)+\s*</tr>\s*</thead>", "", body
    )
    # Signature paragraphs ("For ..." then Name/Signature/Date lines) stay in one unsplit block.
    body = body.replace("<p><strong>For ", '<p class="sig"><strong>For ')
    html = (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{a.title}</title>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )
    with tempfile.TemporaryDirectory() as tmp:
        hp, jp = Path(tmp, "doc.html"), Path(tmp, "render.js")
        hp.write_text(html, encoding="utf-8")
        jp.write_text(JS, encoding="utf-8")
        r = subprocess.run(
            ["node", str(jp), str(hp), str(Path(a.out).resolve())],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    if r.returncode != 0:
        print(f"render failed: {r.stderr.strip()[:400]}", file=sys.stderr)
        return 1
    try:
        import pypdf

        print(f"{a.out}: {len(pypdf.PdfReader(a.out).pages)} pages")
    except ImportError:
        print(f"{a.out}: written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
