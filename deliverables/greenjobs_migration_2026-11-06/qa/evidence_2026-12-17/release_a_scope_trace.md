# Release A scope trace (17 Dec 2026)

Read-only check. Nothing was sent, committed, pushed or written to production.

- Production baseline: `78e6043442f9cbf7f1006c4da947539b3171d960` (`https://www.greenjobs.co.uk/api/health` reports this release, 17 Dec 14:15 UTC).
- Combined candidate: `e1dedc33a18ce14dab0d729b308dfe1377094fd9`, tip of `origin/release/2026-12-15-small-fixes` (`https://greenjobs-gj-stg-uk.pages.dev/api/health` reports this release, same time).
- Render: Chromium (Playwright), anonymous, 1440x900 and 390x844, staging IE and UK plus production IE and UK. Raw records are session scratch only (`out2.json`, `out3.json`); not committed.
- Labels: **[src]** verified by source, **[exec]** verified by execution, **[inf]** inferred, **[NOT PROVEN]**.
- Paths: `M/` = `deliverables/greenjobs_migration_2026-11-06/`, `D/` = `deliverables/greenjobs_redesign_2026-09-22/`, `G/` = `execution/gtm_client_workflows/greenjobs_redesign/`, `T/` = `tests/greenjobs_redesign/`.
- Mailbox limit: the Gmail connector reads one mailbox. A search of its sent mail after 14 Dec for the three release dates returned no client-facing message, so the dates 21 Dec, 23 Dec and 7 Jan are **[NOT PROVEN]** as a written commitment to the client. Their only source found is the operator directive `M/qa/directives/GJ-CTO-RELEASE-V1.3.0.md:167-189`.

## 1. Trace of the 13 items to client correspondence

The 13-item list itself comes from the operator directive (`GJ-CTO-RELEASE-V1.3.0.md:167-189`), not from a client message. The table in `M/qa/evidence_2026-12-17/acceptance_package.md:98-118` repeats it.

| Item | What | Client source | Label |
|---|---|---|---|
| A1 | LinkedIn footer link to `https://www.linkedin.com/company/365837` | Rashieda, 11 Dec, Gmail message `1a2651e3fccebcc5` (thread `1a2646edabd5bf2c`), first point; repeated 14 Dec in `1a275d2eeba50fda` ("please can this be corrected asap"). Register `M/qa/MASTER_OPEN_ITEMS.md:232` (H18, request 1) | [src] |
| A2 | B Corp logo bigger, top right corner, linked to `https://www.bcorporation.net/en-us/` | Same message `1a2651e3fccebcc5`: "As per last weeks email, please make it bigger and move to right top corner". Register H18 request 7. The "last week's email" is probably thread `1a241dba88b7d84e` (4 Dec, "Website feedback and a few things to look at"); not opened in full | [src] for the 11 Dec ask; [inf] for the earlier mail |
| A3 | B Corp wording | `1a2651e3fccebcc5`, exact sentence supplied by the client ("B Corp Certification is a globally recognised benchmark ... accountability and transparency."). H18 request 6 | [src] |
| A4 | Network wording | `1a2651e3fccebcc5`, exact sentence supplied ("The specialist recruitment network dedicated to the environmental, sustainability and renewable energy sectors since 2008."). H18 request 5 | [src] |
| A5 | Specialist board logos | Rashieda, 11 Dec, Gmail message `1a263b665103111b` ("Logos", 8 image files). Register `MASTER_OPEN_ITEMS.md:224` (H10) | [src] |
| A6 | Typography | `1a2651e3fccebcc5`: "Font consistent throughout and use just two or three text sizes?". H18 request 8, rules recorded in `MASTER_OPEN_ITEMS.md:236` (H22) | [src] |
| A7 | "Other smaller presentation improvements" | No client message names any requirement. Only source: `GJ-CTO-RELEASE-V1.3.0.md:174` "Remaining approved presentation corrections" and `acceptance_package.md:110` (already marked untraced). No list of named requirements exists | **[NOT PROVEN]** |
| B1 | Editor formatting | Ticket 149 / GRE-5 (Rashieda, 9 Dec), register `MASTER_OPEN_ITEMS.md:110` (F23); again 14 Dec in `1a2740f2cca89a2c` (bold headings not bold, bold heading in a different font) | [src] |
| B2 | Employer application email | Ticket 176 "Email applications" (Rashieda, 10 Dec), register `:233` (H19); also `1a2651e3fccebcc5` third point | [src] |
| B3 | Employer email addresses (copy) | `1a2651e3fccebcc5`, second point: the two employer-page email links "opens Outlook, does nothing if using Gsuite". H18 request 2 | [src] |
| B4 | Page refresh | Rashieda, 14 Dec, `1a2740f2cca89a2c` ("when I refresh I get the same thing", referring to the issue Diana reported the week before) | [src] |
| B5 | Email-client fallback (Open in Gmail) | The same single point of `1a2651e3fccebcc5` as B3. `acceptance_package.md:114` already says "as part of B3 (not a separate client item)" | [src] |
| B6 | "Remaining approved functional improvements" | No single client message. Parts: delivery-failure alert wording is internal (register `:234`, H20); Quick Match privacy is an operator decision; folder gate is R19; "all imported CVs" view was promised in the operator's own release notes of 11 Dec (point 14) and is not built (`acceptance_package.md:116`) | [src] for the parts, **[NOT PROVEN]** as a client item |

