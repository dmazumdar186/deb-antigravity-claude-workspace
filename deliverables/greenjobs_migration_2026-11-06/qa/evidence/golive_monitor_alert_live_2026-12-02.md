# Flows 16 + 17: failed-delivery alert through the go-live monitor to Telegram, live on staging-gj, 2 Dec 2026 ~18:00 UTC

Verdict: **PASS**. One synthetic `failed` application row on the staging-gj D1 made `ops/go_live_monitor.py` raise
`failed_deliveries: alert (1)`; with `--send` the line went through `ops/telegram_alert.py` and the run reports
`"delivered": true` (telegram_alert exit 0 = Telegram Bot API accepted the message for the operator's chat). The
seeded row was then deleted; the D1 is back to its prior counts. This is the PRE-MON forced-failure alert of
`handover/RUNBOOK.md` §2.1 item 2 (at 2026-12-02T18:01:53Z).

Steps (D1 HTTP query API, staging-gj D1 `0fdfac64-cd0f-47f0-b59e-9ada16d6ec21` only; no member data):
1. Before: applications 9, failed 0.
2. Seed: one row `id='drill-failed-2026-12-02'`, site ie, source apply, job `ie:gaia:9097` (staging seed job),
   applicant "Monitor drill (synthetic)", `monitor-drill@example.com`, `delivery_status='failed'`, `created_at` = now-3 d
   (outside the cron's 48 h retry window, so the staging retry cron never touched it), `updated_at` = now. changes 1.
3. `GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID=<GreenJobs account> python3 $GJ/ops/go_live_monitor.py --d1-id 0fdfac64-... --state-dir <scratch>`
   -> exit 1, `would send: GreenJobs monitor ALERT: failed_deliveries: 1 failed application deliveries in the last 2 h`.
4. Same with `--send` -> exit 1 (alert), `"send": true, "delivered": true`. One Telegram line (dedupe state in scratch).
5. Cleanup: `DELETE ... WHERE id='drill-failed-2026-12-02' AND applicant_email='monitor-drill@example.com'` -> changes 1;
   after: applications 9, failed 0; audit_log rows for that id 0.

State dir was a scratch folder, so the production monitor state (`.tmp/greenjobs_guard`) is untouched.
`cert_expiry` shows `note` (known failure until 3 Dec 15:00 UTC; TLS is intercepted in this sandbox, crt.sh flaky):
unrelated to this test.

Not covered: the Worker's own retry turning a real `failed` into `sent` (needs live mail); the Worker alert-email path
(`OPS_ALERT_EMAIL`, live mail only); the operator reading the line on the phone (Bot API acceptance is the proof here).

## Doc contradiction resolved (doc edit only)

`handover/RUNBOOK.md` §2 and §2.1 said the Worker uptime cron stays off (`UPTIME_ENABLED = "0"`) and production
`OPS_ALERT_EMAIL` stays empty. Production config says otherwise, proved from the built bundle: the production Worker
dry-run build (`--env production`, nothing uploaded, exit 0) lists `env.UPTIME_ENABLED ("1")`, `env.OPS_ALERT_EMAIL`
(set, the operator inbox) and `env.ROBOTS_INDEX ("1")`; `wrangler.toml` `[env.production.triggers]` `crons = ["* * * * *"]`.
The RUNBOOK now matches the config (§2 bullet + table row, §2.1 heading and items 1 and 3, §5 "Who is paged").
Left open (code, not doc): `ops/acceptance_check.py` PRE-MON still FAILs when production sets `OPS_ALERT_EMAIL`.

## Output (verbatim, counts only)

```
seed at 2026-12-02T17:59:57Z (created_at 2026-11-29T17:59:57Z: outside the cron's 48 h retry window, so the staging cron never retries it)
{"success": true, "results": [], "changes": 1}
{"success": true, "results": [{"n": 1}], "changes": 0}
--- run 1: no --send
cloudflare token source: GREENJOBS_CF_TOKEN
would send: GreenJobs monitor ALERT: failed_deliveries: 1 failed application deliveries in the last 2 h
{
 "at": "2026-12-02T18:00:04Z",
 "checks": {
  "failed_deliveries": {
   "status": "alert",
   "count": 1,
   "message": "1 failed application deliveries in the last 2 h"
  },
  "dry_run_after_switch": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "mail_caps": {
   "status": "ok",
   "count": 0,
   "suppression_total": 0,
   "suppression_growth": null,
   "message": "0 daily_cap delivery failures in the last 2 h; mail_suppression 0 rows (first run, baseline taken; alert at +5)"
  },
  "cert_expiry": {
   "status": "note",
   "count": 1,
   "message": "5 hosts; min 0 d left; graded from CT log: www.greenjobs.ie; under 21 d: www.greenjobs.ie (CT log) 0 d; unreachable: greenjobs.ie (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh HTTP 502), greenjobs.co.uk (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh failed: TimeoutError), www.greenjobs.co.uk (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh failed: TimeoutError), mail.greenjobs.ie (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: no matching certificate in the CT log) (known failure, downgraded)"
  },
  "no_applications": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "signin_links": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "cf_token_expiry": {
   "status": "ok",
   "count": 0,
   "message": "Cloudflare API token has no expiry date"
  }
 },
 "alerts": 1,
 "heartbeat": "not_due",
 "send": false,
 "delivered": null,
 "state": "local",
 "state_saved": true
}
EXIT=1
--- run 2: --send
cloudflare token source: GREENJOBS_CF_TOKEN
{
 "at": "2026-12-02T18:01:53Z",
 "checks": {
  "failed_deliveries": {
   "status": "alert",
   "count": 1,
   "message": "1 failed application deliveries in the last 2 h"
  },
  "dry_run_after_switch": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "mail_caps": {
   "status": "ok",
   "count": 0,
   "suppression_total": 0,
   "suppression_growth": 0,
   "message": "0 daily_cap delivery failures in the last 2 h; mail_suppression 0 rows (+0 since last run; alert at +5)"
  },
  "cert_expiry": {
   "status": "note",
   "count": 1,
   "message": "5 hosts; min 0 d left; graded from CT log: www.greenjobs.ie; under 21 d: www.greenjobs.ie (CT log) 0 d; unreachable: greenjobs.ie (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh HTTP 502), greenjobs.co.uk (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh HTTP 502), www.greenjobs.co.uk (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh HTTP 502), mail.greenjobs.ie (TLS intercepted (issuer 'Anthropic' is not a public CA); CT log: crt.sh HTTP 502) (known failure, downgraded)"
  },
  "no_applications": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "signin_links": {
   "status": "ok",
   "count": 0,
   "message": "before the live switch (2026-12-03T09:00:00Z): not checked"
  },
  "cf_token_expiry": {
   "status": "ok",
   "count": 0,
   "message": "Cloudflare API token has no expiry date"
  }
 },
 "alerts": 1,
 "heartbeat": "covered_by_alert",
 "send": true,
 "delivered": true,
 "state": "local",
 "state_saved": true
}
EXIT=1
--- cleanup
{"success": true, "results": [], "changes": 1}
{"success": true, "results": [{"n": 9, "failed": 0}], "changes": 0}
{"success": true, "results": [{"n": 0}], "changes": 0}
```
