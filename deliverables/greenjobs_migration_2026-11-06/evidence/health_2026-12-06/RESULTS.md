# GreenJobs production health check (6 Dec 2026, read-only except sign-in flows)

| # | Check | Result | Evidence |
|---|---|---|---|
| 0 | Worker `greenjobs-platform` live version | PASS | cfb532f5-2881-4985-bc37-73b4ecb423d2 at 100%, deployed 2026-12-04T16:39:53Z (previous 948950f4). CF GraphQL 4 Dec 12:00Z to 6 Dec 12:00Z: 809,844 success, 226 clientDisconnected, 0 errors |
| 1a | Staff email-code sign-in, www.greenjobs.ie/admin/ | PASS | code requested 10:14:42Z, Gmail msg 1a24ad94e8869dfa from no-reply@send.greenjobs.ie dated 10:14:42Z (<2 s); /admin/ 200 "signed in as" debanjan@prodcraft.fyi; /api/admin/jobs 200. staff_signin_ie.json |
| 1b | Staff email-code sign-in, www.greenjobs.co.uk/admin/ | PASS | requested 10:14:55Z, Gmail msg 1a24ad97e86d9aa2 dated 10:14:55Z (<2 s); /admin/ 200 signed in; /api/admin/jobs 200. staff_signin_uk.json |
| 2 | Employer emailed sign-in link, ZZ Test - GreenJobs QA (UK, the only ZZ employer) | PASS | requested 10:15:14Z, Gmail msg 1a24ad9cc9255851 from no-reply@send.greenjobs.co.uk dated 10:15:14Z; verify page + "Sign in" button -> /uk/account/ "Signed in as debanjan@prodcraft.fyi ... ZZ Test - GreenJobs QA"; /api/employer/jobs 200 (5 jobs); /api/employer/jobs/uk:gj:35072729.../applications 200 (1 application). employer_link_uk.json. Attempt 1 (same link) only loaded the verify interstitial: proof-script bug (did not press the button), not a site defect; attempt1 file kept |
| 3 | CV stored for applications since 2026-12-04T15:00Z (D1 SELECT via CF API) | PASS | 9 applications (IE 2, UK 7; 3 are test addresses), 9 with cv_key, 0 without; application_files rows 0 (that table holds imported legacy files only). R2 greenjobs-cvs object listing: 9/9 keys present, sizes 618 B to 345 KB (no content read). cv_r2_check.json |
| 4 | Candidate apply with CV end-to-end | NOT RUN | all 5 ZZ Test jobs (UK, apply_email debanjan@prodcraft.fyi) are status closed; reopening one is a prod write not approved. Needed: operator OK to reopen one ZZ TEST job (e.g. uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c) for the test, then close it again |

No codes or link tokens are recorded. Proof script: signin_proof.mjs (Playwright; code/link handed in through a scratch file read from Gmail).
P0 findings: none.
