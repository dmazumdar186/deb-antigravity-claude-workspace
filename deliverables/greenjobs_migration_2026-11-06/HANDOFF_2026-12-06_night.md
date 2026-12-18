# GreenJobs: resume 10:00 CET Mon 7 Dec (handoff written 6 Dec ~20:35 CET, session_01MJWNLkzQErLykKmrVYinWz)
Work hours: 10:00-21:00 CET only (STANDING rule 0).
## State (checked 6 Dec 20:27 CET)
- PRODUCTION = ee0d4d6 (operator approved "approve promote of ee0d4d6" ~20:24). Build txt ee0d4d67df03-20261206T192519Z on IE+UK.
  Read-only prod smoke PASS with 1 SKIP: export_auth (GREENJOBS_SMOKE_BUILD_TOKEN for prod unknown; probing env tokens was refused by the
  classifier [Unauthorized Access] - find the mapping in docs/ENVIRONMENTS.md / release records, do not guess-probe).
  Rollback: GREENJOBS_RELEASE_TARGET=production python3 execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py rollback --env production --record .tmp/greenjobs_release/production/deploy_record.json --execute (record is container-local in THIS session's container).
- Staging-gj at ee0d4d6: FULL smoke 67 PASS / 0 SKIP / 0 FAIL (mail dry_run). CI greenjobs-ci run 47689808133 success on ee0d4d6.
- Staging smoke token: Service Auth policy b8bb8e8f on Access app e41ed8c2 (added by operator via Claude in Chrome 19:55). Secret only in this container .tmp/greenjobs_smoke/; a new container must rotate it (rotate via API worked here; refused in the child's container).
## Post-release checks NOT complete (STANDING rule 3)
1. Staff consoles IE+UK at the same moment: operator given a Claude in Chrome prompt (sign in as debanjan@prodcraft.fyi via email code, reload both x3, /api/admin/jobs). DONE 20:31-20:32 CET (operator's Claude in Chrome, live): IE+UK signed in as debanjan@prodcraft.fyi, 3 paired reloads 0-6 ms apart, lists loaded every time ('1-50 of 107' IE, '1-50 of 84' UK), no error text; /api/admin/jobs JSON 50 jobs, total 19,499 IE / 53,678 UK. PASS.
   Follow-up (P3, verify): console header count (107/84) vs API unfiltered total (19,499/53,678 = all jobs incl. closed; same as prod counts used for the staging seed). Board live = 106/81. Confirm the console's default filter explains 107 vs 106 and 84 vs 81.
2. Real apply with CV + inbox: NOT RUN. Only QA job uk:gj:35072729-… is closed; reopen needs employer sign-in link (3/hour) + restore.sql D1 write; worker stopped (no verified D1 write path). Fix: keep a permanent, unlisted QA job (or a staging-proof path) so the post-release apply needs no reopen. Evidence of the 6 Dec 11:05Z run: evidence/apply_cv_live_2026-12-06/RESULTS.md.
## Also open
- A1: 13,484 files in 5104.zip; R2 cv_inbox/uk/_unmatched 5,348 (5,286 unique) at 20:05 CET; re-run with sha skip (c4dc2d5a) in session_01MJWNLkM9dHSXPCgP2Keeej until 20:55; resume command in that session's message; zip mostly IE -> re-prefix plan (child session_01MJWNLjP5SFXSHLu1LJLApE, cv_inbox_site_classify.py). Second site link missing (ask Keith, redteam).
- MASTER_OPEN_ITEMS F1 done/F15; PRIORITY_MATRIX + §9.4 drafts in child session.
