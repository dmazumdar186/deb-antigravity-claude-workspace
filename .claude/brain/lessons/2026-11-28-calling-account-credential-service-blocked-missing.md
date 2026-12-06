---
id: 2026-11-28-calling-account-credential-service-blocked-missing
triggers: blocked, missing, gap, not set up, dead, expired, token, account, resend, cloudflare, readiness, missing key, need api key, verifier, reoon, millionverifier, credential not set
scope: all
strength: 5
status: active
created: 2026-11-28
confirmed: 2026-12-06
source: 6c9cd44 (deliverables/greenjobs_migration_2026-11-06/STATUS_2026-11-28.md rows 5 and 7, the corrections)
supersedes: 2026-11-17-saying-key-tool-missing-search-env
---
Before calling any key, tool, account or service missing, blocked or broken, check it live that turn: env var names, saved secrets, execution/ by function, one read-only call

Why: /notes; Resend was live with both domains verified-ready, the 401 came from a stale container copy. Operator: unacceptable Repeated 2026-11-28: 28 Nov operator order: check environment variables and saved secrets every time before reporting any gap, missing key or blocker (Telegram token, Resend and Cloudflare were all present) Repeated 2026-11-30: 30 Nov: stopped the deploy drill and asked the operator for a token instead of first checking every env var and saved secret live
