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

## Enforcement

Bound into `redteam_gate.py record` for every project (see `directives/infrastructure/redteam_gate.md`, "Bound project
checks"): a new client project (deliverables folder from 2026-11-25) cannot record a pass without a register.

## Tools/Scripts

- `python3 execution/infrastructure/fact_register.py check --project P --draft D... [--as-of DATE] [--brief OUT.md] [--json]`
- `python3 execution/infrastructure/fact_register.py replay --project P [--json]`
- Tests: `python3 -m pytest tests/fact_register -q`

## Rules

- **Contradiction** (a `contradicts` regex matches a sentence while the fact is active) = FAIL, exit 1. Fix the
  draft, or, if the fact itself changed, add the new fact (with `since`) and set `until` on the old one.
- **Format** (email drafts only): any line starting `-`/`•`/`*`, or any text after the last sign-off line
  ("Thanks,", "Best," ...), fails (CLAUDE.md emails rule 2026-11-24).
- **Retraction**: a sentence that quotes an old claim to withdraw it needs BOTH a reported-speech verb ("said",
  "wrote", "told you") and a withdrawal marker ("one change to my email", "no longer applies", "withdrawn"); then it is
  a must-check item, not a fail. "Correction:" alone, or "I said X and that still stands", still fails.
- **Negation**: a negation within 25 characters before the matched phrase ("nobody needs to re-register", "not
  using X") demotes the hit to must-check.
- Register validation: `since`/`until` must be YYYY-MM-DD and `until` after `since`, else exit 3.
- **Must-check**: a sentence matching a fact's `topics` lists that fact; `--brief` writes the list for the round-1
  red-team brief (every lens gets it with the sources). It never fails on its own.
- **Scope**: operational project facts only (dates, what moves, sign-in, alerts, who does what). Never contract,
  legal, DPA, price, VAT, cost or support terms: those are the operator's calls unless the operator asks.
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

## Steps

1. Before red-team round 1: `check --project P --draft D --brief .tmp/redteam/<slug>.facts.md`; fix every CONTRADICTS
   and FORMAT line; pass the brief to every lens with the sources (redteam skill step 1).
2. When the operator rules or a client answers: add the fact (source, since), set `until` on the one it replaces.
3. Weekly, after new escapes: label each in `escape_fact_labels.json`, run `replay`, sharpen facts that missed
   (record them under `in_sample_added`), keep the 25 Nov sent emails at 0 false alarms.

## Outputs

stdout only (plus the optional `--brief` markdown). Nothing else is written. Must-check line lists show at most 10
line numbers per fact.

## Output contract

`check` prints one line per draft (`ok|FAIL contradictions= format= must_check=`), then each CONTRADICTS / FORMAT
finding with the fact and source, then must-check ids. `replay` prints one row per escape and a JSON summary.

## Edge cases

Missing or malformed register, bad regex, duplicate id, missing draft, bad project slug → exit 3. A fact not yet
`since` on the as-of date is inactive (a late fact is not a miss). Sentences never span lines. Dates are day-granular: a fact settled on the evening of day D also flags a draft
written that morning (useful: such drafts needed withdrawing). The email format lint has no date window.
Known limits (audit round 2, MINOR): an unrelated negation in an earlier clause within 25 characters, or "withdraw
nothing", demotes a real contradiction to must-check; it is still listed in the round-1 brief, never silently passed.

## GreenJobs baseline (2026-11-25)

Register: 29 operational facts (built blind from decision docs). Scope rule (operator 2026-11-25): contract, legal,
DPA, price, VAT, cost and support terms are the operator's calls and never go in a register; escapes about them are
out of scope. Replay on 23 logged escapes: 12 replayable, 10 out of scope, 1 not replayable; 7/12 caught (58%),
12/12 caught or flagged (100%), in-sample regexes included. False alarms on the 25 Nov sent emails: 0 of 5.

## Changelog

- 2026-11-25: created (check, replay, email format lint; GreenJobs register built blind from decision docs).
