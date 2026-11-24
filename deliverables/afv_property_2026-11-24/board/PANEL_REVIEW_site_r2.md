# Panel review: AFV Phase-1 website, round 2

Date: 2026-11-24. Deliverable: live site https://afv-property-services.pages.dev/. The sitemap lists 29 URLs. `/property-wholesaling` and `/rentals` are held out of it, and both return 200. Source: `site/content/*`, `content/legal/*`, `build/build.mjs`, `functions/api/*.js`, `lib/common.js`, `build/static/_headers`, `ops/src/index.js`.
Method: I fetched all 29 sitemap URLs plus `/property-wholesaling`, `/rentals` and `/complaints` with curl GET (HTML + headers), stripped them to text and grepped them. I also fetched the guide PDFs (hashed and bare URLs) through `pdftotext`, plus `GET /api/health` and `/admin/`. I made no POST to `/api`. Round-1 baseline: `PANEL_REVIEW_site_r1.md`. MUST list: `ADVISORY_MEMO_phase1.md` §C.
Accepted operator decisions: alerts go to the operator until handover (`common.js:6` `ALERT_TO`), the site stays noindex until launch, and enquirers get no acknowledgement email.

Summary: **8 PASS / 2 FAIL** (round 1: 2 / 8). Every round-1 HIGH is closed in code. Two problems remain that need no fact from AFV:
1. The withdrawn wholesaling PDF is still served by Cloudflare's edge cache. It contains a visible placeholder and the registration checklist that AFV does not meet.
2. The ops workflow (retention, the 2-day `ip_hash` purge, the failed-alert monitor and the uptime check) is not on `main` and has never run. Part of the privacy notice depends on it.

---

## Round-1 fix list: status

