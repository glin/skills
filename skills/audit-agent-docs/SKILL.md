---
name: audit-agent-docs
description: "Audit the instruction files agents load, CLAUDE.md and AGENTS.md and SKILL.md, against Anthropic's skill-authoring guidance and progressive-disclosure rules. Measures where the words actually are, then reports stale references to files that no longer exist, prose restating a guard the repo already runs, blocks duplicated across files, case-study bloat, and invalid frontmatter. Use when: audit my skills, review CLAUDE.md, is my CLAUDE.md too long, my agent instructions are getting bloated, check a skill against best practices, before adding a new skill. For stripping LLM-marker writing out of shipped code and public docs, use deslop instead."
argument-hint: "[paths to skill dirs in the skills source repository, and/or CLAUDE.md files]"
---

# Audit agent docs

Instruction files drift the same way everywhere. A SKILL.md accumulates detail until the model reads past the part that mattered, and a CLAUDE.md accumulates the story behind each rule until the rules are outnumbered by their evidence. The cost is invisible from inside a session, because it is paid by every later session and never by the one doing the writing.

## Principles

1. **Measure before choosing what to audit.** Attention goes to whichever section is top of mind, which is usually the one already trimmed twice. Get the per-section word counts first and audit where the mass actually is.
2. **Never ask whether a rule is worth its tokens.** The model running the audit is often the model that wrote the rule, and it will say yes. Ask mechanical questions with an external anchor, and require evidence for *keeping* rather than for cutting. Missing evidence flags a candidate, and step 4 decides whether to propose the cut. Step 3 is the mechanical form of that for anything the file defines.
3. **Run it cold.** A session that just added three rules should not judge them. Run at the start of a session, or from a subagent with no memory of the edits.
4. **Propose, never auto-apply.** The output is a table the owner accepts or rejects line by line.

## Procedure

### 0. Measure

`$SKILL_DIR` is the directory that holds this SKILL.md. The harness gives that location when it loads the skill. Never search the filesystem for it.

```bash
node "$SKILL_DIR/scripts/audit.mjs" claude ./CLAUDE.md
```

For a skill-only audit, skip this step and go to step 1. A skill audit prints one `size` line per skill and no `section` lines, so set reading order from the `size` lines.

For CLAUDE.md, read the `section` lines first and say where the mass is before choosing what to audit. A file whose largest section has never been reviewed is telling you where to go.
Use size to set reading order. Step 2 covers every section.

### 1. Run the mechanical checks

```bash
node "$SKILL_DIR/scripts/audit.mjs" both \
  --skills <skills repository>/skills \
  --claude <the CLAUDE.md> \
  --root <the repository the CLAUDE.md describes>
```

**Point `--skills` at the source repo, not `~/.claude/skills`.** That directory also holds plugin-marketplace skills, which differ per machine and belong to nobody working here. A count taken from it cannot be compared against another machine's or acted on, and two people auditing the same skills will report different totals and both be right. Quote plugin-skill findings separately, and say that is what they are.

The content checks in the rubric's content table run on each audited SKILL.md and on every `.md` file it names, by a link or by a code span that holds only the path. An audited skill is one that `--skills` selects. The checks follow each named file's own links in turn, as long as the file sits in a folder that holds an audited skill. A file outside those folders gets the checks only when a SKILL.md names it directly. Each file gets its checks once. A finding in a file inside an audited skill reports under that skill, prefixed with the file's path in the skill. A finding in any other file reports under its own `ref:<path>` label, and the summary counts those files. The duplicate-text check compares SKILL.md bodies only.

Two checks read the repository, and they run only on files passed to `claude` or `--claude`, such as CLAUDE.md or AGENTS.md: whether the files, directories, and symbols the instructions name still exist, and whether a rule restates a guard the repo already executes. `--root` names that repository. Without it, each file's own folder stands in, so pass `--root` for a file whose references point elsewhere in the repo. One `--root` applies to every `--claude` file, so run a separate command for each repository. Leave `--root` out for a global CLAUDE.md, which describes no single repository. Junctions and symlinks are followed, so a doc inside a linked-in package still counts as present. A `--root` with no path is an error.

