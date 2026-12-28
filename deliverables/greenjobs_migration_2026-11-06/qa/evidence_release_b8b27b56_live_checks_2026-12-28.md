# Release b8b27b56 live checks, 28 Dec 2026

Live sha: b8b27b5665041ccfe5d5f012af822d70d31b17c9 (branch release/2026-12-28-conservation-link). Rollback target: f4fee8e8 (24 Dec).
Contents: GRE-6 / F24 (old conservation sector link goes to the renamed sector), H22 (6 font sizes).

## Pipeline
| Step | Run | Result |
|---|---|---|
| Staging, scoped lane | 52268222644 | success; 6 required cases passed, 19 cases outside the scope not run |
| Promote to production | 52272534264 | success 10:14 UTC; read-only smoke passed, no rollback |

## Post-release checks (where: LIVE)
| Check | Result |
|---|---|
| /api/health on both boards | both report b8b27b56 |
| GRE-6 link, real browser, 1440 and 390 px | UK 30 of 169 roles, IE 24 of 163, no sideways scroll, 0 page errors |
| https://www.conservationjobsuk.com/ | same filtered UK list, 200, 30 roles |
| Staff sign-in IE (code mail 10:16:24Z) and UK (code mail 10:16:49Z), 25 s apart | PASS on both; /api/admin/jobs 200; used code refused on reuse (400) |
| Apply with a CV through the page form, 10:16:06Z to 10:16:17Z | job create 201; page 200 and apply 201 on both boards; close 200; page after close 410 on both |
| Application mails | 2 of 2 in the test inbox, 10:16:15Z (1a2bc26a2d2065ac, 1a2bc26a81312dea) |
| H22 font sizes, computed in the browser at 1440 px on home, job list and one job page per board | nav links 14.4 px, buttons 14.4 px, big / search / job-page apply buttons 16 px; suggestion-list button .9rem in the stylesheet (not opened) |

## Read-only staff console checks, both boards, 09:50 UTC (before this release, console code unchanged by it)
| Ticket | Result |
|---|---|
| GRE-2 editor | bold, italic, bullets, numbers, heading move the screen 0 px; undo restores the text exactly; saving not tested |
| GRE-8 create company | form has 7 required fields plus logo; an empty form is refused; no company created by the check; 1 real one created by staff on 14 Dec |

## Not proven
1. Real staff accounts other than the test address signing in after this release.
2. Saved job alerts that store the old sector name.
3. Buttons set by other style rules still use 13.6 px and 15.2 px; H22 covered the 6 agreed sizes only.