| # | Round-1 fix | Status | Evidence (live / source) |
|---|---|---|---|
| 1 | Site-wide noindex | Closed | Every page has `x-robots-tag: noindex, nofollow` and `<meta name="robots" content="noindex, nofollow">`. robots.txt is `Disallow: /` (`build.mjs:561,566`) |
| 2 | Regulated pages noindex, out of sitemap, unlinked | **Partly** | Noindex and out of the sitemap (`build.mjs:498-499`). They are **still linked** from the footer "How we help" list on every page (`build.mjs:163` `leads.map`), from the home tiles (`services.json:38,46`), from each area page's "How we can help" list, and from the contact `<select>` (Rentals, Wholesaling). The wholesaling PDF is gone from source, but see N1 |
| 3 | Drop "introduce you to a buyer" | Closed | /sell-your-home, /sell-a-home: "AFV's role: we may make an offer to buy your home directly." |
| 4 | Turnstile live, fail closed | Closed | `data-sitekey` is on every form page (17 pages). `enquiry.js:138-141` throws `ConfigError` when no secret is set. HANDOFF records a verified rejection in production |
| 5 | No fallback secrets | Closed | `common.js:36-45` throws on missing `TOKEN_SECRET` / `IP_SALT` → 503 |
| 6 | Cookies/privacy truthful, fonts self-hosted | Closed | /cookies: "We use Cloudflare Web Analytics … It does not set cookies". /privacy lists the referrer, processors, transfers, separate lawful bases, the right to object, and which fields are required. Fonts come from `/assets/fonts/`, with no Google origin in the CSP |
| 7 | Footer registration line removed | Closed | Footer shows "© 2026 AFV Property Services". The legal line renders only when `site.json` `legal_name` is set (`build.mjs:157`) |
| 8 | /complaints page | Closed (timescale open) | /complaints returns 200 and is in the footer. It gives no response timescale (see fix 6) |
| 9 | Remove "same person… not a queue"; fees wording | Closed | Neither phrase appears on any page. All lead pages say "Fees: any fee is set out in writing before you commit." |
| 10 | Repossession page: direct PDF link, "Request a callback", no film | Closed | The help box links "Facing repossession: where to get free help (PDF, 2 pages)". The form `h2` is "Request a callback". The page shows a still image and no film (`build.mjs:470`). "coming soon" is gone from all pages |
| 11 | No GET with personal data | Closed | `<form data-step="1" method="post" action="/api/enquiry">`, and `readBody` accepts form posts |
| 12 | Alert fail-loud | Closed in code, **not running** | `enquiry.js:236-243` falls back to email and writes `failed_alerts`. The daily monitor is in `ops/src/index.js:86-87`, but `afv_ops.yml` is not on `main` (`gh`: "workflow afv_ops.yml not found on the default branch"). See N2 |
| 13 | Focus ring, marquee pause, help-box order | Closed | `site.css:371` navy outline with a paper ring. "Pause scrolling" button on the home page. On the repossession page the `h1` comes before the help-box `aside` |
| 14 | Callback timescale bracket | Closed | "We call you, at the time you chose where we can." No SLA is promised |
| 15 | ip_hash purge, retention, backup, form_start, KPI definitions | Partly | `form_start` exists (`event.js:3`). The `ip_hash` is daily-rotating and the purge job exists (`ops/src/index.js:77`) but is not running (N2). Restore has not been rehearsed (HANDOFF "Known gaps"). No written KPI definitions |
| 16 | idem UNIQUE, callback cap, API headers | Closed | Unique `dedupe_key` with `INSERT OR IGNORE` (`enquiry.js:207-226`). `MAX_CHANGES = 3` plus 5 per IP per hour (`callback.js`). `/api/health` returns HSTS and `default-src 'none'; frame-ancestors 'none'` |
| 17 | SEO: area brackets, long titles/meta, BreadcrumbList | Partly | No brackets remain. Titles are still over 60 characters on 4 pages (e.g. 103 on /blog/possession-claim-letter-free-help, 75 on /areas/birmingham-airport-and-the-nec). Meta descriptions are still over 160 on 5 pages (/ 174, /areas/birmingham-airport-and-the-nec 190, /facing-repossession 179). No `BreadcrumbList` |
| 18 | First-touch UTMs, testimonial consent gate, "~£100" | Open (all LOW / pre-spend) | `main.js:184` still reads UTMs from the current URL only. `build.mjs:238` renders testimonials without checking `consent_date`/`source`, although `home.json:75` says it does. `research/client_facts.md:27` "(operator may add ~£100 himself)" is unchanged |

## New findings (round 2)

