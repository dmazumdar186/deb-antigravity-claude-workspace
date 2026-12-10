# GreenJobs correspondence library

The source of truth for **what was said, by whom, and when** on the GreenJobs project. Every email is stored
verbatim with its timestamp (UTC) and a sha256 of its body. Any claim we make to the client about a date, a promise,
"you asked", "you told us", "as agreed", a figure or a quoted phrase is checked against this library before it ships,
and so are our own assumptions and decisions (`decisions.jsonl`).

Tool: `execution/crm_and_pm/correspondence_library.py`. Directive: `directives/crm_and_pm/correspondence_library.md`.

## What is in this folder

| Path | What | In git |
|---|---|---|
| `raw_messages.jsonl` | The mail capture (one JSON object per message). The tool only reads it. | yes |
| `messages/<YYYY-MM-DD>_<HHMM>_<sender>_<msgid12>.txt` | One file per message: header block, `Body-SHA256`, verbatim body. A changed body is kept as `_v2`, `_v3` and flagged; nothing is overwritten. | no (rebuilt by `ingest`) |
| `index.jsonl` | One row per message: id, thread, date, from, to, cc, subject, sha, path, original_from, original_date, versions, flag. | no |
| `INDEX.md` | The same, as a table sorted by date. | no |
| `thread.json` | Answer-map format; feed it to `answer_map.py build --thread`. | no |
| `decisions.jsonl` | Append-only log of our assumptions and decisions, each with a basis and a UTC timestamp. | yes |

## Add mail

1. Append the new messages to `raw_messages.jsonl` (or point `--raw` at another capture file with the same fields:
   `message_id`, `thread_id`, `date`, `from`, `to`, `cc`, `subject`, `body`; optional `original_from`,
   `original_date`).
2. `python3 execution/crm_and_pm/correspondence_library.py ingest --raw deliverables/greenjobs_migration_2026-11-06/correspondence/raw_messages.jsonl`
3. Re-running is safe: messages are upserted on `message_id`; an unchanged message is never rewritten.

## Verify a claim or a draft

1. `python3 execution/crm_and_pm/correspondence_library.py verify --draft path/to/EMAIL_x.txt`
2. Each claim sentence prints `SUPPORTED` (message id, date, the library sentence), `CONTRADICTED` (the conflicting
   sentence and why) or `NOT FOUND`. Any `CONTRADICTED` exits 1: fix the draft before `/redteam`.
3. `NOT FOUND` is not a pass: either cite the message, reword it as new information, or log the basis below.
4. Look something up: `... search --q "switch date" [--from keith] [--since 2026-11-20] [--until 2026-12-10]`.

## Log an assumption or decision

`... decision add --kind assumption|decision --text "..." --basis "msg:<id>" | "operator:2026-12-10 <quote>" | none --by claude|operator [--supersedes D0003]`

Rows are never edited; a correction is a new row with `supersedes`. `verify` lists every active row whose basis is
`none` or names a message that is not in the library. `decision list` shows them all.

## Stats

`... stats` prints messages per sender per month and the first and last dates.
