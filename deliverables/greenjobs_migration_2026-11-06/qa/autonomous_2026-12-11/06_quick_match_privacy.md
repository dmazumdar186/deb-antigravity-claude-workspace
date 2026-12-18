# Quick Job Match privacy QA (Phase 6)

**Promise under test** (`site/uk/jobs/index.html`, `_fit.html`): "Your information is processed on your device and is not uploaded or stored."
Secondary promise (`execution/gtm_client_workflows/greenjobs_redesign/ops/privacy_notice.py` l.287): "we do not store that text. If you click 'Copy shareable link', the text becomes part of that link's address."

**Verdict:** the promise is **not fully met**. In the tested paths the CV text is not sent to any third party and is not stored server-side by the panel. It is, however, sent to our own origin in one path (JS disabled, form submit), and it is sent to the origin in another (the "Open the full search" link). Two failed tests, both reproducible.

**Test data:** synthetic only. Marker `QJM-MARKER-7f3a` (normalised needle `qjmmarker7f3a`, which also catches the tokenised form). No real CV, no personal data, no production D1/R2, no deploy, no email.

## Test

- File: `tests/greenjobs_redesign/quick_match_privacy.test.mjs` (untracked, new; not committed).
- Harness: local `python3 -m http.server` on 127.0.0.1 serving `deliverables/greenjobs_redesign_2026-09-22/site`; Playwright chromium from the global install via `require('playwright')`; `serviceWorkers: 'block'`; every request recorded through `context.route('**/*')`; non-local origins aborted.
- Command: `cd <worktree> && node tests/greenjobs_redesign/quick_match_privacy.test.mjs`
- Result (final run, exit 1): **15 passed, 2 failed**. Full output: `/tmp/claude-0/s/293491288313/scratchpad/qjm_final.txt`.

## Findings

Labels: verified (test run), implemented-unverified (code read only), failed, not-tested, blocked.

### Failed

