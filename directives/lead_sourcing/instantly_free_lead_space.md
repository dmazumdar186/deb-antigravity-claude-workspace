# Instantly: Free Lead Space (Deb campaigns only)

## Goal
Free lead slots in the shared Instantly workspace by deleting leads that lose nothing (A) or were never emailed in an
active campaign (B), only in Debanjan's campaigns, after a full backup. Operator 2026-12-13.

## Inputs
- Env `INSTANTLY_API_KEY` (workspace key).
- Scope: custom tags whose label starts with `deb` (any case). Campaigns = `GET /campaigns?tag_ids=<id>` per tag, plus
  any campaign whose `email_tag_list` holds one of those ids. Never by name.

## Tools/Scripts
`execution/lead_sourcing/instantly_free_lead_space.py`

## Steps
1. `plan` (default, read-only on Instantly): scope, backup, classify, per-campaign table, `plan_<date>.json`.
2. `apply --plan <file> --confirm go`: only after the operator types "go". One `DELETE /leads/{id}` per lead, default
   5 leads/s (each lead = 1 GET re-check + 1 DELETE, so <= 10 requests/s), retries 429/5xx with backoff.
3. `readback --plan <file>`: before / deleted / after.

## Campaign rules (operator 2026-12-13, second message)
- Non-active campaigns (completed, paused): delete their A leads ("clear").
- Active campaigns: prune only if almost over (<= 25% of leads still status 1, `--almost-over`) or reply rate
  (replied leads / contacted leads) < 0.1% (`--min-reply-rate`). Every other active campaign is untouched.
- Campaigns whose name matches `jacob|tyler|taylor` (`--exclude-name`, the JT client) are never pruned. A name only
  narrows the scope, never widens it.

## Classes
- A: status 3 with `timestamp_last_contact` set and not `domain_complete`; status -1 bounced, -2 unsubscribed, -3 skipped.
- B: status 1, campaign status 1, no `status_summary.lastStep`, no `timestamp_last_contact`.
- KEEP: any reply (`email_reply_count` > 0) or any `lt_interest_status` (0 = out of office counts), mid-sequence
  (status 1 with a lastStep), Completed but never sent (lesson 2026-11-10), anything else.

## Outputs
`.tmp/instantly_free_space/` (gitignored, PII): `backup_my_leads_<date>.jsonl` (all fields), `.csv` (email, names,
company, website, campaign name, status, last step id, lead/campaign id, every payload field), `plan_<date>.json`,
`deleted_<date>.csv`, `failures_<date>.csv`, `ledger.jsonl`.

## Edge cases
- STOP (exit 3) if there is no deb tag, or a tag filter returns every campaign (filter ignored).
- Backup is re-read; JSONL rows = CSV rows = fetched ids, else exit 4 before any plan is written.
- apply re-derives scope from tags live, re-fetches each lead, and skips it if its campaign is no longer mine or its
  class changed (e.g. it replied since the plan). 404 = already gone. Failures get one retry, then `failures_<date>.csv`.
- apply is idempotent: ids already logged deleted/gone in `deleted_<date>.csv` are skipped on a re-run.
- The container is ephemeral: copy the backup off the container before `apply`.
- Inline Bash calls to the Instantly leads API are blocked by the redteam hook; run this committed script.
