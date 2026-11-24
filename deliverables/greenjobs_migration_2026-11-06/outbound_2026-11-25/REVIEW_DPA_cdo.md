# CDO review: DPA GreenJobs → ProdCraft (internal, never sent)

Reviewer: CDO seat, independent. Date: 24 Nov 2026. Not legal advice.
Reviewed: `outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT.md` (DPA) against `rethink_2026-11-24/PLAN_CONTINUITY_v2.md` (PLAN),
`rethink_2026-11-24/WORKAROUNDS_unmovable_data.md` (WA), `rethink_2026-11-24/exec_panel.md` (PANEL) and the code in
`execution/gtm_client_workflows/greenjobs_redesign/` (W/).

## Verdict

**OK with changes. Do not send as drafted.** The skeleton is right (all eight Article 28(3) points are there, the purpose
limit is good, the security list is sensible). But the DPA describes a cleaner operation than the plan runs: the plan
has the downloads and CVs going through "a cloud host" worked by "Debanjan and his agents", while the DPA says the data
sits only on an encrypted volume on Debanjan's computer and names no AI or hosting provider. That gap is the one that
matters: if something goes wrong, the signed paper says one thing and the logs say another.

## 1. Does the DPA match what ProdCraft will really do?

| # | Mismatch | Evidence | Severity | Fix |
|---|---|---|---|---|
| M1 | **Where the data first lands.** DPA 8.1: before GreenJobs' account opens, downloads live "only on an encrypted volume on the Processor's computer". PLAN says the bot "runs from a cloud host, not the laptop" and CVs go "from a cloud host straight into GreenJobs R2 (never a laptop)". T11 then says "encrypted volume on the operator's machine". Three different answers. | PLAN:72, :83, :126, :145, :231; DPA 8.1, 8.7 | BLOCKER | Pick one place and write it in both. Recommended: GreenJobs' own R2 directly (bot `--r2`), with one fallback: an encrypted volume on Debanjan's laptop. No other host. |
| M2 | **AI agents are not mentioned.** PLAN:109 "Us = Debanjan (D) and his agents"; the second checker V is "a fresh-context verifier agent re-running every scripted check". If those agents run in Claude Code cloud sessions, the CSVs and CVs sit in an Anthropic-run container and anything an agent reads or prints goes to the model provider. That makes the provider a sub-processor (US transfer), and it is not in Schedule 2. DPA 3.5 bans "AI model training", which does not cover this. | PLAN:109-111, :72; repo CLAUDE.md (cloud sessions) | BLOCKER | Either (a) rule that member data never enters an AI session: agents run the scripts on the laptop/GreenJobs storage, see counts only (the scripts already print counts only: W/strategies_export_bot.py:17-18, W/accounts_import.py "counts only"), and never open a CSV or CV; or (b) list the AI provider in Schedule 2 with its DPA and transfer basis. (a) is simpler and is what I recommend. Add one sentence to the DPA: "AI tools may run the migration scripts; they do not receive the content of the personal data." Only promise that if (a) is enforced. |
| M3 | **The "cloud host" is unnamed.** If it is a rented server or a cloud dev session, its owner is a sub-processor. | PLAN:72, :83 | MAJOR | Drop it (see M1), or name it in Schedule 2. |
| M4 | **Derived copies are not covered.** DPA 8.1 deletion-after-checksum covers "downloads" only. The tools also write: SQL files with all member data (`--emit-sql`, W/accounts_import.py:31, W/strategies_full_import.py "holds PII"), CV upload plans, D1 dump files in a temp folder during each daily backup (W/ops/d1_backup.py:97-100), a downloaded dump plus a scratch D1 during the restore drill (W/ops/d1_restore_drill.py:96-125), `--d1-dump` for reconcile, and the rollback CSV export of new-board sign-ups (PLAN T12). | code as cited | MAJOR | Say "downloads **and every file derived from them**" and keep a one-page list of these file types with their delete rule. |
| M5 | **"No personal data in logs" is literally untrue.** The reconciliation output carries masked emails (directive: "masked emails only"); the recovery list for Rashieda carries recruiter names and proposed emails (PLAN:73). Masked emails are still personal data. | directives/gtm_client_workflows/greenjobs_redesign.md:532; PLAN:73 | MINOR | Reword 8.2: "Logs and reports hold counts and masked identifiers only; working lists for GreenJobs staff are sent to them and not kept." |
| M6 | **"Test environments use test data only" vs the Sat 28 import.** The Sat 28 import + reconcile runs before production is provisioned (Mon 30). Where is it loaded? If into the staging D1, clause 8.2 is broken. | PLAN:127, :132; PANEL:131 (scratch D1 dropped) | MAJOR | Run Sat 28 offline (SQL file + local SQLite on the encrypted volume) or into GreenJobs' production D1 before go-live. Say which. Staging stays on `staging_seed.py` test data. |
| M7 | **Debanjan's mailbox.** Diana is asked to forward an alert email now and an application email after the DPA (PLAN:74, :191) to Debanjan; recovery lists travel by email. Debanjan's Google Workspace then holds applicant data. Google is a sub-processor for that. The Gmail login-code fetcher (PLAN:72) only reads Strategies codes: fine. | PLAN:72-74, :191 | MINOR | Either list Google Workspace (email) in Schedule 2, or delete each forwarded email after use and say so in the deletion log. |
| M8 | **Data types missing.** Password hashes (`--passwords-csv`, account_passwords), sign-in tokens and sessions, IP addresses (rate limits, Cloudflare), the unsubscribe/bounce suppression list and newsletter flags, recruiter credit balances are not all in clause 4. | W/accounts_import.py:16-24 | MINOR | Add "password hashes, sign-in and session records, IP addresses, unsubscribe and bounce lists" to clause 4. |
| M9 | **AI in the product.** Job sector classification can send job title, employer and the first 600 characters of the advert to an LLM via OpenRouter (W/job_classifier.py:249-259); this is job-ad content, mostly not member data, but an advert can name a contact. The "Ask GreenJobs" worker (W/worker/index.js) would send a candidate's free text or pasted CV (up to 4,000 characters, W/worker/prompt.md:9) to OpenRouter and on to GLM / Kimi models. I found no link to it from the site source today. | code as cited | MAJOR if Ask is ever switched on; MINOR for the classifier | Keep Ask GreenJobs off for GreenJobs unless the DPA is amended first. For the classifier: send title + employer only, or list OpenRouter in Schedule 2. |
| M10 | **Cloudflare and Resend liability.** Flag 4 says they are GreenJobs' own direct processors, yet clause 6(d) makes ProdCraft "remain liable for them". | DPA flag 4, 6(d); handover/ACCOUNTS.md:3-6 | MAJOR (commercial) | Split Schedule 2 into "GreenJobs' own providers (GreenJobs contracts with them directly; ProdCraft is not liable for them)" and "ProdCraft's sub-processors" (only what ProdCraft itself chooses). |
| M11 | Drafting: there is a Schedule 2 but no Schedule 1; the services contract that 12.2 points to must exist. | DPA | MINOR | Rename to "Schedule"; confirm the services contract. |

