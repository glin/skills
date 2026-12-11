---
name: clean-commits
description: Rewrite a branch into a few clean, logical commits before a pull request opens, so a reviewer sees the final change and not the path to it. Use when asked to squash, tidy, reorganize or clean up a branch's commits, or before opening a pull request on a branch that carries work-in-progress, fix-up or reverted commits.
---

# Clean commits

Rewrite the branch so each commit is one logical change that a reviewer can read alone. The final tree must not change.

## Plan the commits

- Record the tip with `OLD=$(git rev-parse HEAD)`. Pick the target: the branch this one merges into. For a stacked branch, that is the topic branch below it.
- Record the base as a fixed SHA with `BASE=$(git merge-base --all "$OLD" <target>)`. If Git fails or prints more than one commit, stop and ask which base to use.
- Read the branch's commit list and its full diff from `$BASE` to `$OLD`.
- Group the final diff by purpose, for example the behavior change, a config change, docs and tests.
- Drop work-in-progress, fix-up and reverted commits. A change that was added and later removed leaves no trace, because history records the result and not the back and forth.
- Write each message for the final change: an imperative subject, and a body only for a reason that the diff cannot show.

## Rebuild

1. Confirm that this session owns the worktree and `git status` is clean. Store the planned number of commits as a whole number in `N`. Copy each file that changes in more than one commit to a temporary folder.
2. Run `test "$(git rev-parse --verify HEAD)" = "$OLD" && git reset --soft "$BASE" && git reset`. The working tree keeps the final state, and nothing is staged. Never reset to a branch name such as `origin/main`. Another session's fetch can move it, and a squash onto a newer base silently reverts everything that landed in between. To move to a newer base, rebase before you start this workflow.
3. For each planned commit, put its files in that commit's state and stage them by path. When one file holds changes for two commits, write the intermediate version first. Build it from the base file plus the first commit's changes. Commit it, then restore the final copy.
4. Run these checks. Stop before you push if any command fails or any result differs.
   - `git rev-parse "HEAD~$N"` equals `$BASE`, so the new commits start at the recorded base.
   - `git rev-list --count --merges "$BASE"..HEAD` is `0`, so the rebuilt history is linear.
   - `git rev-parse "$OLD^{tree}"` equals `git rev-parse "HEAD^{tree}"`, so the rewrite did not change the code.
   - `git status` is clean.

## Push

Force-push with a lease on the old tip. Never use a bare `--force`.

```bash
git push --force-with-lease=refs/heads/<branch>:$OLD <remote> HEAD:refs/heads/<branch>
```

Rewrite only a branch that nobody else builds on. After a pull request is open and reviewed, add new commits instead. A force-push hides what changed since the last review.