- **N1 [HIGH] The withdrawn wholesaling guide is still public through the edge cache.** `GET /assets/guides/property-wholesaling-guide.pdf` returns `HTTP/2 200`, `cf-cache-status: HIT`, `age: 6890`, `cache-control: public, max-age=31536000, immutable` (two requests from the ORD colo). Its text includes "AFV's role: [to be confirmed, with redress scheme and HMRC anti-money laundering" and "Membership of a government-approved property redress scheme, with the membership number." The same URL with any query string returns 404, so the file is gone from the current deployment and only the cached copy is live. The other three bare guide URLs serve current, clean files.
- **N2 [MED] Ops jobs are not running, so two privacy-notice sentences have no running job behind them yet.** /privacy says "The daily salted security code is deleted after two days" and "then delete them automatically". The only thing that clears `ip_hash` on `enquiries` after 2 days is `ops/src/index.js:77`. Its runner `.github/workflows/afv_ops.yml` exists only on branch `claude/jolly-ride-hvi69e`, and the `afv-ops` Worker is "optional" (HANDOFF). Lazy retention (`enquiry.js:155`) covers only 365-day deletion. The uptime check and the `failed_alerts` alert also depend on this job, so a step-1 enquiry whose Telegram and email alerts both fail is currently silent (MUST 16, 20).
- **N3 [MED] A marketing opt-in appears on the distress page.** /facing-repossession step 1 shows "I'm happy to receive occasional emails about property services from AFV; unsubscribe any time. (optional)". The box is unticked and the consent is versioned (`enquiry.js:217`), so PECR is satisfied. But asking people facing repossession for marketing consent goes against MKT-7(c) and the CEO red line on distressed homeowners. It also sits awkwardly with "We do not send automatic emails" on the same form. No unsubscribe or suppression mechanism exists yet. That is acceptable only while nothing is sent.
- **N4 [MED] Held regulated pages remain linked, and after `launch: true` they would stay linked.** `held` only sets noindex and removes the sitemap entry (`build.mjs:498`). The nav, footer, home tiles ("Wholesaling: For investors looking for deals…", "Rentals"), area lists, the contact select and the home hero beat ("Selling, wholesaling or investing, we look at what a property could become") all keep offering the services. Memo MUST 2 says "or those pages held back". Noindex alone does not hold back an offer. `REGISTERED` also ignores client money protection for rentals (MUST 3).
- **N5 [LOW] The wholesaling page has no role sentence.** /property-wholesaling has no "AFV's role:" line. /rentals has a vague one: "we will explain on the call how we can help". MUST 4 is open, but it needs Q1, which is listed in HANDOFF pre-launch item 3.
- **N6 [LOW] The privacy notice understates Gmail's use.** It says Google "delivers the email alert that tells our team about a callback request". Step-1 email alerts also go via Gmail for repossession (PRIORITY) enquiries and when Telegram fails (`enquiry.js:239-240`).
- **N7 [LOW] `/admin/` loads `https://unpkg.com/decap-cms@3.3.3/dist/decap-cms.js` without `integrity`** (carried over from round 1). The film's text alternative is still "A short animated film about AFV Property Services (16 seconds, no sound)", with no description of what it shows (WCAG 1.2.1, carried over).

---

## Seat verdicts

### 1. CEO: PASS (pre-launch)
- No visible placeholders on any of the 32 pages (bracket and "to be confirmed" grep: 0). The build enforces this (`build.mjs:531-549`). The footer implies no registrations. The trading name is withheld until the rename (CEO-1).
- Launch condition: N4 (held services must leave nav, footer and tiles while unregistered) and N1.

### 2. Head of Sales: PASS
- There are no speed, cash or guarantee claims. The confirmation text is honest: "We call you, at the time you chose where we can." It promises no timescale. The repossession category is tagged PRIORITY on both channels (`enquiry.js:218,239`).
- AFV must supply: the callback SLA, an out-of-hours line and a named owner (Q7; HANDOFF item 4).
- Honest gap: alert latency of 60 s or less was not measured by me (no POST). The HANDOFF records E2E r2 "alerts ok".

### 3. Head of Marketing & Advertising: PASS (with N3)
- The fee line, the repossession help box (PDF linked directly, no film, "Request a callback") and MKT-3 are all present: "A direct sale to a property company is usually below open-market value. We recommend you take independent advice…". Image alt text is "Illustrative photo: …". Testimonials stay hidden (`testimonials.json` `{ "items": [] }`).
- Fix: N3 (hide the opt-in on `helpbox` pages). LOW: enforce testimonial consent in the build.

### 4. Head of Sales & Advertising (paid): PASS (conditional before any spend)
- The only scripts are `main.js`, Turnstile and the Cloudflare beacon. There are no ad tags.
- Pre-spend: first-touch UTMs (`main.js:184` reads `params.get('utm_source')` from the current URL only).

### 5. Head of GTM Engineering: PASS (conditional on N2)
- The two-step save-first flow, Turnstile fail-closed, unique `dedupe_key`, callback caps, no-JS POST, unticked versioned consent and `failed_alerts` rows are all in place.
- Condition: the daily failed-alert monitor must actually run (N2). Until it does, a double alert failure on step 1 is recorded but nobody is alerted.

### 6. CFO: PASS
- There is no "£" in `site/` and no drip pricing. LOW (carried over): move "~£100" out of `research/client_facts.md:27` (FIN-1).

