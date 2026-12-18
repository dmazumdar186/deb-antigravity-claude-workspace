---
id: 2026-12-07-session-start-verify-workspace-hooks-live
triggers: session start, handoff, context, token cap, global, workspace level, hooks
scope: all
strength: 5
status: active
created: 2026-12-07
confirmed: 2026-12-07
source: 9323854 operator
supersedes:
---
At session start, verify the workspace hooks are live (brain lessons injected, HANDOFF_TOKENS set); if not, say so and fix before any task. Never trust a cap or gate you have not seen fire.

Why: 7 Dec: cloud session started outside the repo; no hooks ran, ran to 330k tokens with no cap and no lessons; operator found it
