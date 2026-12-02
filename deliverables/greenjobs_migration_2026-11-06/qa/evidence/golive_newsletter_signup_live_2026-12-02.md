# Flow 10: newsletter sign-up (double opt-in), live on staging-gj, 2 Dec 2026 ~17:58 UTC

Verdict: **PASS**. `POST /api/newsletter?site={ie,uk}` with the board Origin answers `202 {"ok":true,"next":"check_email"}`
on both the Worker host and the board host (pages.dev proxy), both boards. Refusals hold: foreign Origin -> 403,
no consent -> 400 `consent_required`. D1 (staging-gj `greenjobs-staging`): the synthetic address converges on ONE
`pending` row per site (2 POSTs each), and the confirmation mail is ledgered `dry_run` (one `nl_confirm` row per
site): nothing left the Worker. Mail settings unchanged: staging-gj `DRY_RUN = "1"`, `MAIL_PROVIDER = "none"`,
`LIST_MAIL_PROVIDER = "none"`. Spend 0.00.

Synthetic address: `smoke-newsletter@example.com` (reserved domain, no member data). The 2 pending rows are left in
place on purpose (like the smoke's `smoke-alerts@example.com`): re-runs converge on them (upsert on site+email).

Commands:
1. `curl -s -X POST -H "Origin: https://greenjobs-gj-stg-<ed>.pages.dev" -H 'Content-Type: application/json'
   --data '{"email":"smoke-newsletter@example.com","consent":true,"website":""}' <base>/api/newsletter?site=<ed>`
2. D1 HTTP query API (staging-gj D1 id `0fdfac64-...`, SELECT only): counts by site/status on
   `newsletter_subscribers` and `list_mail_ledger` (kind `nl_confirm`) for that address.

Not covered: the confirm click (needs the signed link from a mail; DRY_RUN), staff compose/queue (`/admin/newsletter`
behind Access), any live send.

## Output (verbatim)

```
POST https://greenjobs-platform-staging.greenjobs.workers.dev/api/newsletter?site=ie Origin=https://greenjobs-gj-stg-ie.pages.dev -> {"ok":true,"next":"check_email"} HTTP 202
POST https://greenjobs-gj-stg-ie.pages.dev/api/newsletter?site=ie Origin=https://greenjobs-gj-stg-ie.pages.dev -> {"ok":true,"next":"check_email"} HTTP 202
refusal: foreign Origin -> HTTP 403
refusal: no consent -> {"error":"consent_required"} HTTP 400
POST https://greenjobs-platform-staging-uk.greenjobs.workers.dev/api/newsletter?site=uk Origin=https://greenjobs-gj-stg-uk.pages.dev -> {"ok":true,"next":"check_email"} HTTP 202
POST https://greenjobs-gj-stg-uk.pages.dev/api/newsletter?site=uk Origin=https://greenjobs-gj-stg-uk.pages.dev -> {"ok":true,"next":"check_email"} HTTP 202
refusal: foreign Origin -> HTTP 403
refusal: no consent -> {"error":"consent_required"} HTTP 400
{"success": true, "results": [{"site": "ie", "status": "pending", "n": 1}, {"site": "uk", "status": "pending", "n": 1}], "changes": 0}
{"success": true, "results": [{"site": "ie", "status": "dry_run", "n": 1}, {"site": "uk", "status": "dry_run", "n": 1}], "changes": 0}
```
