# B9: what users can do on GreenJobs, compared with the old site and Welcome to the Jungle

28 Dec 2026, code at origin/main f5b8b37d. Tracker row B9. This is the one list per role. It builds on two older files:
`B9_parity_measurement_2026-12-07.md` (measured page quality) and `B9b_employer_editor_parity_2026-12-09.md` (the text editor).

## Result

| Role | Built | Partly built | Not built | All |
|---|---|---|---|---|
| Candidate | 26 | 6 | 8 | 40 |
| Employer | 16 | 7 | 10 | 33 |
| GreenJobs staff | 18 | 1 | 3 | 22 |
| All | 60 | 14 | 21 | 95 |

Every built behaviour has at least one test. 2 partly built ones have none: C40, S22.

The gaps that matter most, in my order:

1. A signed-in candidate's application is stored as a guest (G76, a fault in a built part). M.
2. No alert from a search, although the old site had it. M.
3. No filter by date posted. S.
4. Employers cannot upload their own logo, add colleagues, copy or preview a job. S to M each.
5. A company that registers twice is not noticed. S.
6. No application status for candidates and no stages for employers. L.

## How to read it

1. BUILT: in the code and tested. PARTLY: some of it is missing, see the note. GAP: not in the code; nothing was built for this file.
2. Size: S = under an hour, M = half a day, L = a day or more.
3. A test named here runs offline on test data. It does not prove the live site; `TEST_MATRIX_STATE.md` says what ran there.
4. Tests are in `tests/greenjobs_redesign/platform`, `journeys` or `security`, and `deliverables/greenjobs_redesign_2026-09-22/src/js`.
   Code is in `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src`; `js/` and `templates/` are in the redesign `src`.
5. `tests/greenjobs_matrix/test_case_state.py` fails if a file, line number or test title named here no longer exists. It cannot
   tell whether the line still shows the right function.

## Sources

"O" plus a number is a row of `USER_IMPACT_DIFF_2026-11-21.md`: the old site as fetched on 21 Nov 2026.
"M" is `B9_parity_measurement_2026-12-07.md`. "Own design" or "own rule" means neither source has it.

Welcome to the Jungle pages, read on 28 Dec 2026:

| Code | Page | What it says |
|---|---|---|
| W1 | https://help.welcometothejungle.com/en/how-to-optimize-your-job-search-by-activating-alerts | "After adding your criteria in the search bar, click the yellow "Create an alert" button." Alerts can be stopped from the account or the mail. How often they are sent: not stated |
| W2 | https://help.welcometothejungle.com/en/how-to-effectively-track-your-applications-on-welcome-to-the-jungle | "a personal Kanban-style board that centralizes all your application data", with four statuses |
| W3 | https://help.welcometothejungle.com/en/understanding-your-candidate-space-%EF%B8%8F | "your profile and information are invisible by default"; a CV fills the profile; saved jobs. Deleting the account: not mentioned |
| W4 | https://help.welcometothejungle.com/en/how-to-create-job-post-in-welcome-ats | "5 clear steps"; AI draft; preview; "you can edit a published job post at any time."; up to 5 screening criteria. Copying a job: not mentioned |
| W5 | https://help.welcometothejungle.com/en/know-the-different-roles-to-assign-to-members-on-the-platform- | Separate roles for administrators, recruiters and contributors |
| W6 | https://help.welcometothejungle.com/en/how-to-organize-and-process-your-applications-efficiently-in-the-ats | Stages up to Rejected or Hired, comments, "Customizable email templates.", bulk actions |

These pages carry no date. `https://go.welcometothejungle.com/candidate-migration-live`, read the same day, says candidates are moving to a
new platform ("Your saved jobs won't carry over to the new platform."), so W1 to W3 may describe the older one.

**Indeed: unknown.** Both help pages tried on 28 Dec answered 403, as did its job pages on 7 Dec. Nothing here states what Indeed does.
The pages were `https://support.indeed.com/hc/en-us/articles/14087165677837-My-Jobs-Saving-a-Job` and
`https://www.indeed.com/career-advice/finding-a-job/guide-using-indeed.com-job-search`.

## Candidate

