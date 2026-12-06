# Live CV check, run 2, www.greenjobs.co.uk (4 Dec 2026)

Verdict: **PASS**. Detail: `results.json` and the step JSON files in this folder.
Test PDF: 618 B, sha256 495271334b88f90ec8657f19e5d7e6c3e2dcdaa42ea17a6299c2cb8b053e51f7.

| # | Step | Result |
|---|---|---|
| 1 | Staff sign-in, "GreenJobs email code", debanjan@prodcraft.fyi | PASS (the first request sent no mail because 3 codes sent 16:43-16:45Z by another session had used the 3-per-10-minute limit; the retry at 16:50Z worked) |
| 2 | Post "ZZ TEST – please ignore", UK only, closes 2026-12-05 | PASS: uk:gj:fd3183f2-4c6a-4020-a817-e3f71153b9d5 |
| 3 | Apply as GreenJobs QA with the PDF (fresh context) | PASS: 201, uk:apply:db9b8a73-6b49-4105-aeae-3ad213dc4b5d |
| 4a | Employer email with the CV attached | PASS: Gmail 1a241f9df66fe900, cv.pdf, 618 B, sha256 matches |
| 4b | Employer magic-link sign-in, Applicants, Download CV | PASS: cv.pdf, 618 B, sha256 matches |
| 4c | D1 SELECT | PASS: cv_key set (54 chars), delivery_status sent |
| 5 | Admin "Close selected", page 410, search finds 0 | PASS: close 200; 410 from 16:56:56Z (the edge cache served 200 for about 60 s); "ZZ TEST" search: 0 roles of 81 |

Left in prod: the closed job uk:gj:fd3183f2-… and its application, with the CV stored in R2.
