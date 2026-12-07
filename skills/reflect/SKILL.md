---
name: reflect
description: "Reflect on conversation history and suggest documentation updates. Use when: reflect, update docs, update claude.md, what did we learn, session retrospective."
---

# Reflect

Review the current conversation and suggest updates to project documentation based on what was learned.

## When to Use

- After a long coding session with iterations
- After discovering project conventions or gotchas
- After debugging something that took multiple attempts
- When the author asks "any changes to CLAUDE.md / README?"

## Procedure

### 1. Scan Conversation for Learnings

Review the conversation history for:
- **Mistakes that were corrected** - patterns the agent got wrong that a doc note would prevent next time
- **Conventions discovered** - coding style, file organization, naming patterns, build steps that weren't documented
- **Gotchas and pitfalls** - things that broke unexpectedly or required non-obvious fixes
- **Cross-file coupling discovered** - non-obvious dependencies between files or components (e.g., a config value that must stay in sync with a constant, a function whose callers aren't discoverable by grep)

When citing a learning, name the concrete trigger (`file:line`, command, or error) in one clause, not a retelling. Vague "we learned X" notes age badly; concrete ones don't.

**Keep a learning only when it passes all three tests.** Drop it when any one fails:

- It would have changed how this conversation went.
- It will recur. Name a second concrete case, past or clearly foreseeable. A single occurrence with no second case is a one-off.
- Nothing already covers it: no rule, guard or doc. A rule the agent had and failed to follow counts as coverage. A doc note counts too, unless the learning proposes a guard in its place.

Never list a dropped learning, in the table or anywhere else.

### 2. Prefer an Executable Guard, Then Pick a Target File

**A guard beats prose.** If regressing this learning could be caught by a test, assertion, lint rule, or type, propose that first, and write a doc note only for the part no guard can catch. A red build stops drift; a paragraph only hopes someone reads it (and won't, eventually). Rank the options: single source of truth by construction > a type that won't compile on mismatch > a test or lint that fails on regression > a message the tool prints where the reader hits the problem > a prose note. Name the concrete guard (test name, assertion site). This matters most for diverging-source-of-truth bugs: two places deriving the same value from different sources is exactly what a note fails to prevent and a test catches.

**A guard for an agent workflow lives in the skill or doc that runs the workflow.** Prefer a script the skill bundles and calls. Use procedure text only for what no script can check. Never put it in a harness hook or a settings file. A global instruction file such as `CLAUDE.md` carries at most a one-line pointer to that skill. A hook runs in one harness, only where a settings file registers it, and not in sessions launched without settings.

For the residue that stays prose: prefer inline source comments when the learning is specific to a code location (e.g., "this value must match X in file Y"). Prefer doc files (`README.md`, `CLAUDE.md`, `.github/` templates) when the learning is a general convention or workflow. Prefer shared docs (README) over AI-only docs (CLAUDE.md) when the convention applies to all developers.

Before proposing an addition, grep the target file for similar content. Grep the tool's user-visible strings too (error messages, `--help`, report labels): a fact already stated where the reader hits the problem makes a doc note duplication, so the doc keeps only what no output carries.

Do not create memory files. All learnings go into version-controlled files.

### 3. Propose Updates

For each learning, suggest a concrete edit to the appropriate file. Present as a table:

| Learning | File | Suggested Addition |
|----------|------|--------------------|
| ... | ... | ... |

Suggestions can target doc files or inline code comments. For inline comments, show the file path + line and the proposed comment text.

**Write each addition at its final length, not a first draft to trim later.** Default to 1-2 sentences matching the file's terseness; state the rule and its fix, cut narrative and multi-example evidence to one clause, and never restate what the file already has (link to the existing section instead). When an example is unavoidable, use one and phrase it as the general class, not the specific incident that prompted the edit; the incident belongs in a test, fixture, or linked issue, not permanent prose.

**Timeless, not a diary.** Write the rule, never its history: no dates, no session or commit provenance, no "we found that" or "previously". Git blame carries provenance, and measurements only earn their place when the number is itself the rule (a threshold, a limit); otherwise they are context the next reader has to skip. A learning that reads as news is bloat within a month.

### 4. Apply on Approval

Wait for the author to approve specific suggestions or all of them. Apply only what they approve.
