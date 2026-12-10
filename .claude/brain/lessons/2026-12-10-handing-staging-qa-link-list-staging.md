---
id: 2026-12-10-handing-staging-qa-link-list-staging
triggers: staging qa link manual test site parity production mail dry run
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
Before handing over a staging QA link, list every staging vs production difference (mail, sign-in, data) and what cannot be tested there; operator rule: staging matches production with zero delta, each difference is a defect

Why: 10 Dec 2026 GreenJobs: operator's manual QA failed at step 1 because staging sends no mail and staff sign-in is elsewhere; operator: staging has to reflect exactly as production, no exception
