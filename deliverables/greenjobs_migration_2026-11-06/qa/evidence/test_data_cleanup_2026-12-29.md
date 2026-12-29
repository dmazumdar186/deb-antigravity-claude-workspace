# Deletion of our own live test data (A13, H16), 29 Dec 2026

Approved by the operator on 29 Dec, 14:49 UTC. All 22 jobs were read again before the deletion: closed, and ours.
Ran 15:53:11 to 16:02:26 UTC, exit 0: 22 jobs with their rows and 17 CV files.

| Rows for these 22 jobs | Before | After (16:30 UTC) |
|---|---|---|
| jobs | 22 | 0 |
| applications | 17 | 0 |
| job_facets | 22 | 0 |
| job_flags | 3 | 0 |

`application_accounts` had 5 rows before and was not counted again. Audit rows are always kept. An undo export is kept
outside the repository.

## Still there
1. The two closed test jobs of the 15:32 UTC live check (ids ending `034d8a6b-…`), too new for the first run.
2. One closed job, `uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c`, with one application recorded as our own test on 6 Dec,
   whose applicant is not the test account.
3. The four internal test companies and the test account: the live checks use them.
4. 11 leftover rows without a job (6 counters, 3 saved jobs, 2 disable records).