**B5 overlaps B3: yes.** One client sentence produced both; build commit `ae11dd07` delivers both together. Distinct client-traceable items: A1 to A6 (6) and B1 to B4 (4) = 10. B5 is a duplicate; A7 and B6 are operator catch-all lines. So "13" is 10 client items + 1 duplicate + 2 untraced buckets. [src]

## 2. A2 B Corp logo, production against staging

Header mark (`.hdr__bcorp img`), home page, measured box in CSS pixels. [exec]

| Site | Viewport | Shown | Width x height | Left x, top y | Position in header | Linked |
|---|---|---|---|---|---|---|
| Production IE | 1440x900 | yes | 19 x 32 | 819, 20 | middle of the header; 602 px from the right edge; four controls sit to its right | no |
| Production UK | 1440x900 | yes | 19 x 32 | 819, 20 | same | no |
| Staging IE (e1dedc33) | 1440x900 | yes | 28.5 x 48 | 1326, 12 | last item on the right (link box 1318 to 1362, the same right edge as the content column) | yes, `https://www.bcorporation.net/en-us/`, new tab |
| Staging UK (e1dedc33) | 1440x900 | yes | 28.5 x 48 | 1326, 12 | same | yes |
| Production IE | 390x844 | **no** (hidden, 0 x 0) | n/a | n/a | n/a | no |
| Production UK | 390x844 | **no** | n/a | n/a | n/a | no |
| Staging IE (e1dedc33) | 390x844 | yes | 23.7 x 40 | 286, 16 | second from the right; the menu button (328 to 372) is to its right | yes |
| Staging UK (e1dedc33) | 390x844 | yes | 23.7 x 40 | 286, 16 | same | yes |

- "Bigger": desktop height 32 to 48 px (+50%), area 608 to 1,368 px2 (2.25x); phone 0 to 40 px. PASS. [exec]
- "Right top corner": desktop PASS (rightmost header item). Phone: top right area, but not the last item; the menu button keeps the corner. [exec]
- "Link": PASS on staging, absent on production. No horizontal overflow at either width. [exec]
- CSS source: baseline hides the mark below 720 px (`display:none`, 32 px high from 720 px); candidate shows 40 / 44 / 48 px at phone / 720 px / 1240 px (`D/src/css/styles.css`, rules `.hdr__bcorp`). [src]
- The second mark in the hero (72 px desktop, 56 px phone) is the same size on production and staging; staging changes only its link target to the `/en-us/` address. [exec]

## 3. A6 typography against the recorded rules of 13 December

Rules: `M/qa/MASTER_OPEN_ITEMS.md:236` (H22). Measured on home, jobs, employers, about and account pages, 1440 wide, staging IE and UK in light and dark, production in light. Root font size 16 px. [exec]

