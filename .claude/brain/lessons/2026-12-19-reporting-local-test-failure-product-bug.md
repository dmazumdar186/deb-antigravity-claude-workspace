---
id: 2026-12-19-reporting-local-test-failure-product-bug
triggers: local test failure bug report build first
scope: all
strength: 2
status: active
created: 2026-12-19
confirmed: 2026-12-19
source:
supersedes:
---
Before reporting a local test failure as a product bug, reproduce it the way CI runs it (build step first, same commit set) and confirm CI also fails it

Why: 19 Dec: reported a GreenJobs logo 404 and footer test failure as bugs; both came from running tests on an unbuilt site and a commit missing the test fix
