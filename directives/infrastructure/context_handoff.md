# Context handoff (170,000-token cap)

**Goal:** no session runs past 170,000 tokens of context. Answer quality falls and per-call cost rises with the
ABSOLUTE number of tokens re-sent each call, not with the share of the window (evidence:
`docs/reference/context_threshold_2026-12-07.md`; supersedes the 35% cap of 2026-12-06). At `HANDOFF_TOKENS`
(170,000 = ~95k fixed prefix + ~75k working) the work moves to a fresh session seeded with a handoff; auto-compact at a
200,000 window is the backstop.

**Script:** `execution/infrastructure/context_handoff.py`. **Hook:** `.claude/hooks/context-handoff.sh`
(UserPromptSubmit, registered in `.claude/settings.json`). **Backstop:** `CLAUDE_CODE_AUTO_COMPACT_WINDOW=200000` (same file; minimum allowed 100000).

## Inputs
1. Hook JSON on stdin (`transcript_path`, `session_id`). Context size = the latest main-thread assistant turn's
   `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` (sub-agent turns ignored).
2. `HANDOFF_TOKENS` (default 170000, bounded 100000..900000). Absolute tokens; window size is ignored.

## Enforcement (2026-12-07)
1. Auto-compact backstop: `CLAUDE_CODE_AUTO_COMPACT_WINDOW=200000` (was `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=35`, which on
   a 1M window meant ~343k). Verify in the next session: get_session `autocompact_state.threshold` should read ~183k.
   It compacts in place (summary, same chat); it never opens a new window.
2. The new window is forced by the **Stop hook** (`context-handoff.sh stop`): past `HANDOFF_TOKENS` (170,000, env
   bounded 100k-900k) it returns `decision: block`, so Claude cannot end the turn until it writes the handoff, opens the
   new session and runs `context_handoff.py done` (marker keyed to this session's transcript). It blocks at most once per
   turn (`stop_hook_active` guard), never in a loop; until `done` succeeds it blocks once again on each later turn.
3. The limit is absolute: window size no longer matters (170k on a 1M model fires; test
   `test_limit_is_absolute_whatever_the_window`). `measure()` still reports % of the limit for the re-notify band (5%).
4. Limits: a cloud session opens immediately; the desktop app shows a card the operator clicks; a Windows/macOS
   terminal opens a new window. The full previous context never carries over: the handoff file does.

## Cost ledger (2026-12-07)
1. `scripts/global_layer/cost_ledger.py`: user-level Stop hook (installed by `scripts/global_layer/install.sh`, fires
   with or without the repo). Per Stop event (one per turn; a Stop-hook continuation can add a second row) it reads only the transcript bytes added since its last run, sums every distinct
   main-thread assistant message's usage (input, cache_read, cache_creation, output) and appends one row to
   `~/.claude/global_layer/cost_ledger.jsonl`: session_id, turn, calls, model, context_tokens (last call), token
   totals, turn_cost_usd, cum_cost_usd. List-price ESTIMATE (`PRICES`: input, output, cache read, 5m cache write per model; 1h write = 2x input; Fable cache read $0.25).
   Silent stdout, exit 0 always (fail-open, error on stderr), <100 ms (test), a re-fire with no new usage adds nothing; a per-session file lock serialises concurrent fires; a rewritten
   transcript (inode or first-line hash changes) restarts from byte 0; a malformed token count counts 0.
2. `python3 scripts/global_layer/cost_chart.py [--out .tmp/cost_chart.svg] [--sessions 5]`: cumulative USD vs turn
   (SVG) + per-session exponent k in cum ~ turn^k. Never Read the SVG into the main context.
3. Shape: each call re-sends the whole context, so per-call cost is ~linear in context size; context grows each
   turn, so cumulative session cost grows ~quadratically with turns (k ~ 2), not exponentially. The ledger shows the
   real k. That curve is why the `HANDOFF_TOKENS` cap exists (value: see "Enforcement" above): a fresh session
   resets the per-call base back to the ~95k prefix.

## Flow
1. `check` (hook): at or above the threshold, once per session per 5-point band, it prints an instruction telling
   Claude to finish the atomic step, commit and push, write the handoff, open the new session, tell the operator
   in one line, and stop.
2. Handoff file: `.tmp/handoff/<branch>.md` (`context_handoff.py path`). Goal, done so far with shas, running jobs (output path, never re-run), decisions made (never
   re-opened), and every open item in one bucket: Go-approved (operator's verbatim quote + date, or the standing order),
   Waiting on operator, Ideas (never acted on; unsure = Idea; adopted 2026-12-09 after review of an external guide:
   a resumed context must not turn proposals into orders), files in play; under 12,000 chars. Not `HANDOFF.md` (that is the Accessory Masters
   client handoff). `.tmp/` is uncommitted, so the prompt embeds the text for remote sessions.
3. Open the new context, by surface:
   1. Cloud session: push the branch first, then `mcp__claude-code-remote__create_session(prompt=$(context_handoff.py
      prompt), title=..., source_url="https://github.com/dmazumdar186/deb-antigravity-claude-workspace",
      source_revision=<current branch>)` (`context_handoff.py session-args` prints both). Starts at once in the repo, so
      `.claude/settings.json` hooks load. Root cause 2026-12-07: without `source_url` the session started in
      /home/user with no repo, no hooks, no cap (ran to ~330k). The global layer
      (`directives/infrastructure/global_layer.md`) is the second net when a session starts without the repo anyway.
   2. Claude desktop app (Mac or Windows): `mcp__ccd_session__start_session(title, prompt, initiation="own_initiative")`.
      Shows a card; the operator starts it with one click (the app does not allow silent self-launch).
   3. Terminal CLI on Windows or macOS: `context_handoff.py launch --go` opens Windows Terminal (falls back to a
      cmd window) or Terminal.app running `claude "<read the handoff file, do its next step>"`.

## Outputs
Hook text on stdout; `.tmp/context_handoff/told_<session>.json` markers; `.tmp/context_handoff/launched.json`
ledger (one launch per handoff version; `--force` repeats); a new window or session.

## Edge cases
0. Advisory, not forced: a hook can only instruct. Claude may defer the handoff when background workers
   still report only to this session (they cannot follow it to a new one); it hands off once they return.
   The 1M window is detected from the transcript's `message.model` (`[1m]`); otherwise set `CONTEXT_WINDOW_TOKENS`.
   On Windows the prompt passed through cmd must hold no `% ^ & | < > " !` (the launcher refuses), so it only
   points at the sanitised handoff file; `claude` must be on PATH or launch fails loud before the ledger is written.
1. Hostile or empty stdin, missing transcript, no usage record: silent, exit 0 (helper fails open).
2. Missing or empty handoff file: `prompt`/`launch` exit non-zero naming the file (delivery fails loud).
3. `launch` defaults to a dry run; Linux/cloud has no local terminal and returns 2 with the create_session route
   (including the `session-args` repo arguments).
4. Re-runs: the band marker and launch ledger make repeats no-ops.

Tests: `python3 -m pytest tests/test_context_handoff.py`.

## Compaction uses the same buckets (2026-12-09)
`.claude/hooks/pre-compact.sh` (PreCompact, manual + auto) prints the bucket rules; Claude Code uses that stdout as the
compaction summary's instructions (canary-proven). Keep its text in step with `context_handoff.py instructions()`.
