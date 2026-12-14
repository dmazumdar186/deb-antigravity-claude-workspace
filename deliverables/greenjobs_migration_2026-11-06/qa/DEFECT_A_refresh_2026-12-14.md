# GreenJobs Defect A: refresh shows the page with no CSS and broken images (14 Dec 2026)

Reported by Rashieda on 14 Dec: "when I refresh I get the same thing". This is the same defect as H11, "Diana's CSS issue".
URL: https://www.greenjobs.ie/ie/jobs/gj-a4ee0c50-c212-47d4-ab47-510f82fdbc28/ in Chrome, after a refresh.
Investigation was read-only: GET requests only through the agent proxy. No sign-in, POST, deploy or commit.
Path prefix used below: `B = execution/gtm_client_workflows/greenjobs_redesign/platform_worker`.

## Verdict
- **Root cause (high confidence, reproduced live):** a browser refresh sends `If-Modified-Since`. The Worker's edge cache (`caches.default`) answers it with a bodiless **304**. The security-header wrapper treats that 304 as "non-HTML" and stamps `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'` onto it.
- Chrome merges a 304's headers into the stored page, so the cached HTML now carries `default-src 'none'`. That blocks every stylesheet, image, font, script and inline style, but the HTML text still renders. This is exactly the symptom reported.
- **Why it persists across refreshes:**
  - The HTML has `cache-control: public, max-age=60, s-maxage=300`.
  - Every refresh, and any revisit after 60 s, re-sends If-Modified-Since. While the edge copy is unchanged (up to about 300 s) it gets the same poisoned 304.
  - A hard reload (Ctrl+Shift+R) or clearing the cache recovers the page. A normal reload does not.
  - This explains why it looked random and could not be isolated on 11 Dec.
- **Fix:** already on main as commit `cf6ecf38` (13 Dec): "a 304 passes the security-header wrapper untouched". It is in staging-gj release `c3b3ca8`. It is **not** in production release `78e6043`, and not in old staging `f700367`.

## Code (production release 78e6043)

| Where | What |
|---|---|
| `B/src/index.js:187-196` (`cached`) | `const hit = await cache.match(request); if (hit) return hit;` The conditional headers are left intact, so `cache.match` returns a 304 on HIT and IMS. |
| `B/src/index.js:484` | `return await withSecurityHeaders(await route(request, env, ctx));` Every Worker response goes through the wrapper. |
| `B/src/security_headers.js:88` | `withSecurityHeaders(res)` |
| `B/src/security_headers.js:94` | `isHtml = Content-Type startsWith 'text/html'`. A 304 has no Content-Type, so isHtml is false. |
| `B/src/security_headers.js:102` | `h.set('Content-Security-Policy', isHtml ? await htmlCsp('') : NON_HTML_CSP)` |
| `B/src/security_headers.js:31` | `NON_HTML_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"` |
| `B/src/index.js:98,127-129` (`stampedStatic`) | Deletes If-None-Match, If-Modified-Since and Range, so it never returns a 304. Static-stamped pages are **not affected**. |
| origin/main `B/src/security_headers.js:96` | The fix: `if (res.status === 304) return res;` |
| origin/main `tests/greenjobs_redesign/platform/qa_2026_11_22.test.mjs` (Q-HDR, added in cf6ecf38) | Asserts that a 304 carries no CSP and no Referrer-Policy, and keeps its Last-Modified. |

Ruled out:
- **Asset paths:** `B/src/render/pages.js:19` sets `ROOT = '/'`, and the shell uses `{{root}}css/styles.css`, so paths are root-relative. All 25 assets on the job page return 200 with the correct content-type. Pages assets are `public, max-age=0, must-revalidate` with ETags, and a CSS If-None-Match gives a proper 304.
- **Routing:** the job page is a correct Worker render (`x-gj-render: worker`).
- **Auth or cookies:** a dummy cookie makes no difference, and the defect reproduces signed out.
- **Stale hashed filenames:** assets are not hashed.

## Live reproduction (production, 14 Dec)

Method:
1. GET the URL twice, so the edge copy is a HIT.
2. Read `last-modified`.
3. GET again with `If-Modified-Since: <last-modified>`, the same request Chrome sends on a refresh.

```
probe(){ H=$1; P=$2; curl -s -o /dev/null "https://$H$P"; curl -s -o /dev/null "https://$H$P";
  LM=$(curl -s -o /dev/null -D - "https://$H$P" | grep -i '^last-modified' | cut -d' ' -f2- | tr -d '\r');
  curl -s -o /dev/null -D - -H "If-Modified-Since: $LM" "https://$H$P" | grep -iE '^(HTTP|content-security|cf-cache)'; }
```

| Request | Result |
|---|---|
| First navigation to the job page (www.greenjobs.ie) | 200, x-gj-render worker, full board CSP (`default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: ...`) |
| Reload with IMS, any date (LM, Date or a future date) | **304, `content-security-policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'`**, cf-cache-status HIT |
| Reload with no conditional header, or with a cookie | 200, normal CSP |

### Page-type matrix, production 78e6043 (reload with IMS)

