# Panel C, 24 Nov 2026 (internal): Hormozi / Dario Amodei / Daniela Amodei lenses

Judged: rethink_2026-11-24/PLAN_CONTINUITY.md (PLAN), rethink_2026-11-24/WORKAROUNDS_unmovable_data.md (WA),
outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt (KEITH) + SOURCES_KEITH_STRATEGIES.md. Paths relative to
`deliverables/greenjobs_migration_2026-11-06/` (D); W = `execution/gtm_client_workflows/greenjobs_redesign/`.
Checked against the primary sources named in PANEL_BRIEF.md:10, not against the plan's own summaries.

## Lens 1. Alex Hormozi: offer and value (how Keith perceives the news)

1. **MAJOR. The Keith draft sells a loss list that the workaround file has already shrunk.** KEITH:16-22 says six
   items "do not move". WA routes most of them: cover letters via the CV drop (R9, WA:111-113, :165) and the
   application emails GreenJobs already holds (R3, WA:164); form messages very likely already sit in info@ (WA:196,
   :201-203); extra recruiter users are rebuilt from `EditedBy` / per-job `Email` and confirmed by the main contact
   (WA:145-157). Keith reads "six things are lost"; the truth is "two are not carried (saved jobs, passwords), each
   with a replacement, and the rest are being recovered". Fix: three numbered blocks in KEITH:
   1. Moves (as KEITH:14).
   2. Recovered by another route, each with one line on how and who (cover letters, screening answers where the
      emails hold them, form messages, extra users).
   3. Not carried, with the replacement: passwords (sign-in link), saved jobs (save again; most point at roles that
      close within weeks, WA:183,190).
   This also fixes the brief's own flag (PANEL_BRIEF.md:8).
2. **MAJOR. The one forward to Paul carries none of the free leverage.** Paul answers once and slowly (request sent
   Mon 23, answer Tue 24 09:50, SOURCE_strategies:1). KEITH:9-12 has only login + CV asks. Free, non-legal asks that
   belong in the same block now:
   1. Include files uploaded with applications (cover letters, if uploads) and Report-a-Concern uploads in the CV drop
      (R9, WA:111-113). Zero cost: the developer is already pulling files (SOURCE_strategies:25).
   2. CV count and total size per site, one archive per site, and whether CVs on applications from non-members are
      included (PLAN:117, PLAN:206 already flags this as missing).
   3. Stop the "Jobs By Email" sends from 17:00 Wed 2 Dec (see Lens 2 finding 4).
   Fix: add these as items 5-7 of the block before the operator sends.
