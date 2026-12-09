---
id: 2026-12-09-schedule-self-wakes-background-watchers-land-within
triggers: send_later, watcher, check-in, schedulewakeup, wait, background, cache
scope: all
strength: 2
status: active
created: 2026-12-09
confirmed: 2026-12-09
source:
supersedes:
---
Schedule self-wakes and background watchers to land within 55 minutes and re-arm; the main cache TTL is 1 h and a later wake rewrites the whole prefix at 2x

Why: 2026-12-09: 8 cold wakes after 61-92 min gaps cost 917,756 written tokens, 38.1% of main cache writes
