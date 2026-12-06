# GreenJobs LIVE apply-with-CV end to end (6 Dec 2026, operator-approved reopen of one ZZ Test job)

Job: uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c "ZZ TEST – please ignore", employer "ZZ Test – GreenJobs QA" (uk:gj:a1414caa-...), apply_mode email, apply_email debanjan@prodcraft.fyi (routes there only; APPLY_ROUTING default not used because apply_email is set).
Candidate: debanjan+gjqa1206@prodcraft.fyi ("GJ QA Tester"), fresh Playwright context. CV: GreenJobs_QA_test_CV.pdf (595 B, text "GreenJobs QA test CV").

| # | Step | Result | Evidence |
|---|---|---|---|
| 1a | Before state recorded | PASS | job_before.json (11:04:33Z): closed, closing_at 2026-12-05T23:59:59Z, closed_at 2026-12-04T17:07:39Z, updated_at 2026-12-04T17:07:39Z, version 2 |
| 1b | Reopen the product way (employer dashboard API as ZZ Test, emailed link Gmail msg 1a24b0728aa602e6 11:04:47Z) | PASS | PUT /api/employer/jobs/:id {version 2, status live, closing 2026-12-08} 200 -> version 3, 11:05:07Z (apply_cv_live.json reopen_put) |
| 2a | Job page + apply form | PASS | /uk/jobs/gj-35072729-.../ 200, form present, 11:05:08Z |
| 2b | Submit WITHOUT CV refused | PASS | browser: cv input valueMissing, no POST sent; with `required` stripped the page script still blocks ("Please attach your CV (PDF or Word, up to 5 MB).", 0 POSTs); server: direct multipart POST /api/apply without cv -> 400 cv_required (no_cv_server_curl.txt) |
| 2c | Submit WITH CV | PASS | POST /api/apply 201 {"status":"received","delivery":"queued"} 11:05:14.6Z -> 11:05:16.0Z (1.4 s) |
| 3a | D1 application row | PASS | uk:apply:98c859b1-dda5-4d68-9b12-544595cbacd7, delivery_status sent, routed_to debanjan@prodcraft.fyi, cv_key cv/uk/2026/12/57eb0bd5-b3b9-4342-9229-8bc738c73d07.pdf, submitted 11:05:14Z |
| 3b | R2 object exists (metadata only) | PASS | greenjobs-cvs list by prefix: key above, 595 B (= uploaded file), application/pdf, last_modified 11:05:15.761Z |
| 3c | Employer notification with CV attached | PASS | Gmail msg 1a24b079f14381d5, 11:05:16Z (about 2 s after submit), to debanjan@prodcraft.fyi only, subject "Application: ZZ TEST – please ignore - GJ QA Tester", attachment cv.pdf application/pdf, body names application id |
| 3d | Candidate confirmation email | NONE ARRIVED (matches B8: none exists) | Gmail search to:debanjan+gjqa1206@prodcraft.fyi / greenjobs senders newer_than:1h: only the employer mail |
| 3e | Employer dashboard shows the application | PASS | /api/employer/jobs/:id/applications 200, 2 apps, test app found with files [{n:0, kind cv, name cv.pdf, application/pdf, available true}]; /employer/applications/?job=... 200 shows the candidate |
| 3f | CV download from dashboard | PASS | second employer sign-in (Gmail msg 1a24b1190319c90e 11:16:09Z): GET /api/employer/applications/:id/files/0 200, application/pdf, Content-Disposition attachment; filename="cv.pdf", 595 B (cv_download_check.json). First try used files/1 -> 404: script bug (index is 0 as listed), not a site defect |
| 4 | Close and restore exact before state | PASS | POST /api/employer/jobs/:id/close 200 (version 4, 11:05:21Z); then restore.sql (one guarded UPDATE: closing_at, closed_at, updated_at, version back to before); job_after.json identical to job_before.json (diff empty). job_facets row untouched (updated_at 2026-12-04T17:04:24Z before and after) |

Left in place (awaiting operator's word on test-data deletion): application uk:apply:98c859b1-..., its R2 CV object, audit_log rows of the reopen/close.

Observations (not P0):
1. P2: the UK application notification is sent From no-reply@send.greenjobs.ie (UK sign-in links come from send.greenjobs.co.uk). Brand mismatch for UK employers; check the mailer's from-address selection for application mail.
2. Info: dashboard file listing reports bytes null for the R2-stored CV.
3. Info: the employer sign-in link cap (3 per address per hour) delayed the recheck of 3f.

No codes or link tokens are recorded in these files beyond what the evidence needs (none). Scripts: apply_cv_live.mjs, cv_download_check.mjs.
P0 findings: none.
- The 595-byte synthetic test CV is not committed (repo CV guard); regenerate any one-page PDF to rerun.
