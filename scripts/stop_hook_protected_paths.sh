#!/bin/bash
# stop_hook_protected_paths.sh: exact-path exception for the cloud Stop hook's dirty-tree check.
#
# Why: the platform Stop hook (~/.claude/stop-hook-git-check.sh, registered in launcher-settings.json and
# edit-denied there) blocks every Stop while `git diff` or `git ls-files --others --exclude-standard` is
# non-empty. Two brain observation files are operator-protected (never stage, commit, modify, delete,
# rename, gitignore), so the hook demanded a commit on every turn (129 times in session 7e36568f).
# Operator authorization 14 Dec 2026: exclude exactly these two paths, nothing else.
#
# How (git-native, local to this clone, nothing committed, the files are never written):
#   tracked file   -> `git update-index --skip-worktree <path>`   (git diff stops reporting it)
#   untracked file -> exact anchored line in .git/info/exclude    (ls-files --others stops listing it)
# Every other path keeps the hook's full enforcement. No wildcards, no directory entries.
#
# Usage: bash scripts/stop_hook_protected_paths.sh [apply|status|undo]   (default apply; idempotent)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
PATHS=(
  ".claude/brain/eval/observations/2026-12-11-7e36568f.jsonl"
  ".claude/brain/eval/observations/2026-12-14-7e36568f.jsonl"
)
EXCL="$(git rev-parse --git-path info/exclude)"
mode="${1:-apply}"
mkdir -p "$(dirname "$EXCL")"; touch "$EXCL"

for p in "${PATHS[@]}"; do
  line="/$p"   # leading slash anchors to the repo root; the names hold no glob characters
  if git ls-files --error-unmatch -- ":(literal)$p" >/dev/null 2>&1; then
    case "$mode" in
      apply)  git update-index --skip-worktree -- "$p" ;;
      undo)   git update-index --no-skip-worktree -- "$p" ;;
    esac
    flag=$(git ls-files -v -- ":(literal)$p" | cut -c1)
    echo "tracked   $p  skip-worktree=$([ "$flag" = S ] && echo on || echo off)"
  else
    case "$mode" in
      apply)  grep -qxF -- "$line" "$EXCL" || printf '%s\n' "$line" >> "$EXCL" ;;
      undo)   grep -vxF -- "$line" "$EXCL" > "$EXCL.tmp" || true; mv "$EXCL.tmp" "$EXCL" ;;
    esac
    echo "untracked $p  local-exclude=$(grep -qxF -- "$line" "$EXCL" && echo on || echo off)"
  fi
done