A skill path can be one skill directory or a directory of skills. A directory with its own `SKILL.md` counts as one skill. The summary prints how many skills and CLAUDE.md files it read. A path that does not exist, or a named category that finds nothing to read, is an error. In `both` mode you can leave out one of `--skills` and `--claude`, but not both.

The script exits non-zero on an error, so it also works as a pre-commit gate. [references/rubric.md](references/rubric.md) carries every rule, its threshold, and its source.

### 2. Read the whole file

The script matches shapes. These need a reader, and this step is where most of the real findings come from:

- **For each rule, name the concrete failure that would happen without it.** No nameable failure means flag it. This is the keeping-evidence test from principle 2.
- **Is the example carrying the rule, or is it the incident that prompted the edit?** The rule states the general class. The incident belongs in a test or a linked doc. Some examples restate a case used to test or tune the rule, such as a replay input, a fixture or a past PR. Such an example makes that test prove nothing. Cut it, or take the example from outside those cases. Propose a rerun of those cases without the example. Include one case the rule was not tuned on, when one exists. If the rule misses any rerun case, flag it too and take it to step 4. If step 3 says to keep what it defines, report the missed case instead. Whoever starts the audit lists those cases, any untuned case, and where they live, or says that none exist. If they do neither, report this check as not run. Never edit an example to make a failing test pass.
- **Does it describe a state that is gone?** The script catches the common phrases. Read for the rest: a "now" that contrasts with a past, or a note about a renamed field or a removed step. Cut the sentence. Git history keeps the earlier state.
- **Would a tool enforce this better?** A rule a linter, type, test, or assertion can check should be that instead. Prose only hopes someone reads it.
- **Does the description trigger?** Read it as the only thing a fresh session sees. Would it fire on the words the author types, and stay quiet on a neighbour's work?
- **Does it contradict a sibling?** Two files covering adjacent ground must agree on the boundary and say so.
- **Does an always-loaded file repeat topic guidance or define a glossary, term table, or prohibited-term list?** Replace these blocks with a trigger and reference. Flag repeated audience exceptions too. Keep each policy and vocabulary list in one source, however short the block is, to prevent drift.

### 3. Count the readers before proposing a cut

An instruction file defines things that leave traces elsewhere: a template field, an allowed status value, an ID scheme, a naming convention, a directory. Before a cut for any of those lands in the table, find out who reads it.

```bash
# who writes it, across the artifacts the file governs
grep -rlE '^- <field>:' <artifact dir> | wc -l
# who cites it, from outside that family
git grep -n '<the token it produces>' -- ':!<artifact dir>'
# who parses it
git grep -n '<field>' -- '*.py' '*.mjs' '*.ts' '*.sh'
```

`git grep` searches one repository, from the current folder down. Run the last two searches from the root of the repository that holds the audited file, and from the root of each other repository known to use it. To find those, check where the file is linked or installed, and which instruction files load with it, such as the global CLAUDE.md. Before you say that nothing reads a definition, list the repositories you searched.

Three outcomes, hardest to cut first:

- **A script or test parses it.** Cutting or rewording breaks a tool, and usually silently, because a parser that matches nothing reports an empty result rather than an error. Keep it, and add the check that fails when the two stop agreeing.
- **Something outside the artifact family cites it.** It has a reader. Keep it.
- **Only the artifacts themselves carry it.** It is a habit, not a contract. Now ask whether another source already states the same fact. If one does, that is the cut, and the duplicate is the thing to remove.

Frequency decides nothing on its own. A field written into every artifact and read by nothing is the strongest cut in the file. One written rarely but cited from elsewhere is not a cut at all.

