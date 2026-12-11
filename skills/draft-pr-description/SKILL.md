---
name: draft-pr-description
description: "Draft a pull request title and body from current changes WITHOUT opening or editing a PR. Use when: draft a PR, draft PR description, write PR body, prep PR description, shorten a PR description, draft PR don't open, update PR description (revise existing without applying)."
argument-hint: "[optional: 'update' to revise an existing PR, or a base ref like 'main']"
---

# Draft PR Description

Produce a pull request title and body that matches the repository's conventions. Output only. Do not create, edit, push, or comment on anything.

## Hard rules

- Do not run `gh pr create`, `gh pr edit`, `gh pr comment`, or any mutating `gh` command.
- Do not run `git commit`, `git push`, `git tag`, or modify refs.
- Do not write the draft to a file unless the author explicitly asks.
- Output the draft inline in the chat in a fenced block.

Read-only commands are fine: `git diff`, `git log`, `gh pr view`, `gh pr list`, `gh repo view`.

## Voice

- Open with one or two plain sentences on what changed at a high level and why, above the template's first heading, then a `---` divider. A collaborator who reads only those sentences knows what the PR does. Do not use bold **The bug:** and **The fix:** labels. A small PR (a few edited lines, or a short doc or skill change) adds up to three bullets and nothing else.
- Keep the body short. Give at most five one-line bullets on what changed, at the level a reviewer needs, not file by file. Aim for about 300 words before the checklist. Write more only when a reviewer cannot review without it, and cut first: per-case test lists, reviewer-decision essays, merge history, and anything the diff or the CI run already shows. A merge-order dependency, such as a rebase the PR needs, gets one line.
- Put UI screenshots in the description, in a table with one column per state, such as before and after or one license tier against another.
- Mark each change with a red box on a copy of each screenshot, and keep the original. Run `$SKILL_DIR/scripts/box_changes.py`, where `$SKILL_DIR` is the folder that holds this file. In an after shot, box what is new or changed. In a before shot, box the old state of the same thing. A new element's before shot gets no box. A box on a neighbor reads as a change there. Read coordinates from the full-size image, never a scaled preview, and check them against `--size`. A 2x capture doubles them. Save the boxed copies beside the originals, outside the repository. Point the table at the boxed copies' local paths, and put "Red boxes mark what changed." above it. Writing these copies is allowed. Do not upload them. They go up when the PR opens, through `gh pr create --attach` in the `gh-attach` skill.
- Leave out behavior the change does not touch. A line such as "X is unchanged" reads as a new problem. Name deferred work only as a "Connected to" issue link.
- For a support fix, add one or two sentences after the opening. Name the kind of report, such as a support ticket, without customer names or private links. Name the affected setup with the customer's exact terms and configuration identifiers, and the clients or inputs that the fix covers.
- Order the bullets by what a collaborator needs to know, internal changes included. Leave changes that only maintain tests or evals out of the description.
- Testing sections give one line per kind of test and what it covers, not one line per case. They state only what was actually run and observed. Never present simulated or hypothetical runs as results. Leave a template checklist box unchecked rather than claiming an unrun step, annotating why (deferred to CI, not applicable).
- Describe the final logical change, never the iteration journey. When branch history is iteration noise (approaches added then reverted), suggest squashing before opening so description and history match.
- Cut rationale essays and bold feature-breakdown walls. Keep repro steps for a bug and real links.
- For a mechanical reformat, explain its reason in one sentence. Tell reviewers they can skip it only when content and behavior stay the same.
- Name a choice that is open to reviewer judgment in one line. Leave out choices that are already settled.
- Separate independent examples in a code block with one blank line. Keep each example's comment with its code.
- Apply the `rewrite` skill's Rewrite mode rules and its Tier 1 banned vocabulary.

## Procedure

### 1. Determine Scope

Pick the diff range, in this order:

1. If the author names a base ref, use `git diff <base>...HEAD`.
2. If on a feature branch with an upstream, use `git diff $(git merge-base @{u} HEAD)...HEAD`. If no upstream, try `origin/HEAD` or the repo's default branch from `gh repo view --json defaultBranchRef`.
3. If detached or on the default branch, fall back to `git diff` (uncommitted) or the latest commit.

Also collect:

