---
id: 2026-12-11-test-case-needs-sign-in-inbox-writes
triggers: 97 journeys matrix skipped not automated waiver release gate coverage
scope: all
strength: 2
status: active
created: 2026-12-11
confirmed: 2026-12-11
source:
supersedes:
---
A test case that needs sign-in, an inbox or writes and has no runner is NOT coverage: report executed vs not-automated counts in every release note, and build the runner before the next release instead of asking for a waiver.

Why: 11 Dec 2026 GreenJobs: 160 of 186 matrix rows NOT_AUTOMATED, 71 of 97 journeys never run; operator: why is it skipped every time
