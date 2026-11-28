---
id: 2026-11-28-calling-account-credential-service-blocked-missing
triggers: blocked, missing, gap, not set up, dead, expired, token, account, resend, cloudflare, readiness
scope: all
strength: 2
status: active
created: 2026-11-28
confirmed: 2026-11-28
source:
supersedes:
---
Before calling any account, credential or service blocked, missing or broken, check it live that turn (env names, saved secrets, one read-only API call); a checklist or note saying blocked is a lead, not a fact

Why: GreenJobs 28 Nov: reported Resend as blocked and the staging token as dead from stale checklist/notes; Resend was live with both domains verified-ready, the 401 came from a stale container copy. Operator: unacceptable
