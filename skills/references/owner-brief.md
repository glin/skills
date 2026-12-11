# Owner requirements in worker briefs

Every implementer, reviewer, consultant, and falsification worker receives the owner's relevant messages and their source references. Include later corrections and restrictions. Copy exact excerpts when their wording defines scope. Label summaries as summaries and keep the source available.

Separate owner requirements, explicitly approved agent proposals, and unapproved agent inferences. Quote the owner's approval and identify the proposal it approves. A plan or reviewer suggestion alone grants no authority.

Name the authorized outcome, exclusions, repository baseline, owned paths, checks, return path, and limits. Preserve these requirements when refreshing or narrowing a brief.

Tell implementers to apply style guides and writing rules only to text the task asks them to edit or write. Tell implementers to correct nearby text the change makes false, and to report other clear problems in nearby related text as findings. Tell reviewers to flag rewording outside the task's scope unless the change made the original text false.

State in every brief whether the worker may start child agents. A Read-only retrieval worker never may, and its brief carries delegate's verbatim limits. A worker that may start them routes them through the `delegate` skill's Read-only retrieval, on the cheapest capable tier below its own under [model-providers.md](model-providers.md). Give each child a tool-call limit and a word limit for its report. When no cheaper tier exists, or the runtime cannot set a child's model, the brief allows no child agents. A brief that says neither lets the worker start children on its own model.

