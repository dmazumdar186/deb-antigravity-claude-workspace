# GreenJobs handoff, Wed 2 Dec 2026 evening (switch Thu 3 Dec)

## Done tonight (all on main)
1. Keith plan email sent; Keith replied "AWS Yes" (AWS backup deferred until after the switch: qa/evidence/decision_aws_backup_2026-12-02.md).
2. Diana login reply SENT by the operator (red-team 4/4, sha 47869842a46c, outbound_2026-12-02/EMAIL_DIANA_LOGIN.txt). It commits us to: (a) reply in that thread once the new admin page is checked and ready; (b) an email when the morning catch-up copy (row 9b) is done.
**B3 SUPERSEDES B2 (operator 2 Dec night, after the staff console test and two independent audits): promote B3 `e26746cdd02a83f31a10a17c3126e4d630386561` (branch greenjobs/commit-b3-golive) = B2 + fixes for employer posting from the page (400 unknown_field), free Featured by employer edit, cross-posted jobs editing/closing only one site, relative UK View-live link, signed-out /employer/ JSON; plus the staging-gj Access vars (cf3b67a3, staging only). 416/416 tests, check-config --golive ok, staged staging-gj smoke PASS 52, staff console browser test PASS on both sites (post, edit, close, reopen, close from UK), R2 `release/staging_B3.json`. Fallback (panel round 2 R04): B2 `d6cde833` AS STAGED (`staging_B2.json`), employers' jobs posted by staff from the staff console; re-promoted with row 3b's command and `--sha d6cde833` (CUTOVER §2 "Fallback"). No B2 with posting off exists (check-config refuses it); rollback.sh from B3 lands on A, not B2. Evidence: qa/evidence/staff_console_staging_2026-12-02.md.**
3. SUPERSEDED by B3 e26746cd (note above; not an instruction): Commit B was B2 = d6cde833 (branch greenjobs/commit-b2-golive): e0b9ffd + STAFF_EMAILS adds keith@gaiatalent.com, accounts@gaiatalent.com. Staged staging-gj, smoke PASS, R2 release/staging_B2.json. Row 3b: promote --sha d6cde833 --staging-record staging_B2.json. 3 failures in tests/greenjobs_redesign/smoke/test_release_first_deploy.py are identical on e0b9ffd (they pin pre-flip dry mail values): fix after the switch.
4. Production Access policy = 5 staff emails. One-time PIN login method ADDED by the operator (was missing: only "Cloudflare"). Verified via API: ['onetimepin','cloudflare'].
5. Alerts GO at the switch, consented only (operator). Row 7 puts BOTH Resend keys; rows 8/15 check reconfirm mail = 0. Approvals item 5, facts F19 updated.
6. Pass 2b done by the other T-1 session (18:03-18:15 UTC): profiles delta imported; accounts gate exit 0 both sites (no exception needed), jobs+applications exit 0.
7. Coverage matrix qa/evidence/golive_flow_coverage_2026-12-02.md (21 flows). Closed tonight on staging (all PASS, evidence qa/evidence/golive_*_2026-12-02.md): legacy login redirects 32/32, RSS, newsletter 202, sector redirects dry run, re-queue dry run, robots, monitor+Telegram alert, changed-since assemble.
8. Red-team lens rule + brain lesson: no runbook clock times as client commitments.

## Still running when this session ended (check results FIRST)
1. UPDATE (worker report, 5074b41e): the real mail test did NOT send anything. It stopped safely: ops/resend_worker_keys.py only supports
   --env production, and staging-gj config forces dry run. Nothing was deployed, created or copied; staging-gj and production unchanged.
   It added a staging-only recipient guard MAIL_RECIPIENT_ALLOWLIST (src/mail.js; check-config refuses it set on production; tests pass;
   not in A/B2). Migrated-account sign-in test NOT run (same blocker). DECISION FOR THE OPERATOR: allow (a) `--env staging-gj` in the key
   script (one key, send.greenjobs.ie, staging Worker only) and (b) a temporary staging-gj live-mail window with the allow-list on.
   OPERATOR DECISION (2 Dec ~19:40 UTC): "(a), first real mail at row 12", read as NO staging live-mail window; the first real mail is runbook row 12 on 3 Dec.
   Verified live 2 Dec evening: both staging-gj Workers MAIL_PROVIDER none, LIST_MAIL_PROVIDER none, DRY_RUN 1, no Resend secret; staging D1 has 1 synthetic example.com account, 0 migrated.
   If yes: real sign-in link + application mail to the operator's two addresses, then migrated candidate/employer copies (emails
   rewritten to the operator's), then revert. If no: first real-mail proof is runbook row 12 (10:45) tomorrow.
   (Original note follows.) Real mail test on staging (operator said "mail test yes"; recipients ONLY debanjan@prodcraft.fyi, debolshop@gmail.com) + migrated candidate/employer sign-in-link test. Evidence: qa/evidence/mail_live_staging_2026-12-02.json. SAFETY CHECK FIRST: staging-gj must be back to MAIL_PROVIDER "none", DRY_RUN "1", the staging Resend key deleted, and any copied migrated accounts removed from staging-gj D1. If not, revert it before anything else.
2. UPDATE (rehearsal done, 21740583, qa/evidence/staging_rehearsal_2026-12-02.json): staff console behind staging Access PASS; the
   operator signed in with the PIN at 18:13 and posted 'GJ staging test' to both boards, live and public, IE title edited; CLOSE/410 NOT
   yet seen (close both test jobs). Boards PASS (132 IE / 77 UK); logos 209/209 shown, 0 broken (static /assets/logos/, letter tile
   fallback; production logo coverage not checked: prod D1 read refused). Apply PASS (dry_run rows). Sign-in forms PASS (token rows).
   Employer console BLOCKED on staging (needs real mail or a service token). Staging smoke of cf3b67a3 exit 1 only from the operator's
   test jobs (stats_parity) and one transient; re-run after closing the test jobs. Screenshots NOT reviewed.
   (Original note follows.) Staging rehearsal (logos >=50 jobs, apply with PDF, sign-in forms, employer console). Evidence: qa/evidence/staging_rehearsal_2026-12-02.json. Staging-gj has a staging-only Access app (One-time PIN, debanjan@prodcraft.fyi) on /admin and /api/admin.
3. Operator's Claude-in-Chrome staff console test on https://greenjobs-gj-stg-ie.pages.dev/admin/ (operator signed in with the PIN; Chrome posts/edits/closes "GJ staging test" on both boards). When the operator pastes the report, verify each step in staging-gj D1 (job created both sites, title edited, closed -> 410).

## Tomorrow (Thu 3 Dec, UTC = Irish time)
Runbook §2 from row 1 (CUTOVER_RUNBOOK.md). Session setup per STATUS_2026-12-02.md D. Hard stop 14:00 (self-imposed; the 14:47 certificate time is unverified, panel F06).
