UPDATE accounts SET email_norm='test@greenjobs.co.uk', updated_at='2026-12-03T11:00:06Z' WHERE id='acct:4fd84945cebf5502234875b0' AND email_norm='debanjan@prodcraft.fyi';
UPDATE accounts SET email_norm='jobboard@strategies.co.uk', updated_at='2026-12-03T11:00:06Z' WHERE id='acct:5ae4809dda56e41098ff8612' AND email_norm='debanjan+gjimpemp@prodcraft.fyi';
UPDATE employer_accounts SET status='active', updated_at='2026-12-03T11:00:06Z' WHERE email_norm='jobboard@strategies.co.uk' AND employer_id IN ('ie:strat:18037','uk:strat:8685');
UPDATE employer_accounts SET status='disabled', updated_at='2026-12-03T11:00:06Z' WHERE email_norm='debanjan+gjimpemp@prodcraft.fyi';
UPDATE account_recoveries SET status='cancelled', updated_at='2026-12-03T11:00:06Z' WHERE id IN ('rcv:c93c5f26-3283-48cb-ae87-57ecfd530536','rcv:12627343-c17e-4bce-9861-440322a29136') AND status='pending';
