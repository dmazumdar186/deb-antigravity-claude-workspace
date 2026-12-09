# Context threshold: absolute tokens, not a percentage (2026-12-07)

Decision: hand off at **160,000 tokens** (`HANDOFF_TOKENS`), auto-compact window **200,000**. Supersedes the 35% cap.

## Why a number beats a percentage
1. Quality falls with absolute input length, whatever the window size.
   1. Chroma "Context Rot" (2025): accuracy drops on all 18 tested models as input grows, even on simple retrieval.
   2. NoLiMa (Modarressi et al., ICML 2025): at 32K tokens 11 of 13 models fall below half their short-context score.
   3. RULER (Hsieh et al., 2024): effective context is far below the advertised window for most models.
   4. Lost in the Middle (Liu et al., TACL 2024): facts in the middle of long inputs are used least.
   5. Anthropic, "Effective context engineering for AI agents" (2025): context is a finite attention budget; aim for
      the smallest set of high-signal tokens.
2. Cost per call scales with absolute tokens. Every call re-sends the whole context, cached reads included. No
   long-context surcharge applies, so the cost is linear in tokens per call: a cached call at 300k costs ~4.3x one at 70k.
3. A percentage of a 1M window (35% = ~343k) let sessions run to 343k, deep into the degraded zone. The same
   35% on a 200k window would be 70k. One rule, two very different behaviours: a % is the wrong unit.

## The cost curve (the "exponential" question)
1. Each turn re-sends everything before it, so total tokens over N turns grow as g*N(N+1)/2: quadratic, not linear.
2. Quality per turn falls as context grows (section 1). Output value per token therefore falls faster than cost rises.
3. Inverted: short sessions plus a small fixed prefix give the steepest value-per-token curve. That is the "rocket on
   almost no fuel" shape; it is achieved by cutting tokens, not by any single threshold.

## Why 160,000 and not 70,000
1. Measured fixed prefix of a fresh session on 7 Dec: 95,073 tokens (CLAUDE.md, rules, skill descriptions, tool
   schemas, hooks). A 70k cap would fire before the first prompt.
2. 160k = ~95k fixed + ~65k working context. `CLAUDE_CODE_AUTO_COMPACT_WINDOW` has a 100k floor; 200k puts the
   in-place compact (~183k) above the handoff, as a backstop only.

## The main lever
Shrink the 95k fixed prefix: every token removed there is saved on every call in every session and sub-agent.
Targets: unused MCP servers and plugin skills, skill descriptions over 250 chars, unscoped rules.
If the prefix drops to ~50k, lower `HANDOFF_TOKENS` to ~120k with no loss of working room.

## Re-measured 2026-12-09 (supersedes the 160k figure above; live value 170,000)
1. Main session transcripts in this container: 442 calls, first call 99,025 tokens, call-weighted growth 1,589/call.
   Sub-agents: 24 calls, median first call 17,446, growth 5,055/call.
2. Cost per call ~ 1.25*P*g/(C-P) + 0.05*(P+C) (cache write 1.25x, read 0.1x). Optimum C* = P + 5*sqrt(P*g) = ~162k.
   170k costs +0.3% vs optimum; 400k costs +58% and never fires (auto-compact at ~183k comes first).
3. Decision: keep HANDOFF_TOKENS=170000, global via scripts/global_layer (every project). Re-derive when P moves by >10k.
4. Limitation: one main session was measured here. All sessions run in Anthropic cloud containers (Windows desktop app front end), so there is no local history; the workspace-wide re-measure uses the cloud session history (claude-code-remote list_sessions + list_events kind "result", usage.iterations per call).

## Cloud-history sample 2026-12-09 (7 sessions, .tmp/context_measure_2026-12-09/)
P 95,522 (n=1 true start), g median 997 (p25 909, p75 1,248) -> C* ~144k. Cost vs C*: 170k +3.1%, 200k +10.3%,
250k +25%, 400k +74%. Decision: keep 170k (within 3.1% of optimum; moving to 145k saves ~3% per call but doubles
handoffs). 2/7 sessions ran past 170k with no drop on 6-7 Dec (max 259,784): check that the cap fires in new sessions.
Caveat: per-call sizes are interpolated (iterations holds the last call per turn); sample is small.
