# GreenJobs handoff, Fri 4 Dec 2026 evening (supersedes HANDOFF_2026-12-04_morning.md)
Read ONLY these, in order, on branch greenjobs/cv-storage-fix (git fetch origin greenjobs/cv-storage-fix; read via git show):
1. deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md  (every open item, priority, done-criteria, honesty log)
2. deliverables/greenjobs_migration_2026-11-06/qa/OPERATOR_TEST_REQUIREMENTS.md (on origin/claude/modest-ride-cle439)
3. deliverables/greenjobs_migration_2026-11-06/qa/OPERATOR_DECISIONS_2026-12-04.md
Section 0 operating protocol of HANDOFF_2026-12-04_morning.md still applies (on origin/claude/wonderful-dirac-f887yk).
Live: release line 8c2112cd, Worker cfb532f5. Rollback: GREENJOBS_RELEASE_TARGET=production bash execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh --record .tmp/greenjobs_release/production/deploy_record.json --execute (the .tmp record is container-local; evidence copies in evidence/b541_cv_release/).
Next, in order: A1 (CV export import, deadline ~10 Dec), C2-C5 (prod-like staging, CI gate, daily live E2E), B1-B3/B5 (run the matrix, migrated sign-ins), A2-A4 (editor + CV paths), then the rest by priority.
