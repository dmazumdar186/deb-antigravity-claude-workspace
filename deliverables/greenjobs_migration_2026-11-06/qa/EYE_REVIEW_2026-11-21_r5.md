# GreenJobs staging: human-eye review, round 5 (2026-11-21)

**Verdict: FAIL.** 0 blockers, 3 majors and 7 minors (all new). No regressions were found against the r4 list, and 3 of the 4 r4 minors are now fixed. All three majors affect paid or promised features: employer logos on Worker-rendered pages, the Featured placement, and the banner click-through targets.

- Boards: https://greenjobs-stg-ie.pages.dev/ie/ (141 roles) and https://greenjobs-stg-uk.pages.dev/uk/ (77 roles). Job pages and `/jobs/` return `x-gj-render: worker`. Home, employers, contact, report-a-concern and account are static pages.
- Method: Playwright Chromium, light theme, deviceScaleFactor 1. Phone viewports were 360x780, 390x844 and 430x932 (isMobile, touch), plus a 1440x900 laptop. Every page was scrolled top to bottom before its full-page shot. I read the screenshots myself, using contact sheets for the full pages and direct reads for viewport shots.
- Pages on each edition and width: home, jobs list, 2 Worker job pages (IE 11501460 and gaia-9360; UK 11502133 and 11501402), employers, contact, report-a-concern and account. That is 64 page, width and edition combinations.
- Additional checks:
  - A logo audit on every IE and UK job page (141 + 77) and on every list page.
  - The Featured badge and its ordering on all list pages.
  - 10 sampled old-URL redirects and 9 banner and tile targets.
  - 5 apply submissions.
  - Both RSS feeds.
- Screenshots are in `/home/user/deb-antigravity-claude-workspace/.tmp/eye_r5/`, with contact sheets in `sheets/`. Full pages are named `{ed}-{width}-{page}.png`.
- Expected on staging and not reported: "[Test data]" titles, and `"delivery":"dry_run"`.

## New defects

| # | Severity | Page URL | Viewport | What I saw | Evidence |
|---|---|---|---|---|---|
| R5-1 | **major** | https://greenjobs-stg-uk.pages.dev/uk/jobs/ and Worker job pages, e.g. https://greenjobs-stg-uk.pages.dev/uk/jobs/11501574/ and https://greenjobs-stg-ie.pages.dev/ie/jobs/11501646/ | all | **One-letter monograms appear where a logo exists.** The Worker-rendered list and job pages show "D" for Dacorum Borough Council, "C" for Commonland, "E" for Environmental Standards Scotland and "S" for South Ken Culture Quarter. The static home and the /uk/ecology-jobs-uk/ landing page show real logos for these employers (for Dacorum, Logo_83164.jpg returns 200). Scale: 42 of 77 UK job pages have a monogram in the job header. On IE, both Commonland pages (11501646 and 11501648) do, and the Commonland list cards do. CHM Recruit shows "C", although its Featured Employer tile is on the same page. The same gap affects the UK list for Welsh Government, Veolia, Jacobs, Arup, Haskoning and others; these may simply have no logo on file. Where an img is present, the alt text is correct. | uk-390-dacorum-job.png, sheets/uk-360-jobs-0.png, sheets/uk-1440-job-0.png, redir-0.png (logos on the static page) |
| R5-2 | **major** | https://greenjobs-stg-ie.pages.dev/ie/jobs/ and https://greenjobs-stg-uk.pages.dev/uk/jobs/ | all | **Featured jobs have no badge and are not pinned on the jobs list.** On all list pages (IE 6, UK 4), 0 cards show "Featured", and the list is ordered newest first. Yet the home "Latest roles" shows 8 of 8 cards with a green Featured badge on both editions. The employers page sells "Featured job at the top of results pages: Included". | sheets/ie-1440-jobs-0.png, sheets/ie-1440-home-0.png, sheets/uk-1440-employers-1.png |
| R5-3 | **major** | Banner and tile targets, e.g. https://greenjobs-stg-uk.pages.dev/uk/jobs/index.html?q=Thomson%20Environmental%20Consultants | 1440 (same links on phones) | **Paid ads click through to "No roles match".** The UK Thomson Environmental Consultants leaderboard and tile go to 0 roles. The IE EirGrid, Veolia and Meath County Council tiles also go to 0 roles. CHM Recruit (1), Ofwat (1), Mattinson (32), Power NI (3) and Gaia (116) do resolve to results. An advertiser's click lands on an empty search. | ad-0.png |
| R5-4 | minor | All pages, header and footer ad blocks | all | The leaderboards carry no visible "Advertisement" or "Sponsored" label. `rel="sponsored noopener"` is present on all 13 IE and 16 UK ad links. The "Featured employers" tile block also includes Facebook, X, LinkedIn and CV Writers, which are not employers. | sheets/uk-1440-job-2.png, sheets/ie-390-account-0.png |
| R5-5 | minor | Jobs list and Similar roles cards | all, worst at 1440 list rows | Card logos render at about 45x22px inside a 52px box. The Gaia, Mattinson and NRW logos cannot be read at that size: they look like a grey smear or a green dot. | sheets/ie-1440-jobs-0.png, sheets/uk-1440-job-1.png |
| R5-6 | minor | https://greenjobs-stg-uk.pages.dev/uk/ | all | "Latest UK roles: The newest vacancies on the board" shows only Featured roles. It leaves out the newest role, Site Manager - Ham Wall (posted today), which is first on /uk/jobs/. | sheets/uk-360-home-0.png |
| R5-7 | minor | Worker job pages, e.g. https://greenjobs-stg-uk.pages.dev/uk/jobs/11502133/ | all | The footer of the description shows an internal ID to candidates: "reference uk:strat:11502133" (IE: "reference ie:strat:11501460"). | sheets/uk-1440-job-1.png, sheets/ie-360-job-0.png |
| R5-8 | minor | CV Writers banner and tile, both editions | all | The link is plain `http://www.cv-writers.org.uk/aap.php?...`, not https. | res json (ads) |
| R5-9 | minor | https://greenjobs-stg-uk.pages.dev/uk/ | 360 | The hero stats pill wraps badly: "77" sits alone on the left, and "live green roles across the UK / this week" is centred beside it on 2 lines. | sheets/uk-360-home-0.png |
| R5-10 | minor | `/assets/banners/BANNER_fea_22545.png` (UK Thomson tile) | all | A 120x60 tile is a 490 KB PNG, loaded on every UK page. The other tiles are 3 to 7 KB. | curl size check |

