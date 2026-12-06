CV storage on STAGING (staging-gj, GreenJobs' account), 4 Dec 2026. Real browser (Playwright/Chromium) on
https://greenjobs-gj-stg-ie.pages.dev, job ie:strat:11501646 ([Test data] Landscape Developer, employer ie:seed-emp-commonland).
Deployed sha ac5caeda (bucket binding + apply-CV read fix). DRY_RUN=1 / MAIL_PROVIDER=none: no mail left staging.

1. Bucket greenjobs-cvs-staging: private (r2.dev disabled, no custom domain); bound as CVS in staging-gj + staging-gj-uk.
2. Candidate applied with a 611-byte PDF: POST /api/apply 201 (dry_run); D1 row cv_key cv/ie/2026/12/<uuid>.pdf; R2 object 611 bytes.
3. Candidate applied WITHOUT a CV: 201 (allowed until the CV-required change; see cv_required/ for the later deploy).
4. Employer A (staging test account debanjan@prodcraft.fyi -> ie:seed-emp-commonland, password sign-in, staging D1 only)
   saw both applications; "Download CV" -> 200 application/pdf, no-store; bytes 611, sha256
   46e9d080cff21f1043ec3e370272653c38fbd9e44633a5a60cb39c7922440533 = uploaded.
5. Employer B (gj-stg-cvtest-employer-b@example.com -> ie:seed-emp-mattinson-partnership): same CV URL 404, applicants page 404.
   Signed out: 401.
Sign-in route: staging is DRY_RUN, so no sign-in link mail exists (not in Gmail, not logged); the staging test employer
accounts were given a password (gj-pbkdf2-sha256, staging D1 only) and signed in through the real password form.
Files: playwright_store.log/.json, r2_bucket_and_rows.txt (the downloaded PDF is not kept in the repo: no CV files outside fixtures; its sha256 is above).
