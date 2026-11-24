# Final check: outbound_2026-11-25 (internal, never sent, not committed)

Checked Tue 24 Nov 2026 against the sources named in the brief and the code at HEAD (commits 203afed, bf34628, 77c0e9b).
W = `execution/gtm_client_workflows/greenjobs_redesign/`. Note: `SOURCES_all.md` describes an earlier draft (three decisions,
8-line Paul block, five Diana asks) and does not match the final texts; it was not used as evidence.

## Verdicts

| Email | Verdict | Blocking reason |
|---|---|---|
| 1 Keith | **FIX** (4 edits) | conditions read ambiguously; "a little more" is a guess; alert start depends on more than the plan; colleague SLA over-commits; DPA blocks on an unanswered question |
| 2 Diana | **FIX** (2 edits, 1 optional) | "fixed" contradicts Keith's conditional wording (she is cc'd and so is Keith); Tue 1 Dec domain deadline is in Keith's email but never told to Diana |
| 3 Rashieda | **FIX** (2 edits) | UK stuck users write to info@greenjobs.co.uk, not to her; she has no way yet to post on the new site and no route for access cases she cannot fix |

Send order unchanged: Keith first, then Diana (her text says "I've asked Keith"), then Rashieda.

## Verified true (no change)

1. Link-only sign-in in production: `PASSWORD_SIGNIN_ENABLED = "0"` (W/platform_worker/wrangler.toml:85); link single use, 15 minutes (W/platform_worker/src/accounts/core.js:19, :76-88), matching the v2 notices already sent.
2. "If that address no longer works, we fix it by hand": staff recovery flow exists (W/platform_worker/src/accounts/admin.js:90-127, POST /api/admin/accounts/recover).
3. Alerts held: production `ALERTS_ENABLED = "0"`, `LIST_MAIL_PROVIDER = "none"`, `ALERT_RECONFIRM_ENABLED = "0"`; importer default `--alert-policy hold` (W/accounts_import.py:780-781).
4. Credit balances move: Recruiters `JobCredits`/`CVCredits` etc. into `employer_entitlements` (W/accounts_import.py:538-541; W/platform_worker/src/accounts/entitlements.js:33).
5. CVs: joined by (site, CandidatePK) only; an imported CV never replaces a newer upload, it lands as `previous` (W/accounts_import.py:1578-1586). R2 is required (`ACCOUNT_CV_STORE = "r2"`, PLAN_CONTINUITY_v2 correction 8), so ask 2 to Diana is needed.
6. Paul block stays inside his email: admin login (implied, SOURCE_strategies:16), CV date and secure means (offered, :25-27), "including CVs uploaded with applications" stays within "CV files held within the system". No refused item (counts, manifests, passwords, schemas) is asked.
7. Keith was cc'd on Diana's accounts email of Tue 24 Nov (DECISION.md:109), so "my email to Diana of Tue 24 Nov" is fair to cite.
8. Format: no signature blocks, numbered points, no "-" bullets (the "---" lines are paste markers, not bullets). Keith email about 480 words, about 2.5 minutes.

## Email 1 (Keith): FIX

K1. Alert parenthetical. Imported sign-ups with no recorded consent stay held under `hold` whatever plan is chosen (W/accounts_import.py:16-18), so "start once the email plan is settled" can prove untrue and the Sat 28 email will need a second answer. Replace
`job alert sign-ups (alert emails start once the email plan below is settled),`
with
`job alert sign-ups (alert emails start once you have answered my email of Sat 28 Nov, below),`

K2. Email costs paragraph. "the switch month may need a little more" rests on a 5%-a-day guess (ENVIRONMENTS.md:236,241) and "is meant for" re-reads the proposal and both earlier emails, which said Resend sends applications and job alerts. Replace the whole paragraph with
`Email costs: the proposal has the $20 Resend plan (50,000 emails a month). Now that everyone signs in by an emailed link, and with daily job alerts, the site may send more than that. On Sat 28 Nov I'll send you the counts I have by then, with one recommendation and its monthly cost, for your answer by Mon 30 Nov.`

K3. Colleague logins. There is no admin screen to add a colleague: it is a manual database step by Debanjan (no route in W/platform_worker/src/index.js:154-198 writes `employer_accounts` except recovery). "Within one working day" is an open-ended SLA beyond the proposal's 2-business-day support term. Replace item 4 with
`4. Extra colleague logins on a recruiter account. The main contact's address moves; a colleague can ask us, and once the main contact confirms by email we add them.`

