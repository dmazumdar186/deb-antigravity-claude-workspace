---
id: 2026-12-29-release-read-live-own-rows-20
triggers: release, uptime, monitor, live checks, fake origin, false alarm
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
After every release, read the live monitor's own new rows for 20 minutes before calling it good; in tests, make the fake origin behave like the real front door, not always 200.

Why: Release 3 (29 Dec 2026) made the uptime check report both home pages down every 10 minutes for 4.5 hours; the unit test's fake origin always answered 200.