### Finding a job

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C1 | Search by keyword | O J2; WTTJ: M | BUILT | `routes/board.js:125`, `js/lib.js:229` | `e2e_board.test.mjs` "board list: pagination at 25 rows, ?page bounds, filters by"; `lib.test.js` "F24: the client search is never narrower than the Worker"; `journey_01_uk_search_filter_open.test.mjs` "journey 01: UK candidate searches, filters and opens a job" |  |
| C2 | Filter by sector, place, type, pay, workplace, level, contract, employer, closing soon | O J3; WTTJ filters: M | BUILT | `js/lib.js:147`, `routes/board.js:125` | `lib.test.js` "filterJobs honours every state key and sorts"; `lib.test.js` "filterJobs: workplace, level, contract, salary range," |  |
| C3 | A search can be shared or reopened by its address; Clear resets it | O J14 | BUILT | `js/lib.js:166`, `js/jobs.js:168` | `lib.test.js` "URL state round-trips and drops defaults"; `lib.test.js` "URL state carries every facet and Clear resets it" |  |
| C4 | Sort the list | unknown (Indeed) | PARTLY | `templates/jobs.html:23` | `lib.test.js` "filterJobs honours every state key and sorts" | Newest, highest salary and A to Z. No sort by relevance: S |
| C5 | Filter by date posted | M delta 5 | GAP | none | none | S |
| C6 | Search within a distance | M delta 6 | GAP | none | none | M |
| C7 | Suggestions when a search finds nothing | M delta 6 | GAP | none | none | S |
| C8 | Best matches first, from the profile | WTTJ: M | PARTLY | `js/fit.js:1` | `lib.test.js` "fitMatch ranks title + place matches first and reports terms" | A quick match on typed words, on the device. Nothing uses the profile: L |
| C9 | Browse by employer, A to Z | O A9 | BUILT | `routes/board.js:302` | `live_employers_index.test.mjs` "F25 A/E/F: a staff-created company with 0 jobs gets a noindex" |  |
| C10 | RSS feed for readers and other sites | O J16 | BUILT | `routes/board.js:378` | `legacy_feed.test.mjs` "legacy RSS feed: both boards, bare + www, any ?type=, only" | The old embeddable widgets are not rebuilt |

### Job page

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C11 | Title, employer, place, description, closing date | O J4 | BUILT | `render/pages.js:163` | `parity.test.mjs` "parity ${site}: job pages rendered by the Worker match"; `e2e_board.test.mjs` "board: expired, draft, unknown and cross-site jobs; link" |  |
| C12 | Pay on the page, as advertised | O J4 | BUILT | `render/lib.js:100` | `parity.test.mjs` "parity: salary_label, level_of and is_agency match"; `lib.test.js` "salaryLabel never converts the advertised currency; it adds" |  |
| C13 | Similar jobs | own design | BUILT | `render/lib.js:319` | `parity.test.mjs` "parity ${site}: job pages rendered by the Worker match" |  |
| C14 | Several regions on one job | client request G17 | PARTLY | `render/lib.js:478` | `multi_region_h21.test.mjs` "validatePicks: list rules (1..10, distinct, known names);"; `multi_region_h21.test.mjs` "alerts: a subscriber to the second region is matched; a" | UK-wide and Remote are one option: S (H21) |
| C15 | Job data that Google can read | O J15 (old site had none) | BUILT | `render/lib.js:496` | `routes.test.mjs` "GAP 1: staging board host (via the Pages binding) is" |  |
| C16 | A closed job says so and leaves the list | O J13 | BUILT | `render/pages.js:318` | `journey_12_closed_expired_not_active.test.mjs` "journey 12: closed and expired vacancies are absent from"; `job_lifecycle.test.mjs` "lifecycle: manually closed (status closed, closing still in" | Search can show it for up to 5 minutes (B12) |
| C17 | Old job addresses still work | O J13 | BUILT | `index.js:441` | `routes.test.mjs` "GAP 1 finding: old /jobs/<n>/<title>.asp URLs (routed to the" |  |

