---
id: 2026-12-09-editing-shared-source-file-run-whole
triggers: commit, test suite, shared file, regression, run_tests, node --test
scope: all
strength: 2
status: active
created: 2026-12-09
confirmed: 2026-12-09
source:
supersedes:
---
After editing a shared source file, run the whole suite that imports it before committing, not only the new test files

Why: 9 Dec GreenJobs F31: added scrollIntoView to console.js, ran 2 test files 14/14, committed; 5 other platform tests failed on main (DOM shims lacked the method); caught by a sibling worker
