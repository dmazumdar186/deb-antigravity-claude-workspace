# GreenJobs QA test matrix

1. Date: 2026-12-04
2. Source spec: `deliverables/greenjobs_migration_2026-11-06/qa/OPERATOR_TEST_REQUIREMENTS.md`; defects and gaps: `HANDOFF_2026-12-04_morning.md` sections 1-2.
3. Production D1 snapshot: `greenjobs` (80afd052-3b92-419e-8ad9-b5b3d8fc445b), read-only aggregate SELECTs, 2026-12-04T08:46:05Z.
4. Status values: OPEN (to run), EXPECTED-FAIL-ON-PROD (known defect, handoff 1.3/1.4), NOT-BUILT (B5.5 item or payments). All are counted.
5. Dimensions: board ie,uk; host www,apex; device laptop, phone (390px). Executions = product of the listed dimension sizes; `-` = 1.

## 1. Roles (production D1 + code)

| Role | Role description | Permission pattern | Prod count | Source query |
|---|---|---|---|---|
| R01 | Staff admin (Access One-time PIN + Worker STAFF_EMAILS); code has one staff tier, no sub-roles (auth.js authenticateStaff) | full /admin + /api/admin: jobs, companies, entitlements, accounts, review, list-measures | 5 (config) | wrangler.toml [env.production.vars] STAFF_EMAILS @67a8d435; Access policy 'GreenJobs staff' (handoff 1.4) |
| R02 | Access service token (import + smoke paths only) | /api/admin/import, smoke-link; refused elsewhere (auth.js allowService) | 0 (ACCESS_SERVICE_TOKEN_IDS empty) | wrangler.toml prod vars |
| R03 | Anonymous visitor (no session; non-staff) | public pages, search, job pages; 401/403 on /admin, /api/admin, /account, /employer | n/a (no row) | code: index.js routing, auth.js |
| R04 | Anonymous applicant (applied without an account) | apply on-site; no dashboard | 4,087 applications | SELECT COUNT(*) FROM applications WHERE no application_accounts row |
| R05 | Imported candidate, active | email-link sign-in, profile, CV, applications, saved jobs, alerts | 169,646 | accounts status=active origin=import, candidate only |
| R06 | Self-signup candidate, active | as R05, created on new site | 2 | accounts origin=signup role=candidate |
| R07 | Candidate needs_recovery (email_absent / email_invalid) | cannot sign in until staff recover (/api/admin/accounts/recover) | 176 | accounts status=needs_recovery role=candidate |
| R08 | Imported employer user, active | email-link sign-in, own jobs + applications, post/edit/close within credits | 1,602 | accounts status=active origin=import role=employer |
| R09 | Employer login linked to several companies | company switcher; sees only linked companies | 311 emails | employer_accounts active GROUP BY email_norm HAVING COUNT(*)>1 |
| R10 | Employer with job credits > 0 | posting allowed, credit decremented | 339 emails | employer_accounts ⋈ employer_entitlements job_credits>0 |
| R11 | Employer with job credits = 0 | posting refused (0 credits) | 1,366 emails | job_credits=0 |
| R12 | Employer with job credits NULL (unset) | posting rule for unset credits | 4 emails | job_credits IS NULL |
| R13 | Dual role: employer + candidate on one address | both consoles, data isolated | 73 | accounts with both kinds |
| R14 | Self-registered employer, approved | as R08 after staff approval | 2 accounts / 1 approved registration | accounts origin=signup role=employer; employer_registrations status=approved |
| R15 | Self-registered employer, rejected | no console access; login disabled | 1 registration (+1 disabled self-registration login) | employer_registrations status=rejected; employer_accounts disabled created_by=self-registration |
| R16 | Self-registered employer, pending approval | no posting until approved | 0 registrations pending; 1 entitlement pending=1 | employer_registrations status=pending; employer_entitlements pending=1 |
| R17 | Employer needs_recovery | cannot sign in until staff recover | 22 | accounts status=needs_recovery role=employer |
| R18 | Disabled employer login | sign-in refused | 4 | employer_accounts status=disabled |
| R19 | Company with no login | staff must create login (add-colleague / create company) | 26 companies | employers with no employer_accounts row |
| R20 | Employer with advert access (ad_access=1) | banner adverts | 30 | employer_entitlements ad_access=1 |
| R21 | Employer with CV-search access (cv_access=1) | CV database / folders | 0 | employer_entitlements cv_access=1 |
| R22 | Job-alert subscriber (active 62 / pending 55 / unsubscribed 2) | receive alerts; confirm; unsubscribe | 119 | alert_subscriptions GROUP BY status |
| R23 | Newsletter subscriber (active 6 / pending 7 / unsubscribed 2) | receive newsletter; unsubscribe | 15 | newsletter_subscribers GROUP BY status |
| R24 | Candidate with uploaded CV on account | replace / delete CV, attach on apply | 3 current (+1 deleted) | account_cvs GROUP BY status |
| R25 | Deleted account | no sign-in, data removed | 0 | accounts status=deleted |

