# GreenJobs: every remaining client ask, minimised (Thu 26 Nov 2026)

Internal, never sent. Scope: every ask of Diana (accounts@gaiatalent.com, works **Wed and Thu only**), Keith (MD) and
Rashieda (staff) from now until after the switch planned for Thu 3 Dec 2026. Paths are relative to
`deliverables/greenjobs_migration_2026-11-06/`. The test applied to each ask: it stays only if it needs something only
the client holds (their login, a legal or business decision, money, a mailbox only they read).

Key to source abbreviations: **PC2** = `rethink_2026-11-24/PLAN_CONTINUITY_v2.md`; **CS** = `CLIENT_STEPS.json`;
**RB** = `ROLLBACK_RUNBOOK.md`; **TH** = `outbound_2026-11-26/THREAD_DIANA_2026-11-26.md`; **ED26** =
`outbound_2026-11-25/EMAIL_DIANA_2026-11-26.txt` (sent 26 Nov 10:18); **KD** = `outbound_2026-11-25/EMAIL_KEITH_DECISIONS.txt`;
**KB** = `outbound_2026-11-25/EMAIL_KEITH_BOTH.txt`; **RC** = `outbound_2026-11-25/EMAIL_RASHIEDA_COVER.txt`;
**SD26** = `outbound_2026-11-25/SOURCES_DIANA_2026-11-26.md`; **CD** = `outbound_2026-11-26/EMAIL_DIANA_CONFIRM_DNS.txt`;
**PS** = `replies_2026-11-20/SOURCE_strategies_2026-11-24.txt` (Paul, Strategies, 24 Nov).

Limits of the evidence:
1. The connected Gmail mailbox is a forward copy, so it has no prodcraft.fyi sent items. Whether KD, RC and the
   CHM/Mattinson notices were sent, and whether Rashieda replied, is **unverified**. The operator checks his sent folder
   before acting on rows R1, R2 and K8.
2. `CS` is stale: `step2_123reg` still reads `todo` (CD:6-9 shows all 8 changed), and it has no rows for the questions
   Diana answered at 10:45. `ask_lint.py` will not catch a re-ask of those (section 4 lists the rows to add).

## 1. Full table

Status words: **still needed**, **done** (evidence), **answered** (evidence), **operator does it** (how, with access
he holds), **drop** (why), **merge** (into which ask), **proposed drop** (overrides an operator ruling; operator confirms).

### Diana

