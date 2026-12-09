#!/usr/bin/env bash
# pre-compact.sh: PreCompact hook (manual + auto). Claude Code uses this stdout as instructions for the
# compaction summary (code.claude.com/docs/en/hooks, PreCompact: "uses its stdout as instructions for the
# compaction summary"; cap 10,000 chars). Same buckets as the context handoff
# (directives/infrastructure/context_handoff.md), so a compacted context never turns Claude's proposals into orders.
# Never blocks: always exit 0.
cat <<'TXT'
Summary rules (workspace, 2026-12-09): keep goal, commits (sha), running background jobs (id + output path; do not re-run), decisions made (do not re-open). Put every open item in exactly one bucket:
1. Go-approved: only with the operator's verbatim quote and date, or the standing order it falls under.
2. Waiting on operator.
3. Ideas (proposed by Claude, not approved): never act on them. When unsure, it is an Idea.
Do not end the summary with a "next step" that is not Go-approved.
TXT
exit 0
