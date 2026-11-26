---
name: grill-me
description: 'Operator-run discovery interview: one question at a time, every answer checkpointed to a capture file so nothing is lost. For long client discovery or stress-testing a plan. /grill-me <topic>.'
disable-model-invocation: true
user_invocable: true
---

# Grill Me

Adapted from AIS-OS by Nate Herk (MIT, see `LICENSE`). Installed 2026-11-26. Differs from
`reverse-prompt` (5 questions, no file): this one runs as long as needed and the **capture file, not
the context, is the source of truth**.

## Before Q1

1. Read the project's directive (`directives/README.md` routes it) and prior captures for the topic.
   Answer from files what files can answer; ask only about gaps, changes, decisions and tradeoffs.
2. Create the capture at `.claude/notes/brainstorms/{YYYY-MM-DD}-{topic-slug}.md` (`date +%F`).
   Never overwrite: same date and topic gets a `-2` suffix. Resume an old capture only when the
   operator names it; read it and continue its numbering. No topic → `untitled-discovery`.
3. Header: title, date, goal, `Status: in progress`, empty `## Open flags`. Say the path in one line,
   then ask Q1.

## Checkpoint rule (non-negotiable)

After EVERY answer, before the next question:
- Append one `### Qn` entry: asked, captured (operator's words where wording matters), tentative /
  suggested (labelled), flags (`item -> owner`). One answer per write, never batched.
- A correcting answer marks the earlier entry `superseded by Qm`; never delete it.
- If the write fails, say so, keep the answer visible in chat, and stop collecting answers.

## Method

- One question at a time. For decisions, offer a suggested answer labelled as a suggestion. For
  business or client facts, ask neutrally; never save an inference as their answer.
- Settle upstream decisions before the ones that depend on them.
- Can't answer → capture as a flag with owner, move on. Explicit stop → stop, no new question.
- Near the end: "anything we haven't touched?"

## Capture structure

```
# {Topic}: Discovery Notes
Date: {date} · Goal: {one line} · Status: in progress | paused | complete
## Summary / key decisions   (running synthesis)
## Q&A log                   (### Q1 - {topic} ...)
## Open flags                (- {item} -> {owner})
```

## At the end or on pause

- Re-read the capture for contradictions; mark them, never resolve a business fact for the operator.
- Move only operator-confirmed facts into the project's directive (e.g. `afv_property.md`) with a
  dated link back to the capture. Suggestions and unknowns stay in the capture.
- Recap: capture path, directive lines updated, open flags, resume point. No new proposals.

## Boundaries

- Local files only: no emails, posts, CRM writes or CLAUDE.md edits.
- No credentials or secrets in a capture. Client personal data (emails, phones, raw client text):
  confirm the repo is private before committing; otherwise commit a redacted copy only.