What does match: the purpose list, no marketing or profiling, consent defaults (held alerts, no newsletter without a
recorded 1: PANEL:122), the CV path by secure link with a sha256 manifest, 2FA and Cloudflare Access for staff, daily
backups with a restore drill (W/ops/d1_backup.py, d1_restore_drill.py), and the bot refusing to write into a git
checkout or `.tmp` (W/strategies_export_bot.py:147-160). Note the bot does not enforce encryption itself.

## 2. Can a one-person firm keep every promise?

| Promise | Keepable? | Comment |
|---|---|---|
| Encrypted volume, operator-only, checksum delete, logged (8.1) | Yes, if done before Fri 27 (T11). | Watch for Windows OneDrive / backup software silently copying the volume or the Downloads folder: that copy would break the promise and the 30-day deletion. Exclude it. |
| No personal data in code, repo, logs, test (8.2) | Mostly. | Reword logs (M5); test data only if Sat 28 is not on staging (M6). |
| 2FA, least privilege, no shared passwords (8.3) | Yes. | The Strategies admin login is shared GreenJobs credentials by nature; say "credentials held in a password manager, not shared further". |
| Daily backups, restore tested (8.6) | Yes, once watchers are scheduled by Mon 30 (PLAN:97). | |
| 24 h breach notice (9) | **Too tight for one person** who may be asleep, travelling or ill: "becoming aware" can be a 03:00 alert. | Change to "without undue delay and in any case within 48 hours". GreenJobs still meets its 72 h. Or keep 24 h only if Debanjan accepts it. |
| Delete within 30 days, written confirmation (10) | Yes **only if** no copy sits with a third party he cannot delete from (AI session transcripts, mailbox backups, laptop backups). | Fix M1/M2/M7 and this is easy. |
| Sub-processor list complete, 10 days' notice (6(d)) | Not today (M2, M3, M7, M9). | Fix the list once; then keepable. |
| Audits "including inspections" (6(h)) | Too open. | Add: written questions first; on-site inspection at most once a year, on 30 days' notice, at GreenJobs' cost, unless after a breach. |
| Liable for sub-processors (6(d)) | Too strong for Cloudflare/Resend (M10). | Limit to ProdCraft's own choices; liability per the services contract, with a cap. |
| Records of processing | Not in the DPA, but the law asks ProdCraft (Art 30(2)) for one. The small-firm exemption does not help: the processing is not occasional and CVs can hold special-category data. | One page: controller, categories, sub-processors, transfers, security summary. Write it this week. |
| Pass on requests within 2 working days (6(e)) | Yes. | |

