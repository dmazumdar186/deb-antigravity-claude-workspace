# Workarounds for data the Strategies reports do not carry

Written Tue 24 Nov 2026 (internal, never sent). Switch Thu 3 Dec; Strategies turns the old sites off Sun 6 Dec.
Paths are relative to `deliverables/greenjobs_migration_2026-11-06/` (D) unless they start with `execution/` (W =
`execution/gtm_client_workflows/greenjobs_redesign/`). RH = `build/import/REAL_HEADERS_2026-11-19.json`; INV =
`build/import/DATA_INVENTORY_2026-11-21.md`; ACC = `qa/ACCEPTANCE_CHECKLIST.md`; SRC-S =
`replies_2026-11-20/SOURCE_strategies_2026-11-24.txt`.

**Bottom line.** Searching every route found a way to recover all or part of every item except password hashes. Each
route is cheap but slow, and most need a person at GreenJobs. Nothing is lost for good before 6 Dec if two actions
start this week:
1. Ask Strategies (through Keith) to **keep** the data after the sites go off and return it under GDPR Art 28(3)(g).
2. Run a **read-only survey of the admin area** on the first admin sign-in.

Three items turned out smaller than they looked:
1. Alert frequency is not a choice members make on the live site.
2. Credit history can be rebuilt from the Jobs report and GreenJobs' own invoices.
3. Suppression can be made safe by default without any file from Strategies.

## 1. What the reports actually hold (Step 1, verified from source)

I ran a keyword scan over all 12 header lists (6 reports × 2 sites). The keywords were cover, letter, message, answer,
question, saved, wish, favou(r)ite, shortlist, folder, user, login, submission, enquir(y), concern, unsub(scribe),
bounce, complain(t), suppress, freq(uency), credit, history, password and hash. The only hits are `JobCredits` and
`CVCredits` (RH:33-34, UK :228-229), which are **current balances**.

| # | Item | In the CSVs? | Nearest columns that do exist (evidence) | What it is today (evidence) |
|---|---|---|---|---|
| E11 | Answers to screening (filter) questions | **No** | Job Applications has only `JobPk, ApplicationDate, JobTitle, JobRef, CompanyName, Name, CandEmail, ExpiryDate` (RH:188-197; UK :383-392) | Recruiters set "filter questions" on jobs and see the answers with each application (INV:43, INV:46 PRIV; ACC:70) |
| E16 | Extra user logins on a recruiter account | **No** | Recruiters: one `email` (RH:9), one `contactName` (RH:13), plus `expiryEmail` (RH:10). Jobs: a per-job `Email` (RH:149) and `EditedBy` (RH:171) | "Manage Users": several usernames and passwords per company (INV:51; INV:91; ACC:75) |
| (e) | Recruiter usernames | **No** | None. Recruiters sign in with a username (`strClientLoginUsername`, INV:45) | Login names are read by `account_login_names` (W/platform_worker/src/accounts/routes.js:182), which is empty without a file |
| E34 | Cover letters | **No** | None (RH:188-197) | Not known whether they are typed text or uploaded files (INV:114) |
| E37 | Candidates' saved jobs (wish list) | **No** | None | `jobWishList.asp` behind sign-in (INV:39; USER_IMPACT_DIFF:51). The importer expects `CandidatePK, JobPK, DateAdded` (W/accounts_import.py:57-60; IMPORT_MAPPING.md:303) |
| E41 | Stored form submissions (contact, Report a Concern with file upload, advertising enquiries) | **No** | None | `grievance-form.asp` has a file field `cvfile` (INV:44); the advertising form has a checkbox list (INV:55); ACC:100 |
| (a) | Unsubscribes, bounces, complaints | **No**, but opt-out flags exist | Registration: `Marketing` (RH:57), `Consent` (RH:62), `HasJobsByEmail` (RH:61). Profile: `bMarketing` (RH:87), `bnew_marketingVal` (RH:91), `bActive` (RH:90). Jobs By Email rows (RH:173-186) | "Unsubscribe from the email" and alert cancellation (INV:41-42); INV:128 "An unsubscribed person could be mailed again" |
| (b) | Job alert send frequency | **No column, and no setting found on the live site** | Jobs By Email has 13 columns and none of them is a frequency (RH:173-186; SRC-diana:43) | The alert form fields are `strKeywords, lstJobType, lstIndustrySector, lstJobCategory, lstRegion, lstVicinity, lstPreferredSalary`, with no frequency field. The site says alerts go out "on a daily basis" (INV:40) |
| (c) | Recruiter credit history | **No**. Balances only | `JobCredits, CVCredits, FeaturedAllowance, AdAccess, AdExpiry, CVAccess, CVExpiry` (RH:20-34). Jobs: `ClientFK, LiveDate, CreateDate, FeaturedAdvert, PremiumJob` (RH:131-138) | The "Job Credit History" report in the recruiter area (INV:49, INV:94). Payments are offline, by invoice and Revolut (INV:100; REVIEW_2026-11-16_keith_answers.md:25) |
| (d) | Recruiters' saved-candidate folders | **No** | `CVAccess, CVExpiry, CVCredits` (RH:28-34) | "Manage Folders" (INV:52; INV:96). CV search is "not currently something that we offer for purchase" (INV:53) |
| PW | Passwords and hashes | **No**, refused | None | SRC-S:20 "we also don't export member or recruiter passwords (including password hashes)"; ACC:86 |

