# AFV Property Services: Phase 1 website HANDOFF (2026-11-24)

**Live:** https://afv-property-services.pages.dev/ (Cloudflare Pages project `afv-property-services`, production branch `main`)
**Source:** `deliverables/afv_property_2026-11-24/site/` · **QA:** `deliverables/afv_property_2026-11-24/qa/`
**Built by:** ProdCraft site worker. Source of truth for facts: `research/client_facts.md`, `board/ADVISORY_MEMO_phase1.md`.

## Pages (32 HTML pages, clean URLs)

| Group | URLs |
| --- | --- |
| Core | `/` · `/about` · `/sell-your-home` · `/homes-for-sale` · `/areas` · `/blog` · `/contact` |
| Areas (11, grouped by 4 regions) | `/areas/leiston` · `/areas/saxmundham` (East Suffolk) · `/areas/old-oak-common` · `/areas/north-acton` (West London) · `/areas/balsall-common` · `/areas/solihull` · `/areas/birmingham-airport-and-the-nec` · `/areas/hs2-interchange` · `/areas/washwood-heath` · `/areas/birmingham-curzon-street` (West Midlands) · `/areas/sellafield` (West Cumbria) |
| Guides (3) | `/blog/possession-claim-letter-free-help` · `/blog/questions-to-ask-quick-sale-buyer` · `/blog/first-time-buyer-checklist` |
| Lead pages (6, no main nav) | `/first-time-buyers` · `/buy-a-home` · `/sell-a-home` · `/property-wholesaling` · `/facing-repossession` · `/rentals` |
| Legal (drafts, marked for legal review) | `/privacy` · `/cookies` · `/terms` |
| Other | `404` page · `/admin/` (Decap CMS scaffold, noindex) · `sitemap.xml` · `robots.txt` · `manifest.webmanifest` |
| PDF guides (2 pages each, revealed after step 1) | `/assets/guides/first-time-buyer-checklist.pdf` · `selling-your-home-guide.pdf` · `repossession-free-help-guide.pdf` · `property-wholesaling-guide.pdf` |

## Architecture

- **Static build:** `node site/build/build.mjs` renders `site/content/*.json` + `content/blog/*.md` + `content/legal/*.md` into `site/public/` (gitignored). No framework; one stylesheet (`assets/css/site.css`), one site script (`assets/js/main.js`, ~10 KB), the hero module (`assets/js/hero.js`, ~30 KB) and three.js **r160 pinned from cdnjs** (`three.module.min.js` 0.160.0), lazy-loaded after first paint.
- **Asset builders (re-run only when inputs change):** `build/guides.mjs` (PDFs via Playwright `page.pdf`), `build/og.mjs` (1200x630 OG image), `qa/render_hero.mjs` (hero poster stills from the live scene), `qa/render_film.mjs` + ffmpeg (16 s brand film, see below).
- **Hero:** procedural Three.js scene, scroll-scrubbed over a 420svh pinned track (300svh on phones): foundation slab → 1,873 instanced bricks laid course by course with openings, white frames, navy front door, slate roof dropping in → house extrudes floor by floor into an 11-floor glass-and-brick tower with lit windows and a gold crown → camera cranes out over a street grid (roads, lane markings, pavements, ~1,036 houses on desktop / 342 on phones, 12 towers, ~970 trees, a park with pond, street lamps, 90 moving cars with head and tail lights) at dusk. 18 to 36 draw calls, DPR cap 1.75 (1.5 phones), PCFSoft shadows on desktop only, renders on demand, paused off-screen and in hidden tabs. Poster `assets/img/hero/hero-start.webp` (own render of frame 0) is the LCP fallback; `prefers-reduced-motion` gets `hero-still.webp` (own render of the final frame) and one static statement. No WebGL → poster stays.
- **Brand film (lead-page video slot):** `assets/video/afv-film.webm` + `.mp4` (16 s, 1280x720, no sound, rendered from the same scene; no AI video, no people). Poster = generated `hero-poster-800.webp`. Caption says a personal video from AFV is coming.
- **Backend:** Cloudflare Pages Functions + D1 `afv-enquiries` (region WEUR, id `5bc4be1a-6c93-44ce-8a3a-48a3a919df71`), binding `DB`, schema `site/migrations/0001_init.sql` (tables `enquiries`, `callbacks`, `events`).
  - `POST /api/enquiry`: validate (name, email, one of 7 categories), honeypot (`website` field: answers ok, stores nothing), Turnstile verify when `TURNSTILE_SECRET` is set (skipped + logged when unset), idempotent (same email + page within 10 min returns the same id), rate limit 6 per ip_hash per 10 min, insert, return `{id, token}` (token = HMAC of id). Logs `form_complete`; Telegram alert in `waitUntil` (fails open).
  - `POST /api/callback {id, token, phone, best_time}`: HMAC check, phone check, upsert into `callbacks`, status `callback_requested`, then **immediate alerts in parallel**: email + Telegram. Email failure → a second Telegram message naming the failure. Identical resubmit returns `duplicate` with no second alert. Alert outcomes are written to `events` (`alert:callback:email:ok|fail`, `alert:callback:telegram:ok|fail`).
  - `POST /api/event`: `page_view` only (cookieless counter), in-memory rate limit.
  - Alert recipient is a constant in `site/lib/common.js`: `ALERT_TO = 'debanjan@prodcraft.fyi'`. It is not configurable by env, so no other address can receive alerts.
