# Workspace brain: lessons from past mistakes, loaded automatically

**Goal.** Never repeat a mistake the operator already had to point out. Every lesson learned in any session (a client reply, a cold-email campaign, a site build) becomes a short rule that later sessions get automatically, at a small and bounded token cost. Nobody invokes it by hand.

## Tools/Scripts

`execution/infrastructure/brain.py` (engine + CLI, incl. `check-draft --draft F [--json] [--offline]`) · `.claude/hooks/brain.sh` (hook wrapper, registered in `.claude/settings.json` for SessionStart / UserPromptSubmit / Stop / PreToolUse Agent / PostToolUse Agent) · `/brain` skill (operator-only) · tests `tests/test_brain.py`.

## Inputs

Hook JSON on stdin (`session_id`, `prompt`, `transcript_path`, `stop_hook_active`); lesson files `.claude/brain/lessons/*.md` (one lesson per file, so parallel branches never conflict); `OPENROUTER_API_KEY` (optional, only `add` and `lint --deep` use it).

## Outputs

Hook `additionalContext` (session start / prompt) or a one-time Stop `block`; lesson files in `lessons/` and `archive/`; `.claude/brain/state.json` (`last_deep`); `.tmp/brain_sessions/` (per-session dedupe, pruned after 14 days); `.tmp/jev_ledger.jsonl` rows (`caller=brain`).

## Steps (automatic, no operator action)

| Moment | Hook | What enters context | Cost bound |
|---|---|---|---|
| Session start | `SessionStart` → `brain.sh start` | the **core**: lessons with strength ≥ 3, plus the capture instruction and a one-line upkeep flag when due | ≤ 12 lessons / 2,200 chars, once per session |
| Every prompt | `UserPromptSubmit` → `brain.sh prompt` | up to 7 lessons (`PROMPT_TOP_K`) from a **hybrid retriever**: keyword triggers (offline, whole words, plurals folded) plus one Jev relevance call over every lesson (`pick_question` wording, p ≥ `JEV_PICK_CUT` 0.62, 3.5 s timeout, daily cap $0.25, skipped under `/jev off`). Agreement ranks first. Each bullet ends with the lesson's short ref (id without its date prefix; `find`/`repeat` accept it). Each lesson appears at most once per session; a capture reminder is added when the prompt reads like a correction | ≤ 2100 chars (`PROMPT_MAX_CHARS`, 7 × the longest bullet), usually 0; about $0.0002 per prompt. Notifications and agent reports are skipped |
| Sub-agent brief | `PreToolUse` (`Agent\|Task`) → `brain.sh agent` | the lessons one Jev pick (same cut, same daily cap) finds for the brief plus the session's latest operator prompt are **appended to the brief** via `updatedInput` (with `permissionDecision: allow`, so auto mode does not deny the rewritten call). A brief that already carries `## Brain lessons for this task` is left as is | ≤ 7 lessons / `PROMPT_MAX_CHARS`; keywords only when Jev did not run |
| Sub-agent report | `PostToolUse` (`Agent\|Task`) → `brain.sh report`; hand-back and task-notification turns via the `prompt` hook | one Jev pick against the **returned report**; hits enter the main session as context, to check the result before acting on it or delivering it | same caps; one Jev call per report |
| Outward draft | `redteam_gate.py ground` / `record` → `brain.py check-draft --json` | Jev-picked lessons printed as must-check items, and every lesson with a draft-level gate (`gate: cmd: ... {draft}`) run on the draft; `record` refuses when one fails | one Jev call per ground/record; gates are local scripts |
| End of turn | `Stop` → `brain.sh stop` | blocks **once** if the assistant admitted a miss ("my mistake", "nice catch", "I overlooked"...) this turn and did not run `add`/`repeat` | ≤ 3 nudges per session |
| End of turn (evidence) | same Stop hook | nothing; it appends one text-free observation row for the weekly eval (`directives/infrastructure/brain_eval.md`) when the turn had an injection, a correction or an admission | one Jev call only on those turns |

Every hook fails open (exit 0, no output). Without Jev the per-prompt path is keyword-only and offline.

**Measured, not assumed:** `brain_eval.py` scores this weekly with an independent judge (Claude Sonnet). Baseline 2026-11-12: hybrid F1 0.52 against keyword-only 0.24 See `directives/infrastructure/brain_eval.md`.

## Learning loop

