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

## Second run, 29 Dec 2026, 20:29 to 20:34 UTC

1. Dry run first (nothing deleted): 7 test jobs found, 4 free to delete, no backup or release running.
2. Real run with the expected count 4 jobs / 4 applications / 4 CV files: result "deleted 4 jobs with their rows and 4 CV files", exit 0, 64 API calls, 308 s. An undo export was written before the first deletion.
3. Jobs: `ie:gj:` and `uk:gj:` of `034d8a6b-5379-46f5-92c3-a332ddcd836a` (tag r4) and `202ff144-873d-4fc6-92f1-0f77917112c1` (tag r5).
4. Not deleted: `ie:gj:` and `uk:gj:09f79dc9-502d-49f3-a2c0-2746183e3e46` (tag r6, changed less than 2 hours before) and `uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c` (its application was not made by the test account).
5. Kept on purpose: the audit log rows.
6. The clean-up tool does not cover job description files (`job-files/` in the CV bucket). That folder held only 4 files, all our own 395-byte test PDFs. The 2 of tag r5 were deleted by hand on 29 Dec after a size check; the 2 of tag r6 go together with their jobs.

## Third run, 30 Dec 2026, about 08:18 UTC

1. Real run with the expected count 2 jobs / 2 applications / 2 CV files: all deleted, exit 0, 281 s. An undo export was written before the first deletion and is kept outside the repo.
2. Jobs: `ie:gj:` and `uk:gj:09f79dc9-502d-49f3-a2c0-2746183e3e46` (tag r6).
3. The 2 test PDFs of tag r6 (395 bytes each, the only objects in `job-files/`) were deleted by hand after a check; the folder is now empty.
4. Left: `uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c`, the test companies and test account, 11 leftover rows without a job, and the audit log rows.

## Fourth run, 30 Dec 2026, 14:44 to 14:49 UTC

1. Dry run first: 5 jobs found, 4 deletable, 1 held. No backup or release was running.
2. Real run with the expected count 4 jobs / 2 applications / 2 CV files: "deleted 4 jobs with their rows and 2 CV files", exit 0, 56 API calls, 311 s. An undo export was written before the first deletion and is kept outside the repo.
3. Jobs (tag r7): `ie:gj:` and `uk:gj:27dc0672-e7b7-4df1-812d-38942cde9a13`, `ie:gj:b71e9da4-57e0-4f98-a721-7a35f753b85f`, `uk:gj:0a6a3d80-e3a5-47e5-a6e7-5fe6c46ad67c`. Read afterwards: 0 of the 4 are in the database.
4. Left: `uk:gj:35072729-2b1b-4526-b79c-ac826984ed2c`, the test companies and test account, 11 leftover rows without a job, and the audit log rows.
5. The 2 test PDFs of tag r7 (395 bytes each, the only objects in `job-files/`) were deleted by hand after a size check; the folder is empty.
