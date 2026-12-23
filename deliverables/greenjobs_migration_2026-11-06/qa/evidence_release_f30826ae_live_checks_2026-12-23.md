# Evidence: release f30826ae (visual fixes), live checks, 23 Dec 2026

All times UTC. No candidate details, account ids, tokens or sign-in codes are recorded here.

## Release

| Step | Run | Result |
|---|---|---|
| Candidate | `release/2026-12-23-visual-fixes` @ f30826ae, built on live 3588272d | CI run 51220285474 success |
| Allowlist + presentation map | PR #137, merged to main as eb1fb787 | checks green; text review 4 of 4 PASS in 1 round |
| Wait before staging | sign-in link cap (6 per address per day) on the 3 test addresses | about 6.5 h, until 08:46:07; the operator approved a staging-only counter reset for later runs (23 Dec, "Reset test counter") |
| Scoped staging | 51290187679 | success, 09:11:04 |
| Promote to production | 51294750787 | success, 09:19:38 |
| Rollback target | 3588272d | not used |

## Checks on production after the release

| Check | Where it ran | Result |
|---|---|---|
| IE staff sign-in | production, code requested 09:19:51 | PASS: admin page 200; code reuse refused |
| UK staff sign-in | production, 2.3 s after IE | PASS: admin page 200; code reuse refused |
| `/api/admin/jobs` | production, staff session | 200 on both live hosts |
| Real application with a CV | production, real browser, both boards | PASS: test job created 201; IE and UK apply 201; job closed 200; public page after close IE 410, UK 404; finished 09:21:12 |
| Application mail in the inbox | Gmail metadata, thread 1a29ffa76fbc1cfe | PASS: mails 09:20:58 (1a2a234391efae08) and 09:21:09 (1a2a234634035910) |
| Operator's forward | Gmail 1a2a2377e6dd0e2a, 09:24:22 | forward of the UK application mail with the attachment `cv.pdf`; no ask in it |
| Live pages, real browser, scrolled, 8 loads (IE and UK home, employers, jobs; 1366 px and 390 px) | production | all 200; 0 broken images; 0 script errors; no horizontal overflow; footer copyright line present |

## Visual review of the scrolled screenshots: 5 findings, 0 introduced by this release

Method: source read of 3588272d against f30826ae plus the live HTML. 3588272d was not rendered in a browser; "already there" rests on identical source. The database was not queried for finding 5.

| # | Finding | Verdict | Evidence |
|---|---|---|---|
| 1 | Mobile sector tiles break words mid-word | already there before this release | `styles.css:300` `overflow-wrap:anywhere` and `:303` `.sect h3{font-size:1.25rem}`; same rules at 3588272d |
| 2 | UK top social banner seen without icons | not a defect | the banner is a 4-frame animated image (1.42 s per frame); frame 1 has no icons |
| 3 | IE mobile bottom banner seen without icons | not a defect | same file, byte-identical on IE and UK |
| 4 | "Why GreenJobs" right half empty | already there before this release | `src/templates/home.html:61`, paragraph capped by `.sec-head p{max-width:52ch}` |
| 5 | A "TEST – please ignore" company tile on the live IE employers page | already there before this release (live data) | `platform_worker/src/render/pages.js:365-369` lists approved companies with no live job |

Decision: no rollback. Findings 1, 4 and 5 are open for the operator (H24).

## Left in production by the application check

1 closed internal test job on each board (id ending dde573b9033e), 2 application rows, 2 synthetic CV files, audit rows, 2 notification mails in the operator's own inbox (unread, untouched).
