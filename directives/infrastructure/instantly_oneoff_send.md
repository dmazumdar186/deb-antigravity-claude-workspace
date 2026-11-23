# Instantly one-off send via a one-step campaign

## Goal
Send one red-teamed email (usually a follow-up) to one lead who never replied and is no longer in any campaign, from a cold inbox that only exists inside Instantly. A sequence step cannot reach a removed lead, and `/emails/reply` addresses our own inbox when the lead never replied.

## Inputs
- `--name` (exact campaign name; reused if it exists), `--source-campaign-id` (inbox, schedule and tracking settings are copied from it).
- `--lead-email`, `--first-name`, `--company`, `--subject`, `--draft` (plain text; must pass `redteam_gate.py check --file`).
- `--live` to create the campaign and add the lead; `--activate` to start it.
- Env `INSTANTLY_API_KEY`.

## Tools/Scripts
`python3 execution/infrastructure/instantly_oneoff_send.py --name ... --source-campaign-id ... --lead-email ... --first-name ... --company ... --subject ... --draft ... [--live] [--activate]`

## Outputs
JSON summary on stdout; one campaign with one step and one lead; activated only with `--activate`.

## Steps
1. Refuse unless the draft passed the red-team gate.
2. Refuse if the lead's domain or address is blocklisted, or the lead has ever replied.
3. No-op if an email with this body already went to the lead.
4. Reuse the campaign by exact name, or create it (daily limit 1, settings copied from the source).
5. Add the lead unless already in the campaign; refuse if the campaign holds more than one lead.
6. With `--activate`, start the campaign and print its status.

## Edge Cases
- Arrives as a new email, not threaded under the original; use the original subject without a "Re:" prefix.
- After the send, pause or leave the campaign: it has one lead and one step, so it completes on its own.
- Inline Bash calls to Instantly are blocked by the red-team hook; this committed script is the sanctioned path.
