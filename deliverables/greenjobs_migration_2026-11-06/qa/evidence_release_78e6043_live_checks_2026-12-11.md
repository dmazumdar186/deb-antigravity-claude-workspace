# Release 78e6043 post-release live checks, 11 Dec 2026

Released to production 11 Dec 08:53 UTC (build ids 78e6043442f9-20261211T085352Z-ie / -uk; previous ddfad5a9). Gate: the operator's one-time waiver for the journey count only (record commit 6049253; expires 2026-12-11T22:59Z; not to be used again). All times UTC. No names, addresses or codes in this file.

## Task 0 Before the promote: PASS (code, staging)
- Full suite on 78e6043: all green. CI greenjobs-ci on 78e6043: success.
- Staging (staging-gj) run 1: FAIL, 15 checks, HTTP 522. Cause: the Worker's own fetch to its public host was not allowed to leave the zone on the test site. Fix: compatibility flag `global_fetch_strictly_public` on the four staging environments only (commit 78e6043). This is a staging-vs-production difference (tracker H13).
- Staging run 2 on 78e6043: full smoke PASS, 0 FAIL, 0 SKIP; counters equal /api/stats (IE 156 = 156, UK 84 = 84).

## Task 1 Promote: PASS with 1 skipped check (live)
- PROMOTE OK, no rollback, spend 0.00.
- Production read-only smoke: 39 PASS, 0 FAIL, 1 SKIP (`export_auth`: no production build token in the session). The skipped check is NOT proven on production (tracker H14).

## Task 2 Live counters: PASS (live)
- IE: /api/stats 143 = page title and description on /ie/ and /ie/jobs/.
- UK: /api/stats 152 = page title and description on /uk/ and /uk/jobs/.

## Task 3 Staff sign-in on IE and UK at the same moment: PASS (live)
- One-time codes requested for both hosts at 08:56:57; code mails 1a26451fb6b34599 and 1a26451fde583f25 in the operator inbox.
- Both hosts reached /admin/; /api/admin/jobs returned 200 on both.

## Task 4 Real application with a CV: PASS (live)
- Staff sign-in 09:00:12 (code mail 1a26454eefda3064). One internal test job created and cross-posted to both boards: 201 at 09:01:51 (id ending 22510d8de244, employer "GreenJobs internal test").
- IE: job page 200, application with a synthetic PDF CV accepted (201), page showed "Application received. Thank you: it is on its way to the advertiser." at 09:01:57.
- UK: same, 201 and the same text at 09:02:03.
- Test job closed on both boards (200, 09:02:04); public API for it returned 410 on both at 09:02:05.
- Mail in inbox: thread 1a26456882b7d0a6, messages 1a26456882b7d0a6 (09:01:58) and 1a264569ee31ed91 (09:02:04), both in the inbox of the operator's test alias, not in spam.
- Not checked: the application rows and CV objects directly in the database and file store; whether the CV is attached to the notification mail.
- Left in production (tracker H16): 1 closed test job on each board, 2 application rows, 2 synthetic CV files, audit rows, 2 notification mails.

## Standing instructions recorded this day (operator, 11 Dec)
- Test mail is sent to and read from the operator's two own inboxes only. No test mail to client staff. The staff sign-in list stays the same on the test site and production.
