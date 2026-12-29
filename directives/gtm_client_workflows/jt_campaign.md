# JT referral campaigns

## Weekly campaigns (current since 2026-12-29)
The operator replaced the Monday batch of 10 with normal campaigns that run every weekday: no per-lead first line,
spintax on every line. Script: `python3 execution/gtm_client_workflows/jt_weekly.py`. Everything under "Batch of 10"
below is the retired routine; run it only if the operator asks for it.

### Goal
Keep two Instantly campaigns, `JT - Medtech - 131126` and `JT - Construction - 131126`, filled and running.

### Inputs
- `check` (offline), `load --held FILE [--apply]`, `start --confirm-go "<partner's words>" [--apply]`.
- `--held`: one address per line. Hold any domain we have already emailed, blocklist hits, the partner's clients and
  pipeline, and companies from earlier partner lists. The file holds prospect data: keep it in `.tmp/` or Drive,
  never in this public repo.
- Env: `INSTANTLY_API_KEY`.

### Outputs
- `load --apply`: a backup of both campaigns and their leads in `.tmp/jt_weekly/`, held leads moved (never deleted) to
  the draft `JT - Held - do not send`, then copy, inboxes, schedule and limits, all read back. It never starts anything.
- `start --apply`: a row in `.tmp/jt_weekly/go_log.jsonl`, then both campaigns activated.

### Settings
| | Medtech | Construction |
|---|---|---|
| New people a day | 20 | 30 |
| Emails a day | 60 | 90 |

Three emails, 3 then 4 days apart. Mon-Fri 09:00-13:00 America/Chicago, not before 2027-01-04. Inboxes: tag
`Deb_Oct 6 26` (12). New people are NOT put first, because that starved the follow-ups in the August campaign.

### Steps
1. `check`, then `load` without `--apply`, then `load --apply`.
2. Send the partner the company list and every wording (`/redteam` first). They have a week to name pipeline companies.
3. Add those names to the held file and run `load --apply` again.
4. `start --confirm-go "..." --apply` once they have answered or the week is up.
   Same rule as the December 7 list. Only clients and pipeline companies with a first-contact date come off; never
   offer to remove the partner's "own list", which would hand back commission.
5. Weekly: read replies and bounces; when under two weeks of new people are left, add a new list (steps 1-4 again).
6. Over the partner's holidays, pause by hand in Instantly (`jt_campaign.py holiday` covers only the old campaign).

### Edge cases
- `load --apply` refuses a running campaign, a missing held file, or a lead without a first name or `company`.
- `start` refuses if the live copy or settings differ from the script, or without the partner's words.
- A copy change is made in the script, then loaded; an edit made by hand in Instantly blocks `start`.
- Proof sources: jacobtyler.com case studies for NuVasive, SeaSpine, Dempsey and Howell, and iacaward.org winner 16122.
  Dempsey's site won a **Bronze** at the 2024 AMA San Diego Sandie Awards; it was not "Best Website".
- Never mention the referral terms, and never call ourselves Jacob Tyler staff. The partner dislikes a closing question.

---

# Batch of 10 (retired 2026-12-29): "DM_Jacob Tyler"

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
| `plan [--verify] [--leadocean] [--emails] [--release]` | `.tmp/jt_campaign/plan_<date>.json` (or `--out`). Free without flags (LeadOcean count only). |
| `seed --plan P --live [--activate]` | The separate campaign `DM_Jacob Tyler - seed`: same settings, steps and variables, schedule 24/7 (Chicago 00:00-23:59, every day), holding ONLY the `GMAIL_SMTP_USER` lead with section #1's variables. |
| `seed-pass --plan P --received F` | `.tmp/jt_campaign/seed_pass.json`: PASS or FAIL plus a diff of the received plain text against `body_1`. Only line endings and trailing spaces are normalised. |
| `apply --plan P --live` | Refused unless `seed_pass.json` says PASS for this plan file's sha256. Then it creates or updates the PAUSED campaign, tags the inboxes `Deb_JT_live` and upserts the READY leads. |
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
