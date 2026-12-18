# Global hook layer (user-level `~/.claude`)

**Created 2026-12-07 (operator order).**

## Goal
Every workspace hook (brain lessons, 160k context-handoff cap, red-team
outward gate, GreenJobs context, verdict check, ...) runs in EVERY session, however it starts.

## Root cause it fixes
`.claude/settings.json` registers the hooks via `${CLAUDE_PROJECT_DIR}/.claude/hooks/*.sh`, and project settings load
only when the session STARTS in the repo. Cloud sessions opened by the handoff (`create_session` without
`source_url`) started in `/home/user`, attached the repo later and got no hooks: on 7 Dec one ran to ~330k tokens with
no cap and no lessons. Two fixes: the handoff now passes `source_url` + `source_revision`
(`context_handoff.md`), and this layer catches every session that still starts outside the repo.

## Inputs
1. Hook JSON on stdin; event name as `$1`.
2. The workspace's `.claude/settings.json`, read at runtime (hooks per event + matcher, `env`), so the layer never
   drifts from the repo.
3. Env: `GJ_WORKSPACE` (explicit checkout), `GJ_GLOBAL_LAYER_OFF=1` or file `~/.claude/global_layer/OFF` (off
   switches), `GJ_SEARCH_ROOT` (default
   `/home/user`; tests), `GJ_GLOBAL_LAYER_DEBUG=1` (trace to stderr), `CLAUDE_CONFIG_DIR` (default `~/.claude`).

## Scripts (`scripts/global_layer/`)
1. `dispatch.sh <Event>`: user-level dispatcher. Exits 0 at once if `CLAUDE_PROJECT_DIR` (unset: `$PWD`) is a
   checkout or inside one (project hooks already run; no double firing). A checkout = git checkout (`.git`) + marker
   `.claude/hooks/brain.sh` + `directives/infrastructure/brain.md`; never `/`, never under `.claude/worktrees/`.
   Preference: `$GJ_WORKSPACE`; the checkout containing the session cwd (hook JSON `cwd`); the recorded install path;
   `/home/user/deb-antigravity-claude-workspace`; other `/home/user/*/` checkouts (the one on `main` first). Found:
   reinstalls in the background only when that checkout's stamp is NEWER (`version.sh --newer`; never a downgrade, so
   two checkouts cannot ping-pong), then runs `dispatch_run.py`. Not found: see edge case 1.
2. `dispatch_run.py`: runs the repo hooks for the event in parallel with the repo `env` exported,
   `CLAUDE_PROJECT_DIR` = the checkout, cwd = the checkout, each hook's own timeout (default 600 s, Claude Code's)
   capped by the dispatcher's own registered timeout; `async` hooks detached. Merges as Claude Code treats several
   hooks: a lone producer passes through verbatim; exit 2 alone returns its stderr with exit 2, beside other output it
   becomes JSON (PreToolUse deny; UserPromptSubmit/PostToolUse/Stop/SubagentStop `decision: block`; SessionStart
   `systemMessage`) so the other hooks' context survives; `hookSpecificOutput.additionalContext` kept for every event
   (Stop/SubagentStop included); PreToolUse deny > ask > defer > allow, a top-level `decision: block` = deny;
   `continue: false` wins; unknown fields carried over (first wins); anything dropped is named on stderr.
   `--unattached <Event>` builds the no-checkout messages (edge case 1) as JSON.
3. `build_user_settings.py`: generates the user settings (one dispatcher entry per repo event, matcher = union of the
   repo matchers, timeout = slowest hook (untimed = 600 s) + 10 s; env `HANDOFF_TOKENS`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW` from the
   repo). `--merge-into` merges into an existing file; `--check` verifies `settings.user.json` (committed reference).
4. `install.sh` / `install.ps1` (Windows; runs install.sh under Git Bash): copy the dispatcher to
   `~/.claude/global_layer/`, merge settings (other settings and hooks kept, one backup `settings.json.bak`, overwritten,
   only when something changes), record `workspace_path`, write `VERSION` (`version.sh`: `<epoch>.<hash>`, epoch =
   newest commit touching the layer files, hash = layer files + repo settings). Re-runs converge ("unchanged").
5. `cloud_setup.sh`: the cloud environment setup script (<=100 lines, <=200 bytes per line, root, no repo access).
   Writes a bootstrap dispatcher + `boot.py` + settings that work before the repo exists. It tries every candidate git
   checkout: the first with `scripts/global_layer` gets `install.sh` and the full dispatcher; if only older checkouts
   exist, `boot.py` orders an upgrade (running their hooks does not fit the 100-line limit); none: attach orders.
6. Own user-level hooks (registered directly, not via the dispatcher, so they fire with or without the repo and the
   repo never double-registers them): `pushback.sh` (UserPromptSubmit, `pushback_protocol.md`) and `cost_ledger.py`
   (Stop; `context_handoff.md` "Cost ledger"); `cost_chart.py` charts the ledger. Not in the cloud bootstrap.
7. Self-heal: `.claude/hooks/session-start.sh` re-runs `install.sh --quiet` when the stamp is missing or older.

## Outputs
`~/.claude/global_layer/{dispatch.sh,dispatch_run.py,VERSION,workspace_path,state/}`; merged
`~/.claude/settings.json`; hook output on stdout / exit code as one hook would return it.

## Edge cases
1. No checkout anywhere: SessionStart and the first UserPromptSubmit inject "WORKSPACE NOT ATTACHED: add_repo,
   clone to /home/user/deb-antigravity-claude-workspace, register_repo_root, no task until then" (JSON built in
   Python; without python3 a plain-text warning); later prompts are blocked (`decision: block`) unless the PROMPT
   TEXT mentions attach/clone/add_repo (escape hatch, never a deadlock); Stop blocks once per session.
   `GJ_GLOBAL_LAYER_OFF=1` or `touch ~/.claude/global_layer/OFF` switches all of it off.
2. Claude Code snapshots hooks and env at session start: settings written mid-session apply from the next session;
   the cloud bootstrap therefore registers every event up front. If the repo adds a new event or matcher, sessions
   started before the next install miss it once.
3. Session started in a subdirectory of the checkout: treated as inside (no-op; no double firing).
4. Old checkout without `scripts/global_layer/`: the installed `dispatch_run.py` is used; under the bare cloud
   bootstrap, the next candidate is tried and finally an upgrade order is shown (never silent).
5. Invalid `~/.claude/settings.json`: install refuses and leaves it untouched (fails loud).
6. The layer runs the workspace hooks in OTHER projects too (operator order: every session); PostToolUse hooks
   (format, tests) then see that project's files with `CLAUDE_PROJECT_DIR` = the workspace.
7. Performance: <300 ms when nothing to do (inside the repo, no matching hook, no workspace); tests enforce it.

## Steps
1. Linux/macOS: `bash scripts/global_layer/install.sh` (any session in the repo also does it via session-start.sh).
2. Windows: `powershell -ExecutionPolicy Bypass -File scripts\global_layer\install.ps1`.
3. Cloud environment: paste `scripts/global_layer/cloud_setup.sh` as its setup script (operator; Settings).
4. Verify: `GJ_GLOBAL_LAYER_DEBUG=1` in a session outside the repo lists the hooks each event ran.

Tests: `python3 -m pytest tests/infrastructure/test_global_layer.py`. Cloud notes: `claude_code_web.md`.