### Applying

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C18 | Apply on the site with a CV, no account needed | O J6 | BUILT | `routes/apply.js:110` | `journey_06_candidate_direct_apply.test.mjs` "journey 06: candidate submits a direct application; row and"; `cv_storage_r2.test.mjs` "CV required (operator 4 Dec): no CV chosen -> 400 cv_required" |  |
| C19 | Apply on the employer's own site | O J5 | BUILT | `routes/apply.js:78` | `journey_07_external_apply_link.test.mjs` "journey 07: external apply link is shown with safe attributes"; `apply_mode.test.mjs` "apply: link-mode job is refused 409 even fully live; nothing" |  |
| C20 | Applying twice sends one application | own design | BUILT | `routes/apply.js:35` | `journey_06_candidate_direct_apply.test.mjs` "journey 06: candidate submits a direct application; row and" |  |
| C21 | Apply with the CV stored in the account | O J7 | PARTLY | `accounts/routes.js:661` | `accounts.test.mjs` "one-click apply with the stored CV: attached, routed," | Works from saved jobs. The form on the job page does not offer it and stores a signed-in apply as a guest: M (G76) |
| C22 | See my applications | WTTJ W2 | BUILT | `routes/applications.js:256` | `employer_applications.test.mjs` "candidate: own application history (imported by email link or" | Shows only applications linked to the account, see G76 |
| C23 | See where each application stands | WTTJ W2 | GAP | none | none | L |

### Account

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C24 | Register, then confirm by mail | O J11 | BUILT | `accounts/register.js:218` | `self_registration_b5.test.mjs` "candidate: create page, verify link (GET never spends it),"; `journey_03_candidate_register_signin.test.mjs` "journey 03: candidate registers, signs in by magic link, link" |  |
| C25 | Sign in by a one-time link, or with the old password | O J11 | BUILT | `accounts/routes.js:191`, `accounts/routes.js:257` | `accounts.test.mjs` "sign-in link flow: mail, button page, session; token"; `legacy_auth_mail.test.mjs` "legacy sign-in: the old password works; first success" |  |
| C26 | Sign in with Google or LinkedIn | WTTJ: M | GAP | none | none | M |
| C27 | A welcome mail after registering | tracker B8 | GAP | none | none | S |
| C28 | Edit the profile | O J11; WTTJ W3 | BUILT | `accounts/routes.js:468` | `parity_gaps.test.mjs` "profile: every export field of the holder is on /ie/account/"; `parity_b9.test.mjs` "B9 candidate profile: over-long and hostile values are" | No experience, skills or education sections |
| C29 | Fill the profile from a CV | WTTJ W3 | GAP | none | none | L |
| C30 | Upload, replace, download and delete a CV | O J7; WTTJ W3 | BUILT | `accounts/routes.js:567`, `accounts/routes.js:622`, `accounts/routes.js:649` | `accounts.test.mjs` "CV: upload, replace (versioned, previous kept), keep 2,"; `journey_04_candidate_cv_upload.test.mjs` "journey 04: candidate uploads a CV; row, R2 object and" |  |
| C31 | Choose whether employers can find my CV | WTTJ W3: hidden by default | BUILT | `accounts/entitlements.js:187` | `parity_gaps.test.mjs` "CV visibility rule: listed only when not anonymous and not" |  |
| C32 | Save jobs, on every device | O J10; WTTJ W3 | BUILT | `accounts/routes.js:505` | `accounts.test.mjs` "saved jobs: save, list, remove; an unknown job is refused"; `journey_05_candidate_save_remove_job.test.mjs` "journey 05: candidate saves a job from the board and removes"; `main.test.js` "B5.1: a job unsaved on device B is NOT resurrected by device" |  |
| C33 | Delete the account | WTTJ: unknown | BUILT | `accounts/routes.js:718` | `accounts.test.mjs` "delete my account: data gone, tombstone kept, session ended," |  |
| C34 | Old members find their account | O J12 | BUILT | `accounts/admin.js:81` | `accounts.test.mjs` "staff recovery: re-attach a no-email account to a verified"; `member_ux.test.mjs` "imported member with a CV at the old vendor:" |  |

### Job alerts and newsletter

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C35 | Get matching jobs by mail, after confirming | O J8, J9 | BUILT | `listmail/alerts.js:237`, `listmail/alerts.js:460` | `listmail.test.mjs` "alerts: double opt-in: pending until the signed link is"; `listmail.test.mjs` "digest (weekly rows, created before the daily default):"; `journey_08_candidate_alert.test.mjs` "journey 08: candidate creates, confirms and unsubscribes from" | Never yet seen in a real inbox (B7) |
| C36 | Create an alert from a search | O J8; WTTJ W1 | GAP | none | none | M. Alerts start only on the home page |
| C37 | Change what an alert searches for | O J8 | PARTLY | `accounts/routes.js:556` | `accounts.test.mjs` "alerts: consented imports stay active; an unconsented one" | Daily or weekly can be changed; the search words cannot: M |
| C38 | Stop an alert from the mail or the account | WTTJ W1 | BUILT | `listmail/alerts.js:298` | `listmail.test.mjs` "unsubscribe: RFC 8058 one-click POST is immediate and"; `accounts.test.mjs` "alerts: consented imports stay active; an unconsented one" |  |
| C39 | Newsletter sign-up | own design | BUILT | `listmail/newsletter.js:37` | `listmail.test.mjs` "newsletter: double opt-in with its own consent; compose," |  |

