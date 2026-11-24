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
| Legal (legal review pending, see facts list) | `/privacy` · `/cookies` · `/terms` · `/complaints` |
| Other | `404` page · `/admin/` (Decap CMS scaffold, noindex) · `sitemap.xml` · `robots.txt` · `manifest.webmanifest` |
| PDF guides (2 pages each, revealed after step 1) | `/assets/guides/first-time-buyer-checklist.pdf` · `selling-your-home-guide.pdf` · `repossession-free-help-guide.pdf` · (wholesaling guide withdrawn in fix round 1) |

## Architecture

- **Static build:** `node site/build/build.mjs` renders `site/content/*.json` + `content/blog/*.md` + `content/legal/*.md` into `site/public/` (gitignored). No framework; one stylesheet (`assets/css/site.css`), one site script (`assets/js/main.js`, ~10 KB), the hero module (`assets/js/hero.js`, ~30 KB) and three.js **r160 pinned from cdnjs** (`three.module.min.js` 0.160.0), lazy-loaded after first paint.
- **Asset builders (re-run only when inputs change):** `build/guides.mjs` (PDFs via Playwright `page.pdf`), `build/og.mjs` (1200x630 OG image), `qa/render_hero.mjs` (hero poster stills from the live scene), `qa/render_film.mjs` + ffmpeg (16 s brand film, see below).
- **Hero:** procedural Three.js scene, scroll-scrubbed over a 420svh pinned track (300svh on phones): foundation slab → 1,873 instanced bricks laid course by course with openings, white frames, navy front door, slate roof dropping in → house extrudes floor by floor into an 11-floor glass-and-brick tower with lit windows and a gold crown → camera cranes out over a street grid (roads, lane markings, pavements, ~1,036 houses on desktop / 342 on phones, 12 towers, ~970 trees, a park with pond, street lamps, 90 moving cars with head and tail lights) at dusk. 18 to 36 draw calls, DPR cap 1.75 (1.5 phones), PCFSoft shadows on desktop only, renders on demand, paused off-screen and in hidden tabs. Poster `assets/img/hero/hero-start.webp` (own render of frame 0) is the LCP fallback; `prefers-reduced-motion` gets `hero-still.webp` (own render of the final frame) and one static statement. No WebGL → poster stays.
- **Brand film (lead-page video slot):** `assets/video/afv-film.webm` + `.mp4` (16 s, 1280x720, no sound, rendered from the same scene; no AI video, no people). Poster = generated `hero-poster-800.webp`. Caption says a personal video from AFV is coming.
- **Backend:** Cloudflare Pages Functions + D1 `afv-enquiries` (region WEUR, id `5bc4be1a-6c93-44ce-8a3a-48a3a919df71`), binding `DB`, schema `site/migrations/0001_init.sql` (tables `enquiries`, `callbacks`, `events`).
  - `POST /api/enquiry`: validate (name, email, one of 7 categories), honeypot (`website` field: answers ok, stores nothing), Turnstile verify (required; see fix round 1), session-key dedupe (see fix round 1), rate limit 6 per ip_hash per 10 min, insert, return `{id, token}` (token = HMAC of id). Logs `form_complete`; Telegram alert in `waitUntil` (fails open).
  - `POST /api/callback {id, token, phone, best_time}`: HMAC check, phone check, upsert into `callbacks`, status `callback_requested`, then **immediate alerts in parallel**: email + Telegram. Email failure → a second Telegram message naming the failure. Identical resubmit returns `duplicate` with no second alert. Alert outcomes are written to `events` (`alert:callback:email:ok|fail`, `alert:callback:telegram:ok|fail`).
  - `POST /api/event`: `page_view` and `form_start` (cookieless, aggregated per minute in `event_counts`), in-memory rate limit. `GET /api/health`: D1 ping.
  - Alert recipient is a constant in `site/lib/common.js`: `ALERT_TO = 'debanjan@prodcraft.fyi'`. It is not configurable by env, so no other address can receive alerts.
