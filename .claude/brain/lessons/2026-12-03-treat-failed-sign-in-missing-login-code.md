---
id: 2026-12-03-treat-failed-sign-in-missing-login-code
triggers: sign-in, login, verification code, pin, access, locked out, smoke
scope: all
strength: 2
status: active
created: 2026-12-03
confirmed: 2026-12-03
source:
supersedes:
---
Treat any failed sign-in or missing login code as P0: stop, tell the operator at once, fix and prove it; every release or config change ends with a real prod sign-in per role (staff, employer, candidate)

Why: 3 Dec 2026: prod Access PIN failure seen ~19:00Z was filed as a mail issue; staff locked out at 20:55; smoke only checked the login page returned 200 (source: deliverables/greenjobs_migration_2026-11-06/HANDOFF_2026-12-03_night.md)
