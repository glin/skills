# Complete owned plan commits

## Contents

- [Commit complete owned files](#commit-complete-owned-files)
- [Direct Codex commits in Arc](#direct-codex-commits-in-arc)
- [Recovery](#recovery)
- [Discard an unpublished, unprepared transaction](#discard-an-unpublished-unprepared-transaction)
- [Discard a prepared, unpublished transaction](#discard-a-prepared-unpublished-transaction)
- [Discard an exact interrupted receipt write](#discard-an-exact-interrupted-receipt-write)

## Commit complete owned files

Use `scripts/commit_owned.py` for complete files that this task owns, including executable hook changes. It supports existing files and new files. It does not delete files, select hunks or change the plan-path migration journal.

Run from the plans repository root. Capture the full current branch ref and commit before preparing the request:

```bash
git symbolic-ref HEAD
git rev-parse HEAD
git ls-tree HEAD -- <path>
python3 -c 'import hashlib,pathlib,sys; print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest())' <path>
```

Write the complete message with the provenance block required by the main skill. Invoke the helper through its installed skill directory. `<skill>` names the directory containing `SKILL.md`:

```bash
python3 <skill>/scripts/commit_owned.py commit --repo . --ref <full-branch-ref> --baseline <full-commit> --message <message-file> --file <path> <working-sha256> <baseline-blob> <baseline-mode> <output-mode>
```

Repeat `--file` for each exact repository-relative path. Modes must be `100644` or `100755`. For a new file, use `absent absent` for its baseline blob and mode. A selected shared-index entry must equal its baseline entry. Resolve a staged difference or mixed ownership through the explicit-hunk workflow in [the shared-file commit guide](git-parallel-sessions.md).

The helper captures working bytes and hashes normalized Git blobs with each file's attributes. It builds the candidate from the admitted baseline. It runs the pre-commit, prepare-commit-msg and commit-msg hooks with a private index. Hook changes to the admitted message or index refuse publication. Git signs the commit when `commit.gpgSign` is true.

The shared index lock protects a fresh binary index snapshot. The helper preserves unrelated entries and prepares the replacement before publishing the branch with compare-and-swap. It holds that lock until index replacement completes. A normal full-index commit cannot consume stale selected entries in that interval.

Success removes the recovery ref and scratch directory before printing the result. Disposal requires the candidate's exact parent, message, changed paths and blobs. The current branch must still contain the owned commit and its expected owned blobs. Selected staging must also match. A later legitimate owned-file change requires explicit resolution and retains recovery content.

## Direct Codex commits in Arc

Use the receipt flag for a direct Codex turn when the command runtime is Bash or PowerShell. Resolve the plans repository root to its physical path in a separate preparation call. Generate a fresh lowercase UUIDv4 in that call for every attempt. Run the commit as one shell command from the workspace that contains the plans repository. Use the physical root for `--repo` and fill in all paths and arguments as literals.

```powershell
& '<absolute-python.exe>' '<absolute-skill>/scripts/commit_owned.py' commit --repo '<physical-plans-root>' --ref <full-branch-ref> --baseline <full-commit> --message '<absolute-message-file>' --file '<path>' <working-sha256> <baseline-blob> <baseline-mode> <output-mode> --arc-commit-operation ed9f4035-187c-4f93-a369-9b5806e42b0a
```

In Bash, start the same command with `python3` and the quoted absolute script path. Arc reads the command arguments and its single result line. Keep variable expansion, wrappers, and other commands out of that call.

The helper prints one `ARC_PLAN_COMMIT_V1=` line when a complete SHA-1 branch reflog of at most 2 MiB proves the publication. It prints the commit SHA when the invocation omits the flag or evidence is unavailable. Recovery emits no attribution receipt.

## Recovery

Initial branch, baseline, path, hash and provenance refusals create no scratch or receipt. Correct the request before retrying. Locked staging checks and foreign-lock refusals retain the resources already created. Later refusals report the exact `receipt.json` path under the repository's Git directory. The receipt identifies the branch, baseline, candidate, recovery ref, copied inputs, prepared index and lock ownership when available. Keep the directory and any recovery ref together. Never clear an index lock because a process exited.

After publication, a failed replacement retains the owned lock and prepared bytes. Retry the checked replacement with:

```bash
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action complete
```

To undo only an unchanged owned published tip, use:

```bash
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action rollback
```

Rollback requires the unchanged shared index and owned lock. It compare-and-swaps only the exact candidate back to its baseline, then releases the lock. An interrupted rollback resumes at baseline only with its recorded rollback intent and unchanged index and lock. Before publication, rollback releases a checked owned lock, including a partial write matching the recorded prepared bytes. It retains the candidate's recovery ref and scratch because no other ref proves that candidate remains reachable.

A moved tip blocks rollback. Completion permits a descendant tip only when the owned candidate remains reachable and the expected owned blobs survive. Interrupted disposal resumes after checking the candidate's parent, provenance, changed paths, current owned blobs and selected staging again. Missing members are accepted only during recorded disposal. A phase value alone grants no deletion authority. Complete receipt output must match a recognized receipt state. Partial or changed receipt output remains for explicit inspection. Changed selected staging, changed shared index, changed lock, unexpected members, directory links and permission refusals require explicit resolution. Recovery never rolls back a foreign commit or bypasses a refused replacement through another API. Rebuild a refused unpublished candidate from a fresh admitted baseline after resolving the conflict. The helper does not reparent a stale candidate or merge shared files.

## Discard an unpublished, unprepared transaction

Explicitly authorized disposal uses the exact current receipt SHA256:

```bash
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard --receipt-sha256 <sha256> --dry-run
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard --receipt-sha256 <sha256>
```

Discard requires a `building` receipt without a captured shared index, prepared index, or recorded lock ownership. It checks the repository, receipt, complete members, candidate parent, provenance, changed paths, blobs, and scoped recovery ref. Any local branch containing the candidate refuses disposal. It deletes only that recovery ref and the exact admitted directory members. It leaves shared staging, working files, and foreign locks untouched. A refusal or interrupted deletion retains remaining files for explicit inspection. Discard never resumes a partial deletion automatically.

## Discard a prepared, unpublished transaction

Use the separate action when publication failed after index preparation and the helper released its index lock:

```bash
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard-prepared --receipt-sha256 <sha256> --dry-run
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard-prepared --receipt-sha256 <sha256>
```

Prepared discard requires a `prepared` receipt with captured shared and prepared indexes, matching recorded lock bytes, and no recorded lock ownership. A current index lock or interrupted receipt output blocks it. The captured shared entries must match admitted baselines. The prepared entries must match candidate outputs and preserve unrelated entries. Current staging can differ from both captures. This action never writes current staging or branch tips. It applies the same receipt, member, candidate, and recovery-ref checks as ordinary discard. It refuses published candidates and retains partial deletion for explicit inspection. It never creates an index lock or repairs a receipt.

## Discard an exact interrupted receipt write

Use this separate action only for an unpublished transaction with a complete, recognized temporary receipt. Admit both files by their exact SHA256 values:

```bash
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard-interrupted --receipt-sha256 <receipt-sha256> --temporary-sha256 <temporary-sha256> --dry-run
python3 <skill>/scripts/commit_owned.py recover <receipt-path> --action discard-interrupted --receipt-sha256 <receipt-sha256> --temporary-sha256 <temporary-sha256>
```

The helper accepts exactly two output shapes. A `building` receipt with captured indexes and recorded lock ownership requires its complete `prepared` transition with the prepared index digest. A `building` receipt without captured indexes or lock metadata requires an otherwise identical temporary receipt with the exact lock-contention error. Error text alone grants no ownership.

Any current index lock blocks this action. Never remove a lock to make disposal pass. The current branch must match the admitted branch. No branch, tag, or other ref except the scoped recovery ref can contain the candidate. The helper checks all retained member bytes, repository identity, candidate parent, message, paths, blobs, candidate index, and captured index entries. Prepared entries must preserve unrelated captured staging. Both receipt files must remain unchanged through validation. A different transition, unexpected member, changed input, or partial deletion requires explicit resolution and retains remaining files.

Dry run performs every check without writes. Disposal removes only the checked recovery ref and complete recovery directory. It never publishes the candidate, rewrites a receipt, replaces staging, changes branch tips, or clears a lock. Current staging and working files can differ from the captured state and remain untouched.

## Why the helper stays private

The caller commits complete files in a shared embedded plans repository. The plan-path migration has its own journal and recovery contract. Sharing their transaction code would couple those contracts without another compatible producer. This helper therefore owns only this caller's temporary indexes, captured inputs and message.

A snapshot taken before lock acquisition can lose unrelated staging. Releasing the lock between branch publication and index replacement lets another commit restore stale owned entries. Binary writes preserve Git index bytes on Windows. Replacement preserves the existing index permissions on POSIX. Reachability alone cannot prove that a later commit retained the owned content. These checks permit disposal only for the current checked transaction. They do not control uncooperative ref writers or future changes.
