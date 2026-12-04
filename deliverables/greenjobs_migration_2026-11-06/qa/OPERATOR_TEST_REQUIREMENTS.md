# GreenJobs: operator test requirements (verbatim intent, recorded 3 Dec 2026 ~21:45Z; first stated the morning of 3 Dec)

Non-negotiable. Release is blocked until every item is met with evidence.

## Journeys to verify (both boards .ie / .co.uk, www and apex, laptop and phone)
1. All admin roles and non-admin roles with different permissions, for every single GreenJobs user (enumerate from production data, not memory).
2. User journey of an existing employer.
3. User journey of an existing candidate.
4. User journey of a new employer.
5. User journey of a new candidate.

## Coverage
Every single use case, positive and negative: functional, non-functional, business end-to-end; performance, security, usability, smoke, sanity, regression.
Must include real sign-in for every role (code/link arrives in a real inbox and the session opens), and every outbound email actually delivered.

## Pipeline
All of the above added to the CI/CD pipeline; a failure blocks release and alerts the operator. Daily run in production.

## Review
Matrix and results audited by an independent senior full-stack developer and a senior QA engineer (30+ years, same stack and sector), blind to the builders' notes, plus the 11-expert panel lens.

## Measure
Quantitative: cases enumerated, cases executed, cases passed, each with stored evidence (page text, email message id, HTTP status). Target: 100% executed and 100% passed on the approved matrix.

## Use cases per journey (minimum; the matrix expands each into positive AND negative cases, on .ie and .co.uk, www and apex, laptop and phone)
1. Staff and admin roles (each staff user: accounts@gaiatalent.com, diana@, keith@gaiatalent.com, rashieda.ely@greenjobs.ie, debanjan@prodcraft.fyi; plus every other role found in prod D1):
   1. Sign in (code arrives in the real inbox, session opens), sign out, session expiry, wrong/unlisted email refused, expired or reused code refused.
   2. Post a job (all fields, formatting: bold, italic, lists, links), both boards at once and one board; preview; edit; copy; close; reopen; delete if offered.
   3. Jobs list: Search job titles, Status filter (All, Live, Draft, Closed), Company filter, paging, Close selected; no rate_limited under normal use.
   4. Companies: approve or reject pending companies, set credits, create a company and its login, pick an existing company (no duplicates), upload a logo.
   5. Accounts and members, reports (views, clicks, applications per client, CSV), advert/banner management, any other admin tab.
   6. Permission boundaries: each role sees and does only what it should; non-staff refused on /admin and /api/admin.
2. Existing employer (imported, e.g. Aether recruit@aether-uk.com; and one per old-site pattern):
   1. Sign in via the emailed link (arrives, opens), first sign-in after migration, sign out.
   2. See own jobs, views and applications; open each application and the CV; reply to the candidate.
   3. Post, edit, close and reopen a job; credits used and refused at 0; logo shows.
   4. Cannot see or change another employer's jobs or applications.
3. Existing candidate (imported member):
   1. Sign in via link, profile shows migrated data and CV, edit profile, replace CV, delete account.
   2. Search and filter jobs (keyword, sector, region, salary), open a job, apply on-site with and without CV, apply via external link, see own applications.
   3. Saved jobs and job alerts (create, receive, unsubscribe); employer receives the application email with the CV attached.
4. New employer:
   1. Register the company, pending state, staff approval, the approval email arrives, first sign-in, buy or receive credits, post the first job, the job goes live and is searchable.
   2. Negative: duplicate company, bad input, posting without approval or credits refused.
5. New candidate:
   1. Register, confirmation or sign-in link arrives, create profile, upload CV (types and size limits), apply, receive alerts.
   2. Negative: bad email, oversized or wrong file type, double apply, hostile input.
6. Cross-cutting on every journey: every outbound email delivered (Resend and Cloudflare logs or real inbox), performance (page and API timings under load), security (auth, data isolation, headers, encryption in transit, storage access, no secrets in code or logs), usability (labels exactly as told to clients, phone layout), smoke, sanity and regression (re-run on every release and daily).

## Staff allowlist (operator decision, 4 Dec 2026)
Keep these 6 staff addresses, exactly: accounts@gaiatalent.com, debanjan@prodcraft.fyi, diana@greenjobs.ie, keith@gaiatalent.com, rashieda.ely@greenjobs.ie, rashieda@greenjobs.ie (operator added rashieda@ on 4 Dec although it was reported as not a mailbox; codes sent there may never arrive, so her proof sign-in uses rashieda.ely@). Every staff list (Access policy, Worker, fallback sign-in) must match this set; a test pins it.

## Staff sign-in continuity (operator decision, 4 Dec 2026)
No single route may lock staff out. Routes: (A) Cloudflare one-time PIN; (B) GreenJobs email code via Resend (branch greenjobs/staff-signin-fallback); (C) Google sign-in for Google-mail domains (gaiatalent.com, prodcraft.fyi); last resort: operator acts for them. Operator approved 4 Dec: pin the prod Access app to its current login methods, widen staging Access to the 6 staff addresses, deploy B to staging, add C. Diana away until Wed 9 Dec: her real sign-in case stays open until then. 100% is not claimed: final delivery depends on recipient mail filters.
