# GreenJobs priority matrix

First written 3 Dec 2026. Brought in line on 28 Dec 2026 with `MASTER_OPEN_ITEMS.md` at commit fb1d2c76 (called "the
tracker" below). The file keeps its old name because other documents link to it; the version of 3 Dec is in git history.
Internal: not to be sent to the client as it is.

**Where it stands.** The old matrix had 75 rows. 38 are closed, 33 are open, 3 have no evidence since 3 Dec, and row 40 was a duplicate of 35.
17 faults and tasks found since then are added as "new". Open now: 25 at P1, 19 at P2, 6 at P3.

## Scales

1. Severity: S1 = a group of users cannot do a core task, is told something false, or data can be lost. S2 = a core task
   works badly, or a paid feature does not work as sold. S3 = there is a workaround. S4 = looks only.
2. Priority: P1 = next release or next message. P2 = the release after that. P3 = planned with the client.
3. Effort: S = under an hour, M = half a day, L = a day or more. No row adds a cost for the client.
4. Who feels it: GJ = GreenJobs staff, Emp = employers, Cand = candidates.

Where the priority differs from the tracker, the tracker is right about its own rows; this file orders the work.

## Open, P1

| Row | Item | Who | Severity | Status and evidence | Tracker | Effort |
|---|---|---|---|---|---|---|
| new | Signed-in candidates apply as guests: the application is not linked to the account and the stored CV is not offered | Cand | S2 | 82 applications since 9 Dec, 0 linked (live count, 28 Dec) | G76 | M |
| new | One dead address pauses all sign-up mail for a day, and holds alert and newsletter confirmations | Cand, Emp | S1 | Paused on 14, 16, 18, 21 and 28 Dec. Fix being built | H29 | S |
| new | Job pages briefly answered HTTP 500 on both boards | Cand | S2 | 28 Dec, about 09:30 UTC, 4 page reads. Cause unknown: the token we have cannot read the logs | H28 | M |
| new | /uk/jobs/ timed out on 9 Dec for about 40 minutes | Cand | S2 | Cause unknown; points to a slow database or storage | G79 | M |
| 3 | Applications counted in the old admin but missing from its downloads (ie 224, uk 1,211 on 27 Nov) | GJ, Emp | S1 | No later evidence in the tracker. Whether the old admin can still be read was not checked | none | M |
| 25 | Restore drill on the database since the switch | GJ | S1 | Not done since the switch | C8 | M |
| 26 | Monitoring: alert on failure | GJ | S2 | The nightly check passes and has an alert step; the alert has not been seen arriving on a real failure. No tracker row for an alert on server errors | C5, H20 | S |
| 32 | UK-wide and Remote are one combined option in the job form | GJ, Cand | S2 | Several regions per job works (48 live jobs). The raw "\|\|" is gone: 0 of 163 ie and 0 of 169 uk jobs, 28 Dec. The split is being built | H21, G17 | S |
| 54 | Employers cannot upload their own logo | GJ, Emp | S2 | Staff upload is live; the employer half is not built | F5 | M |
| 55 | Client build list: clicks and reports, banners, attachments, job reference and the rest | GJ | S2 | Open. Company picker, staff create company, staff logo upload and several regions are built | A11 | L |
| 58 | CV attached to every application mail | GJ, Emp | S2 | The on-site form is proven, ie and uk, 28 Dec. Other apply paths not tested | A4 | S |
| 59 | Migrated employers can sign in | Emp | S2 | Tracker row closed on the operator's word; no click-through evidence. Test cases J2-SIGNIN-001 and 002 never run | B3 | S |
| 62 | Job description spacing | All | S3 | A 0 px gap on 21 of 163 ie and 36 of 169 uk pages, 25 Dec | A3 | S |
| 65 | Reply owed: is a CV visible when none was attached? | GJ | S3 | Reply not sent | A5, F14, G45 | S |
| 43 | AWS backup guide | GJ | S3 | Not sent | A10 | S |
| 71 | Invoice for the payment received 30 Nov, with the company details asked for | GJ | S3 | No evidence that an invoice was sent | G56 | S |
| new | Mail kinds never seen in a real inbox: job alert, expiry reminder, newsletter, company approved | All | S2 | 28 Dec: four other kinds were seen | B7 | S |
| new | Isolation of CVs between employers, proven on live | Emp, Cand | S1 | Passed on staging; by hand on live for uk only | B6 | S |
| new | No welcome mail after a candidate registers | Cand | S3 | Not built | B8 | S |
| new | Test site set up like the live site | GJ | S2 | 37 values and 7 settings still differ (24 Dec); tracker priority P0 | C2, H13 | M |
| new | All release pipelines green | GJ | S2 | Open; tracker priority P0 | C3 | M |
| new | Edge cases of company, logo and job create run by a person | GJ | S2 | Not run | H5 | M |
| new | Cloudflare accepts TLS 1.0 and does not check the origin certificate | All | S2 | Open | F8 | S |
| new | UK application mail is sent from the .ie mail domain | Emp | S3 | Open | F9 | S |
| new | Sitemap lists 34 addresses without www, 17 of them for the other board | GJ (search) | S3 | Seen 24 Dec | F28 | S |

## Open, P2

| Row | Item | Who | Severity | Status and evidence | Tracker | Effort |
|---|---|---|---|---|---|---|
| 27 | Mail checks: the domain policy only monitors | All | S3 | SPF and DKIM done (D5). DMARC still p=none with no reports | D4 | S |
| 7 | No click counter or statistics for advertisers | GJ, Emp | S2 | Not in the code | A11, G28 | M |
| 8 | No job reference field | GJ, Emp, Cand | S2 | Old references are shown to employers; new jobs have no field | A11, G12 | M |
| 14 | No job attachments | GJ, Emp | S3 | Not in the code | A11, G15 | M-L |
| 15 | Sectors: at most 3 per job, no "Conservation" | GJ | S3 | Client decision open | A11, G13 | S-M |
| 17 | Candidates cannot edit what an alert searches for | Cand | S2 | The account changes frequency and removes alerts; no edit of the criteria in the code read | none | M |
| 18 | Imported alerts without recorded consent are held | Cand | S2 | Waiting on the client | G62 | S |
| 30 | How long applications, CVs and sign-in tokens are kept | GJ | S2 | No clean-up code in the Worker | row 68, A12 | M |
| 68 | CV retention period | GJ | S3 | Waiting on the client | A12, G54 | S |
| 37 | Sign-in links are recorded in Cloudflare logs | Cand, Emp | S2 | By code still so: logging is on for every request and the request address is not left out | none | S |
| 35 | Banner ads link off the site and clicks are not counted | GJ | S3 | Client decision. Row 40 was the same item | A11 | S |
| 63 | Footer wording | GJ | S4 | Text is live; two labels missing, next release | A6 | S |
| 67 | Support ticket export, 12 months | GJ | S4 | Open | G53 | S |
| 69 | Test data left in production | GJ | S3 | Waiting on the operator's word | A13, H16, G55 | S |
| 72 | Answer owed: can the newsletter replace Constant Contact? | GJ | S4 | No answer found | G57 | S |
| new | A closed job stays in search for up to 5 minutes | Cand | S4 | Open | B12 | S |
| new | A registration link was opened twice by itself and made a duplicate company | Emp, GJ | S3 | Cause unknown | B13 | S |
| new | "Apply on ..." label overflows its button | Cand | S4 | Open | F18 | S |
| new | Staff sign-out leaves the old session accepted | GJ | S2 | Known fault, own release (test case J1-SIGNIN-007) | tracker header, 22 Dec | S |

## Open, P3

| Row | Item | Who | Severity | Status and evidence | Tracker | Effort |
|---|---|---|---|---|---|---|
| 16 | Imported jobs on both boards are separate copies | GJ | S3 | Not re-checked since 3 Dec | none | M |
| 21 | Employers cannot add colleagues | Emp | S3 | Staff can (accounts page); employers cannot | none | M |
| 22 | CV search shown to employers whose account does not include it | Emp | S3 | Not re-checked since 3 Dec | none | S |
| 31 | Accessibility and speed baselines | Cand | S3 | Measured 7 Dec (B9_parity_measurement_2026-12-07.md); not repeated | none | M |
| 56 | Payment by card | GJ, Emp | S3 | Waiting on the client for a provider | A12, G31 | M |
| 64 | Branding across channels | GJ | S4 | Waiting on the operator: scope and price | A9, G42 | L |

## Not known

These rows of 3 Dec have no later evidence, so they are neither open nor closed until someone checks.

| Row | Item | Severity | What is missing |
|---|---|---|---|
| 4 | Sector sites may hold sign-ups or CVs outside our archive | S1 | No later evidence in the tracker |
| 23 | Members who no longer know their email on file | S3 | Staff can recover an account; the member's own route was not re-checked |
| 28 | Support mailboxes named on the sign-in pages exist and are read | S2 | No later evidence in the tracker |

## Closed

"On the operator's word" means the tracker holds no test result for it.

| Row | What works now | Evidence or tracker row |
|---|---|---|
| 1 | Candidates can register; no false "we have emailed you" | Released in B5; `self_registration_b5.test.mjs` |
| 2 | Companies can register; staff can create a company and its login | B5; `create_company.test.mjs` |
| 6 | Featured logos stay on the site | G11 |
| 9, 39 | Company pages come from live data | F25, released 11 Dec |
| 10, 61 | Editor toolbar; cursor no longer jumps | A2, on the operator's word 25 Dec |
| 11, 33 | Saved jobs follow the account; a removed job stays removed | B5 and B5.1; `self_registration_b5.test.mjs`, `main.test.js` |
| 12 | Account mail cannot be used to flood an address | B5; daily limits tested. Its later side effect is H29, above |
| 13 | Consent and approval mail texts are true | B5 |
| 20 | Old candidate links lead to the account page | Four old addresses answer 301 on both boards, 28 Dec |
| 24 | Privacy page no longer describes the old site | 28 Dec: 0 mentions of passwords or "no CV database" on either board |
| 29 | Home job links point to live jobs | F28 (1): 0 of 16 missing, 24 Dec |
| 34 | Employers with 0 credits see the right message | B5.1; `b51_employer_states.test.mjs` |
| 36 | Dead imported jobs closed | 3 Dec; G25 |
| 38 | Jobs close at the right hour | B5.4; G35 |
| 41 | Filter on job names | B5.4; G24 |
| 42 | Counts match the list | B5.4; G26 |
| 44, 48, 76 | Questions answered: sector criteria, editing a posted job | G4, G8, G16, G61 |
| 45 | Titles without "&amp;" | G5 |
| 46 | Copy a job | G6 |
| 47 | Copied test job closed | G7 |
| 49 | Old CV exports imported | A1, on the operator's word 25 Dec. The board split of the files is still in progress (F12) |
| 50 | Salary insights | G20 |
| 51 | B Corp logo | A7, 27 Dec |
| 52, 53 | Why GreenJobs text; advertiser logos above Latest roles | G22, G23, 27 Dec |
| 57 | Staff receive their sign-in code | G32, 28 Dec. Why Cloudflare's own codes went missing is still open (D2) |
| 60 | Fonts and sizes | H22, 28 Dec |
| 66 | Download of new sign-ups | A15, 24 Dec |
| 70 | Files on support tickets | G52, 27 Dec |
| 73 | 1% for the Planet removed | G58, 28 Dec |
| 74 | Application address fallback | G59 |
| 75 | Banners to the end of 2027 | G60 |
| 77 | Sector domains forward | G63 |

## Questions only the client can answer

1. Row 15: more than 3 sectors per job? Is "Conservation" a sector of its own or part of Ecology?
2. Row 18: do we send imported alert subscribers without recorded consent one mail to confirm, or leave them off?
3. Rows 7, 14 and 35: do they want statistics, attachments and tracked banners back?
4. Row 68: how long do we keep CVs?
5. Row 56: which payment provider?

## Which client request belongs to which row

G numbers are the requests in section G of the tracker.

| Ask | Row | Ask | Row | Ask | Row | Ask | Row |
|---|---|---|---|---|---|---|---|
| G1 | 43 | G13 | 15 | G25 | 36 | G37 | 61 |
| G2 | 2 | G14 | 10 | G26 | 42 | G38 | 62 |
| G3 | 15 | G15 | 14 | G27 | 54 | G39 | 58 |
| G4 | 44 | G16 | 48 | G28 | 7 | G40 | 63 |
| G5 | 45 | G17 | 32 | G29 | 39 | G41 | 51 |
| G6 | 46 | G18 | 49 | G30 | 55 | G42 | 64 |
| G7 | 47 | G19 | 36 | G31 | 56 | G43 | 54 |
| G8 | 44 | G20 | 50 | G32 | 57 | G44 | 58 |
| G9 | 2 | G21 | 51 | G33 | 58 | G45 | 65 |
| G10 | 9 | G22 | 52 | G34 | 59 | G46 | 2 |
| G11 | 6 | G23 | 53 | G35 | 38 | G47 | 54 |
| G12 | 8 | G24 | 41 | G36 | 60 | G48 | 66 |

Added 7 Dec: G49 49 | G50 49 | G51 2 | G52 70 | G53 67 | G54 68 | G55 69 | G56 71 | G57 72 | G58 73 | G59 74 | G60 75 | G61 76 | G62 18 | G63 77 | G64 2.

Requests after 7 Dec (G65 to G80) have no row of 3 Dec. G67 to G71, G73, G74 and G78 are done or sent. G76 and G79 are in the
P1 list. G65 (a reply on ticket logging) and G75 (promises made on 9 Dec) are open. G66, G72 and G80 wait on the
client or a customer. G77: the imported CVs match one to one; showing all of them is tracked under H17.