### Help

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| C40 | Contact the board or report a concern | O J17 | PARTLY | `templates/contact.html:3` | none | Page is live; no test follows it. Old addresses checked by hand on 28 Dec |

## Employer

### Account

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| E1 | Register a company, wait for approval | O A1 | BUILT | `accounts/register.js:236` | `self_registration_b5.test.mjs` "company: register (both boards) -> pending, audit-logged,"; `self_registration_b5.test.mjs` "staff: Pending companies list; approve (credits) -> approved"; `parity_b9.test.mjs` "B9 company registration: punctuation in the name and a"; `journey_09_employer_register_approve.test.mjs` "journey 09: employer registers, waits pending, staff approve" |  |
| E2 | A company that registers twice is noticed | tracker B13 | GAP | `accounts/register.js:617` | none | S. The check exists for staff only |
| E3 | Sign in | O A1 | BUILT | `accounts/routes.js:191` | `accounts.test.mjs` "employer users: imported mapping + email-link session reach" | Never clicked through on live by an imported employer (B3) |
| E4 | Several people of one company | WTTJ W5 | PARTLY | `accounts/admin.js:157` | `add_colleague.test.mjs` "add colleague: apply is idempotent with one audit row (no" | Staff add colleagues; employers cannot: M |
| E5 | Different rights per person | WTTJ W5 | GAP | none | none | L |
| E6 | Upload our logo | O A3 | PARTLY | `render/brand.js:46` | `employer_logo.test.mjs` "logo upload: staff PNG is stored under the fixed prefix with"; `employer_logo.test.mjs` "logo render: a new company with an uploaded logo shows the" | Staff can, employers cannot: M (F5) |
| E7 | Company page with our open jobs | O A9 | BUILT | `render/pages.js:343` | `parity.test.mjs` "parity ${site}: the job page's employer links to" |  |

### Posting

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| E8 | Post a job, publish it, change it later | O A1; WTTJ W4 | BUILT | `routes/employer.js:215` | `feed_review_employer.test.mjs` "employer: posts, lists, edits and closes only its own jobs"; `journey_11_employer_post_uses_credit.test.mjs` "journey 11: an approved employer posts a live job with one" |  |
| E9 | Save a draft | WTTJ W4 | BUILT | `routes/employer.js:215` | `job_credits.test.mjs` "regression: creating a draft consumes no job credit (the"; `journey_10_employer_draft_not_published.test.mjs` "journey 10: an approved employer saves a draft; the draft is" |  |
| E10 | Preview before publishing | WTTJ W4 | PARTLY | `accounts/job_credit.js:30` | `job_credits.test.mjs` "previewing a draft (reading it in the employer console) never" | Staff preview exists; the employer pages have none: S |
| E11 | Text editor with headings, lists and links | see B9b | BUILT | `routes/console.js:49` | `console_desc_toolbar.test.mjs` "console page: 10 native toolbar buttons, a contenteditable"; `parity.test.mjs` "parity: the sanitiser port matches sanitise_html on employer" | Compared in B9b |
| E12 | Close and reopen a job | O A1; WTTJ W4 | BUILT | `routes/employer.js:331` | `job_credits.test.mjs` "re-publishing an already published job (close, then reopen)"; `e2e_board.test.mjs` "E2E: console post -> live job page, list, sector view," |  |
| E13 | Copy an old job | WTTJ: unknown | PARTLY | `routes/console.js:201` | `console_copy_job.test.mjs` "Copy fills the job content as a NEW job: no id/version, Live," | Staff only: S |
| E14 | Draft the text with AI | WTTJ W4 | GAP | none | none | M |
| E15 | Screening questions on the application form | WTTJ W4 | GAP | none | none | M |
| E16 | Attach a file to a job | client request G15 | GAP | none | none | M |
| E17 | Our own job reference | old pages showed "Job Ref:" | PARTLY | `mail.js:155`, `routes/applications.js:172` | `application_email_ticket176.test.mjs` "T176: full application renders every field of the old email,"; `employer_applications.test.mjs` "employer: applicants per job as today (name, email, date, CV" | Shown for jobs moved from the old site; new jobs have no field for it: M |
| E18 | Post through a feed (Broadbean and others) | O A8: use unknown | PARTLY | `routes/import.js:237` | `feed_review_employer.test.mjs` "import: live write is idempotent, holds review jobs as draft," | Our own import works; no multiposter connection: L |
| E19 | Reminder before a job expires | own design | BUILT | `listmail/expiry.js:53` | `employer_0010.test.mjs` "E17: the job expiry reminder goes once per closing date, dry" | Never yet seen in a real inbox (B7) |

