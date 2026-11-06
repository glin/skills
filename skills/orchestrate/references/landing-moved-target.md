# When the target moved

Read this when `land-preflight.py` reports that the target branch moved after review.

A reviewed commit does not become unreviewed because the target branch moved. It becomes unreviewed when the target changed something the candidate depends on.

The coordinator never rebases, because a rebase writes a working tree. Send one implementer into the tree that holds the candidate to rebase onto the new target tip. It reports the new SHA and whether the rebase needed a hand resolution. The coordinator then runs [../references/scripts/carry-review.sh](../../references/scripts/carry-review.sh) under bash, which Git Bash runs on Windows, with `--verify` as a background command, with stdout and stderr in one file in the run folder. Pass `--conflicted` when the rebase needed a hand resolution. Set the background command's own timeout at least 60 seconds above `--verify-timeout`. Claude Code stops a background command at its own timeout, and the script gives a timed-out gate 30 more seconds before it prints the verdict. This carry gate is the one gate the coordinator runs. A background command waits without a model turn, and a worker that waits pays to re-read its context after the cache expires.

```
bash carry-review.sh --repo <tree> --old-base <base> --candidate <reviewed SHA> --new-base <new target tip> --rebased <rebased SHA> --verify "<run-gate.py command from Delivery in `SKILL.md`>" --verify-timeout <seconds> --out <folder>
```

The reviewed SHA is the tip the review read, the fix commit when a fix round ran. When a plan commit sits above it, pass the rebased copy of the reviewed SHA as `--rebased`, not the plan commit. Pass `--conflicted` when the rebase needed a hand resolution. Pass `--verify` the `run-gate.py` command from Delivery in `SKILL.md`, with the rebased tip as its `--commit`. The one gate run then also writes the delivery receipt. Set `--verify-timeout` above the gate's running time. Without `--verify`, the script answers `unverified` for every rebase short of `conflict`, because no verdict below conflict is safe to act on without a gate. The gate on the rebased tree is what makes the verdicts below safe, because identical patch text does not prove semantic independence. Pass `--out` only to a folder outside every worktree, because a repository-wide scan can mistake saved diff text for source.

The script gathers evidence and prints one verdict, the worst on the ladder below that applies. It exits 0 only for `disjoint`, and it never decides that a change is safe. Act on its verdict.

Start the review that the verdict needs before the gate ends. The script prints its evidence before `verify: running`, but it prints `VERDICT=` only after the gate. Read the verdict from the evidence: `--conflicted` means `conflict`, `overlapping files:` above zero means `overlap`, `patch: changed across the rebase` means `patch-differs`, and `patch: identical across the rebase` means `disjoint`. To wake on that evidence, run a second background command with a 300-second deadline that waits until the output file holds `verify: running`, `VERDICT=` or `carry-review:`. Both harnesses wait on it like any other background command. Then start the review, and let the gate run beside it. Land only when the gate passes, the final `VERDICT=` names the verdict the review covered, and the review approves. Then run `land-preflight.py` and `git merge --ff-only <tip>` in one command, with `&&` between them, so that no model turn sits between the check and the fast-forward. Never chain the fast-forward onto the gate alone, because that lands an overlap that no reviewer read. A failed gate voids the parallel review, and a fix commit goes through the carry again from its own evidence.

| Verdict | What to do |
| --- | --- |
| `conflict` | Full re-review. A hand resolution put unreviewed code in the tree. |
| `verify-failed` or `unverified` | Fix the gate or run it. A review never carries on an unverified tree. |
| `overlap` | Focused interaction review of the files both sides changed. |
| `patch-differs` | Review the differing hunks only. |
| `disjoint` | One cheap interaction check, then land. |

For that check, give one cheap subagent `candidate.diff` and `target.diff` from the `--out` folder, and one question: can these changes interact through a shared symbol, contract, serialized format or file that neither diff names? It reads those two files, not the repository. A clear no lands the commit, and the report names both base commits.

Run the `conflict` review and the `overlap` review even when the author asks to land without them. Say what the review checks and what it costs, then run it.

A busy repository can move faster than the gate takes. Re-read the target immediately before the fast-forward, and treat a refused fast-forward as one more rebase rather than an error.
