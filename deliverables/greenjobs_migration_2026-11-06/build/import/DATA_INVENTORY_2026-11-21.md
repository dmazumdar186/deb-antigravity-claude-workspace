# GreenJobs: data inventory and gap map (Strategies -> new platform), 2026-11-21

Internal. Not for sending (section 3 is a draft for GreenJobs to send, after `/redteam`).
Operator ruling being tested: **zero data loss for any customer; customers feel no change except the new UI.**
Switch Thu 3 Dec 2026; Strategies off Sun 6 Dec 2026. No code was changed to write this.

## 0. Sources and abbreviations

| Abbrev | Path / URL |
|---|---|
| RH | `deliverables/greenjobs_migration_2026-11-06/build/import/REAL_HEADERS_2026-11-19.json` (header rows only, no data, `:2`). Line numbers are the IE block; the UK block has the same columns (`IM:13-16`). |
| IM | `deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md` |
| UID | `deliverables/greenjobs_migration_2026-11-06/qa/USER_IMPACT_DIFF_2026-11-21.md` |
| KA | `deliverables/greenjobs_migration_2026-11-06/REVIEW_2026-11-16_keith_answers.md` |
| SNAP | `deliverables/greenjobs_migration_2026-11-06/build/live_snapshot_2026-11-20/` (`SNAPSHOT_REPORT.md:3-11`: the crawl did not run; `jobs_*.json` / `employers.json` are NOT_RUN placeholders; `redirect_map.json` is from the 28 Sept snapshot) |
| W/ | `execution/gtm_client_workflows/greenjobs_redesign/` (`SI` = `strategies_import.py`, `AI` = `accounts_import.py`, `RA` = `reconcile_accounts.py`, `BOT` = `strategies_export_bot.py`, `CFG` = `strategies_export_config.json`) |
| D1 | `deliverables/greenjobs_migration_2026-11-06/build/d1/` (`schema.sql`, `migrations/000N_*.sql`) |
| BRAND | `deliverables/greenjobs_redesign_2026-09-22/src/data/brand_live.json` (fetched `2026-11-21T12:10:34Z`, `:3`) |
| L:<path> | Live page fetched **2026-11-21** with a browser User-Agent, `https://www.greenjobs.ie<path>` unless `.co.uk` is shown. |
| PRIV | L:`/privacy.cms.asp` (2026-11-21): describes the recruiter "Recruitment Management System" and the member features. Quoted below. |

**Crawl caution (evidence, 2026-11-21).** After about 30 page requests in a few minutes from this sandbox, greenjobs.ie
redirected `/job-index/`, `/job-search-widgets.cms.asp` and `/jobboard/cands/joblistings.asp` to
`/jobboard/error-pages/banned.asp` (HTTP 403). Strategies rate-bans crawlers. Any last-minute capture (logos, CMS
pages, banners) must run slowly from GreenJobs' own connection, or Strategies must supply the files (section 3).

**Volumes stated by the client:** employers 1,616 UK / 418 IE; candidates 147,681 UK / 30,097 IE (KA:24). Live today:
83 UK / 144 IE jobs (UID:26).

## 1. What the live boards do, per audience (capabilities)

Evidence from the live footer/menus (L:`/`, L:co.uk `/`), the forms on each page, and PRIV.