| ID | Ask | Date in source | Why it was needed | Source | Status |
|---|---|---|---|---|---|
| D1 | Open GreenJobs' Cloudflare account, invite the operator | Mon 30 Nov | Hosting in the client's name | PC2:125, :129; Proposal s.03 step 3 | **done**: CS `cf_account`; operator is Administrator + R2 Admin + Workers Platform Admin (TH:13) |
| D2 | Buy Workers Paid, turn on R2 | Fri 27 / Mon 30 Nov | Production Worker, CV storage | PC2:190; `outbound_2026-11-25/EMAIL_DIANA_UPDATE.txt` ask 2 | **done** 25 Nov: invoice IN-90799247 $5 paid (CS `workers_r2_paid`). **Asked again after done** in the 14:52 email (R2 checkout steps), withdrawn 15:40 (`outbound_2026-11-26/EMAIL_DIANA_REPLY_1540.txt`:3) |
| D3 | Raise the operator's role to Administrator | Thu 26 Nov | Narrow roles cannot add domains | ED26:17-21 | **done**: TH:13 (Diana 10:27 screenshot) |
| D4 | Open Resend, buy Pro, invite operator as Member | Mon 30 Nov | Sign-in links and applications mail | `guides/resend_account.md`:21, :30 | **done** ("Resend done", SD26:6). Pro plan purchase not evidenced: see D24 |
| D5 | Step 1 screenshots, three registrars | Fri 27 Nov | Copy DNS before the move | guides Step 1 | **done** 25 Nov (CS `step1_*`). **Asked again after done** in the 14:52 email; Diana: "why step 1 again?"; withdrawn 15:40 |
| D6 | Step 2 nameservers, LetsHost | Tue 1 Dec 12:00 | Zone on Cloudflare | `outbound_2026-11-26/EMAIL_DIANA_GO_AHEAD.txt` | **done** 15:20 (CS `step2_letshost`) |
| D7 | Step 2 nameservers, Hosting Ireland | Tue 1 Dec 12:00 | as D6 | as D6 | **done** 15:41 (CS `step2_hosting_ireland`) |
| D8 | Step 2 nameservers, 123 Reg, 8 sector domains | Tue 1 Dec 12:00 | Sector redirects on Thu 3 | `outbound_2026-11-26/EMAIL_DIANA_REPLY_1552.txt` | **done** 16:23, all 8 at registry (`outbound_2026-11-26/SOURCES_CONFIRM_DNS.md` item 2; CD:6-9). waterjobsuk.com activation is Cloudflare's own check: **operator** watches it; CD already promised the confirmation |
| D9 | Forward the LetsHost zone file (ticket 8022211) | on arrival | Restore source | ED26:14 | **done** 11:02 (TH:15) |
| D10 | Forward the Hosting Ireland zone file (ticket 081720) | on arrival | 14 old-host certificate-validation CNAMEs cut off in screenshots (RB:59) | ED26:14; RB:59 | **Already asked twice** (25 Nov ticket step, 26 Nov ED26:14). Not needed for the switch: post-move check shows 0 differences on every mail record (`SOURCES_CONFIRM_DNS.md` item 6). **No new ask**: she forwards it if it comes |
| D11 | Does anyone use an email address on the 8 sector domains? | Wed 25 Nov | Mailbox check before NS move | `guides/123reg.md`:49 | **answered** 26 Nov 09:38: "no as I am aware" (SD26:8) |
| D12 | Inbox for applications when a job gives none | Mon 30 Nov / Wed 2 Dec | Apply routing | ED26:26; PC2:192 | **answered** 10:45: use the address in the company profile (TH:14) |
| D13 | End dates of banners and sponsorships, incl. Featured Employer, alert logo, Job of the week | Mon 30 Nov / Wed 2 Dec | Carry slots across | ED26:27; PC2:197 | **answered** 10:45: "set them up until the end of December 2027" (TH:14) |
| D14 | Do contact / Report a Concern / advertising form messages reach info@ or her inbox? | Wed 2 Dec | Form routing (E41) | ED26:28; PC2:196 | **answered** 10:45: "all info are redirected to Rashieda" (TH:14). Route all form mail to rashieda.ely@greenjobs.ie |
| D15 | Row count of the Jobs By Email report per site | Thu 26 Nov | Email-volume estimate for Keith (a) | `EMAIL_DIANA_UPDATE.txt` ask 3; PC2:121 | **operator does it**: he has the Strategies admin login (ED26:15) and can read the Download Reports page himself; DPA is signed (CS `signed_proposal_dpa`) |
| D16 | Forward one old-site alert email (and one application email after the DPA) | Wed 25 Nov | Map old unsubscribe URL (T8) | PC2:74, :191 | **operator does it**: sign his own address up to a job alert on the public old site and wait for one; the application-email format is not needed for the new site, **drop** that half. Never actually sent to Diana (final ED26 has no such item) |
| D17 | F-LOGIN: add an admin user for the operator if Strategies has not | Fri 27 Nov 09:00 | Login fallback | PC2:123, :194 | **drop**: admin login works (ED26:15) |
| D18 | F-RESEND: add Resend records at the current DNS host | Tue 1 Dec 12:00 | Fallback if NS late | PC2:133, :199 | **drop**: DNS is on Cloudflare; Resend records already added by the operator (CS `resend_domains`) |
| D19 | 123 Reg forwarding as fallback for sector domains | only if zones fail | Fallback | PC2:95, :200 | **drop**: all 8 zones on Cloudflare; redirects are Cloudflare Bulk Redirects the operator sets |
| D20 | Company details and registration number for the contracts | Thu 26 Nov | Contracting party | TH:7-8 | **done**: Diana supplied them (TH:7-8); both documents reissued and signed |
| D21 | November invoice payment (€600, by Mon 30 Nov) | Mon 30 Nov | Fee | `EMAIL_KEITH_BOTH.txt`; TH:9 | **done**: payment scheduled (TH:9); invoice sent 15:40 (CS `invoice_nov`) |
| D22 | Change the Resend plan (needs the card) if Keith picks a bigger plan | after Keith (a) | Member role cannot change payments (`guides/resend_account.md`:32) | PC2:131, :164 | **still needed, conditional**: only if Keith's answer needs a paid change. Diana's next working day is **Wed 2 Dec**. Merge D23 and D24 into it |
| D23 | Cloudflare Zero Trust (Access) set-up for the staff console, if Cloudflare requires a Super Administrator to choose the free plan | before Tue 1 Dec | Staff sign-in (`handover/ACCOUNTS.md`:19) | PC2:132 | **operator does it first** (Administrator "can edit subscriptions", SD26 fact 3; card already on file). **merge** into D22 only if Cloudflare refuses him |
| D24 | Which Resend plan is active (Pro or free)? | before Sat 28 Nov | Free tier caps daily mail; sign-in mail could stall on Thu 3 | `guides/resend_account.md`:21 | **operator does it**: check Resend Settings > Billing/Usage as Member. Only if not visible, one line inside D22 |
| D25 | Undo Step 2 at a registrar | only on DNS failure | Rollback | RB:25, :35, :50 | **contingency only, not an ask**. Fix in the Cloudflare zone first (RB:16). Diana is reachable Wed/Thu only, so plan on zone fixes |
| D26 | Open a GitHub organisation for the code handover | PC2: Mon 7 Dec email | Code ownership (PC2:98; agreement 8.2) | PC2:98 | **still needed, after the switch**: client account only she or Keith can create. Mon 7 is not a Diana day: **Wed 9 Dec** |
| D27 | Move or create the GA4 properties in the client's Google account | at account set-up | DPA Schedule 1 row 4 | `handover/RUNBOOK.md`:428-435 | **drop**: the live old sites already carry G-ZQPJGM484J (IE) and G-ZFW03XQE2N (UK), the IDs in `deliverables/greenjobs_redesign_2026-09-22/src/analytics.json`:4-5 (checked 26 Nov), so the client's existing property is reused |
| D28 | Ask Hosting Ireland to renew the `*.greenjobs.ie` certificate another way | decide before 20 Dec | Old host can no longer write `_acme-challenge` (RB:58) | RB:58 | **operator checks first**: watch certificate-transparency logs for a renewal on mail.greenjobs.ie by Fri 18 Dec. Only if none, one ticket ask to Diana on **Wed 16 Dec** (raise it before then if logs show a failure) |
| D29 | Remove "1% for the Planet" from the new site | n/a | Diana's request to us, 26 Nov 16:32 (Gmail "1% Planet") | Gmail thread 1a218b4301a9e57d | **not an ask**: operator does it; reply "done" is enough |
| D30 | Images Stream Basic subscription she bought | n/a | Not used by the plan (`outbound_2026-11-26/SOURCES_DIANA_1500_2026-11-26.md`:61-64) | same | **not an ask**: optional one-line FYI to Keith in K8 (it can be cancelled) |

