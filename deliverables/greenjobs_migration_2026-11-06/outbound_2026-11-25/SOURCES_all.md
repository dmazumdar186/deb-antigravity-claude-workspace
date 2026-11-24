# Sources: outbound_2026-11-25 (internal, never sent)

Paths relative to `deliverables/greenjobs_migration_2026-11-06/` (D) unless they start with `execution/` (W = `execution/gtm_client_workflows/greenjobs_redesign/`) or `deliverables/`. Web pages read 2026-11-24.

## Operator brief (24 Nov evening, verbatim intent)

OP-B1 Keith email structure, three decisions, recommendations (split; carry with unsubscribe; ask both), the Paul block items, the DPA by Thu 26 Nov, the "day for day" correction. OP-B2 Diana asks and dates (accounts by Fri 27 Nov if possible, Mon 30 latest; R2 + R2 role; two emails with headers by Wed 25; row counts by Thu 26; inbox/banner dates by Mon 30). OP-B3 Rashieda: cover Thu 3 Dec from 09:30; list answerable yes/no by Tue 1 Dec.

## External facts

| Fact | Source |
|---|---|
| Resend Pro $20 a month = 50,000 emails; Pro $35 = 100,000; Scale $1,150 a month = 2,500,000 (2.5 million) emails; overage $0.90 per 1,000 on Pro with pay-as-you-go | https://resend.com/pricing (read 24 Nov 2026) |
| Amazon SES outbound $0.10 per 1,000 emails, no monthly minimum (plus $0.12 per GB of attachments) | https://aws.amazon.com/ses/pricing/ (read 24 Nov 2026) |
| Cloudflare role name "Cloudflare R2 Admin": "Can edit Cloudflare R2 buckets, objects, and associated configurations." (also "Cloudflare R2 Read") | https://developers.cloudflare.com/fundamentals/manage-members/roles/ (read 24 Nov 2026) |
| Gmail "Forward as attachment" in the message's three-dot menu; Outlook "Forward as attachment" under More actions / Forward. Forwarding as an attachment keeps the full headers | Product UI, standard; not re-verified on a live account (flagged) |
| Art 28(3)(a)-(h) wording; (g) "at the choice of the controller, deletes or returns all the personal data" | https://gdpr-info.eu/art-28-gdpr/ (cited WA:79-80) |

## Arithmetic

1. Alert volume estimate: 76,191 digests a day x 30 = 2,285,730 a month, about 2.3 million (W/deploy/ENVIRONMENTS.md:233,241). It comes from a 7-member fixture (ENVIRONMENTS.md:225-227: "IE + UK = 7 members, 2 subscribers, 3 alerts"), so "rough estimate". "Likely lower": a digest with no new matching job is never sent; about 15 hand-posted jobs a month (ENVIRONMENTS.md:250; exec_panel.md:22-23).
2. SES at the top of the estimate: 2,285,730 / 1,000 x $0.10 = $228.57, about $230 a month.
3. One Resend plan covering 2,285,730: Scale 2.5M at $1,150 a month (ENVIRONMENTS.md:247-249; resend.com/pricing). Scale 1.5M ($825) is 785,730 short.
4. Resend for sign-in and application mail: normal months fit Pro $20 (50,000). Switch month: about 62,000 one-off sign-in links (ENVIRONMENTS.md:241) exceed 50,000, so Pro $35 (100,000) that month. Hence "$20, or $35 in the switch month".
5. "If the plan runs out, sign-in emails stop too": Resend's quota is shared by every email on the account (exec_panel.md:104-108; panel_A.md:10); without pay-as-you-go, Resend notifies and offers an upgrade (resend.com/pricing).

## EMAIL_KEITH_DECISIONS.txt