### Applications

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| E20 | Receive each application by mail, with the CV | O A2 | BUILT | `routes/apply.js:239` | `application_email_ticket176.test.mjs` "T176: full application renders every field of the old email,"; `cv_storage_r2.test.mjs` "r2: the CV is stored with the application AND attached to the" |  |
| E21 | See applicants and open their CVs | WTTJ W6 | BUILT | `routes/applications.js:159` | `employer_applications.test.mjs` "employer: applicants per job as today (name, email, date, CV" |  |
| E22 | Never see another company's applicants | own rule | BUILT | `routes/applications.js:48` | `employer_applications.test.mjs` "employer: another employer's applicants, files and the staff"; `cv_storage_r2.test.mjs` "r2: the owning employer sees and downloads the CV; another" | Not proven on live for both boards (B6) |
| E23 | Move applicants through stages, reject, hire | WTTJ W6 | GAP | none | none | L |
| E24 | Write to applicants, from templates or in bulk | WTTJ W6 | GAP | none | none | L |
| E25 | Comments on applicants | WTTJ W6 | GAP | none | none | M |
| E26 | Search the CV database | O A7; WTTJ W3 | BUILT | `accounts/entitlements.js:234` | `parity_gaps.test.mjs` "CV search: CV access on and not expired; anonymous / inactive"; `folder_cv_gate.test.mjs` "G1 IE: visible candidate + entitled org can search, view the" |  |
| E27 | Folders | imported data | BUILT | `routes/employer.js:491` | `employer_0010.test.mjs` "E21: Manage Folders: imported folders listed; create, rename," |  |

### Paying and results

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| E28 | Credits and package | O A7 | BUILT | `accounts/entitlements.js:51`, `accounts/job_credit.js:14` | `job_credits.test.mjs` "publishing a draft consumes exactly one credit, in the"; `job_credits.test.mjs` "publishing a draft with no credits left is refused (409) with"; `employer_0010.test.mjs` "E19: credit usage history = imported months + usage since the"; `b51_employer_states.test.mjs` "console.js embeds saveErrorText, parses, and uses it for" |  |
| E29 | Featured and premium jobs | O A5 | BUILT | `accounts/entitlements.js:125` | `parity_gaps.test.mjs` "featured / premium: within allowance, once per job, no refund"; `brand_featured.test.mjs` "GAP 7: featured adverts list first with a Featured tag; the" |  |
| E30 | Views, searches and applications per job | O S2 | BUILT | `routes/employer.js:119` | `employer_0010.test.mjs` "U-S2: employers and staff see per-job views, searches and" |  |
| E31 | Banner adverts | O A4 | PARTLY | `render/brand.js:53` | `brand_featured.test.mjs` "GAP 5: every captured banner slot renders with its image," | Banners show; clicks are not counted: M |
| E32 | Invoices in the account | O A6: handled outside the site | GAP | none | none | M. The old site had none either |
| E33 | Pay by card | O A6: not on the old site | GAP | none | none | M. Waiting on the client for a provider |

## GreenJobs staff