- `git log --oneline <base>..HEAD` (commit subjects only, for context and style detection, not to be committed or amended).
- Changed file list and a summary of additions/deletions.

### 2. Detect Repo Conventions

Check, in parallel where possible:

- PR template: `.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE.md`, or any file under `.github/PULL_REQUEST_TEMPLATE/`. If multiple templates exist, pick the one whose name best matches the change (e.g., `bug_fix.md` for a fix) or ask.
- Repo instructions: the root `CLAUDE.md` and `AGENTS.md`. A rule there about PR descriptions overrides the Voice section and Step 4 below.
- Contributing guide: `CONTRIBUTING.md`, `CONTRIBUTING`, or `docs/contributing*`. Skim for PR description requirements.
- Recent merged PRs (only if `gh` is authenticated): `gh pr list --state merged --limit 5 --json number,title,body` then inspect a couple to learn tone, section headings, and length.
- Title style from commit subjects (Conventional Commits, gitmoji, ticket prefix, plain imperative). Mirror whichever dominates; if mixed, prefer the template's example or plain imperative.

### 3. Draft the Title

- Imperative mood, present tense, no trailing period.
- Wrap code identifiers, paths, and endpoints in backticks (e.g. `--source`, `/config`); GitHub renders them as inline code.
- Apply the detected style (Conventional Commits prefix, gitmoji, ticket prefix) only if the repo uses it.
- Write the title as the change a user or collaborator will notice, in the product's own words. When the repo keeps a changelog, describe the change its entry describes, in imperative mood. Start a fix with "Fix" and the symptom. Start a feature with "Add" and the capability. A detected prefix style replaces these verbs. Make the component at fault the subject, not the client that reported the bug. A client name reads as that client's bug. When the product docs name the component two ways, use the name they use most. Keep internal field and function names out of the title. The body carries them.
- Do not reuse a commit subject that describes the mechanism. Use a branch name only when nothing else states the intent.

### 4. Draft the Body

- If a PR template exists, use its headings in order and answer each prompt briefly. The Voice rules win over a prompt's checklist. Drop a section that would be empty or `N/A`. A related-issue section that links a decision's sources is never empty.
- If no template otherwise, use a minimal structure:
  - **Summary**: one or two sentences on what changed and why.
  - **Changes**: at most five one-line bullets.
  - **Testing**: how it was verified, or "Not tested" if unknown. Do not fabricate test runs.
- Match the tone of recent merged PRs. The Voice length limits win over their length.
- If the change records a decision or its reasons, link the sources behind that decision. Link issues, PRs, commits and discussions that the PR's readers can open. Put them in the template's related-issue section as plain links, with no closing keyword. Keep that section even when the diff holds no links.
- Use a closing keyword, such as `Closes #123`, only for an issue named in a commit message or the branch name. Never invent issue numbers.
- Do not include secrets, tokens, file contents from `.env`, or large diffs.
- Treat user-provided issue, incident, or support wording as the source for the problem statement. Use the diff to describe the correction and tests. Widen the problem statement only to the scope that the fix's code paths cover.
- Do not hard-wrap prose. Write each paragraph and bullet as a single line and let it soft-wrap; GitHub renders manual line breaks literally, so hard-wrapping produces ragged text. Only break lines where markdown requires it (list items, table rows, fenced/indented code blocks).

### 5. Update Mode (if requested)

If the author asked to update or revise an existing PR:

1. Identify the PR via `gh pr view --json number,title,body,headRefName` (current branch) or a number the author provided.
2. Read the current body.
3. Produce the revised title and body.
4. Show a brief diff or summary of what changed versus the original.
5. Still do not run `gh pr edit`. Tell the author the exact command they can run, e.g.:
   ```
   gh pr edit <N> --title "..." --body-file -
   ```
   If the title contains backticks, single-quote the `--title` value (there is no `--title-file`), else the shell strips or executes them.

### 6. Output Format

Reply with:

1. A one-line note on the scope (base ref and number of commits/files).
2. The title in a fenced block labeled `title`.
3. The body in a fenced block labeled `markdown`.
4. A short footer noting any assumptions (e.g., "Used default branch `main` as base; no PR template found.").

If the diff is very large, summarize by directory or subsystem rather than listing every file. If intent is unclear, ask one focused question before drafting.
