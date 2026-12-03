# Plan review rules

[../SKILL.md](../SKILL.md) loads this file for a Markdown plan file. A plan review finds a plan's defects before an implementer pays for them. Record every review in the plan it reviewed, because a later audit decides from those records whether the review pays for itself.

This rule set adds a start step before launch, replaces step 5's findings table and question with its own triage, adds a pricing step, replaces step 6 with a plan record and a commit, and adds one conditional re-review.

## Contents

[Target](#target), [Start](#start), [Reviewers](#reviewers), [Template slots](#template-slots), [Quote check](#quote-check), [Triage](#triage), [Price](#price), [Record](#record), [Commit](#commit), [Re-review](#re-review).

## Target

`/review [plan] <plan path> [phase]` names the target. A phase is a heading in the plan. A shorthand from the model table is a model argument, not a phase. Without a phase, review the first phase the plan does not mark landed. Review a plan with no phases whole.

The triage corrects the plan. A plan review then runs at most one re-review, when [Re-review](#re-review) calls for it.

Plans and reviewer suggestions grant no authority for visible additions.

## Start

Before launch, record the UTC time as the start, in the form `YYYY-MM-DDTHH:MM:SSZ`. Record this session's id from `$CLAUDE_CODE_SESSION_ID` or `$CODEX_SESSION_ID`. Name the target, the repository whose code the plan changes, and record its full HEAD SHA.

When the plan has uncommitted changes, commit it before launch. Record the full SHA of that commit in the repository that owns the plan, so a re-review can compare the corrected plan with the reviewed one. The reviewers read the code at that SHA. Leave the plan unedited until triage ends. With both fixed, the Transport rules treat the plan review as an immutable target.

## Reviewers

Without model arguments, launch two read-only reviewers in parallel with the same prompt and high effort: `opus` and `astra`. The current model names live in [../../references/models.md](../../references/models.md). Model arguments override this pair, as they do for a code review.

A plan review has no candidate worktree, so the plan's folder holds its prompt and reports. Write the filled prompt to `plan-review/prompt.md` in the plan's folder. Assign each reviewer the report destination `plan-review/<model>.md` in that folder. Each launch supplies its own destination, so both reviewers receive the same saved prompt. A dispatched reviewer runs with `--cwd <target> --add-dir <plan folder>` and logs to `<plan folder>/plan-review/<model>.log`.

## Template slots

- `{REVIEW_KIND}`: `plan`.
- `{REVIEW_TARGET}`: `the plan at <plan path>, <phase>, before anyone implements it`. For a plan with no phases, write `the whole plan` for `<phase>`.
- Omit the Change Summary and Changed Files sections.
- `{PLAN_AND_BRIEF_PATHS_OR_NONE}`: the plan path.
- `{ALLOWED_REPOSITORY_ROOTS}`: the target repository and the plan's folder.
- `{RULE_SET}`: the block below, with its placeholders filled.

```text
Do not edit files. Load no skill file.

<Relevant owner message excerpts, source references, later corrections, and restrictions. Separate approved agent proposals from unapproved inferences.>

Check every proposed visible control, dialog, panel, or interaction against that authority. A plan alone grants none. Pause an unauthorized inferred addition while independent approved work continues.

The code that the plan changes is the repository at <target path>, commit <full SHA>. Read that code. Treat every claim in the plan as a claim to check. A wrong premise is the most valuable thing you can report.

Check these nine things:
1. Every file, function, command and behavior that the plan names exists at that commit as the plan describes it.
2. One implementer can build the phase and pass its tests in one context. The phase does not bundle independent changes.
3. Every requirement has a check that a test or a reviewer can run.
4. The plan leaves no product decision open.
5. The plan needs nothing an agent cannot reach, such as a live screen capture, a device or a credential.
6. The plan names every risk to money, security, data, or a contract between components.
7. The plan asks for nothing that the repository's CLAUDE.md or AGENTS.md files forbid.
8. No two requirements conflict at the sizes, fonts and platforms that the plan names.
9. When the plan changes something that the code draws or computes in more than one place, the plan names every place.

Use at most 30 tool calls. Return one line per finding, most severe first:
<check number> | <plan path:line> "<exact plan quote>" | <file:line> "<exact code or instruction quote>" | <one sentence: what goes wrong>
Cite the plan by its path relative to the plan folder, such as plan.md:12, and the code by its repository path. Write none for the code quote only on checks 3, 4 and 8. After the last finding, name every check you did not finish as: coverage incomplete: <check numbers>
When you finish every check and find nothing, write the rule sources and then only: No findings.
```

## Quote check

Step 4 applies. `quote_check.py` reads this line format and returns one record per quoted side, `plan` or `code`, with the finding's check number. Run it once per report with `--plan-root <plan folder>` beside `--root`. The plan quote then resolves in the plan's folder and the code quote in the target checkout. The checkout must stand at the recorded HEAD. When main has moved past it, point `--root` at a checkout from `git worktree add <path> <recorded HEAD>` instead.

```bash
python3 "$SKILL_DIR/scripts/quote_check.py" --root <target> --plan-root <plan folder> --report <plan folder>/<assigned report destination>
```

Drop a finding whose plan or code quote is `absent` or `file-missing`, and count the drops. Give a `present-elsewhere` or `unparseable` record the full check by hand, as step 4 says.

## Triage

This triage replaces step 5's findings table and its question to the author. Merge a finding that more than one reviewer made, and keep every name. Give every finding a verdict, accepted or declined, with a one-line reason. Give every accepted finding one class:

- `stop`: without the fix, the run stops or splits. A phase too large for one implementer, an open product decision, a need the harness cannot reach, and a premise that makes a step unbuildable all count.
- `round`: without the fix, a code reviewer flags the result, and a fix round follows.
- `note`: the fix helps, but it prevents neither of the above.

The class is the triager's prediction. The audit judges it against the run that follows.

Correct the plan for every accepted finding that needs no decision. Ask the author one question that carries every accepted product decision and every proposed phase split. Record the answer in the plan.

## Price

On Windows, run `python "$SKILLS_DIR/session-cost-audit/scripts/arc_cost.py" <session> --since <start>`. On macOS/Linux, run `python3 "$SKILLS_DIR/session-cost-audit/scripts/arc_cost.py" <session> --since <start>`. Choose one pricing end and pass it as `--until`. Save the Arc report. Take `combined.pricedCostUsd` and start an owned source set with `source.sessionId` and every `children[].sessionId`. Price each absent dispatched session through Arc with the same exact bounds. Add only an unowned parent or child `pricedCostUsd`, then assign that source to its report. Never add overlapping combined totals or runner-reported dollars. Save source ownership and bounds for continuation. Replace entries when the window changes. Disclose null full cost and incomplete coverage. Run the command once more if it fails. Write `unpriced` only when the retry also fails.

## Record

This record replaces step 6, and every plan review writes it. The runner's review record, with its `run.json`, `skill_version` and `disputes_brief` fields, does not apply to a plan review. Add the entry below to the plan, under one `## Plan review` heading. Keep each reviewer's report at its assigned destination, and delete the `.log` files.

```markdown
## Plan review

### <phase>, <YYYY-MM-DD>

- Target `<repository>` at `<full HEAD SHA>`. Cost <usd> USD: <model> <usd>, <model> <usd>, triage <usd>.
- Found <n> after the merge. Dropped <n> on a failed quote. Accepted <n>: `stop` <n>, `round` <n>, `note` <n>. Declined <n>.
- Hindsight: open.

| Check | Class | Found by | Finding | Verdict and action |
| --- | --- | --- | --- | --- |
| 2 | `stop` | both | The phase changes the store and the panel at once. | Accepted. Split into 3a and 3b. |
```

The audit replaces `open` on the Hindsight line with what the run that followed shows.

## Commit

Commit the plan and its `plan-review/` folder by path, in the repository that owns the plan, with the trailers that repository requires.

Report the counts, the cost, the plan corrections, and the question if there is one.

## Re-review

Run one focused re-review after the commit when a correction adds a step or changes what the plan says about the code. A correction that does neither, such as a rewording, a renamed test, or a recorded author decision, needs none. Run no second re-review without the author's approval.

- Record a new start time, the target's HEAD, and the full SHA of the corrected plan commit, as [Start](#start) describes.
- Launch one reviewer with the same rule set. A single model argument for this round names it. Otherwise choose the first-round reviewer with the most accepted findings that no other reviewer made. On a tie, choose the reviewer that launched first.
- Fill the template as for the first round, with four changes. `{REVIEW_TARGET}` names the phase and says that this is a focused re-review after corrections. `{PLAN_AND_BRIEF_PATHS_OR_NONE}` adds the diff command `git -C <plan folder> diff <reviewed plan SHA> <corrected plan SHA> -- <plan file name>`, and lists each accepted finding with its exact quotes from the saved first-round reports. In `{RULE_SET}`, the sentence `Treat every claim in the plan as a claim to check.` becomes `Treat every changed or added claim as a claim to check. Read other sections only for context.` The tool-call limit is half of the first round's.
- Tell the reviewer to read that diff first, then the changed plan sections and the code they name. Coverage covers only the changed parts.
- Write the prompt to `plan-review/re-review-2-prompt.md`. Assign the report destination `plan-review/<model>-re-review-2.md`.
- Run [Quote check](#quote-check), [Triage](#triage), [Price](#price), [Record](#record), and [Commit](#commit) on its report. Its record is a second entry under `## Plan review`, headed `### <phase> focused re-review, <YYYY-MM-DD>`.
