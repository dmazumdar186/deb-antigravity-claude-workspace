---
id: 2026-11-27-ad-hoc-script-calls-export-bot-internals-set
triggers: staging, reconcile, ctx, scratch script, member data
scope: all
strength: 2
status: active
created: 2026-11-27
confirmed: 2026-11-27
source: execution/gtm_client_workflows/greenjobs_redesign/strategies_export_bot.py (Ctx.staging; distinct_rows downloads into it), commit c0087ca
supersedes:
---
Any ad-hoc script that calls export-bot internals must set staging to the scratchpad, never Path('.'); check git status for member data after it runs

Why: 2026-11-27 R2 reconcile script staged 400 MB of member CSVs into the repo root as ie/ uk/; caught untracked by the stop hook, deleted before commit
