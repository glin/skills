# Delivery

Read this when the author names a target to land on or push to. The gate command stays in the Delivery section of `SKILL.md`.

Follow the repository's landing rules. Before landing, run `git rev-parse --git-dir`. If it names a worktree rather than the repository's own `.git`, stop and say so, because a coordinator inside a worktree cannot land. When the work sits on a topic branch in the main checkout, switch that checkout to the target branch first, because the preflight below checks the checked-out branch. Switch only a clean checkout, and ask when it is dirty. The plan commit comes before this switch, so a plan edit never makes the checkout dirty.

Before every fast-forward, run [../references/scripts/land-preflight.py](../../references/scripts/land-preflight.py) under `python3`:

```
land-preflight.py --repository <target checkout> --commit <tip> --expected-branch <target branch> --base <base> --gate-receipt <run folder>/gate-receipt.json --gate-command "<verification command>"
```

The tip is the reviewed SHA, or the plan commit on top of it when the plan-edit rule in Stops of `SKILL.md` made one. A plan commit makes a new tip, so the gate runs again on it. On a gate receipt blocker, send the implementer that owns the commit back to run the gate on the tip. Then run the preflight again. The base is the commit the brief recorded, or the new target tip after a rebase. Exit 0 permits the fast-forward, exit 1 lists the blockers, and exit 2 reports an error. When `base_matches_target` is false, run `git merge-base --is-ancestor <base> <target HEAD>`. When it exits 0, the target moved. Follow When the target moved in `SKILL.md`, then run the preflight again with the rebased tip and the new base. When it exits 1, the branch holds commits that the task did not review. Stop and report that. Stop on every other blocker. Fast-forward with `git merge --ff-only <tip>` only on exit 0, and never merge a branch name, because a branch name resolves to whatever it points at now.
