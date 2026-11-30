---
id: 2026-11-30-running-system-keeps-2-backups-2
triggers: plan, backup, fallback, workaround, outage, stop working, expire, ci, deploy, production, monitor, continuity
scope: all
strength: 2
status: active
created: 2026-11-30
confirmed: 2026-11-30
source: .claude/rules/continuity.md
supersedes:
---
Every running system keeps 2 backups, 2 workarounds and 2 fallbacks on separate failure domains, drilled within 90 days, in docs/continuity/<id>.json; continuity_gate.py must pass; build missing layers before new features

Why: Operator non-negotiable rule 30 Nov 2026 after GitHub Actions billing and an expiring Cloudflare token threatened GreenJobs
