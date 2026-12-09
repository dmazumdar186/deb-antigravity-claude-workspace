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

# Round 2: signed-in apply with CV (2026-12-09 UTC)
- Digest window (07:00Z) re-checked: outside it; job live 19:16:22Z to 19:16:30Z (8 s).
- Sign-in by emailed link: link mail id 1a25c3b95369b73f (19:15:37Z), verify POST 303, account page shows signed-in state: PASS.
- Profile CV upload via UI: POST /ie/account/cv 303 at 19:16:20Z. D1 account_cvs for acct:82e50c7269bfc4c740f99e0f: 1 row (version 1, 597 bytes, pdf, origin upload, status current); R2 object accounts/acct:82e50c7269bfc4c740f99e0f/cv/v1-4lKFJ1m4p_Wc.pdf 597 bytes: PASS.
- Job 2 ie:gj:54ab5fea-b959-4e1a-af69-ea1a19ad1f03 created 201 at 19:16:22Z. Apply form while signed in (form NOT prefilled): POST /api/apply 201 at 19:16:30Z. Closed 200 at 19:16:30Z.
- Checks:
  1. applications.candidate_id NOT NULL: FAIL. Row ie:apply:9f8ccde2-fe7f-4507-8dc5-7ef57cf3186b has candidate_id NULL. By design: routes/apply.js never reads the session, candidate_id is only in the INSERT column list; no candidates row exists for the account (members live in accounts) and application_accounts has 0 rows for the account.
  2. R2 application CV cv/ie/2026/12/1b3213e3-eb38-4604-9765-1134aae28e59.pdf, 597 bytes: PASS.
  3. Employer mail id 1a25c3c635f03130 (19:16:30Z): labels INBOX, CATEGORY_UPDATES, not spam: PASS.
  4. /ie/account/applications 200 lists both applications (jobs 1 and 2, closed), matched by email: PASS.
  5. Profile page: "CV Stored: PDF, 1 KB, uploaded 2026-12-09" = 1 CV; D1 account_cvs rows = 1: count matches. The two application CVs are not shown on the profile (not copied there): PASS for profile CV, note.
- Public job URL: 200 at 19:17:07Z, 410 at 19:17:38Z: PASS.
- Left behind: closed job 2, application above, its R2 object, profile CV (R2 + D1 row), sign-in token/session rows.
