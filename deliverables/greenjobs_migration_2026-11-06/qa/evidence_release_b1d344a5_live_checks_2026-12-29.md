# Release b1d344a5 live checks, 29 Dec 2026

Live sha: b1d344a53983b73518fc7475d95f76b173051ecd on both boards since about 04:43 UTC (branch release/2026-12-28-live-counts, "release 2"; worker version e070927c-32d3-45c4-94c6-a586deddba2f).
Rollback target: b8b27b5665041ccfe5d5f012af822d70d31b17c9 (worker version 79094204-c210-44e3-8749-6e5109e64786).

## Pipeline
| Step | Run | Result |
|---|---|---|
| Release CI | 52419806735 | success |
| Staging, scoped lane | 52421777818 | success; 26 of 26 required cases PASS; smoke 0 FAIL, 0 SKIP; slowest API request 191 ms (warm) |
| Cold-speed gate, staging | - | p50 583 ms, max 878 ms; 1 of 16 requests over the 800 ms limit. The operator approved promotion with this result, 29 Dec about 04:35 UTC |
| Promote to production | 52449872537 | verify and promote success |

17 cases are outside this release's scope and were NOT run in staging: J1-ACCOUNTS-003, -004, -005, -006, J1-COMPANY-004, J1-PERM-002, J1-SIGNIN-006, J2-SIGNIN-001, J2-APPS-001, J2-ISOLATION-001, -002, J3-SEARCH-002, J6-SEC-001, -002, J6-SMOKE-002, J6-SANITY-001, -002.

## Post-release checks (where: LIVE)
| Check | Result |
|---|---|
| /api/health on both boards | both report b1d344a5; 12 of 12 requests 200 |
| board_counts.py | PASS: IE 74 of 74 and UK 85 of 85 counts equal the live jobs (159 in all) |
| 8 UK sector domains, with and without JavaScript | all 200 with jobs: conservation 30 (every address form tried), ecology 30, wind 6, water 39, waste 18, solar 10, renewable 36, environmental 76; 169 UK live roles |
| Job lists at 1440 and 390 px | no sideways overflow, 0 page errors |
| Apply with a CV through the page form, 04:44:50Z | 201 on both boards; both test jobs closed, page after close 410 |
| Staff sign-in, IE and UK | admin reached; /api/admin/jobs 200; used code refused on reuse (400) |
| Signed-in candidate, IE | 2 CV uploads (version 2 kept); one-click apply with the stored CV sent; saved-CV form came prefilled and answered 201; job saved; both test jobs closed |
| Application linked to the account | new application_accounts link at 04:46:43Z |
| GRE-1 staff job form, both boards | regions shown, Remote separate from the nationwide option, two extra regions ticked; NOT saved on live |

## Mail seen in the test inbox (message ids)
| To | Ids |
|---|---|
| Employer | 1a2c01d956545807, 1a2c01d973dfbb46, 1a2c01f274ce70c4, 1a2c01f555dbd92e |
| Candidate (IE sender) | 1a2c01d97a463090, 1a2c01f28c77e4a7, 1a2c01f564df11ec |

## Count alert on main (workflow greenjobs_board_counts.yml, 29 Dec)
| Run | Result |
|---|---|
| 52455841010, normal, 05:22Z | success: IE 74 of 74, UK 85 of 85 |
| 52455854753, drill | failed as intended ("BLOCKED uk: /api/stats answered HTTP 404"); its alert step printed "sent" at 05:22:49Z |

GitHub starts scheduled jobs late: greenjobs_monitor, set to every 10 minutes, ran every 6.4 h (median; longest gap 26.4 h) from 28 Nov to 29 Dec. The hourly count check will in practice run every several hours.

## Not proven
1. The UK "Application sent" candidate mail (sender send.greenjobs.co.uk) was not seen in the test mailbox. None from that sender since 9 Dec; not found in that mailbox's spam by search. No bounce or suppression is recorded for the address, and DKIM and SPF records are present for both senders. The UK application's delivery_status "sent" covers the employer mail only. Tracked in H33.
2. Saving a job with several regions on live in this release.
3. The 17 cases above.
