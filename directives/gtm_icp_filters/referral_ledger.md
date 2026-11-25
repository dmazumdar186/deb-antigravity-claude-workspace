# Referral Ledger (attribution for a referral partner)

## Goal

Record, per company, that the partner saw it on a dated list before any outreach. A referral claim is only as good as
that record. Born 2026-11-25 (referral-partner outbound program, panel audit finding: no ledger existed and the only
strike was handled by hand).

**Output contract:** one append-only CSV ledger of events, keyed on normalised company domain, plus a `status` view.
The ledger contains partner and pipeline data, so it **never goes in the repo**. The default is `.tmp/referral_ledger/ledger.csv`.
The script refuses any path inside the repo that is not under `.tmp/`. The durable copy lives in the operator's Drive and is
mirrored by hand. Partner fee terms are never recorded here.

## Inputs

- `pack.csv` (QUALIFIED rows only; domain from `domain` or `url`).
- Batch id, the date the list was sent to the partner, and the message reference of the thread that carried it.

## Tools/Scripts

`execution/gtm_icp_filters/referral_ledger.py [--ledger PATH] <cmd>` (stdlib only).

| Command | Does | Refuses |
|---|---|---|
| `add-batch --pack P --batch-id B [--list-date D --thread-ref T]` | `added` (+ `listed`) per new qualified domain | `--list-date` without `--thread-ref`; `--list-date` on a member of B already listed on a different date (exit 1, conflicts on stderr). Silently skips: unqualified, no domain, struck, already in B, covered by another batch |
| `mark-listed --batch-id B --list-date D --thread-ref T` | `listed` for every member without a list date; covered_until = D + 12 months | a member already listed on a different date (exit 1), unknown batch (exit 2) |
| `strike --domain X --reason R` | `struck` (partner client/pipeline); also for domains not yet in the ledger | none (already struck = no-op) |
| `mark-sent --domain X [Y ...] --date D` | `sent` event per domain/date | not in ledger, struck, **no date_list_sent_to_partner**, D before list date, D after covered_until (exit 1) |
| `record --domain X --field reply/call/outcome --value V` | latest value wins | domain not in ledger |
| `status [--domain X] [--csv out]` | folded view: batch, list date, thread ref, strike, covered_until, send_dates, reply, call, outcome | none |

Idempotent: re-running any command with the same inputs appends nothing. Rows are never edited or deleted. State
is the fold of the events in order. A company whose coverage has lapsed can join a new batch, which resets its list date.

## Outputs

- Ledger CSV (append-only events) and `status` output (stdout or `--csv`). Refusals go to stderr with exit 1 or 2.

## Steps

1. `add-batch` from the pack once the batch is final.
2. Send the list to the partner, then `mark-listed` with the date and the thread reference.
3. `strike` every company the partner strikes.
4. After each send day, `mark-sent` from the send tool's export. Any refusal blocks that company.
5. `record` replies, calls and outcomes. Use `status --csv` for the Drive copy.

## Edge Cases

- Normalised domain: lowercase, scheme, `www.`, path and port stripped. An email gives its domain.
- 29 Feb list date: coverage runs to 28 Feb the next year.
- Header mismatch in an existing ledger: refuse (exit 2) rather than append to the wrong schema.
- Windows: a ledger on another drive than the repo counts as outside the repo (allowed), not a crash.
- Spreadsheet safety: ledger and `status --csv` cells starting with `= + - @` (or tab/CR) are written with a leading `'`;
  `read_events` strips it, so values round-trip. stdout/stderr use `errors="replace"`, so a company name a cp1252
  console cannot encode never crashes a run.
- Run `mark-sent` from the send tool's own export after each send day, never from memory.