Carry requested model, reasoning effort, provider, and speed into every refreshed brief and launch. Apply [service-tier transport rules](model-providers.md#service-tier) when choosing native or dispatched workers.

When a brief tells a worker how to launch a session or run a tool, write the full command line. Use only flags that the installed tool's `--help` lists. A flag copied from a sibling tool, such as `arc start claude --agent-run` given to `dispatch.py`, stops the worker until the owner answers.

For a waited dispatch, the brief keeps launch and observation separate. Launch in the foreground with `--arc-dispatch --log PATH` and explicit model and effort. Background the printed observation command for your shell with `--wait-launch LAUNCH_ID`. Carry `--read-only` for a review and preserve `ARC_BIN` and `ARC_HOME` across both commands. A pending native identity or observation deadline never authorizes another launch.

Before proposing or adding a visible control, dialog, panel, or interaction, compare it with the owner's request. Reviewers perform the same comparison for every added surface. If an inferred requirement needs an unauthorized visible addition, pause that addition and request approval. If the owner has neither decided nor delegated a layout or interaction choice, show the owner a screenshot or mockup. Get the owner's decision before building it. Continue independent approved work.

## Session labels and links

For Arc launches, determine the session's role from its job, not its model, launch transport, or reader or agent ownership.
Start internal implementers, reviewers, verifiers, consultants and falsification workers without labels unless the author explicitly requests worker labels.
Apply this default to native workers and dispatched workflow workers.
Inherit the launching session's current labels for author-requested independent sessions and coordinators the author intends to follow.
Use another set when the author specifies one.
Read parent labels before launch only when inheritance applies.
Confirm requested or inherited labels on the new session afterward through the scoped Arc CLI.
Use the installed `arc-sessions` skill for window selection, label changes and delivery outcomes.
Add only requested or applicable inherited labels without removing unrelated labels unless the author requests an exact replacement.
Leave existing sessions unchanged.
Keep labels separate from the session name and reader or agent ownership.
Preserve agent-run classification, parent/child links and launch transport.
Report launched sessions with named Arc session links when their destinations are verified in the invoking window.
Follow the installed skill's link syntax and identity checks.
Otherwise report the name, complete session ID and scope limitation as plain text.
Use the complete raw session ID from accepted launch metadata or scoped listing, without a provider prefix.
If Arc cannot confirm or save labels, keep the existing worker.
Record the pending metadata and report the limitation alongside the verified link or plain-text session identity.

## Coordinator placement

A coordinator runs in the invoking session, or in a reader-owned session that `dispatch` starts with `--owned`. It never runs as a subagent. A coordinator often waits on workers for more than 5 minutes between requests, and a Claude subagent's cache lasts 5 minutes. Each return after a longer gap rebuilds the whole context at the write price. A request such as "launch an agent to run this plan" therefore asks for a reader-owned dispatch, never a subagent. No hookless check lets a subagent detect that it is one, so each coordinator workflow applies this rule at its first step.

A reader-owned session keeps the provider's default cache lifetime, which is 1 hour on a subscription. `dispatch.py` sets 5 minutes only for workflow workers, and Arc sets it only for the sessions it files under Run by agents. One gap of 5 to 60 minutes pays for the higher 1 hour write price. Start the coordinator in one of two ways:

- In a ready Arc window, launch with `--owned` and without `--add-dir`, `--log` or `--cache-ttl`. The owner continues the session in Arc's prompt box. When no Arc window is ready, the same launch starts through `arc run` and keeps the provider default.
- In a terminal window, add `--attach --cache-ttl 1h`. `--attach` keeps `--add-dir` and `--log`. `--cache-ttl 1h` sets 1 hour whatever the billing mode.

```
python3 "$SKILLS_DIR/dispatch/dispatch.py" --runner claude --owned --arc-dispatch --model claude-opus-5-5 --effort high \
  --name <name> --cwd <checkout> --prompt <brief>
python3 "$SKILLS_DIR/dispatch/dispatch.py" --runner claude --attach --cache-ttl 1h --arc-dispatch --model claude-opus-5-5 --effort high \
  --name <name> --cwd <checkout> --prompt <brief> --add-dir <plan directory> --log <run folder>/coordinator.log
```

If `dispatch.py` confirms that an unsupported transport or option prevented a reader-owned launch, follow its documented relaunch instructions. Confirm that no worker started and use a route the owner has authorized. Stop and report a permission or policy refusal. Never drop `--owned`, because the session then runs under Run by agents with the 5 minute cache. The invoking session reports the launch record. The owner follows the coordinator in Arc or in its window.

## Waits and the cache lifetime

A Claude subagent's prompt cache lasts 5 minutes by default, and so does a Claude session that `dispatch` starts through `arc run` without `--cache-ttl 1h`. A request after a longer gap rebuilds the whole context at the cache write price. That write costs 12.5 to 50 times the read price, depending on the model. Current Codex models such as GPT-6.1 Sol cache for a documented 30 minutes, and older models differ. The full price table and the lifetime controls are in `~/.claude/docs/llm-cost-and-caching.md`.

Before returning, each worker reports whether each background job it started has stopped. A continuing job needs an accepting owner before the worker returns. If the brief expects a job to outlive the worker, it can record the coordinator's acceptance in advance. The worker records the accepting owner's name and the job's PID, purpose, and stop condition.

Tell every worker that waits for a build, a test run or a measurement which of these rules it follows:

- A worker whose result is a file starts the long job in the background and returns. Use this only when the host notifies the coordinator on exit and the job outlives the worker. The coordinator then launches a fresh worker to read the result.
- A worker that must wait in its own context ends each wait in under 270 seconds. Its next model request reads the cache and resets the timer, at a small fraction of a rebuild. The 5 minutes run from request to request, so the wait leaves room for the model's own time. The coordinator's rule against polling does not bind this worker, because it cannot return before its result exists.
- A worker whose wait is one blocking call longer than 270 seconds, with no background form, runs as a dispatched Claude session, not a subagent. Pass `--cache-ttl 1h` to `dispatch.py`. One gap of 5 to 60 minutes pays for the higher write price.

Before launch, decide whether you will message this worker again after its cache lifetime. Owner replies and review rounds often take longer. If you will, plan a fresh worker with a short brief for the follow-up. Or dispatch it with `--cache-ttl 1h`, as for a long blocking wait. Before you message a worker idle past its cache lifetime, price the resume. Compare it with a fresh worker and with doing the work yourself, and take the cheapest route.

A native Codex worker sends no progress message to its parent. Its final answer carries its result. Each message returns the coordinator's `wait_agent` call and costs one coordinator request. A worker that is blocked sends one message that names the blocker, and nothing else.

A top-level session that waits hours for its workers follows the `keepalive` skill to decide whether to tick, and a subagent never ticks. A coordinator cannot keep a worker's cache alive from outside. A worker blocked inside a tool call reads no message until that call returns. A coordinator also cannot change its own subagents' cache lifetime. Claude Code reads `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL` from its own process environment, and a shell command cannot change its parent's environment. The `subagentPromptCacheTtl` setting lives in a settings file that every session on the machine shares.

## Measured acceptance

When a brief asks for an acceptance rule that is frozen before candidate results, the worker does these steps before the freeze commit:

- Pilot every gated metric on the baseline, with enough launches to estimate its noise. A bound must be wider than that noise, or the metric is reported and not gated.
- Prove that each scenario runs the workload the change touches, with a log line or a counter. Show it for the baseline path and for the candidate's new path.
- List each required scenario with its trigger, the work it runs and its evidence path. A scenario with no evidence blocks acceptance unless the owner changes the scope.
- Record every load that moves a gated metric in each launch, including test runs from other sessions. Reject a launch whose load exceeds the protocol's limit.
- Retry a launch whose instrument failed, as for a machine failure. It never counts against either arm.

When the measurement will run for more than an hour, the coordinator launches a read-only reviewer to check the protocol against this list. The freeze commit waits for that check.

## Owner questions

Open an owner question with `Choose`, `Approve or reject`, or `Permit`. State what changes on screen or in a number and how it affects the owner's work. Explain the risk or side effect. Name the mechanism and its internal names in a separate sentence. End with the recommended answer in one word. A choice where one option plainly loses is not a question. The worker applies the owner's recorded rules, makes the choice, and records it as a decision with its reason. Every brief that can produce an owner question carries this section by reference.

