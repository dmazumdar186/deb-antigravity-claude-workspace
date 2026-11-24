# GreenJobs: decision (v2, 2026-11-20)

v1 (buy a hosted job board, Cavuno) is **withdrawn**. The operator's ruling: the site we designed in September won the contract, and Keith will not pay for a third-party service. **The boards we built are the product.** The panel findings still stand; they now apply to fixing our own build.

## Decision

**The build:** the GreenJobs site we designed, live on Keith's domains, running on Cloudflare in GreenJobs' own account. Platform costs are as proposed (Cloudflare ~$5 and Resend ~$20 a month at cost; Proposal:148-151). No new third-party product.

**Claim → Objection → Resolution:**
- **Claim:** finish our own build.
- **Objection:** panels B and D found three defects:
  - a job posted in the console never reached the board;
  - Apply buttons pointed to Strategies;
  - only one person can maintain it.
- **Resolution (amend, keep the build):**
  1. **Job pages are rendered by the Worker straight from the database (D1).** A post is live within minutes and there is no rebuild pipeline. Everything else stays as the static designed site. A parity test keeps the job pages identical in design to the static build.
  2. **One frozen taxonomy file** (sectors, regions, job types) drives the console dropdowns, rendering, filters and the import classifier. This also makes eval E1 measurable.
  3. **Apply per job:** by email (on-site form) or by the client's own link. This is already built.
  4. **Staff console fixes:** post to IE, UK or both in one form; every field editable; close asks to confirm; a closed job can be reopened.
  5. **Gaia job feed:** a standalone sync script (writes a feed file and a review queue), **not wired to the board**. It is offered to Keith as a time saver and was not promised (RECORD P13).
  6. **CHM Recruit and Mattinson:** staff post for them from 3 Dec, and they are told by 25 Nov (REVIEW:21). Employer logins are phase 2 (Plan:31), built behind a flag, **off** (RECORD P11). **Superseded by operator ruling 2026-11-21:** employer logins and self-posting are ON at the switch (checklist P11, wrangler.toml EMPLOYER_POSTING_ENABLED="1"); CHM and Mattinson post their own jobs from 3 Dec, as the notices say.
  7. **Data minimisation.** Live jobs and employers are imported. Alert subscribers are imported only where consent allows, and they re-confirm. Candidate records Keith chooses to keep are imported, consent-gated and minimised (RECORD P5a; Keith decides retention in writing). Everything else goes to GreenJobs' own raw archive.
  8. **About 1,200 old URLs** get 301 redirects. Forwarding config for the 8 sector domains is prepared but out of scope until Keith answers (RECORD P12).
  9. **Maintainability:** directives, runbook and tests in the repo, and a status page any operator can read.

**Promise list:** deliverables/engagement_record_2026-11-20/RECORD.md v4 (P1–P29) governs scope. Where this file disagrees, the record wins.

## The gate (replaces the Cavuno trial)

The end-to-end test must pass by **Mon 30 Nov**:
- post → visible on the board within 15 minutes → apply delivered → close → 410;
- old URLs redirect;
- the uptime and email probes are green;
- job alerts: sign-up, confirmation and digest work on staging;
- every step passes in the release pipeline on staging before any promote.

Sector-domain forwards are excluded from the gate: they are out of scope until Keith answers (RECORD P12).

Keith signs off on the test site by **Fri 27 Nov**.

## Client asks: written, asynchronous, no calls (unchanged)

1. A per-registrar click guide for Diana. The DNS watcher confirms each step by email.
2. A recovery address is added first.
3. One sector domain moves first as a rehearsal.
4. Zone files are downloaded by Diana with a guide.
5. Strategies exports, after the DPA: one dedicated login sent through a one-time link. The export bot downloads overnight, and the password is reset afterwards.
6. Keith decides retention in writing.

## Metrics

M1–M11 and E1–E3 as in SYNTHESIS §4, with the CPO and CDO additions. Graded by scripts. The operator gets a daily status page; Keith gets a 5-line weekly email.

## Needs the operator

1. The contract and DPA with Keith. The data downloads wait on them.
2. Nothing else. The Cavuno trial is cancelled.

## Keith pack schedule (plan of record, 20 Nov)

