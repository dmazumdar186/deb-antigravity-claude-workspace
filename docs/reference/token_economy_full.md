# Token Economy: full reference (slim always-active rule: .claude/rules/token-economy.md)

**Adopted 2026-09-01, rewritten 2026-09-21** after the operator kept hitting the 5-hour cap. Evidence and sources: `docs/reference/token_usage_research_2026-09-21.md` (read it before changing this rule). Two facts drive everything: the Max plan is one rolling 5-hour + weekly pool shared by every model, sub-agent, workflow and teammate; and every auto-loaded byte (CLAUDE.md, unscoped rules, skill descriptions, MCP schemas) is re-sent on **every model call in every context**, including each sub-agent's.

## 1. Fixed context is rent

- CLAUDE.md ≤ 7,000 chars. Unscoped rules ≤ ~12k chars total; anything reference-shaped goes to `directives/` or `docs/reference/`, or gets `paths:` frontmatter so it loads only for matching files.
- Skill `description:` ≤ ~250 chars. Operator-only skills carry `disable-model-invocation: true` so their descriptions leave the prefix entirely.
- Register only MCP servers in active use; prefer `curl`/`gh`. Tool search keeps schemas deferred; `MAX_MCP_OUTPUT_TOKENS` stays default.
- Keep the prefix byte-stable: cache reads are cheap only while nothing before them changes. Batch edits to CLAUDE.md, rules and settings; a model switch, MCP toggle or CLAUDE.md edit misses the cache for every open session.
- Hooks: only SessionStart / UserPromptSubmit stdout enters context. Keep `session-start.sh` small. PostToolUse stdout on exit 0 is discarded (free, but does nothing).

## 2. Model doctrine — Jev-routed tiers, effort low (2026-10-06)

- Three tiers, chosen per prompt by the `/jev on` router (`directives/infrastructure/jev.md`) or a script's `--mode`: `claude-sonnet-5-5` (bulk: search, reformat, lookups, per-row work), `claude-opus-5-5` (standard: routine coding/writing, implementation from a plan), `claude-fable-5-1` (judgement: the session, architecture, debugging, audits). Fable stays the session default and `CLAUDE_CODE_SUBAGENT_MODEL`; `model_registry` tiers are `bulk`/`default`/`premium`. Haiku stays banned; pin full IDs, never aliases. Supersedes "Fable 5.1 only" (2026-09-21).
- One effort everywhere: `low` (`effortLevel` + `modelSettings` in settings.json, `effort: low` on every agent, `llm_client.default_effort()` on API calls for all three families). No medium unless the operator names it for a task.
- Why this is the cheap shape: cheaper tiers take the mechanical volume, one effort level means fewer tool calls and less preamble per turn, and the judgement model's prefix stays cache-warm. Fable cannot disable thinking; thinking bills as output, so never put it in a tight poll loop.

## 3. Work-splitting — small units, fresh contexts

