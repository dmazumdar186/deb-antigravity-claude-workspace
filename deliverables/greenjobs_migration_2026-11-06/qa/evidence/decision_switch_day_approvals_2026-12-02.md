# Operator approvals for switch day, Thu 3 Dec 2026 (given 2 Dec, in session)

1. Row 3b: promote commit B (live mail: MAIL_PROVIDER resend, DRY_RUN 0, LIVE_CONFIRM, list stream) before the flip. APPROVED.
2. Row 7: Pages custom domains, then the DNS flip of greenjobs.ie and greenjobs.co.uk (with 7c sending keys). APPROVED.
3. Operator's words: "yes to both, go ahead tomorrow without asking". Also: "there is no condition for no-go tomorrow,
   the migration is happening, it has been signed into a legal document" and "don't stop for anything".
4. No go/no-go gate on 3 Dec: a failed row is fixed forward (runbook §4).
5. Job alerts: GO at the switch (operator 2 Dec evening: "regarding the alerts, you have my go, let us not wait on Keith").
   Row 7 puts BOTH sending keys (`--only RESEND_API_KEY`, then `--only RESEND_ALERTS_API_KEY`). Audience = consented only:
   active subscriptions (60 on 2 Dec) get alerts; the 48 pending imported ones get nothing, because ALERT_RECONFIRM_ENABLED
   stays "0" in commit B (src/listmail/alerts.js:320). Keith and Diana are told in the login reply (Keith on Cc).
   Superseded: "HELD until Keith replies" (2 Dec afternoon).
6. Commit B = B2 `d6cde833` (branch greenjobs/commit-b2-golive) = e0b9ffd + production STAFF_EMAILS adds
   keith@gaiatalent.com and accounts@gaiatalent.com (operator 2 Dec evening). check-config --golive ok; staged on staging-gj,
   smoke PASS, record R2 greenjobs-backups/release/staging_B2.json (sha256 f89c1e7f...). Promote `--sha d6cde833` with
   `--staging-record .tmp/greenjobs_release/staging_B2.json`. Not promoted: e0b9ffd (superseded) and 25e68d2 (fails --golive).
   Suite: 3 failures in tests/greenjobs_redesign/smoke/test_release_first_deploy.py, identical on e0b9ffd (they pin the
   pre-flip dry mail values); B2 adds none.
7. No hard stop at row 6 (operator: "there is no condition for no-go tomorrow"): if a reconcile is still red at 12:15,
   the flip (row 7) goes ahead by 12:30 and the gap is fixed forward through 9b (panel 2 Dec, item 2). Hard stop 14:00 UTC
   regardless (the earlier 14:47 certificate time is unverified, panel F06).
8. Row 9b's D1 export and reconciles moved into row9c after 17:00 (a D1 export blocks the live database).