No item on the list is in the CSVs, so none of them moves by the standard route.

**What the admin area shows has never been seen.** The page flow in `W/strategies_export_config.json:2` is
"GUESSES: nobody has seen the Strategies admin yet" (`verified: false`). The bot's `--discover` mode records only the
structure of the Download Reports page (W/strategies_export_bot.py:9-10). Nobody has a map of the other admin pages.
Signing in needs a code sent by email (W/strategies_export_config.json:22-29). OP2 asks Strategies for an admin login
for Debanjan (outbound_2026-11-24b/SOURCES_KEITH_STRATEGIES.md:8).

## 2. The routes (Step 2)

Each route is defined once here. Section 3 scores each route for each item.

1. **R1. Read-only survey of the admin area, then scripted capture.** On the first admin sign-in, record only the link
   map: page names and URLs, no data. Look for application detail, recruiter detail and users, wish lists, enquiries,
   unsubscribes or email logs, "log in as recruiter or member", and any report builder.
   1. If a page shows the item, an authenticated Playwright script can read it at a slow pace, one record per page.
   2. **Legal basis.** GreenJobs is the controller of its own data, and Strategies says "anyone with the appropriate
      admin access" may run exports "as often as you need" (SRC-S:16). Reading the admin pages with GreenJobs'
      permission is the same access, automated.
   3. **Risk.** Strategies' terms are unseen. A crawl of about 180k members (INV:27) could trip rate limits or look
      like an attack. Keep the pace at about 1 request per second, outside 09:00-17:00 UTC (as the bot already does for
      profiles, W/strategies_export_bot.py:8), and tell Paul first.
   4. **Time.** About 1-2 days of build once the pages are known. A 30k-page run takes about 8 hours.