- **Alert-email path actually shipped:** Gmail SMTP (`smtp.gmail.com:465`, implicit TLS, AUTH PLAIN) from the Pages Function using the npm package **`worker-mailer` 1.3.1** over Cloudflare `connect()` TCP sockets, credentials `GMAIL_SMTP_USER` / `GMAIL_SMTP_APP_PASSWORD`. **Not Resend.** Telegram via Bot API `sendMessage`.
- **Analytics actually shipped:** (1) first-party cookieless counters in D1 `events` (`page_view`, `form_complete`, `callback_request`, alert outcomes); (2) **Cloudflare Web Analytics** (cookieless beacon, site tag `894e3fd35d274f80bba0d32312511f5f`, created via API). **No GA4, no cookies, no ad pixels**, so no consent banner (stated on `/cookies`). UTM source/medium/campaign are stored on each enquiry row (first touch from the landing URL, no browser storage).
- **Security:** `_headers` CSP (self + cdnjs + challenges.cloudflare.com + Cloudflare Insights + Google Fonts), HSTS, nosniff, Referrer-Policy, Permissions-Policy, X-Frame-Options DENY, COOP; `/admin/*` has its own CSP for Decap (unpkg). No inline scripts or `style=""` attributes in shipped HTML. ip_hash = SHA-256 of IP with a secret salt that rotates daily, so it cannot follow a person across days (DAT-2 note: the brief asked for `ip_hash`; the memo prefers no IP beyond the rate-limit window; a daily-rotating hash is the compromise).
- **SEO:** canonical, OG/Twitter (`assets/img/og.jpg`), JSON-LD Organization (no address; areaServed = 11 places), per-area `Service` with `areaServed`, `Article` on guides, sitemap (31 URLs), robots (disallows /admin and /api).
- **Content editing:** copy lives in `site/content/*.json` and markdown. Decap CMS at `/admin/` is **config only**: GitHub backend + OAuth get wired at handover once AFV's own repository exists (`admin/config.yml` has `[afv-github-org]/[afv-website-repo]` and `[oauth-proxy-url]` placeholders). Collections: guides, legal pages, site settings, testimonials (real and consented only, with consent date and source), listings (NTSELAT material information fields).
- **Listings:** `content/listings.json` is empty → "No homes listed yet" + register form. Card/detail template prints NTSELAT Part A/B/C rows (`content/listing.schema.json`). **The build fails** if a listing lacks price, council tax band or tenure, or has photos without a source record.
- **Testimonials/case studies:** component kept, rendered only when `content/testimonials.json` has items (currently empty → nothing renders, no "coming soon").
- **Imagery:** generated photos from the imagery worker (`assets/img/gen/*.webp` + `-800` variants), alt text from its `manifest.json`, every alt prefixed "Illustrative image:". Client spec photos converted to `assets/img/spec/` as fallbacks. Note: `research/spec_images/logo.png` is actually a photo of a 1930s semi; the real logo is `photo_013.png` (403x403). Header/footer/favicon/icons are built from that file, trimmed and transparent (`assets/img/brand/`), plus a light variant for the navy footer.

## Fix round 1 (2026-11-24): what changed

Backlog: `qa/EYE_REVIEW_r1.md`, `board/PANEL_REVIEW_site_r1.md`, `board/BOARD_VERDICT_r1.md` (non-hero items; the home hero was rebuilt by a separate worker).