- Default dates for Keith's answers, each set before the step that depends on it:
  - Mon 23 Nov: who sends the CHM/Mattinson notices (default: emailed to Rashieda on Tue 24 Nov, ready to forward).
  - Tue 24 Nov: who opens the Cloudflare and Resend accounts.
  - Wed 25 Nov: candidate records, sector sites (default: forward, set up once as part of the switch; Diana does the registrar steps from a click guide, with no logins shared), logos.
  - Fri 27 Nov: the 11 change-list inputs, the CRM, test-site sign-off (default: the switch goes ahead on 3 Dec as tested, because Strategies switches off on 6 Dec).
- The 11 change-list inputs are applied the day they arrive (Proposal:60). Other changes after go-live follow the 2-business-day term (Proposal:140).
- Jobs posted on Strategies up to the switch are not lost: a final jobs-only export and import runs on Thu 3 Dec immediately before the web records switch. The full export still finishes on Wed 2 Dec. Advertisers are still told the planned cut-off (17:00 Wed 2 Dec, REVIEW:53). The delta export is a backstop, not a promise.

## Staging (21 Nov 2026)

- Test site:
  - IE board: https://greenjobs-stg-ie.pages.dev/ie/
  - UK board: https://greenjobs-stg-uk.pages.dev/uk/
- It passed 48 of 48 smoke checks and independent visual review r4 (qa/EYE_REVIEW_2026-11-21_r4.md).
- Staging data: September jobs re-dated and titled "[Test data]", plus Gaia's current public jobs.
- Applications and alerts run in dry-run, so no email is sent.

## Strategies data transfer (engineering decision, 22 Nov)

- Requested from Strategies in writing by Keith: full export of every table holding GreenJobs' rows, every stored file with a SHA-256 manifest, row counts, and password-storage details; first copy Fri 27 Nov, full copy again taken after 17:00 UK time Wed 2 Dec and sent the same evening, jobs, applications and members tables with their files and manifest taken at 08:00 UK time Thu 3 Dec and sent by 09:00 UK time (operator ruling 21 Nov: zero data loss).
- Transfer: encrypted archive via a download link valid for 7 days, to Keith, Diana and Rashieda only; archive password sent separately by text.
- No chargeable work without the amount agreed in writing.
- Strategies to confirm by Tue 24 Nov which items come on each date and which cannot be provided.
- Scope includes deactivated members, pending recruiters, lookup/reference tables, stored form submissions and job-feed accounts; each archive is downloaded the day it arrives.
- Password hashes are requested with the storage method so existing passwords keep working (operator ruling 21 Nov: no change for customers); 'me' in the request means the sending address, Keith's own.
- Sender: Keith Molony, Managing Director, GreenJobs Ltd (Proposal v1.0 line 6, lines 172-174).