2. **R2. Sign in as the user (impersonation).** Works only if the admin area has a "login as" button, which R1 will
   show. Strategies' public feature page names no such feature
   ([strategies.co.uk/job-board-features](https://www.strategies.co.uk/job-board-features/)). Without it, R2 needs
   users' passwords, which we will not ask for (see PW).
3. **R3. Email trails already in mailboxes GreenJobs owns.** Applications go to "an email or an ATS link" per client
   (REVIEW_2026-11-16_keith_answers.md:23).
   1. Most live jobs are Gaia Talent's own (REVIEW:24; SRC-diana:39), so Gaia's inbox already holds their
      application emails.
   2. info@ and diana@ / rashieda@ probably receive form submissions, and possibly new-registration and new-application
      copies. **Not yet seen.**
   3. The mail is with Hosting Ireland, not Strategies (USER_IMPACT_DIFF:85), so GreenJobs can export it at any time
      by IMAP, Thunderbird or an mbox export, before or after 6 Dec.
   4. For applications to *other* recruiters, the emails sit in those recruiters' own inboxes, or in their ATS when the
      job has an `AppLink` (RH:153).
4. **R4. Legal instruction from the controller (operator and Keith decide; offered as an option only).**
   1. Under GDPR / UK GDPR Art 28(3)(g), the processor "at the choice of the controller, deletes or returns all the
      personal data to the controller" ([gdpr-info.eu/art-28-gdpr](https://gdpr-info.eu/art-28-gdpr/)).
   2. Art 28(3)(e) obliges the processor to help the controller answer data-subject requests (same source).
   3. Art 20 portability is a right of the data subject against the controller
      ([gdpr-info.eu/art-20-gdpr](https://gdpr-info.eu/art-20-gdpr/)). GreenJobs cannot use it against Strategies.
      Its use here is that a member's own portability request flows through 28(3)(e).
   4. **What it can compel:** the personal *data*. That covers cover letters, answers, saved jobs, form messages, users'
      names and emails, folders, and the suppression list. It does not cover schemas or code. Paul's refusal is
      about "databases, database schemas, site files or system code" (SRC-S:5), not about named personal-data fields.
   5. **Timing:** Art 28 sets no deadline, and the DPA or contract between GreenJobs and Strategies has not been seen
      in the repo. Delivery before 6 Dec is unlikely if Strategies resists.
   6. **The useful part is "keep":** a written instruction now **not to delete** at switch-off, and to keep the data
      until it is returned. That turns 6 Dec from a cliff into a soft date.
   7. **Tone:** a polite controller instruction from Keith, citing the clause, never a threat. This is the operator's
      call.
5. **R5. Paid one-off extract.** Strategies already does a manual CV export with developer time (SRC-S:25). The ask is
   one CSV per named item, with the columns already specified in IMPORT_MAPPING.md:299-313. Strategies' own site
   offers "Full data … migration" to boards moving *onto* its platform (job-board-features page above), so the skill
   exists in-house. Cost is unknown; a guess is £300-£1,000 of developer time, to be quoted. Needs Keith to approve
   the spend.
6. **R6. Members rescue their own data before 6 Dec.** Recruiters and members can still sign in to the old sites until
   the switch-off. A plain service notice by Wed 25 or Thu 26 Nov could say:
   1. "Download your applications and CVs."
   2. "Note your saved jobs and folders."
   3. "Tell us your colleagues' emails."

   Moving their own data is lawful for the person and costs nothing. The weak point is low uptake.
7. **R7. After the switch, customers redo it themselves.** Saved jobs are saved again, colleagues are invited again,
   and new applications answer new questions. The cost is friction and a support load.
8. **R8. Rebuild from columns we do have.** Per-job `Email` and `EditedBy` (RH:149,171); job counts per `ClientFK` and
   month; GreenJobs' invoices; the flags `Marketing`, `Consent` and `bnew_marketingVal`; and whether a Jobs By Email
   row exists.
9. **R9. Ride along on the CV export Strategies already agreed.** The developer is already pulling files. Ask that
   files uploaded with applications (cover letters, if they are uploads) and Report-a-Concern uploads come in the same
   secure drop. It is one sentence in the request. Strategies may still say no.

## 3. Per item: routes scored, then the recommendation

Key: **Works** = yes / partial / no; **<6 Dec** = can it finish before the switch-off; **Who** = who must act.

### E11. Answers to screening questions

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal / ToS risk |
|---|---|---|---|---|---|---|
| R1 admin application pages | partial (only if admin shows answers) | yes, if found by about Fri 27 Nov | us, after OP2 | 1-2 days | none | low (owner's access); rate limits |
| R3 application emails | partial (Gaia's own jobs; others only in recruiters' inboxes, if the emails carry answers) | yes | Diana / Rashieda export; us to parse | 0.5 day | none | none |
| R4 Art 28(3)(g) return | yes | unlikely | Keith → Strategies | £0 | none | none (lawful instruction) |
| R5 paid extract | yes | possible | Keith, Strategies | quote | none | none |
| R6 recruiters save their own | partial | yes | recruiters | £0 | mild (a notice) | none |
| R7 re-ask on new jobs only | no (past answers) | n/a | n/a | n/a | low | n/a |

**Recommendation.**
1. First, today: open one existing Gaia Talent application email (R3) and check whether it includes the answers and the
   cover letter. That one look decides whether R3 is worth running.
2. In parallel, R1 survey on the first admin sign-in.
3. R4 "keep" plus R5 as the full fix.

Past answers matter mainly for jobs that are still live. Those expire within weeks, so the real exposure is short.
New jobs on the new board have no screening questions: `apply.js` has no question field, and the
`application_answers` table is fed only by an import (W/platform_worker/src/routes/applications.js:70).

### E16. Extra recruiter users, and (e) recruiter usernames

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal / ToS risk |
|---|---|---|---|---|---|---|
| R1 admin recruiter detail / users page | yes, if shown | yes | us | 0.5-1 day | none | low |
| R8 `EditedBy` + per-job `Email` → candidate users per `ClientPK` | partial (only users who posted or edited a job; `EditedBy` values unseen, they may be usernames) | yes, from Fri 27 Nov's export | us | 0.5 day | low (staff confirm before granting access) | none |
| R6 notice to the main contact: "reply with colleagues' emails" | yes for active firms | yes | main contacts; staff | £0 | low | none |
| R7 main contact or staff adds users after the switch | yes | after | staff | £0 (an `employer_accounts` row per email + employer, W/platform_worker/src/sql_0003.js:88) | friction | none |
| R4 / R5 users file `ClientPK, username, email, name` | yes | unlikely / possible | Keith, Strategies | £0 / quote | none | none |

**Recommendation.** R8 + R6 now, R7 as the safety net, R1 if the users page exists.

1. **Never grant access to a derived email automatically.** A job contact email is not proof of a login. A derived
   email becomes a user only after the main contact or staff confirms it.
2. **Usernames are not needed.** Sign-in is now by emailed link to an email address
   (qa/evidence/signin_link_only_2026-11-24.md:5-6). The one fix is wording: the sign-in page should say "use your
   email address, not your old username".
3. **What makes this smaller than it looks.** Only 2 recruiters post for themselves today (CHM Recruit and Mattinson;
   REVIEW:21), so few firms have extra users in active use.

### E34. Cover letters

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal / ToS risk |
|---|---|---|---|---|---|---|
| R3 application emails | partial (Gaia's jobs certain if the email carries the letter; others in recruiters' inboxes) | yes | Diana / Rashieda | 0.5 day | none | none |
| R9 with the CV file drop | yes if letters are uploads | yes (2-3 Dec) | Keith asks Strategies | £0 (agreed job) | none | none |
| R1 admin application view | partial | yes | us | in E11's R1 | none | low |
| R4 / R5 | yes | unlikely / possible | Keith, Strategies | £0 / quote | none | none |
| R6 recruiters download from their own area | yes for their own jobs | yes | recruiters | £0 | low | none |

**Recommendation.** R3 (check one email today) + R9 (one line added to the CV request) + R4 "keep".

New applications on the new board keep a cover note (`cover_note`, W/platform_worker/src/routes/apply.js:91), so the
gap covers historic applications only.

### E37. Saved jobs

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal / ToS risk |
|---|---|---|---|---|---|---|
| R1 admin wish lists (if any) | partial | yes | us | 0.5 day | none | low |
| R2 "login as member" to read `jobWishList.asp` | yes, if the feature exists | no for 180k members; yes for a sample | us | high | none | **high**: bulk impersonation looks like abuse; do not do it at scale |
| R8 Jobs By Email as a stand-in | no (alerts are searches, not saved jobs; they already move) | n/a | n/a | n/a | n/a | n/a |
| R6 notice "note your saved jobs" | partial | yes | members | £0 | low | none |
| R7 save again after the switch (signed-in saving exists: W/platform_worker/src/accounts/routes.js:417) | yes | after | members | £0 | low: most saved jobs point at roles that close within weeks | none |
| R4 / R5 `CandidatePK, JobPK, DateAdded` | yes | unlikely / possible | Keith, Strategies | £0 / quote | none | none |

**Recommendation.** R7, with one line on the first sign-in page ("Saved jobs from the old site did not carry over;
save them again here"), plus R4 / R5 if Keith wants it.

The importer is ready the moment a file arrives (`--saved-jobs-csv`, W/accounts_import.py:26,1502). Saved jobs lose
their value fast: a saved job is mostly a live role, and live roles turn over within weeks.

### E41. Stored form submissions

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal / ToS risk |
|---|---|---|---|---|---|---|
| R3 the info@ / staff inboxes that receive form emails | **probably yes** (forms normally email staff; not yet seen) | yes, and after | Diana / Rashieda (IMAP export or forward) | £0-0.5 day | none | none |
| R1 admin enquiry inbox, if one exists | partial | yes | us | 0.5 day | none | low |
| R9 Report-a-Concern uploads with the CV drop | partial | yes | Keith → Strategies | £0 | none | none |
| R4 / R5 | yes, if Strategies stores them | unlikely / possible | Keith, Strategies | £0 / quote | none | none |

**Recommendation.** R3. Ask Diana one question: "Do contact, concern and advertising forms arrive in info@ or your
inbox?" If yes, the data already belongs to GreenJobs and nothing is lost on 6 Dec. Strategies said only the reports
exist (SRC-S:18); stored copies may not exist at all.

### (a) Unsubscribes, bounces, complaints (highest priority)

The legal duty first. The person who sends must not mail anyone who opted out. The ICO says to keep a suppression list
rather than delete
([ICO: respect people's preferences](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/direct-marketing-guidance/respect-peoples-preferences)).
An email that asks people to opt back in **is itself marketing**. The ICO fined Flybe £70k and Honda £13k in 2017 for
exactly that ([Lewis Silkin](https://lewissilkin.com/en/insights/ico-fines-flybe-and-honda)). So a "please re-consent"
campaign to people with no consent is **not** a lawful workaround. An administrative notice with no promotion is a
service message and is allowed
([ICO: identify direct marketing](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/direct-marketing-guidance/identify-direct-marketing/)).

| Route | Works | <6 Dec | Who | Cost | Customer risk | Legal risk |
|---|---|---|---|---|---|---|
| R8a opt-out flags: an explicit 0 in `Consent` or `Marketing` excludes; the newsletter needs a recorded 1 (built: W/strategies_import.py:566-575; W/accounts_import.py:17-20) | **yes for unsubscribes**, *if* the old site's unsubscribe sets these flags (to confirm in the first real export) | yes | us | built | none | low |
| R8b alerts follow the Jobs By Email rows: a cancelled alert probably has no row, so it is not imported (W/accounts_import.py:14-16) | likely yes for alert unsubscribes | yes | us | built | none | low |
| R8c account deletions (`membership-cancellation.asp`, INV:42) are absent from every export, so they are never mailed | yes | yes | n/a | £0 | none | none |
| R10 conservative default: send no newsletter until the opt-in is recorded as 1, and send alerts only to rows with consent (both built, as above) | yes | yes | us | £0 | some opted-in people with blank flags get no newsletter | lowest |
| R11 old unsubscribe links keep working: alert emails people already hold carry unsubscribe URLs on the same domains, which move to the new site at the switch. Map the old URL pattern to the new unsubscribe handler. Only `/membership-cancellation.asp` is mapped today (W/ops/redirects.py:137) | yes, catches opt-outs *after* the switch | yes (needs one old alert email to learn the URL pattern) | Diana / Rashieda forward one alert email; us | 0.5 day | none | lowers risk |
| R12 bounces: send the first mail as a staged service notice ("the site changed, sign in with a link"), not marketing. The new sender suppresses hard bounces before any alert or newsletter goes out | yes for hard bounces | yes (3-5 Dec) | us; Keith approves the text via /redteam | sending-plan cost | low | none (service message) |
| R13 check the bounce path: if the old Return-Path is a greenjobs address, bounces already sit in a GreenJobs mailbox (SPF lets Strategies send for both domains: build/dns/ZONE_INVENTORY_2026-11-20.md:33,44) | unknown, one header check | yes | Diana / Rashieda forward one alert email | £0 | none | none |
| R4 suppression list under Art 28(3)(g), presented as a **compliance need** (GreenJobs cannot honour objections without it; Art 21(3)) | yes | possible: the strongest legal case in this list | Keith → Strategies | £0 | none | none |
| R5 paid `Email, Type, List, Date` file (format: IMPORT_MAPPING.md:313) | yes | possible | Keith, Strategies | quote | none | none |
| Complaints (spam reports): the feedback loops belong to Strategies' sending servers | only via R4 / R5 | unlikely | Strategies | n/a | low with R10 in place | low |

**Recommendation.**
1. Keep R10 (already the build's rule) and R8a-c.
2. Add R11 and R12.
3. Ask for the list under R4 framed as compliance, with R5 as the paid fallback.

With R10 in place, a missing file does not create a send to an opted-out person, provided the old unsubscribe action
cleared `Marketing` or deleted the alert row. **Verify that rule on Fri 27 Nov's export:** count members with
`Marketing=0` and members with `HasJobsByEmail=1` but no alert row, before the first send.

### (b) Job alert send frequency

| Route | Works | <6 Dec | Who | Cost | Risk |
|---|---|---|---|---|---|
| R8 every alert is daily: the alert form has no frequency field and the site promises "daily" (INV:40) | yes | yes | built ("Jobs By Email rows are daily (as live)", W/accounts_import.py:13-14) | £0 | low |
| R1 check the admin for a per-alert frequency | confirms | yes | us | minutes | none |

**Recommendation.** Treat this as **no gap**. Frequency is not a member choice on the live form. Confirm in the R1
survey.

### (c) Recruiter credit history

| Route | Works | <6 Dec | Who | Cost | Risk |
|---|---|---|---|---|---|
| R8 usage per recruiter per month, rebuilt from Jobs (`ClientFK`, `LiveDate`, `FeaturedAdvert`, `PremiumJob`); balances from Recruiters (RH:20-34) | partial (jobs posted, featured and premium per month; not credit grants or adjustments) | yes | us | 0.5 day | low |
| R8 purchases from GreenJobs' own invoices (offline, INV:100) | yes for purchases | yes | Diana | £0 | none |
| R6 recruiters download their own "Job Credit History" | yes | yes | recruiters | £0 | low |
| R1 / R4 / R5 | yes | possible | us / Keith | as above | none |

**Recommendation.** Use R8. Diana's invoices hold the purchases and the Jobs report holds the spending, so the history
can be rebuilt. The balances themselves already move (INV:93).

### (d) Saved-candidate folders

| Route | Works | <6 Dec | Who | Cost | Risk |
|---|---|---|---|---|---|
| Check whether they are used at all: CV search is not sold (INV:53), and the import asserts `CVAccess` off or `CVExpiry` past (INV:97) | decides whether this is a real gap | yes, Fri 27 Nov export | us | built | none |
| R6 the two self-posting firms save their folders | yes | yes | CHM, Mattinson | £0 | low |
| R4 / R5 folders file (`--cv-folders-csv` built, W/accounts_import.py:22) | yes | possible | Keith, Strategies | £0 / quote | none |

**Recommendation.** Check the `CVAccess` / `CVExpiry` assertion first. If no recruiter has CV access, folders can only
hold applicants, whom recruiters also hold in their own email. Then **no route is needed** beyond R6 for the two
self-posting firms.

### PW. Passwords

| Route | Works | Verdict |
|---|---|---|
| Emailed sign-in link (built: W/platform_worker/src/accounts/core.js, single-use, 15 min, signin_link_only_2026-11-24.md:3-6) | yes | **ship** |
| Optional "set a password" after the first link sign-in | yes | phase 2; operator's call (password sign-in is off today) |
| A service notice to all account holders before or at the switch, explaining the link (also gives the bounce clean-up in R12) | yes | **send** after /redteam |
| Check passwords live against the Strategies login page (lazy migration) | no | **reject**: it sends members' passwords to a third party without their knowledge, which is a phishing pattern; it breaks Strategies' terms; and it ends when the old site goes dark 3 days after the switch |
| Capture passwords on the Strategies login page | no | **impossible and unacceptable**: we cannot change their code, and doing so would be credential harvesting |
| R4 / R5 for hashes | no | refused "for security reasons" (SRC-S:20); Art 28 cannot force hashing secrets, which are not data GreenJobs supplied |

**No route exists for passwords.** The link sign-in is the answer, and it is already built.

## 4. Order of actions (all start this week)

1. **Today, by Diana or Rashieda:** forward one application email for a Gaia Talent job and one job alert email, with
   full headers. This settles E11, E34 and E41 (R3), and gives us R11 (unsubscribe URL pattern) and R13 (bounce path).
2. **Keith, in the next email to Paul (operator's call on wording):**
   1. "Please keep our data after switch-off until it is returned (Art 28(3)(g))."
   2. "Please send the suppression list (unsubscribes, bounces, complaints) so we can honour objections."
   3. "Please include application attachments and concern-form uploads in the CV drop."
   4. "Please quote for these named extracts" (screening answers, cover letters, users, saved jobs, folders).
3. **On the first admin sign-in (OP2):** the R1 link-map survey. Script only what it finds.
4. **Fri 27 Nov export:**
   1. Check the opt-out rule (a).
   2. Check the `CVAccess` assertion (d).
   3. Read the `EditedBy` values (E16 / e).
   4. Rebuild credit usage (c).
5. **Wed 25 or Thu 26 Nov:** a service notice to recruiters about R6 ("download what you want to keep; send us
   colleagues' emails"). It goes through /redteam, and Keith approves it.

| Item | In CSV? | Best route | Feasible before 6 Dec? | Who acts |
|---|---|---|---|---|
| E11 screening answers | No | R3 check, then R1; R4 keep + R5 | Partial (Gaia's jobs; more if admin shows answers) | Diana / Rashieda, us, Keith |
| E16 extra users | No | R8 `EditedBy` / job emails + R6, R7 net | Yes (rebuilt, confirmed by staff) | us, main contacts, staff |
| (e) usernames | No | Not needed (email link); change the sign-in wording | Yes | us |
| E34 cover letters | No | R3 + R9 + R4 keep | Partial | Diana / Rashieda, Keith |
| E37 saved jobs | No | R7 re-save + notice; R5 optional | Not carried; low impact | us; Keith if paying |
| E41 form submissions | No | R3 inboxes | Probably yes | Diana / Rashieda |
| (a) suppression | No (flags only) | R10 default + R8 + R11 + R12; R4 compliance ask | Yes for safety; the full list only via Strategies | us, Keith |
| (b) alert frequency | No (none exists) | Daily for all | Yes, no gap | none |
| (c) credit history | No (balances only) | R8 invoices + jobs | Yes | Diana, us |
| (d) CV folders | No | Check the CVAccess assertion; R6 for 2 firms | Yes | us, CHM, Mattinson |
| PW passwords | No (refused) | Email link + service notice | Yes (built) | us; Keith approves the notice |