- **Pre-launch (A):** `content/site.json` `launch: false` → every page has `<meta name="robots" content="noindex, nofollow">`, `_headers` adds `X-Robots-Tag: noindex, nofollow` on `/*`, `robots.txt` is `Disallow: /`. The sitemap is still generated. Flip `launch` to `true` (and set `url`) only when AFV is live on its own domain.
- **No placeholders (B):** unknown facts are omitted or reworded; the build fails (exit 1) if any `public/**/*.html` or `public/**/*.pdf` (via `pdftotext`) matches `/\[[A-Z][^\]]{3,}\]/` or "to be confirmed". Facts to collect: see "Pre-launch facts needed from AFV" below.
- **Regulated pages (C):** `/property-wholesaling` and `/rentals` are built and reachable but `noindex` and out of the sitemap, even after launch, until `site.json` `registrations.redress_number` and `registrations.hmrc_aml` are filled. "Introduce you to a buyer" and agency phrasing removed; sell/repossession role is "we may make an offer to buy your home directly". Footer redress/AML line removed. The wholesaling PDF is withdrawn (it told readers to check registrations AFV does not hold); the selling guide's registration question now applies only to buyers who pass a property on.
- **Alerts (D):** step 1 = Telegram first, email if Telegram fails; repossession = `PRIORITY` on both channels. Callback = Telegram always + one alert email per enquiry (cap), email failure → Telegram notice. Every channel failure writes a `failed_alerts` row. No acknowledgement emails to enquirers; the on-screen confirmation lists what happens next, with no timescale.
- **Secrets + Turnstile (E):** no fallback secrets; missing `TOKEN_SECRET` / `IP_SALT` / `TURNSTILE_SECRET` → 503 + logged error + one Telegram config alert per isolate. Turnstile widget `afv-property-services` created via the API for `afv-property-services.pages.dev` (sitekey in `content/site.json`, public by design); `TURNSTILE_SECRET` set as a Pages production secret (applies from the next deploy). A failed token is rejected (403); a missing secret is rejected except in local dev (`AFV_DEV=1` **and** a localhost request). Callback: 5 writes per ip_hash per hour, 3 writes per enquiry.
- **Data (F):** migration `0002_stage2_ready.sql`: `followup_consent` (+ version, timestamp; separate unticked checkbox), `priority`, `contacted_at`, `outcome`, `outcome_at`, `session_key` + unique `dedupe_key` (same browser session + same content = same id; a new message is a new row), `callbacks.changes/alert_emails/updated_at`, `events.source`, new tables `event_counts` (page_view and form_start aggregated per minute, capped at `EVENT_WRITES_PER_MIN` = 20 increments per event per minute, so at most 28,800 writes/day each), `failed_alerts`, `rate_log`, `ops_state`.
- **Ops (G):** Worker `afv-ops` (`site/ops/`): every 15 min checks `/` and `/api/health` (new endpoint: D1 ping, no data), Telegram on first failure and on recovery; daily 03:10 UTC retention (`RETENTION_DAYS`, default 365, floor 30), `ip_hash` cleared after 2 days, `rate_log` purged after 2 days, a Time Travel restore point recorded in `ops_state.restore_points`, Telegram if any `failed_alerts` in the last 24 h; Monday 08:17 UTC heartbeat with counts only.
- **Legal (H):** privacy notice and cookies page rewritten to match what runs (Cloudflare hosting/D1/Turnstile/Web Analytics, Gmail alert email, Telegram alerts, ProdCraft as operator, referrer + campaign source stored, lawful bases per purpose, 12-month retention, transfers). Fonts are self-hosted (`assets/fonts/`, OFL), no Google request. "Draft for legal review" removed from public pages (legal review is a pre-launch item below). New `/complaints` page in the footer (redress escalation paragraph appears only when `registrations` are filled). Removed "same person… not a queue" and "Fees: none for buyers".
- **Visual (I):** map labels no longer collide; "Who we help" is an equal 4x2 grid, photos on all 8 cards, stronger scrim; footer logo no longer lazy (it was missing in full-page captures); lead-page film = own page photo as poster + gold play button, `<video controls>` created only on play, aligned to the text column; repossession page shows a still (no film) and links the free-help PDF directly in the help box, with the `h1` before the box. Marquee pauses on hover, focus and via a visible button (WCAG 2.2.2). Two-tone focus ring (navy outline + paper ring, ≥ 3:1 on light and dark). Forms have `method="post"` and an API `action`: without JavaScript the API answers with HTML (step 2 and confirmation), nothing goes into a URL.
- **Reproducibility (J):** `package.json` pins `playwright` 1.63.0, `wrangler` 4.167.0, `axe-core` 4.14.1 (devDependencies) plus `worker-mailer` 1.3.1; `build/pw.mjs` replaces the `../qa/pw.mjs` import for guides and OG image. Scripts: `build`, `build:guides`, `build:og`, `migrate:local`, `migrate:remote`, `dev`, `test`, `deploy`, `ops:deploy`. PDF footers are drawn in the page margin (`footerTemplate`), so they cannot overlap text.

## Fix round 2 (2026-11-24, final code fixes): what changed

Backlog: `qa/JEEVANA_LESSONS_AUDIT.md` FAIL items 1, 2 and 6 (item 5, the eye review, is a release step: see "Deploy & rollback").