1. **Capture.** On a real correction or an admitted miss: `brain.py search "<topic>"` first. If a lesson already covered it, the advice failed, so a repeat must come with a check: `repeat <id> --gate <check>` or `repeat <id> --no-gate-reason "<why no check can catch it>"` (exactly one, else exit 2). `<check>` is either `path[::symbol]` (a test, hook, script assert or gate rule in the repo that would have caught the miss; the file must exist and contain the symbol) or `"cmd: python3 <repo script> ... {draft}"` (a draft-level check that `check-draft` and `redteam_gate.py record` run on every outward draft; exit 0 = pass). It is stored as `gate:` in the lesson frontmatter. Build the check first, then repeat. Otherwise `add --rule "<one imperative line ≤240>" --why "<incident, date>" --triggers "<4-8 words a future prompt would contain>" [--scope] [--source <sha|path>]`.
2. **Self-check at write time.** `add` finds the 3 nearest lessons and asks Jev, in one call, whether each is a duplicate, contradicts, refines or is unrelated. A **duplicate** strengthens the existing lesson instead of adding a file. A **contradiction**, or a restatement (refines ≥ 0.8), is **refused** (exit 3) with the old rule shown. Claude then either rephrases, runs `repeat <old>`, or re-runs with `--supersede <old>` when it holds evidence newer than the old lesson's source (`restore <id>` undoes). A new lesson never silently removes a proven one; this was tested 2026-11-12, when a planted bad rule would otherwise have archived a strength-2 operator lesson. Without a Jev key, a lexical overlap ≥ 0.6 counts as a duplicate and the near lessons are printed for Claude to judge.
3. **Reinforcement.** Strength 1–5. New lessons start at 2; each `repeat` or duplicate adds 1; at 3 a lesson joins the core and loads every session.
4. **Forgetting.** `lint --apply` archives lessons with strength 1 that have not been confirmed for 180 days, keeps at most 120 active lessons (weakest and oldest go first), and merges lexical duplicates (the stronger lesson keeps the union of triggers).
5. **Weekly self-review.** When `state.json:last_deep` is ≥ 7 days old (or missing), session start adds an upkeep line. Claude then runs `lint --deep --apply` in a background worker: Jev checks each lesson against its nearest neighbours for duplicates and contradictions, and Claude resolves each contradiction with `supersede <old> <new>`, then commits.

Commit `.claude/brain/` together with the work that taught the lesson.

## What belongs here (and what doesn't)

- **Brain:** behavioural rules that would have prevented a real miss: process, client perception, verification, recurring traps.
- **Not here:** anything CLAUDE.md already says (it loads every call anyway); one-off technical detail (`.claude/notes/`); session recall (claude-mem). Notes stay the raw log, and the brain holds the distilled rules.
- Every lesson cites a real `source` (sha or path) and a dated `Why`. Never invent either.

## Edge cases

- A bad lesson file is reported by `lint` and `status` but never breaks a hook.
- A cloud container has no `.tmp` history, so per-session dedupe starts fresh. That is harmless.
- Sub-agents get no UserPromptSubmit hook. Since 2026-12-06 the `PreToolUse` Agent hook appends the matching lessons to every brief, so the main session no longer has to copy them by hand (copying still does no harm: a lesson already quoted in the brief is not appended twice).
- Why action-time recall (2026-12-06): 99 of 108 lessons had strength ≥ 2. The promised-count lesson was missed because the miss arose in the work, not in the prompt. Replaying `jev_pick` on the operator's prompt gave p 0.39 (< 0.62). The worker's report ("7 companies, not 10") gave p 0.83, and the brief with the operator's prompt was picked as well. The 7-section draft alone scored p 0.30 to 0.57, which is why draft-level `cmd:` gates run on every draft whether Jev picks them or not. Keyword triggers are only the fallback when Jev does not run; the operator rejected patching triggers per miss.
- Report checks give context and never block a worker. Live, Jev also picks 5 to 7 generic lessons for an unrelated report, so blocking every hand-back once would cost a turn per worker for little signal.
- `status` prints **gate debt**: active lessons with strength ≥ 2 and no `gate:`. Pay it down by building a check and recording it with `repeat --gate`, or by stating why no check can catch the miss.
- Draft-level gates must say N/A (exit 0) on drafts they do not govern. For example, `jt_campaign.py count-check --if-batch` passes any draft without `~~~~` separators. A false refusal is cleared by the operator's `redteam waive <sha12> <reason>`.
- Triggers are whole-word matches (`les` does not match `less`), so choose specific words over generic ones.
- A keyword pick needs a multi-word trigger or two distinct trigger hits; one lone single-word trigger never fires, however much the rule's wording overlaps a long prompt (2026-11-17: live keyword picks were 0 of 7 relevant). On a long prompt (> 20 content words, e.g. a paste) two single-word hits are not enough either: it needs a multi-word trigger or three distinct hits (2026-11-19: live keyword precision 1 of 7; both misses were generic word pairs in pastes).
- `/jev off` turns off every Jev call that carries prompt text (per-prompt recall and the live judge); keywords keep working.

## Output contract

Nothing in this system writes to an operator deliverable or channel. Upkeep runs silently in a worker and is reported only if it fails.