Unmatched prod roles (in D1 or code, covered by no case): 0.

Notes: 171,523 accounts = 169,824 candidate + 1,626 employer + 73 dual (all statuses). Staff rows are not in D1 (Access + Worker config). Production STAFF_EMAILS at 67a8d435 matches the Access policy; this branch's wrangler.toml lists rashieda@greenjobs.ie (not a mailbox), guarded by J1-SIGNIN-013.

## 2. Cases

| ID | Journey | Spec | Use case | Pos/Neg | Role/user | Types | Dimensions applied | Executions | Method | Evidence to store | P0 | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| J1-SIGNIN-001 | J1 | 1.1 | Staff sign-in accounts@gaiatalent.com: request code at /admin, code arrives in the real inbox, session opens on /admin | pos | R01 accounts@gaiatalent.com | functional,security,smoke | ie,uk | 2 | real-inbox | inbox message id + received time; /admin page text; HTTP 200 | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-002 | J1 | 1.1 | Staff sign-in debanjan@prodcraft.fyi: request code at /admin, code arrives in the real inbox, session opens on /admin | pos | R01 debanjan@prodcraft.fyi | functional,security,smoke | ie,uk | 2 | real-inbox | inbox message id + received time; /admin page text; HTTP 200 | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-003 | J1 | 1.1 | Staff sign-in diana@greenjobs.ie: request code at /admin, code arrives in the real inbox, session opens on /admin | pos | R01 diana@greenjobs.ie | functional,security,smoke | ie,uk | 2 | real-inbox | inbox message id + received time; /admin page text; HTTP 200 | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-004 | J1 | 1.1 | Staff sign-in keith@gaiatalent.com: request code at /admin, code arrives in the real inbox, session opens on /admin | pos | R01 keith@gaiatalent.com | functional,security,smoke | ie,uk | 2 | real-inbox | inbox message id + received time; /admin page text; HTTP 200 | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-005 | J1 | 1.1 | Staff sign-in rashieda.ely@greenjobs.ie: request code at /admin, code arrives in the real inbox, session opens on /admin | pos | R01 rashieda.ely@greenjobs.ie | functional,security,smoke | ie,uk | 2 | real-inbox | inbox message id + received time; /admin page text; HTTP 200 | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-006 | J1 | 1.1 | Staff sign-in on apex host (greenjobs.ie, greenjobs.co.uk) reaches the same console | pos | R01 debanjan@prodcraft.fyi | functional,smoke | ie,uk | 2 | real-inbox | inbox message id; /admin page text | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-007 | J1 | 1.1 | Staff sign-out ends the session; /admin asks for sign-in again | pos | R01 | functional,security | ie,uk | 2 | Playwright | page text after sign-out; HTTP 302/401 | P0 | OPEN |
| J1-SIGNIN-008 | J1 | 1.1 | Unlisted email refused (no code sent, or code issued but /admin 403) | neg | R03 | security,functional | ie,uk | 2 | real-inbox | Access page text; no inbox message; HTTP 403 | P0 | OPEN |
| J1-SIGNIN-009 | J1 | 1.1 | Expired one-time code refused | neg | R01 | security | ie,uk | 2 | real-inbox | Access error text; code age | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-010 | J1 | 1.1 | Reused one-time code refused | neg | R01 | security | ie,uk | 2 | real-inbox | Access error text | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.4 (Access OTP mail intermittent)) |
| J1-SIGNIN-011 | J1 | 1.1 | Session expiry: expired Access session redirected to sign-in on /admin and 401 on /api/admin | neg | R01 | security | ie,uk | 2 | Playwright | HTTP 302/401 after session TTL | P0 | OPEN |
| J1-SIGNIN-012 | J1 | 1.1 | Valid Access JWT for an address not on STAFF_EMAILS gets 403 forbidden from the Worker | neg | R03 | security | ie,uk | 2 | API | HTTP 403 body code=forbidden | P0 | OPEN |
| J1-SIGNIN-013 | J1 | 1.1 | STAFF_EMAILS equals the Access policy list on every deploy (branch claude/wonderful-dirac-f887yk carries rashieda@ instead of rashieda.ely@: drift guard) | neg | R01 | regression,security | - | 1 | API | release check-config output; diff of the two lists | P0 | OPEN |
| J1-POST-001 | J1 | 1.2 | Post a job with all fields and formatting (bold, italic, lists, links) to both boards at once | pos | R01 | functional,usability | ie,uk × laptop,phone | 4 | Playwright | job id per board; rendered HTML on public page | P0 | OPEN |
| J1-POST-002 | J1 | 1.2 | Post a job to one board only; it does not appear on the other | pos | R01 | functional | ie,uk × laptop,phone | 4 | Playwright | job id; other board search returns 0 | P0 | OPEN |
| J1-POST-003 | J1 | 1.2 | Preview, edit, copy a job | pos | R01 | functional | ie,uk × laptop,phone | 4 | Playwright | preview text; edited field on public page; copy id |  | OPEN |
| J1-POST-004 | J1 | 1.2 | Close, reopen, delete (if offered) a job; closed job not shown publicly | pos | R01 | functional,regression | ie,uk × laptop,phone | 4 | Playwright | public page HTTP 404/410 when closed, 200 when reopened |  | OPEN |
| J1-POST-005 | J1 | 1.2 | Job post refused on missing required fields, hostile HTML/script stripped, over-long input | neg | R01 | functional,security | ie,uk | 2 | API | HTTP 400 field errors; sanitised HTML |  | OPEN |
| J1-LIST-001 | J1 | 1.3 | Jobs list: title search, status filter All/Live/Draft/Closed, paging, Close selected | pos | R01 | functional,usability | ie,uk × laptop,phone | 4 | Playwright | row counts per filter vs D1 count |  | OPEN |
| J1-LIST-002 | J1 | 1.3 | Jobs list Company filter (e.g. Gaia Talent's Jobs list) | pos | R01 accounts@gaiatalent.com | functional | ie,uk × laptop,phone | 4 | Playwright | filtered rows = D1 count for company |  | EXPECTED-FAIL-ON-PROD (known defect handoff 1.3 (no company filter; fixed in B5.4.1)) |
| J1-LIST-003 | J1 | 1.3 | No rate_limited under normal use (open list, page through all jobs) | neg | R01 | performance,non-functional | ie,uk | 2 | Playwright | no HTTP 429 in HAR; request count | P0 | EXPECTED-FAIL-ON-PROD (known defect handoff 1.3 (list loads up to 50×200; RATE_ADMIN_PER_MIN=60)) |
| J1-LIST-004 | J1 | 1.3 | Search with no match / hostile query returns empty list, no error | neg | R01 | functional,security | ie,uk | 2 | API | HTTP 200, 0 rows |  | OPEN |
| J1-COMPANY-001 | J1 | 1.4 | Approve and reject pending companies; approval email arrives | pos | R01; R16; R15 | functional,smoke | ie,uk | 2 | real-inbox | registration status in D1; inbox message id | P0 | OPEN |
| J1-COMPANY-002 | J1 | 1.4 | Set credits for a company; employer sees new balance | pos | R01; R10; R11; R12 | functional | ie,uk | 2 | API | entitlements version + value; employer console text |  | OPEN |
| J1-COMPANY-003 | J1 | 1.4 | Set credits refused out of range (<0, >100000, non-integer); stale version refused | neg | R01 | functional,security | ie,uk | 2 | API | HTTP 400/409 |  | OPEN |
| J1-COMPANY-004 | J1 | 1.4 | Staff create a company and its login; pick an existing company, near-match warning, no duplicate | pos | R01; R19 | functional | ie,uk | 2 | Playwright | employer id; employer_accounts row; no duplicate name_norm |  | NOT-BUILT (B5.5 staff create company + picker not built) |
| J1-COMPANY-005 | J1 | 1.4 | Duplicate company refused at staff create | neg | R01 | functional | ie,uk | 2 | API | HTTP 409 |  | NOT-BUILT (B5.5 not built) |
| J1-COMPANY-006 | J1 | 1.4 | Upload a company logo; shows on job and company pages | pos | R01 | functional | ie,uk | 2 | Playwright | R2 key; img HTTP 200 |  | NOT-BUILT (B5.5 logo upload not built) |
| J1-COMPANY-007 | J1 | 1.4 | Logo upload refused: wrong type, oversize | neg | R01 | security | ie,uk | 2 | API | HTTP 400/413 |  | NOT-BUILT (B5.5 logo upload not built) |
| J1-ACCOUNTS-001 | J1 | 1.5 | Accounts and members: find account, add colleague, recover needs_recovery account, sign-in link | pos | R01; R07; R09; R17; R18 | functional | ie,uk | 2 | Playwright | D1 row changes; audit_log row |  | OPEN |
| J1-ACCOUNTS-002 | J1 | 1.5 | Recover refused for invalid email / already active; add-colleague refused for disabled company | neg | R01 | functional,security | ie,uk | 2 | API | HTTP 400/409 |  | OPEN |
| J1-ACCOUNTS-003 | J1 | 1.5 | Reports: views, clicks, applications per client, CSV download | pos | R01 | functional | ie,uk | 2 | API | CSV row counts vs D1 |  | NOT-BUILT (B5.5 admin report + click tracking not built) |
| J1-ACCOUNTS-004 | J1 | 1.5 | Report for unknown client or empty range returns empty, not error | neg | R01 | functional | ie,uk | 2 | API | HTTP 200 empty CSV |  | NOT-BUILT (B5.5 not built) |
| J1-ACCOUNTS-005 | J1 | 1.5 | Advert/banner management for ad_access employers | pos | R01; R20 | functional | ie,uk | 2 | Playwright | banner served on board |  | NOT-BUILT (B5.5 banners not built) |
| J1-ACCOUNTS-006 | J1 | 1.5 | Banner refused for employer without ad_access | neg | R01; R11 | functional | ie,uk | 2 | API | HTTP 403 |  | NOT-BUILT (B5.5 banners not built) |
| J1-ACCOUNTS-007 | J1 | 1.5 | Other admin tabs: review queue, list measures, import (service token) | pos | R01; R02 | functional,smoke | ie,uk | 2 | API | HTTP 200 bodies |  | OPEN |
| J1-ACCOUNTS-008 | J1 | 1.5 | Import refused when FEED_IMPORT_ENABLED=0 / batch closes > 50% | neg | R02 | functional,security | - | 1 | API | HTTP 403/409 |  | OPEN |
| J1-PERM-001 | J1 | 1.6 | Each staff role sees all admin tabs and nothing outside staff scope | pos | R01 | security,sanity | ie,uk | 2 | Playwright | tab list page text |  | OPEN |
| J1-PERM-002 | J1 | 1.6 | Non-staff refused on /admin (anonymous, candidate session, employer session) | neg | R03; R05; R08 | security,smoke | ie,uk × www,apex | 4 | API | HTTP 302/401/403 | P0 | OPEN |
| J1-PERM-003 | J1 | 1.6 | Non-staff refused on /api/admin/* (every route: jobs, accounts, entitlements, review, import, list-measures) | neg | R03; R05; R08; R02 | security | ie,uk × www,apex | 4 | API | HTTP 401/403 per route | P0 | OPEN |
| J1-PERM-004 | J1 | 1.6 | Service token refused on staff-only routes | neg | R02 | security | ie,uk | 2 | API | HTTP 403 |  | OPEN |
| J2-SIGNIN-001 | J2 | 2.1 | Existing employer recruit@aether-uk.com: 'Email me a sign-in link', link arrives in real inbox, opens session (first sign-in after migration) | pos | R08 recruit@aether-uk.com | functional,smoke | ie,uk × www,apex × laptop,phone | 8 | real-inbox | inbox message id; console page text | P0 | OPEN |
| J2-SIGNIN-002 | J2 | 2.1 | One existing employer per old-site pattern sign-in: single company, multi-company, credits>0, credits 0, credits null, dual role | pos | R09; R10; R11; R12; R13 | functional | ie,uk | 2 | real-inbox | message id per pattern; console text | P0 | OPEN |
| J2-SIGNIN-003 | J2 | 2.1 | Sign out ends employer session | pos | R08 | functional,security | ie,uk | 2 | Playwright | page text; cookie cleared |  | OPEN |
| J2-SIGNIN-004 | J2 | 2.1 | Sign-in refused: unknown email (no enumeration), expired or reused link, disabled login, needs_recovery, rejected registration | neg | R03; R15; R17; R18 | security | ie,uk | 2 | API | identical response text; HTTP 400/410 | P0 | OPEN |
| J2-APPS-001 | J2 | 2.2 | See own jobs, views and applications; open each application and CV; reply to candidate | pos | R08 recruit@aether-uk.com | functional | ie,uk × www,apex × laptop,phone | 8 | Playwright | application count vs D1; CV HTTP 200 |  | OPEN |
| J2-APPS-002 | J2 | 2.2 | Application with no CV shows 'no CV' not a broken link; missing application id 404 | neg | R08 | functional | ie,uk | 2 | API | HTTP 404; page text |  | OPEN |
| J2-JOBS-001 | J2 | 2.3 | Post, edit, close, reopen a job; credit used; logo shows | pos | R10 | functional,regression | ie,uk × laptop,phone | 4 | Playwright | credit before/after; job page 200 |  | OPEN |
| J2-JOBS-002 | J2 | 2.3 | Post refused at 0 credits (and NULL credits per rule) | neg | R11; R12 | functional,security | ie,uk | 2 | API | HTTP 402/403 body | P0 | OPEN |
| J2-JOBS-003 | J2 | 2.3 | Employer console usable at 390px (no horizontal overflow) | pos | R08 | usability | ie,uk × phone | 2 | Playwright | scrollWidth ≤ 390 |  | EXPECTED-FAIL-ON-PROD (known defect handoff 1.3 (console overflows at 390px; fixed in B5.4.1)) |
| J2-JOBS-004 | J2 | 2.3 | Add documents / reference field to a job | pos | R08 | functional | ie,uk | 2 | Playwright | field on job page |  | NOT-BUILT (B5.5 documents + reference field not built) |
| J2-JOBS-005 | J2 | 2.3 | Post to multiple regions | pos | R08 | functional | ie,uk | 2 | Playwright | job on each region |  | NOT-BUILT (B5.5 multi-region not built) |
| J2-JOBS-006 | J2 | 2.3 | Buy credits by card | pos | R11 | functional | ie,uk | 2 | manual | payment receipt; credit ledger row |  | NOT-BUILT (payments not built (awaits Gaia provider)) |
| J2-ISOLATION-001 | J2 | 2.4 | Own company switcher shows only linked companies | pos | R09 | security | ie,uk | 2 | Playwright | company list vs employer_accounts |  | OPEN |
| J2-ISOLATION-002 | J2 | 2.4 | Cannot see or change another employer's jobs or applications (IDOR on job, application, CV ids) | neg | R08; R09 | security | ie,uk × www,apex | 4 | API | HTTP 403/404 per id | P0 | OPEN |
| J3-PROFILE-001 | J3 | 3.1 | Imported candidate signs in via emailed link (real inbox); profile shows migrated data | pos | R05; R13 | functional,smoke | ie,uk × www,apex × laptop,phone | 8 | real-inbox | message id; profile text vs D1 | P0 | OPEN |
| J3-PROFILE-002 | J3 | 3.1 | Edit profile, upload and replace CV, delete account | pos | R05; R24; R25 | functional | ie,uk × laptop,phone | 4 | Playwright | account_cvs version; accounts status=deleted |  | OPEN |
| J3-PROFILE-003 | J3 | 3.1 | Sign-in refused for needs_recovery / deleted account; expired link refused | neg | R07; R25 | security | ie,uk | 2 | API | HTTP 400/410; page text |  | OPEN |
| J3-PROFILE-004 | J3 | 3.1 | Profile edit rejects over-long and hostile input | neg | R05 | security,functional | ie,uk | 2 | API | HTTP 400; stored value unchanged |  | OPEN |
| J3-SEARCH-001 | J3 | 3.2 | Search and filter jobs: keyword, sector, region, salary; open a job | pos | R03; R05 | functional,performance | ie,uk × www,apex × laptop,phone | 8 | Playwright | result count vs /api/stats; page timings | P0 | OPEN |
| J3-SEARCH-002 | J3 | 3.2 | Apply on-site with CV and without CV; apply via external link; see own applications | pos | R05; R04 | functional,smoke | ie,uk × www,apex × laptop,phone | 8 | Playwright | application id; external URL HTTP 200 | P0 | OPEN |
| J3-SEARCH-003 | J3 | 3.2 | Search with no results / injection string; apply to closed job refused | neg | R03; R05 | functional,security | ie,uk | 2 | API | HTTP 200 empty; HTTP 410 |  | OPEN |
| J3-SEARCH-004 | J3 | 3.2 | Home figures and sector cards update live from /api/stats | pos | R03 | functional,regression | ie,uk × www,apex | 4 | Playwright | home figure = /api/stats |  | EXPECTED-FAIL-ON-PROD (known defect handoff 1.3 (live.js never fetches /api/stats)) |
| J3-ALERTS-001 | J3 | 3.3 | Save a job; create alert; receive alert in real inbox; unsubscribe | pos | R05; R22; R23 | functional | ie,uk | 2 | real-inbox | alert message id; status=unsubscribed | P0 | OPEN |
| J3-ALERTS-002 | J3 | 3.3 | Employer receives the application email with the CV attached | pos | R08; R05 | functional,smoke | ie,uk | 2 | real-inbox | message id; attachment name and size | P0 | OPEN |
| J3-ALERTS-003 | J3 | 3.3 | Unsubscribe link reused / tampered refused; pending alert not mailed; no alert after unsubscribe | neg | R22; R23 | security,functional | ie,uk | 2 | API | HTTP 400; no list_mail_ledger row |  | OPEN |
| J4-ONBOARD-001 | J4 | 4.1 | Register company, pending state shown, staff approve, approval email arrives, first sign-in | pos | R16; R14; R01 | functional,smoke | ie,uk × www,apex × laptop,phone | 8 | real-inbox | registration status; approval message id | P0 | OPEN |
| J4-ONBOARD-002 | J4 | 4.1 | Receive credits from staff, post first job, job goes live and is searchable | pos | R14; R10 | functional,smoke | ie,uk × laptop,phone | 4 | Playwright | job id; search hit | P0 | OPEN |
| J4-ONBOARD-003 | J4 | 4.1 | Buy credits by card | pos | R14 | functional | ie,uk | 2 | manual | payment receipt |  | NOT-BUILT (payments not built) |
| J4-ONBOARD-004 | J4 | 4.1 | Pending employer: sign-in shows pending state only, no console posting; approval email not sent before approval; expired sign-in link refused | neg | R16; R15 | security,functional | ie,uk | 2 | API | page text; no mail_events row; HTTP 410 | P0 | OPEN |
| J4-NEG-001 | J4 | 4.2 | Valid edge input accepted: company name with punctuation, plus-address email, near-match name of a different company | pos | R16 | functional | ie,uk | 2 | API | HTTP 200; registration row |  | OPEN |
| J4-NEG-002 | J4 | 4.2 | Duplicate company registration refused or flagged | neg | R16 | functional | ie,uk | 2 | API | HTTP 409 / near-match flag |  | OPEN |
| J4-NEG-003 | J4 | 4.2 | Bad input refused (email, phone, website, length) | neg | R03 | functional,security | ie,uk | 2 | API | HTTP 400 field errors |  | OPEN |
| J4-NEG-004 | J4 | 4.2 | Posting before approval or without credits refused | neg | R16; R15; R11 | security,functional | ie,uk | 2 | API | HTTP 403/402 | P0 | OPEN |
| J5-REGISTER-001 | J5 | 5.1 | Register, sign-in link arrives in real inbox, create profile | pos | R06 | functional,smoke | ie,uk × www,apex × laptop,phone | 8 | real-inbox | message id; profile text | P0 | OPEN |
| J5-REGISTER-002 | J5 | 5.1 | Upload CV in each allowed type (pdf, doc, docx) at size limit; apply; receive alerts | pos | R06; R24; R22 | functional | ie,uk × laptop,phone | 4 | Playwright | account_cvs row; application id; alert message id |  | OPEN |
| J5-REGISTER-003 | J5 | 5.1 | Confirmation link expired or reused refused; register with an address that already has an account sends a sign-in link instead (no enumeration) | neg | R06; R05 | security,functional | ie,uk | 2 | real-inbox | identical page text; inbox message id | P0 | OPEN |
| J5-NEG-001 | J5 | 5.2 | Valid edge input accepted: plus-address email, CV exactly at 5 MB, apply once succeeds | pos | R06 | functional | ie,uk | 2 | API | HTTP 200; one application row |  | OPEN |
| J5-NEG-002 | J5 | 5.2 | Bad email refused at register | neg | R03 | functional | ie,uk | 2 | API | HTTP 400 |  | OPEN |
| J5-NEG-003 | J5 | 5.2 | Oversized (> MAX_CV_BYTES 5 MB) or wrong file type refused | neg | R06 | security,functional | ie,uk | 2 | API | HTTP 413/415 |  | OPEN |
| J5-NEG-004 | J5 | 5.2 | Double apply to the same job refused or deduplicated | neg | R06; R04 | functional | ie,uk | 2 | API | one application row |  | OPEN |
| J5-NEG-005 | J5 | 5.2 | Hostile input (script, SQL, header injection) in every form field neutralised | neg | R03; R06 | security | ie,uk | 2 | API | stored value escaped; no execution |  | OPEN |
| J5-NEG-006 | J5 | 5.2 | Apply rate limit (RATE_APPLY_PER_10MIN=5) returns 429 past the limit | neg | R04 | security,performance | - | 1 | API | HTTP 429 |  | OPEN |
| J6-EMAIL-001 | J6 | 6.email | Every outbound email type delivered (staff code, sign-in link, approval, application+CV, alert, confirm, unsubscribe confirm, ops alert) with Resend id and real-inbox receipt | pos | R01; R05; R06; R08; R14; R22 | functional,smoke | ie,uk | 2 | real-inbox | Resend message id + inbox message id per type | P0 | OPEN |
| J6-EMAIL-002 | J6 | 6.email | Bounced / suppressed address not re-sent; daily cap enforced; no duplicate send on retry cron | neg | R22; R23 | functional,non-functional | - | 1 | API | mail_events row; no second send |  | OPEN |
| J6-PERF-001 | J6 | 6.perf | Page and API timings under load (home, search, job, apply, admin list) within budget | pos | R03; R01 | performance,non-functional | ie,uk × laptop,phone | 4 | API | p95 per endpoint | P0 | OPEN |
| J6-PERF-002 | J6 | 6.perf | Load beyond limits degrades with 429, not 5xx | neg | R03 | performance | ie,uk | 2 | API | HTTP 429 count; 0 5xx |  | OPEN |
| J6-SEC-001 | J6 | 6.sec | Security headers, HTTPS only, HSTS, CSP on every host | pos | R03 | security | ie,uk × www,apex | 4 | API | response headers | P0 | OPEN |
| J6-SEC-002 | J6 | 6.sec | Plain HTTP refused/redirected; CV storage not publicly readable; no secrets in code or logs (scan) | neg | R03 | security | ie,uk × www,apex | 4 | API | HTTP 301; R2 HTTP 403; scan report | P0 | OPEN |
| J6-UX-001 | J6 | 6.usab | Labels exactly as told to clients ('Email me a sign-in link', 'Send login code'); phone layout on every page | pos | R03; R05; R08 | usability | ie,uk × www,apex × laptop,phone | 8 | Playwright | page text; scrollWidth |  | OPEN |
| J6-UX-002 | J6 | 6.usab | No horizontal overflow or clipped labels at 390px; 'Hide closed roles' toggle removed or meaningful | neg | R03 | usability,regression | ie,uk × phone | 2 | Playwright | scrollWidth; toggle effect |  | EXPECTED-FAIL-ON-PROD (known defect handoff 1.3 (toggle meaningless, pages.js:282)) |
| J6-SMOKE-001 | J6 | 6.smoke | Smoke: every host 200, /api/stats equals live counts, admin reachable for staff | pos | R03; R01 | smoke | ie,uk × www,apex | 4 | API | HTTP 200; counts | P0 | OPEN |
| J6-SMOKE-002 | J6 | 6.smoke | Smoke detects a broken route and fails the run (alerts operator) | neg | R03 | smoke,non-functional | - | 1 | API | failing run + alert message id | P0 | OPEN |
| J6-SANITY-001 | J6 | 6.sanity | Sanity after each deploy: sign-in, search, apply, admin list on both boards | pos | R01; R05; R08 | sanity | ie,uk | 2 | Playwright | run report |  | OPEN |
| J6-SANITY-002 | J6 | 6.sanity | Sanity on a rollback target restores the previous behaviour | neg | R01 | sanity,regression | - | 1 | API | deploy record; version id |  | OPEN |
| J6-REGR-001 | J6 | 6.regr | Full regression daily in production and on every release via CI; failure blocks release | pos | all | regression | - | 1 | API | CI run id; evidence store | P0 | OPEN |
| J6-REGR-002 | J6 | 6.regr | Release with a failing case is blocked and the operator alerted | neg | all | regression,non-functional | - | 1 | API | blocked CI run id; alert message id | P0 | OPEN |

## 3. Summary counts

Formula: executions per row = product of dimension sizes (ie,uk=2; www,apex=2; laptop,phone=2; phone only=1; `-`=1). Totals = sums of the rows in section 2.

### 3.1 By journey

| Journey | Base cases | Positive | Negative | Executions |
|---|---|---|---|---|
| J1 | 41 | 22 | 19 | 96 |
| J2 | 14 | 10 | 4 | 44 |
| J3 | 11 | 7 | 4 | 44 |
| J4 | 8 | 4 | 4 | 24 |
| J5 | 9 | 3 | 6 | 25 |
| J6 | 14 | 7 | 7 | 37 |
| Total | 97 | 53 | 44 | 270 |

### 3.2 By test type

| Value | Base cases | Executions |
|---|---|---|
| functional | 67 | 196 |
| non-functional | 5 | 9 |
| performance | 5 | 17 |
| regression | 8 | 18 |
| sanity | 3 | 5 |
| security | 40 | 87 |
| smoke | 19 | 73 |
| usability | 5 | 20 |

(A case with several types counts once under each type.)

### 3.3 By method

| Value | Base cases | Executions |
|---|---|---|
| API | 46 | 98 |
| Playwright | 30 | 106 |
| manual | 2 | 4 |
| real-inbox | 19 | 62 |

### 3.4 By status

| Value | Base cases | Executions |
|---|---|---|
| EXPECTED-FAIL-ON-PROD | 13 | 30 |
| NOT-BUILT | 12 | 24 |
| OPEN | 72 | 216 |

### 3.5 Key counts

| Measure | Base cases | Executions |
|---|---|---|
| P0 | 43 | 138 |
| Real-inbox (any) | 19 | 62 |
| Real sign-in (code/link arrives, session opens) | 16 | 56 |
