# Why the repository audit rules exist

This file explains the decisions behind the audit procedure and its inspection rubric.
It supports changes to the audit procedure rather than adding work to every audit.

## Contents

- Changing a rule
- Historical backfill
- Required reading by task
- Approved additions from the Arc audit comparison
- Focused architecture critique
- Speed of routine checks

## Changing a rule

Before changing a rule, read the entry that explains its purpose.
Record the failure it prevents, the evidence behind the change, and the boundary that keeps it proportionate.
Link the relevant commit or retained decision.
When history supplies no original explanation, label the rationale as reconstructed rather than inventing an incident.

## Historical backfill

The skill's history contains its initial addition and a later discoverability addition.
Their commit messages name the changes but do not describe the incidents or discussions that prompted them.
The entries below reconstruct the rationale from those committed rules.
They do not claim to recover the author's original reasoning.

### Initial procedure and boundaries

Source: `384d54f705ff2afd280ba08fe50b660a5e9aea0b`, added on 2026-09-14.
Rationale status: reconstructed from the initial committed procedure and rubric.

| Rule family | Failure it prevents | Boundary |
| --- | --- | --- |
| Read-only scope, working-tree baseline, and explicit publication authority | An audit changes or publishes work that the author only asked it to inspect. | Implementation requires its own authority. |
| Product requirements and source-specific behavior | A generic cleanup removes a distinction the product needs. | Similar code alone does not justify a shared abstraction. |
| Ground truth and measured baseline | Recommendations rest on stale docs, an unfamiliar tool, or a failure caused by the checkout. | Separate product defects from environment and harness failures. |
| Complete inventories for classification audits | A sample is presented as coverage of every test or component. | A focused audit can stay focused when it states its scope. |
| Independent lanes and parent verification | Delegated claims reach the report without anyone confirming the cited failure. | Delegate only when authorized and useful. |
| Evidence, priority, and smallest treatment | File size or aesthetic preference becomes an urgent finding. | Priority follows concrete harm. |
| Dependency order and incremental changes | A broad rewrite changes behavior before its verification and shared contracts are trustworthy. | File moves and behavior changes remain separately reviewable. |
| Measured prototypes and preserved test coverage | Faster tests stop exercising a failure that the existing suite catches. | Compare equivalent behavior at the same boundary. |
| Promotion to types, guards, and canonical sources | A recurring failure produces more instructions while the underlying duplication survives. | Keep prose for requirements that stronger mechanisms cannot carry. |
| Explicit deliverables and strengths | The author receives a list of defects without confidence, sequence, or guidance on what to preserve. | A structural diagram is useful only when evidence justifies structural change. |

### Initial inspection lanes

Source: the rubric introduced by `384d54f705ff2afd280ba08fe50b660a5e9aea0b`.
Rationale status: reconstructed from the failures each lane explicitly asks an auditor to inspect.

| Lane | Why the auditor checks it | Limit |
| --- | --- | --- |
| Verification integrity | A green result can omit the relevant artifact, nested file, or assertion. | Establish what ran before interpreting its result. |
| Development tooling | Builds, lint, types, tests, packaging, and CI can disagree about supported source and runtime behavior. | Recommend a tool change only for an evidenced gap. |
| State, input, and recovery | Valid ordinary input can still fail after interruption, replacement, concurrency, or restart. | Preserve deliberate product limits and report their cost. |
| Architecture and ownership | Named boundaries can remain absent from imports and physical ownership. | A folder needs an ownership or isolation benefit. |
| Duplication and drift | Independent copies of one contract acquire different behavior. | Similar mechanics with different policies do not require one implementation. |
| Parallel agent work | Shared files, indexes, fixtures, ports, or build outputs let independent workers interfere. | Assign ownership around actual mutable resources. |
| Test suite | Repeated setup and leaked state add cost or flakiness without adding coverage. | Test count alone establishes neither waste nor missing coverage. |
| Instructions and documentation | Stale references and duplicated guidance send later agents to the wrong place. | Keep operational routing separate from subsystem explanations. |

### Team discoverability

Source: `1575651f469ab81326c2ddb16a4027c18708908e`, added on 2026-10-07.
Rationale status: reconstructed from the added task-based review.

