# Directive: Shadow evals (every turn, every session, every workflow)

## Goal

Apply the "Building AI Evals" guide (operator, 2026-11-25) to everything the workspace produces, not only emails:
1. criteria: every workflow has an eval sheet (`evals/<slug>/rubric.json`) of atomic yes/no questions on helpful,
   honest and harmless, each sourced to its directive or a brain lesson;
2. automated: at the end of every turn in every session a Stop hook grades what the turn changed against the sheet
   of the workflow it belongs to, using Jev (the guide's cheap decision model) for every non-deterministic question;
3. cost: one Jev call per touched workflow per turn (about $0.0001), capped per day.
The operator is never asked to grade anything here; misses are caught before the work reaches them.

## Inputs

- `evals/<slug>/rubric.json` with `applies_to` (repo globs the workflow owns or produces) and `questions`
  (schema: `directives/infrastructure/eval_sheets.md`). Sheets without `applies_to` are not shadow-graded.
- Files changed since the session's watermark (commits since the last graded HEAD plus dirty files whose content
  changed). The first turn of a session only sets the watermark.

## Tools/Scripts

- `execution/infrastructure/shadow_eval.py hook` (Stop hook, `.claude/hooks/shadow-eval.sh`, timeout 60 s)
- `python3 execution/infrastructure/shadow_eval.py run --files F... [--base REF] [--live]` (manual)
- `python3 execution/infrastructure/shadow_eval.py report [--days 7]` (per-workflow pass/unsure/fail/unmeasured)
- Tests: `python3 -m pytest tests/shadow_eval -q`

## Rules

- Verdict per question from Jev's P(yes): < 0.2 = fail, 0.2-0.7 = unsure (logged), >= 0.7 = pass. A question the
  change does not touch counts as yes.
- Any fail blocks the stop once per finding set with each finding, its files and its rule; the agent fixes it or
  shows with evidence it is a false alarm. The same findings never block twice (no loops).
- Never blocks on: no key, Jev error, daily cap reached ($0.25), crash (logged to `.tmp/shadow_eval/errors.log`).
- Time budget 40 s per turn (hook timeout 60 s): workflows after it are logged `unmeasured`. The watermark advances
  before grading, so a killed hook never re-grades or re-spends.
- A block lists at most 10 findings (about 1.2k tokens worst case, only on a real defect); at most 3 blocks an hour
  per session, after which findings are logged only. A keyless clone logs one row per turn.
- Judges are uncalibrated until golden rows exist (guide ch. 10): the threshold is strict on purpose; every
  operator-found miss goes to the escaped-defect ledger and sharpens the sheet.
- Sheet scope: never contract, legal, price, VAT or agreement terms (operator's calls). A question kept for the
  operator's own grading but never auto-judged carries `"shadow": false`.
- Every `source` cites `path:line (quote)`; `tests/eval_sheet/test_rubric_sources.py` fails any citation whose quote
  is not at that line.
- New workflow or new client project: write its sheet (with `applies_to`) in the same commit as its directive.

## Outputs

`.tmp/shadow_eval/log.jsonl` (one row per graded question), `state_<session>.json` (watermark, blocked keys),
`spend_<date>.txt`; ledger row `caller=shadow_eval` in `.tmp/jev_ledger.jsonl`; Stop-hook block JSON on a fail.

## Edge cases

Deleted files are graded as "(deleted f)". Diffs over 12,000 characters are truncated. Files under `.tmp/`, `evals/`,
`.claude/worktrees/` and brain observations are never graded. Deterministic questions run in `eval_run.py`, not here.

## Proof (2026-11-25)

A planted GreenJobs email (signature, '-' bullets, internal paths, another client named, "real emails went out") was
blocked live on 2 confident NOs (format P=0.02, internal notes P=0.02) for $0.00009; the false "real emails went out"
scored 0.22 (unsure, logged), and is caught by the fact register in the send gate.

## Changelog

- 2026-11-25: audit round 1 fixes: NUL-separated git paths (renames, spaces), time budget, watermark first, bounded
  block note, hourly block cap, keyless single row; documenter sheet narrowed from every directive to its own.

- 2026-11-25: created.
