---
name: instantly-move
description: 'Runs the whole move of the operator''s Instantly to their new account: pause, final export, 3 checks, import, inboxes, switch on. Triggers: "Move my Instantly", "inboxes are connected", "import into the new Instantly", /instantly-move.'
---
# Move my Instantly

The operator says **"Move my Instantly"** and expects all 67 campaigns on the new account and sending as before
(2026-12-29: "I say that line, and you know what to do ... we are doing business as usual"). They were told what the line
covers. It authorises, for their own campaigns only: pausing them in the old account, importing, deleting the moved
inboxes from the old account, and switching on what was active, follow-ups included. If they say "leave the follow-ups
off", leave them off. Any other change to scope is a question for them.

Runbook with every edge case: `directives/infrastructure/instantly_migrate.md`. Script (`M` below):
`python3 execution/infrastructure/instantly_migrate.py`. Use one new folder for the whole move: `F=.tmp/instantly_final`.

## 1. Before touching anything
- `M pause --dir $F` (dry run). It proves the new key works, opens another workspace, and the plan has room.
- `INSTANTLY_NEW_API_KEY is not set`: tell them to add it as an **environment variable** with that name in this
  environment's settings, then say the line again in a new session. Stop there. Never use the secure key form
  (`request_credential`) for this: it applies one key to every call to api.instantly.ai, so calls meant for the old
  account would open the new one. Never ask for the key in chat.

## 2. Pause and final copy
1. `M pause --dir $F --apply`. Save `$F/data/paused.json` to the Drive folder straight away: it is the only record of what was active.
2. `M export --dir $F` in the background, then `M verify --dir $F`. Exit 1: run the export into a new folder with the same
   `paused.json`. Exit 3: compare with the 2026-12-29 gap (6,237 old sends, 14 campaigns) and report only what is new.
3. `M pack --dir $F`, `M by-campaign --dir $F`, upload to a new dated folder in Drive next to
   `1cIBxBgaXzXlCbNrzD8Z1B2Mc79doX_eC`, download the parts, `M check-archive --dir $F --parts <downloaded>`.
   Never commit any of it: the repo is public.

4. 8,065 leads were deleted from the old account on 2026-12-29 (1,586 used, then 6,479 from 12 campaigns the operator
   stopped), so the final export lacks them. After `pack`, add the lead rows that only the 2026-12-29 Drive archive has to
   `$F/data/leads/<campaign id>.jsonl`, so they are imported too. Keep each row's `status` and `lt_interest_status`: they
   are the only record of who opted out. The 12 campaigns stay paused in the new account: never switch them on
   without the operator's word (ids: `p12.json` in `leads_12_paused_campaigns_2026-12-29.tar.gz`, same Drive folder).

## 3. Import, before any inbox leaves the old account
1. `M restore --dir $F`: read the plan. Every campaign and lead must be placed. Fix any `CHECK THE COPY` line.
2. `M restore --dir $F --apply`. Exit 1 with `missing_leads: []` is expected here: only the inboxes are missing.
3. Compare every campaign in the new account with `campaigns.jsonl` field by field, and read the leads back per campaign.
4. Upload `$F/restore_state.json` to Drive. Upload it again after every later step.

## 4. Inboxes (the one step only the operator can do)
1. An inbox can be in one Instantly workspace at a time. Only after step 3 is clean: `M release --dir $F`, read the list,
   then `--apply`. This cannot be undone from here; until this point the old account can simply be switched on again.
2. Give them the list of inboxes by provider (Google, Microsoft) and ask them to connect each one in the new account and
   say **"inboxes are connected"**. If Instantly answers "Account already exists in another workspace", wait a few minutes
   and retry, then its support can remove it.

## 5. Switch on
1. `M restore --dir $F --apply` again: it sets inbox settings, tags and senders, and must exit 0.
2. `M go-live --dir $F`, then `--apply`: the campaigns that were active and still have people to start. It refuses if an old
   campaign is still on, an inbox is missing or unhealthy, or a lead was not proven to arrive. `--without a@b.com` goes ahead
   without an inbox, only when the operator says so.
3. Reply notifier: create the webhook with its secret header, and give the notifier the new key and the new campaign ids
   (`execution/infrastructure/instantly_reply_notifier/README.md`).
   Read the status of each campaign in `paused.json` first: one Instantly had stopped itself (-1, -2) is the operator's call.
4. Before the follow-ups go on, remove from the drafts anyone who replied or unsubscribed since the pause.
   Schedule a wake-up 3 days after `paused.json`'s `at`: `M go-live --dir $F --apply` again switches on the follow-ups. In a
   new container, rebuild `$F` from Drive first (archive, `restore_state.json`, `verify_report.json`).
5. After the follow-ups are on: new campaign ids go into `execution/infrastructure/instantly_copy_tests.json` and
   `tests/acceptance_instantly_guard.py` (map in `restore_state.json`), and the operator puts the new key in
   `INSTANTLY_API_KEY`, which every other script reads. Not earlier: `go-live` needs the old key to prove the old campaigns are off.

## Report
Campaigns moved out of 67, leads placed, what is on, what waits until which date, what is left for them. Campaigns that
were finished, paused or drafts stay that way. Past emails and statistics stay in the Drive archive: Instantly cannot import them.