### Gate round 1 outcomes (22 Nov)
- The Strategies request is signed "Keith Molony, Managing Director, GreenJobs Ltd", the client's own styling (proposal line 6).
- The record-by-record check does not gate the switch on Strategies' delivery: missing records are reported to Keith that day, chased, and loaded on arrival; nothing is deleted on our side. This covers every copy, the first included: Strategies switches off on 6 Dec whatever we do, so a late copy never moves the date (a switch with partial data beats dark boards). The date moves day for day only for GreenJobs' own inputs (proposal line 103): the accounts by Mon 30 Nov, and Diana's nameserver change within one working day of the go-ahead.
- Domain guides: the DNS-settings download guide goes to Diana by Wed 25 Nov; the nameserver step waits for the go-ahead email, sent once the accounts are open and email records are copied into Cloudflare.
- Silence on the test site by Fri 27 Nov is taken as sign-off (9 Nov plan default, overriding proposal line 84's written sign-off).
- Employer sign-in wording everywhere: same email address and current password where Strategies supplies the password data; otherwise the sign-in page emails a one-time link (accounts/routes.js:112-126).
- Domain click guides (one per host, both steps) go to Diana by Wed 25 Nov; the two nameserver names arrive in the go-ahead email once the Cloudflare account is open and the email records are copied (superseded the earlier 30 Nov target).
- Diana's two data items (the default inbox for applications when a job gives none, checklist P3; current banner and sponsorship end dates, E23/E24) are due Mon 30 Nov, the same day as the other pre-switch items, so the final checks before 3 Dec run on complete settings.
- The switch also waits for the final checks to pass (operator ruling: nothing goes unchecked on client production); 3 Dec is the earliest day. This is kept in client text even though it makes 3 Dec conditional on our side.
- Strategies is Keith's supplier: missing-record lists go to Keith to pass on; we do not chase Strategies directly.

### Gate round 2 (23 Nov)
- Recovery-address step (client ask 2 above) dropped from Diana's guides. Claim: it protects her login mid-move. Objection: it is not part of the move, its 123 Reg source never loaded (unverified clicks), and each extra step is friction; every guide already says "stop, screenshot, reply" and gives the undo. Resolution: drop; client ask 2 is superseded.
- Guides: Step 2 is done "within one working day of that email" (the go-ahead), matching the day-for-day rule; the old "by Mon 30 Nov" aim is gone.
- Internal source notes moved out of the guides into guides/SOURCES.md; the guides go to Diana as attachments to one cover email (outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt).
- Rashieda's cover email (outbound_2026-11-24/EMAIL_RASHIEDA_NOTICES.txt) is sent Tue 24 Nov unless Keith objected; she forwards by Wed 25 Nov (DECISION:21, REVIEW:21).
- Rashieda's cover email: the notices fix 3 Dec, but the switch waits for the accounts, Diana's step and the final checks; the cover tells her I'll say straight away if the date moves, and that I'll email her when the site is live (downside lens, 23 Nov).
- Registrar lock, one rule for all three guides: if a lock message appears, Diana turns the lock off, makes the change, turns it back on and sends a screenshot showing it is on (123 Reg's help says unlocking is required, so stopping would cost a round and the one-working-day target). Supersedes the 22 Nov "don't unlock it yourself" line (downside/reputation lenses, 23 Nov).

### Gate round 3 (23 Nov)
- Sent (operator): QUESTIONS_FOR_KEITH.txt with STRATEGIES_REQUEST, NOTICE_CHM and NOTICE_MATTINSON, and STATUS_2026-11-23.txt, went to Keith, Diana and Rashieda on the evening of Sun 22 Nov. No reply by Mon 23 Nov.
- Tue 24 Nov fallbacks pre-committed in that email, drafted now: outbound_2026-11-24/EMAIL_KEITH_REMINDER.txt (item 1; Keith only, reply on thread) and outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt with guides/cloudflare_account.md and guides/resend_account.md (item 2; to Diana, cc Keith and Rashieda). Each goes only if there is still no reply on Tue 24 Nov.
- Cloudflare invite roles: "Workers Platform Admin" + "Cloudflare Access", scope entire account; never Super Administrator, Administrator or Billing (ACCOUNTS.md:51, least privilege). Cloudflare's roles page does not say Workers Platform Admin covers D1/R2; if the pipeline lacks a permission, one more role is asked for then (one extra round, accepted over asking for Administrator now).
- Resend invite role: Member, not Admin (Member manages emails, domains and webhooks; Admin adds invites, payments and deleting the team). Resend's docs do not say whether a Member can create API keys; if not, ask for Admin then.
- Plans: Cloudflare Workers Paid ($5 a month minimum) and Resend Pro ($20 a month), per the proposal (B proposal:52). Cloudflare does not document the Workers Paid purchase button, so the guide says "look for the option to upgrade" with stop-and-screenshot instead of a guessed click path.
- Account guides forbid adding domains in Cloudflare or Resend and any nameserver/DNS change: that waits for the go-ahead email (Gate round 1).
- Both guides ask for sign-up with a GreenJobs email address and a GreenJobs payment card (ACCOUNTS.md:3, owned and billed by GreenJobs), and two-factor on for Cloudflare (ACCOUNTS.md:51).

## Operator rulings (24 Nov, after Strategies' refusal)
1. 3 Dec is fixed. Late GreenJobs inputs (accounts, DNS) no longer move the date day for day; the switch goes ahead with the fallbacks in rethink_2026-11-24/PLAN_CONTINUITY.md. Supersedes the day-for-day rule (line ~101) and requires correcting EMAIL_DIANA_ACCOUNTS.txt:9 and the Keith pack wording in the next gated emails.
2. Acceptance items whose data cannot move after the exhaustive workaround search (rethink_2026-11-24/WORKAROUNDS_unmovable_data.md) are scored N/A, each with its workaround noted, and leave the 97% denominator.
3. Invariant: seamless for every customer; no dark site; no loss of access.
