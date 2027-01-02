# Instantly workspace migration

## Purpose

Move the operator's own Instantly data to a new workspace: export it, prove the copy is complete, keep it safe,
rebuild it with the new API key. The source workspace is shared, so only the operator's part is exported.

## When to invoke

- "Move my Instantly": the operator's one line for the whole move. Follow `.claude/skills/instantly-move/SKILL.md` in order.
- "Export my Instantly data", "import into the new Instantly".

## Inputs

- `INSTANTLY_API_KEY`: env. Source workspace. Read only, except `pause` and `release`.
- `INSTANTLY_NEW_API_KEY`: env. Target workspace. The script refuses the source workspace. Set it as an environment variable, not through
  the secure key form: that applies one key to every call to api.instantly.ai, so source calls would open the target.
- Ownership rule: campaign tag starting `Deb` or equal to `JT`, or a name starting `JT - ` / `DM_Jacob Tyler`; inboxes by
  tag. Scope confirmed by the operator on 2026-12-29: these 67 campaigns, not the rest. Everything else is listed in `data/meta.json` (`other_campaigns`: name, tags, status) and not pulled.

## Outputs

- `.tmp/instantly_export/data/`: JSONL per object. Holds personal data and this repo is public: never commit it.
- `.tmp/instantly_export/verify_report.json`, `MANIFEST.json`, `parts/` + `SHA256SUMS`, `by_campaign/`, `restore_state.json`.
- Archive: private folder in the operator's Drive (their own outreach data, not client files).

## Steps

1. `export`: resumable; run it again after any stop. Emails are capped at 20 requests a minute (100 per request).
2. Check 1 + 2, `verify`: a second pull with another page size and reverse order, compared by ID and content, plus
   Instantly's own lead and sent counters. Exit 1: something is missing or differs. Exit 3: the copy holds all the API
   returns, but Instantly counted more than it still holds.
3. `pack`, upload `parts/` + `SHA256SUMS` to Drive, download them again. The Drive connector takes about 7.5 MB per upload,
   so parts are 5 MB.
4. Check 3, `check-archive --parts <downloaded>`: hashes and row counts of every file inside the archive.
   Then `by-campaign`: one folder per campaign with `leads.csv` (every lead, its status and where the import puts it),
   `email_copies.html` and `campaign_settings.json`, plus `_all_campaigns.csv` (operator, 2026-12-29: leads must be prepared
   per campaign, never mixed). It stops if a lead belongs to another campaign. Zip it, upload it next to the archive.
5. Cutover, `pause --dir <new folder>` (all of pause, release and go-live are dry runs without `--apply`): checks the new key and
   the plan's room, writes `data/paused.json` (what was active, when), pauses. Then repeat 1 to 4 in that folder. Keep the
   earlier export too: it can hold sent emails the source has since dropped.
6. `restore` (dry run), then `--apply`. `paused.json` tells it which campaigns were active; for a folder without one, use
   `--active-from <export made before the pause>`. Finished work is skipped on a re-run.
7. `release`: deletes the moved inboxes from the source. Needs a clean verify report and a restore that proved every lead.
   The operator then connects the inboxes in the new account; run `restore --apply` again for settings, tags and senders.
8. `go-live`: switches on the campaigns that were active and have people to start, and from 3 days after the pause the
   follow-up drafts. A campaign that is not a draft is left alone, so a re-run never undoes a person's pause.
9. Create the reply-notifier webhook by hand with its secret header, and point the notifier at the new key.

## Exit Criteria

- `verify` exits 0, or exits 3 with every row in `below_instantly_counter` explained to the operator.
- `check-archive` exits 0 on the parts downloaded from Drive.
- `restore --apply` exits 0: no missing leads, no unconnected inboxes.
- `go-live --apply` exits 0, and again after the 3 days.

## Scripts (Layer 3)

- `execution/infrastructure/instantly_migrate.py`; tests `tests/test_instantly_migrate_unit.py`.

## Edge cases

- **The API cannot import** past emails, send history, analytics or warmup history. They stay in the archive.
- **Inbox passwords and webhook header values** are never returned by the API, so neither is in the archive. Inbox signature
  and reply-to were not in any account record returned on 2026-12-29: check them by hand.
- **Who may be emailed again:** a lead's status is read-only, so a contacted lead put back in a campaign would restart at
  step 1. Only never-contacted leads go into the new campaign. All others go to a list `<campaign> | history` with
  old status, last step and reply count as custom variables, except the people in the next point.
- **Partway through an active campaign, no reply:** they go into draft campaigns `<campaign> | follow-up after email N |
  <sender name>` holding only the owed emails (operator, 2026-12-29: "Draft follow-ups"), with the same history
  variables. The old thread cannot be continued, so the first owed email reuses the subject that person got
  (`{{old_subject}}`), "the message below" becomes "the message I sent you", and only inboxes that already wrote to that
  group send. Reusing the original subjects is the operator's choice
  (2026-12-29: "Reuse original subjects"). `go-live` switches them on 3 days after the pause, because
  the operator wants one line to end in business as usual (2026-12-29), unless they say to leave the follow-ups off.
- **Blocklist goes last:** Instantly skips blocklisted addresses on import. Bounced and unsubscribed leads are added to it.
- **Interest labels** get a new number in the new workspace; leads and subsequence conditions are remapped.
- **Interrupted write:** creates are never blind-retried. The next run reuses an object with the same name.
- **Old sent emails are gone at the source.** On 2026-12-29 the API held no campaign email sent before 2026-10-01: Instantly's
  daily counters show 6,237 before that date (0 served) and an exact match per campaign from it on. That fits a rolling
  90-day limit (not documented, not proven), so a later export may hold less: keep every earlier export and its archive.
  Counters and daily totals still cover the older sends. Replies go back further.
- **The tag-link list skips links.** `custom-tag-mappings` pages by creation time, so links created together are lost at a page
  break (2026-12-29: 598 of 607 returned). `tag_links()` checks each tag's inbox and campaign filters and fetches what the
  list left out. Never read a missing row in that list as a removed tag. The other lists gave the same rows at 2 page sizes.
- The source had 0 subsequences on 2026-12-29, so that path has only been read against the spec.

- **One workspace per inbox.** Instantly refuses an inbox that is still in another workspace (help article 13914345). Its API can
  move inboxes, but only between workspaces under one admin workspace, so the default is `release` and reconnect. On
  2026-12-29 none of the 367 campaigns of other people used the operator's 42 inboxes or tags.
- **`pause`, `release`, `go-live` and `restore --apply` have run only against fakes** (2026-12-29): read the dry run first.

## Changelog

- 2026-12-29: created.
- 2026-12-29: `by-campaign` added (operator: leads and email copies under each campaign); tag links read in full.
- 2026-12-29: `pause`, `release`, `go-live` and the "Move my Instantly" skill (operator: one line for the entire process).