### Keith

| ID | Ask | Date in source | Why | Source | Status |
|---|---|---|---|---|---|
| K1 | Sign the DPA | Thu 26 / Mon 30 Nov | Before any download | PC2:162 | **done** 11:03 (TH:16) |
| K2 | Sign the Proposal and Agreement | Mon 30 Nov | Contract | KB | **done** 11:03 (TH:16) |
| K3 | Company number, registered office | Mon 30 Nov | Contract | KB; `EMAIL_KEITH_DPA.txt` | **done**: supplied by Diana (TH:7-8) |
| K4 | Ask Strategies for an admin login | Thu 26 Nov | Report downloads | KD:20 | **done**: login works (ED26:15) |
| K5 | CV export date from Strategies | Wed 2 Dec | CVs into R2 | KD:21; PC2:176 | **answered**: Strategies' exports "for the afternoon of Thu 3 Dec" (KB:5). Settles go/no-go item 11 (PC2:258) on date |
| K6 | Forward the block to Paul, copying the operator | Wed 25 Nov | Strategies is Keith's supplier | KD:17 | **done**: Keith relayed Strategies' confirmation (KB:5) |
| K7 | Test-site sign-off | Fri 27 Nov | Design accepted | KB; facts F21 | **no ask left**: silence by Fri 27 counts as sign-off, already stated. Do not chase |
| K8 | (a) Email sending set-up and monthly cost | Mon 30 Nov | Money; sign-in and alert mail volume | PC2:15, :164; KD:27 (Sat 28 email promised) | **still needed**: one email Sat 28 Nov, one answer by Mon 30 Nov. Recommend only options that need no new account (a Resend plan change at most); the plan's Resend + SES split would add an AWS account, card and sandbox exit for Diana. Default until he answers: sign-in and application mail only, alerts held |
| K9 | (b) Alert subscribers with no recorded consent | Fri 27 Nov | Legal: DPA clause 5.2, Controller decides | PC2:15, :166 | **still needed, merge into K8** (KD:7 already tells him alerts wait for the Sat 28 email). Default: held, no mail |
| K10 | (c) Ask Strategies for a standby past Sun 6 Dec | Wed 25 Nov | Rollback after Sun 6 | PC2:16, :168 | **proposed drop, overrides ruling 5(c), operator to confirm**: the last rollback decision is Fri 4 17:00 (PC2:149) and Strategies keeps the old sites up to Sun 6, so the rollback window is covered without it. Never sent in KD (the final block has 3 items) |
| K11 | (c) Strategies keeps then deletes GreenJobs' data and confirms in writing | Wed 25 Nov | Data hygiene | PC2:185 | **proposed drop before the switch, operator to confirm**: it concerns Keith's own contract with Strategies; at most one FYI after Sun 6 |
| K12 | Approve the rollback rule (silence by Fri 27 = yes) | Fri 27 Nov | Speed of rollback | PC2:86, :169 | **proposed drop, operator to confirm**: the agreement s.03 already lets ProdCraft use its fallback; rollback is Cloudflare records the operator controls as Administrator. One FYI line in K8, no reply needed |
| K13 | Strategies: CV file count and size, sample index Wed 2 | Wed 2 Dec | CV checks | PC2:178 | **drop**: Paul refused "row counts, file manifests" (PS:17); operator counts files on receipt |
| K14 | Strategies: include Report-a-Concern uploads in the CV drop | Wed 2 Dec | Completeness | PC2:177 | **drop**: Paul offers "the actual CV files" only (PS:21) |
| K15 | Strategies: link expiry ≤ 72 h, password separately, keep files until receipt | Thu 3 Dec | Transfer security | PC2:179-180 | **operator does it**: answer in Paul's own thread if Paul writes to him (KD:17 copies him); else accept the delivery and confirm receipt. Not a Keith ask |
| K16 | Strategies: stop the old sites' alert and expiry mails at 17:00 Wed 2 | Wed 2 Dec | Avoid double senders | PC2:181 | **drop**: new alerts are held until K8/K9, so old alerts are the only alerts until Sun 6, which keeps service going |
| K17 | Strategies: list of unsubscribed and bounced people | before Thu 3 | Suppression | PC2:182 | **operator does it if possible**: check at discover whether the reports carry opt-out or bounce flags; if not, drop (alerts are held anyway) |
| K18 | Retention periods in writing | week of 7 Dec | Legal: DPA clause 5.1 | PC2:101 | **still needed, after the switch**: one line, Mon 7 Dec. Default until then: everything imported, nobody loses access |
| K19 | Does any recruiter post through idibu? | Wed 25 Nov | Feeds | `keith_pack_2026-11-20/QUESTIONS_FOR_KEITH_v5.txt` item 4 | **defaulted**: no answer by Wed 25 = no one; drop |
| K20 | Confirm the 8 sector domains forward | Wed 25 Nov | Sector redirects | `QUESTIONS_FOR_KEITH_v5.txt` FYI; `guides/123reg.md`:17 | **done in effect**: default stated, Diana moved them (D8) |
| K21 | Who opens the Cloudflare and Resend accounts | Tue 24 Nov | Accounts | `QUESTIONS_FOR_KEITH_v5.txt` item 2 | **done** (D1, D4) |
| K22 | Decide the greenjobs.ie certificate action with the operator | before 20 Dec | RB:58 | RB:58 | **operator does it** (D28); Keith only if a cost appears |
| K23 | Cancel the old hosting or registrar accounts | not before Thu 17 Dec | Rollback target (RB:61) | RB:61 | **not an ask now**: one FYI after Thu 17 Dec that cancelling is safe |
| K24 | Strategies "admin login by Thu 26" in the agreement s.03 step 2 | Mon 30 Nov | Contract step | Proposal s.03 | **done** (K4) |

