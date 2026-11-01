---
name: consult
description: "Hand off a hard problem to multiple independent agents using different models in parallel, synthesize their answers, and run a falsification round on any design proposal before it is built. Use when: stuck on a hard problem, no obvious solution, want multi-model perspectives, consult panel, brainstorm with models, second opinion on tricky design, want a proposal attacked before committing to it. Saves context tokens by running consultations in isolated subagents."
argument-hint: "[models...] e.g. 'opus sol gemini' or blank for the shared model defaults"
---

# Multi-Agent Consult

Send one problem to independent subagents on different models in parallel, then synthesize their answers. The agent dispatches and waits, so the author never copies a prompt or response between chat windows.

Read [../references/owner-brief.md](../references/owner-brief.md) before preparing any worker prompt. Apply it to initial briefs, review rounds, refreshed briefs, and native or dispatched consultation and falsification rounds.

## When not to use

- A simple question with one clear answer. Answer it directly.
- A task that needs shared state or sequential reasoning across agents.
- Code review of a change. Use `review` instead.

## Procedure

### 1. Clarify the Problem

Before launching subagents, make sure the problem statement is self-contained. Each subagent starts with zero conversation context, so the prompt must include everything needed to reason about the problem.

Use the author's stated problem, options, exclusions, and model choices. Do not ask the author to confirm choices already settled in the request or conversation.

Ask only about missing information that changes the problem, scope, or authority to proceed. Resolve routine prompt details from the available context.

A measured claim in the brief carries the two measurements behind it. A brief that says a prediction was falsified must give the predicted value, the observed value, and the timestamps of both. Every model reasons from that claim, so a wrong one buys the same wrong answer as many times as there are panel members, and the error hides in the agreement between them.

Include the candidate options and exclusions in the brief. Use the model defaults in step 2 when the author specifies none.

### 2. Parse Model Arguments

Read [../references/model-providers.md](../references/model-providers.md) before selecting models or launching the panel. Its provider restrictions govern native overrides and fresh CLI sessions.

Take the model shorthands, and the way to pass a model to the subagent tool, from [../references/models.md](../references/models.md). Never assume a version. `review` shares that file. Run one subagent per requested model, in parallel. With no models named, use the blank-argument default from that table.

