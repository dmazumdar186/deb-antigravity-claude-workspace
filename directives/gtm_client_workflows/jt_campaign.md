# JT referral campaign ("DM_Jacob Tyler")

## Goal
Load each partner-approved weekly batch of referral cold emails for the Jacob Tyler partnership into one
Instantly campaign, `DM_Jacob Tyler`, reused by exact name every week. The partner approved the exact words,
so the script carries them byte for byte as lead variables. It never guesses an address, never emails a domain
that has had any email before, and never writes to Instantly without `--live`. No prospect lead is added until
a seed copy has been received and byte-checked. First sends: Tuesday 2026-12-01 from 09:00 America/Chicago.

## Inputs
- `--input`: Instantly thread JSON from `instantly_thread_read.py` (default `.tmp/instantly_threads/jacobtyler.com.json`).
  `--email-id` is the approved batch email (default `01a22790-...907f`). Sections are split by `~~~~~~~~~~~~~~~~~~~~`.
  Each section reads `N. COMPANY (City)`, `Email 1`, `Subject: ...`, body, `Follow-up, five days later`, body.
- `--domains '{"6": "x.com"}'`: domain override by section number or company. The default is the most frequent
  site domain in the copy.
- `--emails '{"6": "addr"}'`: an operator-supplied address. It still goes through every gate and Reoon.
- `--release 3,5`: the operator releases held rows. Only rows that have an address and a releasable hold can be
  released (see Edge Cases).
- `--accounts a@x,b@y`: overrides inbox selection.
- `--verify` / `--max-reoon` (default 15): Reoon spend.
- `--leadocean` / `--max-leadocean-rows` (default 60): LeadOcean export rows (plan quota).
- Env: `INSTANTLY_API_KEY`, `LEADOCEAN_API_KEY`, `REOON_API_KEY` or `REOON_TOKEN`, and `GMAIL_SMTP_USER` (the seed address; never printed).

## Tools/Scripts
`python3 execution/gtm_client_workflows/jt_campaign.py`. It reuses `instantly_oneoff_send.to_html`,
`reoon_verify` (`verify_one`, `bucket`, cache, ledger) and `leadocean_leads` (`LeadOcean`, `EXPORT_COLUMNS`, `pick_email`).

| Command | Writes |
|---|---|
| `count-check --email F --expect 10 [--waiver "<operator's words>"] [--if-batch]` | Nothing, unless a waiver is given: it then appends a row to `.tmp/jt_campaign/count_waivers.jsonl`. PASS only if the batch email holds exactly the promised number of distinct `N. COMPANY (City)` sections (floor and ceiling; duplicates and quoted thread text are not counted). Otherwise FAIL (exit 1). `--if-batch` turns a draft with no `~~~~` separators into N/A (exit 0), which is the form the brain gate runs on every outward draft. |
| `plan [--verify] [--leadocean] [--emails] [--release]` | `.tmp/jt_campaign/plan_<date>.json` (or `--out`). Free without flags (LeadOcean count only). |
| `seed --plan P --live [--activate]` | The separate campaign `DM_Jacob Tyler - seed`: same settings, steps and variables, schedule 24/7 (Chicago 00:00-23:59, every day), holding ONLY the `GMAIL_SMTP_USER` lead with section #1's variables. |
| `seed-pass --plan P --received F` | `.tmp/jt_campaign/seed_pass.json`: PASS or FAIL plus a diff of the received plain text against `body_1`. Only line endings and trailing spaces are normalised. |
| `apply --plan P --live` | Refused unless `seed_pass.json` says PASS for this plan file's sha256. Then it creates or updates the PAUSED campaign, tags the inboxes `Deb_JT_live` and upserts the READY leads. Every add is read back; `--take-from-drafts` (see Edge Cases) deletes a READY lead's never-emailed draft copy first. |
| `activate --live --confirm-go "<partner's go>"` | Appends to `.tmp/jt_campaign/go_log.jsonl`, then activates. |
| `holiday [--live]` | Pauses the campaign 24 Dec-1 Jan (Chicago) and resumes only a pause it made itself. |

## Outputs
- Stdout from `plan`:
  - every parsed section (company, first_name, subject_1, body_1, body_2);
  - the two chosen inboxes plus each reject with its reason;
  - one READY/HELD line per lead with its evidence;
  - a `SUMMARY` JSON (counts only).
- Spend rows go to `.tmp/jt_campaign/ledger.jsonl` and `.tmp/reoon_ledger.jsonl`.
- Campaign spec:
  - plain text; open and link tracking off;
  - stop on reply ON, stop on auto-reply OFF, stop for company ON;
  - unsubscribe header ON, match lead ESP ON;
  - Mon-Fri 09:00-13:00 America/Chicago, start date 2026-12-01; daily limit 12;
  - step 1 `{{subject_1}}` / `{{body_1}}` with a delay of 5 days; step 2 has a blank subject (same thread) and `{{body_2}}`.

