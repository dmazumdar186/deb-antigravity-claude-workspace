# Flow 20: row 8b re-queue of `dry_run` applications, dry runs, 2 Dec 2026 ~18:00 UTC

Verdict: **PASS** (behaves as designed: counts, then refuses while production cannot send).

## A. The runbook command verbatim (CUTOVER row 8b dry run)

`python3 $GJ/ops/requeue_dry_applications.py --since 2026-12-02T09:00:00Z` -> exit **2** (REFUSED, expected tonight).
Read-only: SELECT counts on the production D1 via wrangler (counts only; result `none`), GET `/api/health` on the www
hosts, `wrangler secret list` (names only). No UPDATE, no `--execute`. Every refusal line is the expected one on a
checkout that is A, not B: production `DRY_RUN '1'`, no `LIVE_CONFIRM`, `MAIL_PROVIDER 'none'`, www `/api/health`
unreadable (Strategies still serves the www hosts), `wrangler secret list` exit 1 (production Worker not deployed yet).

## B. Staging-gj replay (proves the selection finds real rows)

`python3 f20_stg.py <now-40h>` (session scratchpad): imports `ops/requeue_dry_applications.py` unchanged and calls its
`run()` with `execute=False`, only re-pointing its wrangler config at `--env staging-gj` / D1 `greenjobs-staging`.
Selection result `ie 4, uk 2`; an independent D1 query (`source='apply'`, `created_at >= since`, by status) gives
`ie dry_run 4, uk dry_run 2`: identical. Then the same 6 refusals (exit 2), the secret line now reading
"RESEND_API_KEY is not set" (staging-gj has no Resend key, by design). Nothing updated.

Not covered: `--execute` (needs B promoted + the Resend key: switch day), the cron mailing re-queued rows.

## Output (verbatim)

```
# A. runbook command
dry_run applications created 2026-12-02T09:00:00Z .. 2026-12-02T17:59:15Z: none
REFUSED: production DRY_RUN is '1', not "0" (commit B not checked out / not promoted)
REFUSED: production LIVE_CONFIRM is not "send-applications"
REFUSED: production MAIL_PROVIDER is 'none', not "resend"
REFUSED: https://www.greenjobs.ie/api/health unreadable (HTTPError)
REFUSED: https://www.greenjobs.co.uk/api/health unreadable (HTTPError)
REFUSED: `wrangler secret list` failed (exit 1)
EXIT=2
# B. staging-gj replay
SINCE=2026-12-01T01:59:33Z
dry_run applications created 2026-12-01T01:59:33Z .. 2026-12-02T17:59:33Z: ie 4, uk 2
REFUSED: production DRY_RUN is '1', not "0" (commit B not checked out / not promoted)
REFUSED: production LIVE_CONFIRM is not "send-applications"
REFUSED: production MAIL_PROVIDER is 'none', not "resend"
REFUSED: https://www.greenjobs.ie/api/health unreadable (HTTPError)
REFUSED: https://www.greenjobs.co.uk/api/health unreadable (HTTPError)
REFUSED: Worker secret RESEND_API_KEY is not set (put it: ops/resend_worker_keys.py --live --env production)
EXIT=2
{"success": true, "results": [{"site": "ie", "delivery_status": "dry_run", "n": 4}, {"site": "uk", "delivery_status": "dry_run", "n": 2}], "changes": 0}
```
