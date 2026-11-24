# Panel review: AFV Phase-1 website, round 1

Date: 2026-11-24. Deliverable: live site https://afv-property-services.pages.dev/ (30 URLs in `/sitemap.xml`; the brief said 31, the live sitemap lists 30) and source `site/content/*.json`, `site/content/blog/*.md`, `site/content/legal/*.md`, `site/functions/api/*.js`, `site/lib/common.js`, `site/build/build.mjs`, `site/public/_headers`.
Contract line: "professional website that explains services, shows where they operate, generates property enquiries ... six lead-capture pages ... save the enquiry BEFORE asking for a callback number ... immediate email alert when a callback is requested" (`research/client_facts.md` Spec §1-§3).
Method: all 30 URLs fetched with curl (HTML + response headers); source read; outbound links HEAD-checked. No form submitted, no POST to `/api`. `qa/` and `HANDOFF.md` not read. Model-run lenses, not legal advice.

Summary: **2 PASS / 8 FAIL.** Copy claims are clean: no speed, cash, price, review or statistic claims; illustrative images are labelled; testimonials are hidden. What blocks launch is regulatory exposure: estate-agency, sourcing and lettings routes are live and indexable before any redress or AML registration. Two technical gaps go with it: Turnstile is not running, and the cookies page says "no tracking scripts" while two third-party scripts load.

---

## Spec compliance matrix (client_facts §2-§5)

| Requirement | Status | Evidence |
|---|---|---|
| Core pages: Home, About, Sell Your Home, Homes for Sale, Areas, Blog, Contact | Met | All return 200; Blog is labelled "Guides" in nav (`site.json:33`) |
| 11 areas, each shown | Met | `/areas/*` 11 pages, 200 |
| Enquiry category selector (7 categories) | Met | `/contact` `<select name=category>`: Buying … Contractor enquiries |
| Facebook / Instagram links | Not met (placeholder) | footer "[Facebook and Instagram links]" (`site.json:13`), Q13 open |
| Client updates content themselves | Not met yet | `/admin/` loads Decap but `admin/config.yml:5` `repo: "[afv-github-org]/[afv-website-repo]"`: cannot log in until handover |
| Space for testimonials / case studies | Met (hidden until real) | `build.mjs:238` renders only when `testimonials.json` has items; currently `{ "items": [] }` |
| 6 lead pages, own link | Met | `/first-time-buyers`, `/buy-a-home`, `/sell-a-home`, `/property-wholesaling`, `/facing-repossession`, `/rentals` |
| Short video on each | Partly met | One shared clip on all six: "A short animated film about AFV Property Services (no sound). A personal video from AFV is coming soon." |
| Form: name, email, optional message | Met | lead-page step 1 = name, email, message (+ hidden category) |
| Save before asking for phone | Met in code | `functions/api/enquiry.js:93` inserts row; step 2 only after `j.ok` (`main.js:166-171`) |
| Immediate email alert on callback | Met in code, not verified live | `functions/api/callback.js:22` email + Telegram in parallel |
| Downloadable guide where relevant | Met (4 of 6) | PDFs on FTB, Sell, Wholesaling, Repossession; none on Buy/Rentals (acceptable) |
| Basic SEO; track visits, completed forms, callback requests | Met (basic) | titles/meta/canonical/sitemap; `events` rows `page_view`, `form_complete`, `callback_request` |

---

## 1. CEO: FAIL