- **Fable never grinds.** Exploration >2-3 files, implementation from an approved plan, bulk per-row work, and every audit lens go to a worker with a complete brief up front. Workers return a ≤300-word conclusion; large output goes to a file the brain reads narrowly.
- Cheapest to most expensive for the orchestrator's context: Dynamic Workflow (`ultracode:`; only the final value returns) < sub-agent (final text only) < Agent Team (every teammate message lands in the lead; ~proportional to team size). `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` stays `0`; enable per session only when teammates must talk to each other.
- Scale effort to the task (Anthropic's multi-agent guidance): one worker with 3-10 calls for a lookup, 2-4 workers for a comparison, a workflow for >5 independent units. Workers own disjoint files; brief them once, fully.
- `omitClaudeMd: true` on agents whose brief is self-contained. Use `isolation: worktree` for parallel implementers.

## 4. In-session hygiene

- **Images never enter the main context.** Screenshots, PDFs-as-images and design mocks are Read by a
  worker that returns PASS or a defect list; the brain reads text only. One PNG costs ~1.5k tokens on
  every later call for the rest of the session (2026-10-05: twelve PNGs ≈ a quarter of a 70k prefix).
- **Token cap (2026-12-07, operator; supersedes the 35% cap of 2026-12-06).** Quality loss and per-call cost scale with
  ABSOLUTE tokens, not with the window (evidence: `docs/reference/context_threshold_2026-12-07.md`). At 170,000 tokens
  (`HANDOFF_TOKENS`) the `context-handoff` hook makes Claude write `.tmp/handoff/<branch>.md` and open a new session;
  `CLAUDE_CODE_AUTO_COMPACT_WINDOW=200000` is the backstop. The fixed prefix alone is ~95k (measured 7 Dec), so the
  cheapest lever is shrinking it: `directives/infrastructure/context_handoff.md`.
- **Compact at every deploy, clear at every task switch.** `/compact <what to keep>` right after a push
  or deploy; `/clear` before an unrelated task (a skill build after a site build is unrelated).
- **One worker per build, briefed once.** No sleep-and-check calls while it runs (every check re-sends
  the prefix); background workers notify on completion. `omitClaudeMd: true` when the brief is complete.

- `/clear` between unrelated tasks (free); `/compact <focus>` at milestones; `/rewind` beats compact; `/btw` for side questions. Don't resume a large session after >1h idle without compacting first (full-prefix cache miss).
- Read narrowly (`offset`/`limit`, `head_limit`); never cat a large file; never re-read what is in context; `bashOutputMaxChars` caps tool output.
- **Weekly pool pacing (2026-12-07, operator).** Daily burn ≤ (weekly % left) / (days to reset Sun 07:00). Before spawning a worker, widening a running worker's scope or starting a lens round, ask the operator for the `/usage` weekly % if not given this session; over pace → P0-with-deadline work only, the rest to backlog.
- Batch independent tool calls (`always-parallelize.md`); long jobs `run_in_background: true`, never sleep-poll.
- `/usage` shows the session, cache line and per-skill/sub-agent attribution; check it when the cap pinches. `/insights` itself bills tokens.

## 5. Not levers (don't chase)

Account sharing or reselling is prohibited; multiple accounts are an AUP risk, not a strategy; proxies that strip `cache_control` cost more; nothing makes cached or sub-agent tokens free. The official overflow path is `/usage-credits`.

## 6. Measure

Weekly or when limits pinch: `python3 execution/infrastructure/token_usage_report.py` (`directives/infrastructure/token_usage_report.md`) plus `/usage`. Red flags: main session dominating volume (delegation failing), zero sub-agent spawns on multi-file work, cache-miss share ≥10%, skills unused for a month (archive to `docs/reference/skills-archive/`). Quarterly: re-measure `wc -c CLAUDE.md .claude/rules/*` and the skill-description total.

## Docs + developer-post sweep 2026-12-09
Adopted: CLAUDE.md mid-session edits keep the cache (prompt-caching page), /rewind over /compact for dead ends,
/usage "Prompt cache (main)" line in the weekly measure. Already true: CLI 2.1.340 >= 2.1.316 (background sub-agent
status ~99% cheaper, @ClaudeDevs 2026-11-05, secondhand); idle compaction floor 200k sits above our 170k handoff.
Rejected for now (no stated saving, or cost risk): 1h cache TTL for main/sub-agents (write 2x vs 1.25x; wins only
when a context idles > 5 min), BASH_MAX_OUTPUT_LENGTH cut, spawn depth 1 (would break workflows that nest),
CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS (we rely on git flow). No verifiable Cherny/Karpathy posts Jun-Dec 2026
(X blocks automated reads; one secondhand Cherny quote: "I use Fable for everything").

## Cache fix 2026-12-09 ("fix tha cache issue then")
1. Measured (local transcripts, main session, 503 calls): every main cache write is already `ephemeral_1h`, so a
   TTL setting cannot help. 8 cold rewrites, all after gaps of 3,641-5,537 s (61-92 min), totalled 917,756 written
   tokens = 38.1% of main writes. Wakers: 6 queued remote notifications (self-scheduled check-ins), 1 background
   task end, 1 operator prompt. Sub-agents: 0 expiry rewrites (their 21.7% write share is fresh-prefix cost).
2. Cost per cold wake at ~140k prefix: write 2x = ~280k token-eq vs warm read 0.1x + turn = ~25k. A 55-min re-arm
   chain is cheaper up to ~11 hops (~9 h); past that, /compact and accept one cold start.
3. Fix: `.claude/hooks/cache_warm_wake.py` (PreToolUse on send_later / ScheduleWakeup, global via the dispatcher)
   refuses 56 min-9 h delays unless the message says `cold-ok`. Watchers (`run_in_background` loops) are sliced at
   <= 55 min by rule. Canary: a live 90-min send_later was refused with the hook's message.
4. Rejected: `CLAUDE_CODE_PROMPT_CACHE_TTL=1h` (already 1h); sub-agent 1h TTL (0 sub-agent expiries, +60% write cost).
