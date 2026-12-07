# Prefix budget (hard gate on the fixed context prefix)

## Goal
Every Claude Code call re-sends a fixed prefix (95,073 tokens measured for a fresh session on 2026-12-07). Measure
the part this repo controls, rank it, and block any commit that pushes it past the budgets. Context:
`docs/reference/context_threshold_2026-12-07.md`, `.claude/rules/token-economy.md`.

## Inputs
1. Repo files: `CLAUDE.md` (+ `AGENTS.md`, `GEMINI.md` mirrors), `.claude/rules/*.md` (only those without `paths:`
   frontmatter load every call), `.claude/skills/*/SKILL.md`, `.claude/commands/*.md`, `.claude/agents/*.md`
   (`description` + `when_to_use`; entries with `disable-model-invocation: true` are skipped), `.mcp.json` minus
   `disabledMcpjsonServers`, `.claude/settings.json` `enabledPlugins`.
2. Budgets: `execution/infrastructure/prefix_budget.json` (CLAUDE.md ≤ 7,000 chars; unscoped rules ≤ 12,000 chars;
   each loaded description ≤ 250 chars; enabled `.mcp.json` servers ≤ 0; enabled plugins ≤ 13; repo total ≤ 6,700
   estimated tokens).

## Tools / Scripts
1. `python3 execution/infrastructure/prefix_budget.py report [--json] [--top N] [--hooks]`: ranked table per part and
   per item, the not-loaded items, and the non-repo remainder.
2. `python3 execution/infrastructure/prefix_budget.py check`: exit 1 listing every breach; exit 0 inside budget.
3. Wired into `.githooks/pre-commit` (hard block, no ack variable). No workspace-wide CI workflow exists
   (`.github/workflows/` holds per-project pipelines only), so pre-commit is the gate.

## Outputs
Markdown table or JSON on stdout; `check` writes breaches to stderr. Read-only, offline, $0.

## Steps
1. Before editing CLAUDE.md, a rule, a skill/command/agent description, `.mcp.json` or `enabledPlugins`: run `report`.
2. Over a cap: move reference text to `docs/reference/` with a pointer, add `paths:` to a file-specific rule, trim a
   description (keep its trigger words), or set `disable-model-invocation: true` on an operator-only skill.
3. Raising a cap needs the operator's word; record why in the commit message.
4. Lower `repo_total_max_tokens` after each cut so the saving is locked in.

## Edge Cases
1. Tokens are estimates (chars / 4); no offline Claude tokenizer is installed. Use them for ranking and trend.
2. `check` reads the working tree, not the staged index: unstaged edits count too (stricter, never looser).
3. Missing or unreadable config: `check` fails loud (exit 1). Unparsable frontmatter counts as empty (never raises).
4. `--hooks` runs the SessionStart hooks to size their stdout; that has the same side effects as opening a session
   (weekly token digest stamp), so it is opt-in and not part of `check`. Measured 2026-12-07: brain start ~2.8k chars.
5. Not repo-controlled (reported, not gated): built-in system prompt and tool schemas, claude.ai connectors,
   user/org plugins, and what `enabledPlugins` load. These are most of the 95k; removals are the operator's decision.
6. PyYAML missing: a line-based fallback parser reads single-line `key: value` frontmatter.

Tests: `python3 -m pytest tests/test_prefix_budget.py` (includes a positive test that an over-budget fixture fails).
