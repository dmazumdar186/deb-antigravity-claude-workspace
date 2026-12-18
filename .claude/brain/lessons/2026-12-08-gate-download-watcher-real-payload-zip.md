---
id: 2026-12-08-gate-download-watcher-real-payload-zip
triggers: watcher download quota drive range zip
scope: all
strength: 2
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
Gate a download watcher on the real payload (zip magic bytes or full Content-Length) not on 'not HTML'; never probe a quota-blocked link with Range requests

Why: 8 Dec 2026: UK watcher fired on a non-HTML content_type, the import got a non-zip and exited 2; a later Range probe was denied as quota circumvention
