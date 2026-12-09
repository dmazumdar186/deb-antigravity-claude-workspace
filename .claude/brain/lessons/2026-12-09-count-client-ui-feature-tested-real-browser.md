---
id: 2026-12-09-count-client-ui-feature-tested-real-browser
triggers: editor, ux, usability, ui test, textarea, client posting, formatting
scope: all
strength: 2
status: active
created: 2026-12-09
confirmed: 2026-12-09
source:
supersedes:
---
Count a client UI feature as tested only when a real-browser test acts as a person (click mid-text, format, undo, save, view published page); string unit tests and unrun matrix cases do not count

Why: 9 Dec GreenJobs: editor shipped as raw-HTML textarea; 7 Dec unit tests checked tags and passed; P0 usability case J1-POST-001 written but never run; client saw codes, caret jumps, no undo, lost spacing