| # | Recorded rule | Staging e1dedc33 | Production 78e6043 | Verdict on staging |
|---|---|---|---|---|
| 1 | Navigation links 0.95rem | 0.95rem, Nunito 500 | 0.95rem | PASS (unchanged, as the 13 Dec correction requires) |
| 2 | Buttons 0.98rem | 0.98rem, Nunito 600 | 0.98rem in the header; also buttons at 0.88rem and 0.80rem | PASS |
| 3 | Large buttons 1.08rem and 1.05rem | 1.05rem (2, desktop home) and 1.08rem (3, phone home) present | same | PASS |
| 4 | Search suggestions 0.95rem | not measured (needs typing in the search box) | not measured | NOT PROVEN |
| 5 | Small text (0.68rem to 1.1rem) on three sizes: 0.85, 0.9, 1.0rem; 5 fixed-width labels exempt | Inside the range and not exempt, still off the three sizes: home `small` 0.80rem x9; jobs `p.muted` 0.78rem x1, `small.muted` 0.75rem x1, `p.muted` 0.80rem x1, `small` 0.938rem x1; hero eyebrow 1.10rem x2 (edge of the range). Exempt and present: search label 0.72rem x2, keyboard hints 0.72rem x3. Below the range (rule does not cover them): ad label 0.625rem x2 per page, employer badge 0.62rem (UK 10, IE 2) | Many more: links 1.06rem (8 home, 165 UK jobs), links 0.80rem x4 per page, buttons 0.80 / 0.88rem, 0.82rem, 0.75rem | **PARTIAL**: 13 elements in 4 places still off the three sizes; large improvement on production |
| 6 | Section headings on one size | Section H2 = 3.6rem everywhere (home 6 UK / 5 IE, employers 5 / 4, account 3). One home H2 at 2.4rem (production 2.6rem). Phone: 2.0rem, with one at 1.6rem | 3.6rem plus one at 2.6rem; jobs H2 1.1rem | PASS with 1 exception (the single 2.4rem H2 on home) |
| 7 | Sub-heading sizes 1.2 to 1.35rem and chart text not touched | H3 1.25rem x9 and 1.2rem present, same as production | same | PASS |
| 8 | Light and dark checked | Sizes and counts identical in light and dark on all 5 pages, IE and UK | n/a | PASS |

- Families: two only, Nunito (text) and Fraunces (headings), on both staging and production. [exec]
- Against the client's own words ("just two or three text sizes"): staging home at 1440 uses 19 distinct font sizes (production 23). The recorded rule narrows the ask to small text and section headings; the literal ask is not met and was not promised in the register. [exec]
- Overall A6: recorded rules 6 of 8 PASS, 1 PARTIAL (rule 5), 1 NOT PROVEN (rule 4). Not a clean PASS.

## 4. A5 specialist board logos

Staging e1dedc33, header logo after loading the page with the parameter. Identical at 1440x900 and 390x844. [exec]