### Rashieda

| ID | Ask | Date in source | Why | Source | Status |
|---|---|---|---|---|---|
| R1 | Forward the CHM Recruit and Mattinson notices (v2 after correction) | Wed 25 Nov | Tell self-posting agencies about Thu 3 | `outbound_2026-11-24/EMAIL_RASHIEDA_NOTICES.txt`; `outbound_2026-11-24b/EMAIL_RASHIEDA_CORRECTION.txt` | **Already asked twice** (24 Nov, then the correction). Sent status unverified. **Never re-ask**; if unforwarded, the agencies still sign in by link on Thu 3 |
| R2 | Cover Thu 3 Dec from 09:30: post the freeze backlog, answer access emails | Thu 3 Dec | Recruiters email her mailbox; staff time is the client's | RC:8; PC2:146, :208 | **still needed**: unless RC was sent and answered (operator checks), ask once in the Mon 30 email |
| R3 | Who reads info@greenjobs.co.uk? | with RC | UK sign-in help copy | RC:8 | **answered by Diana** 10:45: all info goes to Rashieda (TH:14). **Drop**; point the sign-in help copy (C4) at rashieda.ely@greenjobs.ie |
| R4 | Recovery list: confirm or correct each recruiter's sign-in address | Tue 1 Dec | Recruiters with no usable email (T6) | RC:9; PC2:135, :209 | **still needed, reduced**: list capped to active recruiters (PC2:73), each line shows the proposed address; she replies **only for wrong lines**. A line not answered falls back to the first-email ticket (PC2:135) |
| R5 | Try the staff console sign-in | Tue 1 Dec | Access code goes to her mailbox | RC:9; PC2:134 | **still needed, merge into R4** (same Mon 30 email) |
| R6 | Wed 2 16:00-17:00: sign in, see a test job, confirm a test application reached her inbox | Wed 2 Dec | Second checker | PC2:211-213 | **drop**: operator posts the test job and sends the test application to his own inbox; console sign-in is covered by R5 |
| R7 | Who covers if she is out? | Wed 2 Dec | Backup | PC2:213; go/no-go 16 | **merge into R2** (one line) |
| R8 | Thu 3 09:30 check: console, live jobs, test sign-in | Thu 3 Dec | Customer-side check | PC2:144 | **drop as a separate ask**: she is in the console for R2 anyway; operator runs the scripted checks |
| R9 | On rollback, re-key new-board jobs in the Strategies admin | only on rollback | T12 | PC2:93 | **operator does it**: he holds the Strategies admin login (ED26:15) |
| R10 | Answer access emails Thu 3 and Fri 4 | Thu 3 Dec | Mailbox only she reads | RC:8 | **part of R2** |