Also check (not blocking): whether a non-UK processor working for a UK controller needs a UK representative, and
whether GreenJobs (UK) needs an EU representative for greenjobs.ie. That is GreenJobs' question to take advice on.

## 3. Operational must-dos, 27 Nov to 6 Dec and after

1. No download, CV link or forwarded member email until both sides have signed; keep the signed PDF.
2. Data lives in GreenJobs' R2 or, until it opens, one encrypted volume on the laptop (BitLocker/VeraCrypt), excluded from OneDrive and any backup; never in Downloads, the repo, `.tmp/`, email attachments or a cloud AI session.
3. AI agents run the scripts and read counts only; they never open a CSV, SQL file or CV; "Ask GreenJobs" stays off.
4. Access: Debanjan plus named GreenJobs staff (Keith, Diana, Rashieda) only; 2FA everywhere; R2 keys scoped to GreenJobs buckets; CV link to two named GreenJobs addresses, expiry ≤ 72 h, password sent separately.
5. Keep a copy list (raw CSVs, SQL files, CV staging, D1 dumps, rollback CSV, forwarded emails) and tick each off with a sha256-checked delete in the deletion log; local CV copies gone by Sat 5 (M-C4), everything local gone by Mon 7 Dec.
6. Breach plan ready before Fri 27: a lost laptop, wrong CV attached or wrong-person email counts; tell Keith in writing within the DPA deadline using a prepared template.
7. Write the one-page record of processing and keep it with the sub-processor list and deletion log.
8. After 6 Dec: get Strategies' written deletion confirmation, delete the Strategies admin credentials, rotate R2/API keys, send Keith the written deletion confirmation, and re-check the list once a year.

## 4. Minimum changes before sending

1. Make clause 8.1 say where data really goes: straight into GreenJobs' storage, or until then one encrypted volume on Debanjan's computer, and nowhere else. Change the plan's "cloud host" lines to match.
2. Add one sentence on AI: AI tools may run the scripts but do not receive the content of personal data. If that cannot be guaranteed, list the AI provider as a sub-processor instead.
3. Cover every derived file (SQL files, dumps, CV staging, rollback exports), not only "downloads", in the delete-and-log rule.
4. Split Schedule 2: GreenJobs' own providers (Cloudflare, Resend, SES) that GreenJobs contracts with directly and ProdCraft is not liable for, and ProdCraft's own sub-processors (Google Workspace for email, if forwarded member emails are kept).
5. Change the breach notice to "without undue delay, and within 48 hours", or keep 24 h knowingly.
6. Limit audits to written questions first and at most one inspection a year on notice, and put liability under the services contract's cap.
7. Add password hashes, sign-in records, IP addresses and unsubscribe lists to the data types, and reword "no personal data in logs" to "counts and masked identifiers only".
8. Clear flags 1-2 (which company signs, SIRET) as already planned.
