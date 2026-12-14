# Stop-hook exception for two protected observation files (temporary)

Status: a temporary workaround that applies only to one checkout. It is not a fix to the hook.
- Authorised by the operator on 14 Dec 2026.
- Operator's words: "a temporary, checkout-specific workaround ... Preserve the exact two-file scope. Do not expand or automatically apply this mechanism elsewhere."

## Scope (exactly two paths, nothing else)
1. `.claude/brain/eval/observations/2026-12-11-7e36568f.jsonl`
   - This file is tracked by git, so it gets `git update-index --skip-worktree`.
2. `.claude/brain/eval/observations/2026-12-14-7e36568f.jsonl`
   - This file is untracked, so it gets an anchored line in `.git/info/exclude`.

Applied once, by hand, in the cloud clone used by session 7e36568f:
`bash scripts/stop_hook_protected_paths.sh apply`
- It is not run by any hook, setup script or workflow.
- Never add it to any of them.

## Limitations
1. **Local to the clone.**
   - `.git/info/exclude` and skip-worktree bits are never committed.
   - A fresh clone, worktree or session has no exception. The hook will block there again.
2. **It hides the files from `git status` and `git diff`.**
   - Status therefore no longer shows whether these files have changed.
   - Check them independently before every commit or release (see "Independent check").
3. **The 14 Dec file keeps growing on purpose.**
   - The brain hook appends one row per turn of session 7e36568f.
   - Its sha256 therefore changes, and that is expected.
   - The real protection is that the file never enters the index or any commit.
4. **Skip-worktree has known git behaviours:**
   - `git checkout`, `git merge` or `git rebase` that touches the 11 Dec file can stop with "would be overwritten".
   - `git stash` does not save the file.
   - Undo the bit before any operation that must rewrite the file. Never rewrite it.
5. **Other dirty files are still blocked.**
   - The Stop hook still blocks every other dirty path in full.

## Independent check (before any relevant commit or release)
```bash
git ls-files -v -- .claude/brain/eval/observations/2026-12-11-7e36568f.jsonl     # "S" = skip-worktree on
git diff --cached --name-only | grep -c 'eval/observations/2026-12-1[14]-7e36568f' # must print 0
git log --oneline --all -- .claude/brain/eval/observations/2026-12-14-7e36568f.jsonl # must print nothing
sha256sum .claude/brain/eval/observations/2026-12-11-7e36568f.jsonl              # compare with the recorded baseline
```

## Reversal
- Run `bash scripts/stop_hook_protected_paths.sh undo`.
  - It clears the skip-worktree bit.
  - It removes the exact exclude line.
  - It does not write the files.
- Then run `bash scripts/stop_hook_protected_paths.sh status` to confirm both are off.
- Reverse the exception when either of these happens:
  - session 7e36568f ends;
  - the platform hook gains its own exception mechanism.
