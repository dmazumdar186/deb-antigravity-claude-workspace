# Panel B, 24 Nov 2026 (internal): automation, product/UX, simplicity

Judged: `PLAN_CONTINUITY.md` (PLAN), `WORKAROUNDS_unmovable_data.md` (WA), `outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt` (KEITH).
Paths relative to D unless they start with `W/`. Every line reference below was re-read from source on 24 Nov.

## Lens 1. Nick Saraev: automation (script it, don't ask people)

1. **MAJOR. The overnight re-pull needs a human awake to type the login code.** On an expired session the bot
   re-logs in (W/strategies_export_bot.py:985-989, :1036) and the admin asks for an emailed code; `_read_code` takes it
   from a static env var or waits on `--code-file` for a person (bot:802-823). PLAN step 18 runs 17:00 Wed to 03:00 Thu
   and step 19 from 06:00 (PLAN:76-77). A session timeout at 01:00 stalls the critical pull until someone wakes up.
   **Fix:** a small code fetcher that polls debanjan@prodcraft.fyi (Gmail API, sender filter = the Strategies admin
   address learned at `--discover`), extracts the code and writes `--code-file`; dry-run on the first live login Thu 26.
   Log the code as hidden (the bot already does, :840).
2. **MAJOR. The recovery list asks Rashieda to type addresses that the data already suggests.** PLAN step 15 / Rashieda
   ask 1 (PLAN:73, :133) wants "the address they use today" per flagged recruiter. The Jobs report carries a per-job
   `Email` and `EditedBy` (WA:30, :145), and the recovery flow already mails a link to the new address before it
   attaches (W/platform_worker/src/accounts/routes.js:267, admin.js:93-121). **Fix:** script the list as
   "recruiter, proposed address (from their last live job's `Email`), evidence"; Rashieda answers yes / no / other.
   Attach only through the existing verified-recovery link, never directly (WA:152 already says so).
