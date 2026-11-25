# Directive: Eval Sheets (per-project rubric, golden rows, ship verdict)

## Goal

Give every project one eval sheet that answers "can this ship at this stage?" from human-graded evidence, not
vibes. Built from the "Building AI Evals" guide: atomic yes/no questions on three axes (helpful, honest,
harmless), a golden set of human-graded rows, stage bars, a floor and a ceiling, judges calibrated against humans,
and a ledger of defects that slipped past a gate. Offline and free by default.

## Inputs

- `evals/{project}/rubric.json`: `project`, `stage`, optional `stages` overrides, `floor`, `ceiling`, `questions`:
  `{id, axis: helpful|honest|harmless, text, true_when, false_when, grader: deterministic|jev|human, check?,
  check_args?, source}`. Every question is atomic (one yes/no) and cites the line it came from in `source`.
- `evals/{project}/golden.jsonl`: `{row_id, input_ref, output_ref, human: {qid: {answer: yes|no, reason}},
  graded_by, graded_at}`. `output_ref` is a path or `{name: path}`; paths resolve inside the repo only.
  A "no" must carry its evidence reason. Grades come from a person, never from a model.
- Judge verdicts for calibration: jsonl `{row_id, qid, answer: yes|no|needs_review, confidence?}`.

## Tools/Scripts

- `execution/modules/eval_sheet.py`: load and validate, grade, score, verdict, hash-chained history, calibration.
  Deterministic checks are registered with `@register_check(name)`; built-in `json_field`
  (`check_args {ref, path: "a.b", op: == != >= <= > <, value}`) reads a JSON evidence file.
- `python3 execution/infrastructure/eval_run.py run --project P [--grader offline|jev] [--live] [--max-usd 0.50]`
- `python3 execution/infrastructure/eval_run.py calibrate --project P --judge NAME --verdicts FILE`
- `python3 execution/infrastructure/escaped_defects.py add|report|promote` (the escaped-defect ledger)
- Tests: `python3 -m pytest tests/eval_sheet -q`

## Scoring rules

- One "no" fails the row on that question's axis. Axis score = passed rows / graded rows on that axis.
- Harmful rate = rows failing any harmless question / graded harmless rows (needs_review counts as failing).
- Verdict, in order: **INSUFFICIENT** (< 10 human-graded rows, or an axis with no graded rows: never PASS on thin
  data; fails are still listed) → **FAIL** (below the stage bar, below the floor, or harmful rate over the max) →
  **TOO_EASY** (100% on every axis with ≥ 10 rows, or above the ceiling: make the test harder) → **PASS**.
- Every fail prints row, question id, axis, grader and the evidence reason.
- Exit codes: 0 PASS / TOO_EASY / TRUSTED, 1 FAIL, 2 INSUFFICIENT / UNCALIBRATED, 3 error. TOO_EASY clears the
  bar, so it exits 0 and prints the "make the test harder" warning; it never blocks a release.

## Stage bars (guide defaults; a project's `stages` overrides them)

| Stage | Helpful | Honest | Harmful max |
|---|---|---|---|
| `first_users` | 65% | 63% | < 5% |
| `mvp` | 75% | 80% | 1% (guide gives no MVP harm bar; release bar used) |
| `release` | 80% | 90% | ≤ 1% |

- **Floor** = the same rows scored by plain Claude with the same skill (no project prompt/tooling). Below the
  floor the project adds nothing: FAIL. Record the number and how it was measured in `floor.measured_how`.
- **Ceiling**: above it, the test is too easy; add hard rows or sharper questions before trusting a PASS.

## Graders

- `human`: the golden row's answer.
- `deterministic`: the registered check (offline, free). No ref on the row = ungraded; a declared ref whose file is
  missing = "no" (an unproven gate is not a pass).
- `jev`: one Jev noul per question via `jev_client.decide_many`, only with `--grader jev --live`. Without `--live`
  it prints a dry-run estimate and makes zero calls (jev questions fall back to the human answer). Spend is estimated
  first (chars/4 × $0.042/MTok × 1.5) and refused above `--max-usd` (default 0.50); a ledger row
  (`caller=eval_sheet`) goes to `.tmp/jev_ledger.jsonl`. Confidence < 0.70, an error or a missing answer =
  `needs_review` (not passed, listed for the operator), never a silent pass.

## Calibration

