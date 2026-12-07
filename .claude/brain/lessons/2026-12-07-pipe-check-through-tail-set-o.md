---
id: 2026-12-07-pipe-check-through-tail-set-o
triggers: smoke, background, exit code, tail, pass
scope: all
strength: 2
status: active
created: 2026-12-07
confirmed: 2026-12-07
source:
supersedes:
---
Pipe a check through tail with set -o pipefail and read the result line; never treat a background exit 0 as a pass

Why: 7 Dec 2026: smoke.py path was wrong, | tail masked the error, exit 0 looked like a pass