**D1 (failed, verified by C1). JS-off form submit sends the CV text to our own origin, 5 requests.**
- Test: C1 "marker absent from every request URL, header and body with JS off (5 requests carry it)".
- Request 1: `GET /uk/jobs/index.html?fit=<CV text>` (marker in the request URL).
- Requests 2-5: `GET /assets/fonts/fraunces-latin.woff2`, `/assets/fonts/nunito-latin.woff2`, `/css/styles.css`, `/assets/logos/b-corp-logo.svg` (marker in the `Referer` header, because the page URL carries the query).
- Evidence: `site/uk/jobs/index.html` l.109-111 (built form, no `action` attribute, `null` in C0); `src/templates/_fit.html` l.5 (`<form class="fit__form" data-fit-form>`, no `method`/`action`); `site/_headers` l.7 `Referrer-Policy: strict-origin-when-cross-origin` (full URL still sent same-origin; the local server does not send this header, so the test used Chromium's default, which gives the same result for same-origin).
- Effect: the CV text reaches the server access logs and the Referer of every subresource. This contradicts "not uploaded". Only JS-off visitors are affected; C0 confirmed `window.GJFit` is absent in that case.

**D2 (failed, verified by E1). "Open the full search" sends a CV-derived word to our origin, 1 request.**
- Test: E1 "clicking 'Open the full search' sends no CV-derived word (1 requests; query sent: `?q=biodiversit%20net`)".
- Evidence: `site/js/fit.js` l.73 (`'<a href="' + esc(jobsHref) + '?q=' + encodeURIComponent(hits[0].terms[0] || '') + '">Open the full search</a>'`); `src/js/fit.js` l.80 (same code). The link is a normal navigation, so the word is sent in the request URL.
- Effect: one stemmed CV term (not the full CV) leaves the device on click. The marker itself is not sent (A5 passes: href carries no marker).

### Verified, disclosed by design

**D3 (verified by B2). Share link carries the CV text in the URL fragment, 94 chars written to the address bar.**
- Evidence: `site/js/fit.js` l.94-95 (`'#fit=' + G.encodeFit(lastQ)` then `history.replaceState`); `src/js/lib.js` l.455-464 (`encodeFit`/`decodeFit`); disclosed in `privacy_notice.py` l.287-288 and in the share note in `_fit.html`.
- Fragment is not sent to the server by the browser (B3 and B4 confirm no request carries the marker, including on reload from `#fit=`, 18 requests). The text is stored in whatever the user pastes the link into, and in browser history.

**D4 (verified by F1, low). Textarea CV text survives history back.**
- Test: F1 "CV text restored by the browser; textarea has no autocomplete='off'".
- Evidence: `src/templates/_fit.html` textarea `id="{{fit_id}}-q"` / `name="fit"` (no `autocomplete="off"`). Browser form restoration keeps the text on the device only; not a transmission, but contradicts "not stored" on shared computers.

### Implemented-unverified

**D5 (implemented-unverified, code read). Worker edge cache keys on the full request URL, including the query.**
- Evidence: `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/index.js` l.187-194 (`cached()` uses `caches.default` keyed by `request`, query included); l.422 (`page = await cached(request, ctx, ...boardRoute/landingRoute...)` on the jobs path). Redirects keep the query: l.237, 399, 419. Query forwarded to origin: l.64, 102, 133.
- Logging: l.66, 94, 104, 117, 135, 426, 488 log pathname or error name only, not the search string.
- Risk: if the Worker ever renders a `/uk/jobs/?fit=...` response, the CV text would be stored as a cache key on the edge. Today the static `site/` build serves the jobs page, so this path is not exercised by the Quick Match flow. Needs a Workers runtime test to confirm.

### Passed (verified)

| Check | Result | Count |
|---|---|---|
| Static: fit.js and lib.js, src and site copies, no network/storage/cookie/caches/postMessage APIs | PASS | 0 matches each (4 checks) |
| Served jobs page: no external script, image, frame or stylesheet | PASS | 0 of 28 resource tags |
| Analytics on served build | INFO | 0 markers |
| A1 typed CV, JS on: marker in any request URL, header or body | PASS | 0 of 18 requests |
| A2 cross-origin requests | PASS | 0 attempted |
| A3 service worker | PASS | 0 registered |
| A4 storage: localStorage, sessionStorage, cookies, Cache Storage | PASS | 0 hits, 2 Cache entries inspected |
| A5 search link `href` | PASS | no marker |
| B1 no hash before share | PASS | - |
| B3 share click sends marker | PASS | 0 requests |
| B4 reload from `#fit=` sends marker | PASS | 0 of 18 requests |
| B5 storage after share and reload | PASS | 0 hits |
| C0 page scripts absent with JS off | PASS | - |

### Not tested or blocked

- **Not tested:** production GA4 path (analytics markers 0 in this build; code path not exercised); Cloudflare `_headers` CSP and Referrer-Policy at runtime (local server does not send them); Worker runtime cache behaviour (D5 is code read only); `run_all.py` not wired to the test.
- **Blocked by rule (not attempted):** production D1/R2, real CVs, real email, employer submission, deploy.

## Worker CV handlers (grep, not reached by Quick Match)

`routes/apply.js` l.113, 125 (multipart `/api/apply`); `render/pages.js` l.124 (APPLY_FORM); `accounts/routes.js` l.145-146, 427, 589; `accounts/core.js` l.217-227 (`account_cv_blobs`); `accounts/entitlements.js` l.175, 226. The Quick Match panel (`render/pages.js` l.275-278, 313) does not call any of these. These handlers are outside this test's scope and were not exercised.

## Discrepancy count

- Failed: 2 (D1 with 5 requests, D2 with 1 request)
- Disclosed but contradicts the wording: 2 (D3 share-link fragment, D4 textarea retention)
- Implemented-unverified: 1 (D5 Worker cache key)

## Suggested fixes (not applied; product behaviour not changed)

1. No-JS submit: give the form an `action` that never carries the CV (for example, disable the form when JS is off, or render the panel only when `fit.js` runs), and stop Referer leakage with `<meta name="referrer" content="no-referrer">` or a `Referrer-Policy: no-referrer` header on the jobs page.
2. Change "Open the full search" to omit CV-derived terms.
3. Add `autocomplete="off"` to the textarea.
4. Exclude the query from the Worker cache key, or never render `?fit=`.
5. Wire `quick_match_privacy.test.mjs` into `run_all.py` or `COVERAGE.md`.

## Fix applied: quick match keeps CV text on device (round 1)

Branch `worktree-agent-af058b106119265bf`. Scope: D1 (JS-off submit sends CV), D2 (`?q=` from CV terms), D3 (CV in `#fit=` share fragment), B2 (share click writes marker to address bar), D4 (textarea restored by history back). The public promise wording is unchanged.

### What changed

- `src/templates/_fit.html`: form is `hidden` in the HTML and shown only by `fit.js`; `<noscript>` explains that the tool needs JavaScript and that nothing is sent; textarea has no `name` and `autocomplete="off"`; form has `autocomplete="off"`; share button, status span and share note removed.
- `src/js/fit.js`: no `#fit=` write, no `encodeFit`; "Open the full search" link has no `?q=`; a legacy `#fit=` fragment is cleared with `history.replaceState` and never restored. `lib.js` unchanged.
- `site/` (three affected files copied from a fresh build: `js/fit.js`, `uk/jobs/index.html`, `ie/jobs/index.html`); `platform_worker/src/site_assets.gen.js` regenerated (`--check` ok).
- `tests/greenjobs_redesign/quick_match_privacy.test.mjs` rewritten: assertions converted, none loosened.
- `tests/greenjobs_redesign/test_build.py` (panel B2, visual 21): share-era assertions inverted to require their absence.
- `tests/greenjobs_redesign/verify_browser.mjs`: asserts no hash and no search is written.
- `tests/greenjobs_redesign/TEST_CASES.md`: PB-2 rewritten.

### Evidence

| Run | Command | Result | Time |
|---|---|---|---|
| RED 1, original test, unchanged code | `node tests/greenjobs_redesign/quick_match_privacy.test.mjs` | exit 1, 15 pass, 2 fail (E1 `?q=`; C1 5 requests carry marker) | 8 s |
| RED 2, new test, HEAD site (`git archive`) | same, against HEAD `site/` | exit 1, 15 pass, 10 fail (A5, E1, B2, B4, C1, C2, C3, C5, F1, F2) | - |
| GREEN, fixed site | same, against the rebuilt deliverable site | exit 0, 25 pass, 0 fail | about 6 s |
| Build | `build_site.py --src deliverables/greenjobs_redesign_2026-09-22/src --out .tmp/site_fix_*` | exit 0; 165 roles, 236 pages, css 84.7 KB (budget 85), js 135.9 KB (budget 139) (was 137.0 KB); node tests 38 pass, 0 fail | 6 s |
| pytest | `tests/greenjobs_redesign/test_sanitise_xss.py test_pages_files.py smoke` | 305 passed, 3 warnings (Pillow deprecation, pre-existing) | 73 s |
| dashboard_dom | `node --test tests/greenjobs_redesign/dashboard_dom.test.mjs` | 1 pass, 0 fail | 8 s |
| test_build.py | `python3 tests/greenjobs_redesign/test_build.py` | NOT RUN: blocked by the redteam PreToolUse gate (see below) | - |

Diff of new vs baseline jobs pages: only the fit panel changed.

### Blocked

- `test_build.py` is blocked by the redteam PreToolUse gate ("deploy call (wrangler deploy)"). It matched the assertion text `pages deploy` at line 1968 of the test file; the file runs no deploy. The gate was not bypassed. Re-run after commit is pending.

### Not verified here

- Production GA4 configuration (analytics markers are 0 in the build; the production code path is not exercised).
- Cloudflare `_headers` CSP and Referrer-Policy at runtime (the local server sends neither).
- Live Worker runtime, including the D5 cache-key behaviour (code read only).

### Open items (decisions for the operator)

1. `execution/gtm_client_workflows/greenjobs_redesign/ops/privacy_notice.py` (lines 287-288) still tells visitors that clicking "Copy shareable link" puts their text into the link. That is now false. Changing it is outward text and goes through `/redteam`; not changed here.
2. `execution/gtm_client_workflows/greenjobs_redesign/capture_states.mjs` (lines 58-61) captures `#fit=` URLs, which no longer restore text. The screenshots are not a valid state capture for the panel with text.
3. The committed `site/` differs from a fresh build in 262 pre-existing paths (logos, data, header/nav). Only three files were updated; a full regeneration is a separate decision.
4. Share feature: removed. Replacing it needs a new privacy design.