K4. Last paragraph: "by Mon 30 Nov" attaches only to Diana in the current wording; and the DPA by Thu 26 waits on Keith answering the entity question (he took a day last time, SOURCE_keith_2026-11-23). Replace the DPA paragraph with
`I'll send you a short data processing agreement to sign by Thu 26 Nov, as I'll handle members' data; I won't download anything until it is signed. Should it name GreenJobs Ltd or Gaia Talent Ltd? If I don't hear by 09:00 on Thu 26 Nov, I'll name GreenJobs Ltd, as on the sites.`
and the sentence starting "Thu 3 Dec holds if" with
`Thu 3 Dec holds if, by Mon 30 Nov, the agreement is signed, the admin login works and Diana has opened the Cloudflare and Resend accounts, and Diana's domain step (moving greenjobs.ie and greenjobs.co.uk to GreenJobs' Cloudflare account; the old sites keep working until Thu 3 Dec) is done by Tue 1 Dec. If any of these slips, I'll tell you that day.`

## Email 2 (Diana): FIX

D1. Paragraph 2 says "fixed"; Keith's email (she and Keith both read both) says it holds on conditions. Replace
`The switch date is fixed at Thu 3 Dec, so Mon 30 Nov is the latest I can work with.`
with
`Because Strategies switches the old sites off on Sun 6 Dec, the switch on Thu 3 Dec cannot move later, so Mon 30 Nov is the latest I can work with.`

D2. Keith's condition "domain step done by Tue 1 Dec" is not in any message to Diana (her guides say "within one working day" of the go-ahead). Replace ask 1 with
`1. Please open both accounts by Fri 27 Nov if you can, and by Mon 30 Nov at the latest. I set up the domain records and Resend the same day and send you the go-ahead email; nothing changes on the live sites until then. Step 2 of your domain guides then follows within one working day of that email, and by Tue 1 Dec at the latest.`

D3 (optional, recommended). Her 19 Nov email said "Jobs By Email has 13 on each site", which we read as 13 columns (SOURCE_diana:9). To stop a "I already told you 13" reply, in ask 3 replace `(Jobs By Email)` with `(Jobs By Email; the number of sign-ups, not the 13 columns in that file)`.

Possible question left open: "does R2 cost extra?" Cloudflare's published R2 free tier is 10 GB stored a month; the CV volume is unknown (Paul refused counts), so no figure is given. If Diana asks, answer with the free tier and that Keith is told before any charge.

## Email 3 (Rashieda): FIX

R1. On the UK site, a stuck user is told to write to info@greenjobs.co.uk, not to Rashieda (`SIGNIN_HELP`, W/platform_worker/src/accounts/routes.js:61). She also cannot add colleagues or change addresses herself. Replace item 1 with
`1. Could you cover Thu 3 Dec from 09:30? That means posting the jobs recruiters emailed you after 17:00 on Wed 2 Dec, and answering emails from anyone who cannot get access; send me any you cannot sort out and I'll fix them. I'll answer access emails with you on Thu 3 Dec. The UK site's sign-in page tells people to write to info@greenjobs.co.uk: do you see that inbox, or who does? A one-line reply to both is enough.`

R2. She is asked to post on the new site but nothing tells her how; the plan has a staff sign-in check with her on Tue 1 Dec (PLAN_CONTINUITY_v2:134). The Mon 30 list also depends on the Fri 27 data pull (DPA + admin login). Replace item 2 with
`2. On Mon 30 Nov I'll send you a short list of recruiters whose sign-in email needs confirming, and how to sign in to the new site's staff page. Each line of the list shows the address we hold; reply "ok" or give the right one. Could you reply, and try the staff sign-in, by Tue 1 Dec? If the list will be late, I'll tell you on Mon 30 Nov.`

## Operator risks (not email text)

