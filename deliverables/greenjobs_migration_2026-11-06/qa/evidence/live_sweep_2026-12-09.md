# GreenJobs live sweep, 2026-12-09 (read-only)

Window: 13:27Z to 13:45Z, 9 Dec 2026. Read-only throughout: SELECT-only D1 queries over the D1 HTTP query API (prod D1 `80afd052-3b92-419e-8ad9-b5b3d8fc445b`), and anonymous GETs. No form was submitted, no sign-in was used, nothing was clicked or written.

User agents:
1. Fetch sweep: `gj-readonly-sweep/1.0 (monitor)`.
2. Playwright: `HeadlessChrome ... monitor`.

Both match `BOT_UA` (board.js:166), so no job view was counted. GA loads only after cookie consent, and consent was never given.

Expected counts come from the Worker's own code: `liveJobs`, `applyFilters`, `tallies`, `datasetFacets` and `employerSlug` from `platform_worker/src` were imported and run against prod D1 at 13:27Z.

## Totals

| | IE | UK |
|---|---|---|
| Server-HTML checks (list, ?page=, 15 sector pages, 15 sector filters, region/type filters, 12 search terms, employers, every live job page, landings, static pages, sitemap-jobs, RSS, /api/*, apex/www, short form) | 213 | 223 |
| Network sector domains (8 domains, apex and www) | | 16 |
| Playwright post-JS pages | 45 | 60 |
| Internal links and assets crawled from the fetched HTML | 394 | 445 |
| Live jobs in D1 under the live rule, 13:27Z | 106 | 115 |

- Every live job page returned 200: 221 of 221. Each one has a title, a company, a description (minimum 1,516 chars) and an apply control. 181 use the email form and 40 use an external link, and every one matches `apply_mode`.
- Logos: 248 unique `/assets/logos/*` URLs all returned 200. Every live job has a logo img.
- Crawl result: 733 returned 200 and 104 redirected (301 or 308) to a 200. The 2 others were 404s on `/cdn-cgi/l/email-protection`, which is Cloudflare's email obfuscation path and is benign.
- No job link points to the wrong site. No list row is non-live. No row id has the wrong site prefix.
- Apex and www: `greenjobs.ie` and `greenjobs.co.uk` both 301 to www, and www `/` 301s to `/ie/` and `/uk/`. All 200.
- Server-side search returns more than 0 on both sites:

  | Term | IE | UK |
  |---|---|---|
  | ecology | 12 | 22 |
  | renewable | 30 | 32 |
  | conservation | 3 | 6 |

- ConservationJobs (GRE-6): `www.conservationjobsuk.com` 301s to `/uk/jobs/?sector=Ecology, nature recovery & biodiversity`. It rendered 22 rows server-side and post-JS against 22 expected, and it passed 4 of 4 runs. In the first Playwright run only, 20 same-origin assets (CSS, fonts, logos, banners) were logged as `csp` request failures. That did not reproduce on any of 3 re-runs (apex https, www http, www https). Passed to the GRE-6 owner as a lead.

## Failures

### F1 (P0): the 30 sector pages show the whole board after JS runs

Affected URLs: `/{ie,uk}/sectors/<slug>/`, all 15 slugs on each site.

The server HTML count is correct. jobs.js then re-renders from `#gj-data`, which carries every live job, and the page ends up showing all of them.

| URL | Expected | Rendered post-JS |
|---|---|---|
| /uk/sectors/wind-energy/ | 4 | 116 |
| /uk/sectors/ecology-nature-recovery-biodiversity/ | 22 | 116 |
| /uk/sectors/climate-carbon/ | 2 | 116 |
| /ie/sectors/solar-energy/ | 1 | 107 |
| /ie/sectors/climate-carbon/ | 1 | 106 |
| All other sector pages | sector n | 106/107 (IE) or 116 (UK) |

Suspected cause, two parts:
1. `platform_worker/src/routes/board.js:240` passes `sector: ''` into the page's filter state and `all: jobs` into `#gj-data`.
2. `deliverables/greenjobs_redesign_2026-09-22/src/js/jobs.js:11` builds its state only from `window.location.search`. A path-based sector page carries no `?sector=`, so no sector filter is applied.

The `/jobs/?sector=` form of the same filter is correct post-JS on all 30 checks.

### F2 (P0): employer pages are a stale Pages snapshot, not the Worker

| URL | D1 live (13:31Z) | Rendered |
|---|---|---|
| /uk/employers/chm-recruit/ | 1 (posted 12:41Z) | **404** (no-store; reproduced with a cache-buster) |
| /uk/employers/gaia-talent/ | 43 | 1 |
| /uk/employers/natural-resources-wales/ | 5 | 3 |
| /uk/employers/res/ | 4 | 3 |
| /ie/employers/gaia-talent/ | 88 | 86 |

Suspected cause:
1. `platform_worker/wrangler.toml:575-593`: the `[env.production]` routes have no `www.greenjobs.{ie,co.uk}/{ie,uk}/employers/*` pattern.
2. As a result, `employerRoute` (board.js:220 and 252-266) never runs in production. No `x-gj-render` header appears, and the `/{site}/employers/<slug>/` paths are answered by the `build_site.py:3909-3914` static pages.
3. Static page dates suggest the IE build is from about 4 Dec and the UK build from about 9 Dec.
4. The UK Gaia page shows 1 role, but 40 of the 43 UK Gaia jobs were created on 2–3 Dec. So the UK build's dataset also differs from D1, which is more than age alone.

### F3 (P0): client-side search is narrower than the server

Search terms ran against both `/ie/jobs/?q=` and `/uk/jobs/?q=`.

| Site | Term | Server HTML | Post-JS |
|---|---|---|---|
| IE | conservation | 3 | **0** |
| IE | renewable | 30 | 11 |
| IE | ecology | 12 | 11 |
| UK | conservation | 6 | 1 |
| UK | renewable | 32 | 18 |
| UK | ecology | 22 | 22 |

Suspected cause: the haystack differs between server and client.
1. `deliverables/greenjobs_redesign_2026-09-22/src/js/lib.js:173-174` (`haystack`) omits the description text.
2. Server `applyFilters` (board.js:131) includes `j.text`.

### F4 (P1): the 8 landing pages are static and do not re-render

| URL | Expected (landing rule / board rule) | Rendered |
|---|---|---|
| /uk/sustainability-jobs-uk/ | 8 / 11 | 5 |
| /uk/ecology-jobs-uk/ | 19 / 22 | 16 |
| /uk/renewable-energy-jobs-uk/ | 12 / 17 | 11 |
| /uk/environmental-jobs-london/ | 23 / 24 | 24 |
| /ie/renewable-energy-jobs-ireland/ | 7 / 8 | 6 |
| /ie/environmental-jobs-dublin/ | 51 / 57 | 57 |
| /ie/ecology-jobs-ireland/ | 10 / 11 | 10 (ok) |
| /ie/sustainability-jobs-ireland/ | 6 / 9 | 6 (ok) |

The IE landings' hero `n_jobs` shows 105 against 106 live. Suspected cause: the landing pages are a `build_site.py` snapshot with no live-api re-render of the list.

### Not failures (by design, recorded)

1. **Edge cache lag ≤ 5 min.** A job posted at 13:26:29Z (both sites) was absent from the cached `/ie/jobs/`, `/uk/jobs/`, IE RSS and IE sitemap-jobs at 13:29Z (cf-cache HIT), so the counts read 105/106, 114/115 and 106/107. It had converged by 13:40Z (post-JS 107/116). This is `CACHE_SECONDS = 300` at board.js:26.
2. **Small post-JS diffs on 4 sector filters (+1).** These are jobs posted during the run at 13:30:49Z.
3. **Cloudflare Web Analytics beacon blocked (P2, no content impact).** The CSP blocks `static.cloudflareinsights.com/beacon.min.js` on all 104 rendered pages because `script-src` lacks it.

## SQL used (all SELECT)

1. The Worker's `liveJobs` SELECT (board.js:50-56) plus `liveWhere` (src/live.js), via the imported code.
2. The `employerRoute` SELECT at board.js:254.
3. Cross-checks:

```sql
SELECT site, COUNT(*) n FROM jobs WHERE status='live' AND (closing_at IS NULL OR CASE WHEN length(closing_at) <= 10 THEN substr(closing_at,1,10) >= substr(?1,1,10) ELSE closing_at > ?1 END) GROUP BY site;
SELECT j.site, COUNT(*) n FROM jobs j LEFT JOIN job_facets f ON f.job_id = j.id WHERE j.status='live' AND f.job_id IS NULL GROUP BY j.site;
SELECT j.site, COUNT(*) n FROM jobs j LEFT JOIN job_facets f ON f.job_id = j.id WHERE j.status='live' AND (f.sectors_json IS NULL OR f.sectors_json IN ('','[]')) GROUP BY j.site;
SELECT j.site, COUNT(*) n FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id WHERE j.status='live' AND (e.id IS NULL OR e.name IS NULL OR trim(e.name)='') GROUP BY j.site;
SELECT j.site, COUNT(*) n FROM jobs j WHERE j.status='live' AND substr(j.id,1,3) <> j.site || ':' GROUP BY j.site;
SELECT j.site, COUNT(*) n FROM jobs j JOIN employers e ON e.id = j.employer_id WHERE j.status='live' AND e.site <> j.site GROUP BY j.site;
SELECT site, COUNT(*) n FROM jobs WHERE status='live' AND closing_at IS NOT NULL AND NOT (CASE WHEN length(closing_at) <= 10 THEN substr(closing_at,1,10) >= substr(?1,1,10) ELSE closing_at > ?1 END) GROUP BY site;
SELECT id, site, status, posted_at, created_at, updated_at, closing_at, employer_id, source FROM jobs WHERE id LIKE '%708dfb9a%';
SELECT j.site, j.employer_id, COUNT(1) n, MIN(j.posted_at), MAX(j.posted_at), MAX(j.updated_at) FROM jobs j LEFT JOIN employers e ON e.id = j.employer_id WHERE j.status='live' AND (lower(e.name) LIKE 'gaia%' OR lower(e.name)='res' OR lower(e.name) LIKE 'natural resources wales%' OR lower(e.name) LIKE 'chm%') GROUP BY j.site, j.employer_id;
SELECT site, substr(created_at,1,10) c, COUNT(1) n FROM jobs WHERE status='live' AND employer_id IN ('uk:strat:78081','ie:strat:78082') GROUP BY site, c;
SELECT substr(posted_at,1,10) d, site, COUNT(1) n FROM jobs WHERE status='live' AND posted_at >= '2026-12-01' GROUP BY d, site;
```

Raw results at 13:27Z:

| | IE | UK |
|---|---|---|
| status='live' | 107 | 118 |
| live rule | 106 | 115 |
| live-but-expired | 2 | 4 |

Missing facets, sectors or employer: 0. Site mismatches: 0.

Scratch artefacts (uncommitted) are in `/tmp/claude-0/s/273742970819/scratchpad/sweep1209/`:
1. `expected.json`, `checks.json`, `index.json` and `results.json`.
2. `pw.json` and `links.json`.
3. Bodies in `pg/`.