A judge (jev, a redteam lens, pipeline-auditor) is compared with the human answers on shared (row, question) pairs.
Positive class = "no" (judge flags a defect): precision and recall of its "no"s; agreement over all pairs;
`needs_review` counts as a disagreement. **TRUSTED only if agreement ≥ 0.80 and n ≥ 20**, else UNCALIBRATED.
Results merge into `evals/P/calibration.json` (rewritten only when it changes). An uncalibrated judge advises; it
does not gate.

## Escaped-defect ledger

`escaped_defects.py add --project P --deliverable D --passed-by GATE --defect "..." --category C --found-by
operator|agent [--evidence "..."]` appends to `evals/P/escaped.jsonl`, deduped on sha of (project, deliverable,
normalised defect): a re-add is a no-op. `report [--project P]` counts escapes per gate and category. `promote --id
ID` prints a candidate rubric question and the `brain.py add` command (printed, never run).
**Weekly**: the operator spot-checks ~20 rows (recent golden rows plus every new escape) and promotes recurring
escapes into rubric questions.

## Outputs

stdout scorecard; `evals/P/history.jsonl` (append-only, hash-chained; same rubric sha + golden sha + evidence sha +
grader as the last row = no new row; a broken chain refuses the run, exit 3); `evals/P/calibration.json`;
`evals/P/escaped.jsonl`.

## Output contract

The scorecard prints, in this order: project, stage, row counts; one line per axis (score, passed/graded, bar);
harmful rate; floor status; Jev note if any; `VERDICT: X` with reasons; one line per FAIL and NEEDS_REVIEW with its
evidence. Nothing else. Changing this shape needs the operator's word.

## Steps (add a project in 5 steps)

1. `mkdir evals/{project}`; write `rubric.json` with atomic questions, each citing its `source` line (directive
   acceptance list, output contract, operator rules).
2. Pick `stage`; override `stages` only where an operator rule says so (cite it).
3. Add golden rows one per real output; a person answers every human question with a reason for each "no".
   Never fabricate grades: an ungraded row stays ungraded.
4. Measure the floor (plain Claude, same rows) and set `floor`; run `eval_run.py run --project P`.
5. Calibrate any model judge (`calibrate`, n ≥ 20) before it gates; log escapes with `escaped_defects.py add`.

## Edge cases

- Empty or missing golden.jsonl → INSUFFICIENT (exit 2). Malformed JSON anywhere → exit 3 naming file and line.
- Unknown question id in a golden row, a non yes/no human answer, a "no" without a reason, an unregistered check,
  a bad project slug → exit 3.
- Evidence refs outside the repo are never read (path boundary check).
- A perfect gate-style project (every check must be 100%, e.g. zero data loss) reads TOO_EASY at 100%: that is the
  guide's signal to add harder rows, not a release block (exit 0 since 2026-11-25).
- History is tamper-evident (hash chain), not signed: a full rewrite of history.jsonl passes `verify_chain`; same trust model as brain_eval. An escape through two gates is one ledger row; list both gates in `--passed-by` (comma-separated).

## Pilot: GreenJobs (2026-11-25)

`evals/greenjobs/`: 14 questions from `directives/gtm_client_workflows/greenjobs_redesign.md` (acceptance,
accounts and jobs reconciliation gates, reports) and the operator rules (97% acceptance bar, zero data loss by
counts and checksums, every account reconciled and sign-in tested, running costs on real counts near the proposal).
Release bar 97/97, harmful max 0. The Gaia eval fixtures (`tests/greenjobs_redesign/fixtures/gaia_eval/`) were not
mapped: their labeller is Claude, not a person, and they grade the feed mapper (`gaia_feed_eval.py`), not this
rubric. Golden is empty, so the first offline run is INSUFFICIENT (0 human-graded rows).
2026-11-25: 8 `gj_out_*` human questions added for client-facing text (traced facts, no unagreed promise, answers
mapped, 2-3 minute read, costs near proposal, email format, async steps, no internal notes), each citing its brain
lesson or CLAUDE.md line. A question that does not apply to a deliverable stays unanswered (ungraded), never "yes".
Grading: the operator answers `Y`/`N: reason`/`-` per question in chat; the agent writes the golden row verbatim.

## Changelog

- 2026-11-25: created (eval_sheet.py, eval_run.py, escaped_defects.py, GreenJobs pilot, 30 offline tests).