When a cut is approved, add a line to the instruction file that says each existing artifact moves to the new shape at its next edit. Settled artifacts stay as they are, because a sweep across settled records costs review churn and gains nothing.

### 4. Test what a cut changes

Reading alone can only flag a candidate. Before you propose to remove a rule, or a condition or exception in it, get the evidence that fits:

- **The repository settles it.** The path that the rule names is gone, a guard already enforces the rule, or the same sessions still load the text elsewhere. No run is needed.
- **The rule states a fact about a tool, a price or a platform.** Check the fact in every harness that loads the file.
- **The rule tells an agent how to act.** Run its task in a throwaway fixture, with the rule and without it. Make the fixture hold the difficulty that the rule warns about. Use the least capable model that loads the file, and one model from each harness. Score the behavior that the rule governs, in the files, the tool calls or the answer. Simulate any outward action.
- **The rule states the owner's taste, policy or authority.** No test applies. Ask the owner.

Report each case for both sides, because totals can hide a case that got worse. Keep the rule if a model passes a case with it and fails that case without it. If both sides fail, the rule does not work as written, so propose a rewrite or a cut and report the failure. If both sides pass every case, propose the cut and name the cases. Never claim from equal passes that the removal improves results.

A move that hides a rule from a session that needs it counts as a removal. When a run needs the owner's approval or cannot happen, list it as not tested with its cost, and do not propose the cut until its result is in.

### 5. Group and propose

Sort every candidate into cut, compress, move to a subdoc, replace with a pointer to an existing guard, or keep. Emit one table: section, current words, proposed words, action, and a one-line reason. Below the table, show the exact old and new text of every proposed change as a diff.

Group mechanical findings by rule rather than by file, so a rule broken fifteen times reads as one decision instead of fifteen.

Separate fixes needing no judgement (invalid frontmatter, dead links, duplicated blocks, stale paths) from those needing the owner (what a rule should say, whether an example earns its place, which of two overlapping files owns a boundary). Apply the first set on approval. Propose the second and wait.

Do not overfit new or reworded rule text to the problem being worked on. An overfitted rule follows a detail of that case, not the reason for the action. Before you propose the text, change one condition at a time. Look for a case where the reason still applies and the rule fails, and for a case where no reason for the action remains and the rule still applies. If you find one, reword the rule.

Below the diff, list each check that did not run, and why. List each proposed rerun there too, with its cost. Run each rerun after the owner approves it, or say why it cannot run. Quote each cold-read finding you rejected or reworded, with your reason. Write these lists before asking for approval, and update them after each step 6 reread.

### 6. Re-measure

Report each CLAUDE.md delta against step 0, and each skill delta against that skill's `size` line from step 1. That number is the feedback the writing model never otherwise receives.

After an edit to rule text or an example, a fresh agent runs step 2 again before the commit. Stop when a reread leads to no edit of rule text or an example. After three rounds, ask the owner. A typo or whitespace fix needs no reread.

## The trap to avoid

Do not restructure and trim in the same pass. Trimming in place lowers the count without changing why it grew, so the next pass starts over. Move the evidence out first, then measure.

## Changing the skill

Put a judgement step in the procedure, not in a rules list. A procedure anchored on a grep can only process what the grep matched, so a rule about what grep cannot see never runs. Reading is a numbered step, not a rule to remember.

`scripts/audit.mjs` has a test harness. Run it after any edit to a check:

```bash
node "$SKILL_DIR/scripts/test.mjs"
```

It audits the paired fixtures in `fixtures/skills/` and `fixtures/claude/` and exits non-zero on a failure, so it also serves as a pre-commit gate.

Every case is two fixtures that differ only in the property under test: one that must trip the rule, one that must not. That pairing is what makes a passing run evidence. A green fixture alone proves nothing, because a check that never fires passes it too, which is why each pair also asserts that both halves were read.

Adding a check means adding a pair. Prove it by breaking the check both ways: remove it and the red half must fall silent, widen it and the green half must go red.
