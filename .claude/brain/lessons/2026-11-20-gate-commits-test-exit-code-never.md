---
id: 2026-11-20-gate-commits-test-exit-code-never
triggers: commit, tests, test suite, run_tests.sh, pytest, exit code, pipefail, tail -1, all green, tests pass, red suite, failing tests
scope: all
strength: 2
status: active
created: 2026-11-20
confirmed: 2026-11-20
source: d0b9a4a1
supersedes:
---
Gate commits on the test runner's exit code, never on piped output (tail hides failure); commit only when the suite exits 0.

Why: GreenJobs 2026-11-20: run_tests.sh | tail -1 && git commit committed a RED suite.
