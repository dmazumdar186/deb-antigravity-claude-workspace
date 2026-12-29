# Live checks: release ee1c89a5c (accent search), 29 Dec 2026

Staging run 52506994389: success; the 10 required cases (J1-COMPANY-008, 009, 010, J1-PERM-003, 004, J1-POST-006, J1-SIGNIN-013, J2-JOBS-007, J3-SEARCH-001, 003) all PASS in its evidence file.
Promotion 52510471623: refused in `verify`, nothing deployed, because the `tooling_sha` input was left empty. Promotion 52510707133: success.

## Live, both boards (all times UTC)
1. 11:35 `/api/health` ok, release ee1c89a5c on both boards.
2. 11:35 new staff sign-in: admin page 200; staff read-only pages on both boards without errors.
3. 11:36 one internal test job per board, a real browser application with a CV on each: 201 and "Application sent" on both; jobs closed again, closed pages answer 410.
4. Mails of those two applications: both employer mails and the greenjobs.ie candidate mail arrived (Gmail 1a2c19661659b47c, 1a2c196625768af7, 1a2c19662ef470f1). The greenjobs.co.uk candidate mail was NOT seen (H33).
5. 15 of 15 public page requests answered 200, slowest 0.63 s.
6. Accent search (H40): no real company or job title holds a capital accented letter, so the internal test company was renamed for under a minute per board to end in "ÁÉÍÓÚ ÓRLA" and then restored, every field equal. Searches for the vowels in small and capital letters and for "órla", "Órla", "ÓRLA" found it in the company list and in the job list's company filter (7 jobs IE, 9 jobs UK): 5 of 5 per board.

## One HTTP 500 on live, cause unknown
At about 11:38 one staff job-list search (greenjobs.co.uk, title filter "Á") answered 500. The same request then answered 200 in 7 of 7 repeats, its small-letter twin in 7 of 7, and 14 of 14 similar timed requests were 200. Cloudflare's database analytics show no failed query between 11:20 and 11:45. Worker logs are not readable with the token we have.

## Staging outage drill (H28)
A D1 export blocks the staging database while it runs.
1. First drill, 11:37: only list and home pages polled; all 200 without needing the fallback, so it proved nothing.
2. Second drill, 11:45:49 to 11:46:17: 14 job pages and the job-list API polled. During the block 127 requests, 0 failures; 39 job-list answers were marked `stale-copy` and had the same size as the normal answers. Job pages answered 200 from their usual route. Before and after: 438 requests, 0 failures.
The 28 Dec fault (about 09:30) is not explained by the daily backup: that run started its export after 09:59.
