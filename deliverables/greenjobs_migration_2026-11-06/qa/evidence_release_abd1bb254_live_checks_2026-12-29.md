# Live checks: release abd1bb254 (uptime check false alarm, H42), 29 Dec 2026

The live uptime check asked this Worker itself for the two home pages, and its request for the static page carried the
loop-guard header back in through the front door, so the guard answered 503 while visitors got 200. This release drops
that header from the check's own request (2 files). Rollback target: `dd5415d194730da32056883e68d4f2636839efe2`.

Release CI 52543379179: success. Staging run 52546684822: success, 73 PASS, 0 SKIP, 0 FAIL. No backup was running at
the promotion. Promotion 52551619779: success; its own live smoke gave 59 PASS and 1 SKIP (`export_auth`, H14).
The staging case evidence counted 17 of 120 cases as FAIL in classes `failed` and `protection`; the workflow turned the
maintenance gate into a warning and the release-scope judge found no blocking problem. Whether earlier promotions had
the same warning was not checked.

## Live, both boards (all times UTC)
1. 15:32:28 `/api/health`: release `abd1bb2548aa543d13eeb4c3ce652dcbb2428792`. Same release again at 16:35.
2. Staff sign-in on greenjobs.ie and greenjobs.co.uk: PASS (code mails 1a2c26eb309b9fd8 and 1a2c278a2fc0f81b);
   `/api/admin/jobs` 200, session 200, second use of the code 400.
3. Staff console read-only check on both boards: PASS.
4. GRE-6, ConservationJobs: 22 job cards on the UK board, 15 on the Irish board, all 200.
5. Application with a CV on both boards: sent and received; test jobs closed again, their pages answer 410.
   Mails: 1a2c26ecfc321f9d, 1a2c26ed1d46e556 (employer), 1a2c26eda67d7042 (candidate, IE).
   The UK candidate's copy was not looked for (H33).
6. H42: the last failed home page checks are 15:20:54 on both boards, before the release. Reads at about 16:34 and 16:35
   show none after it, so a full hour passed without one. The last "down" mails are 15:00:55 and 15:00:56
   (1a2c2519c1ba7eca, 1a2c2519f8cfee3c); a search at about 16:30 found none after them.
7. A board that really fails still counts as down: 18 of 18 tests of the fix, 66 of 66 in the six related files.
