# Operator approvals for switch day, Thu 3 Dec 2026 (given 2 Dec, in session)

1. Row 3b: promote commit B (live mail: MAIL_PROVIDER resend, DRY_RUN 0, LIVE_CONFIRM, list stream) before the flip. APPROVED.
2. Row 7: Pages custom domains, then the DNS flip of greenjobs.ie and greenjobs.co.uk (with 7c sending keys). APPROVED.
3. Operator's words: "yes to both, go ahead tomorrow without asking". Also: "there is no condition for no-go tomorrow,
   the migration is happening, it has been signed into a legal document" and "don't stop for anything".
4. No go/no-go gate on 3 Dec: a failed row is fixed forward (runbook §4).
5. Job alerts HELD until Keith replies "alerts: all" or "alerts: consented" (operator 2 Dec; Keith's 1 Dec email 4.1
   promises alerts start on his reply). How: row 7c puts ONLY `--only RESEND_API_KEY`; `RESEND_ALERTS_API_KEY` is NOT
   created until Keith replies. Without it the list stream is not live (src/mail.js:20 isLive needs the key;
   src/listmail/core.js:164 channelLive): alert and newsletter mail is recorded dry_run and held, never sent; applications
   and sign-in are unaffected (routes/apply.js:95 mailNotReady checks the transactional stream only). Production D1
   holds 60 active (consented) + 48 pending imported subscriptions (2 Dec).
6. Commit B = e0b9ffd (the staged, smoke-passed record staging_B.json). Branch tip 25e68d2 (LIST_MAIL_PROVIDER none)
   fails `check-config --golive` and is NOT promoted; promote `--sha e0b9ffd`.
7. No hard stop at row 6 (operator: "there is no condition for no-go tomorrow"): if a reconcile is still red at 12:15,
   the flip (row 7) goes ahead by 12:30 and the gap is fixed forward through 9b (panel 2 Dec, item 2). The Strategies
   `www` certificates expire 14:47 UTC regardless.
8. Row 9b's D1 export and reconciles moved into row9c after 17:00 (a D1 export blocks the live database).
