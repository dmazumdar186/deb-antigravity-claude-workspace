# Tracker to Tickets

## Goal
Mirror the GreenJobs open-items tracker, plus the Gmail sweep asks, into Prodcraft Tickets for the `greenjobs` tenant.
1. Every row starts as a staff-only ticket.
2. A row becomes client-visible only when it has an operator-approved, redteamed `client_title`.

## Inputs
1. Tracker: `deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md`.
   1. The default comes from the git ref in the script (`DEFAULT_REF`).
   2. Override it with `--source <path>`.
2. `--gmail <sweep.md>`: numbered `N. <msg id>[, id] | date | domain | ask` lines.
3. `execution/crm_and_pm/tracker_client_titles.json`:
   1. Format: `{row key: {client_title, due_date?, progress_note?}}`.
   2. The text is outward and must pass /redteam first.
4. Env: `PRODCRAFT_CF_TOKEN` (D1 REST). Never use the plain `CLOUDFLARE_API_TOKEN`.

## Tools/Scripts
1. `execution/crm_and_pm/tracker_to_tickets.py`
2. `tests/test_tracker_to_tickets.py`
3. `tests/run_prodcraft_tickets_e2e.sh`

## Outputs
1. Tickets upserted on `(tenant_id, external_key)`, where the key is the tracker row id or `GM-<msg id>`.
2. Closed tracker rows close their ticket.
3. Stdout counts: `rows client_visible staff_only create update close unchanged`.
4. After `--execute`, a `VERIFY pending_create=0 pending_update=0` line.

## Steps
1. Dry run (the default): `python3 execution/crm_and_pm/tracker_to_tickets.py --gmail <sweep>`.
2. Write: add `--execute`. The script re-plans and exits 1 if anything is still pending.
3. Re-run without `--execute`. It must show `create=0 update=0`.
4. `--list-staff-only` prints the keys that still lack a client_title.
5. `--brief` prints open P0/P1 tickets, at most 40 lines. `.claude/hooks/session-start.sh` calls it under a 6 s timeout.

## Field split
1. Client-visible fields carry neutral text only: client_title, severity, status, owner, due_date, and the progress_note (status default).
2. All tracker text goes to `staff_notes`: item, Qn tag, message ids, evidence and rulings.

## Edge Cases
1. Alerts: writes go straight to D1 over REST and bypass the Worker, so `notify()` (email/Telegram) never fires.
2. Rows without a Pri column (the G rows) inherit the linked tracker row's priority, else P2.
3. A duplicate id (F4) gets the key `F4-2`.
4. A visibility flip renumbers the ticket (negative is internal, positive is client).
5. `--brief` prints nothing on any error (offline, no token, old schema).
6. Counts (2026-12-07): 127 tracker rows plus 17 Gmail asks. A "42 rows" figure seen elsewhere does not match the source.

## Triage, reporters, dedupe (2026-12-07)
1. Titles JSON extra keys per row: `priority` (P0..P3; severity follows SEV_FOR), `assignee` (Debanjan/Keith/Rashieda/Diana, stored in `owner`, shown as "Assigned to"), `triage_reason` (staff_notes only), `raised_by`, `duplicate_of` (row becomes staff-only + closed, staff_notes "duplicate of X"), `status` override, `split_of` + `item` (synthetic row, e.g. A15-W).
2. Reporter precedence: explicit `raised_by` > Gmail row: first client named in from/ask > tracker row: Gmail row sharing a msg id > client first name leading the row (G rows: the Who cell) > Debanjan. Names resolve to ids via D1 `users`; `reporter_id` is a compared field.
3. A ticket closed in D1 stays closed on re-run (work lands in the app); a re-run never reopens it.
4. D1 REST: 0.25 s gap between queries, retry 429/5xx with 1-2-4-8 s backoff, 5 tries max.
5. P0 means same-day resolution; every open row must carry priority, assignee and triage_reason (unit-tested).
