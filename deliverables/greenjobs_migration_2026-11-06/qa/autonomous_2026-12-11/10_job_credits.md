# 10. Job credits only consume on successful publish (DECISION 1)

Branch: `worktree-agent-a59403ad699b52192` (base d43e828). Not pushed.

## Rule

- A draft (create or edit) and a preview spend nothing.
- One credit is spent only when a job goes live for the first time (publish). The spend, the job write, the audit row and the facets rows share one D1 batch. The job write is gated on the credit's ledger row.
- No credit: 409 `no_job_credits`, no state change.
- A duplicate or retried publish of an already-published job returns success and charges nothing (ledger row is UNIQUE per job).
- A failed publish leaves credits, ledger and draft unchanged.

## Defects found (before the fix)

1. `createOwn` (POST /api/employer/jobs) charged one credit for any status. A draft consumed a credit and was refused with 409 when the balance was 0 (test 1, test 2).
2. Publishing a draft through PUT (`editJob`) never charged at all.

## Changed files

- `src/accounts/job_credit.js` (new): `jobCreditSpend` (ledger row + guarded decrement), `jobCreditGate` (job write gate).
- `src/routes/employer.js`: `createOwn` uses a single batch; new helpers `guardedJobInsert`, `auditWithJob`, `facetsWithJob` (shape-asserted SQL).
- `src/routes/admin.js`: `editJob` spends on first publish only (`posted_at` null, live, employer caller), guarded by the job's version; the job UPDATE is gated on the ledger row; 0-change branch returns 409 `no_job_credits` when the refusal was the credit.
- `tests/greenjobs_redesign/platform/job_credits.test.mjs` (new, 12 tests).

`src/accounts/entitlements.js` (`charge`/`refund` used by `promoteJob`) is unchanged.

## RED (unchanged code)

Command: `node --test tests/greenjobs_redesign/platform/job_credits.test.mjs`
Exit code 1. `# tests 12 / # pass 2 / # fail 10`. Node duration 485 ms.

Full RED output (verbatim `ok` / `not ok` lines, run 2):

```
not ok 1 - regression: creating a draft consumes no job credit (the known defect)
not ok 2 - creating a draft with no credits left is allowed (a draft is not a spend)
not ok 3 - editing a draft changes the title and never touches credits
not ok 4 - previewing a draft (reading it in the employer console) never touches credits
not ok 5 - publishing a draft consumes exactly one credit, in the publish, with one ledger row for the job
not ok 6 - publishing a draft with no credits left is refused (409) with no state change and no charge
ok 7 - creating a live job with no credits left is refused (409) and writes no row
not ok 8 - duplicate publish requests charge once: a replayed key and a second publish of a live job cost nothing more
not ok 9 - a publish that fails validation leaves the credit and the draft unchanged
not ok 10 - a publish whose write fails midway leaves the credit, the ledger and the draft unchanged
not ok 11 - re-publishing an already published job (close, then reopen) and editing it charge nothing
ok 12 - a replayed create-and-publish (same Idempotency-Key) charges once
# tests 12
# pass 2
# fail 10
# duration_ms 484.972113
```

Tests 7 and 12 pass on the old code because the old guard was already correct for those paths (refused live create writes no row; a replayed key is deduplicated). They are kept as guards against regressions.

Run 1 (earlier, 4 pass / 8 fail) had tests 8 and 11 passing for the wrong reason. A balance-2 assertion after `createDraft` fixed that. Run 2 is the record.

## GREEN (after fix)

Command: `node --test tests/greenjobs_redesign/platform/job_credits.test.mjs`
Exit code 0. `# tests 12 / # pass 12 / # fail 0`. Node duration 611 ms. Wall 649 ms.

```
ok 1 - regression: creating a draft consumes no job credit (the known defect)
ok 2 - creating a draft with no credits left is allowed (a draft is not a spend)
ok 3 - editing a draft changes the title and never touches credits
ok 4 - previewing a draft (reading it in the employer console) never touches credits
ok 5 - publishing a draft consumes exactly one credit, in the publish, with one ledger row for the job
ok 6 - publishing a draft with no credits left is refused (409) with no state change and no charge
ok 7 - creating a live job with no credits left is refused (409) and writes no row
ok 8 - duplicate publish requests charge once: a replayed key and a second publish of a live job cost nothing more
ok 9 - a publish that fails validation leaves the credit and the draft unchanged
ok 10 - a publish whose write fails midway leaves the credit, the ledger and the draft unchanged
ok 11 - re-publishing an already published job (close, then reopen) and editing it charge nothing
ok 12 - a replayed create-and-publish (same Idempotency-Key) charges once
```

## Related suites (GREEN)

| Suite | Command scope | Exit | Tests | Pass | Fail | Notes |
|---|---|---|---|---|---|---|
| Platform node subset | 35 files in `tests/greenjobs_redesign/platform/` (lifecycle, employer, admin, routes, parity, accounts, job_credits, etc.) | 0 | 340 | 339 | 0 | 1 `todo` (pre-existing: feed close-missing reopen, business rule not in repo). Duration 9.3 s |
| Vitest (platform_worker) | `npm ci` then `npx vitest run` | 0 | 12 (2 files) | 12 | 0 | Duration 2.5 s (run 3.7 s wall) |
| Journeys 09, 10, 11 | `tests/greenjobs_redesign/journeys/` | 0 | 3 | 3 | 0 | Journey 10 observation: 0 draft ledger rows, total delta 0, credits left 1. Duration 4.0 s wall |

Not run: the full 90-file platform sweep in one command. The redteam hook refused any command naming more than 64 files. The 35-file subset above is the related set. Remaining files (browser journeys, bdd, console and eye-review tests, and others) are unverified against this change.

## DECISION NEEDED

1. Editing an already-published (live) job charges nothing. This is the default taken. Confirm.
2. Re-publishing a published job (close, then reopen) charges nothing. This is the default taken. Confirm.

## Unverified / residual

- Real D1 has not been exercised. Two behaviours are assumed from SQLite and the fake only: `(SELECT changes())` evaluated inside the decrement statement, and `INSERT ... SELECT ... WHERE ... ON CONFLICT DO NOTHING` (the `WHERE` is present to avoid SQLite's upsert parse ambiguity). No production D1 or R2 was touched, and no deploy was run.
- Residual race, not fixed: in `editJob`, the employer-name statement (`employerFor`) is batched ahead of the publish. If the publish is refused by the credit gate in a race, that name change may still commit.
- `promoteJob` still uses the non-atomic `charge()`/`refund()` in `accounts/entitlements.js`. Out of scope here; a candidate follow-up.
- No preview route exists for employers. Test 4 checks the console read path only.
