"""Self-contained GreenJobs maintenance page for any static host (continuity layer public_boards.fallbacks[0]).

description: Writes one page (inline style, no script, no external file, no form) saying the site is unavailable, with
  the two contact addresses. The same page is written as index.html and 404.html, so hosts that serve 404.html for
  unknown paths show it on every old link. Not marked noindex: it would be served on the real domains for a short time
  and must not ask search engines to drop them. Local only; deploys nothing. Which host serves it, and the DNS change
  that points visitors there, are open items in docs/continuity/greenjobs_layer_plan.md. Idempotent; spend 0.00.
inputs: --out DIR
outputs: DIR/index.html, DIR/404.html

Directive: directives/gtm_client_workflows/greenjobs_redesign.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GreenJobs is temporarily unavailable</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f4f7f2;color:#1d2b1f;font:17px/1.55 system-ui,sans-serif}
main{max-width:34rem;padding:2rem}
h1{font-size:1.7rem;line-height:1.2;margin:0 0 1rem}
a{color:#1b5e20}
</style>
</head>
<body>
<main>
<h1>GreenJobs is temporarily unavailable</h1>
<p>We are working to bring the site back. Please try again later.</p>
<p>To apply for a job, post a job or get in touch, email us:</p>
<p>Ireland: <a href="mailto:info@greenjobs.ie">info@greenjobs.ie</a><br>
UK: <a href="mailto:info@greenjobs.co.uk">info@greenjobs.co.uk</a></p>
</main>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    out = ap.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "404.html"):
        (out / name).write_text(PAGE, encoding="utf-8")
    print(f"maintenance page: 2 files in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