| Audience | Capability on Strategies today | Evidence |
|---|---|---|
| Candidate | Register (name, email, password, HTML/plain email choice, marketing opt-in, privacy) | L:`/jobboard/cands/candRegister.asp` form fields `strName, strEmail, strPassword1, radHTMLEmail, chkMarketing, chkPrivacy` |
| Candidate | Sign in with email + password | L:`/jobboard/cands/candLogin.asp` fields `strCandLoginEmail, strCandLoginPassword` |
| Candidate | Edit profile and upload a CV; make the CV searchable; deactivate | L:`/jobboard/cands/candregisteredit.asp` (linked from home); PRIV "Once your CV is uploaded, the member ... can choose to make their CV searchable"; "If you press deactivate ... your CV will remain stored" |
| Candidate | Saved jobs (wish list) | L:`/jobboard/cands/jobWishList.asp` (footer "Your Saved Jobs"); UID:51 |
| Candidate | Job alerts by email (keywords, type, sector, category, region, vicinity, salary), **daily** | L:`/jobboard/cands/jobsbyemail.asp` fields `strKeywords, lstJobType, lstIndustrySector, lstJobCategory, lstRegion, lstVicinity, lstPreferredSalary`; L:`/newsletter-signup.asp` "receive the latest matching jobs into your inbox on a daily basis" |
| Candidate | Weekly jobs newsletter + "occasional career related emails"; unsubscribe from the email | L:`/membership-cancellation.asp`; L:co.uk `/recruiter-zone-advertising.cms.asp` "A weekly jobs newsletter is emailed to our registered candidates" |
| Candidate | Cancel alerts / delete account ("choose which information ... to permanently delete") | L:`/membership-cancellation.asp` |
| Candidate | Apply on-site (membership required), answer filter questions, attach CV | PRIV "In order to make an online application ... you must become a member"; "Some positions ... are accompanied by ... filter questions"; UID:47 |
| Candidate / public | Search, browse facets, job pages, RSS, widgets, Company A-Z, Report a Concern (with file upload) | UID J1-J17; L:`/grievance-form.asp` has `type="file" name="cvfile"` |
| Employer | Sign in with a **username** + password | L:`/jobboard/clients/clientLogin.asp` fields `strClientLoginUsername, strClientLoginPassword` |
| Employer | Job Manager: post/view/edit/remove/copy/archive/delete/renew; filter questions; views and applications per live **and expired/archived** job; filter by ref, status, expiry, posting method | PRIV "1) Job Manager ..." |
| Employer | Job history: when added, edited, renewed, expired, deleted, **which user** and when | PRIV "History: This allows the recruiter ..." |
| Employer | Applications per job: name, email, **CV**, candidate stats, member profile, for live and archived jobs | PRIV "Applications: ... name, email address, CV, candidate Stats ... and any information that they add to their Member Profile" |
| Employer | Job Credit History report | PRIV "2) Job Credit History" |
| Employer | Company Details: contact, address, phone, website, email, **logo, company profile** shown on site | PRIV "3) Company Details" |
| Employer | Manage Users (several usernames/passwords per company) | PRIV "4) Manage Users" |
| Employer | Manage Folders (saved candidates) | PRIV "5) Manage Folders" |
| Employer | CV search, CV alerts, CV credit history: exist but "not currently something that we offer for purchase" | PRIV |
| Employer | Posting via Broadbean, idibu, jobmate, Logic Melon | PRIV "Recruiters also have the option to post their jobs via Job Distribution Services such as ..." |
| Employer (paid) | Featured job, Premium job, banners (home, run of site, results pages), Featured Employer tiles, alert-email sponsorship (logo), weekly-newsletter sponsorship + "Job of the week", company profile, bespoke email campaigns, network-site display | L:co.uk `/recruiter-zone-advertising.cms.asp`; L:`/recruiter-zone-advertising-form.asp` checkboxes `bannerAd, emailCamp, companyProfile, featEmployerBtn, featuredJob, jbeAlert, weeklyJob, sponsorOpp, newsJobWeek, weeklyNews, membership` |
| Staff | Strategies admin: post/edit jobs, Download Reports (6 report types), approvals (`Pending`) | KA:19; CFG:21-47; RH:12 (`Pending`) |
| Public | ~20 CMS pages (about, testimonials, CV-writing service, events, partners, privacy, terms, cookie policy), blog link, 8 sector network sites | L:`/` hrefs (`/about-us.cms.asp` ... `/wastewater-innovation.cms.asp`, `/terms.cms.asp`, `/privacy.cms.asp`, `/jobboard/cands/cookie-policy.asp`); UID N1 |

## 2. Entity inventory and gap map

Legend for **Class**: `OK` = captured, imported and reconciled; `NEED` = NEED-FROM-STRATEGIES; `BUILD` = BUILD-NEEDED
(smallest fix given); `ARCHIVE` = ARCHIVE-ONLY (why no customer feels it). `PLAN` = a change already accepted in the
plan, which the operator ruling now puts in question (listed so the operator can rule; not counted as a data gap).
"Raw" = the CSV is downloaded and hashed into the archive by BOT (`BOT:1-10`, manifest per window `BOT:665-713`), which
keeps it but puts nothing in front of a customer.

