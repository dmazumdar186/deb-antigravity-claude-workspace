# Sources: EMAIL_KEITH_STRATEGIES.txt (internal, never sent)

Paths relative to `deliverables/greenjobs_migration_2026-11-06/` (D) unless they start with `execution/`.

## Operator decisions (settled 24 Nov, recorded verbatim from the operator's brief)

- OP1 CV export: ask Strategies for Wed 2 Dec after 17:00, files delivered by 08:00 Thu 3 Dec, named or indexed so each file maps to its candidate record (CandidatePK or the member's email), by a secure download link.
- OP2 Exports: ask Strategies, via Keith, to create an admin login on both greenjobs.ie and greenjobs.co.uk for debanjan@prodcraft.fyi, so sign-in codes come to Debanjan and he runs the Download Reports exports himself (Fri 27 Nov, after 17:00 Wed 2 Dec, early Thu 3 Dec). No shared passwords, nothing for Diana to do.
- OP3 Tell Keith what does not move because the reports do not contain it; say what still moves (recruiters, candidates, profiles, jobs, applications, job alerts, CV files).
- OP4 The switch stays Thu 3 Dec; a Strategies limitation never moves the date.

## Claim map

| Email claim | Source |
|---|---|
| Subject "Re: GreenJobs migration – data exports and timing" | replies_2026-11-20/SOURCE_strategies_2026-11-24.txt:1 |
| Paul's reply, forwarded by Keith | SOURCE_strategies_2026-11-24.txt:1 |
| Switch stays on Thu 3 Dec | OP4; rethink_2026-11-20/DECISION.md:90 ("a late copy never moves the date"); status_reports/STATUS_2026-11-24.txt:6 |
| Block 1: admin login on both greenjobs.ie and greenjobs.co.uk | OP2; SOURCE_strategies:9 (only two distinct sites; the eight sector domains export from greenjobs.co.uk), :12 (Download Reports in each site's admin area), :16 (anyone with admin access can run them, as often as needed, on our dates) |
| debanjan@prodcraft.fyi | OP2; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt:42 |
| Export dates Fri 27 Nov, after 17:00 Wed 2 Dec, early Thu 3 Dec | OP2; keith_pack_2026-11-20/STRATEGIES_REQUEST.txt:50-52 (same three dates asked originally) |
| No shared password, nothing for Diana | OP2 |
| Block 2: one CV export per site, after 17:00 Wed 2 Dec, delivered by 08:00 Thu 3 Dec | OP1; SOURCE_strategies:25 ("only one export of the CV files for each of the two sites is included"), :27 (asks which date) |
| Block 3: each file named or indexed by member ID or email | OP1; build/import/IMPORT_MAPPING.md:304 (files named as CVName, or index CandidatePK + file name); execution/gtm_client_workflows/greenjobs_redesign/accounts_import.py:27 (--cv-dir, CV files named as CVName) |
| Block 4: secure download link | OP1; SOURCE_strategies:27 ("agree on a secure means of supplying those files") |
| What moves: recruiters, candidates, profiles, jobs, applications | SOURCE_strategies:12; build/import/REAL_HEADERS_2026-11-19.json:5,38,64,130,188 (IE report keys; UK :200-383) |
| What moves: job alerts | REAL_HEADERS:173 ("Jobs By Email" report, IE; UK :368); accounts_import.py:4,13-16 |
| What moves: CV files | SOURCE_strategies:25 (Strategies' CV export); accounts_import.py:27 |
| Gap 1 screening-question answers | REAL_HEADERS:188-197: Job Applications = JobPk, ApplicationDate, JobTitle, JobRef, CompanyName, Name, CandEmail, ExpiryDate; no answer column (UK :383-392 same). IMPORT_MAPPING.md:324 (answers only from a full database dump, which Strategies declines, SOURCE_strategies:5,18) |
| Gap 2 cover letters | REAL_HEADERS:188-197 (no cover letter column); IMPORT_MAPPING.md:324 |
| Gap 3 extra recruiter user logins; one contact email per recruiter moves | REAL_HEADERS:5-36 (Recruiters: one `email` :9, one `contactName` :13); IMPORT_MAPPING.md:305 |
| Gap 4 saved jobs | No report in REAL_HEADERS lists saved jobs; IMPORT_MAPPING.md:299,303 |
| Gap 5 form messages (contact, concern, advertising enquiries) | Not among the six reports in REAL_HEADERS (ie: Recruiters, Members registration details, Members profile data, Jobs, Jobs By Email, Job Applications); wording from STRATEGIES_REQUEST.txt:54 ("stored form submissions (contact, concern and advertising enquiries)") |
| Gap 6 passwords; everyone signs in by emailed link | SOURCE_strategies:20; qa/evidence/signin_link_only_2026-11-24.md:5-6 ("every account signs in by emailed link"); platform_worker/src/accounts/routes.js:43 |
| CV files go into file storage on GreenJobs' own Cloudflare account | platform_worker/wrangler.toml:378-380 (production bucket `greenjobs-cvs`); handover/ACCOUNTS.md:18 (R2 on the GreenJobs account, not created); handover/RUNBOOK.md:103 |
| That account open by Mon 30 Nov, as already planned | STATUS_2026-11-24.txt:15; QUESTIONS_FOR_KEITH.txt:24 |

## Gaps found but not listed in the email (operator listed only the items above)

- Unsubscribes / bounces / complaints, alert frequency, credit history, saved-candidate folders, recruiter usernames: also absent from REAL_HEADERS (IMPORT_MAPPING.md:306-313; accounts_import.py:19-24). Flagged to the operator, not to Keith.