- **Alert-email path actually shipped:** Gmail SMTP (`smtp.gmail.com:465`, implicit TLS, AUTH PLAIN) from the Pages Function using the npm package **`worker-mailer` 1.3.1** over Cloudflare `connect()` TCP sockets, credentials `GMAIL_SMTP_USER` / `GMAIL_SMTP_APP_PASSWORD`. **Not Resend.** Telegram via Bot API `sendMessage`.
- **Analytics actually shipped:** (1) first-party cookieless counters in D1 `events` (`page_view`, `form_complete`, `callback_request`, alert outcomes); (2) **Cloudflare Web Analytics** (cookieless beacon, site tag `894e3fd35d274f80bba0d32312511f5f`, created via API). **No GA4, no cookies, no ad pixels**, so no consent banner (stated on `/cookies`). UTM source/medium/campaign are stored on each enquiry row (first touch from the landing URL, no browser storage).
- **Security:** `_headers` CSP (self + cdnjs + challenges.cloudflare.com + Cloudflare Insights + Google Fonts), HSTS, nosniff, Referrer-Policy, Permissions-Policy, X-Frame-Options DENY, COOP; `/admin/*` has its own CSP for Decap (unpkg). No inline scripts or `style=""` attributes in shipped HTML. ip_hash = SHA-256 of IP with a secret salt that rotates daily, so it cannot follow a person across days (DAT-2 note: the brief asked for `ip_hash`; the memo prefers no IP beyond the rate-limit window; a daily-rotating hash is the compromise).
- **SEO:** canonical, OG/Twitter (`assets/img/og.jpg`), JSON-LD Organization (no address; areaServed = 11 places), per-area `Service` with `areaServed`, `Article` on guides, sitemap (31 URLs), robots (disallows /admin and /api).
- **Content editing:** copy lives in `site/content/*.json` and markdown. Decap CMS at `/admin/` is **config only**: GitHub backend + OAuth get wired at handover once AFV's own repository exists (`admin/config.yml` has `[afv-github-org]/[afv-website-repo]` and `[oauth-proxy-url]` placeholders). Collections: guides, legal pages, site settings, testimonials (real and consented only, with consent date and source), listings (NTSELAT material information fields).
- **Listings:** `content/listings.json` is empty → "No homes listed yet" + register form. Card/detail template prints NTSELAT Part A/B/C rows (`content/listing.schema.json`). **The build fails** if a listing lacks price, council tax band or tenure, or has photos without a source record.
- **Testimonials/case studies:** component kept, rendered only when `content/testimonials.json` has items (currently empty → nothing renders, no "coming soon").
- **Imagery:** generated photos from the imagery worker (`assets/img/gen/*.webp` + `-800` variants), alt text from its `manifest.json`, every alt prefixed "Illustrative image:". Client spec photos converted to `assets/img/spec/` as fallbacks. Note: `research/spec_images/logo.png` is actually a photo of a 1930s semi; the real logo is `photo_013.png` (403x403). Header/footer/favicon/icons are built from that file, trimmed and transparent (`assets/img/brand/`), plus a light variant for the navy footer.

## Env and secrets (names only)