3. **MAJOR. Email-trail check is asked of people "today" but sits only in WA, not in PLAN's asks.** WA:287-288 needs one
   Gaia application email and one alert email with full headers; it decides E11, E34, E41, R11 (old unsubscribe URL
   pattern) and R13 (bounce path). PLAN section 4 (PLAN:112-134) never asks it, so it will not happen. **Fix:** one line
   in the Wed 25 status to Rashieda ("forward one application email and one job-alert email you received, as
   attachments"); we parse the rest. This is the only people-ask WA genuinely needs this week.
4. **MINOR. The 12-month / 3-month two-pass window plan is a guess before anyone has seen the page.** PLAN:76, :141.
   **Fix:** make windowing adaptive: try a full-range download per report at `--discover`, halve the window on timeout
   or a short body. Fewer downloads if the admin copes, no hand-tuned plan if it doesn't.
5. **MINOR. Admin-area link map should be a by-product of `--discover`, not a separate job.** WA:53-63 (R1) proposes a
   manual survey then a Playwright crawl. **Fix:** extend `--discover` to record every admin link text + path (no data);
   decide on any crawl from that file. Do not build the 180k-page crawl (WA:60-61) before 6 Dec: risk and time exceed
   value for saved jobs and answers.
6. **MINOR. Workaround missed: ask Paul to cc Debanjan directly.** Every Strategies exchange goes Debanjan -> Keith ->
   Paul -> Keith -> Debanjan (PLAN:59-60; Keith forwarded 24 Nov 10:59, SOURCE_strategies:1). **Fix:** KEITH asks Keith
   to copy Debanjan so Paul can reply to him on the practical items (login, CV date, link). Saves a day per round.

VERDICT: APPROVE WITH CHANGES (1-3 before Thu 26).

## Lens 2. Mira Murati: product and UX on Thu 3 Dec

1. **MAJOR. Day-one dead end on the sign-in page.** A recruiter types a colleague's or an old address and sees "If that
   address has a GreenJobs account, we have emailed it a sign-in link" (W/platform_worker/src/accounts/routes.js:43);
   nothing arrives, and the only help is "Contact us" with no address (routes.js:128). Former username users
   (PLAN:29; WA:31) are the most likely to hit this. **Fix:** copy on the form and the "sent" page: "Use the email
   address of your account, not your old username. No email within 5 minutes? Check spam, then email
   rashieda.ely@greenjobs.ie from the address you use." (WA:155-156 already asks for the username line.) Keeps
   no-enumeration intact.
2. **MAJOR. Imported recruiters flagged `Pending` cannot post; the runbook says nothing blocks on it.** Posting refuses
   403 `pending_approval` when `employer_entitlements.pending = 1` (W/platform_worker/src/routes/employer.js:27-28,
   :57-89; W/accounts_import.py:20-21), while build/CUTOVER_RUNBOOK.md:227 (E6) says "nothing is blocked on them". The
   meaning of Strategies' `Pending` is unseen. If old records carry 1, recruiters who post today are locked out of
   posting on 3 Dec (invariant breach). **Fix:** Sat 28 baseline check: count `Pending=1` recruiters with a job live or
   created in the last 90 days; must be 0, else import `pending=0` for them. Add as go/no-go item 7a and correct E6.
3. **MAJOR. Alert subscribers without recorded consent get a confirm mail at the switch; PLAN says no bulk confirm
   mails.** W/accounts_import.py:15-16, :1003-1004 sets `pending` + one confirm mail for consent "none"; PLAN R5 says
   "No bulk confirm mails at the switch" (PLAN:97) and WA:210-212 calls re-consent mail to people without consent
   marketing (Flybe). It also spends the Resend Pro quota (PLAN:46). W/platform_worker/wrangler.toml:342 still says all
   imported alerts stay pending (stale since migration 0008). **Fix:** operator ruling: hold the confirm mails (flag,
   `_mail_ok` unsent) until the plan and volume are decided after 3 Dec; those members confirm in their account.
   Correct the wrangler comment.
4. **MAJOR. Candidates with a CV on the old site see "Apply with my CV" disabled on 3 Dec.** The button is disabled
   without a CV (routes.js:312); CVs land 08:00 and finish uploading by 18:00 Thu, possibly Fri (PLAN:78, :80).
   **Fix:** while `account_cvs` is empty for an imported holder with `HasCV`, show "Your CV from the old site is being
   moved and will appear here by Fri 4 Dec. You can upload one now to apply today." No mail.
5. **MINOR. Missing saved jobs show "No saved jobs yet."** (routes.js:312), which reads as data loss. **Fix:** for
   imported accounts: "Saved jobs from the old site did not move. Save them again here." (WA:186-187 wording).
6. **MINOR. No member notice is decided; PLAN and WA disagree.** WA:278 and :223 say send a service notice to all holders;
   PLAN:97 says no bulk mail. **Fix (cheapest, zero extra sends):** site banner on both boards plus one line at the top of
   the first alert digest ("GreenJobs has a new site; sign in with an emailed link"). No separate 178k-address mailing
   before the bounce rate is known.

VERDICT: APPROVE WITH CHANGES (2 and 3 are release checks; 1 and 4 are copy, under an hour).

## Lens 3. Steve Jobs: simplicity

1. **MAJOR. KEITH tells the client six things "do not move" when WA routes two of them, and omits the one sentence
   that matters most.** KEITH:16-22 lists cover letters and form messages as not moving; WA routes cover letters via the
   CV drop (R9, WA:111-113, :170) and form messages via GreenJobs' own inboxes (WA:196, :201-203). The brief says tell
   Keith only after workarounds are exhausted. **Fix:** in block item 2 add "please include files attached to
   applications in the same CV export"; move form messages out of the list (they are likely already in info@); keep
   answers, extra logins, saved jobs, passwords. Add, as the operator's option, one line: "please keep our data after
   6 Dec until we confirm everything has arrived" (WA:90-91). Drop the Art 28 citation from the client text.
2. **MAJOR. The R6 recruiter self-rescue notice (Wed 25 / Thu 26) cannot work and adds friction.** WA:99-105, :300-301.
   There is no recruiter list before the first export (Fri 27 at the earliest, PLAN:65) and no sender before Resend
   opens (PLAN:64); only two firms post themselves (WA:157). **Fix:** cut it. CHM and Mattinson already have notices
   (NOTICE_CHM_v2); colleagues are added after the switch (R7).
3. **MAJOR. KEITH and PLAN give two account deadlines.** KEITH:24 "open by Mon 30 Nov, as already planned"; PLAN:64,
   :124 asks Diana for Fri 27. One date to the client. **Fix:** KEITH line 24 says "ideally Fri 27 Nov, Mon 30 Nov at
   the latest", matching the Diana addendum; also add "by Thu 26 Nov" to block item 1 (PLAN:62 target).
4. **MINOR. Cut the WA asks that buy little before 3 Dec:** R5 paid extract quote, R2 impersonation, credit-history
   rebuild (c), CV-folder check (d), suppression request framed under Art 28 (WA:289-293, :252-270). The built defaults
   (R10 consent gate, flags) already prevent mailing opt-outs (WA:221, :234). Park them for after 6 Dec if "keep" is
   agreed.
5. **MINOR. KEITH ask about CV count/size (PLAN:117) is optional;** the uploader resumes and runs parallel
   (PLAN:142). Add it as half a sentence in item 2 or drop it; do not send a second email for it.
6. **MINOR. Pick one route for the 8 sector forwards now** (PLAN:81, :129 offer Bulk Redirects or 123 Reg). Use the
   Cloudflare route we control; Diana's 123 Reg step becomes the fallback only if the zone add fails.

Simplest plan that still meets the invariant: the admin login (with an automated code fetch), Fri 27 baseline,
accounts open by Fri 27, NS Mon 30, Resend verified Tue 1, Wed night delta, CV drop with attachments, sign-in copy
fixed, `Pending` and confirm-mail checks, and one optional "keep the data" line. Everything else is phase 2.

VERDICT: AMEND (KEITH must change before sending; PLAN otherwise holds).