| Board | UK `?board=` | UK `?sector=` (the sector string production's forward sends) | IE `?board=` | IE `?sector=` |
|---|---|---|---|---|
| ConservationJobs | own logo | GreenJobs logo (forward sends the Ecology sector) | GreenJobs logo | GreenJobs logo |
| EcologyJobs | own logo | GreenJobs logo | GreenJobs logo | GreenJobs logo |
| EnvironmentalJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| RenewableEnergyJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| SolarJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| WasteJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| WaterJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| WindJobs | own logo | own logo | GreenJobs logo | GreenJobs logo |
| Total | 8 of 8 | 6 of 8 on production's real forwards | 0 of 8 | 0 of 8 |

- A sector string that starts with "conservation" does select ConservationJobs (rendered: `?sector=conservation, nature recovery & biodiversity` shows the ConservationJobs logo; `D/src/js/main.js:432`). That gives the earlier "7 of 8 via `?sector=`" count. It does not help production, because production's forward for the conservation domain does not send that string (next point). [exec + src]
- **Why Ecology via `?sector=` shows no board logo** [src]: two boards share one sector in the map: `conservationjobs` and `ecologyjobs` both carry `'ecology, nature recovery & biodiversity'` (`D/src/js/main.js:418-419`). `boardOfSector` picks a board only when exactly one board matches the sector (`main.js:433-434`); with two matches it keeps a board already stored for the tab, otherwise returns nothing (`main.js:435-436`), so the GreenJobs logo stays. This is deliberate: the code comment says guessing would show one domain's visitors the other's logo (`main.js:408-416`), and commit `11216ec5` states it.
- **What R20 is** [src]: `M/qa/GO_NOGO_2026-12-15_maintenance.md:127`: "Conservation and Ecology cannot get their own logos | both domains forward to one identical URL | prod config | change 2 production redirect entries | operator authorisation | open". In `G/ops/generated/bulk_redirects.json` the entries for `conservationjobsuk.com/` and `ecologyjobsuk.com/` both target `https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity`. The candidate keeps production's redirects unchanged (commit `5533aadf`; the redirect file has no diff between baseline and candidate).
- **The 2 logos that depend on R20**: ConservationJobs and EcologyJobs. Until the 2 production Cloudflare redirect entries carry `?board=conservationjobs` and `?board=ecologyjobs`, visitors arriving from those two domains see the GreenJobs logo. The other 6 work on production's existing forwards. [src + exec]
- **IE** [src]: the swap is limited to the UK edition in code (`main.js:448` `if (ED === 'uk' && BOARDS[k])`, and the block at `main.js:450`). The client's mail `1a263b665103111b` asks that the logo "change depending on which job board a visitor selects ... each website could display its own corresponding logo" and says nothing about Ireland or the UK. The register decision "menu, footer and the IE site keep the GreenJobs logo" was "taken from the client mail and existing product, no client questions" (`MASTER_OPEN_ITEMS.md:224`). Supporting facts: all 8 specialist domains forward to greenjobs.co.uk, and the client's own signature links for the 8 boards all point to `greenjobs.co.uk/uk/jobs/?sector=...`. So UK-only is **[inf]**; a client instruction to exclude IE is **[NOT PROVEN]**.
- Logo box: the board logo is drawn in the same 169 x 36 box as the GreenJobs logo (141 x 30 on phone) with `object-fit:contain` (`D/src/css/styles.css`, `.hdr .logo__board`). Whether each of the 8 reads well at that size was not judged by eye in this run. [exec for size; visual quality NOT PROVEN]

## 5. A1, A3, A4 re-verified by render on staging e1dedc33

| Item | Staging IE | Staging UK | Production (both) | Verdict |
|---|---|---|---|---|
| A1 LinkedIn | footer link = `https://www.linkedin.com/company/365837`, desktop and phone | same | `https://www.linkedin.com/groups/2052280/` | **PASS** on staging [exec] |
| A3 B Corp wording | client's exact sentence present in page text (2 places incl. footer) and as the logo's hover title | same | absent | **PASS** on staging [exec] |
| A4 Network wording | client's exact sentence present in the footer; also on the root 404 page | same | absent | **PASS** on staging [exec] |

The 7 items earlier verified on `c40ed6d2` (A1, A2 markup, A3, A4, B3, B4, B5; `MASTER_OPEN_ITEMS.md` section K item 7):

1. Re-verified by render on e1dedc33 in this run: A1, A2 (now by measured render, not markup only), A3, A4, B3 (employers page: 4 "Copy email address" buttons UK, 3 IE), B5 (4 "Open in Gmail" links UK, 3 IE; production has 0). Total 6. [exec]
2. Not re-verified on e1dedc33: B4 (page refresh). It rests on the `c40ed6d2` check and on source (`G/platform_worker/src/security_headers.js`, commit `3cad4fd6`). [inf]
3. e1dedc33 differs from c40ed6d2 only by the "No CV" label (commits `a03ff5ee`, `b6f5e6a9`: `G/platform_worker/src/routes/applications.js` and its test), so no presentation file changed between the two. [src]

## 6. Cross-country sign-in correction

- In the register: yes, as H23 (`MASTER_OPEN_ITEMS.md:237`), P0 incident of 14 Dec, sign-in returns HTTP 405 after the country switch. The words "cross-country" do not appear in the register; they appear in `M/qa/directives/MASTER_RELEASE_DIRECTIVE_2026-12-15.md:129` as "Cross-country sign-in redesign", listed outside the maintenance release. Incident file: `M/qa/INCIDENT_2026-12-14_signin_405.md` (line 3: "Nothing is deployed, and production is unchanged"). [src]
- Commits: fix `3f745b50`, containment `5ca6089a`, narrowing `47a26ba8`, merged by `2411c20b`. All four are in the history of the release branch, and then **reverted** by `283c0ea2` ("Revert Merge ... gj-signin-405-hotfix"). [src]
- **In e1dedc33: no.** `git diff 78e6043 e1dedc33` is empty for `accounts/routes.js`, `formpage.js` and `index.js` under `G/platform_worker/src/` (the files the fix changed); production routes in `wrangler.toml` count 80 at both baseline and candidate, against 82 on `origin/main` (the 2 added routes are the containment). [exec]
- **In the production baseline 78e6043: no** (same evidence; the incident file confirms production is unchanged). [exec + src]
- Where it lives: on `main` only (82 routes), as `acceptance_package.md:116` says ("sign-in country fix on main only"). The operator's client update of 14 Dec (Gmail `1a275c6587a1df2c`) lists "Sign-in: the country switch and links between the two sites now go to the right domain" among built items; neither Release A nor the combined candidate ships it. Documented workaround on production: sign in from the own edition's address (incident file line 128). [src]

## 7. Smallest Release A candidate

Range `78e6043..e1dedc33`: 47 commits = 43 non-merge + 4 merges (`2411c20b`, `b7f2b434`, `4b263843`, `e1dedc33`). [exec]

| Class | Count | Commits |
|---|---|---|
| Release A item | 12 | `f4bfd8bb` (A1, A3, A4, A2), `7826e97f` (A2), `686aa823` (A2), `009676da` (A2, JS budget), `45f3d129` (A6), `6ea5b940` (A6), `11216ec5` (A5, final form); superseded or net-zero: `01527b5b` (A5 first form with redirect change), `1b6acbb4` (redirect oracle for `?board=`), `eea8efdd` (holds A5 back), `5533aadf` (restores production redirects), `b8f6c9ad` (regenerated site assets) |
| Release B | 21 | B3/B5: `ae11dd07`, `4efccede`, `d27d2f4c`; B2: `b8331791`, `3af63fce`; B1: `da71e0cb`, `72bddd51`; B4: `3cad4fd6`; B6: `ea79aec2` (alert), `5dded150`, `62a5b280`, `584cc2ee` (Quick Match privacy, net kept), `3f5e336a`, `05473460`, `c40ed6d2` (folder gate), `a03ff5ee`, `b6f5e6a9` ("No CV" label); sign-in, net zero: `3f745b50`, `5ca6089a`, `47a26ba8`, `283c0ea2` |
| Test-only | 4 | `1bfed118`, `6263abaa`, `cdc17371`, `39a1448a` |
| Other (release tooling, CI, dropped feature, records) | 6 | `8a7ec16f`, `3914b230`, `64175403`, `75b0c9be`, `899571fb` (staff erase added then dropped), `1eb3a1c2` |

Cherry-pick test [exec]: `git worktree add --detach /tmp/claude-0/s/254238327527/scratchpad/rel_a_try 78e6043...`, then `git cherry-pick -n` of the 7 effective Release A commits in order: `f4bfd8bb`, `7826e97f`, `686aa823`, `009676da`, `45f3d129`, `6ea5b940`, `11216ec5`. **All 7 applied with 0 conflicts.** The worktree is left in place with the result staged; nothing committed or pushed.

Files the Release A set touches (22):

1. Site source (14): `D/src/css/styles.css`, `D/src/js/main.js`, `D/src/js/jobs.js`, `D/src/templates/_shell.html`, `D/src/templates/home.html`, `D/src/templates/404root.html`, and 8 new logo files under `D/src/assets/boards/`.
2. Build tooling (2): `G/build_site.py`, `G/validate_site.py` (JS size budget +2 KB).
3. **`platform_worker/` (2): yes.** `G/platform_worker/src/render/pages.js` and `G/platform_worker/src/site_assets.gen.js` (both from `f4bfd8bb`; the second also from `686aa823`). Release A therefore needs a Worker deploy, not only a Pages deploy.
4. **`tests/` (4): yes.** `T/platform/footer_linkedin.test.mjs`, `T/platform/board_logos_h10.test.mjs` (new), `T/test_brand_live.py`, `T/test_build.py`.

Checks on the cherry-picked tree:

- Against e1dedc33 the Release A files differ only where Release B edited the same files: `styles.css` (copy-confirmation message and Gmail link rules), `main.js` (copy button messages), `build_site.py` (editor mark, employer email row). `jobs.js`, the three templates, `validate_site.py`, `pages.js` and `site_assets.gen.js` are byte-identical to e1dedc33. [exec]
- `footer_linkedin.test.mjs` + `board_logos_h10.test.mjs` run in the worktree: 11 tests, 11 pass, 0 fail. [exec]
- Not done: the full offline pack, a site build and a staging deploy of this Release A-only tree. Staging today runs the combined candidate, so every render result above proves the combined candidate, not this subset. A Release A-only build is **[NOT PROVEN]** until it is built and deployed to staging once.
- Covering-test note: 4 test files change, so the release gate's "covering tests changed since baseline" rule may flag cases for this subset as it did for the combined candidate. [inf]

## 8. The three NOT-BUILT features against the signed agreement

Signed file: `M/outbound_2026-11-25/signed/GreenJobs_ProdCraft_Agreement_Signed.pdf`, 4 pages, a scan with no text layer (python text extraction returns 3 characters). Pages 1, 2 and 4 were rendered to images and read. The scope text on pages 1 and 2 reads the same as `M/outbound_2026-11-25/SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md` lines 29 to 63 and as the text layer of the unsigned PDF sent on 26 Nov (`GreenJobs - Proposal and Agreement.pdf`). Page 4 carries both signatures (client dated 26 November 2026, ProdCraft dated 6 December 2026). Page 3 was not read. No machine diff of the signed scan was possible (no OCR tool installed), so the match is by reading: [src], with that limit.

Signed wording used below:

- Switch-over item 1 (signed page 1; md line 29): "Both boards live on greenjobs.ie and greenjobs.co.uk with GreenJobs' current jobs, and GreenJobs staff posting, editing and closing jobs in an admin console."
- Changes and support (signed page 2; md line 61): "A change is an edit to content, copy, sectors, salary bands or settings, or a small adjustment to an existing page; anything else is a new feature, which ProdCraft may decline."
- Not included (signed page 2; md line 63): "Not included. Online purchasing and card payment, articles, reports and paid advertising."

| Feature | Verdict | Basis |
|---|---|---|
| (a) Staff create a company, with near-match warning (J1-COMPANY-004) | **NOT PROVEN** (neither in scope nor excluded) | The signed scope names only "GreenJobs staff posting, editing and closing jobs in an admin console". Company creation and a near-match warning are not mentioned, and are not in the "Not included" line. Under the signed definition it would be "a new feature, which ProdCraft may decline". No later written commitment found in `M/outbound_2026-11-25/` (search for near-match and company creation: 0 hits) |
| (b) Admin reports: views, clicks, applications as CSV (J1-ACCOUNTS-003, -004) | **Excluded** | Signed "Not included. ... reports ...". The only report in scope is ProdCraft's own "A monthly report" under Maintenance (signed page 2; md line 56), which is a different thing. No later written commitment found |
| (c) Banner management (J1-ACCOUNTS-005, -006) | **Excluded, by reading "paid advertising" as covering banners** [inf] | Signed "Not included. ... paid advertising." The word "banner" does not appear in the signed text. The operator's mail to the client of 26 Nov only asks for "The end dates of the current banners and sponsorships" (`M/outbound_2026-11-25/EMAIL_DIANA_2026-11-26.txt:27`), which is a question, not a commitment to build banner management |

Register line `MASTER_OPEN_ITEMS.md` section K item 16 says "match to the signed PDF not verified": the wording match is now checked by reading the signed scan (pages 1, 2, 4).

## Blocking points for Release A (21 Dec)

1. No Release A-only build exists on staging. The 7 commits cherry-pick cleanly, but that tree has not been built, tested in full or deployed. All render evidence is for the combined candidate.
2. A7 has no named requirement. It cannot be accepted or failed; it should be dropped from the list or given a named list by the operator.
3. A5 delivers 6 of 8 logos on production's existing forwards; ConservationJobs and EcologyJobs need the 2 production redirect entries (R20, operator authorisation). IE shows no board logo by design; the client was never asked.
4. A6 is not a clean PASS: 13 small-text elements in 4 places are still off the three sizes, one home section heading is at 2.4rem, and search suggestions were not measured. The client's literal "two or three text sizes" is not met (19 sizes on the home page).
5. Release A needs a Worker deploy (2 `platform_worker/` files), not only a static-site deploy.
6. The sign-in country fix announced to the client on 14 Dec is in neither production nor the candidate; Release A does not change that.
7. The date 21 Dec was not found in any message to the client in the mailbox searched.
