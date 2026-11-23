# Instantly follow-up in thread

**Goal:** send one red-teamed follow-up as a reply inside a lead's existing Instantly thread (same sending inbox, same thread), e.g. a one-off referral email whose campaign has no follow-up step.

**Tools/Scripts:** `python3 execution/infrastructure/instantly_send_followup.py --campaign-id <id> --lead-email <addr> --draft <file.txt> --subject "Re: <original subject>" [--live]`

**Inputs:** draft text file (sent byte for byte; HTML is generated one `<div>` per line like the original), exact subject recorded at red-team, env `INSTANTLY_API_KEY`.

**Steps:**
1. `redteam_gate.py check --file` must exit 0 (a recorded `/redteam` pass or an operator waiver), else REFUSED.
2. Skip if the ledger already has (campaign, lead, draft sha), or the thread already contains this text.
3. Reply to our latest email in the thread from the same `eaccount` (POST `/api/v2/emails/reply`).
4. Re-read the thread until the reply shows; only then append the ledger row (`.tmp/instantly_followups/sent.jsonl`).

**Outputs:** payload on stdout (dry run); live: one reply sent, ledger row after confirmation.

**Edge cases:**
- **Only for leads who have replied.** `/emails/reply` sends to the sender of `reply_to_uuid`. Anchoring on our own outbound email delivers the follow-up to our own inbox (2026-11-23: JT/Alfa follow-up landed in debanjan@prodcrafttech.com, not the prospect). The script now refuses when the lead has no email in the thread; a no-reply follow-up must go out as a campaign sequence step.
- Dry run is the default; nothing sends without `--live`.
- `/emails` reads are limited to 20 req/min; pages are spaced 3.2 s.
- Sent but not yet visible after ~20 s: exits non-zero without a ledger row; the thread check prevents a double send on re-run.
- Inline Bash calls to Instantly are blocked by the red-team hook; this committed script is the sanctioned path.

**Output contract:** sends exactly the passed draft to exactly the recorded recipient; nothing else.