## 2. Final minimal list, per person

### Keith (2 asks: 1 before the switch, 1 after)
1. **Sat 28 Nov email, answer by Mon 30 Nov:** choose how the new sites send email, and its monthly cost; and say
   whether job-alert subscribers with no recorded consent get alerts. One reply covers both. Until he answers, only
   sign-in and application emails go out and alerts stay off. (Add as FYI, no reply needed: we roll back on our own
   rule until Fri 4 17:00; Images Stream Basic is not used and can be cancelled.)
2. **Mon 7 Dec, after the switch:** how long to keep old member records, in writing. Until then everything stays.

### Diana (0 asks before the switch unless one is triggered; 1 after)
1. **Wed 2 Dec, only if needed:** change the Resend plan with the GreenJobs card, if Keith's answer needs a bigger plan
   (and, only if Cloudflare refuses the operator, choose the free Zero Trust plan). If nothing is triggered, nothing is
   sent.
2. **Wed 9 Dec, after the switch:** open a GitHub organisation in GreenJobs' name and invite the operator, for the code
   handover.
3. **Wed 16 Dec, only if the certificate has not renewed:** open one Hosting Ireland ticket the operator writes.

### Rashieda (1 email, Mon 30 Nov)
1. **By Tue 1 Dec:** try the staff sign-in once, and reply only for recruiter addresses on the short list that are wrong.
2. **Confirm by Tue 1 Dec:** she covers Thu 3 Dec from 09:30 (jobs emailed after 17:00 Wed 2, access emails), and who
   covers if she is out. Skip this point if she has already answered RC.

