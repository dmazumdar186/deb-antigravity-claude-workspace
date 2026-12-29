---
id: 2026-12-29-dispatching-staging-run-release-branch-run
triggers: staging run, dispatch staging, release branch, trusted-ci, journeys, pre-flight, greenjobs release
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before dispatching a staging run of a release branch, run main's journey tests and tenant isolation tests on that exact release commit (journeys_on_release.py); green CI on the branch does not cover them

Why: GreenJobs release 3 staging run 52459121029, 2026-12-29: the pipeline overlays main's journeys, which posted the sign-up form faster than the new bot check allows; CI, two audits and the pre-flight had all passed