When native tools cannot reach the requested model, read [references/dispatch-route.md](references/dispatch-route.md) before launching that member. Apply the ownership rule in [dispatch's The words section](../dispatch/SKILL.md#the-words) to that member.

### 3. Construct the Consult Prompt

Write one self-contained prompt for the panel. One member gets the frame-attacker variant below. Include:

- **Problem statement**: what is being asked, stated precisely.
- **Context, and the repository itself**: Give the source, not only your summary. Quote your conclusions, but list the entry-point files as absolute paths. Require every claim the answer rests on to be checked against the code. The deciding fact is usually the one the summary dropped, such as an invariant in a comment, an existing helper, or a wiring detail.
- **What's been tried**: For each dead end, give what you varied, what you held fixed, and the constraint its failure established, not only the verdict. The explanation attached to a dead end is a separate claim from the observation and can be wrong on its own. A wrong one quietly forbids every later idea that shares the innocent variable.
- **What you want back**: a concrete deliverable, such as a diagnosis, a design, candidates with tradeoffs, pseudocode, or a direct answer.
- **Scope limits**: A consult is almost always read-only. Tell the subagent explicitly: "Do not edit files. Return your analysis as text."

When interface shape or ownership is uncertain, request a minimal caller example before proposed types and signatures. Compare runnable alternatives only when a specific unresolved question requires execution. Keep sketches in the report unless the author authorizes file changes.

**When the consult cannot reach the source**, as with an external web chat, mark each claim in the prompt as measured or reasoned, with its file:line. Tell it that a wrong premise in the requirement list is the most valuable thing it can report. Treat its silence about source-level constraints as unknown, not as clearance, and say so in the synthesis. Check its premises against the code before anything is built on them.

Each subagent must reason independently. Never tell one which other models are asked or what answer is expected.

**The frame-attacker.** On a design or a stuck problem, as opposed to a lookup, give one member a different brief. It derives the requirement and invariant list independently from the source and the product's own behaviour. It then answers which stated requirement could move, and what the list is missing. Tell it outright that breaking the question's frame is the most valuable thing it can return. The rest answer inside the frame. A question can carry the losing assumption, and a panel answering wholly within it will agree its way into the wrong design. Divergence here is signal, not noise.

Deduplicate candidate options before dispatching. Collapse two functionally equivalent labeled options, such as "F = A". Redundant options waste panel attention and clutter the synthesis.

### 4. Launch Consult Subagents

Start one subagent per requested model, each with a distinct description such as "Consult (`opus`)". Pass the model as step 2 describes, and omit it for the current model. When the consult is purely read-only research, use a read-only research agent if the harness has one. Otherwise use the default agent. Launch them all in one tool-call block so they run in parallel. Never ask the author to relay anything. Wait for every subagent before synthesizing.

### 5. Synthesize Results

After all subagents return, present a synthesis to the author. Do not dump the raw responses. The synthesis holds:

**Convergence summary** (1-3 sentences): where the models agree. Convergence across independent models is a strong signal.

If the prompt defined a labeled option set (A/B/C), briefly restate each label's meaning. The author did not see the prompt and cannot map labels back to options.

**Divergence table**: where they disagree, and on what.

| Aspect | Opus | Sol | Gemini |
|--------|------|-----|--------|
| Recommended approach | A | B | A |

**Notable unique insights**: findings only one model raised that are worth surfacing, with attribution.

**What the frame-attacker moved**: which stated requirement it says can give, and what it found missing. This does not fit the divergence table and is lost if you force it in. If it endorses the frame, report that too, as a weak all-clear and not a null result.

**Your read**: a short take from the main session on which direction looks strongest and why, or which questions remain open. Disagree with the panel when you have reason to.

Continue the author's authorized task after synthesis. Run step 6 before building a design proposal. A consultation-only request ends with the synthesis.

Ask the author only when a remaining decision changes the outcome or requires additional authority. Do not present a routine next-step menu when the request already supplies the next action.

### 6. The Falsification Round (design consults)

A proposal that has not survived a kill attempt is a hypothesis, not a recommendation. Before adopting the panel's leading proposal, dispatch a fresh consult, with fresh context and repo access, whose only brief is to kill it:

- Name every consumer of every value the proposal changes, and show each one was checked. "Downstream reads were checked" is the sentence that hides the one that was not.
- Hunt the invariant that breaks it, in the code and in the product's behaviour.
- State in the prompt that a bare "looks good" is a failed consult. The value is in what it breaks.

When a proposal dies, extract the invariant that killed it and add it to the prompt's constraint ledger. The kill is design input: the next round starts from the updated ledger rather than from scratch. Two or three rounds of propose, falsify, revise beat any single answer, including one from a stronger model.

**A revised proposal is a new proposal.** The round that killed its predecessor does not cover it. Attacking version N and then building version N+1 is how an endorsed design reaches production unexamined.

The loop costs real tokens and wall time. Spend it where a wrong design ships expensively. A lookup does not need it.

### 7. Context Management

Subagent responses can be large. Never re-quote them in later turns. Refer to specific points by model name and topic. When a follow-up needs a full response, run a new targeted consult instead of carrying the original text forward.

### 8. Spot-Check the Panel

Models make systematic errors, most often when the prompt subtly leads them. Before treating a convergent recommendation as truth:

- When the panel cites specific code, line numbers, function names, or library APIs, check at least one citation against the actual file or docs. Hallucinated specifics are the most common multi-model failure.
- When all models agree on something surprising, ask whether the prompt framed the answer. Convergence on a leading question is noise, not signal.