3. **MAJOR. The standby extension is asked at the moment it has no value.** PLAN:119 asks Strategies to keep the old
   sites up only "if the Wed 2 Dec go/no-go fails", i.e. Wed evening for a Sun switch-off, via Keith whose replies take
   most of a day (SOURCE_keith:1, reply 18:58 to a Sun email). R11 is the only risk with "no full mitigation"
   (PLAN:103). Fix: present the operator with the option of a standby line now ("if we need it, could the old sites stay
   reachable until Wed 9 Dec? We do not expect to"), so Strategies can say yes or name a price while there is time.
   It is a contract/payment-adjacent ask, so operator's call (PANEL_BRIEF.md:16); the plan should list it as an option
   for today, not as a Wed-night conditional.
4. **MAJOR. The legal and paid asks (keep the data, suppression list, quote for named extracts) are the real leverage
   and are not presented to the operator as a ready decision.** WA:289-293 lists them; PLAN section 4 does not include
   them and KEITH omits them. Strategies is losing the client and has offered "Full data ... migration" to boards
   moving onto its platform (WA:96), so a quote request is reasonable. Fix: one operator decision note with three
   options: (a) send now in the same forward, (b) send Wed 25 as a second email, (c) not at all; with the cost of (b)
   being one more Keith round trip.
5. **MINOR. An unsourced price must not reach Keith.** WA:97 guesses "£300-£1,000"; it is a guess with no source.
   Fix: if R5 goes out, ask Strategies for a quote; never quote a figure to Keith.
6. **MINOR. "Diana has nothing to do" (KEITH:9) undercuts the value message.** The same week asks Diana for an R2
   addendum, nameservers and more (Lens 3 finding 1). A promise Keith will see broken by Friday costs more than it
   buys. Fix: "No one needs to share a password, and Diana does not need to do anything for this login."

VERDICT: AMEND (KEITH must change before it is sent; the plan stands with findings 3-4 added as operator options).

## Lens 2. Dario Amodei: honesty and exposure

1. **BLOCKER (legal; operator's call). The plan starts pulling 178k members' data with no GreenJobs-ProdCraft DPA in
   evidence.** DECISION.md:47 ("Strategies exports, after the DPA") and :56 ("The data downloads wait on them"),
   STATUS_2026-11-21.md:109 (D10 "Signed contract and DPA ... Blocked-on-Keith") and HANDOVER_PLAIN.md:88 all gate
   the downloads on it. PLAN step 7 (Fri 27 baseline), step 9 (load, with a fallback "scratch D1 on our account",
   PLAN:67) and WA R1 (admin crawl) and R3 (us parsing mailboxes, WA:124) do not mention it, and nothing in D says it
   was signed. ProdCraft processing personal data and CVs without an Art 28(3) contract is a breach by the controller
   and by us. Fix: add "DPA signed" as a hard dependency of PLAN steps 4, 7, 9 and 22 and of WA R1/R3, and present the
   operator with options: (a) a one-page DPA sent with today's Keith email for signature by Thu 26; (b) if unsigned by
   Fri 27, staff run the downloads themselves into GreenJobs' own storage (the 20 Nov fallback). Drop the "scratch D1
   on our account" fallback entirely.
2. **MAJOR. KEITH overstates what moves as well as what does not.** "What moves: ... job alerts and the CV files"
   (KEITH:14) is unqualified, but:
   1. Alerts move active only with recorded consent; the rest import "pending" (W/accounts_import.py:7-8, :14-16).
   2. CVs: one export only; CVs changed after the cut are never exported (PLAN:99 R7).
   3. KEITH:24 says CVs go into file storage on GreenJobs' Cloudflare account, but the guide Diana received today has
      no R2 step (PLAN:39, guides/cloudflare_account.md:26-45) and production runs `CV_STORAGE = "attach"`
      (W/platform_worker/wrangler.toml:341). The sentence is true only after the addendum lands and the config changes.
   Fix: "job alerts set up with consent" and "the CV files from Strategies' one export (a candidate who changes a CV
   after 2 Dec uploads it again)"; KEITH:24 becomes "...needs file storage switched on; I'll send Diana the one extra
   step." Also align KEITH:24 (Mon 30) with PLAN step 6 (Fri 27).
3. **MAJOR (legal; operator ruling). The importer sends a confirm mail to alert rows without recorded consent, which
   is the pattern WA itself calls unlawful.** W/accounts_import.py:15-16: "rows without get 'pending' + one confirm
   mail". WA:210-212: an email asking people to opt back in "is itself marketing" (Flybe £70k, Honda £13k, 2017;
   figures verified). PLAN:97 R5 says "No bulk confirm mails at the switch", which contradicts the importer. Job alerts
   the person created are arguably solicited, so this is a judgement, not a settled breach. Fix: until the operator
   rules, set the import so pending rows get no mail; they reactivate only when the member signs in and confirms on the
   site. Record the ruling in DECISION.md.
4. **MAJOR (PECR / customer). Two alert senders and a dead unsubscribe link from Thu 3 to Sun 6 Dec.** Strategies keeps
   sending its daily alerts until switch-off (nothing in PLAN, CUTOVER_RUNBOOK or RUNBOOK stops them), while the new
   board sends its own from 3 Dec (rows imported "active", W/accounts_import.py:14-15). Strategies' mails carry
   unsubscribe links on the greenjobs domains, which point at the new site from 3 Dec; only
   `/membership-cancellation.asp` is mapped today (WA:222, W/ops/redirects.py:137). A subscriber gets two digests and
   cannot unsubscribe from one of them. Fix: (a) ask Strategies via Keith to stop Jobs By Email sends at the 17:00
   Wed 2 freeze (Lens 1 finding 2.3); (b) map the old unsubscribe URL before 3 Dec (R11, needs one alert email
   forwarded); (c) until (b) is known, route any unknown legacy URL with an unsubscribe-like path or query to a
   suppression page, not a 404.
