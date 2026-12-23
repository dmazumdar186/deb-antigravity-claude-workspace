# Evidence: release 68c23b94 (Release D, display fixes), live checks, 23 Dec 2026

All times UTC. No candidate details, account ids, tokens or sign-in codes are recorded here.

## Release

| Step | Run | Result |
|---|---|---|
| Candidate | `release/2026-12-23-rel-d-on-c` @ 68c23b94, built on live bff7ad24 (Release C); 6 files, 191 lines added, 10 removed; script size 144360 of 144384 bytes | full suite rc 0 (local) |
| Allowlist | PR #143, merged to main as 73cf1f41 | 7 of 7 checks green; text review 4 of 4 PASS at round 2 of 2 |
| Scoped staging, first try | 51408877844 | FAIL before any deploy: no CI run existed on the exact candidate sha (my miss, ledger row 28) |
| CI on the exact sha | 51413498142 | success |
| Scoped staging | 51416439867 (baseline bff7ad24, tooling 73cf1f41) | success |
| Promote, first try | 51421317412 | FAIL in `verify`: dispatch left out `tooling_sha`; production untouched (ledger row 29) |
| Promote, second try | 51422316349 | FAIL in `promote` step 13: dispatch left out `lane` and `baseline_sha`; production untouched; a failed-attempt record was written to the release ledger (ledger row 29) |
| Promote to production | 51422860288, all five inputs | success; production smoke ok; no rollback |
| Rollback target | bff7ad24 | not used |

## Checks on production after the release

| Check | Where it ran | Result |
|---|---|---|
| IE staff sign-in | production, code requested 20:05:35 | PASS: admin page reached; session 200; code reuse refused (400) |
| UK staff sign-in | production, 1.3 s after IE | PASS: admin page 200; session 200; code reuse refused (400) |
| `/api/admin/jobs` | production, staff session | 200 on both live hosts |
| Real application with a CV | production, real browser, both boards | PASS: test job created 201; IE and UK apply 201 with "Application received" shown; job closed 200; public page after close IE 410, UK 404 |
| Application mail in the inbox | Gmail metadata, thread 1a2a29c45da43fec | PASS: mails 20:06:33 (1a2a48346e2ec2cc) and 20:06:44 (1a2a4837045ef948) |

## The five fixes, measured on the live pages (read-only, GET only, 0 script errors)

Each fix was observed three ways: the fix code in the file the live site serves, the desktop page, the phone page.

| Fix | Code in the live file | Live page measurement | Result |
|---|---|---|---|
| H26 apply bar on phones (external apply label) | sticky-bar rule present in the live stylesheet | UK job page with an "Apply on ..." button at 390 px and 360 px: no sideways scroll (page width equals screen width); button inside the screen (left 92 / 86 px, right 372 / 342 px); salary text 53 px wide and ends before the button; page reserves 128 px for a bar 93 / 118 px tall | PASS 2 of 2 widths |
| H24 sector tiles on phones | old shared rule gone, new rule present in the live stylesheet | IE and UK home at 390 px and 360 px: 8 tiles each, 0 split words, 0 overflowing headings, no sideways scroll | PASS 4 of 4 |
| H28 full list under the map | no 40-row cap near the map list in the live script | IE jobs map at 1280 px and 390 px: all 26 regions clicked, rows shown equal the count in the heading for 26 of 26 (largest 75 roles) | PASS 52 of 52 |
| Sector counts match the chart | row code present in the live script and page | IE and UK sectors at 1280 px: 15 chart entries equal 15 rows (name and count), 15 links correct, lede says 15. At 390 px and 360 px the chart is not shown; the 15 rows are shown, equal the chart data, lede 15 | PASS 6 of 6 |
| "Why GreenJobs" text at 1280 px | two-column style on the live home page | IE and UK home at 1280 px: 2 columns, text block 1178 px wide (full width of its container), 86 px tall | PASS 2 of 2 |

Live page look after the release (read-only, GET only, about 20:50 UTC, no screenshots): home, job list, companies, sectors and one job page on IE and UK, at 1366 px and 390 px: 20 of 20 returned 200, page width equal to the screen width, 0 broken images, 0 page errors, 0 failed requests. Job links counted: home 8 and 8, list 84 (IE) and 123 (UK). An earlier attempt of this look used 4 wrong addresses of mine (no /ie/ or /uk/ prefix) and got 8 "not found" lines; that was a fault of the check, re-measured here with the real addresses.

Not judged: screenshots (no reviewer worker was available on 23 Dec; the measurements above are from the page structure, not from a person or model looking at pixels).

## Left in production by the application check

1 closed internal test job per board ("Internal release check (test listing, please ignore)"), 2 application rows, 2 synthetic CV files, audit rows, 2 notification mails (unread, untouched). Total across the six release checks since 21 Dec: 6 closed test jobs per board, 12 application rows, 12 synthetic CV files, 12 mails.
