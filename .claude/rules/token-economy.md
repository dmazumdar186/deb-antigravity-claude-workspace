# Token Economy (Always Active)

Adopted 2026-09-01, rewritten 2026-09-21, trimmed 2026-12-07. Full text, rationale, levers that are not levers and the
measurement routine: `docs/reference/token_economy_full_2026-12-07.md` (evidence: `docs/reference/token_usage_research_2026-09-21.md`).
One rolling 5-hour + weekly pool is shared by every model, sub-agent and workflow; every auto-loaded byte is re-sent on every call in every context.

## 1. Fixed context is rent (hard gate)
- `python3 execution/infrastructure/prefix_budget.py check` (pre-commit) fails over the caps in `prefix_budget.json`:
  CLAUDE.md ≤ 7,000 chars (mirrors identical), unscoped rules ≤ 12k chars, each loaded skill/command/agent
  description ≤ 250 chars, no new MCP server or plugin. `report` ranks the parts. Raising a cap needs the operator's word.
- Reference-shaped text goes to `directives/` or `docs/reference/`, or gets `paths:` frontmatter. Operator-only skills carry
  `disable-model-invocation: true`. Register only MCP servers in active use; prefer `curl`/`gh`.
- Keep the prefix byte-stable: batch edits to CLAUDE.md, rules and settings (each misses the cache for every open session).

## 2. Models
Tiers and effort `low` are in CLAUDE.md (`directives/infrastructure/jev.md`). Fable thinking bills as output: never in a poll loop.

## 3. Work-splitting
- Fable never grinds: exploration >2-3 files, implementation from a plan, per-row work and audit lenses go to a fully
  briefed worker returning ≤ 300 words; large output goes to a file read narrowly.
- Cheapest first: Dynamic Workflow < sub-agent < Agent Team (teams stay off). One worker for a lookup, 2-4 for a
  comparison, a workflow for >5 units. Disjoint files; `isolation: worktree` for parallel writers; `omitClaudeMd: true` when the brief is complete.

## 4. In-session hygiene
- Images never enter the main context: a worker reads them and returns PASS or a defect list.
- Token cap 160,000 (`directives/infrastructure/context_handoff.md`); auto-compact window 200,000.
- `/compact <keep>` after a push or deploy, `/clear` at a task switch. Read narrowly (`offset`/`limit`, `head_limit`); never re-read what is in context.
- Batch independent calls; long jobs `run_in_background: true`; never sleep-poll a worker.
