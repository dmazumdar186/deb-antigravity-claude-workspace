# External context-management guide: reviewed against measured data (2026-12-09)

Data: this container's transcripts (main session 442 calls, prefix P 99,025, growth g 1,589/call). Cost per call
~ 1.25*P*g/(C-P) + 0.05*(P+C) in input-token equivalents (cache write 1.25x, read 0.1x).

| Guide item | Ours | Number | Verdict |
|---|---|---|---|
| Auto-compact at ~370k on 1M models | hand off 170k, compact window 200k | 370k: 24.2k/call vs 16.2k at 170k = +49%; quality falls with absolute length (context_threshold_2026-12-07.md) | Reject |
| MEMORY.md index loaded every chat | brain: 9 core lessons + matching ones per prompt | 129-line index ~3.2k tokens = +3.3% on every call | Reject |
| Handoff buckets: Go-approved (quoted) / Waiting / Ideas | had "exact next step" | this session's own compaction summary ended in an "Optional Next Step": the failure the guide names | **Adopt** (context_handoff.py + directive) |
| /save, auto-save after 20 min idle | brain capture + note-taker on every correction | duplicate writer; risk of saving mid-job | Reject |
| Last-5-sessions digest at start | git status, last commit, P0/P1 tickets | ~200 tokens/call, duplicated by the handoff file | Reject |
| Transcripts to markdown + /recall | raw JSONL in ~/.claude/projects (17 here), grep-able | 0 recall misses recorded | Reject |
| New topic = new chat, task cards | /clear at task switch, spawn_task | same | Already have |
| Status band with context use | context-meter mod | same | Already have |
| Handoff trigger below auto-compact | 170k < ~183k | same | Already have |

Adopted 2026-12-09 (was open idea): auto/manual compaction gets the same buckets via `.claude/hooks/pre-compact.sh`
(PreCompact). Evidence: docs (code.claude.com/docs/en/hooks: "Claude Code uses its stdout as instructions for the
compaction summary", cap 10,000 chars) plus a live canary: a throwaway session compacted with a hook printing
ZEBRA-CANARY-7731; the compact summary began with that token (1/1). Registered via .claude/settings.json, the global
layer (settings.user.json) and cloud_setup.sh, so it runs in every session.
