# Skeptic review of the 25 Nov drafts (internal, never sent)

Written Tue 24 Nov 2026 for the operator. Paths are relative to `deliverables/greenjobs_migration_2026-11-06/` (D).
SRC-S = `replies_2026-11-20/SOURCE_strategies_2026-11-24.txt` (line numbers of the pasted file). KE / DE / RE = the
three drafts in this folder. Not committed.

## Verdict

| Email | Verdict | Why |
|---|---|---|
| KE (Keith) | **Change** | Block asks Paul for 4 things he refused or never offered; decisions 1 and 2 can wait for real counts (ask once, Sat 28); decision 3 and the $1,150 / 2.3 million figures should not go at all; the "recovered" list makes guesses that Fri 27's export may reverse. |
| DE (Diana) | **Change (small)** | Correction worded so it cannot reverse again; drop ask 3 (we can get an alert email ourselves); narrow ask 4 to one number; add the yes/no "can you add an admin user" (protects the 3 Dec path if Paul is slow). |
| RE (Rashieda) | **Keep** | Both asks are durable and need notice. One wording fix only. |

## 1. Paul block, line by line (against SRC-S)

| # | Draft line (short) | Against Paul's email | Call |
|---|---|---|---|
| 1 | Admin login on both sites for debanjan@ by Thu 26 Nov | **Implied fine**: "These exports can be run by anyone with the appropriate admin access, so you're free to run them as often as you need" (SRC-S:16). He did not offer to create one, but it is the only way to use what he offered. | **Keep**, reword to tie it to his own words. Essential. |
| 2a | CV export after 17:00 Wed 2, delivered by 08:00 Thu 3 | **Explicitly offered**: one export per site, "let me know which date ... I'll check developer availability" (SRC-S:25,27). An overnight window needs a developer out of hours; likely pushback. | **Keep, reword**: give the date and the preferred window, ask him to confirm. Our plan already tolerates Fri 4 12:00 (PLAN_CONTINUITY_v2.md:142). |
| 2b | Index each file by site and member ID or email | **Not mentioned**, but any file export has names; low-cost. | **Keep** (needed to match CVs safely, PLAN v2:90). |
| 2c | Include files attached to applications, if you hold them | **Not mentioned**; he limited the exception to "the actual CV files held within the system" (SRC-S:25). | **Reword** to stay inside his offer: "all CV files, including CVs uploaded with applications". |
| 3 | How many CV files and their total size | **Previously refused**: "We don't supply ... table-level row counts, file manifests" (SRC-S:18). | **Drop.** We count on receipt. |
| 4 | Secure download link | **Explicitly offered**: "agree on a secure means of supplying those files" (SRC-S:27). | **Keep**, name the recipient. Essential. |
| 5 | Stop the old alert emails 17:00 Wed 2, restart after a rollback | **Not mentioned**; asks for operational work on a platform they are switching off. Posting freezes at 17:00 Wed 2, so old digests have few or no new jobs to send. | **Drop** from the block. If needed, Debanjan raises it directly once Paul is replying to him. |
| 6 | Unsubscribe / bounce list | **Previously refused** in effect: "These are the only data export options available within the system" (SRC-S:18). Our opt-out default (WORKAROUNDS:R10, built) covers the risk. | **Drop.** |
| 7 | Old sites running a few days past Sun 6 Dec | **Not mentioned**; extends a paid service Keith is cutting. Old sites run to Sun 6 anyway, so rollback to them exists without this. | **Drop** (and drop KE decision 3). |
| 8 | Keep GreenJobs' data until the move is confirmed, then delete | **Not mentioned**; a normal controller instruction, costs Strategies nothing, and it is the only line that is irreversible if not asked (WORKAROUNDS:9-12). | **Keep, one short line.** Operator's call; it is the one optional item. |

### Trimmed block (4 lines)

```
1. Please create an admin login on greenjobs.ie and greenjobs.co.uk for debanjan@prodcraft.fyi by Thu 26 Nov, so he can run the Download Reports exports you described.
2. For the one CV file export per site, our preferred date is Wed 2 Dec: run after 17:00 and delivered by 08:00 on Thu 3 Dec if your developer can, otherwise as early as possible on Thu 3 Dec. Please include all CV files, including CVs uploaded with applications, each named or listed by site and member ID or email address.
3. Please send the files by a secure download link to debanjan@prodcraft.fyi.
4. Please keep GreenJobs' data after the sites go off until Keith confirms the move is complete, then delete it.
```

## 2. Keith: each decision, now or later?