1. DPA draft still has flags 1, 2 and 5 open (entity, SIRET/address, transfer mechanisms); it must be clean to go out Wed 25/Thu 26.
2. Colleague access is a manual D1 insert: write the runbook step (or a staff route) before Thu 3 Dec.
3. CV index "by email address" (block 2) is not supported by the importer, which accepts only CandidatePK (W/accounts_import.py:30-31). If Paul labels by email, a mapping step via the registration report is needed; test it before Wed 2.
4. If Keith does not answer the Sat 28 email by Mon 30, the default is sign-in and application mail on the $20 plan with alerts held; watch the monthly quota on switch week, because sign-in mail stops if it runs out.
5. Assumed sent: outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt (domain guides). STATUS_2026-11-24 said "tomorrow"; if it has not gone, D2's "Step 2 of your domain guides" needs it to go first.

## Re-check (Tue 24 Nov 2026, independent, against the files at 1f2960b)

Same constraints and sources as above. Each required fix compared word for word with the current text.

| Fix | Applied exactly? | Where |
|---|---|---|
| K1 alert parenthetical | Yes | EMAIL_KEITH_DECISIONS.txt:7 |
| K2 email costs paragraph | Yes | :27 |
| K3 colleague logins item 4 | Yes | :13 |
| K4 DPA paragraph + "Thu 3 Dec holds if" sentence | Yes | :25, :29 |
| D1 "cannot move later" | Yes | EMAIL_DIANA_UPDATE.txt:9 |
| D2 ask 1 with Tue 1 Dec | Yes | :12 |
| D3 (optional) 13 columns | Yes, applied | :14 |
| R1 item 1 with info@greenjobs.co.uk | Yes | EMAIL_RASHIEDA_COVER.txt:8 |
| R2 item 2 with staff sign-in | Yes | :9 |

New-problem scan:
1. No reversal of anything already sent; the only change to earlier emails ("day for day") is stated openly in both Keith's and Diana's texts, with the same reason (Sun 6 Dec switch-off).
2. Paul block unchanged from the verified version; nothing refused by Strategies is asked.
3. No cost figure from a guess: the only figure is the proposal's $20 / 50,000 plan; the recommendation is deferred to Sat 28 Nov.
4. Dates agree across all three: DPA and admin login Thu 26; Diana counts Thu 26 and Keith counts Sat 28; accounts Fri 27 / Mon 30; domain step and Rashieda reply Tue 1 Dec; switch Thu 3 Dec; CV export Wed 2 after 17:00.
5. Code still matches: `SIGNIN_HELP` uk = info@greenjobs.co.uk, ie = rashieda.ely@greenjobs.ie (W/platform_worker/src/accounts/routes.js:61).
6. Format: no signature block, numbered points, no "-" bullets (the "---" lines are paste markers). Keith 548 words including the paste-through Paul block, about 2.7 minutes; Diana 323; Rashieda 170.
7. Advice only (not blocking): Rashieda item 1 says both "send me any you cannot sort out" and "I'll answer access emails with you"; slightly repetitive, meaning is consistent.

Sequencing (confirmed by text dependencies):
1. Keith (EMAIL_KEITH_DECISIONS). Diana's update says "I've asked Keith to request it".
2. Diana's domain guides (outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt, not yet sent). Diana's update ask 1 cites "Step 2 of your domain guides"; the guides' "Step 2 waits for my go ahead email" matches.
3. Diana's update (EMAIL_DIANA_UPDATE, cc Keith and Rashieda).
4. Rashieda (EMAIL_RASHIEDA_COVER).

| Email | Re-check verdict |
|---|---|
| 1 Keith | **SEND** |
| 2 Diana update | **SEND**, only after the domain-guides email has gone |
| 3 Rashieda | **SEND** |

Operator risks 1 to 4 above still stand (DPA flags, colleague runbook, CV index by email, Sat 28 quota default); risk 5 is now resolved by the send order.

## Re-check 2 (Tue 24 Nov 2026, after the lens round; files after d31f571)

Same constraints and sources. Only the changed text was traced again; everything in Re-check 1 that is unchanged still holds.