Count: 64 rows. 13 left (8 of them merged into 6 sends), 3 of them conditional. 19 removed outright (dropped or done by
the operator). 32 already done, answered, defaulted, contingency-only or not an ask.

## 3. Never ask again (already done, already answered, or asked twice)

Asked twice already:
1. Diana, R2 / Workers Paid: done 25 Nov (IN-90799247), asked again 26 Nov 14:52, withdrawn 15:40.
2. Diana, Step 1 screenshots: done 25 Nov, asked again 26 Nov 14:52 ("why step 1 again?"), withdrawn 15:40.
3. Diana, Hosting Ireland zone file (ticket 081720): asked 25 Nov and 26 Nov (ED26:14). Never chase it.
4. Rashieda, CHM / Mattinson notices: sent 24 Nov plus correction the same day.

Done or answered (evidence in section 1):
1. Diana: Cloudflare account, operator's Administrator role, Workers Paid, R2, Resend account and invite, Step 1 for
   all three registrars, Step 2 for all 10 domains, LetsHost zone file, sector-domain mailboxes ("no"), company
   details and REG 615983, November payment, default application inbox (company-profile address), banner and
   sponsorship end dates (end of Dec 2027), form messages (all go to Rashieda).
2. Keith: DPA and Proposal signed (11:03), Strategies admin login, CV export date (afternoon of Thu 3 Dec), the Paul
   block, who opens the accounts, sector-domain forwarding, idibu (defaulted), test-site sign-off (silence = yes by Fri 27).
3. Rashieda: who reads info@ (Diana answered for her).

Register rows to add to `CLIENT_STEPS.json` so `ask_lint.py` blocks re-asks (operator; this report is read-only):
`step2_123reg` to `done` (evidence CD, `SOURCES_CONFIRM_DNS.md` item 2); new rows `default_apply_inbox`,
`banner_end_dates`, `form_routing`, `sector_mailboxes`, `company_details`, `nov_payment`, `strategies_admin_login`,
`cv_export_date`, `rashieda_notices`, each `answered`/`done` with the evidence above.
