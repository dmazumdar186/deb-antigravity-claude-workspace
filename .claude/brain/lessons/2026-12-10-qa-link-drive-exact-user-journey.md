---
id: 2026-12-10-qa-link-drive-exact-user-journey
triggers: qa link, staging link, manual qa, browser test, stub, encodeuricomponent, route regex, acceptance
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
Before a QA link, drive the exact user journey in a real browser against the real server code (no stubbed API), see it fail on the broken build first, and keep it in the suite

Why: GreenJobs 10-11 Dec 2026: companies page sent the id percent-encoded, router matched literal colons only; Edit/Disable/Enable 404 on staging; operator found it in manual QA twice