5. **MAJOR. CV transfer security is one phrase ("secure download link").** KEITH:12 and PLAN step 22 do not say
   where the files land, who downloads, or what happens to copies. CVs are tens of thousands of files of personal data.
   Fix, as one internal checklist line in PLAN step 22 (not Keith's to answer): link expires within 72 h, password or
   key by a separate channel; download straight into GreenJobs R2 from a controlled host, never to a laptop; a
   checksum manifest kept; any local staging copy deleted and the deletion logged; ask Strategies to delete their
   export copy once we confirm receipt (or keep it under the "keep" instruction if the operator sends one).
6. **MINOR. Legal citations are correct but need two corrections before any use.**
   1. Art 28(3)(g) is "deletes or returns ... after the end of the provision of services" (WA:79-80, correct). The
      "keep until returned" instruction rests on 28(3)(a) (processing only on documented instructions), not (g);
      cite both.
   2. The controller's name must be right: Keith's forward is signed "Managing Director, Gaia Talent Ltd"
      (SOURCE_strategies:1); the Strategies request was signed "GreenJobs Ltd" (DECISION.md:86). Confirm which entity
      is the controller in the Strategies contract before any Art 28 instruction goes.
   3. WA R2 (sign in as members, "yes for a sample", WA:180): drop it. Reading members' private areas without notice
      is a transparency problem even at sample size, and nothing depends on it.
   4. WA R3 uses Gaia Talent's inbox (WA:70-71): those applications were sent to Gaia as the recruiter; using them to
      rebuild GreenJobs records needs the operator's note on basis. Fine to *look* at one email to learn the format.

VERDICT: AMEND (finding 1 is a legal blocker the operator must rule on before Fri 27; findings 2-5 are text and
config changes).

## Lens 3. Daniela Amodei: operations, people, trust

1. **MAJOR. Diana is handed about ten asks in eight days while Keith is told she has nothing to do.** Already sent
   today: accounts (outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt) and domain guides (EMAIL_DIANA_GUIDES.txt). Added by
   PLAN:124-129 and WA:201, :253, :287: R2 addendum, forward an application email and an alert email with headers
   "today", "do forms arrive in info@?", invoices for credit history, default inbox + banner dates, nameservers Mon 30,
   F-RESEND, F-LOGIN, 123 Reg forwarding. Diana is Gaia Talent's Finance Administrator and twice replied "not sure what
   you mean" (SOURCE_diana:3). Fix: one Diana email Wed 25 with at most three numbered asks (open the accounts as early
   as possible with the R2 step; forward two emails; the forms question). Drop the invoices ask (credit history is not
   access). Hold every conditional (F-RESEND, F-LOGIN, 123 Reg) until its trigger fires. Change KEITH:9 as in Lens 1
   finding 6.
2. **MAJOR. Three same-day reversals to the client, sent piecemeal.** Today the client got: notices with passwords
   (corrected the same day, EMAIL_RASHIEDA_CORRECTION.txt), a status saying Strategies sends a "first full copy Fri
   27 Nov" (STATUS_2026-11-24.txt:7,14) and "I check Strategies' answer with Keith" tomorrow (:22), and a Diana email
   saying "If they open later, the switch moves day for day" (EMAIL_DIANA_ACCOUNTS.txt:9). PLAN section 7 lists 13
   corrections spread over the Keith email, a Diana addendum and the Wed status. Fix: KEITH opens with one line, "This
   replaces two points in today's status: there is no full copy from Strategies; I run the exports myself once the
   login exists." Everything else in PLAN:192-204 goes in the Wed 25 status, once, as a short "What changed" block.
   No further separate corrections. Owning it once, plainly, keeps trust; dripping it erodes it.
3. **MAJOR. Wed 2 - Thu 3 Dec has one human doing everything, and two decisions depend on Keith's speed.** PLAN
   steps 17-22: go/no-go 17:00, re-pull to 03:00, delta 06:00-08:45, CV files 08:00, switch 09:00-12:00, CV upload to
   18:00, then Fri 09:00 re-pull. "Us" is Debanjan and agents (PLAN:6), yet CUTOVER_RUNBOOK:41 and PLAN:181 require
   rollback values "checked by two people", and step 21 / 25 put Keith in the switch and the Fri 4 17:00 rollback
   decision, while Keith answers in most of a day (SOURCE_keith:1). Fix: (a) name the second checker or replace it
   with a scripted check whose output the operator signs; (b) send Keith the rollback rule in the Wed 25 status for
   approval by Fri 27 (silence = approval, as for sign-off), so Debanjan can roll back without waiting for Keith;
   (c) put an explicit rest block 03:00-06:00 Thu with the bot alerting on failure.
4. **MAJOR. Rashieda's Thu 3 Dec cover is assumed, not confirmed, and the recovery list may be unanswerable in a
   day.** PLAN:134 asks her to "confirm by reply" but no email carries the ask. PLAN:133 gives her one day (Mon 30 ->
   Tue 1) for a recovery list whose size is unknown until Sat 28 (PLAN:30). Fix: ask in the Wed 25 status (one
   numbered line) that Rashieda confirms Thu 3 Dec 09:30-13:00 and names who covers if she is out; cap her list to
   recruiters with a live job or a post in the last 12 months, the rest self-serve via the notice v2 route
   (NOTICE_CHM_v2.txt:7).
5. **MINOR. A second recruiter notice this week would be a third message to the same two firms.** WA:300-301 proposes
   an R6 notice Wed 25/Thu 26 needing Keith's approval. Only CHM and Mattinson post themselves (WA:157), and they get
   v2 today. Fix: drop the broad R6 notice; if folders or colleagues matter, Rashieda adds one sentence when she next
   writes to them.
6. **MINOR. F-LOGIN triggers before Keith can realistically answer.** PLAN step 4 targets Thu 26 17:00 and PLAN:118
   wants Strategies' confirmation by Thu 26 noon, after a forward expected Wed 25. Fix: F-LOGIN trigger Fri 27 09:00;
   hard latest stays Mon 30 12:00.

VERDICT: APPROVE WITH CHANGES (findings 1-4 before the Wed 25 sends).
