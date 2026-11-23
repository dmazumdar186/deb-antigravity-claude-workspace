# Instantly: add a follow-up step to a paused campaign

## Goal
Follow up a lead who has not replied, in the same thread, by appending a red-teamed step (blank subject) to the campaign and resuming it only when the lead will actually receive it. Replaces `/emails/reply` for no-reply leads (that endpoint addresses our own inbox; see `instantly_send_followup.md`).

## Inputs
- `--campaign-id`, `--draft` (plain text, must pass `redteam_gate.py check --file`), `--delay` days after the previous step (default 1).
- `--live` to PATCH the sequence; `--activate` to resume when the lead check passes.
- Env `INSTANTLY_API_KEY`.

## Tools/Scripts
`python3 execution/infrastructure/instantly_add_followup_step.py --campaign-id <id> --draft <file> [--delay 1] [--live] [--activate]`

## Outputs
JSON summary on stdout; sequence backup in `.tmp/instantly_followup_step/` before any PATCH.

## Steps
1. Refuse unless the draft passed the red-team gate.
2. GET the campaign; if a step already holds this text, skip (idempotent).
3. Refuse to edit an active campaign (pause first).
4. Back up the sequence, PATCH with the new step appended, re-GET and verify the new step is present and step 1 is unchanged.
5. List the campaign's leads; `leads_will_receive_step` is true only if every lead is active or paused (not completed, bounced, unsubscribed).
6. With `--activate`, resume only when step 5 is true; otherwise leave the campaign paused and say why.

## Edge Cases
- A lead whose status is completed (finished the old sequence) may not pick up a new step; the script refuses to activate and the operator decides.
- Instantly sits behind Cloudflare: the script sends a browser-shaped User-Agent.
- Inline Bash calls to Instantly are blocked by the red-team hook; this committed script is the sanctioned path.
