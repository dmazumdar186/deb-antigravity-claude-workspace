# Token Economy (Always Active)

Slim rule (2026-12-09, operator: "trim the fixed context"). Full text, rationale and history:
`docs/reference/token_economy_full.md`; evidence: `docs/reference/token_usage_research_2026-09-21.md`.
One Max pool (5-hour + weekly) is shared by every model, sub-agent and workflow, and every auto-loaded byte is
re-sent on every call in every context.

## 1. Fixed context is rent
- CLAUDE.md <= 7,000 chars; unscoped rules <= ~12k chars total; reference text goes to `directives/` or
  `docs/reference/`, or gets `paths:` frontmatter. Skill `description:` <= ~250 chars; operator-only skills carry
  `disable-model-invocation: true`. Register only MCP servers in use; prefer `curl`/`gh`.
- Keep the prefix byte-stable. A mid-session CLAUDE.md edit keeps the cache and loads only at the next /clear,
  /compact or restart (code.claude.com/docs/en/prompt-caching); batch edits so the rebuild happens once.
- Only SessionStart / UserPromptSubmit hook stdout enters context; keep it small.

## 2. Models and effort
Tiers per prompt via `/jev on` or a script's `--mode`: `claude-sonnet-5-5` bulk, `claude-opus-5-5` standard,
`claude-fable-5-1` judgement (session + sub-agent default). Haiku banned; full IDs only. Effort `low` everywhere
unless the operator names another for a task. Never put a thinking model in a tight poll loop.

## 3. Work-splitting
The judgement model never grinds: exploration > 2-3 files, implementation from a plan, per-row work and audit
lenses go to a fully briefed worker returning <= 300 words; large output goes to a file. Cheapest first:
workflow < sub-agent < Agent Team (teams stay off). Workers own disjoint files; `omitClaudeMd: true` when the
brief is complete; worktrees for parallel implementers.

## 4. In-session hygiene
- Images never enter the main context: a worker reads them and returns PASS or defects.
- Token cap: `HANDOFF_TOKENS` = 170,000 absolute tokens (never a %); auto-compact window 200,000
  (`directives/infrastructure/context_handoff.md`). Optimum = P + 5*sqrt(P*g) for fixed prefix P and growth g
  per call (9 Dec: P 99k, g 1.6k -> ~162k); re-derive when P changes.
- `/rewind` (warm cache) over `/compact` to drop a dead end; compact before idling, never on a cold cache;
  `/compact <focus>` after a push or deploy; `/clear` at a task switch; read narrowly; never re-read what is in
  context; background long jobs, never sleep-poll; batch independent calls.
- Main cache TTL is already 1 h; a wake after > 60 min rewrites the prefix at 2x. Self-scheduled wakes and
  watchers land <= 55 min out and re-arm (hook `cache_warm_wake.py`; `cold-ok` for waits > 9 h, after /compact).
- Weekly pacing: daily burn <= (weekly % left) / (days to reset, Sun 07:00). Before spawning a worker or a lens
  round, get the `/usage` weekly % if not given this session; over pace -> P0-with-deadline work only.

## 5. Measure
Weekly or when limits pinch: `python3 execution/infrastructure/token_usage_report.py` plus `/usage` (its
"Prompt cache (main)" line gives hit share and the last miss cause; it also attributes spend per skill/agent/MCP). Red flags:
main session dominating volume, no sub-agents on multi-file work, cache-miss share >= 10%, skills unused a month.