| Status | Pages |
|---|---|
| **Broken** (304 with default-src 'none') | `/ie/jobs/<id>/`, `/ie/jobs/`, `/ie/jobs/?q=`, `/ie/employers/`, `/ie/employers/<slug>/`, `/ie/ecology-jobs-ireland/` (landing), `/uk/jobs/<id>/`, `/uk/jobs/`, `/uk/employers/`, `/uk/ecology-jobs-uk/` |
| OK (200, normal CSP) | `/ie/`, `/uk/`, `/ie/sectors/`, guides, `/ie/account/`, `/uk/account/` (stampedStatic or Pages) |
| OK (Pages DYNAMIC, no 304 change) | The cross-edition account pages (the 405 pages) |
| OK (302) | `/admin/`, `/employer/` |

**Affected hosts:** www.greenjobs.ie and www.greenjobs.co.uk. This covers every Worker page that is edge-cached through `cached()`: job, job list and search, employer index and employer pages, and landing pages. Both editions, any browser that revalidates (Chrome confirmed by report), signed in or out. Apex hosts only 301 to www.

### Other URL variants (first navigation)

| URL | Result |
|---|---|
| www.greenjobs.ie/ie/jobs/<id> (no trailing slash) | 404 no-store (Worker). Minor and separate: there is no slash redirect. |
| greenjobs.ie/... (apex) | 301 to www |
| www.greenjobs.co.uk/ie/jobs/<id>/ | 404, served by Pages |
| www.greenjobs.ie/uk/jobs/<id>/ | 404, served by Pages |
| www.greenjobs.co.uk/uk/jobs/<id>/ | 404, Worker (the job is IE only) |

## Staging comparison (same probe, 14 Dec)

| Host (release, from /api/health) | Page | Reload with IMS |
|---|---|---|
| greenjobs-gj-stg-ie.pages.dev (c3b3ca8) | /ie/jobs/gj-fcf5a10b-.../ | **304, no CSP**, HIT |
| greenjobs-gj-stg-ie.pages.dev | /ie/jobs/, /ie/employers/, /ie/ecology-jobs-ireland/ | **304, no CSP**, HIT |
| greenjobs-gj-stg-ie.pages.dev | /ie/ | 200, normal CSP |
| greenjobs-gj-stg-uk.pages.dev (c3b3ca8) | /uk/jobs/, /uk/employers/, /uk/ecology-jobs-uk/ | **304, no CSP**, HIT |
| greenjobs-stg-ie.pages.dev (f700367, control) | /ie/jobs/ | **304, `default-src 'none'`** (broken, same as prod) |
| www.greenjobs.ie (78e6043), re-checked | job page | **304, `default-src 'none'`** |

A/B result: the release with cf6ecf38 sends a clean 304, so Chrome keeps the page's own board CSP. Both releases without it send the poisoned 304. Git confirms this: 78e6043 is an ancestor of c3b3ca8 (57 commits apart), cf6ecf38 lies between them, and cf6ecf38 is not in f700367.

Note on the UK edition: no UK job card was found on the staging-gj /uk/jobs/ list, so the UK job page was probed on production only (broken there).

## Relation to the 405 (cross-edition sign-in): different root cause

| | Defect A | 405 |
|---|---|---|
| Hosts and pages | The correct host and edition: Worker-rendered pages through `cached()` | The wrong-edition paths www.greenjobs.ie/uk/account/ and www.greenjobs.co.uk/ie/account/ |
| Served by | Worker (`x-gj-render: worker`, cf HIT) | Stale static Pages copies (cf DYNAMIC) |
| Mechanism | A 304 carries the lock-down CSP, which Chrome merges into the cached page | Relative form action on a stale page, posting to a path with no POST handler |
| Trigger | Refresh or revisit after 60 s | Submitting sign-in after the cross-edition switch link |
| IMS probe on these pages | 304 with `default-src 'none'` | No change (200), not affected |
| Fix | cf6ecf38 (`security_headers.js`) | c3b3ca8 routes www.greenjobs.ie/uk/* and www.greenjobs.co.uk/ie/* to the Worker (wrongEditionRedirect, wrangler.toml [env.production]) |

The two defects have no shared code path and no shared root cause. They share only the fact that production 78e6043 is missing fixes that are already in c3b3ca8, so promoting c3b3ca8 fixes both.

## Minimal fix
1. Promote c3b3ca8, or any main release containing cf6ecf38, to production.
   - The code change is one line: `B/src/security_headers.js:96` on main, `if (res.status === 304) return res;`.
   - The test is in `tests/greenjobs_redesign/platform/qa_2026_11_22.test.mjs`.
   - No other file is needed for Defect A.
2. Optional defense-in-depth, not built or approved: in `B/src/index.js` `cached()`, return a HIT 304 untouched, or strip conditional headers before `cache.match`, the same way stampedStatic does.

## How to test it
1. After the promotion, run the probe above on www.greenjobs.ie and www.greenjobs.co.uk for a job page, /ie/jobs/, /ie/employers/<slug>/, a landing page, and the UK equivalents. Each must return **304 with no `content-security-policy`**, or a 200 carrying the board CSP. It must never carry `default-src 'none'`.
2. Suggested permanent smoke check: GET a job page twice, then GET with IMS, and FAIL if the 304 contains `default-src 'none'`. Q-HDR currently covers the unit level only.
3. Browser check: open the job page in Chrome, wait more than 60 s, then press F5 three times. CSS and logos must stay loaded.
4. Users who already have a poisoned cached copy recover after the fix ships, on their next revalidation or a hard reload.