| Claim | Source |
|---|---|
| Subject "Re: GreenJobs migration – data exports and timing"; Keith forwarded Paul's reply | replies_2026-11-20/SOURCE_strategies_2026-11-24.txt:1 |
| Switch stays on Thu 3 Dec | rethink_2026-11-20/DECISION.md:117 (Operator rulings 24 Nov, 1: "3 Dec is fixed"); rethink_2026-11-24/PLAN_CONTINUITY.md:8 |
| Recruiters, candidates, profiles, jobs, applications, CVs and job alerts move | SOURCE_strategies:12 (recruiters, candidate registration details, profiles, jobs, job applications), :25 (CV files); outbound_2026-11-24b/SOURCES_KEITH_STRATEGIES.md:27 (job alerts: Jobs By Email report) |
| Everyone signs in by an emailed link | SOURCE_strategies:20 (no passwords); PLAN_CONTINUITY.md:25 (fact 8, emailed one-time link only) |
| 1. Passwords not carried; link replaces them | WORKAROUNDS_unmovable_data.md:39, :283 ("The link sign-in is the answer") |
| 2. Saved jobs not carried; members save again | WORKAROUNDS:186-187 (R7), :309 ("Not carried; low impact") |
| 3. Past screening answers and cover letters: partly, from application emails recruiters received | WORKAROUNDS:305, :308 ("Partial"); R3 :68-77 (emails sit in recruiters' own inboxes); exec_panel.md:175 |
| 4. Colleagues' recruiter logins rebuilt from who posted each job, confirmed by staff | WORKAROUNDS:145 (R8 `EditedBy` + per-job `Email`), :152-153 (only after staff confirm), :306 |
| 5. Contact form messages probably in GreenJobs' inboxes already | WORKAROUNDS:196, :201-202, :310 ("Probably yes") |
| 6. Credit history rebuilt from jobs report and invoices; balances move | WORKAROUNDS:257-258 ("The balances themselves already move"), :313 |
| Decision 1 by Mon 30 Nov | PLAN_CONTINUITY.md:69 (step 11, Resend plan decision Mon 30 Nov), :120 |
| Proposal: Resend $20 a month | deliverables/engagement_record_2026-11-20/B_greenjobs_redesign_proposal.md:52 ("Resend Pro $20/month"); 50,000 emails: ENVIRONMENTS.md:247 |
| 2.3 million, $35, $0.10 per 1,000, about $230, $1,150 for 2.5 million | Arithmetic 1-4; External facts |
| Split recommended, ramped | OP-B1; panel_A.md:14 (separate providers, SES); PLAN_CONTINUITY.md:97 (alerts ramp) |
| Option 3: consented only, real counts Sat 28 Nov | OP-B1; PLAN_CONTINUITY.md:67 (step 9, Sat 28 Nov real counts) |
| Decision 2 by Fri 27 Nov (before the Fri 27 baseline import) | PLAN_CONTINUITY.md:65 (step 7 baseline Fri 27 Nov); panel_C.md:74-80 (operator ruling needed); exec_panel.md:162-171 |
| Options: yes with unsubscribe / consented only / take data-protection advice | OP-B1 |
| Decision 3 by Wed 25 Nov | PLAN_CONTINUITY.md:60 (step 2, Keith forwards block Wed 25 Nov) |
| Keep the old sites a few days past Sun 6 Dec if final checks fail | OP-B1; PLAN_CONTINUITY.md:119 (Keith ask 4); exec_panel.md:42-48; Strategies switches off Sun 6 Dec: STATUS_2026-11-24.txt:6 |
| Keep GreenJobs' data until returned, then delete | WORKAROUNDS:12, :90-91; exec_panel.md:37-38 |
| Return to old sites only until 17:00 Fri 4 Dec | PLAN_CONTINUITY.md:83 (step 25, last rollback decision Fri 4 Dec 17:00), :102 (R10) |
| After that, only an earlier version of the new site | PLAN_CONTINUITY.md:103 (R11: Cloudflare rollback, Worker/Pages versions, D1 time travel; no rollback target after Sun 6 Dec) |
| Anything not carried is lost | WORKAROUNDS:9-11 (nothing lost for good before 6 Dec only if "keep" is asked) |
| Block 1: admin login both sites, debanjan@prodcraft.fyi, by Thu 26 Nov | outbound_2026-11-24b/SOURCES_KEITH_STRATEGIES.md:8 (OP2); PLAN_CONTINUITY.md:62 (step 4, Thu 26 Nov target); SOURCE_strategies:9,16 |
| Block 2: CV export after 17:00 Wed 2 Dec, by 08:00 Thu 3 Dec; indexed by site and member ID; files attached to applications | SOURCES_KEITH_STRATEGIES.md:7 (OP1); SOURCE_strategies:25,27; exec_panel.md:149 (site + CandidatePK); WORKAROUNDS:111-113, :292 (R9) |
| Block 3: how many CV files, total size | PLAN_CONTINUITY.md:117 |
| Block 4: secure download link | SOURCE_strategies:27 |
| Block 5: stop job-alert emails at 17:00 Wed 2 Dec | panel_C.md:89-90 (fix (a)) |
| Block 6: unsubscribed or bounced list | WORKAROUNDS:291 |
| Block 7: tell them by 17:00 Wed 2 Dec | PLAN_CONTINUITY.md:75 (step 17, go/no-go Wed 2 Dec 17:00) |
| Block 8 | WORKAROUNDS:290; exec_panel.md:37-38 |
| DPA by Thu 26 Nov | OP-B1; DECISION.md:56 ("The contract and DPA with Keith. The data downloads wait on them"); exec_panel.md:126-136 |
| GreenJobs Ltd or Gaia Talent Ltd | REVIEW_2026-11-16_keith_answers.md:27; DECISION.md:86; SOURCE_strategies:1 |
| Correction: accounts email said the date moves day for day | outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt:9; DECISION.md:117 |

## EMAIL_DIANA_UPDATE.txt

| Claim | Source |
|---|---|
| diana@greenjobs.ie, rashieda.ely@greenjobs.ie | replies_2026-11-20/SOURCE_diana_2026-11-19.txt:11 |
| Strategies will not export databases | SOURCE_strategies:5 |
| I run the admin download reports myself | SOURCES_KEITH_STRATEGIES.md:8 (OP2); SOURCE_strategies:16 |
| CV files sent once | SOURCE_strategies:25 ("only one export of the CV files for each of the two sites") |
| Need file storage on GreenJobs' Cloudflare account | PLAN_CONTINUITY.md:37 (fact 20), :39 (fact 22, no R2 step) |
| Correction "moves day for day"; date stays Thu 3 Dec | EMAIL_DIANA_ACCOUNTS.txt:9; DECISION.md:117 |
| Ask 1: Fri 27 Nov if possible, Mon 30 Nov latest; same-day setup | OP-B2; PLAN_CONTINUITY.md:64, :146 |
| Ask 2: R2, role "Cloudflare R2 Admin" | OP-B2; PLAN_CONTINUITY.md:124; developers.cloudflare.com roles page (External facts) |
| Ask 3: one application email + one job-alert email, full headers, by Wed 25 Nov; why (contents, unsubscribe link) | OP-B2; WORKAROUNDS:287-288 (settles E11, E34, E41; R11 unsubscribe URL pattern), :222 |
| Ask 4: row counts only, no data: Jobs By Email, Recruiters, one recent quarter of Members registration, by Thu 26 Nov; sizes the plan Keith decides Mon 30 Nov | OP-B2; panel_A.md:13; PLAN_CONTINUITY.md:69 |
| Ask 5: inbox when a job gives no address; banner and sponsorship end dates; Mon 30 Nov; from Monday's update | STATUS_2026-11-24.txt:16; DECISION.md:95 |

## EMAIL_RASHIEDA_COVER.txt

| Claim | Source |
|---|---|
| Cover Thu 3 Dec from 09:30: post jobs emailed after 17:00 Wed 2 Dec; answer access emails; confirm by reply | PLAN_CONTINUITY.md:134; :74 (freeze 17:00 Wed 2 Dec); outbound_2026-11-24b/NOTICE_CHM_v2.txt |
| I answer access emails with you Thu 3 and Fri 4 Dec | exec_panel.md:223-224 (Debanjan second responder 3-4 Dec) |
| List on Mon 30 Nov; yes/no per line; reply by Tue 1 Dec | OP-B3; PLAN_CONTINUITY.md:69 (step 11, list Mon 30 Nov), :73 (step 15, Tue 1 Dec), :133 |

## DPA_GREENJOBS_PRODCRAFT.md

Sources are cited inline in its "Operator flags". Data types: build/import/REAL_HEADERS_2026-11-19.json (six reports); SOURCE_diana_2026-11-19.txt:9. Data subjects about 178k members: PLAN_CONTINUITY.md:31. Security measures: PLAN/exec_panel.md:141-143 (encrypted local volume, checksum, logged deletion); handover/ACCOUNTS.md:51,57.

## Not verified

1. Gmail and Outlook menu labels for "Forward as attachment" (not checked on a live account).
2. Which company is the controller (asked of Keith).
3. Transfer mechanisms for Cloudflare, Resend and Amazon SES (DPA flag 5).
4. Whether the application email Diana forwards carries candidate personal data before the DPA is signed (exec_panel.md:126-136 makes the DPA a dependency of mailbox forwards; Diana's ask is due Wed 25, the DPA Thu 26). Operator's call.
