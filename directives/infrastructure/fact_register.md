# Directive: Fact register (settled facts every outward text must agree with)

## Goal

Stop stale or contradicting statements reaching red-team round 2 or the operator. The GreenJobs escaped-defect
baseline (2026-11-25, 22 escapes over 10 deliverables) was mostly "wrong_fact": not a bad number, but a sentence
stating an older version of a settled fact (date moves vs fixed, password vs emailed link, alerts on vs held). The
lexical `redteam_gate.py ground` step cannot see those. This check runs before round 1 so round 1 catches them.

## Inputs

- `evals/{project}/facts.json`: `{project, facts: [{id, statement, topics: [regex], contradicts: [regex], source,
  since: YYYY-MM-DD, until: YYYY-MM-DD|null}]}`. Regexes are Python, case-insensitive, sentence-level. `until` is
  exclusive: a superseded fact keeps its window so a replay on an old draft uses the facts known then.
- Draft files (plain text / markdown; emails carry a `Subject:` line in the first 5 lines).

## Tools/Scripts

- `python3 execution/infrastructure/fact_register.py check --project P --draft D... [--as-of DATE] [--brief OUT.md] [--json]`
- `python3 execution/infrastructure/fact_register.py replay --project P [--json]`
- Tests: `python3 -m pytest tests/fact_register -q`

## Rules

- **Contradiction** (a `contradicts` regex matches a sentence while the fact is active) = FAIL, exit 1. Fix the
  draft, or, if the fact itself changed, add the new fact (with `since`) and set `until` on the old one.
- **Format** (email drafts only): any line starting `-`/`•`/`*`, or any text after the last sign-off line
  ("Thanks,", "Best," ...), fails (CLAUDE.md emails rule 2026-11-24).
- **Retraction**: a sentence that quotes an old claim to withdraw it ("said", "wrote", "no longer applies",
  "correction") is a must-check item, not a fail.
- **Must-check**: a sentence matching a fact's `topics` lists that fact; `--brief` writes the list for the round-1
  red-team brief (every lens gets it with the sources). It never fails on its own.
- Register entries come from decision documents, operator rulings and client replies, each with a `source` line;
  never from a model's recall. When the operator rules or a client answers, update the register in the same commit.
- Every escape later logged in `escaped_defects.py` that the register should have caught: add or sharpen the fact.

## Measure

`replay` re-runs the check on the version before each logged escape's fix commit (register as of that commit's
date). `caught` = a contradiction or format finding on the lines the fix changed; `flagged` = a must-check item on
those lines; `missed`; `no_diff` = evidence has no replayable commit (operator-found, no fix commit). Report
caught_rate and caught_or_flagged_rate over replayable rows. `evals/P/escape_fact_labels.json` (`{labels: {escape_id:
[fact ids] | [] | ["FORMAT"]}}`) scopes each escape to its facts: a hit on another fact is not a catch (several
escapes often share one fix commit); `[]` = not a settled-fact issue (out_of_scope). A FORMAT escape with no fix
commit is judged on the current file. A register written after reading the escapes is
in-sample; say so when reporting.

## Output contract

`check` prints one line per draft (`ok|FAIL contradictions= format= must_check=`), then each CONTRADICTS / FORMAT
finding with the fact and source, then must-check ids. `replay` prints one row per escape and a JSON summary.

## Edge cases

Missing or malformed register, bad regex, duplicate id, missing draft, bad project slug → exit 3. A fact not yet
`since` on the as-of date is inactive (a late fact is not a miss). Sentences never span lines. Dates are day-granular: a fact settled on the evening of day D also flags a draft
written that morning (useful: such drafts needed withdrawing). The email format lint has no date window.

## GreenJobs baseline (2026-11-25)

Register: 39 facts (27 current, 12 superseded), built blind from decision docs. Replay on 23 logged escapes:
blind register 4/20 caught (20%), 15/20 caught or flagged (75%). After sharpening 8 facts on the escapes
(`in_sample_added` in facts.json, in-sample): 12/19 caught (63%), 17/19 caught or flagged (89%); 3 out of scope
(answer mapping, wording), 1 not replayable. False alarms on the 25 Nov sent emails: 0 of 5.

## Changelog

- 2026-11-25: created (check, replay, email format lint; GreenJobs register built blind from decision docs).
