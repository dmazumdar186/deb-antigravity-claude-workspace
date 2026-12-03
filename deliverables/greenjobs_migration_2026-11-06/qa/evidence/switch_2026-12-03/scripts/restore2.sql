-- Email addresses redacted 3 Dec 2026 (PII scanner); the statements as run are in this file's git history (commit ae043deb).
UPDATE accounts SET email_norm='<email-redacted>', last_sign_in_at=NULL, updated_at='2026-12-03T12:10:03Z' WHERE id='acct:4fd84945cebf5502234875b0' AND email_norm='<email-redacted>';
UPDATE accounts SET email_norm='<email-redacted>', last_sign_in_at=NULL, updated_at='2026-12-03T12:10:03Z' WHERE id='acct:c682301ef3b33f66cebd9755' AND email_norm='<email-redacted>';
UPDATE accounts SET last_sign_in_at=NULL, updated_at='2026-12-03T12:10:03Z' WHERE id='acct:5ae4809dda56e41098ff8612' AND last_sign_in_at='2026-12-03T10:49:13Z';
UPDATE employer_accounts SET status='active', updated_at='2026-12-03T12:10:03Z' WHERE email_norm='<email-redacted>' AND employer_id='ie:strat:18184';
UPDATE employer_accounts SET status='disabled', updated_at='2026-12-03T12:10:03Z' WHERE email_norm='<email-redacted>';
UPDATE employer_entitlements SET job_credits=job_credits+2, updated_at='2026-12-03T12:10:03Z' WHERE employer_id='ie:strat:18184' AND job_credits=998;
UPDATE employer_entitlements SET job_credits=job_credits+1, updated_at='2026-12-03T12:10:03Z' WHERE employer_id='ie:strat:18037' AND job_credits=8995;
INSERT INTO employer_entitlement_ledger (employer_id, kind, ref, delta, actor, created_at) VALUES ('ie:strat:18184','job_credit','ie:gj:bcdc518c-f33a-49e4-ba92-c3e235ed5e5c:test-restore',1,'ops-restore:golive-test','2026-12-03T12:10:03Z'), ('ie:strat:18184','job_credit','ie:gj:962a1781-ad47-405c-b3ce-f4ba1e266766:test-restore',1,'ops-restore:golive-test','2026-12-03T12:10:03Z'), ('ie:strat:18037','job_credit','ie:gj:8fd650c5-56c6-4d14-aa52-cf522eee925f:test-restore',1,'ops-restore:golive-test','2026-12-03T12:10:03Z');
