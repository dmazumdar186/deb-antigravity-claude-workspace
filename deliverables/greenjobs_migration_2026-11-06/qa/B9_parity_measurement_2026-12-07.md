# B9: candidate-journey parity measurement (GreenJobs vs Indeed, Monster, Welcome to the Jungle)

Measured 7 Dec 2026, 09:40-10:15 UTC, from a cloud container (unthrottled network, headless Chromium via Playwright, axe-core 4.10.2 from cdnjs).
Read-only: no logins, no accounts, no form submissions. Raw numbers are in `.tmp/b9/` (`gj_playwright.json`, `gj_axe.json`, `gj_misc.json`, `gj_jobpages.json`, `competitor_access.json`).

## 1. Headline: the competitors could not be measured

| Site | What happened (same method for all) | Status |
|---|---|---|
| Indeed (uk.indeed.com, ie.indeed.com, indeed.co.uk) | Playwright: HTTP 403, page title "Blocked - Indeed.com" on both UK and IE. curl: 401. WebFetch: 403 on search and on support.indeed.com. | **blocked** |
| Monster (monster.co.uk, monster.ie) | monster.co.uk redirects to monster.com, which returns 403 with a DataDome captcha. monster.ie redirects to monster.com/resume/ (a résumé builder). No UK or IE job search could be reached. monster.com/jobs/search also returned 403. | **blocked**, and there is no UK/IE job search |
| Welcome to the Jungle (welcometothejungle.com/en) | Playwright and curl: CloudFront 403 "Request blocked", robots.txt included. WebFetch returned only the landing page and FAQ text, with no results. | **blocked** (vendor copy only) |
| GreenJobs UK / IE | Every metric was measured. | measured |

We did not try to get around any block: no user-agent spoofing, no captcha solving, no retries beyond one attempt per tool.
Because of that, **no competitor numbers appear in this report**. The only competitor information is what WTTJ's own page says about itself (quoted below). The deltas in §3 compare GreenJobs against the checklist the operator gave (filters for salary, remote, job type, date posted, distance and sector; apply CTA above the fold; alerts; saved jobs; recommendations; accessibility). Each delta is backed by a number from GreenJobs.

WTTJ vendor copy (not measured): filters are "contract type, location, remote work, salary..."; accounts are created "in under 2 minutes via LinkedIn or Google"; "Matching now brings the most relevant opportunities to the top, based on your profile".

## 2. Method

- **Search.** Fresh browser context at 1366x768. Load home and wait for networkidle. Click the keyword field and type `ecologist`, click the location field and type `London` (UK) or `Dublin` (IE), press Enter. Time to first results (TTFR) runs from the Enter key to the first visible `article.row`. Each search was run 3 times; the table gives the median.
- **Page weight and requests.** CDP `Network.loadingFinished` encodedDataLength (bytes actually transferred) and Playwright request count, measured at networkidle plus 1.5 s. LCP comes from a `PerformanceObserver` (largest-contentful-paint, buffered). All runs were unthrottled, so they show a best case, not a 4G user.
- **CTA above the fold.** Bounding rectangle of the first visible "Apply" control at 1366x768 and at 390x844 (isMobile, hasTouch).
- **Apply flow.** Clicked "Apply now" and listed the visible, non-honeypot form controls. Nothing was submitted.
- **Mobile.** At 390 px: horizontal overflow (scrollWidth > viewport), and interactive elements smaller than 24 px (WCAG 2.2 target size) or 44 px.
- **Accessibility.** axe-core 4.10.2 with tags wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa and best-practice. GreenJobs' Content Security Policy blocks injecting the cdnjs script into the page, so the axe pass used `bypassCSP: true` in the test context only.
- **Inventory data quality.** Fetched each URL in `sitemap-jobs.xml` once (81 UK + 106 IE job pages, static GET) and parsed the JobPosting JSON-LD plus the presence of the apply form.

## 3. Metric table

Competitor columns: B = blocked (see §1). MON = Monster has no UK/IE job search.

