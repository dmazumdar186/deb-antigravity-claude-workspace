# Live apply with CV on www.greenjobs.ie, 2026-12-09 (UTC)

## Step 0 Safety (code read): PASS with condition
- Job create/close sends nothing. The only path that mails real people about a job is the list-mail daily digest (alerts.js digests(), cron every minute, opens LIST_DIGEST_HOUR_UTC=7, matches only jobs LIVE at that moment, subscribers with a matching query). Test job was live 19:11:30Z to 19:12:47Z (77 s) and closed long before 07:00Z; expiry reminders need employer_mail_prefs (new employer has none). Feeds/sitemap are pull-only.
- Operator-visible: leaving a test job live past 07:00Z would mail matching alert subscribers.

## Step 1 Staff sign-in and test job: PASS
- Access PIN on www.greenjobs.ie requested 19:10:22Z, PIN mail id 1a25c36d3e0aab0b; /api/admin/jobs 200.
- POST /api/admin/jobs 201 at 19:11:30Z: job id ie:gj:94b478d3-507f-42b5-8a0f-ba7ed77b8a1a, apply_email <email> (+gjtest), closing 2026-12-10, status live. Employer row "GreenJobs internal test" created (new).

## Step 2 Candidate apply through the real UI: PARTIAL
- Candidate <email> (+gjcand1209) created via "Create an account"; verify mail id 1a25c383f176707b (19:11:58Z).
- Apply form on job page submitted with a synthetic 597-byte one-page PDF: POST /api/apply 201 {"status":"received","delivery":"queued"} at 19:12:24Z.
- DEFECT in my sequence: the application was submitted as a GUEST (before pressing "Finish registering"); account was finished afterwards (19:13:01Z, account page 200, "Signed in as" candidate). Dedupe (one application per person per job) prevented a signed-in repeat.

## Step 3 Verification
- D1 applications row: PASS. id ie:apply:6f8c69a0-b5b9-48f9-830b-9c6d8e1cf7be, source apply, delivery_status sent, routed_to <email>, submitted_at 2026-12-09T19:12:23Z, candidate_id NULL (guest).
- R2 CV object: PASS. key cv/ie/2026/12/fe79c1ef-af0d-417e-a6f2-bd83b1e2f56d.pdf, 597 bytes, starts %PDF-.
- Employer-notification mail: PASS. Gmail id 1a25c38a65adf1bd, to <email> (+gjtest), 19:12:25Z, labels INBOX, CATEGORY_UPDATES, UNREAD (not SPAM).
- Candidate-confirmation mail: FAIL / does not exist. No mail to +gjcand1209 after the apply (Gmail search in:anywhere, 1 h); routes/apply.js and mail.js contain no candidate confirmation. Only the account-verify mail 1a25c383f176707b exists. The on-page text "it is on its way to the advertiser" is the only confirmation.
- Application visible to candidate: PASS on /ie/account/applications (200, lists the job as closed, applied 2026-12-09), linked by email although candidate_id is NULL. Profile page shows "CV: No CV stored": the application CV is not copied to the profile.

## Step 4 Removal: PASS
- POST /api/admin/jobs/{id}/close 200 at 19:12:48Z (status closed, version 2; D1 status closed).
- Public job URL: 200 until 19:14:09Z (edge cache), 410 at 19:14:50Z.

## Left behind
- Closed job ie:gj:94b478d3-507f-42b5-8a0f-ba7ed77b8a1a, employer row "GreenJobs internal test", application ie:apply:6f8c69a0-b5b9-48f9-830b-9c6d8e1cf7be, R2 CV object above, candidate account (+gjcand1209), audit rows. No config, DNS, Access or token change.
