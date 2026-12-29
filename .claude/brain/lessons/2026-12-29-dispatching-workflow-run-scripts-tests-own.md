---
id: 2026-12-29-dispatching-workflow-run-scripts-tests-own
triggers: dispatch workflow python version staging run syntax f-string
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before dispatching a workflow, run its scripts and tests on the workflow's own Python version (GreenJobs jobs: 3.11, local: 3.13)

Why: 29 Dec 2026: H5 staging run 52499713131 died on a 3.12+ f-string after passing locally on 3.13; it used up both sign-in sessions