- **Cache busting (audit #1, #2):** `build/build.mjs` `hashAssets()` rewrites every `/assets/...` URL it emits (CSS, JS, images, `srcset`, `poster`, `data-webm`/`data-mp4`, PDFs, fonts in `site.css`, icons in the manifest, `og:image`) to `?v=<first 10 hex of sha256(file contents)>`. Order: `hero.js` is hashed into the `import()` in `main.js` first, then `main.js` and `site.css` are hashed, so a hero change gives `main.js` a new URL too. The build fails if any page still has an asset URL without a 10-hex hash. `BUILD` (the date) is now used only for the sitemap `lastmod` and the footer year.
- **Cache policy (`build/static/_headers`):** HTML and everything outside `/assets/` get `Cache-Control: no-cache` (revalidate every visit); `/assets/*` gets `public, max-age=31536000, immutable` (the `! Cache-Control` line drops the `/*` value, so there is one header, not two). Rule: never link an `/assets/` file by hand without the build's `?v=`. A file linked from outside the site (an old email, a bookmark) without `?v=` can stay cached for up to a year, so give a changed guide PDF a new file name if it was ever sent out as a bare link.
- **Desktop column alignment (audit #6):** `.split` stretches its columns. At 801 px and up a photo column fills the row (image absolutely placed, `object-fit: cover`, min 320 px), so `/about` photo and text share top and bottom. Lead pages: the right column is the form plus a second illustrative photo (`lead_pages.json` `side_img`) that takes the remaining height (min 160 px) at 1200 px and up. Between 801 and 1199 px the gap under the form is too small for a photo (70 to 200 px), so the form card stretches to the text's bottom edge instead. Home areas map: top-aligned with its text. The founder portrait slot (`pages.json` `about.founder.photo`, a file under `assets/img/`, optional `photo_alt`) renders whole with `object-fit: contain`. Phones (800 px and below) stack, and the side photo is hidden there.
- **Ops via GitHub Actions:** `.github/workflows/afv_ops.yml` (`*/15 * * * *` plus `workflow_dispatch`, which defaults to a dry run) runs `site/ops/run.mjs` (Node 22, no dependencies). It uses the same dispatch code as the Worker (`ops/src/index.js`), with D1 reached through the Cloudflare D1 HTTP query API. Each run checks `/` and `/api/health`. The first run in UTC hour 03 runs retention, the first run in Monday's UTC hour 08 sends the heartbeat, and the `ops_runs` markers (migration 0003) stop a job running twice in its period. The window is the whole hour because GitHub schedules can start late. Alerts: site DOWN once, then RECOVERED. A failing job alerts once (`ops_state` `job_fail:<job>`), then sends RECOVERED. If D1 itself is unreachable, the alert goes out at most hourly. A failed job or an alert that could not be sent turns the run red. `--dry-run` probes, counts what retention would delete (`DELETE`/`UPDATE` become `SELECT COUNT(*)`), prints the Telegram text, and writes and sends nothing. `--offline` adds an empty in-memory D1 stand-in for a box without credentials. `--at <ISO>` simulates the run time. The `afv-ops` Worker stays optional: deploy it only when a cron slot is free, then disable the workflow so the jobs do not run twice. The markers would stop double retention, but uptime alerts could still double.
- **Lazy retention:** `functions/api/enquiry.js` deletes, after each new enquiry (in `waitUntil`), at most 50 of the oldest enquiries older than `RETENTION_DAYS` (Pages var, default 365, floor 30), together with their callbacks. It fails silently and is a backstop for the scheduled job.
- **Preview E2E:** `qa/e2e_live_r2.mjs` reads `BASE_URL` (an origin; default production).

## Env and secrets (names only, never values)

| Where | Name | Notes |
| --- | --- | --- |
| Pages production secret | `TOKEN_SECRET` | random; HMAC for the step-2 token. Missing → 503. |
| Pages production secret | `IP_SALT` | random; daily-rotating ip_hash. Missing → 503. |
| Pages production secret | `TURNSTILE_SECRET` | from the Turnstile widget `afv-property-services` (set 2026-11-24). Missing → 503. |
| Pages production secret | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | alert channel |
| Pages production secret | `GMAIL_SMTP_USER`, `GMAIL_SMTP_APP_PASSWORD` | alert email to `debanjan@prodcraft.fyi` only |
| Pages optional var | `ENQUIRY_RATE_MAX` (default 6 / 10 min / ip_hash), `EVENT_WRITES_PER_MIN` (default 20), `RETENTION_DAYS` (lazy retention, default 365, floor 30) | |
| Build (optional) | `TURNSTILE_SITEKEY` | overrides `site.json` `turnstile_sitekey` (local test key `1x00000000000000000000AA`) |
| GitHub Actions repo secrets (`afv_ops.yml`) | `CLOUDFLARE_API_TOKEN` (needs D1 edit on the account), `CLOUDFLARE_ACCOUNT_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | already in the repo. `SITE_URL`, `RETENTION_DAYS` and the D1 id come from `site/ops/wrangler.toml` (env `SITE_URL` / `RETENTION_DAYS` / `D1_DATABASE_ID` override them) |
| afv-ops Worker (optional, needs a free cron slot) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` secrets; `SITE_URL`, `RETENTION_DAYS` vars | `wrangler secret put` in `site/ops`; vars in `site/ops/wrangler.toml` |
| Tests only | `CF_API_BASE` (127.0.0.1 mock only) | ignored unless it is a 127.0.0.1 URL |
| Local dev only | `AFV_DEV=1`, `TELEGRAM_API_BASE` (127.0.0.1 mock only), `MOCK_EMAIL` | ignored unless `AFV_DEV=1`; never set in production |
| Deploy | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | |

## Deploy / re-run

```
cd deliverables/afv_property_2026-11-24/site
npm ci                                  # pinned devDependencies (playwright, wrangler, axe-core) + worker-mailer
npx playwright install chromium         # only for build:guides / build:og / QA
npm run build                           # -> public/ (fails on any visible placeholder)
npm run migrate:remote                  # applies 0002/0003 once; re-running is a no-op
npm run deploy:preview                  # preview first (see "Deploy & rollback"); `npm run deploy` = production
npm run ops:dry-run                     # optional: what the next ops run would do (needs the Cloudflare env vars, or add --offline)
```

Ops need no deploy step: `.github/workflows/afv_ops.yml` starts running once it is on the default branch. Check its first runs in the Actions tab (Run workflow defaults to dry run). The optional Worker: `cd ops && npx wrangler secret put TELEGRAM_BOT_TOKEN && npx wrangler secret put TELEGRAM_CHAT_ID && npx wrangler deploy`, only with a free cron slot, and then disable the workflow.

After deploy: confirm the live HTML has `data-sitekey`, `/api/health` returns `{"ok":true}`, the response headers carry `X-Robots-Tag: noindex, nofollow` and `Cache-Control: no-cache`, and `site.css?v=…` returns `public, max-age=31536000, immutable`.

## Deploy & rollback

1. **Commit first** (the deploy hook blocks dirty deploys). Note the commit hash.
2. **Preview:** `npx wrangler pages deploy public --project-name afv-property-services --branch preview` (or `npm run deploy:preview`, which builds first). Wrangler prints the preview URLs (`https://<hash>.afv-property-services.pages.dev` and the branch alias `https://preview.afv-property-services.pages.dev`).
   - Preview shares the production D1 (`afv-enquiries`, top-level binding in `wrangler.toml`), so test rows land in production data: mark them `status='test'`.
   - Pages secrets are per environment. Until `TOKEN_SECRET`, `IP_SALT`, `TURNSTILE_SECRET`, `TELEGRAM_*` and `GMAIL_*` are set for **preview** (`npx wrangler pages secret put <NAME> --project-name afv-property-services --env preview`), the preview forms answer 503. Pages stay viewable either way. The Turnstile widget must allow the preview hostname, or the widget fails there.
   - Pre-launch, `noindex` applies to preview as well.
3. **Eye review on the preview URL** (`/human-eye-test`: Pixel 7, iPhone 13, 1440 laptop, full scroll, fresh context, hero at its scroll stops). Optional form E2E: `BASE_URL=https://preview.afv-property-services.pages.dev node qa/e2e_live_r2.mjs` (writes one row: mark it test). Ship only on PASS. Never send a preview link to the client before that.
4. **Production, only after the eye review passes:** `npm run deploy` (`--branch main`). Record `Rollback target: <previous deployment id> @ <commit>` here at each production deploy (list: Cloudflare dashboard → Pages → afv-property-services → Deployments, or `npx wrangler pages deployment list --project-name afv-property-services`).
5. **Rollback:** Pages → afv-property-services → Deployments → pick the last good production deployment → "Rollback to this deployment" (instant, no rebuild). Pages Functions and `_headers` roll back with it. D1 does not: if a migration ran, restore with Time Travel (runbook below). Because HTML is `no-cache` and every asset URL is content-hashed, a rollback reaches every visitor on their next page load. Their browsers still hold the old assets under the old URLs.

Current production (from the audit): `86fe767d` @ `2a17c00` (hero r6). Earlier: `4b9297d4` @ `9077f89`, `6e51f726` @ `d0804e3`.

## Runbook

- **Site down alert (Telegram "AFV website DOWN"):** open `/` and `/api/health`. `db: error` → check D1 status in the Cloudflare dashboard. HTML failing → check the latest Pages deployment; roll back in Pages → Deployments → previous → "Rollback". A "RECOVERED" message follows automatically.
- **"AFV alerts check: N alert delivery failure(s)":** `npx wrangler d1 execute afv-enquiries --remote --command "SELECT enquiry_id, kind, channel, error, ts FROM failed_alerts ORDER BY id DESC LIMIT 20"`; contact those enquirers from D1; fix the channel (Telegram token, Gmail app password).
- **Form returns 503 "temporarily unavailable":** a secret is missing (`wrangler pages secret list --project-name afv-property-services`), or D1 is failing. Set the secret, then redeploy (Pages secrets apply on the next deployment).
- **"afv-ops job <name> FAILED" / red `afv-ops` run in GitHub Actions:** open the run log (Actions → afv-ops). `D1 API HTTP 401/403` means the `CLOUDFLARE_API_TOKEN` repo secret has expired or lacks D1 edit. Credentials missing → exit 2. A "RECOVERED" message follows once the job succeeds. To preview without changing anything, use Run workflow with dry run ticked.
- **Restore D1 (Time Travel):** pick a timestamp from `ops_state.restore_points` (daily, UTC hour 03) or any minute in the retention window. `npx wrangler d1 time-travel info afv-enquiries --timestamp=<ISO>` shows the bookmark; `npx wrangler d1 time-travel restore afv-enquiries --timestamp=<ISO>` restores in place (it prints an undo bookmark: keep it). Rehearse once on a scratch copy before relying on it. For an offline copy: `npx wrangler d1 export afv-enquiries --remote --output=afv-backup.sql` (contains personal data: store encrypted, never in git).
- **Record an outcome:** `UPDATE enquiries SET contacted_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'), outcome = '<no_answer|not_interested|offer_made|referred_free_advice|completed|spam>', outcome_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = <id>`.
- **Erase a person (rights request):** `DELETE FROM callbacks WHERE enquiry_id IN (SELECT id FROM enquiries WHERE email = '<email>'); DELETE FROM enquiries WHERE email = '<email>';`
- **Go live:** fill the facts below, set `launch: true` and the real `url` in `content/site.json`, rebuild, deploy, re-check `robots.txt` and headers.

## Local test

Three `wrangler pages dev` instances on one `--persist-to` dir (run `wrangler d1 migrations apply afv-enquiries --local --persist-to <dir>` first) plus the Telegram mock (`qa/` notes in `qa/fix_r1_api.mjs` header): A with `AFV_DEV=1`, `TOKEN_SECRET`, `IP_SALT`, `TURNSTILE_SECRET=1x0000000000000000000000000000000AA`, `TELEGRAM_API_BASE=http://127.0.0.1:8799`, `MOCK_EMAIL=ok`; B the same with `TURNSTILE_SECRET=2x0000000000000000000000000000000AA`; C with no secrets. Build with `TURNSTILE_SITEKEY=1x00000000000000000000AA` for local runs, then rebuild without it before deploying. Ops (GitHub Actions path): `node qa/ops_dispatch_test.mjs` (offline: mock site, mock D1 HTTP API on in-memory SQLite, mock Telegram) and `node site/ops/run.mjs --dry-run --offline [--at <ISO>]`. Worker path: `cd site/ops && npx wrangler dev --test-scheduled --persist-to <dir> --var SITE_URL:http://127.0.0.1:<port> ...`, then `curl "127.0.0.1:<port>/__scheduled?cron=10+3+*+*+*"`.

## Test evidence

**Fix round 2 (local, 2026-11-24):**
- Browser suite `qa/functional.mjs --forms` against `wrangler pages dev` → `qa/results_final_local.json`: **167/167**, with these new checks. HTML is `no-cache`. Every asset URL on `/` carries a 10-hex hash. Hashed CSS is `public, max-age=31536000, immutable` (a single header). The `hero.js` `import()` is hashed and its `?v` equals sha256(hero.js). Column alignment holds at 1440, 1280 and 1024 px: `/about` photo and text top and bottom differ by 0 px, and the photo fills its frame with cover. All 6 lead pages differ by 0 px top and bottom (side photo 183 to 397 px at 1280 and 1440, form card stretched at 1024). The home areas map is 0 px from its text. The founder slot is `contain`. Also: 0 console errors on desktop, iPhone 13, Pixel 7 and reduced motion; axe 0 serious or critical issues.
- API suite `qa/fix_r1_api.mjs` → `qa/results_final_api.json`: **43/43**. The 3 new checks: lazy retention deletes 50 of 55 expired rows, oldest first, with their callbacks, and keeps recent rows.
- Ops `qa/ops_dispatch_test.mjs`: **29/29** (offline mocks). Covers due() hour windows (03:59 still daily, Monday 08:47 weekly), once-per-period markers, the first run late in the hour, job-failure alert once then RECOVERED, site DOWN once then RECOVERED, and `run.mjs --dry-run` against a mock D1 HTTP API: it reports "would change 1 row(s)", deletes nothing, writes no marker and sends nothing. With no credentials it exits 2.
- Cache-busting proof (temp copy): a one-byte change to `site.css` changed only `site.css?v` (1 of 47 distinct hashed URLs). A change to `hero.js` changed `hero.js` and `main.js` only. An unchanged rebuild is byte-identical in every `?v`.
- `npm run build` placeholder gate: PASS. Negative test (`legal_name` = `[Registered company name]`) → exit 1 on 32 files. Hallmark `qa/lint.sh`: PASS, 32 pages, 0 FAIL (the hero mask `#000` was moved to the existing `--mask` token).

**Fix round 1 (local, 2026-11-24):**
- `npm run build`: PASS incl. the placeholder gate; negative test (a `[Registered company name]` value) fails the build with exit 1 on 32 files. `launch: true` dry build checked: robots `Allow`, no X-Robots-Tag, regulated pages still noindex and out of the sitemap.
- API suite `qa/fix_r1_api.mjs` → `qa/results_fix_r1_api.json`: **40/40** (Turnstile pass/fail/missing token with the test keys, 503 for missing secrets on all three endpoints, session_key dedupe incl. "second distinct message is stored", consent stored with version, PRIORITY on both channels, Telegram failure → email fallback + `failed_alerts` row, callback cap 3 writes + 1 alert email, per-IP callback limit, enquiry rate limit, no-JS HTML flow, event allow-list + per-minute write guard + source).
- Browser suite `qa/functional.mjs --forms` → `qa/results_local_r1.json`: **129/129** (29 sitemap pages, 0 console errors on desktop/iPhone 13/Pixel 7/reduced motion, axe-core WCAG 2.2 AA **0 serious/critical** on 8 key pages x 2 devices, no Google Fonts requests, no visible placeholders, meta noindex + complaints link on every page, two-step flow on 3 devices, forms POST to the API, film poster/play, marquee pause, 4x2 grid, map labels). That run used a build without a sitekey (server Turnstile in dev-skip mode); the earlier run with the Turnstile test widget passed widget + two-step on all 3 devices (`qa/results_local_r1_turnstile_run.txt`); a later repeat got HTTP 400 from challenges.cloudflare.com through the sandbox proxy.
- Migration 0002 applied to a fresh local D1 and to a copy of the round-0 local data; re-apply = "No migrations to apply".
- `afv-ops` (`wrangler dev --test-scheduled`): uptime up → silent; down → one alert; still down → no repeat; back up → RECOVERED; daily → deleted a 2024 test enquiry + its callback, recorded a restore point, alerted on 1 failed alert; weekly → counts-only heartbeat.
- Hallmark gate `bash qa/lint.sh`: PASS, 32 pages, 0 FAIL, 0 REFLEX.
- Guide PDFs: page footers sit in the bottom margin; measured gap between body text and footer on page 2 is 279-378 pt (`pdftotext -bbox`). Page renders at scale 1 for an eye check: `qa/screens/pdf/*.png` (not committed: `*.png` is gitignored).

**Round 0:**

See `qa/results_local.json`, `qa/results_live.json`, `qa/e2e_live_result.json`, `qa/transfer_home_live.json`, screenshots in `qa/screens/` (deviceScaleFactor 1; not reviewed by this worker).

- **Live E2E (real browser form, production, 2026-11-24 09:17 UTC)** `qa/e2e_live_result.json`: `/sell-a-home?utm_source=qa…`, name "TEST — ProdCraft QA". Step 1 saved enquiry **id 2** (page, category `selling`, UTM qa/e2e/live, 32-char ip_hash) in 1.6 s; step 2 saved the callback (07700 900000, "Any time") in 2.4 s. D1 `events`: `form_complete`, `alert:enquiry:telegram:ok`, `callback_request`, **`alert:callback:email:ok`** (Gmail SMTP accepted, ~1.5 s after the callback) and **`alert:callback:telegram:ok`** (Telegram 200). Rows **1 and 2** (both QA) are kept with `status='test'`.
- **Live suite** `qa/results_live.json`: **82/82 pass**: 31 sitemap pages HTTP 200, 404 page, `_redirects`, security headers, 4 PDFs, API validation (bad email 422, unknown category 422, honeypot stores nothing, bad token 403, GET 405), 0 console errors and 0 CSP violations on all 31 pages at desktop 1440 and 8 key pages at iPhone 13, Pixel 7 and Pixel 7 reduced-motion, no horizontal overflow, tap targets ≥ 40 px, inputs ≥ 16 px, axe-core WCAG 2.2 AA **0 serious/critical** on 8 key pages (desktop + iPhone 13), LCP element = hero poster image, 3D hero initialises on desktop and phones, statements change at 5/50/95 % (0,1,2), draw calls 36, mobile callback bar appears after the hero, reduced motion = poster + one statement + no WebGL, category selector exactly the 7 values, `?category=` preselect, repossession help box above the form with 6 links, banned-claim grep clean, no ad pixels.
- **Local suite with forms** (`wrangler pages dev`, local D1) `qa/results_local.json`: **97/97 pass**, adds: duplicate submit returns the same id, callback repeat is idempotent (no second alert), bad phone 422, two-step browser flow on `/first-time-buyers` at desktop, iPhone 13 and Pixel 7 (step 1 saves, guide link appears, step 2 confirms).
- **Budget** `qa/transfer_home_live.json` (desktop, full scroll, live): 899 KB total over 22 requests; hero/photo imagery 600 KB; **everything else 299 KB** (three.js 133 KB, fonts 93 KB) against the 1.2 MB budget.
- **Hallmark gate** (`bash qa/lint.sh`): PASS, 31 pages, 0 FAIL, 0 REFLEX, no waivers (static tier; render tier not run).
- Screenshots: `qa/screens/` (62 PNGs: hero at 0/30/55/95 %, every key page top + full page at desktop 1440, iPhone 13, Pixel 7, reduced motion, form-done states).

## Pre-launch facts needed from AFV

Nothing below shows on the site as a placeholder: each item is omitted or reworded until AFV supplies it. Fill the named field and rebuild.

1. Registered company name, number and registered office (rename from AFV Investment Ltd pending) → `site.json` `legal_name` (footer, PDF footers).
2. Redress scheme name + membership number, and HMRC AML registration (if AFV will do agency, sourcing or lettings work) → `site.json` `registrations`. Until both numbers exist, `/property-wholesaling` and `/rentals` stay noindex and out of the sitemap, and `/complaints` shows no redress step.
3. AFV's confirmed role per service (direct buyer only? lettings? sourcing?) and any fees (memo Q1). Current copy says only "we may make an offer to buy your home directly" and "any fee is set out in writing before you commit".
4. Callback timescale / SLA and out-of-hours handling (memo Q7). Current confirmation promises no timescale.
5. Whether "one point of contact" is true (removed until confirmed).
6. Business email address → `site.json` `contact_email` (contact page, privacy notice contact route; today the contact form is the route).
7. Facebook and Instagram URLs → `site.json` `social`.
8. Axel's surname, role title, biography and photo → `pages.json` `about.founder`.
9. ICO registration number (data protection fee paid?) → privacy notice.
10. Retention period agreed by AFV (site says 12 months; `RETENTION_DAYS` = 365 in `site/ops/wrangler.toml`).
11. Local market notes per area, written from AFV's own experience (the area pages now omit them).
12. Legal review of the privacy notice, cookies page, terms and complaints page (including the international-transfer wording for Telegram, Google and Cloudflare) before launch.
13. Decap CMS: AFV GitHub org/repo and OAuth proxy URL (`admin/config.yml`; not shown on public pages).
14. Vector logo (only a 403 px raster exists), and a real welcome video per lead page if wanted (the slot plays the rendered brand film; repossession shows a still).
15. A business domain (then set `launch: true`, `url`, add the domain to the Turnstile widget and `SITE_URL` in `site/ops/wrangler.toml`).

## Known gaps

- Ops run from GitHub Actions (`afv_ops.yml`). Not yet tested against the live D1 HTTP API from GitHub: after merge, run the workflow once by hand (dry run, the default) and check that it lists the retention counts. `CLOUDFLARE_API_TOKEN` needs D1 edit rights. GitHub can delay scheduled runs by 5 to 30 minutes or more under load, and it disables schedules after 60 days without repository activity. The `afv-ops` Worker is the optional alternative once a cron slot is free.
- Preview deployments have no Pages secrets yet, so their forms answer 503 (see "Deploy & rollback").
- `TURNSTILE_SECRET` is already set on Pages production; it takes effect with the next deployment, which must carry the sitekey (`npm run build` reads it from `site.json`). Deploy the committed build promptly.
- D1 Time Travel restore has not been rehearsed against the remote database (documented above; do it once on a scratch copy).
- Page-view counts above 20 per minute per event are dropped by the write guard (undercount only at very high traffic).
- Quote alignment (Resend → Gmail SMTP, GA4 → cookieless counters + Cloudflare Web Analytics) is still open from round 0.