## Steps
0. Before any batch email goes to the partner for verification, save its body to a file and run `count-check --email F --expect 10`. It must print PASS. On FAIL, refill the gaps with newly verified prospects (`execution/gtm_icp_filters/jt_trigger_candidates.py`) until all 10 are there. Send fewer only with the operator's own words, passed as `--waiver "<their words>"`, which is logged. `redteam_gate.py record` runs the same check on every outward draft (brain lesson `promised-count-client-met-items-still`, gate `cmd:`).
1. `plan`: parse the email. It must find exactly 10 sections, each with a subject, both bodies and a salutation; otherwise it fails loud.
2. Pick the inboxes: tagged `Deb_Oct 6 26`, status active, warmup on with a score of 90 or more, and in no active campaign other than ours. Accounts already tagged `Deb_JT_live` are picked first.
3. For each section, run the gates: Instantly `/emails` searched by domain (any address on the domain counts as a prior email, so the lead is HELD with that email's id) and the blocklist. Both are fully paginated.
4. Find the address. The name match uses the salutation's first name only; for a "Dr. X" salutation it uses last name X only. Look first at `JT -` campaign leads on the domain, then at a LeadOcean export filtered by domain and senior roles. More than one candidate means HELD as `ambiguous_name`, with the candidates listed. Zero means HELD.
5. A second section with the same address is HELD as `duplicate_email`.
6. Run Reoon. Only the `main` bucket is READY. Catch-all, invalid, error or unverified (no `--verify` given) is HELD.
7. Review the plan. Re-plan with `--verify`, plus `--emails` and `--release` where the operator decides.
8. Run `seed --plan P --live --activate`. Save the delivered plain-text body to a file.
9. Run `seed-pass --plan P --received F`. It must print PASS.
10. Run `apply --plan P --live`. Re-planning changes the sha, so repeat steps 8-9 after any re-plan.
11. After the partner's go, run `activate --live --confirm-go "<their words>"`. Pause or leave the seed campaign once it has sent.
12. Schedule `holiday --live` to run daily from 23 Dec to 2 Jan.

## Edge Cases
- Releasable holds: `unverified`, `catch_all`, `invalid`, `reoon_error`. These are never releasable:
  - `not_found`, `no_domain` and `ambiguous_name`, because there is no single address;
  - `prior_send`, `blocklist` and `duplicate_email`, because releasing them risks a double send or a blocked
    address. The plan records each refused release in the row's evidence.
- Released rows carry `reason: operator_release` and `released_from: <original hold>`.
- A list API still paging after 50 pages fails closed (SystemExit); it never makes a partial decision.
- Re-runs converge:
  - campaigns are found by exact name, and only fields that differ are PATCHed;
  - a lead already in the campaign is skipped, or its variables are PATCHed if they changed;
  - tags are applied only where missing;
  - apply re-runs the send-log and blocklist gates per new lead and HOLDs the lead if state changed since the plan.
- The seed campaign refuses to run if it holds any non-seed lead.
- Leads parked in other campaigns (incident 2026-12-13: `apply --live` reported `"added": 7`, only 3 landed in
  `DM_Jacob Tyler`; the other 4 sat in never-sent drafts `JT - Medtech - 131126` / `JT - Construction - 131126`,
  and Instantly's POST /leads returned OK and added nothing):
  1. Read-back: after the adds, every path (v1, v2, seed) lists the campaign's leads (paged) and compares them with
     the addresses it posted. `added` counts only addresses actually listed. Any missing address fails loud with its
     domain and the campaign it really sits in (read-only `/leads/list` search), and the campaign is NOT activated.
  2. Pre-check (read-only): before any write, apply searches the workspace for each READY address. A lead in a
     DRAFT campaign (status 0) that was never emailed (no `/emails` row, no last contact, no sent step) is
     `in_draft:<campaign>`; others are `in_campaign:<name> (status N[, emailed])`. The v2 dry run lists them under
     `elsewhere`. Any `in_draft` lead makes `--live` refuse before any write.
  3. `--take-from-drafts` (with `--live`, opt-in): re-checks each such lead right before acting and DELETEs only the
     never-emailed draft copy, then adds it. A lead in a non-draft campaign, or one ever emailed, is never deleted;
     if Instantly then drops it, the read-back fails loud.
- An active campaign whose sequence differs is refused; pause it first.
- Several campaigns with the exact same name are refused.
- Variables are stored as `<div>` lines (`--var-format html`) so plain-text sending keeps the line breaks. `seed-pass` proves it; switch to `--var-format text` if Instantly renders tags.
- The bodies spell out the jacobtyler.com URL and link tracking is off, so no link rewriting occurs.
- Domains named in a section that belong to us or the partner (jacobtyler.com, prodcrafttech.com) are ignored.
- A domain emailed in an earlier batch (e.g. alfascientific.com) is held by the send-log gate; `tests/test_jt_campaign.py` proves this with a mocked log.
- LeadOcean exports bill plan rows for every senior person at the domain. A large company can exceed the default cap: raise `--max-leadocean-rows` or pass `--emails`.
- Cloud without `.env`: env vars only. `seed` refuses to run without `GMAIL_SMTP_USER`.
- Instantly campaign schedules here carry no blackout dates, so the 24 Dec-1 Jan exclusion is the `holiday` command.
  This batch's follow-ups land on 8 Dec, so it is unaffected.

## Sequence v2 (operator 2026-12-06; supersedes the per-lead bodies from batch 2 on)
- Why: run like the other DM_ campaigns. Only the personalization line is per lead; the rest is one shared
  spintaxed template. Three steps, day 0 / +2 / +4, Mon-Fri. Les approves the company list only, not the copy.
- Copy lives in `execution/gtm_client_workflows/jt_copy_v2.py` (single source). `build --input-text F` renders
  every template for the real batch rows and scores them with the ProdCraft Jev gate (human >= 0.70, slop <= 0.60,
  plain >= 0.70, step 1 <= 100 words). It writes `.tmp/jt_v2/copy.json` with templates, scores and every render.
  `plain` uses the gtm wording plus this reader's industry words (FDA clearance, 510(k), contract award): the
  events/fit-out list scored medtech step 1 at 0.36.
- Per-lead variables:
  - `personalization` is Instantly's built-in lead field. It holds the "Congratulations on ... I noticed ..."
    paragraph from body_1, cased to the house voice (`congratulations`, `i noticed`). A trailing
    ", so a <reader> ..." clause is cut, because it is an inference and not an observation.
  - `jt_proof` and `jt_second_proof` hold the sector proofs. Medtech gets NuVasive/SeaSpine, then Navigate
    Biopharma. Construction and other get Hensel Phelps SMPS, then Helix Electric. The sector is detected from the
    section (an FDA clearance or the NuVasive proof means medtech); override it with
    `--sectors '{"7":"construction"}'`. The wording comes from the batch-2 drafts and the `.tmp/jt_batch2/src/jt_*.txt` pages.
- Copy rules:
  - No question-style close (Les, 12 Nov). The ask is a permission statement bounded to 15 minutes; `lint`
    fails on any `?`.
  - No signature. That is the workspace standard (CLAUDE.md, prodcraft_campaign.md), and this directive sets no
    override. The referral relation is stated in the intro line ("i refer work to jacob tyler").
  - The brief's "i'm a referral partner of jacob tyler" intro was dropped: it was the lowest human variant (0.57).
- Commands:
  - `plan --sequence v2 --input-text F` keeps every gate: count-check `--expect 10`, send log, blocklist,
    name match, Reoon and duplicate.
  - `seed` uses a new twin, `DM_Jacob Tyler - seed v2`; the v1 seed's lead has completed.
  - `seed-pass` PASSes only if the received body equals one spintax expansion of step 1 with the seed row's values.
- `apply --plan P` without `--live` is a read-only preview. It shows whether it would pause, each in-flight lead's
  position and next step, the leads it would add and the held rows.
- `apply --plan P --live` runs in this order:
  1. Refuse before any write on any in-flight problem, or any READY lead `in_draft` without `--take-from-drafts`.
  2. Pause, if the sequence differs or an in-flight lead needs variables.
  3. PATCH the in-flight leads' `jt_second_proof`.
  4. Replace the sequence and read it back.
  5. Add or update the READY leads, re-checking the send log and blocklist for each new lead.
  6. Read the leads back (every added address listed, else FAILED, not activated); verify that every active lead
     has its variables.
  7. Re-activate.
- New leads in a campaign that will send need `--confirm-go "<Les's go on the list>"`, which is logged to `go_log.jsonl`
  before any lead is added. `--skip-new` replaces the sequence and updates in-flight leads only. `--no-reactivate`
  leaves the campaign paused. A failure leaves it PAUSED. A re-run with nothing to change makes no writes.
- In-flight leads: the 6 batch-1 leads got step 1 on 1 Dec.
  - Evidence (`status`, read 2026-12-06): each lead's progress is `status_summary.lastStep.stepID` = `0_0_0`
    (sequence_step_variant). The campaign's steps carry no id field. So Instantly tracks a lead by step POSITION.
  - After the replacement each lead continues at index 1 (v2 step 2), and step 1 is not repeated.
  - Their v2 step 2 reuses the second proof from their own approved old body_2 ("One more on Jacob Tyler: X"),
    so nothing repeats. Step 3 is the new close-the-loop.
  - The new step-1 delay is 2 days, so their step 2 sends at the first window after re-activation. It was due
    about 7 Dec anyway.
  - An unreadable or missing stepID on a contacted lead makes the apply refuse. Progress is never guessed.
  - Caveat: position tracking is read from the live data, not from Instantly documentation.
