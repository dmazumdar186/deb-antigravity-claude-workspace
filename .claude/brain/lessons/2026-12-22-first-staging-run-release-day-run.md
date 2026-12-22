---
id: 2026-12-22-first-staging-run-release-day-run
triggers: staging run release harness rate limit retrospective stuck
scope: all
strength: 2
status: active
created: 2026-12-22
confirmed: 2026-12-22
source:
supersedes:
---
Before the first staging run of a release day, run the test harness timing against every limit it consumes; a release must not burn a day on harness-vs-limit failures already seen in a past release

Why: 22 Dec 2026: 3 staging runs failed on harness limits (link cap, apply rate limit) after the 21 Dec retrospective; operator: back to where we were on Sunday, asked not to complicate it
