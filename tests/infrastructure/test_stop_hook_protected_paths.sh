#!/bin/bash
# Acceptance test for scripts/stop_hook_protected_paths.sh against the REAL, unmodified platform Stop hook.
# Runs in a throwaway repo under $TMPDIR; never touches the workspace's protected files or the hook.
# Scenarios: control (no exception: protected-only blocks), S1 protected-only passes, S2 ordinary-only
# blocks, S3 protected+ordinary blocks, S4 an untracked ordinary file next to the protected one blocks,
# S5 a staged protected change is not hidden by the exception (blocks).
set -u
HOOK="${STOP_HOOK:-$HOME/.claude/stop-hook-git-check.sh}"
WS="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPT="$WS/scripts/stop_hook_protected_paths.sh"
[ -f "$HOOK" ] || { echo "SKIP: no platform Stop hook at $HOOK"; exit 0; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
O=".claude/brain/eval/observations"; P1="$O/2026-12-11-7e36568f.jsonl"; P2="$O/2026-12-14-7e36568f.jsonl"
git init -q --bare "$T/remote.git"; git init -q -b t "$T/repo"; cd "$T/repo"
git config user.email t@example.invalid; git config user.name t; git config commit.gpgsign false
git remote add origin "$T/remote.git"
mkdir -p "$O" scripts; cp "$SCRIPT" scripts/
printf 'a\n' > "$P1"; printf 'v1\n' > ordinary.txt; printf '/scripts/\n' > .gitignore
git add "$P1" ordinary.txt .gitignore; git commit -q -m base; git push -q -u origin t 2>/dev/null
fail=0
hook() { echo '{"stop_hook_active": false}' | bash "$HOOK" >/dev/null 2>&1; echo $?; }
check() { if [ "$2" = "$3" ]; then echo "PASS $1 (rc=$3)"; else echo "FAIL $1 want rc=$2 got rc=$3"; fail=1; fi; }

printf 'b\n' >> "$P1"; printf 'x\n' > "$P2"
check "control: no exception, protected-only blocks" 2 "$(hook)"
bash scripts/stop_hook_protected_paths.sh apply >/dev/null
check "S1 protected-only passes" 0 "$(hook)"
printf 'v2\n' >> ordinary.txt
check "S3 protected + ordinary tracked change blocks" 2 "$(hook)"
git checkout -q -- ordinary.txt; check "S1b back to protected-only passes" 0 "$(hook)"
printf 'n\n' > "$O/other.jsonl"
check "S4 untracked sibling in same dir blocks (no wildcard)" 2 "$(hook)"
rm "$O/other.jsonl"
git update-index --no-skip-worktree -- "$P1"; git add -- "$P1"; git update-index --skip-worktree -- "$P1"
check "S5 staged protected change still blocks" 2 "$(hook)"
git reset -q -- "$P1"; git update-index --skip-worktree -- "$P1"
git update-index --no-skip-worktree -- "$P1"; git checkout -q -- "$P1"; rm "$P2"; git update-index --skip-worktree -- "$P1"
printf 'v3\n' >> ordinary.txt
check "S2 ordinary-only blocks" 2 "$(hook)"
git checkout -q -- ordinary.txt; printf 'b\n' >> "$P1"; printf 'x\n' > "$P2"
bash scripts/stop_hook_protected_paths.sh undo >/dev/null
check "S6 after undo, protected-only blocks again" 2 "$(hook)"
echo "OVERALL: $([ $fail = 0 ] && echo PASS || echo FAIL)"; exit $fail