| Item | Needed now? | Reversal risk in the draft | Call |
|---|---|---|---|
| Decision 1, email sending | **No.** Nothing is bought before Mon 30; default until he answers is sign-in and application mail only, alerts held (PLAN v2:131). | High. "2.3 million" is 3 alerts in a 7-member test file x 177,778 members (W/deploy/ENVIRONMENTS.md:225-233); the same file says the real month is lower because a digest with no new match is never sent and about 15 jobs a month are hand-posted (:250). The real figure could be a fraction of that, which would make $230 SES and $1,150 Resend both wrong. SES also means a new AWS account in GreenJobs' name, a card, and an AWS approval to leave its sandbox, none of which the draft mentions (a later "one more account" would be another reversal). "$35 in the switch month" rests on a guessed 5% of members signing in each day (ENVIRONMENTS.md:236). Showing $1,150 to a client cutting costs is concern 3 exactly. | **Defer** to one email on Sat 28 Nov with the real alert count and one cheapest option, answer by Mon 30. Today: one plain heads-up line, no figures. |
| Decision 2, alerts without recorded consent | **No.** The importer holds them silently until he answers (PLAN v2:67, C2); the first digest is Fri 4 at the earliest (PLAN v2:147). | Medium: the number of affected people is unknown until Sat 28, and the answer may change decision 1's volume. | **Defer** into the same Sat 28 email (two choices, one email, counts attached). |
| Decision 3, standby past Sun 6 and keep-then-delete | Standby: **no** (see block item 7). Keep: goes in the block as one line. | High: "return to the old sites only until 17:00 Fri 4 Dec" is our own internal cut-off (PLAN v2:149), not a Strategies fact; "anything not carried is lost" reads as alarm. | **Drop** decision 3 and that paragraph. |
| Forward the block to Paul | **Yes, now.** Admin login is on the critical path (hard latest Mon 30 12:00, PLAN v2:120). | Low once trimmed. | Keep; ask Keith to copy Debanjan so Paul can answer practical details directly. |
| DPA, which company | **Yes, now.** Every download waits on it (PLAN v2:14,54). | Low. "By Thu 26" is tight if it goes Wed; state it plainly. | Keep. |
| What moves / does not | Yes (Paul's answer changed it). | "Applications move" over-promises: the report holds only job, date, name, email (WORKAROUNDS table E11). Items 3-6 of the draft list are guesses: screening answers and cover letters "partly, from application emails" (unverified: the application email has not been seen), colleagues' logins "rebuilt from who posted each job, confirmed by staff" (EditedBy values not read until Fri 27; adds staff work), contact forms "probably" in inboxes (unconfirmed), credit history "rebuilt ... we will confirm the balances with you" (new work for Keith; PLAN v2:68 moved the rebuild after 7 Dec and 4.2 dropped the invoices ask). | Say only what is certain: what moves, and what does not. Access for colleagues matches the CHM/Mattinson notices already sent. |
| Date rule correction | Yes: QUESTIONS_FOR_KEITH item 3 (Sun 22) and the Diana accounts email both said "moves day for day". | "The date stays Thu 3 Dec" is not unconditional: no admin login or no signed DPA by Mon 30 12:00, or nameservers after Tue 1 12:00, still stop it (PLAN v2:54,120,129-130). Saying "stays" and then moving it would be a third reversal. | State the conditions once, as facts. |

## 3. Diana and Rashieda

DE:
1. Ask 1 (accounts Fri 27 if possible, Mon 30 latest): keep. One date everywhere (PLAN v2:79).
2. Ask 2 (R2 + "Cloudflare R2 Admin"): keep; role name verified on Cloudflare's roles page (SOURCES_all.md).
3. Ask 3 (forward a job-alert email with headers): **drop**. We can sign a ProdCraft test address up for a daily alert on greenjobs.ie and greenjobs.co.uk today and read the headers ourselves tomorrow. It costs Diana nothing and gives the same unsubscribe pattern and Return-Path. (Delete the test sign-ups from the import, or flag them, before Fri 27.)
4. Ask 4 (row counts): **narrow** to the Jobs By Email total per site. It is the one number that sizes the email decision; members (177,778) are known (ENVIRONMENTS.md:229); recruiters and registrations come from our own baseline on Sat 28. Undated Jobs By Email may time out (PLAN v2:61), so accept the total the page shows.
5. Ask 5 (default inbox, banner end dates): keep; a repeat of Monday's ask, not new.
6. Add one yes/no: can the admin area add a user? If yes, it is the fallback if Paul has not created the login by Fri 27 (PLAN v2:69,123).
7. Opening paragraph: "(Keith is asking)" claims Keith's action before he has taken it; reword.
8. Correction: reword so it is a durable fact, not a new promise.

RE: keep both asks now (a morning's cover needs notice; the Mon 30 list is a heads-up). Only change: none needed;
"I'll answer access emails with you on Thu 3 Dec" is true and smaller than the plan (Thu 3 and Fri 4), so it cannot
over-promise. The plan's extra asks (Wed 2 checks 16:00-17:00, who covers if she is out) can go in the Mon 30 list email.
Residual: if the date moves (conditions in section 2), her day moves; the 24 Nov notice already promised to tell her straight away.

## 4. Every statement that could later prove wrong

| # | Draft | Statement | Rests on | Risk |
|---|---|---|---|---|
| 1 | KE | Daily alerts could reach 2.3 million emails a month | 7-member fixture ratio x members (ENVIRONMENTS.md:225-233) | High |
| 2 | KE | SES about $230 a month | Item 1 x $0.10/1,000 | High (volume); omits AWS account and sandbox approval |
| 3 | KE | Resend $35 in the switch month | 62,000 sign-in links from a 5%/day guess (ENVIRONMENTS.md:236,241) | Medium |
| 4 | KE | One Resend plan $1,150 for 2.5 million | Pricing true; need unproven | High (alarm) |
| 5 | KE | Return to the old sites only until 17:00 Fri 4 Dec | Internal plan cut-off (PLAN v2:149) | High (Strategies runs to Sun 6) |
| 6 | KE | After that, only an earlier version of the new site, anything not carried is lost | PLAN v2:71; WORKAROUNDS:9-11 | Medium |
| 7 | KE, DE | The date stays Thu 3 Dec | Operator ruling 24 Nov; but PLAN v2:54,120,129-130 keep hard latests | High if unqualified |
| 8 | KE | Applications move | Report holds 8 columns, no answers or letters (WORKAROUNDS E11) | Medium (Keith reads "everything") |
| 9 | KE | Screening answers and cover letters partly recovered from application emails | No application email seen yet (SOURCES_all "Not verified" 4) | Medium |
| 10 | KE | Colleagues' logins rebuilt from who posted each job, confirmed by staff | EditedBy not read until Fri 27 (WORKAROUNDS:4.3) | Medium |
| 11 | KE | Contact form messages probably in GreenJobs' inboxes | Unasked question (PLAN v2:4.2 item 2) | Medium |
| 12 | KE | Credit history partly rebuilt; we confirm balances with you | WORKAROUNDS (c); PLAN v2:68 moved it after 7 Dec | Medium |
| 13 | KE | CVs move if Strategies runs its export on the date | Paul has not confirmed a date (SRC-S:27) | Low (worded conditionally) |
| 14 | KE | Admin login by Thu 26 Nov | One day after Keith forwards | Medium (fallback Fri 27, Mon 30) |
| 15 | KE | DPA signed by Thu 26 Nov | Not yet sent; Keith took a day to forward to Strategies last time (SOURCE_keith_2026-11-23) | Medium |
| 16 | KE block | CV export after 17:00 Wed 2, by 08:00 Thu 3 | Developer availability unknown (SRC-S:27) | Medium |
| 17 | DE | I set up the domain records and Resend the same day | Our own work; R2 role must be on the invite | Low |
| 18 | DE | Row counts from Download Reports | Jobs By Email may time out undated (PLAN v2:61) | Medium |
| 19 | DE | Gmail / Outlook "Forward as attachment" menu labels | Not checked live (SOURCES_all "Not verified" 1) | Low (ask dropped) |
| 20 | RE | List of recruiters on Mon 30 Nov | Needs the Fri 27 baseline, which needs DPA + login (PLAN v2:126) | Medium; if late, say so on Mon 30 |

## 5. Proposed minimal texts

### KE (to Keith)

```
Subject: Re: GreenJobs migration – data exports and timing

Hi Keith,

Thanks for Paul's reply. The switch stays planned for Thu 3 Dec.

What moves: recruiters, candidates, profiles, jobs, job alerts, recruiters' credit balances, and applications (who applied to which job, and when). CVs move if Strategies runs its one export on the date we ask; anyone who changes their CV after 2 Dec uploads it again. Everyone signs in by a link emailed to their account address.

What does not move, because the reports do not hold it:
1. Passwords.
2. Candidates' saved jobs.
3. Answers to screening questions and cover letters.
4. Extra colleague logins on a recruiter account. The main contact's address moves; a colleague who emails us gets access the same day.
5. Messages sent through the site's forms.
6. The history behind each recruiter's credit balance.

Could you send Paul the block between the lines below, copying me, so he can reply to me on the practical details? It can be pasted as it is.

---
1. Please create an admin login on greenjobs.ie and greenjobs.co.uk for debanjan@prodcraft.fyi by Thu 26 Nov, so he can run the Download Reports exports you described.
2. For the one CV file export per site, our preferred date is Wed 2 Dec: run after 17:00 and delivered by 08:00 on Thu 3 Dec if your developer can, otherwise as early as possible on Thu 3 Dec. Please include all CV files, including CVs uploaded with applications, each named or listed by site and member ID or email address.
3. Please send the files by a secure download link to debanjan@prodcraft.fyi.
4. Please keep GreenJobs' data after the sites go off until Keith confirms the move is complete, then delete it.
---

I'll send you a short data processing agreement to sign by Thu 26 Nov, as I'll handle members' data; I won't download anything until it is signed. Should it name GreenJobs Ltd or Gaia Talent Ltd?

Email costs: the $20 Resend plan in the proposal covers sign-in and application emails. Daily job alerts may need more. On Sat 28 Nov I'll send you the real subscriber count with one recommendation and its monthly cost, for your answer by Mon 30 Nov.

One change to my emails of Sun 22 and Tue 24 Nov: they said the switch moves day for day if something on our side is late. Because Strategies switches the old sites off on Sun 6 Dec, it cannot move later. Thu 3 Dec holds if, by Mon 30 Nov, the agreement is signed, the admin login works and the two accounts are open. If any of these slips, I'll tell you that day.

Thanks,
```

Notes for the operator: "Sun 22" refers to QUESTIONS_FOR_KEITH item 3; "Tue 24" is the Diana accounts email (check Keith was copied; if not, say "my email to Diana of Tue 24 Nov"). "Credit balances move" rests on RH:20-34 (`JobCredits`, `CVCredits`). The colleague-access line matches the CHM/Mattinson v2 notices already sent. Block line 4 is the one optional line.

### DE (to Diana)

```
To: diana@greenjobs.ie
Cc: keith@gaiatalent.com, rashieda.ely@greenjobs.ie
Subject: GreenJobs: accounts update and a few asks

Hi Diana,

What changed since my accounts email of Tue 24 Nov: Strategies will not export their databases. I'll run the admin download reports myself once Strategies gives me a login (I've asked Keith to request it), and Strategies will send the CV files once, so they need file storage on GreenJobs' Cloudflare account.

One change to that email: it said the switch moves day for day if the accounts open later. Because the old sites go off on Sun 6 Dec, it cannot move later, so Mon 30 Nov is a firm latest.

Asks:
1. Please open both accounts by Fri 27 Nov if you can, and by Mon 30 Nov at the latest. I set up the domain records and Resend the same day and send you the go-ahead email; nothing changes on the live sites until then.
2. When opening Cloudflare, please also turn on R2 (file storage) and add the role "Cloudflare R2 Admin" to my invite. The CV files from Strategies are stored there.
3. By Thu 26 Nov, if you can: the number of Jobs By Email rows on each site, from Download Reports. The number only, no data. If the page shows a total, that is enough. It sizes the email plan I'll recommend to Keith.
4. Yes or no: can the admin area of the old sites add a new user? If yes, I'll only ask you to add one if Strategies has not by Fri 27 Nov.
5. Still open from Monday, by Mon 30 Nov: which inbox receives applications when a job gives no address, and the end dates of the current banners and sponsorships.

Thanks,
```

### RE (to Rashieda): send as drafted

No change. The two plan extras (Wed 2 checks between 16:00 and 17:00, who covers if she is out) go in the Mon 30 list email.

## 6. Defer, with the date and the trigger

1. Email sending plan and alerts without recorded consent: one email to Keith on Sat 28 Nov, with the real counts and one recommendation each; answer by Mon 30 Nov. Until then: sign-in and application mail only, alerts held (built default).
2. Stopping the old sites' alert emails, the unsubscribe/bounce list, the old sites running past Sun 6: not asked. If the first alert email we receive shows a real duplicate risk, Debanjan raises the alert stop with Paul directly once Paul is replying to him.
3. CV count and size: counted on receipt.
4. Job-alert email headers: we sign up a ProdCraft test address on both old sites today (operator action; remove the test rows before import).
5. Rashieda's Wed 2 checks and cover question: in the Mon 30 list email.
6. The Wed 25 status needs a short "What changed" block too: STATUS_2026-11-24 said "our request asks for their first full copy on Fri 27 Nov" and STATUS_2026-11-23 said alerts "go on from the switch"; both are now out of date (the second only if Keith delays decision 1).
