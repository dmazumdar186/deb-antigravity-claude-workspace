---
id: 2026-11-14-site-caches-css-js-images-max-age
triggers: cache, css, deploy, preview, cloudflare pages, _headers, max-age, stale, mobile, jeevana
scope: all
strength: 3
status: active
created: 2026-11-14
confirmed: 2026-11-24
source: c46820893d8a jeevana revamp: content-hash versioned CSS/JS URLs after stale 1h cache
supersedes:
---
When a site caches CSS/JS/images (max-age), version every asset URL with a content hash (?v=sha) on each deploy, and never reuse a file name for changed image content.

Why: Jeevana revamp 2026-11-14: styles.css cached 1h under the same URL; the owner's Android kept stale CSS and saw no Nataraja or papyrus scroll. Repeated 2026-11-24: AFV 2026-11-24: ?v= was the build date, hero.js unversioned, hero images changed in place under 7-day cache across 5 same-day prod deploys; caught by Jeevana-lessons audit