- [HIGH] Regulated routes are live, in the sitemap and indexable before Q1-Q3 are answered. | evidence: "AFV's role: we find properties and introduce them to investors, who buy directly from the owner. [Role to be confirmed, with redress scheme and HMRC anti-money laundering registration]" (https://afv-property-services.pages.dev/property-wholesaling; `content/lead_pages.json:37`). `"regulated": true` (`lead_pages.json:41,63`) is never read by the build: `build.mjs:460` calls `page({...})` with no `noindex`, so both pages enter `sitemap.xml`. | rule: memo §A "Consequence for launch", MUST 1-2, CEO-3 | fix: noindex the whole pages.dev preview (see FIX 1). Until OPS-2 is closed, wire `noindex: !!l.regulated` in `build.mjs:460` and drop those slugs from the sitemap.
- [MED] Footer implies registrations that do not exist. | evidence: "Redress scheme: [Redress scheme membership number]. HMRC anti-money laundering supervision: [HMRC AML registration]." (every page footer; `build.mjs:160`) | rule: CEO-3; DMCC misleading action | fix: delete that sentence from `build.mjs:160` and render it only when `site.json` holds real numbers.
- [MED] Bracketed placeholders are public on an indexable URL: 11-38 bracket strings per page, e.g. "[Founder biography and photo, to be supplied by AFV]" (/about), "[Local market notes for Washwood Heath, to be written with AFV from its own experience in the area]" (/areas/washwood-heath), "[Callback timescale to be confirmed by AFV]" (every form). | rule: CEO "could it embarrass AFV"; Phase-1 objective | fix: site-wide `X-Robots-Tag: noindex` until sign-off (FIX 1); hide `[...]` blocks that carry no meaning to a visitor (founder card, area notes) behind an `if` in the build.
- [LOW] The trading-name footer placeholder "AFV Property Services is the trading name of [Registered company name, number and office]." is correct per CEO-1 (no legal name before rename). Keep it.
- HONEST GAPS: whether Axel considers the pages.dev URL "launched"; Q1 answer.

## 2. Head of Sales: FAIL

- [MED] Unevidenced operating promise. | evidence: "One point of contact — You speak to the same person from the first call, not a queue." (/ ; `content/home.json:56-57`) | rule: SAL-3, DMCC misleading action; OPS-3 has no named owner yet | fix: replace with "A named person from AFV calls you back" once Q7 is answered; until then delete the card.
- [MED] What-happens-next text is a public placeholder. | evidence: "A member of the AFV team will call you. [Callback timescale to be confirmed by AFV]" (`build.mjs:208`, all 21 form pages) | rule: SAL-3 | fix: after Q7, "We aim to call within [one working day]" plus an out-of-hours line ("Messages after 6pm or at weekends are answered the next working day"); until then drop the bracket and say "We will call you at the time you choose."
- [LOW] "It takes about two minutes." (`home.json:36`) and "A real person calls you back." (`home.json:40`): harmless, but "real person" needs a named owner (OPS-3).
- PASS items: no speed, urgency or "guaranteed" wording anywhere (grep for fast/cash/guarantee/days/hours: only educational blog titles); step-2 copy "Would you like a call back?" is optional and calm; each page preselects its category.
- HONEST GAPS: alert latency (SAL-2 ≤ 60 s) not tested, because the brief forbids POSTs.

## 3. Head of Marketing & Advertising: FAIL

- [MED] Fee statement asserts "none" while unconfirmed. | evidence: "Fees: none for buyers [to be confirmed]" (/first-time-buyers, /buy-a-home; `lead_pages.json:8,18`) | rule: MKT-4, CMA207 misleading action | fix: "Fees: [to be confirmed]. Any fee is shown up front, before you commit." until Q9 is answered.
- [MED] On the distress page, free-help material sits behind the lead form. | evidence: "Get the free guide and a callback / Send your details and the guide link appears straight away." (/facing-repossession; `build.mjs:457`) for "Facing repossession: where to get free help" | rule: MKT-7(c) calm, no pressure; CEO red line "no page that pressures a distressed homeowner" | fix: on `helpbox` pages, link the PDF directly inside the "Free, independent help first" box and title the form "Request a callback".
- [MED] Brand film on the repossession page. | evidence: "A short animated film about AFV Property Services (no sound). A personal video from AFV is coming soon." (/facing-repossession) | rule: MKT-7(c) tone; "coming soon" is placeholder copy | fix: on `/facing-repossession` show the still image and no promo film until Axel records a calm explainer; on all pages drop "A personal video from AFV is coming soon."
- [LOW] Build does not enforce consent records on testimonials: `build.mjs:238` renders any `testimonials.json` item with `quote`/`name` only. | rule: MKT-1 | fix: build throws unless each item has `consent_date` and `source`.
- [LOW] Blog names the scheme "Property Redress Scheme" (`blog/questions-to-ask-quick-sale-buyer.md:14`); the memo's sources call it "Property Redress". Check the current name.
- PASS items: MKT-2 clean (no "any house", "cash buyer", "best price"); MKT-3 sentence present on /sell-your-home, /sell-a-home and /facing-repossession ("A direct sale to a property company is usually below open-market value…"); MKT-5 all generated images have alt "Illustrative image: …"; MKT-6 "No homes listed yet"; MKT-7(a)(b) help box above the form with MoneyHelper, Shelter, Citizens Advice, StepChange, National Debtline, HLPAS and Breathing Space, plus "We do not offer sale-and-rent-back"; MKT-8 "Advertised rent is the rent; we do not invite offers above it".
- HONEST GAPS: MoneyHelper and National Debtline return 403 to curl (bot block); not confirmed 200 in a browser.

## 4. Head of Sales & Advertising (paid): PASS (conditional before any spend)

- [MED, pre-spend] UTMs are read only from the current URL, not first-touch. | evidence: `utm_source: params.get('utm_source') || ''` with `var params = new URLSearchParams(location.search)` (`/assets/js/main.js:120,162`) | rule: ADS-2 | fix: before the first campaign, carry UTMs server-side (set them on the `page_view` event and attach them to the enquiry by a short-lived first-party value under the statistical exception), or append them to internal CTA links.
- PASS: no Meta, Google Ads or remarketing tags in any page (scripts are only `/assets/js/main.js` and `static.cloudflareinsights.com/beacon.min.js`); Phase 1 has no spend.

## 5. Head of Go-To-Market Engineering: FAIL

- [HIGH] Spam check is not running. | evidence: no `data-sitekey` attribute on any of the 30 live pages (`build.mjs:15` `const SITEKEY = process.env.TURNSTILE_SITEKEY || ''`); the server fails open: `} else console.log('turnstile skipped: TURNSTILE_SECRET not set');` (`functions/api/enquiry.js:82`) | rule: CTO-3, MUST 17 | fix: set `TURNSTILE_SITEKEY` at build and `TURNSTILE_SECRET` in Pages env, and make the server fail closed in production (`if (!env.TURNSTILE_SECRET && env.ENV !== 'dev') return 503`).
- [MED] A step-1 enquiry with a failed alert is silent. | evidence: step 1 alerts Telegram only; on failure, `console.error('enquiry telegram alert failed'…)` and an event row (`enquiry.js:100-104`) | rule: GTM-2, build contract "fail loud on delivery" | fix: on Telegram failure, send the email alert. The daily synthetic check (DAT-4) should count `alert:*:fail` events and alert.
- [MED] If both callback alerts fail, nobody is told. | evidence: `if (!fb.ok) console.error('telegram fallback failed'…)` (`callback.js:25-26`) | rule: GTM-2 | fix: same `alert:*:fail` monitor; return `ok:true` to the user regardless.
- [MED] With JS off, the form submits by GET and puts personal data into the URL. | evidence: `<form data-step="1" novalidate>` has no `method`/`action` (`build.mjs:192`) | rule: DAT-5 (no personal data in URLs/logs); UK GDPR Art. 32 | fix: add `method="post" action="/api/enquiry"` and accept `application/x-www-form-urlencoded` in `readJson` (redirect to a thank-you page), or render the form only under `.has-js`.
- [LOW] The `idem` key is sent (`main.js:161`) but the server ignores it. Dedupe is email+page within 10 minutes (`enquiry.js:88`), and with no unique constraint two concurrent posts can both insert. Fix: store `idem` with a UNIQUE index and use `INSERT … ON CONFLICT DO NOTHING`.
- [LOW] `/api/callback` has no rate limit. Each phone change re-sends email + Telegram (`callback.js:14-22`). Cap at 3 updates per enquiry.
- PASS: two-step flow (step 1 ≤ 4 fields; GTM-4), category routing incl. `contractor` (OPS-5), no marketing opt-in boxes (GTM-3).

## 6. CFO: PASS

- PASS: no ProdCraft price in any site file or page (grep "£" in `site/` returns no hits); every fee line is a placeholder or "none", and none is drip-priced.
- [LOW] `research/client_facts.md:27` "(operator may add ~£100 himself)" is pricing intent in the repo. | rule: FIN-1 | fix: move it to the Drive quote notes.
- HONEST GAPS: FIN-2 (Axel's compliance-cost checklist: ICO fee, redress, HMRC AML, CMP) was not checked; it is not a site artefact.

## 7. COO: FAIL

- [HIGH] Sourcing, agency and lettings activity is offered before OPS-1/OPS-2. | evidence: /property-wholesaling (above); /rentals "For landlords: a conversation about letting your property" (`lead_pages.json:62`); /sell-your-home, /sell-a-home and /facing-repossession "AFV may buy your home directly or introduce you to a buyer" (`pages.json:182`, `lead_pages.json:26,48`). "Introduce you to a buyer" is estate agency work (memo A.1-A.2). | rule: COO red line; OPS-2; Estate Agents Act s.1; redress orders 2008/2014; MLR 2017 | fix: hold /property-wholesaling and /rentals (noindex, out of nav and sitemap) until registrations are recorded. On the sell pages, drop "or introduce you to a buyer" until Q1-Q3 are answered.
- [HIGH] Our own guide lists the checks AFV currently fails. | evidence: "Checks to make on any sourcer: Membership of a government-approved property redress scheme, with the membership number. Registration with HMRC for anti-money laundering supervision… Registration with the Information Commissioner's Office" (`/assets/guides/property-wholesaling-guide.pdf`, publicly downloadable, 200) | rule: OPS-2, CIO-5 | fix: withdraw the PDF with the page (remove from `lead_pages.json:40` until registered).
- [MED] No complaints route. | evidence: `https://afv-property-services.pages.dev/complaints` → 404; terms say "[Redress scheme name and membership number]. [Complaints procedure link to be added.]" (`content/legal/terms.md:25`) | rule: OPS-4, CEO-3 | fix: add `/complaints` (how to complain, the email, an 8-week response, redress escalation once registered) and link it in the footer.
- [MED] No named callback owner and no out-of-hours handling on the thank-you state (OPS-3). Fix after Q7.

## 8. CTO: FAIL

- [HIGH] Turnstile not live (see GTM finding; MUST 17).
- [MED] The token secret falls back to a constant. | evidence: `export const tokenSecret = (env) => env.TOKEN_SECRET || 'afv-dev-only-secret';` (`lib/common.js:24`). If `TOKEN_SECRET` is unset in production, anyone who reads the source can forge `/api/callback` tokens for sequential ids and overwrite a real lead's phone (`ON CONFLICT(enquiry_id) DO UPDATE SET phone`, `callback.js:16`). Same pattern for `IP_SALT || 'afv'` (`common.js:28`). | rule: CTO red line "no secret in code"; Art. 32 | fix: throw (503) when `TOKEN_SECRET` or `IP_SALT` is missing outside dev.
- [MED] Moving content cannot be paused. | evidence: `.marquee__row { … animation: marq 48s linear infinite; }` with pause only on `:hover` (`assets/css/site.css:172-173`), on the home page | rule: WCAG 2.2.2 Pause, Stop, Hide (CTO-4) | fix: add a visible pause button, or render the row static (already done under reduced motion, `site.css:344`).
- [MED] The focus ring is too faint on light backgrounds. | evidence: `:focus-visible { outline: 3px solid var(--gold); }` with `--gold: #D49A3A` on `--paper: #FBF8F2` ≈ 2.3:1 (`site.css:59,11,15`) | rule: WCAG 1.4.11 non-text contrast 3:1 (CTO-4) | fix: use `--navy` (#13275A) for focus on light surfaces and keep gold on navy.
- [LOW] The video is the only content with no text alternative beyond "A short animated film about AFV Property Services" (WCAG 1.2.1). Add a one-line description of what the film shows.
- [LOW] On lead pages the help box `h2` precedes the `h1` (/facing-repossession heading order: h2 "Free, independent help first" then h1). Wrap the box in `<aside>` after the `h1` in DOM order, or keep it visually first with CSS order.
- [LOW] `/api/*` responses carry only `x-content-type-options` (`common.js:9`); there is no HSTS or `frame-ancestors`. These are JSON-only, so add `strict-transport-security` and `content-security-policy: default-src 'none'; frame-ancestors 'none'` in `json()`.
- [LOW] `/admin/` loads `https://unpkg.com/decap-cms@3.3.3/dist/decap-cms.js` without SRI under a CSP with `'unsafe-eval'`. It is noindex and cannot log in. Add an `integrity` hash, or self-host it at handover.
- PASS: page headers are complete (CSP with `frame-ancestors 'none'`, HSTS 1 yr, nosniff, strict-origin-when-cross-origin, Permissions-Policy, XFO DENY, COOP). Hosted only on Cloudflare Pages. 404 page returns 404 with noindex. `lang="en-GB"`, skip link to `#main`, every field labelled, `aria-live` form messages, focus moved to step-2 heading, reduced-motion handled for the hero and marquee, honeypot `aria-hidden` with `tabindex=-1`.
- HONEST GAPS: no axe/Lighthouse run, no rendered screenshots, no keyboard walk; env vars (`TURNSTILE_SECRET`, `TOKEN_SECRET`, `IP_SALT`) cannot be read from outside. The Turnstile conclusion rests on the missing sitekey in the HTML.

## 9. CIO: FAIL

- [HIGH] The cookies page is false about what the site loads. | evidence: "AFV Property Services does not use cookies, advertising pixels or tracking scripts on this website." (/cookies; `content/legal/cookies.md:7`). Every page loads `https://static.cloudflareinsights.com/beacon.min.js` (Cloudflare Web Analytics) and fonts from `https://fonts.googleapis.com` / `fonts.gstatic.com` (`build.mjs:116-118`), which send the visitor's IP to Google. | rule: CIO-3 (exception needs disclosure + way to object), CIO-1 recipients, UK GDPR Art. 13 | fix: self-host Fraunces/Manrope (drop the Google origins from the CSP). Rewrite the cookies page: "We do not set cookies. We count visits in two cookieless ways: our own page-view count, and Cloudflare Web Analytics, which records page views without cookies or identifying you. [How to object]." Add Cloudflare Web Analytics to the privacy notice. Or drop the beacon, since the D1 count already meets spec §5.
- [MED] The privacy notice is missing ICO-listed items. | evidence: "**Draft for legal review.**" (`privacy.md:5`); controller "[Registered company name, number and office] … ICO registration number: [ICO registration number]" (`:9`); "Our lawful basis is your request to us and our legitimate interest in responding to it." (`:20`); "[Retention period to be confirmed …]" (`:28`); "[List of processors to be confirmed at handover.]" (`:24`). | rule: CIO-1, CIO-2, CIO-5 | fix: name Art. 6(1)(b) (steps at your request before a contract) and 6(1)(f) separately. Add international transfers (Google, Telegram), the right to object as its own line, and whether giving data is required ("name and email are needed to reply; phone only if you want a call"). Add Cloudflare Web Analytics and the stored referrer (see DAT). Fill retention after Q16 and the ICO number after Q6.
- [LOW] The cookies page says "we may use Cloudflare Turnstile" (`cookies.md:15`), but it is not live. Keep it, but make it true once Turnstile is enabled.
- PASS: a short notice sits beside each submit ("We use your details only to reply to this enquiry. We never sell them…"), with a separate one for the phone number; no consent banner is needed because there are no non-essential cookies; there is no marketing.
- HONEST GAPS: ICO fee status (Q6), the processor agreement (CIO-6) and whether retention is enforced in D1 cannot be seen from the site.

## 10. Head of Technology & Data: FAIL

- [MED] KPIs are neither defined nor complete. | evidence: the only events are `page_view` (client), `form_complete`, `callback_request` and alert outcomes (`event.js:35`, `enquiry.js:98`, `callback.js:18`); there is no `form_start` and no dashboard or definitions file | rule: DAT-1 | fix: add a `form_start` beacon on first field focus. Write `docs` definitions (visits = `page_view` rows per page per day, bot-unfiltered; conversion = `form_complete` ÷ `page_view` per page; callback rate = `callback_request` ÷ `form_complete`) and a one-query weekly report.
- [MED] Retention is longer than the stated purpose. | evidence: `ip_hash TEXT` stored on every enquiry for good (`migrations/0001_init.sql:63`); the salt defaults to `'afv'` (`common.js:28`), so with the date known, an IPv4 hash can be brute-forced | rule: DAT-2 "No IP stored beyond rate-limit window"; storage limitation | fix: null `ip_hash` on rows older than 24 h (scheduled job) or keep it in a separate table that is purged daily; require `IP_SALT`.
- [MED] Referrer is stored but not disclosed. | evidence: `referrer TEXT` (`0001_init.sql:62`), filled from `d.referrer` (`main.js:163`); the privacy notice lists "the page you used and … the campaign source" only (`privacy.md:13`) | rule: DAT-2, CIO-1 | fix: drop `referrer`, or add it to the notice.
- [MED] No retention job, backup or restore exists in the repo (no cron or Worker, and the migration has only tables). | rule: DAT-3, CIO-4, MUST 20 | fix: daily `wrangler d1 export` to encrypted storage outside the repo, one restore test into a scratch D1, and a retention `DELETE` behind `--dry-run`.
- [LOW] `page_view` has no bot filtering and counts duplicate Cloudflare Web Analytics. Pick one as the source of truth for "visits".
- PASS: enquiry fields are minimal; no personal data in events (`event.js` stores name and path only; the query string is stripped at `:38`).

---

## FIX LIST (de-duplicated, prioritised)

1. **`site/public/_headers` + `site/build/static/_headers`**: under `/*` add `X-Robots-Tag: noindex` until the MUST list is closed and the business domain is live. This costs no SEO, because pages.dev is not the final domain. (CEO, COO)
2. **`site/build/build.mjs:460`**: pass `noindex: !!l.regulated` and skip the nav, footer and home-tile links for regulated slugs. Mark `/rentals` and `/property-wholesaling` as regulated (already done in `lead_pages.json:41,63`), and remove `guide` from wholesaling (`lead_pages.json:40`) until Q1-Q3 are answered. (CEO-3, OPS-2)
3. **`content/pages.json:182`, `content/lead_pages.json:26,48`**: change "AFV may buy your home directly or introduce you to a buyer [role to be confirmed]" to "AFV buys homes directly [to be confirmed by AFV]", dropping the agency route until registered. (OPS-2)
4. **Turnstile**: set `TURNSTILE_SITEKEY` (build env) and `TURNSTILE_SECRET` (Pages env), redeploy, and confirm `data-sitekey` is in the HTML. In `functions/api/enquiry.js:76-82`, fail closed when the secret is missing in production. (CTO-3)
5. **`lib/common.js:24,28`**: remove the `'afv-dev-only-secret'` and `'afv'` fallbacks and return 503 if `TOKEN_SECRET`/`IP_SALT` are unset outside dev. (CTO)
6. **`content/legal/cookies.md:7` + `privacy.md`**: disclose Cloudflare Web Analytics and the stored referrer. Self-host fonts (remove `build.mjs:116-118` and the Google origins from the CSP). Add the separate lawful bases, transfers, right to object, and whether data is required. (CIO-1/3)
7. **`build.mjs:160`**: delete "Redress scheme: [...]. HMRC anti-money laundering supervision: [...]" until real numbers exist. (CEO-3)
8. **Add `/complaints`** (new `content/legal/complaints.md`) and a footer link; update `terms.md:25`. (OPS-4)
9. **`content/home.json:56-57`**: remove "One point of contact / You speak to the same person… not a queue" until Q7 is answered. **`lead_pages.json:8,18`**: "Fees: none for buyers [to be confirmed]" → "Fees: [to be confirmed]. Any fee is shown up front, before you commit." (SAL, MKT-4)
10. **`/facing-repossession`**: link `repossession-free-help-guide.pdf` directly in the help box, retitle the form "Request a callback" (`build.mjs:457` for `helpbox` pages), and swap the brand film for the still image. Across all pages, remove "A personal video from AFV is coming soon." (`build.mjs:442`). (MKT-7)
11. **`build.mjs:192,205`**: add `method="post" action="/api/enquiry"` (with a form-encoded handler and redirect) or render forms only under `.has-js`, so personal data never goes into a GET URL. (DAT-5)
12. **Alert fail-loud**: in `enquiry.js:100-104`, fall back to email when Telegram fails. Add a daily check that alerts on any `alert:*:fail` event. (GTM-2)
13. **`site.css:59`**: navy focus ring on light surfaces. **`site.css:172`**: add a pause control to the marquee. Put the help-box `aside` after the `h1` in DOM order. (CTO-4)
14. **`build.mjs:208`**: replace "[Callback timescale to be confirmed by AFV]" with "We will call you at the time you choose." until Q7 is answered, then add the SLA and an out-of-hours line. (SAL-3, OPS-3)
15. **D1**: run a daily `ip_hash` purge after 24 h, a retention `DELETE` (dry-run first), a daily export plus one restore test, and a `form_start` event with written KPI definitions. (DAT-1/2/3, CIO-4)
16. **`enquiry.js`**: store `idem` with a UNIQUE index. **`callback.js`**: allow at most 3 updates per enquiry. **`common.js:9`**: add HSTS and `default-src 'none'; frame-ancestors 'none'` to API responses. (GTM-1, CTO-2)
17. **Area pages**: hide the "[Local market notes …]" brackets. Shorten titles over 60 characters (e.g. "Birmingham Airport & NEC property help | AFV", the 103-char repossession blog title) and meta descriptions over 160 (/areas/birmingham-airport-and-the-nec 190, /facing-repossession 179). Add `BreadcrumbList` JSON-LD on area and blog pages. (SEO)
18. **Before any paid spend**: persist first-touch UTMs (ADS-2). Check testimonial `consent_date`/`source` in the build (MKT-1). Move "~£100" out of `research/client_facts.md:27` (FIN-1).

## SEO notes (no seat owns them alone)

- Good: unique titles and descriptions on all 30 pages, self-canonicals, `en-GB`, Organization JSON-LD with `areaServed` (11 places), `Service` JSON-LD on area pages, `Article` on blog posts, sitemap with lastmod, robots disallows `/admin/` and `/api/`, and trailing-slash 308 to canonical.
- Weak: the 11 area pages are near-identical templates with 2 factual lines plus a placeholder, which Google may treat as thin or doorway pages. "Property services in Sellafield" / "in HS2 Interchange" target a nuclear site and a station, not places where people search for homes; consider "Seascale & Sellafield area" and "Solihull: HS2 Interchange area". The home `h1` "Better homes, better value." is a tagline and says nothing about what AFV does or where; consider "Buy, sell or rent a home in Suffolk, west London, the West Midlands and Cumbria" with the tagline as the eyebrow (conversion and SEO). The canonical and og URLs are hard-wired to pages.dev (`site.json:3`), so update them at the domain move.

## Honest gaps

- No form submitted and no POST made (per brief), so step-1 save, ≤ 60 s alerts, idempotency, rate limit and the Turnstile server path are judged from source only.
- Pages env vars (`TURNSTILE_SECRET`, `TOKEN_SECRET`, `IP_SALT`, SMTP, Telegram) are not visible. The "Turnstile off" conclusion rests on there being no `data-sitekey` in the live HTML plus the fail-open branch.
- No rendered screenshots, axe-core, Lighthouse or keyboard run. The contrast figure (≈ 2.3:1) is computed from CSS tokens, not measured on pixels. Mobile layout is not visually checked.
- The video content and the PDF layouts were not viewed; PDF text was extracted only.
- MoneyHelper, National Debtline and the Law Society finder return 403 to curl, which is likely bot protection; they need a browser check.
- Whether the workspace repo is public (which changes how severe the hard-coded secret fallbacks are) is not confirmed.
- Regulatory readings follow `ADVISORY_MEMO_phase1.md`; they are not legal advice, and Q1-Q17 remain open.