Severity counts (new): blocker 0, major 3, minor 7.

## r4 list re-checked (regressions)

| r4 item | Status r5 | Evidence |
|---|---|---|
| R4-1 Pixel 7: confirmation below the fold after Send | Fixed at 390 | "Application received…" is in view under "Application sent" (ie-390-apply-after-vp.png). |
| R4-2 Breadcrumb spacing and wrap | Fixed | One line with an ellipsis ("Ecology, nature recovery & biodi…") at 390 (uk-390-dacorum-job.png). |
| R4-3 Duplicate view-transition-name console error | Not reproduced | 0 console errors on all 64 page loads. I did not repeat the card-click transition. |
| R4-4 IE/UK switch hidden in the header at 390 | Fixed | The switch shows in the header at 360, 390 and 430. |
| r1 to r3 items (B1–B3, M1–M6, m1–m5, N1–N9, R3-1–R3-7) | No regression seen | No closed pages and counts are consistent (141 / 77). Footer © 2008–2026. No .asp, Strategies or Keith links. CV apply works. Edition switch is correct. |

## Verified fine

- **Layout:** Document width equals viewport width on all 64 combinations. There are 0 broken images, 0 images without alt, 0 console errors and 0 HTTP errors ≥400. The leaderboards scale to 354x45 on phones and the tiles sit in a 2-column grid with no overflow.
- **Banners:** On both editions, 468x60 leaderboards render in the header and above the footer, and 120x60 Featured Employer tiles render on every page. Every ad link has `rel="sponsored noopener"`. All 23 banner assets return 200 with an image content type.
- **New pages:** /contact/, /report-a-concern/ and /account/ read correctly on both editions and at all widths, with phone, email, hours, head office, the grievance address, next steps and the "accounts coming back in the next phase" copy. There is no placeholder text.
- **Employers page:** The logo wall shows real logos only, with no empty or placeholder tiles. The "Y / Your job title" card is the intended live preview inside the Post a job form.
- **Apply on Worker job pages:** I made 5 submissions (IE 390 and 1440; UK 360, 390 and 1440) with a PDF CV. Each returned 201 `{"ok":true,"status":"received","delivery":"dry_run"}` and showed "Application received. Thank you: it is on its way to the advertiser."; the button and sticky bar change to "Application sent".
- **Redirects** (10 sampled from bulk_redirects.json, with the target path opened on staging): all returned 200 and showed real content.
  - Sector filters applied with chips: Built environment 16 (UK) and 22 (IE), Wind energy 2 (IE).
  - Location filter: Limerick 11.
  - Job 11485443 opens a live job page.
  - The ecology landing page lists 17 roles.
  - The generic targets (ireland, seasonal, design, production-operations) land on the full list, as mapped.
- **RSS:** https://greenjobs-stg-uk.pages.dev/jobboard/xmlfeeds/jobfeed.asp returns 200 with `application/rss+xml`. It is well-formed RSS 2.0 with an atom:self link and 77 items, each with a title, link, guid, description and an RFC-822 pubDate. The IE host feed has 141 items.
