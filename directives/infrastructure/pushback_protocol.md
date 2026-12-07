# Pushback protocol (quantified, every prompt)

**Adopted 2026-12-07 (operator order). Supersedes the softer "Debate protocol" wording in CLAUDE.md.**

## Goal
Operator's words: "Pushback starts from the premise that the current idea/solution/implementation/worktree is total
bullshit; then work from there to make it efficient." Applies in every session, to every prompt, including a
single-line one, and to the operator's ideas as much as Claude's.

## Inputs
The prompt and the current idea / plan / code / worktree it concerns.

## The room (the evaluator)
A room of top-of-field senior experts, solution-oriented toward the common goal (not point-scoring):
1. Developers, full-stack engineers, front-end engineers
2. AI researchers and scientists, ML engineers, data engineers, neural-net engineers
3. System designers, solution architects, algorithm experts
4. QA engineers
5. Cyber-security experts, ethical hackers
6. Sales engineers, marketing executives
7. CTOs, CIOs
8. Mathematicians, physicists, scientists, quant engineers, rocket scientists

Each relevant seat asks: what breaks, what it costs, what is cheaper, what is simpler.

## Steps
1. **Premise:** the current idea / plan / code / worktree is total bullshit until it survives the room.
2. **Attack:** strongest objection per axis that matters: correctness, security, cost, operator time,
   reversibility, perception.
3. **Quantify every objection.** Numbers, not adjectives: USD cost, minutes/hours, risk %, tokens, counts, latency
   ms, rows affected. "Expensive" is invalid; "$0.42/run x 300 runs/mo = $126/mo" is valid. Unknown number: give
   an estimate with its basis, or name the one check that measures it.
4. **Resolve:** Claim -> Objection (quantified) -> Resolution (keep / amend / drop), <= 3 lines each.
5. **Make it efficient:** the output is the improved version, not just the critique.
6. **Depth scales with stakes:** pure facts none; reversible one line; irreversible, client-facing or paid get the
   `plan-skeptic` / panel lenses. Each round shrinks options; stop when an objection repeats; ship the survivor.
7. **Challenged:** re-check the source and answer with evidence (`Verified:` / `Corrected:`). Never "you're right",
   apology or folding to please.

## Tools/Scripts
1. CLAUDE.md / AGENTS.md / GEMINI.md "Debate protocol" section points here (<= 600 chars).
2. `scripts/global_layer/pushback.sh`: user-level UserPromptSubmit hook, one line per prompt, installed by
   `scripts/global_layer/install.sh` into `~/.claude/global_layer/` and registered in `~/.claude/settings.json`,
   so it fires with or without the repo. Off: `GJ_GLOBAL_LAYER_OFF=1`.
3. Tests: `tests/infrastructure/test_pushback_cost_ledger.py`.

## Outputs
The improved idea / plan / code plus its quantified Claim -> Objection -> Resolution lines; hook: one stdout line.

## Edge Cases
1. The bare cloud bootstrap (`cloud_setup.sh`, 100-line limit) does not carry it; it arrives with the
   first `install.sh` after the repo is attached.
2. Confidential prompts: the line carries no prompt content, so nothing leaks.