### 2.1 Jobs

| # | Entity | In current export? (report: column) | Other capture | Imported to | Reconciled by | Gap | Class |
|---|---|---|---|---|---|---|---|
| E01 | Live jobs (title, description, salary, location, type, sector, apply email/link, dates) | Jobs (All jobs only): `JobPK`..`AppLink` (RH:130-171) | Live scrape (UID:26 counts) | `jobs` (IM:110-139; D1 `schema.sql:45`) | **None.** Import gates only (yield/reject, IM:221-231); RA covers accounts only (RA:1-9) | No per-job source-vs-D1 check | BUILD: `reconcile_jobs` (section 4) |
| E02 | Closed / expired job history (employer's archive) | Same report; BOT walks from 2005 (CFG:5) | Raw | `jobs` only if activity ≥ as-of minus **24 months** (IM:25; `SI:1250`, bound 6..84 `SI:66`) | None | Jobs older than 24 months are dropped; employers see expired/archived jobs today (PRIV Job Manager) | BUILD: no retention cut for `jobs` (Strategies rows → `status='closed'`), or the 84-month max at least |
| E03 | Job edit history (added/edited/renewed/expired/deleted, by which user) | Only `LastChange`, `EditedBy` (RH:170-171), both not stored (IM:136,141) | None | `audit_log` exists (`schema.sql:147`), not fed | None | Event-level history is not in any report | NEED (job history table); BUILD: write `LastChange`/`EditedBy` into `audit_log` meanwhile |
| E04 | Featured flag | `FeaturedAdvert` (RH:136) | Live `/featured-jobs/` flags captured (BRAND; IM:137) | `job_flags.featured` (migration 0005) | None | Contract end date of the feature not exported | BUILD (reconcile count of featured = live 53/83 UK, UID A5) |
| E05 | Premium job, feature score (ordering) | `PremiumJob`, `FeatureScore` (RH:135,137) | None | Not imported (IM:141) | None | Premium/ordering lost | BUILD: carry into `job_flags` |
| E06 | Hide contact details (employer choice) | `HideContactDetails` (RH:142) | None | Not imported (IM:141) | None | An employer who hid contacts could have them shown | BUILD: import flag, renderer honours it |
| E07 | Job reference | `JobRef` (RH:144) | None | Read, not stored (IM:132) | None | Employers search by ref today (PRIV "Filter Jobs") | BUILD: store `job_ref` |
| E08 | Per-job stats: views, searches, applications | `NoViews`, `NoSearches`, `NoApplications` (RH:167-169) | None | Not imported (IM:141; UID S2) | None | Employers see these per job today (PRIV) | BUILD: store as baseline counters |
| E09 | Job category, education level, numeric facet ids | `sJobCategoryDesc`, `sEducationLevelDesc`, `n*Val` (RH:156-166) | Raw | Not imported (IM:141) | n/a | Replaced by the frozen taxonomy (UID J3, DECISION:17) | ARCHIVE: filter vocabulary is UI; the raw keeps it for re-mapping |
| E10 | Job / employer logo files | `JobLogo` header only, unseen (RH:143; IM:143-151) | `capture_live_brand.py`: logos of jobs live on 21 Nov only (BRAND 41 files; `src/assets/logos` 58 files) | Pages assets, mapped by job id / name | None | Logos of employers with no live job today, and of closed jobs, are not captured; production Worker sets `logo: ''` (UID A3, `board.js:93-95`) | NEED (logo files per `ClientPK`) + BUILD (serve in Worker) |
| E11 | Filter (screening) questions and answers | Not in any report (RH has 6 report types, `CFG:41-47`) | None | None | None | Employers lose questions on live jobs and the answers on past applications | NEED |
| E12 | Posting channel / multiposter feeds | Not in any report | SNAP:20-22 INCONCLUSIVE; PRIV says integrated with Broadbean, idibu, jobmate, Logic Melon | None | None | A feed still posting stops silently (KA:22) | NEED: list of active feed accounts per recruiter |

### 2.2 Employers / recruiters

| # | Entity | In export? | Other capture | Imported to | Reconciled by | Gap | Class |
|---|---|---|---|---|---|---|---|
| E13 | Employer company record (name, contact, email, phone, website) | Recruiters: `ClientPK, CompanyName, email, contactName, telephone, website` (RH:6-16) | — | `employers` (IM:46-60) + `employer_accounts` via AI (IM:259-261) | RA employer mapping (RA:233-236) | — | OK |
| E14 | Employer address, fax, postcode, country, RemotePostID | `address1-4, postcode, country, fax, RemotePostID` (RH:14-23) | Raw | Not imported (IM:64) | None | Shown in Company Details today (PRIV) | BUILD: keep the full Recruiters row as `source_json` on `employers` |
| E15 | Company profile text + logo (public profile page) | **No column** (RH:5-35) | Logo partly (E10) | None | None | Profile text lost | NEED |
| E16 | Recruiter login users (several per company, usernames) | One `email` + `contactName` per company (IM:274) | None | `employer_accounts` (main contact only) | RA counts main contact only | Extra users cannot sign in; login is by **username** today (L:`clientLogin.asp`), the new sign-in is by email link (IM:278) | NEED (users: ClientPK, username, email, name, last login) |
| E17 | Pending / approved status, expiry reminder email | `Pending`, `expiryEmail` (RH:10,12) | None | Not imported (IM:64) | None | A pending (unapproved) recruiter becomes active; expiry reminders stop (UID:126) | BUILD: import `Pending` → `employer_accounts.status`; store `expiryEmail` |
| E18 | Credits, allowances, access windows | `JobCredits, CVCredits, FeaturedAllowance, AdAccess, AdExpiry, CVAccess, CVExpiry` (RH:25-34) | Raw | Not imported (IM:64; UID A7) | None | Balances invisible after 6 Dec | BUILD: store on `employers` (from `source_json`) and show in staff console |
| E19 | Job / CV credit history (usage per month) | Not in any report | None | None | None | Recruiters run this report today (PRIV 2) | NEED |
| E20 | Employer counters `NoJobs, NoLiveJobs, NoApps, LastJobPK, LastJobLiveDate` | RH:30-35 | Raw | `last_active_at` only (IM:60) | None | Derivable from jobs + applications | ARCHIVE: recomputed; use as a reconciliation total (section 4) |
| E21 | Saved-candidate folders (Manage Folders) | Not in any report | None | None | None | Recruiters' shortlists lost | NEED |
| E22 | CV search / CV alerts | `CVAccess`, `CVExpiry`, `CVCredits` (RH:28-34) | — | — | — | PRIV: "not currently something that we offer" | ARCHIVE, **only if** every row has `CVAccess` off or `CVExpiry` past: assert at import |
| E23 | Paid banners (image, click target, rotation, start/end, clicks) | Not in any report | Images + targets + rotation captured 21 Nov (BRAND, `src/assets/banners` 23 files); click ids `adredirect.asp?b=...` on L:`/` | Pages assets | None | Campaign end dates and click statistics missing; production has no banner slot (UID A4) | NEED (banner list with dates and click counts) + BUILD (slot) |
| E24 | Sponsorships: Featured Employer tile, alert-email logo, newsletter sponsor / Job of the week | Not in any report | Featured Employer tiles captured (BRAND) | None | None | Which advertiser has which paid item until when | NEED (active orders) |
| E25 | Invoices, orders, payments | None online (KA:25) | Offline (Revolut / invoices) | — | — | Nothing on Strategies | ARCHIVE (offline today, unchanged; UID A6) |

### 2.3 Candidates

| # | Entity | In export? | Other capture | Imported to | Reconciled by | Gap | Class |
|---|---|---|---|---|---|---|---|
| E26 | Candidate account identity (email, names, phone, town, register/last-login) | Members registration details (RH:38-62) | — | `accounts`, `account_sources` (AI; D1 `0006_accounts.sql:13-46`); no retention, no consent filter (IM:251-254) | RA per holder, exit 1 unless missing = 0 (RA:1-9) | — | OK |
| E27 | Password (sign-in method) | Not in any report | — | Not migrated: "sign-in is a one-time email link" (IM:278) | — | Every member signs in differently on 3 Dec | PLAN (operator to rule) |
| E28 | Home address, postcode, country, home phone, ReferenceNo | `address1, address2, county, postcode, country, HomePhone, ReferenceNo` (RH:44-55) | Raw | Not imported (IM:89) | None | Member's profile shows blanks | BUILD: `accounts.profile_json` holding every registration + profile column verbatim |
| E29 | Full member profile (synopsis, salary, career, education, 3 certifications, current role, preferences, notice period, relocation, UK/EU eligibility, where-heard) | Members profile data (RH:65-128), 56 columns not imported (IM:108) | Raw | Only headline, preferred location, sectors (IM:95-104) | None | Members see an empty profile; employers saw it in applications (PRIV) | BUILD: same `profile_json` (one column, no new UI needed to keep the data) |
| E30 | Email format (HTML), anonymous, active/deactivated flags | `HTML, anon` (RH:56-58), `bAnon, bActive` (RH:86,90) | Raw | Not imported (IM:89,108) | None | A deactivated member could be re-activated | BUILD: import `bActive=0` as a state the account honours |
| E31 | CV searchable flag | Not in RH | — | — | — | Privacy choice lost | NEED (low impact while CV search is not sold, E22) |
| E32 | Marketing + Consent flags | `Marketing`, `Consent` (RH:57,62) | — | `candidates.consent_marketing`, `strategies_consent` (IM:80-81) only with `--candidate-config` (`SI:1260-1261`); AI uses them for alerts (IM:262) | RA alerts expected vs withheld (RA:5-6) | `accounts` has no consent columns (`0006_accounts.sql:13-31`) | BUILD: carry both flags on `accounts` |
| E33 | CV files | Only `CVName` / `sCVName` / `HasCV` (RH:59-60,88-89) | None | `account_cvs` + R2 with `--cv-dir` (AI:297-398) | RA: D1 row and store sha256 (RA:188-225) | Files are not in any export (IM:273) | NEED |
| E34 | Cover letters / stored covering notes | Not in any report | — | `applications.cover_note` exists (`schema.sql:118`) for new applications only | None | Unknown whether Strategies stores them per member or per application | NEED (ask; deliver with E35) |
| E35 | Applications: what employers see (name, email, CV, answers, profile) | Job Applications: 8 columns `JobPk, ApplicationDate, JobTitle, JobRef, CompanyName, Name, CandEmail, ExpiryDate` (RH:188-196). No application id, no CV, no answers | Raw | `applications` **only with `--candidate-config`**, else raw only (`SI:1260-1261`); 24-month retention (IM:25) | None | The employer console has no applications view (`platform_worker/src/routes/employer.js:145-167`: `/employer/`, `/api/employer/jobs` only) | NEED (application id, attached CV file, cover letter, answers) + BUILD (import all, show per job) |
| E36 | Candidate's own application history | Same report, keyed by `CandEmail` | Raw | As E35; no link to `accounts` | None | Member's "jobs applied to" (PRIV stats) gone | BUILD: link `applications` to `accounts` by email |
| E37 | Saved jobs (wish list) | Not in any report (IM:272) | None | `account_saved_jobs` (`0006_accounts.sql:47`) via `--saved-jobs-csv` (AI:41-61) | RA saved count (RA:163-174) | File not yet supplied | NEED |
| E38 | Job alerts (saved searches) | Jobs By Email (RH:173-186) | — | `alert_subscriptions` status `pending`, consent-gated (IM:168-170, 262-263) | RA alerts (RA:175-185) | Members without recorded consent lose alerts; all must re-confirm (UID J8); production `ALERTS_ENABLED="0"` (UID J9) | PLAN (operator to rule) |
| E39 | Alert frequency and last-sent date | No column (IM:276) | Live page says **daily** (L:`/newsletter-signup.asp`) | Imported as `weekly` (AI:84-86; `schema.sql:136` default) | None | Daily subscribers would get weekly; no last-sent means a first send may repeat jobs | NEED (`Frequency`, `LastSent`); BUILD: default `daily` until then |
| E40 | Candidate stats (CV views, alert count, visits) | `LastLoggedIn` only (RH:46) | — | `last_active_at` | — | CV-view counts not shown in the new UI | ARCHIVE (a counter, not member data) |
| E41 | Report-a-Concern / contact / advertising-enquiry submissions (incl. uploaded files) | Not in any report | — | — | — | Any stored complaint or enquiry and its attachment lost | NEED (export of stored submissions and files, if Strategies keeps them) |

### 2.4 Email lists and templates

| # | Entity | In export? | Other capture | Imported to | Reconciled by | Gap | Class |
|---|---|---|---|---|---|---|---|
| E42 | Weekly newsletter recipients | No report. "Emailed to our registered candidates" (L:co.uk `/recruiter-zone-advertising.cms.asp`); `Marketing` is the nearest flag (RH:57) | None | `newsletter_subscribers` (`0004_job_alerts_newsletter.sql:22-33`) has **no importer** (no reference in SI/AI) | None | Who receives it today and from which system is unknown | NEED (recipient list + sending system) + BUILD (import into `newsletter_subscribers`) |
| E43 | Unsubscribes, bounces, suppression (alerts and newsletter) | Not in any report | None | `list_suppression` (`0004_job_alerts_newsletter.sql:79-85`), not fed | None | An unsubscribed person could be mailed again | NEED (highest priority on the list side) |
| E44 | Past newsletters / issues | Not in any report | None | `newsletters` (0004:37) for new issues only | — | No customer reads old issues on the board | ARCHIVE |
| E45 | Email templates (registration, alert, application receipt, expiry reminder, newsletter) | Not in any report | None | New templates in `platform_worker/src/mail.js`, `listmail/` | — | Wording customers recognise changes | NEED (copies, so the new mails keep the wording) |

### 2.5 Staff, analytics, content, URLs

| # | Entity | In export? | Other capture | Imported to | Reconciled by | Gap | Class |
|---|---|---|---|---|---|---|---|
| E46 | Admin users and roles | — | — | Staff use Cloudflare Access, `STAFF_EMAILS` (UID S1) | — | Staff tool only | ARCHIVE (no customer sees it) |
| E47 | Admin reports / exports | 6 report types (CFG:41-47) | BOT raw archive with sha256 manifest (BOT:1-10) | — | BOT `--reconcile` vs admin totals (BOT:8, exit 4) | `total_regex` is null for every report (CFG:42-47), so the admin total check has no source yet | BUILD: fill `total_regex` after `--discover` |
| E48 | Analytics (GA4, Search Console) | — | Same GA4 ids (UID O1) | — | — | Consent mode lowers counts (UID O2); meta verification dropped (UID O3) | BUILD (UID O2/O3 fixes) |
| E49 | CMS pages: about, testimonials, CV-writing service, events, partners, network, privacy, terms, cookie policy (~20 `.cms.asp` on L:`/`) | Not in any report | `redirect_map.json` lists 11 unmapped static pages per site (SNAP:34-37); build templates have no about/testimonials/terms/privacy page (`src/templates/` listing) | None | None | Page text and images are on Strategies only | BUILD: capture each page's text + images now (slowly, see crawl caution) and publish; NEED as fallback (CMS export) |
| E50 | Images / media library (CMS images, OG image, event images) | Not in any report | None | None | None | Lost with the server | NEED (in the file-store request) |
| E51 | Blog | — | `http://blog.greenjobs.co.uk` already redirects to `https://www.greenjobs.co.uk/` (L:, 2026-11-21) | — | — | Already gone before the switch | ARCHIVE |
| E52 | Redirects / old URLs | — | `redirect_map.json` IE 616 / UK 590 entries (SNAP:27) | Pages `_redirects` + Worker | `redirect_coverage.json` (UID O4) | www routing and prefix defects (UID X1, X3, J14) | BUILD (UID fixes) |
| E53 | RSS feed / widgets | — | Live feed 144 IE / 83 UK items (UID J16; scratch copies) | None | None | Feed ends | BUILD (UID J16) |
| E54 | 8 sector network sites: their own members, alerts, jobs | Unknown: `SiteTag` / `SiteFK` exist in every report (RH:7,39,133) but their values are unseen (IM:39-41) | None | `--expect-site-tag` off by default (IM:39-41) | None | If the network sites' members are separate sites in the same database, the greenjobs exports may miss them, or mix them in | DONE 3 Dec: counted from R2, qa/evidence/site_tags_2026-12-03.json (GRJ2, 5104, GJUK, 5105 only; all imported, 0 dropped) |

### 2.6 Tally

- **Entities: 54** (12 jobs, 13 employer, 16 candidate, 4 email, 9 staff/content/URL).
- **Fully OK today: 2** (E13, E26).
- **Gaps by type** (an entity with two marks counts once in each):
  - **NEED-FROM-STRATEGIES: 23** — E03, E10, E11, E12, E15, E16, E19, E21, E23, E24, E31, E33, E34, E35, E37, E39, E41, E42, E43, E45, E49 (fallback), E50, E54.
  - **BUILD-NEEDED: 26** — E01, E02, E03, E04, E05, E06, E07, E08, E10, E14, E17, E18, E23, E28, E29, E30, E32, E35, E36, E39, E42, E47, E48, E49, E52, E53.
  - **ARCHIVE-ONLY: 8** — E09, E20, E22 (conditional), E25, E40, E44, E46, E51.
  - **PLAN, needs the operator's word under the new ruling: 2** — E27 (password sign-in becomes email link), E38 (alerts consent-gated and re-confirmed).

### 2.7 Top gaps by customer impact

1. **E35/E36 Applications.** No CV, cover letter or answers in the export; applications are not written to D1 without
   `--candidate-config`; the employer console has no applications view. Every employer with a live job, and every
   member who applied, notices.
2. **E33/E37/E29 Member data.** CV files and saved jobs are not exported; 56 profile columns are not imported. About
   178k members (KA:24) meet a thinner account.
3. **E16 Recruiter users.** Only one contact per company is exported, and today's login is by username: extra users
   and anyone who does not use the contact email cannot sign in.
4. **E43/E42/E39 Lists.** No unsubscribe/suppression list, no newsletter list, no alert frequency: people who opted
   out could be mailed, newsletter readers could stop getting it, daily alerts could become weekly.
5. **E10/E15/E23/E24 Paid presence.** Logos of employers without a live job, company profiles, banner end dates and
   sponsorships are not exported; production shows monograms (UID A3).

## 3. Draft request to Strategies (for GreenJobs to send; `/redteam` before sending)

> Subject: GreenJobs: full data and file export before [date]
>
> Hello [name],
>
> As we move greenjobs.ie and greenjobs.co.uk, we need a complete copy of our data so that no member or advertiser
> loses anything. Could you please send, by **[Fri 27 Nov 2026]**:
>
> 1. **A full database export** for both sites: every table, with the schema (table and column names and types), as
>    CSV or a SQL dump. This should include jobs (live and expired), job history, filter questions and answers,
>    applications (with their ids), members and all profile fields, saved jobs, jobs-by-email alerts with frequency
>    and last-sent date, newsletter recipients, unsubscribes and bounces, recruiters, all recruiter users, credits and
>    credit history, saved-candidate folders, banners and sponsorships with dates and clicks, company profiles, CMS
>    pages, and email templates.
> 2. **Every stored file**: CVs, cover letters, application attachments, recruiter and job logos, banners, CMS
>    images, and any files uploaded through our forms.
> 3. **A file-by-file manifest**: path, the record it belongs to (e.g. member or application id), size and a SHA-256
>    checksum.
> 4. **Row counts per table**, so we can check that everything arrived.
> 5. A list of every site ID or tag in the database, including the eight sector sites.
>
> A secure download link is fine. If anything cannot be provided, please tell us what and why by [Tue 24 Nov].
>
> Thank you,
> [GreenJobs sender]

(About 230 words. Dates are placeholders for GreenJobs to confirm; 27 Nov leaves time to import and reconcile before
the 2 Dec go/no-go, KA:53.)

## 4. Zero-loss proof: what the reconciliation must show for a 100% pass

Two sources of truth, checked in order: (a) the Strategies **database dump + file manifest** (section 3), and (b) the
admin report CSVs already archived by BOT. A pass needs **every line below at 0 unexplained differences, per site**.

### 4.1 Transport integrity (before any import)

| Check | Pass condition |
|---|---|
| Dump tables vs schema | every table in the supplied schema is present; no table is unaccounted for in a `table → target or ARCHIVE` map |
| Row counts | rows read per table = Strategies' stated row count; BOT CSV rows = admin totals (fill `total_regex`, CFG:42-47) |
| File arrival | every manifest line exists in GreenJobs storage with the same bytes and SHA-256; 0 extra, 0 missing |
| Report vs dump | per report, the CSV key set (`JobPK`, `ClientPK`, `CandidatePK`, (`JobPk`,`CandEmail`)) = the matching dump key set |

### 4.2 Per entity (source vs target)

| Entity | Count check | Field-level hash | File checksum |
|---|---|---|---|
| Jobs (E01-E08) | source `JobPK` count (all dates) = `jobs` rows with `source='strategies'` + 0 excluded; live count = live board count (83 UK / 144 IE on 21 Nov, UID:26) | per job, sha256 over the canonical mapped fields (title, description, salary min/max/text, location, region, type, sectors, apply email/url, posted/closing, featured, premium, hide-contact, job ref) from source and from D1 must match; every unmapped source column present verbatim in `source_json` | job logo file sha256 = manifest sha256 = stored object sha256 |
| Job history (E03) | source event rows = `audit_log` rows with origin import | per event hash (job, action, user, time) | — |
| Employers (E13-E18) | `ClientPK` count = `employers` rows; every recruiter user = one `employer_accounts` row (or a recovery ticket) | hash of name, contact, email, phone, website, address, credits, access/expiry, pending | logo + profile images per `ClientPK`, sha256 |
| Accounts (E26-E32) | RA as today: missing = 0, needs-recovery only with a ticket (RA:7-9) | per account, hash of every registration + profile column (source row vs `profile_json`) | — |
| CVs (E33) | every `HasCV=1` member = one current `account_cvs` row; `cv_not_in_export` = 0 (RA:190-193) | — | source sha256 = D1 `account_cvs.sha256` = store sha256 (RA:188-225) |
| Applications (E35-E36) | source application ids = `applications` rows (`source='strategies'`); per job, count = source `NoApplications` (RH:167) or the difference listed | hash of job id, name, email, date, cover letter, answers | attached CV per application, sha256 |
| Saved jobs (E37) | per member, saved set = `account_saved_jobs` set (RA:163-174) | (member, job, date) | — |
| Alerts (E38-E39) | source alerts = imported + withheld-with-reason; withheld = 0 unless the operator rules otherwise | hash of the canonical query + frequency (= `query_hash`, IM:217) | — |
| Newsletter + suppression (E42-E43) | recipients = `newsletter_subscribers`; unsubscribes/bounces = `list_suppression`; **0 emails both suppressed and active** | email hash | — |
| Banners/sponsorships (E23-E24) | active orders = configured slots | (advertiser, slot, start, end, target) | banner image sha256 |
| CMS pages + media (E49-E50) | live page list = published page list | hash of the page's visible text | each image sha256 |
| Sites (E54) | every `SiteTag`/`SiteFK` value has a disposition (imported as ie/uk, or listed) | — | — |

### 4.3 Report shape

One JSON + one human table per site: per entity `source`, `target`, `excluded (reason, count)`, `hash_mismatch`,
`file_missing`, `file_sha_mismatch`; exit 0 only when every `hash_mismatch`, `file_missing`, `file_sha_mismatch` and
unexplained `excluded` is 0. Only ids, counts and masked emails in the output (as RA does today, RA:12-14). The gate
runs at T-1 and again after the final 2 Dec download (KA:53).
