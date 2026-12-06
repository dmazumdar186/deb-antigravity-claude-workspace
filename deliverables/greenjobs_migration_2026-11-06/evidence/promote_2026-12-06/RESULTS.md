# Promote a8f794d4 to production, 6 Dec 2026 (operator approved, staging admin write flow skipped)

1. Staging (staging-gj, GreenJobs account): deployed a8f794d4; smoke full_no_access PASS (51 pass, write_flow SKIP), `staging_smoke.json`.
2. Promote 16:22Z: rc 0, prod read-only smoke PASS (39), `prod_smoke.json`, `deploy_record.json`. Worker 84ee9375; previous cfb532f5.
3. Post-release real staff sign-in (IE + UK, email code): sign-in PASS, but GET /api/admin/jobs = 500 on both (`staff_signin_ie.json`, `staff_signin_uk.json`). P0: staff admin broken.
4. Rolled back 16:26Z (`release.py rollback --execute`): Worker cfb532f5 and previous Pages deployments. D1 not restored (no migrations applied).
5. After rollback: staff sign-in IE PASS and /api/admin/jobs = 200 (`staff_signin_ie_after_rollback.json`).
6. Gap: neither smoke caught it (staging skips the admin flow without Access; prod smoke is read-only). Root cause under investigation.