New or changed claims, each traced:
1. Keith :7 "alert emails stay off until you have answered ... and then start in small batches": production alerts held (wrangler.toml `ALERTS_ENABLED="0"`); list stream has its own cap and a doubling ramp (W/platform_worker/src/mail.js:12-15, wrangler.toml `LIST_MAIL_DAILY_CAP`, `LIST_MAIL_RAMP_START`). True.
2. Keith :7 "we have asked for the night of Wed 2 Dec": matches Paul block item 2 (after 17:00 Wed 2, by 08:00 Thu 3).
3. Keith :20 "(or tell us if another route is easier)": an opening, not a new ask of Strategies; does not ask for anything Paul refused. OK.
4. Keith :25 DPA default GreenJobs Ltd unless told by 09:00 Thu 26: same rule as K4, shorter. OK.
5. Keith :29 "stays fixed", "my final checks passed on Wed 2 Dec", "I have a fallback for each of these": PLAN_CONTINUITY_v2.md:11 ("Thu 3 Dec is fixed ... we switch with the fallbacks below"), go/no-go and fallback column (:113, :268-270). Supported. "Fixed" now agrees with Diana :9, so the D1 conflict does not come back.
6. Diana :9/:12 09:00 Mon 30 and 12:00 Tue 1 Dec: stricter than, and consistent with, Keith's "by Mon 30 Nov" and "by 12:00 on Tue 1 Dec"; PLAN_CONTINUITY_v2 hard latest Mon 30 12:00 is still met.
7. Diana :12 "Step 2 of the Hosting Ireland and LetsHost guides (the nameserver change)": guides/hosting_ireland.md:30-32 and guides/letshost.md:7 (Step 2 = nameservers, within one working day of go-ahead). 123 Reg rightly excluded (waits for Keith on sector domains, per EMAIL_DIANA_GUIDES).
8. Diana :14 "total number of rows ... as shown on the Download Reports page ... please don't download the file": keeps the no-data rule (row counts allowed before the DPA, PLAN_CONTINUITY_v2:54); says Keith gets the plan Sat 28, same as Keith :27.
9. Diana :15 yes/no on rashieda.ely@greenjobs.ie as default apply inbox: still the open P3 question (PLAN_CONTINUITY.md:69), asked more answerably. Advice only: it names the .ie address for both sites while the UK sign-in help is info@greenjobs.co.uk; Diana can answer "no" or per site, so not blocking.
10. Rashieda :8/:9 wording ("on hand that morning", "as GreenJobs staff", "or says none"): no new commitment; R1 and R2 substance intact; info@greenjobs.co.uk still matches routes.js:61.
11. Format: no signature blocks, numbered points, no "-" bullets. Keith 580 words including the paste-through Paul block, about 2.9 minutes (at the top of the 2-3 minute limit; do not add more). Diana 339, Rashieda 174.

Sequencing unchanged: Keith, then EMAIL_DIANA_GUIDES (outbound_2026-11-24, not yet sent; Diana's update cites its Step 2), then Diana's update, then Rashieda.

| Email | Re-check 2 verdict |
|---|---|
| 1 Keith | **SEND** |
| 2 Diana update | **SEND**, only after the domain-guides email has gone |
| 3 Rashieda | **SEND** |

## Re-check 3 (Tue 24 Nov 2026, final texts)

Changed text only; the rest of Re-check 2 still holds. Rashieda's email is unchanged.
1. Keith :29 "I have a fallback for the admin login, the accounts and the domain step; if any of these slips, or the agreement is not signed, I'll tell you the same day and what it changes": now exact to the plan. Login, accounts and domain have named fallbacks (PLAN_CONTINUITY_v2:69, :113, :268-270); the DPA's scratch fallback was dropped (:54), and the text does not claim one. Fixes the slight over-claim in Re-check 2.
2. Keith :29 "(by 09:00)" after the accounts: matches Diana :9/:12 (09:00 Mon 30).
3. Keith :7 "(the block below asks for the night of Wed 2 Dec)": accurate to Paul block item 2; it is our ask, not a confirmed date.
4. Diana :7 "will not export their databases directly": consistent with Paul's reply (no database export; admin reports and one CV export offered).
5. Diana :15 "on both sites, or to another inbox? A one-line answer is enough": resolves the Re-check 2 advice note (per-site answer now invited).
6. Format unchanged and clean. Keith 599 words including the paste-through Paul block, about 3 minutes: at the limit, add nothing more. Diana 346, Rashieda 174.

Sequencing unchanged: Keith, EMAIL_DIANA_GUIDES, Diana update, Rashieda.

| Email | Re-check 3 verdict |
|---|---|
| 1 Keith | **SEND** |
| 2 Diana update | **SEND**, only after the domain-guides email has gone |
| 3 Rashieda | **SEND** |
