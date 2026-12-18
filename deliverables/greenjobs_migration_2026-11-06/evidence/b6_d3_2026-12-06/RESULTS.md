# B6 + D3 live checks, 2026-12-06 (read-only)

Code ref: `origin/greenjobs/cv-storage-fix`. Signed in on www.greenjobs.co.uk as approved test employer "ZZ Test – GreenJobs QA" (debanjan@prodcraft.fyi) via email link (`b6_probe.mjs`, raw `b6_live.json`). Ids from D1 `greenjobs` (SELECT only). Only GETs; no CV bytes saved; no writes.

## B6 cross-employer CV isolation: PASS

| # | Request (GET) | Session | Status | Body bytes | CV bytes |
|---|---|---|---|---|---|
| 1 | CV `uk:apply:3fafbaff…` (employer uk:strat:8800) | ZZ (UK) | 404 | 21 | no |
| 2 | CV `uk:apply:d1cd596e…` (employer uk:strat:78081) | ZZ (UK) | 404 | 21 | no |
| 3 | `/api/employer/jobs/uk:strat:11513839/applications` (other) | ZZ | 404 | 21 | no |
| 4 | `/api/employer/jobs/uk:gj:4198458a…/applications` (other) | ZZ | 404 | 21 | no |
| 5 | `/employer/applications/?job=uk:strat:11513839` (other) | ZZ | 404 | 21 | no |
| 6 | CV `ie:apply:067ff1c6…` (IE, employer ie:strat:78082) on UK host | ZZ | 404 | 21 | no |
| 7 | IE job applications on UK host | ZZ | 404 | 21 | no |
| 8 | IE host CV `ie:apply:067ff1c6…` (UK session not valid on IE) | ZZ ctx | 401 | 27 | no |
| 9 | Guessed id `uk:apply:00000000-…/files/0` | ZZ | 404 | 21 | no |
| 10 | Invalid id `x' OR 1=1--` | ZZ | 404 | 21 | no |
| 11 | Own app, file n=7 (absent) | ZZ | 404 | 21 | no |
| 12 | Unauth: other CV, own CV, job apps (UK + IE hosts, 6 requests) | none | 401 x6 | 27 | no |
| 13 | Own job applications JSON | ZZ | 200 | 529 | n/a |
| 14 | Own CV `uk:apply:4e186f34…/files/0` | ZZ | 200, application/msword, content-length 18432, attachment | not read | (headers only) |

404 (not 403) for other employers' ids matches the design (`routes/applications.js:12-13`, no id probing). IE employer session not tested (ZZ Test is UK-only).

## D3 token pages and third-party scripts: FAIL (Medium), live on both boards

- `/{uk,ie}/account/verify?t=` and `/{uk,ie}/account/register/verify?t=` (live, both boards) carry `<meta name="gj-ga4">` (G-ZFW03XQE2N UK, G-ZQPJGM484J IE) and load `/js/analytics.js`. For a visitor who has accepted analytics, it injects `googletagmanager.com/gtag/js` and `gtag('config')`, whose automatic page_view sends `page_location` = full URL incl. the live `?t=` token (valid 15 min) to Google. Referrer-Policy `same-origin` stops Referer leaks to third-party links/ads but not this.
- No other third-party script on these pages at load; outbound ad links are `href` only and get no Referer (same-origin policy).
- Staff code page `/api/staff-idp/authorize`: clean (CSP `default-src 'none'`, no script, `no-referrer`; code is typed, not in URL).

Source: `platform_worker/src/accounts/routes.js:113` (`htmlPage` passes `reqHost: url.hostname` into `shellCtx`, which emits GA via `render/pages.js:43-53` `analyticsCtx`). Token pages: `routes.js:316` `verifyPage`, `register.js:258` `registerVerifyPage`.

Proposed fix (not deployed): in `routes.js:113` pass `reqHost: ''` for account pages (all are noindex/private; gives the no-tracking shell), or at minimum add an `extra.noAnalytics` flag set by `verifyPage` and `registerVerifyPage`. Add a Worker test asserting no `gj-ga4` in any page whose URL carries `t=`. Re-check live with the curl in this file after deploy.
