# Flow 14: robots on staging-gj (live) and production indexability (built artefact), 2 Dec 2026 ~18:00 UTC

Verdict: **PASS** on both halves, with one SEO finding (below) that does not block indexing.

## A. Staging-gj is not indexable (live curl)

Both boards: `/robots.txt` = `User-agent: * / Disallow: /` with `X-Robots-Tag: noindex, nofollow`; static paths carry
the same header (Pages `_headers`); Worker pages (`/{ed}/jobs/`) carry `<meta name="robots" content="noindex,nofollow">`
(`ROBOTS_INDEX = "0"` pinned for staging-gj, `src/routes/board.js:203`).

## B. Production build flags produce an indexable site (proved from the built artefact, not the comment)

1. Static boards: `deploy/release.py` `deploy_boards()` (lines 1362-1397) passes `--robots-index` when
   `environments.json` `envs.production.robots_index` is true (it is: `robots_index: true`, `analytics: production`,
   `live_api: true`, `seed_public_jobs: false`). Rebuilt tonight with exactly those production flags:
   `python3 $GJ/build_site.py --edition both --out .tmp/robots_prodbuild_2026-12-02/site-<ed> --site-base https://<apex>/
   --board-site <ed> --edition-origin ie=https://greenjobs.ie --edition-origin uk=https://greenjobs.co.uk
   --robots-index --live-api --analytics production` -> exit 0 both (node tests 37/37). Artefact (uncommitted, `.tmp/`):
   - `robots.txt` = `User-agent: * / Allow: / / Sitemap: https://<apex>/sitemap.xml / Sitemap: https://<apex>/sitemap-jobs.xml`
   - `_headers`: 0 `X-Robots-Tag` lines
   - HTML: 230/230 pages `index,follow`, 0 `noindex` (each board)
2. Worker pages: the production Worker bundle built with the repo's wrangler (dry-run build, `--env production`,
   nothing uploaded, exit 0) lists `env.ROBOTS_INDEX ("1")` among its bindings.

## Finding (SEO, not a de-indexing risk; not fixed here: build/config change, outside a doc-only brief)

`environments.json` `envs.production.board_urls` are the APEX hosts (`https://greenjobs.ie`, `https://greenjobs.co.uk`),
so the static build's `robots.txt` Sitemap lines and `<link rel="canonical">` (e.g. `https://greenjobs.ie/ie/jobs/index.html`)
name the apex, while the production Worker's `CANONICAL_ORIGIN_IE/UK` is `https://www.greenjobs.*` and the apex 301s to
www. Canonicals pointing at a redirecting URL are a weak signal (Google follows the 301), not a noindex. Worth aligning
after go-live (board_urls -> www, or the build's canonical origin).

## Output (verbatim)

```
# A. staging-gj live
ie /robots.txt HTTP 200 | x-robots-tag: noindex, nofollow | no meta robots
  robots.txt body: User-agent: *|Disallow: /|
ie / HTTP 301 | x-robots-tag: noindex, nofollow | no meta robots
ie /ie/jobs/ HTTP 200 | no X-Robots-Tag | <meta name="robots" content="noindex,nofollow">
ie /sitemap-jobs.xml HTTP 200 | no X-Robots-Tag | no meta robots
uk /robots.txt HTTP 200 | x-robots-tag: noindex, nofollow | no meta robots
  robots.txt body: User-agent: *|Disallow: /|
uk / HTTP 301 | x-robots-tag: noindex, nofollow | no meta robots
uk /uk/jobs/ HTTP 200 | no X-Robots-Tag | <meta name="robots" content="noindex,nofollow">
uk /sitemap-jobs.xml HTTP 200 | no X-Robots-Tag | no meta robots
# B1. production-flag build artefact (.tmp/robots_prodbuild_2026-12-02)
ie robots.txt: User-agent: *|Allow: /|Sitemap: https://greenjobs.ie/sitemap.xml|Sitemap: https://greenjobs.ie/sitemap-jobs.xml|
ie _headers X-Robots-Tag lines: 0; html 230; index,follow 230; noindex 0
uk robots.txt: User-agent: *|Allow: /|Sitemap: https://greenjobs.co.uk/sitemap.xml|Sitemap: https://greenjobs.co.uk/sitemap-jobs.xml|
uk _headers X-Robots-Tag lines: 0; html 230; index,follow 230; noindex 0
ie build: node tests: 37 passed, 0 failed EXIT=0; uk build: node tests: 37 passed, 0 failed EXIT=0
# B2. production Worker dry-run build (exit 0), bindings
Total Upload: 609.33 KiB / gzip: 169.90 KiB
env.OPS_ALERT_EMAIL ("<operator inbox, redacted>")
env.UPTIME_ENABLED ("1")
env.ROBOTS_INDEX ("1")
--dry-run: exiting now.
```