| Metric | GreenJobs UK | GreenJobs IE | Indeed | Monster | WTTJ |
|---|---|---|---|---|---|
| Live jobs indexed | 81 | 106 | B | MON | B |
| Home to results: clicks + keystrokes | 2 clicks + 16 keys (9 + 6 + Enter) | 2 + 16 | B | MON | B |
| TTFR, median of 3 (ms) | 415 (738/412/415) | 398 (526/398/307) | B | MON | B |
| Results for "ecologist" + location | 3 (London), **1 unique role** | 6 (Dublin), 2 duplicates, 0 with salary | B | MON | B |
| Filters (count) | 11: keyword, region/place (free text), sector (16), workplace (incl. Remote), salary min/max, level, contract, salary-disclosed-only, hide-Ireland/abroad, closing date, advertised-by | 10 (same set without hide-abroad) | B | MON | B (vendor copy: contract, location, remote, salary) |
| Date-posted filter | **no** (closing date only) | **no** | B | MON | B |
| Distance/radius filter | **no** (location is a substring match; "ecologist"+"Bristol" = 0 results, no nearby fallback) | **no** | B | MON | B |
| Sort options | 3: newest, highest salary, A-Z (**no relevance**) | 3 | B | MON | B |
| Results per page | all matches on one page (client-side); static `?page=2` for no-JS | same | B | MON | B |
| Result-card fields | title, employer, location, salary (if disclosed), country tag, sector, level, age, contract, Save, logo. **Workplace (remote/hybrid) not on card** | same | B | MON | B |
| Job page fields | title, employer and logo, location, workplace, contract, level, salary, advertised-by, posted and closing dates, sector, salary-position chart, 4 similar roles, Save, Share | same | B | MON | B |
| Apply CTA above fold, 1366x768 | yes (y=552) | yes (y=552) | B | MON | B |
| Apply CTA above fold, 390x844 | yes, fixed bar (top=786, h=48); in-page button at y=2593 | yes (fixed bar); in-page at y=2882 | B | MON | B |
| Job page weight / requests / LCP (desktop) | 494 KB / 21 / 284 ms | 276 KB / 23 / 332 ms | B | MON | B |
| Results page weight / requests / LCP | 456 KB / 23 / 456 ms | 365 KB / 26 / 308 ms | B | MON | B |
| Home weight / requests / LCP (desktop) | **3,933 KB / 136 / 2,032 ms** | **3,513 KB / 137 / 1,908 ms** | B | MON | B |
| Home weight, mobile 390 px | 4,008 KB / 137 / LCP 2,212 ms | 3,729 KB / 136 / 2,376 ms | B | MON | B |
| Apply: on-site form share | 76/81 (94%); the rest go to external sites (e.g. Typeform) | 105/106 (99%) | B | MON | B |
| Apply: account required | no | no | B | MON | B (vendor copy: LinkedIn/Google account) |
| Apply: steps / visible fields / required | 1 step / 6 / 4 (name, email, CV upload, consent); phone and cover note optional | same | B | MON | B |
| One-click / saved-CV apply | no (CV uploaded on every application; signed-in flow not tested) | no | B | MON | B |
| Job alerts entry point | home only, y=6,254 of 7,730 px (about the 9th screen); email + sector + newsletter tick. Copy promises "sectors **and regions**" but the form has no region field. Results and job pages: "job alerts by email" link is present but **rendered at 0 px height** | same pattern | B | MON | B |
| Alert from current search | **no** | **no** | B | MON | B |
| Saved jobs | yes: Save on every card and job page, "Saved n" counter | yes | B | MON | B |
| Recommendations | 4 similar roles plus a "N similar roles within <area>" link; Quick job match (on-device keyword overlap) | same | B | MON | B (vendor copy: profile matching) |
| Newsletter | footer email subscribe on every page | same | B | MON | B |
| Mobile horizontal overflow (home/results/job) | 0/3 | 0/3 | B | MON | B |
| Mobile targets <24 px / <44 px (per page) | 0 / 3 | 0 / 3 | B | MON | B |
| Mobile cookie banner height on first load | **382 px = 45% of 844** | same component | B | MON | B |
| axe home: rules (nodes), by impact | 4 rules: serious 3 (aria-hidden-focus 2, aria-tooltip-name 1, color-contrast 3), moderate 1 (heading-order); critical 0 | 3 rules: serious 2 (aria-hidden-focus 2, aria-tooltip-name 1), moderate 1; critical 0 | B | MON | B |
| axe results page | 2 rules: serious 1 (aria-tooltip-name), moderate 1 (heading-order) | same | B | MON | B |
| axe job page | 2 rules: serious 1 (aria-tooltip-name), moderate 1 (heading-order) | same | B | MON | B |
| Salary disclosed (JSON-LD baseSalary) | 38/81 (47%) | 41/106 (39%) | B | MON | B |
| Duplicate listings (same title + employer) | 16 groups, **18 extra copies (22%)** | 10 groups, 11 extra (10%) | B | MON | B |
| Off-market share on the national board | **37 of 76 (49%) tagged "Ireland & abroad" on the UK board** | 18 of 105 (17%) "Elsewhere (UK & abroad)" | B | MON | B |
| Job age (from datePosted) | median 20 d; 18/81 older than 30 d | **median 39 d; 60/106 older than 30 d**; 16 older than 60 d | B | MON | B |
| Remote flagged for Google for Jobs (jobLocationType) | 2/81 | 5/106 | B | MON | B |
| Biggest single advertiser | Gaia Talent 41/81 (51%) | Gaia Talent 86/106 (81%) | B | MON | B |

