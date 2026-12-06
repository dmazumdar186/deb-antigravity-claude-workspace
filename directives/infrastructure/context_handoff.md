# Context handoff (35% context cap)

**Goal:** no context window runs past 35% full. Past that point every call re-sends a large prefix and answer
quality drops, so cost per useful answer climbs steeply (operator rule 2026-12-06). At 30% the work moves to a
fresh context window seeded with a handoff; at 35% auto-compact is the backstop.

**Script:** `execution/infrastructure/context_handoff.py`. **Hook:** `.claude/hooks/context-handoff.sh`
(UserPromptSubmit, registered in `.claude/settings.json`). **Backstop:** `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=35` (same file).

## Inputs
1. Hook JSON on stdin (`transcript_path`, `session_id`). Context size = the latest main-thread assistant turn's
   `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` (sub-agent turns ignored).
2. `HANDOFF_PCT` (default 30, bounded 5..95). `CONTEXT_WINDOW_TOKENS` (default 200000; set 1000000 for a
   1M-context model, otherwise the hook fires early, which errs on the cheap side).

## Enforcement (2026-12-06)
1. Auto-compact at 35% is live: get_session showed `autocompact_state.threshold` 343000 on a 980000 effective window
   (35%). It compacts in place (summary, same chat); it never opens a new window.
2. The new window is forced by the **Stop hook** (`context-handoff.sh stop`): past `HANDOFF_PCT` (30, before the 35%
   compact) it returns `decision: block`, so Claude cannot end the turn until it writes the handoff, opens the new
   session and runs `context_handoff.py done` (marker keyed to this session's transcript). It blocks at most once per turn
   (`stop_hook_active` guard), never in a loop; until `done` succeeds it blocks once again on each later turn.
3. Window size: `CONTEXT_WINDOW_TOKENS` env, else `[1m]` in the model id, a usage above 200k, or `KNOWN_WINDOWS`
   (claude-opus-5-5 = 1,000,000, verified via get_session), else 200,000. The first version assumed 200,000 and
   reported 89% on a session that was at 18%.
4. Limits: a cloud session opens immediately; the desktop app shows a card the operator clicks; a Windows/macOS
   terminal opens a new window. The full previous context never carries over: the handoff file does.

## Flow
1. `check` (hook): at or above the threshold, once per session per 5-point band, it prints an instruction telling
   Claude to finish the atomic step, commit and push, write the handoff, open the new session, tell the operator
   in one line, and stop.
2. Handoff file: `.tmp/handoff/<branch>.md` (`context_handoff.py path`). Goal, done so far with shas, exact next
   step, open questions, files in play; under 12,000 chars. Not `HANDOFF.md` (that is the Accessory Masters
   client handoff). `.tmp/` is uncommitted, so the prompt embeds the text for remote sessions.
3. Open the new context, by surface:
   1. Cloud session: `mcp__claude-code-remote__create_session(prompt=$(context_handoff.py prompt), title=...)`.
      Starts at once; same environment and repository.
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
3. `launch` defaults to a dry run; Linux/cloud has no local terminal and returns 2 with the create_session route.
4. Re-runs: the band marker and launch ledger make repeats no-ops.

Tests: `python3 -m pytest tests/test_context_handoff.py`.
