# Value/effort gate (adopted 2026-11-26, operator order)

**Goal.** Nothing that changes what the model sees on a call (brain caps, core, router, skills, rules,
CLAUDE.md, hooks that inject context) ships until it is measured to raise efficiency: more value per token.
Tokens and output efficiency are the workspace's revenue and profit.

## Enforcement

`.githooks/pre-commit` (installed by `bash scripts/install_hooks.sh`) runs the gate with `--base HEAD` against
the working tree whenever a staged path is per-call context: CLAUDE.md / AGENTS.md / GEMINI.md, `.claude/rules|skills|
brain/lessons|jev|hooks/`, `.claude/settings.json`, `brain.py`, `jev_router.py`. HOLD or REVERT blocks the commit;
unmeasured warns. Newly added lesson files are exempt, so the brain's capture step is never blocked; their value
is measured by the weekly brain eval. Edits to existing lessons stay gated. Operator override: `VALUE_EFFORT_ACK="<reason>" git commit ...`, with the reason in the message.
Proven 2026-11-26: a staged 600-char rule probe was blocked (HOLD, G −1.1%).

## Inputs

`--base <ref before>` (default `HEAD~1`), `--head <ref after>` (default: working tree), `--prompts N` (30),
`--calls c` (10), `--router-chars` (130, measured from the router's hook lines), `--boot` (10000), `--seed`, `--json`, `--base-raw PATH`
(Jev picks replayed on the base wording; pairs a reword comparison, so DEPLOY is not withheld).
Reads the benchmark, `labels.json`, `.tmp/brain_eval_jev_raw.json`, and at each ref the lesson strengths,
`brain.py` caps, `.claude/jev/state.json` and model-invocable skill descriptions.

## Tools/Scripts

`execution/infrastructure/value_effort.py` (tests: `tests/test_value_effort.py`). $0: it scores from the saved
raw Jev picks; if they are stale or absent, run `python3 execution/infrastructure/brain_eval.py sweep` once
(Jev, budget-guarded).

## Outputs

A markdown table on stdout (JSON with `--json`): ER, core chars, skill-description chars, inject/prompt,
router/prompt, tokens/session, cache-aware cost and η per state; then ΔER with its CI, Δtokens, G with its CI,
P(G>0), VE and the verdict. Exit code per the verdict table. Writes nothing.

## Steps

1. Commit or stash the change; note the ref before it.
2. Run `value_effort.py --base <ref before>`.
3. Ship on DEPLOY or NOOP; HOLD keeps the base; REVERT reverts.
4. Report ΔER (CI), Δtokens/session and G to the operator in one table.

## The math

Per benchmark prompt *i* (144 labelled prompts, `.claude/brain/eval/benchmark.jsonl`), state *s*:

- `H_i = |rel_i ∩ (got_i ∪ Core_s)|`, `R_i = |rel_i|`, `J_i` = chars injected per prompt
- value `ER_s = ΣH_i / ΣR_i` (effective recall: relevant lessons that reach the model)
- fixed prefix `F_s` = core chars + model-invocable skill descriptions (re-sent every call)
- per-prompt add `A_s` = mean `J_i` + Jev router chars (persists for the rest of the session)
- tokens per session `T_s = c·(N·F_s + A_s·N(N+1)/2) / 4`; defaults N = 30 prompts, c = 10 calls/prompt
- cache-aware cost = 1.25 × fresh tokens + 0.1 × re-read tokens (input-token equivalents)
- efficiency `η_s = ER_s / T_s`; gain `G = η_head/η_base − 1`; value/effort `VE = ΔER / ΔT`
- paired bootstrap (10,000 resamples of prompts) → 95% CI for ΔER and G, and P(G > 0)

## Verdict (exit code)

| Verdict | Rule | Action |
|---|---|---|
| DEPLOY (0) | P(G>0) ≥ 0.95 and CI_low(ΔER) ≥ −0.01 | ship |
| NOOP (0) | no token and no value change | ship if wanted |
| HOLD (2) | inconclusive | keep base; do not ship |
| REVERT (1) | P(G>0) ≤ 0.05 | revert |

Cheaper-but-worse never auto-deploys (the ΔER floor). Unmeasured is not a pass.

## Edge cases

- Changes with zero per-call tokens and no benchmark-visible value (a skill behind
  `disable-model-invocation`, an offline eval) read NOOP on this gate. They still need their own measured
  value before shipping; a NOOP is not evidence of benefit.
- The judge's own reliability bounds every number: if `judge_sanity` in the brain eval is below floor
  (0.062 on 2026-11-26), treat small G as noise and prefer HOLD.
- The hook measures the working tree, so unstaged context edits count too; stage or stash them first.
- Reworded lessons: each ref scores with its own rule text (so its own judge labels), but both use the one saved
  Jev replay. The base side then pairs old-wording labels with new-wording picks, which is biased toward head, so
  DEPLOY is withheld (HOLD) and the lesson ids are listed. A fair verdict needs a replay of each wording; each
  replay is $0.076 of the $0.50 daily eval cap. `brain_eval.save_raw` archives every replay to
  `.tmp/jev_raws/<raw_key>.json`; when replays of both wordings are there (key = Jev question + active lessons'
  rule and triggers), the gate and the pre-commit hook pair them automatically and do not withhold.
- Stale saved picks (key != `brain_eval.raw_key` of the current lessons) make every verdict provisional, even with
  no rule-text change between the refs. On 2026-11-26 the k10 cap read REVERT on stale picks. The likely causes,
  unconfirmed: the replay ran while one lesson carried an uncommitted wording, and 10 lessons had no picks.
  Re-replay before trusting the verdict.
- `brain_eval.py run` keeps only labels for the current wording of each lesson. Labels for an alternative
  wording survive `sweep` but not `run`.
- New lessons have no saved Jev picks and are scored keyword-only until the next `brain_eval.py sweep`
  (the report states the count).
- N and c are a session model, not measured per session; override with `--prompts/--calls` from
  `token_usage_report.py` when the shape of work changes.

## History

- 2026-11-26: born after an AIS-OS install session (10,000 bootstrap resamples, 139 prompts, N=30, c=10).
  | change | ΔER (95% CI) | Δtokens/session | G (95% CI) | P(G>0) | verdict |
  |---|---|---|---|---|---|
  | session net 742cbd0e → 8079b02a | −0.011 (−0.046, +0.024) | −31,661 | −0.6% (−5.0, +4.1) | 0.402 | HOLD |
  | brain cap k5/1500 → k10/3000 | +0.050 (+0.028, +0.071) | +144,058 | +2.7% (+0.4, +5.2) | 0.988 | DEPLOY |
  | core promotion (fewest-steps in, close-loop out) | −0.060 (−0.083, −0.037) | −175,719 | −3.2% (−6.2, −0.1) | 0.022 | REVERT |
  Operator ordered a full revert (34d3e90a, gate NOOP vs 742cbd0e); the cap change was then re-deployed alone
  through the gate (DEPLOY). grill-me and the system_eval cadence checks stay reverted: zero per-call tokens,
  value unmeasured.
- 2026-11-26: the judge_sanity fix is pending. The fewest-steps lesson was judged relevant to 30 of 32 negative
  prompts (sanity 0.062). A rewording to its real scope ("On a build, fix or change request, ...") got labels on
  all 144 prompts (143 judge calls, kept in labels.json) and took sanity to 0.861. Jev picked it on 2/36
  negatives and 99/108 others. The gate read HOLD because the picks were unpaired. The operator chose to wait for
  a paired replay on 2026-11-27 (budget reset), so the wording stays on the old text until then. This also taught
  the gate rule-text awareness.
- 2026-11-27: paired replay (one Jev replay per wording, $0.076 each; `--base-raw` added). Reword of the fewest-steps
  lesson: judge_sanity 0.062 → 0.861; ΔER +0.013 (−0.002, +0.029); Δtokens/session +6,624; G +1.8% (−0.1, +4.0);
  P(G>0) 0.969; DEPLOY. Shipped.