### 7. COO: FAIL
- **N1:** the withdrawn wholesaling PDF, which lists "Membership of a government-approved property redress scheme…", is still downloadable at its old URL.
- **N4:** sourcing and lettings are still offered in the nav, footer and tiles while OPS-2 is open.
- /complaints exists but gives no answer timescale ("We will look into your complaint, keep you updated, and give you our answer in writing"). It needs AFV's commitment, which belongs on the pre-launch list.

### 8. CTO: PASS
- Page CSP, HSTS, XFO and COOP are unchanged and good. API responses now carry HSTS and `default-src 'none'; frame-ancestors 'none'`. Secrets have no fallbacks. The marquee pause control and the two-tone focus ring are in place, and heading order is fixed.
- LOW: N7.

### 9. CIO: PASS (conditional on N2)
- /cookies now matches what loads. /privacy covers the referrer, processors, transfers, per-purpose lawful bases, the right to object, which fields are required, and 12-month retention.
- Condition: the 2-day and 12-month deletion statements need the ops job running (N2).
- LOW: N6.
- AFV facts, hidden and listed in HANDOFF (items 1, 6, 9, 12): the controller's legal name and address, a contact email, the ICO number, and legal review.

### 10. Head of Technology & Data: FAIL
- The retention, `ip_hash` purge, restore-point and failure-monitor jobs exist (`ops/src/index.js:68-88`) but have never run in production (N2).
- D1 restore has not been rehearsed (HANDOFF "Known gaps").
- KPI definitions are not written (DAT-1).
- `form_start` exists, and `page_view` is aggregated with a write cap.

---

## MUST-BEFORE-LAUNCH (memo §C): closed in code vs open

| MUST | Status | Note |
|---|---|---|
| 1 Activities confirmed | Open: AFV fact (Q1) | HANDOFF item 3 |
| 2 Registrations or pages held back | Open: AFV fact (Q2, Q3) **+ code gap N4** | Noindex is done. Unlinking is not |
| 3 CMP for lettings | Open: AFV fact (Q4) **+ code gap** | `REGISTERED` (`build.mjs:23`) has no CMP check for /rentals |
| 4 Role sentence per service | Partly: AFV fact | Sell, repossession, FTB and buy pages have one. Wholesaling has none, rentals is vague (N5) |
| 5 No unevidenced claims | Closed | |
| 6 Testimonials hidden | Closed (gate LOW) | |
| 7 Repossession page | Closed (N3 advisory) | |
| 8 Below-market + fees up front | Closed | |
| 9 Homes for Sale material info, no demo | Closed | "No homes listed yet" plus the NTSELAT list |
| 10 Rentals: no bidding, cap | Closed in copy | The "Advertised rent is the rent" line was not seen on /rentals this round. The Tenant Fees Act line is present. Re-add the no-bidding line when listings exist |
| 11 Privacy notice linked at each form | Closed in code; AFV facts open | Legal name, ICO number, contact email (HANDOFF 1, 6, 9) |
| 12 No non-essential cookies before opt-in | Closed | No cookies, no pixels |
| 13 ICO fee | Open: AFV fact (Q6) | HANDOFF 9 |
| 14 Footer company details | Closed (withheld until rename) | HANDOFF 1 |
| 15 Save before phone; idempotent | Closed | |
| 16 Callback alert with failover | Closed in code; monitor not running (N2) | |
| 17 Turnstile + honeypot + rate limit | Closed | |
| 18 Security headers | Closed | |
| 19 WCAG 2.2 AA | Closed for round-1 items; no axe/keyboard run by this panel | |
| 20 Retention, backup with tested restore, uptime alert | **Open: build/ops task, not an AFV fact** | N2, plus restore rehearsal |

---

## FIX LIST (round 2)

