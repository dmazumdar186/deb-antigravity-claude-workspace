# JT referral campaign ("DM_Jacob Tyler")

## Goal
Load each partner-approved weekly batch of referral cold emails for the Jacob Tyler partnership into one
Instantly campaign, `DM_Jacob Tyler`, reused by exact name every week. The partner approved the exact words,
so the script carries them byte for byte as lead variables. It never guesses an address, never emails a domain
that has had any email before, and never writes to Instantly without `--live`. First sends: Tuesday
2026-12-01 from 09:00 America/Chicago.

## Inputs
- `--input`: Instantly thread JSON from `instantly_thread_read.py` (default `.tmp/instantly_threads/jacobtyler.com.json`).
  `--email-id` is the approved batch email (default `01a22790-...907f`). Sections are split by `~~~~~~~~~~~~~~~~~~~~`.
  Each section reads `N. COMPANY (City)`, `Email 1`, `Subject: ...`, body, `Follow-up, five days later`, body.
- `--domains '{"6": "x.com"}'`: domain override by section number or company. The default is the most frequent
  site domain in the copy.
- `--accounts a@x,b@y`: overrides inbox selection.
- `--verify` / `--max-reoon` (default 15): Reoon spend.
- `--leadocean` / `--max-leadocean-rows` (default 60): LeadOcean export rows (plan quota).
- Env: `INSTANTLY_API_KEY`, `LEADOCEAN_API_KEY`, `REOON_API_KEY` or `REOON_TOKEN`, and `GMAIL_SMTP_USER` (the seed address; never printed).

## Tools/Scripts
`python3 execution/gtm_client_workflows/jt_campaign.py`. It reuses `instantly_oneoff_send.to_html`,
`reoon_verify` (`verify_one`, `bucket`, cache, ledger) and `leadocean_leads` (`LeadOcean`, `EXPORT_COLUMNS`, `pick_email`).

| Command | Writes |
|---|---|
| `plan [--verify] [--leadocean]` | `.tmp/jt_campaign/plan_<date>.json`. Free without flags (LeadOcean count only). |
| `apply --plan F --live` | Creates or updates the PAUSED campaign, tags the inboxes `Deb_JT_live`, upserts leads and the seed. |
| `activate --live --confirm-go "<partner's go>"` | Appends to `.tmp/jt_campaign/go_log.jsonl`, then activates. |
| `holiday [--live]` | Pauses the campaign 24 Dec-1 Jan (Chicago) and resumes only a pause it made itself. |
| `seed-check` | Stub: prints the manual byte-check steps. |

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
  - Mon-Fri 09:00-13:00 America/Chicago, start date 2026-12-01; daily limit 12 (10 leads + seed + 1);
  - step 1 `{{subject_1}}` / `{{body_1}}` with a delay of 5 days; step 2 has a blank subject (same thread) and `{{body_2}}`.

## Steps
1. `plan`: parse the email. It must find exactly 10 sections, each with a subject, both bodies and a salutation; otherwise it fails loud.
2. Pick the inboxes: tagged `Deb_Oct 6 26`, status active, warmup on with a score of 90 or more, and in no active campaign. Accounts already tagged `Deb_JT_live` are picked first.
3. For each section, run the gates: Instantly `/emails` searched by domain (any address on the domain counts as a prior email, so the lead is HELD with that email's id) and the blocklist.
4. Find the address: first a lead in a `JT -` campaign on the same domain whose first or last name matches the salutation; then LeadOcean filtered by domain and senior roles, matched by name. Not found means HELD.
5. Run Reoon. Only the `main` bucket is READY. Catch-all, invalid, error or unverified (no `--verify` given) is HELD.
6. Review the plan. Run `plan --verify` (it spends at most 15 Reoon credits), then `apply --plan ... --live`.
7. Check the seed lead's delivered text against section #1, byte for byte.
8. After the partner's go, run `activate --live --confirm-go "<their words>"`.
9. Schedule `holiday --live` to run daily from 23 Dec to 2 Jan.

## Edge Cases
- Re-runs converge:
  - the campaign is found by exact name, and only fields that differ are PATCHed;
  - a lead already in the campaign is skipped, or its variables are PATCHed if they changed;
  - tags are applied only where missing;
  - apply re-runs the send-log and blocklist gates per new lead and HOLDs the lead if state changed since the plan.
- An active campaign whose sequence differs is refused; pause it first.
- Several campaigns with the exact same name are refused.
- Variables are stored as `<div>` lines (`--var-format html`) so plain-text sending keeps the line breaks. The seed byte-check confirms it; switch to `--var-format text` if Instantly renders tags.
- The bodies spell out the jacobtyler.com URL and link tracking is off, so no link rewriting occurs.
- Domains named in a section that belong to us or the partner (jacobtyler.com, prodcrafttech.com) are ignored.
- A domain emailed in an earlier batch (e.g. alfascientific.com) is held by the send-log gate; `tests/test_jt_campaign.py` proves this with a mocked log.
- LeadOcean exports bill plan rows for every senior person at the domain. Large companies, such as one with 50 senior people, exceed the default cap. Raise `--max-leadocean-rows` or supply the address through `--domains` and JT.
- Cloud without `.env`: env vars only. A missing `GMAIL_SMTP_USER` skips the seed and logs it.
- Instantly campaign schedules here carry no blackout dates, so the 24 Dec-1 Jan exclusion is the `holiday` command.
  This batch's follow-ups land on 8 Dec, so it is unaffected.