## 4. Ranked deltas for GreenJobs (by impact on candidates and employers)

| # | Gap | Evidence | User impact | Effort | Proposed fix |
|---|---|---|---|---|---|
| 1 | Duplicate listings crowd the results | "ecologist"+"London" on UK = 3 results, all one Mattinson "Senior Ecologist" (ids 11519369/70/74); 18/81 UK (22%) and 11/106 IE (10%) extra copies | Candidate sees 1 role posing as 3 and trust drops; other employers' ads sink | M | Dedupe at import on (employer, normalised title, region) and keep the newest; list the alternative locations on the one card |
| 2 | UK board is half non-UK | 37/76 (49%) UK on-site-apply roles tagged "Ireland & abroad"; "Hide Ireland/abroad" is off by default; a Galway role shows a "UK" tag in Similar roles on a London job | UK candidates wade through Irish roles; UK employers' ads are diluted | S | Turn "hide Ireland/abroad" on by default on .co.uk (and the mirror on .ie), and fix the country tag when the location is in IE |
| 3 | Job alerts are hard to find and can't follow a search | Only entry point is at y=6,254 of 7,730 px on home; the link on results and job pages renders at 0 px; no "alert me for this search"; region promised in the copy but missing from the form | Alerts are the main reason candidates come back; this hook is currently invisible | M | Visible "Email me jobs like this" on results (pre-filled with q/loc/sector) and on the job page, and add the region field |
| 4 | Salary often missing | 38/81 UK (47%) and 41/106 IE (39%) disclose salary; IE "ecologist"+Dublin: 0/6 | Salary is the top click driver; undisclosed roles get skipped | S/M | Require a salary range (or an explicit "not disclosed" reason) in the employer post form; nudge in the posting confirmation |
| 5 | Stale inventory on IE, and no date-posted filter | IE median age 39 d, 60/106 older than 30 d, 16 older than 60 d; no date-posted filter or relevance sort | Candidates apply to roles that are probably filled; employers get low-intent traffic | S | Auto-expire or ask for reconfirmation after 45 d; add a "Posted: 24h/7d/30d" filter |
| 6 | No distance search or empty-state recovery | Location is a substring match; "ecologist"+"Bristol" = 0 with no nearby, alert or broaden offer (yet "ecologist Bristol" is a suggested example on the same page) | Dead-end searches; regional candidates leave | M | Region/county gazetteer with radius (10/25/50 mi/km); the empty state offers nearby roles plus "alert me" |
| 7 | Home page weight | 3.9 MB / 136 requests / LCP 2.0 s unthrottled (mobile 4.0 MB); 3 client-logo PNGs total 1.29 MB (490/406/392 KB); hero MP4 1.5 MB | Slow first visit on mobile data, especially from paid or social traffic | S | Recompress logos to ≤20 KB WebP at display size; poster image only on mobile/Save-Data; lazy-load the video |
| 8 | Cookie banner covers half the mobile screen | 382 px of 844 px (45%) on first load, over the fixed Apply bar (top=786) | First impression is blocked and the CTA is hidden | S | Compact bottom bar ≤120 px with Accept / Essential only / Settings |
| 9 | Remote/hybrid hidden on cards and for Google | Workplace is a filter but not a card field; JSON-LD jobLocationType set on only 2/81 UK and 5/106 IE | Remote seekers can't scan; roles missing from Google's remote filter | S | Add the workplace chip to the card; emit `jobLocationType: TELECOMMUTE` (plus applicantLocationRequirements) for remote roles |
| 10 | Accessibility serious issues on every page | aria-tooltip-name (serious) on 6/6 pages; aria-hidden-focus 2 nodes on both homes; color-contrast 3 nodes on UK home; heading-order on 6/6 | Screen-reader and low-vision users; public-sector advertisers expect WCAG 2.2 AA | S | Name the tooltip, remove focusables from aria-hidden regions, fix the 3 contrast pairs, fix the heading levels |
| 11 | Apply needs a fresh CV upload every time | 4 required fields including the CV file on 181/187 jobs; no saved-CV reuse seen (signed-in flow not tested) | Friction for repeat applicants, though no account is required (a strength to keep) | L | Optional "remember my details and CV" for signed-in candidates, keeping guest apply |

