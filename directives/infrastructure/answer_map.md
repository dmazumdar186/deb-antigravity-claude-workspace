# Directive: Answer map (client answers under the questions they answered)

## Goal

Before any reply or status report is drafted, know exactly which of our questions each client has answered, in
their own words, and which are still open. GreenJobs (2026-11-25): "client's earlier answers used under the question
they answered, nothing missed" failed 6 of 9 graded texts. Misses: a terse reply ("Yes but my guess is it'll be
Wed") put under the wrong item; an answer under one question read as answering another (Diana named rashieda.ely@
under the applications-inbox question); earlier answers not carried into later status reports; re-asking something
already answered; paraphrasing a person's words wrongly. The map quotes both sides verbatim and the `check` step
stops a draft that re-asks or calls an answered question unanswered.

## Inputs

- Our messages: `EMAIL_*.txt` / `STATUS_*.txt` (a `Subject:` line in the first 5 lines; date = the nearest
  `YYYY-MM-DD` walking up from the file name, so `outbound_2026-11-24b/` gives 2026-11-24). Include the questions
  file that was actually sent (e.g. `keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt`), or the client's terse replies
  have nothing to map to.
- Their messages: `SOURCE_<name>_<YYYY-MM-DD>.txt` (author from the file name, body as-is). Operator annotation
  paragraphs ("Pasted by the operator", "Mapping (operator session", "Header file facts", "Addresses in ...") are
  skipped as non-client words.
- Or an already-built `thread.json` (`{project, messages: [{id, author: "us"|name, date, subject, body}]}`), e.g. a
  Gmail export.
- Optional `confirmations.json` in the map folder: `{sid: {choice: qid | "new_point" | "none", text_sha}}`, the operator's rulings. `text_sha` (shown in ANSWER_MAP.md next to each sid) binds a ruling to the exact segment text: a changed text or an unknown sid stops the build (exit 3) until it is re-confirmed; a ruling is never silently re-applied to different words.

## Tools/Scripts

- `python3 execution/infrastructure/answer_map.py from-files --project P --ours FILE... --theirs FILE... [--out .tmp/answer_map/P/thread.json]`
- `python3 execution/infrastructure/answer_map.py build --thread .tmp/answer_map/P/thread.json [--out-dir DIR] [--confirm FILE] [--live --max-usd 0.05]`
- `python3 execution/infrastructure/answer_map.py check --map .tmp/answer_map/P/answer_map.json --draft D... [--brief OUT.md] [--json]`
- Tests: `python3 -m pytest tests/answer_map -q`

## Rules

1. The map is built (or rebuilt) before drafting any reply or status report to the client; the drafter reads
   `ANSWER_MAP.md` first.
2. The operator is never asked to map or confirm segments (operator 2026-11-25: guardrails must save operator time,
   not add asks). `needs_confirm` items go to the round-1 red-team lenses as "unclear: check against the
   client's words". `confirmations.json` stays optional, for rulings the operator volunteers.
3. Scope is what clients answered or said. Contract, legal, price and VAT terms are the operator's calls and are
   never settled by this map.
4. Questions: every numbered point (`N. ` plus its indented continuation lines) and every `?` sentence outside a
   numbered point, verbatim. qid = `<date>-<msgid>-<n>`.
5. Mapping order: inline first (a client line repeating our question, `>`-quoted or a near-copy, and the reply
   text after it; confidence 1.0, `mapped`). Everything else is a lexical guess, always `needs_confirm`; a terse
   reply (<= 25 words, weak match) is proposed for the first question of our latest message to that author.
   `--live` replaces the guesses with one Jev `decide_many` call; confidence < 0.70 stays `needs_confirm`.
   Only questions asked before the reply's date are candidates (inline quotes may be same-day).
6. Verbatim quotes are never paraphrased: drafts quote or restate from the map, not from memory.
7. Client text stays in `.tmp/` (gitignored). `--out` outside the repo or system temp dir is refused; inside the
   repo but outside `.tmp/` prints a warning.
8. Spend: `--live` estimates first and refuses above `--max-usd` (nothing sent), then logs a row to
   `.tmp/jev_ledger.jsonl` with `caller: answer_map`.

## Steps

1. `from-files` with every sent email, status report and client SOURCE file for the project.
2. `build` (offline). `ANSWER_MAP.md` lists unclear items under "Unclear: reviewers check against the client's words".
3. Optional `build --live --max-usd 0.05` to cut the confirmation list; review what stays `needs_confirm`.
4. Operator rules on each `needs_confirm` once (`confirmations.json`); rebuild.
5. Draft. Then `check --draft D --brief .tmp/redteam/<slug>.answers.md`; fix every FAIL; the `/redteam` step 1
   hands the brief to every lens.

## Outputs

- `.tmp/answer_map/<P>/thread.json`, `answer_map.json` (questions with answers, segments, counts, jev info) and
  `ANSWER_MAP.md`.
- `check`: stdout FAIL lines with the earlier answer verbatim (author, date) and must-check items; `--brief`
  markdown. Exit 0 clean, 1 FAIL (re-ask, says-missing) or budget refusal, 3 error (bad json, missing file, path).

## Output contract

`ANSWER_MAP.md`, in order: per question (asked date, recipient, verbatim text) its answers (author, date, verbatim
quote, method, confidence, status) or **UNANSWERED**; "Client points that answer no question"; "Needs operator
confirmation" with each segment verbatim and the proposed question. No paraphrase anywhere.

## Edge cases

- A client restating our question as their answer ("No recruiter uses idibu") is kept as an answer: an unmarked
  line counts as a quote only if it ends in `?` or is a near-copy (Dice >= 0.85).
- Questions the client quotes but that are not in our files (Diana's 19 Nov reply quotes an email not in the repo)
  cannot map; add the sent email to `--ours`.
- Same-day exchanges: lexical/Jev candidates are strictly earlier dates (no time of day in file names); confirm
  same-day answers by hand.
- Long numbered items share words with many sentences, so must-check lists can be long; they never fail alone.
- Jev error or a pick of a later-dated question: `needs_confirm`, with a note.

## Changelog

- 2026-11-25: audit round 1 fixes: terse answers ("Yes.", "Done.") never dropped as a name block (only lines after a removed sign-off are); confirmations bound to text_sha; greeting prefix case-insensitive; says-missing threshold 0.25.

- 2026-11-25: created after the GreenJobs grading (6/9 fails on "earlier answers used under the question they
  answered").