### Jobs

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| S1 | Post to one board or both, for any employer | O S1 | BUILT | `routes/admin.js:262` | `e2e_board.test.mjs` "E2E: console post -> live job page, list, sector view,"; `feed_review_employer.test.mjs` "employer: staff see everything and post for a named employer" |  |
| S2 | Edit, close, reopen | O S1 | BUILT | `routes/admin.js:335`, `routes/admin.js:483` | `e2e_board.test.mjs` "E2E: console post -> live job page, list, sector view," |  |
| S3 | Copy a job | client request G6 | BUILT | `routes/console.js:201` | `console_copy_job.test.mjs` "Copy fills the job content as a NEW job: no id/version, Live,"; `console_copy_job.test.mjs` "Save without a closing date: validation error, nothing" |  |
| S4 | Find a job by title or employer | client request G24 | BUILT | `routes/admin.js:172` | `admin_jobs_prod_p0.test.mjs` "P0: filters still combine (status, q, employer) with the same" |  |
| S5 | Review imported jobs before they go live | own design | BUILT | `routes/review.js:63` | `feed_review_employer.test.mjs` "review: staff list the queue with suggestions and the" |  |
| S6 | Views and applications per job | O S2 | BUILT | `routes/employer.js:119` | `employer_0010.test.mjs` "U-S2: employers and staff see per-job views, searches and" |  |
| S7 | A report per client | client request G28 | GAP | none | none | M |

### Companies and people

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| S8 | Create, edit, disable and enable a company | O S1 | BUILT | `accounts/register.js:637`, `accounts/companies.js:61`, `accounts/companies.js:103` | `create_company.test.mjs` "create company: happy path (approved, credits, ledger, login,"; `companies.test.mjs` "edit company: saves, audits field names only; the create"; `companies.test.mjs` "disable closes exactly the live jobs and stops posting;" |  |
| S9 | Be told when a company exists already | own design | BUILT | `accounts/companies.js:74` | `create_company.test.mjs` "create company: duplicates create nothing and show the" |  |
| S10 | Approve or refuse a registration | own design | BUILT | `accounts/register.js:439` | `self_registration_b5.test.mjs` "staff: Pending companies list; approve (credits) -> approved" |  |
| S11 | See in the notice that a registration is a duplicate | tracker B13 | GAP | `accounts/register.js:393` | none | S |
| S12 | Set credits and package | O A7 | BUILT | `accounts/entitlements.js:313` | `parity_gaps.test.mjs` "entitlements: imported per employer from the Recruiters"; `parity_b9.test.mjs` "B9 staff credits: out of range, fractional, text and stale" |  |
| S13 | Add a colleague to a company | own design | BUILT | `accounts/admin.js:157` | `add_colleague.test.mjs` "add colleague: apply is idempotent with one audit row (no" |  |
| S14 | Upload a company logo | O A3 | BUILT | `routes/logos.js:173` | `employer_logo.test.mjs` "logo upload: staff PNG is stored under the fixed prefix with"; `employer_logo.test.mjs` "logo upload: non-staff is refused (no token 401, employer" |  |
| S15 | Help a member who lost their mail address | own design | BUILT | `accounts/admin.js:81` | `accounts.test.mjs` "staff recovery: re-attach a no-email account to a verified" |  |
| S16 | Erase a candidate on request | own design | BUILT | `accounts/erase.js:146` | `staff_erase.test.mjs` "erase: unauthenticated 401, non-staff 403, service token 403," |  |

### Reports and mail

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| S17 | Export jobs and new sign-ups | O S2 | BUILT | `routes/signups.js:155`, `routes/public.js:136` | `signups_export.test.mjs` "default range is the previous Monday..Sunday (UTC)"; `audit_fixes.test.mjs` "#22 /api/jobs and /api/export/jobs walk every live row" |  |
| S18 | Live figures of the board | O S2 | BUILT | `routes/board.js:423` | `parity.test.mjs` "parity ${site}: /api/stats equals build_site.py's figures" |  |
| S19 | Send the newsletter | own design | BUILT | `listmail/newsletter.js:234` | `listmail.test.mjs` "newsletter: dry run stays queued and sends nothing; going" |  |
| S20 | Invoices | O A6: handled outside the site | GAP | none | none | M. Same item as in the employer list |

### Safety

| # | Behaviour | Comes from | State | Our code | Test | Note or gap size |
|---|---|---|---|---|---|---|
| S21 | Only listed staff can sign in, by a code | O S1 | BUILT | `staff_idp.js:232`, `auth.js:148` | `staff_idp.test.mjs` "positive: listed address gets one code; right code ->"; `staff_idp.test.mjs` "unlisted address: the same page and status, nothing sent, the"; `auth.test.mjs` "end to end: missing header 401, valid but not on allow-list" |  |
| S22 | Signing out ends the session at once | own rule | PARTLY | `staff_idp.js:465` | none | Known fault: the old session is still accepted: S. No test holds it |