Strengths to keep (measured): no-account on-site apply (94-99% of jobs); the apply CTA is above the fold on desktop and in a fixed bar on mobile; job and results pages are light (231-494 KB, LCP ≤456 ms); 0 mobile overflow and 0 targets under 24 px; shareable filter URLs; salary-position chart and similar roles on job pages.

## 5. Parity tests to add (CI or post-release smoke, read-only)

1. Search "ecologist"+"London" (UK) and "ecologist"+"Dublin" (IE): no two result cards share employer + normalised title + region.
2. Inventory: duplicate (title, employer) extra copies ≤ 2% of live jobs per site.
3. UK default results: ≤ 10% of cards tagged Ireland/abroad (and the mirror test on IE).
4. A card's country tag matches the location's country (Galway is never tagged "UK").
5. On the results page and the job page, an "alert me" control is visible (height > 0) and pre-filled with the current q/loc/sector.
6. The home alert form has a region field whenever the copy mentions regions.
7. Live jobs with datePosted older than 60 d and no reconfirmation = 0.
8. A date-posted filter exists and `?posted=7` narrows results.
9. A zero-result search renders a nearby-roles or broaden suggestion plus an alert offer.
10. Home desktop transfer ≤ 1,500 KB and ≤ 60 requests; every logo image ≤ 50 KB.
11. Home LCP ≤ 2,500 ms on mobile emulation with 4G throttling.
12. Mobile cookie banner height ≤ 25% of the 844 px viewport.
13. At 390x844, the job page Apply control is visible without scrolling (the fixed bar).
14. At 390 px, scrollWidth equals viewport width on home, results and job pages; 0 targets under 24 px.
15. axe (wcag2a/aa/21/22): 0 critical and 0 serious on home, results and job page for both sites.
16. Each card shows a workplace chip; JSON-LD jobLocationType is present for every role with workplace=Remote.
17. Salary disclosure share is reported per site in the smoke output, to track against a target set by the operator.