Accurate documents can still leave a new teammate unable to complete a common task.
This lane asks a reader to perform repository-specific jobs using only the available documentation.
It exposes necessary knowledge that exists only in one person's notes or conversation.

The existing documentation lane checks accuracy and duplication.
Discoverability checks whether those documents actually answer the reader's questions.
It does not require another instruction file or Arc's document arrangement.
Process and ownership changes remain proposals for the repository owner.

## Required reading by task

The owner approved this check in session `01a28141-4555-7e31-915b-7dd1d6c4ed0c`. The spelling trials used the same task and source with different reading instructions, directories and run order. Agents read the system guide in both blanket-rule trials and skipped it in both conditional trials. Agents found the affected guides for a shared contract under both rules.

A current guide can still be irrelevant to a particular edit. Trace only tasks the repository supports. A standalone tool can lack a shared contract. Keep checks that protect every file. The audit itself still needs the architecture guide. Use existing evidence and identify any assumptions about actual reading.

## Approved additions from the Arc audit comparison

Source: the owner's approval in Codex session `01a1bcfe-d97a-7423-8230-46cae99cb411` on 2026-11-08.
The owner requested the two narrow checks, an instruction-file audit, and this historical rationale backfill.
Opus and Astra independently identified these checks as useful additions before approval.

### Reused verification evidence

A repository can accept yesterday's passing result after today's code changes.
It can also dismiss a new failure because an older run failed in the same file for another reason.
The auditor checks whether the normal workflow ties reused results to tested code and relevant setup.
Claims of existing failures require the matching error on the comparison revision.

Running the audit's own tests on the correct code is already part of establishing its baseline.
This added check assesses the repository's protection against reusing stale or unrelated evidence.
A CI requirement for a pass on the current commit can satisfy it.
It does not prescribe report hashes, custom acceptance scripts, or Arc's approval machinery.

### Saved results after rule changes

A fixed calculation can produce correct new results while old saved results retain the previous answer.
Both answers can have the same valid format, so format validation does not establish compatibility.
The auditor checks whether saved calculations and parsed facts rebuild or become invalid after incompatible rule changes.

This extends recovery checks to a change in meaning without a change in stored shape.
A version check, targeted rebuild, or complete rebuild can satisfy it.
A repository without reusable derived results has no work to do for this check.

### Keeping the additions narrow

The comparison also considered separate rules for documentation ownership and the limits of documentation inventory tests.
The existing reading-guide, documentation-accuracy, and guard checks already cover those duties.
They do not justify another inspection lane.

## Focused architecture critique

Source: the owner's approval in Codex session `01a27125-3048-7c80-acbb-80602838c201`. The owner asked whether architecture critique generalizes and which problems especially affect agents.

A broad audit can bury an architecture question under unrelated inventories and verification. Tracing changes exposes ownership, state, and consumer consequences that a diagram alone can miss. A plausible task supplies that trace when history is insufficient. The existing rubric supplies priorities, evidence rules, and planning checks.

Stale test results and cross-file reads from different states can support false findings. Matching results to the inspected code and setup limits that risk. Rechecking working-tree files keeps cross-file claims tied to one state. Shared coordination costs do not establish extra agent risk without a constraint that affects agents.

Chat findings answer a critique without imposing a plan or code changes. An explicit plan or implementation request reaches the existing workflow for that work. Preserving useful boundaries and weighing the case for the current shape keeps recommendations proportionate. Observable checks and stop conditions limit the cost of an experiment.

## Speed of routine checks

Source: the owner's request in Claude Code session `f70e99e2-97ef-40a8-8931-3634f245d860` on 2026-12-21. The owner asked the audit to check whether linting, formatting and tests take a long time, and whether modern tools can replace them.

A full audit of a large repository reported no speed findings. It recorded the total CI time and never timed the checks separately. One test package ran almost serially and took the whole backend test time. A formatter with a much faster replacement was found only through separate work.

Agents run these checks many times in one task, so a slow check costs more than its share of CI. Wasted work comes first because a new tool does not fix serial tests. The trial on the repository's own files keeps the rubric's rule against choosing a tool for its reputation. A faster linter that misses errors is a loss of coverage.

The timing applies to full audits and to requests about tooling, tests or speed. A documentation or discoverability review does not need it. A check that finishes in a few seconds needs no search for a replacement. Trials run in a temporary copy because the audit is read-only.
