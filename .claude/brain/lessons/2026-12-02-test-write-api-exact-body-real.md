---
id: 2026-12-02-test-write-api-exact-body-real
triggers: employer posting, console, cross-post, both sites, ui body, unit tests green, twin
scope: all
strength: 2
status: active
created: 2026-12-02
confirmed: 2026-12-02
source: 70cc4bf (lesson-add commit)
supersedes:
---
Test every write API with the exact body the real page script sends (and every twin path: both sites, both rows, both hosts), never only hand-made test bodies

Why: GreenJobs 2 Dec 2026: employer posting 400s from the UI and cross-posted jobs edit/close only one site; unit suites green because tests posted hand-made bodies; found the night before the switch
