# Instantly Bounce Fix (pause, clean unsent leads, resume)

## Goal
Bring a high-bounce Instantly campaign back under control without touching anyone already emailed: pause it,
blocklist bounced domains, verify every never-contacted lead with Reoon, move every lead that is not
`main` (catchall, drop, unverified) out of the campaign into one holding lead list, and resume it.
First run 2026-11-23 on three recruitment campaigns (bounce 3.6% to 6.5%), operator-authorised.

## Tools/Scripts
- `execution/lead_sourcing/instantly_bounce_fix.py` (this SOP)
- reuses `execution/infrastructure/instantly_guard.py` (bounced-domain blocklist + dead-MX delete) and
  `execution/lead_sourcing/reoon_verify.py` (cache, bucket rule, ledger)
- tests: `tests/test_instantly_bounce_fix.py`, `tests/test_instantly_guard_unit.py`

```bash
python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "<exact name>" [...]           # dry run
python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "<exact name>" --verify        # Reoon only
python3 execution/lead_sourcing/instantly_bounce_fix.py --campaign-name "<exact name>" --live
```

## Inputs
- `--campaign-name` (exact, repeatable) or `--campaign-id`; env `INSTANTLY_API_KEY`, `REOON_API_KEY`/`REOON_TOKEN`.
- `--reoon-budget N` (default 1800): credits across ALL runs, counted in the state file before spending.
- `--max-hold-frac` (default 0.9): refuses to act on a campaign that would lose more than this share of its unsent leads.
- `--list-name` (default `Holding - unverified (bounce fix 2026-11-23)`).

## Outputs
- JSON summary per campaign on stdout and appended to `.tmp/instantly_bounce_fix/run_<date>.json`.
- State `.tmp/instantly_bounce_fix/state.json` (list id, Reoon spend, paused_by_us/resumed_at, held emails);
  guard state and logs in the same folder. Reoon cache `.tmp/reoon/cache.jsonl`, ledger `.tmp/reoon_ledger.jsonl`.

## Steps (per campaign, `--live`)
1. Verify all uncached never-contacted emails first (global budget, campaign order; overflow stays unverified = held).
2. Plan: never-contacted leads (`FILTER_VAL_NOT_CONTACTED` plus a local check: no `timestamp_last_contact`,
   status not bounced/unsubscribed/completed). Guard dry run. Nothing to hold and no guard work = no-op (no pause).
3. Pause (`POST /campaigns/{id}/pause`), recorded as `paused_by_us` so a crashed run resumes next time.
4. Guard live: bounced company domains blocklisted workspace-wide; free-mail/shared providers (gmail, outlook,
   yahoo, hotmail, icloud, gmx, orange, ...) get only the bounced ADDRESS blocklisted, never the domain.
5. Re-plan, then hold: `POST /leads/move` (ids + campaign + NOT_CONTACTED filter + limit, so a mis-read body can
   only move unsent leads, at most the batch size), canary of 1 first, then batches of 200; each batch is checked
   (no other lead left the campaign, every moved email is in the list). If move fails: `/leads/add` to the list,
   re-read the list, delete from the campaign only the emails confirmed in it (50 per DELETE).
6. Resume (`/activate`) and poll until status 1. Any unconfirmed hold or failed check exits FATAL with the campaign left paused.

## Edge Cases
- Already-contacted leads are never touched: their follow-ups go to addresses that already delivered.
- A bounce at a free-mail provider proves one mailbox is dead, not the provider; blocking gmail.com would stop
  every gmail lead in every campaign of the workspace (fixed in instantly_guard 2026-11-23).
- Inline Bash calls to Instantly leads/campaign endpoints are blocked by the redteam hook: commit the script, then run it.
- Held leads stay in the workspace (`skip_if_in_workspace` keeps them out of future uploads). Re-verify catchall
  or unknown ones later and move `main` ones back by hand if wanted.

- Fresh cloud container: `.tmp/` (Reoon cache + state) is gone, so every unsent lead reads `unverified` and the
  run refuses (100% hold). If the run log shows those leads were already kept as `main`, do not re-spend Reoon:
  run the guard live and `set_status(..., "activate", ACTIVE)` directly, then confirm status 1.
- Instantly's 5% is bounced / emails_sent; check which bounces predate the last cleanup before blaming the list.

## Run log
- 2026-11-23: NY 10 Nov (537 unsent: 496 kept, 41 held), SF 13 Oct (0 unsent; 2 domains blocklisted), Agencies
  GB_FR_BE_NL_DE (1,147 unsent: 674 kept, 473 held, 434 of them catch-all). 1,684 Reoon credits (1,848 -> 234).
  `POST /leads/move` with ids + campaign + filter + limit + to_list_id worked (background job, polled via
  `GET /background-jobs/{id}`); fallback path was not needed. Second `--live` run: all three no-op.
- 2026-11-26: NY 10 Nov re-paused (Bounce Protect) at 11/215 = 5.12%; 7 of 11 bounces predate the 11-23 cleanup.
  389 unsent all 11-23 `main`; cloud had no cache, Reoon 234 credits < 389, so no re-verify. Guard blocklisted
  bloomberg.com, bloomberg.net, fractal.ai, solohpartners.com; resumed, status 1. Headroom is thin: one bounce in
  the next ~20 sends re-trips it.