1. **N1, edge-cached PDF.** Add to `site/build/static/_redirects`: `/assets/guides/property-wholesaling-guide.pdf /property-wholesaling 301`. Redeploy. Re-check with `curl -sI …/property-wholesaling-guide.pdf` from two networks. If it is still a `cf-cache-status: HIT` 200, ask Cloudflare to purge it, or move the project to a custom-domain zone where purge-by-URL is possible. The custom domain is needed at launch anyway. In `build/static/_headers`, give `/assets/guides/*` `Cache-Control: public, max-age=86400`, because guides are the one asset class linked bare from outside.
2. **N2, ops live.** Merge `.github/workflows/afv_ops.yml` to `main`. Run it once by hand as a dry run, then once live, and record the retention counts in HANDOFF. Set `CLOUDFLARE_API_TOKEN` (D1 edit) as a repo secret, and make sure the run uses the Telegram and D1 variables it needs. Rehearse one Time Travel restore on a scratch D1 and record it in HANDOFF.
3. **N4, held means unlinked.** In `site/build/build.mjs`, compute `const HELD = new Set(leads.filter((l) => l.regulated && !REGISTERED).map((l) => '/' + l.slug))`. Then filter it out of `footer()` (`leads.map`, line 163), the home `tiles` (`services` loop), the area-page "How we can help" list, and `site.categories` in `form()` (drop `wholesaling` and `rentals`). Add a gate in `assertPublic()` that fails if `LAUNCH && !REGISTERED` and any page outside the held pages links `href="/property-wholesaling"` or `href="/rentals"`. Change the `content/home.json` hero beat "Selling, wholesaling or investing" to "Selling, buying or investing" while held. For MUST 3, make rentals' held flag also require `registrations.cmp_scheme` (new `site.json` field), unless AFV confirms it will hold no client money.
4. **N3, distress-page opt-in.** In `build.mjs` `form()`, add a `followup = true` parameter. Pass `followup: !l.helpbox` from `leadPages()` and render the `.check` block only when it is true. The server already treats an absent `followup_consent` as 0.
5. **N6.** In `content/legal/privacy.md` (Google line), change it to "delivers email alerts about new enquiries and callback requests to our team (Gmail)".
6. **Complaints timescale.** After AFV confirms it, add to `content/legal/complaints.md` under "What happens next": "We will acknowledge your complaint within [N] working days and give you our final answer within eight weeks." Until then, add it to HANDOFF "Pre-launch facts" as item 16. Do not publish an unconfirmed promise.
7. **Carried LOW items.**
   - `build.mjs:238`: throw unless every testimonial has `consent_date` and `source`.
   - Shorten titles to 60 characters or fewer and meta descriptions to 160 or fewer on the 7 pages listed above.
   - Add `BreadcrumbList` on area and blog pages.
   - `admin/index.html`: add an `integrity` hash to the Decap script.
   - Add a one-line description of the film to its `figcaption`.
   - Persist first-touch UTMs before any paid spend.
   - Move "~£100" to the Drive quote notes.
   - Write the KPI definitions (visits, conversion = `form_complete` ÷ `page_view`, callback rate) in HANDOFF.

## Honest gaps

- No POST was made, so these are judged from source and from HANDOFF's E2E r2 record: step-1 save, alert latency, Turnstile rejection, rate limits and the no-JS HTML path.
- The edge-cache finding (N1) was seen from one colo (ORD) through the session proxy. Other colos may already serve 404.
- I could not see Pages env vars, Telegram or SMTP configuration, or whether `TURNSTILE_SECRET` is set. The live `data-sitekey` plus the fail-closed code are the evidence.
- No axe, Lighthouse, keyboard or screenshot run. Focus and marquee fixes were confirmed in CSS and HTML only.
- MoneyHelper and National Debtline links were not re-checked (they returned 403 to curl in round 1).
- Whether "Property Redress Scheme" is the scheme's current name (`blog/questions-to-ask-quick-sale-buyer.md:15`) is still unverified.
- These are model-run lenses, not legal advice. Q1-Q17 remain open with AFV.
