# Live checks: release dd5415d19 (runtime date), 29 Dec 2026

One-line change on the previous live release (ee1c89a5c): Worker `compatibility_date` 2026-09-01 to 2026-11-16. Rollback target: ee1c89a5c.
The commit message says Durable Object changes are not used by the Worker. That is wrong: the rate counter is a Durable Object. It was therefore tested on staging before promotion.

Release CI 52519380378: success. Staging run 52521341530: success, 9 of 9 required cases PASS. Staging rate limit on one kept-open connection: five answers 400, then three 429; no Durable Object errors.
No backup was running at 12:56. Promotion 52525263902: success; its own live smoke gave 41 PASS and 1 SKIP (`export_auth`, H14).

## Live, both boards (all times UTC)
1. 13:04 `/api/health` ok, release dd5415d19 on both boards.
2. 13:05 new staff sign-in on greenjobs.ie and on greenjobs.co.uk: `/api/admin/jobs` 200 on both, a used code is refused on both.
3. 13:06 one internal test job per board, a real browser application with a CV on each: 201 on both; jobs closed again, closed pages answer 410.
4. Mails: both employer mails and the greenjobs.ie candidate mail arrived (Gmail 1a2c1e88c3c3b3fd, 1a2c1e8956481d38, 1a2c1e88612904ac). The greenjobs.co.uk candidate mail was NOT seen (H33).
5. 30 of 30 page and API requests answered 200, slowest 1.05 s.
6. ConservationJobs (GRE-6): "30 roles of 169" in 6 of 6 loads at 1440 and 390 px.

## Pipelines (C3), latest run on main of each
ci 52520660510, cd-staging 52521341530, promote 52525263902, monitor 52511971124, backup 52494206103, nightly 52509067219, audit 52520690227: all success.
The audit passes with one accepted warning, approved by the operator on 29 Dec: pillow, CVE-2026-137940, through 28 January 2027; it blocks again from 29 January, or as soon as a fixed version is released.
