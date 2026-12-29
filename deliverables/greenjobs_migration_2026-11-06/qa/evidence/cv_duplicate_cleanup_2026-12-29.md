# Duplicate CV copies deleted from live storage (H35), 29 December 2026

Approved by the operator on 29 December, 14:49 UTC ("1: Yes").

1. Deleted: 13,376 of 13,376 listed copies under `uk/` in the archive bucket, 16:02 to 19:02 UTC. Each was compared
   (size and sha256) with the kept `ie/` file just before deletion. The job stopped once at its two-hour time limit
   and was carried on from its ledger.
2. Check of the archive, 19:24 UTC: 0 of the listed names left under `uk/`; every one has its `ie/` twin with the
   same size; `uk/` now holds 80,167 files, `ie/` 13,484.
3. Check of the database against the files, 19:27 to 19:35 UTC (read only):
   - 105 applications with a CV: 0 without a file.
   - 90,939 CV records of accounts: 90,924 have their file. The other 15 all have status `deleted`: the owner deleted or
     replaced that CV between 3 and 29 December, and the site removes the file at that moment. 1 of the 15 is our own test
     account. CV records that are not deleted and have no file: 0.
4. Left alone: 108 copies under `uk/` that no database record names.