Pages secrets (production, set with `wrangler pages secret bulk`, values never printed): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GMAIL_SMTP_USER`, `GMAIL_SMTP_APP_PASSWORD`, `TOKEN_SECRET` (random), `IP_SALT` (random). Optional, not set: `TURNSTILE_SECRET` (server) and build-time `TURNSTILE_SITEKEY` (widget renders only when set). Deploy: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.

## Deploy / re-run

```
cd deliverables/afv_property_2026-11-24/site
npm i                                   # worker-mailer for the Functions bundle
node build/build.mjs                    # -> public/
npx wrangler@4 d1 migrations apply afv-enquiries --remote   # idempotent
npx wrangler@4 pages deploy public --project-name afv-property-services --branch main --commit-dirty=true
```
The redteam hook only lets `wrangler pages deploy` run from committed source: commit `site/` first.

## Test evidence

See `qa/results_local.json`, `qa/results_live.json`, `qa/e2e_live_result.json`, `qa/transfer_home_live.json`, screenshots in `qa/screens/` (deviceScaleFactor 1; not reviewed by this worker).

- **Live E2E (real browser form, production, 2026-11-24 09:17 UTC)** `qa/e2e_live_result.json`: `/sell-a-home?utm_source=qa…`, name "TEST — ProdCraft QA". Step 1 saved enquiry **id 2** (page, category `selling`, UTM qa/e2e/live, 32-char ip_hash) in 1.6 s; step 2 saved the callback (07700 900000, "Any time") in 2.4 s. D1 `events`: `form_complete`, `alert:enquiry:telegram:ok`, `callback_request`, **`alert:callback:email:ok`** (Gmail SMTP accepted, ~1.5 s after the callback) and **`alert:callback:telegram:ok`** (Telegram 200). Rows **1 and 2** (both QA) are kept with `status='test'`.
- **Live suite** `qa/results_live.json`: **82/82 pass**: 31 sitemap pages HTTP 200, 404 page, `_redirects`, security headers, 4 PDFs, API validation (bad email 422, unknown category 422, honeypot stores nothing, bad token 403, GET 405), 0 console errors and 0 CSP violations on all 31 pages at desktop 1440 and 8 key pages at iPhone 13, Pixel 7 and Pixel 7 reduced-motion, no horizontal overflow, tap targets ≥ 40 px, inputs ≥ 16 px, axe-core WCAG 2.2 AA **0 serious/critical** on 8 key pages (desktop + iPhone 13), LCP element = hero poster image, 3D hero initialises on desktop and phones, statements change at 5/50/95 % (0,1,2), draw calls 36, mobile callback bar appears after the hero, reduced motion = poster + one statement + no WebGL, category selector exactly the 7 values, `?category=` preselect, repossession help box above the form with 6 links, banned-claim grep clean, no ad pixels.
- **Local suite with forms** (`wrangler pages dev`, local D1) `qa/results_local.json`: **97/97 pass**, adds: duplicate submit returns the same id, callback repeat is idempotent (no second alert), bad phone 422, two-step browser flow on `/first-time-buyers` at desktop, iPhone 13 and Pixel 7 (step 1 saves, guide link appears, step 2 confirms).
- **Budget** `qa/transfer_home_live.json` (desktop, full scroll, live): 899 KB total over 22 requests; hero/photo imagery 600 KB; **everything else 299 KB** (three.js 133 KB, fonts 93 KB) against the 1.2 MB budget.
- **Hallmark gate** (`bash qa/lint.sh`): PASS, 31 pages, 0 FAIL, 0 REFLEX, no waivers (static tier; render tier not run).
- Screenshots: `qa/screens/` (62 PNGs: hero at 0/30/55/95 %, every key page top + full page at desktop 1440, iPhone 13, Pixel 7, reduced motion, form-done states).

## Placeholders to collect from AFV (all visible on the site in [brackets])

1. `[Registered company name, number and office]` (rename from AFV Investment Ltd pending) — footer, privacy, terms, PDFs.
2. `[Redress scheme membership number]` and `[HMRC AML registration]` — footer on every page, terms, sell/wholesaling guides.
3. AFV's role per service: `[role to be confirmed]` on Sell your home, Sell a home, Property wholesaling, Facing repossession, Buy a home, First-time buyers, Rentals, About (memo Q1).
4. Fees: `[to be confirmed]` / `[sourcing fee to be confirmed]` on each lead page and Sell your home; "none for buyers [to be confirmed]".
5. `[Callback timescale to be confirmed by AFV]` in the step-2 text (memo Q7).
6. `[Business email address, being set up]` — contact page, privacy.
7. `[Facebook and Instagram links]` — footer (set `content/site.json` → `social`).
8. `Axel [surname]`, `[Role title]`, `[Founder biography and photo]` — About.
9. `[ICO registration number]`, `[Retention period]`, `[List of processors]` — privacy notice.
10. `[Complaints procedure link]` — terms.
11. `[Local market notes for <area>]` — each of the 11 area pages.
12. Decap: `[afv-github-org]/[afv-website-repo]`, `[oauth-proxy-url]`.
13. Vector logo (only a 403 px raster exists).
14. A real welcome video per lead page (slot currently plays the rendered brand film).

## Known gaps

- Legal pages are drafts for legal review; privacy notice needs the ICO-listed contents once AFV confirms controller details.
- Pages offering sourcing/wholesaling, agency or lettings are live with placeholders; per memo C.2 they should be held back or confirmed before public launch (registrations).
- Turnstile is wired but off (no site key yet). Honeypot + rate limit active.
- Retention job, D1 backup/restore and uptime monitor (memo items 20, DAT-3/4) are not built in Phase 1.
- Hallmark render tier not run (puppeteer-core not installed); static sloplint gate PASS.
- Fonts (Fraunces, Manrope) load from Google Fonts; sandbox screenshots may show fallback fonts.
- The quote currently says Resend for alert email and GA4 for analytics; the build ships Gmail SMTP via worker-mailer and cookieless D1 counters + Cloudflare Web Analytics. Align the quote to the build.
- Test rows in D1 are kept with `status='test'` (ids listed in the evidence section).
