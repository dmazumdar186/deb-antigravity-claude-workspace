# Directive: Correspondence library (what was said, when; every claim checked against it)

## Goal

Operator (2026-12-10): "create a library where all these emails are stored and checked against ... timestamp it, so
that everything that has been said is in our library, and you verify any and every claim against it ... That also
has to go against the assumptions and decisions we make." One verbatim, timestamped, sha-pinned store of client
mail per project, a deterministic `verify` that stops a draft contradicting it, and an append-only log of our
assumptions and decisions with their basis.

## Inputs

1. `raw_messages.jsonl` from the mail capture: per line `message_id`, `thread_id`, `date` (ISO, RFC 2822 or epoch
   ms), `from`, `to`, `cc` (string or list), `subject`, `body`; optional `original_from` / `original_date` (a
   forward the capture already parsed; otherwise the tool parses the `Forwarded message` block). Gmail API shape
   (`id`, `threadId`, `internalDate`, `payload.headers`) is also accepted.
2. Drafts to verify: plain text or markdown (a `Subject:` line is ignored).

## Tools/Scripts

1. `python3 execution/crm_and_pm/correspondence_library.py [--lib DIR] ingest --raw FILE`
2. `... search --q TEXT [--from X] [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--json]`
3. `... verify --draft FILE [--json]` (exit 1 on any CONTRADICTED)
4. `... decision add --kind assumption|decision --text T --basis "msg:<id>|operator:<date quote>|none" --by claude|operator [--supersedes Dnnnn]`; `... decision list`
5. `... stats [--json]`
6. Tests: `python3 -m pytest tests/correspondence_library -q`
7. Default `--lib`: `deliverables/greenjobs_migration_2026-11-06/correspondence/`. Library outside the repo or the
   system temp dir is refused.

Reuses `execution/infrastructure/answer_map.py` (`tokens`, `sentences`) so both tools normalise text the same way;
`thread.json` is the answer map's input (`answer_map.py build --thread <lib>/thread.json`), author `us` for
prodcraft.fyi / debolshop senders, else the sender's display name.

## Steps

1. After every mail capture: `ingest`. Read any `FLAG body changed` line.
2. Before drafting: `search` for the topic; rebuild the answer map from `thread.json`.
3. Every assumption or decision we act on: `decision add` with its basis, the same turn it is made.
4. Before `/redteam` round 1: `verify --draft`; fix every CONTRADICTED; resolve every NOT FOUND claim (cite, reword
   as new, or log a decision); hand the output to the lenses with the fact-register and answer-map briefs.

## Outputs

`messages/<YYYY-MM-DD>_<HHMM>_<sender-local>_<msgid12>.txt` (UTC time; msgid12 = last 12 chars of a Gmail id, or a
sha1 tag of any other id; a tag collision gets `_2`), `index.jsonl`, `INDEX.md`, `thread.json`, `decisions.jsonl`.

## Output contract

1. `ingest`: one `ingest: read= new= unchanged= changed= restored= skipped=` line; FLAG lines on stderr.
2. `verify`: per claim sentence `SUPPORTED|CONTRADICTED|NOT FOUND: <sentence>` with `-> msg <id> <date> (<path>):
   "<library sentence>"` and a note; `DECISION Dnnnn` lines for basis issues; a final `verify:` counts line.
3. Exit 0 clean, 1 contradiction, 3 bad input (missing raw or draft, bad json, bad basis, unknown supersedes, path).

## Rules (verify, deterministic, no LLM)

1. Claim sentence = cites a date (ISO, "3 December", "Dec 3", a weekday), a promise ("we will", "promised",
   "committed"), "you asked", "you told us/said/confirmed", "as agreed", a figure, or a quoted phrase. List numbers
   ("5. ") are stripped first; they are not figures.
2. Library sentences come from each message's own text: `>` lines and everything after `On ... wrote:` are
   excluded, so a quote of someone else is never evidence of what the quoter said.
3. "You asked/told/said" claims match only client senders; "we/I said/promised" only ours.
4. A quoted phrase must appear verbatim (case and whitespace normalised) or the claim is NOT FOUND.
5. Otherwise: coverage = shared content words / claim content words (stopwords, digits and verbs like "said"
   removed), at least 2 shared. SUPPORTED at coverage >= 0.5 when every date in the claim is in the sentence or is
   the message's (or forward's) date, every figure is in the sentence, and negation agrees. CONTRADICTED at
   coverage >= 0.6 and density (shared / library sentence words) >= 0.3 when dates or figures are disjoint or
   negation differs. Else NOT FOUND.
6. Decisions are append-only; a row is never edited. `verify` lists active rows with basis `none` or a `msg:` id not
   in the library; it does not fail on them.

## Edge cases

1. Empty raw file: no-op, nothing created. Missing raw file: exit 3 (a missed capture must be loud).
2. Same id, new body sha: both versions kept (`_v2`), row flagged `body_changed`; re-running converges.
3. A message file deleted by hand is restored on the next ingest; a present file is never rewritten.
4. Records without an id or a text body are skipped with a stderr line; an empty-string body is kept.
5. Unparseable date: file stamp `0000-00-00_0000`, excluded from `thread.json`.
6. Known limit: two sentences about different quantities of the same things ("766 on greenjobs.ie" vs "224 short on
   greenjobs.ie") read as CONTRADICTED (1 of 212 claims on the sent GreenJobs mail, 2026-12-10). The evidence quote
   shows it; reword so the quantity is named, or log a decision with the basis.
7. Client text: `raw_messages.jsonl` is the tracked capture; derived copies (`messages/`, `index.jsonl`,
   `INDEX.md`, `thread.json`) are gitignored and rebuilt by `ingest`.

## Changelog

- 2026-12-10: created (ingest, search, verify, decision log, stats). First run on GreenJobs: 103 messages.
