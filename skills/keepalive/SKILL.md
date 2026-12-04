---
name: keepalive
description: "Keep a top-level session's prompt cache warm while it waits hours for workers, an owner, or an outside job, at a bounded cost per tick. Use when: keepalive, keep the cache alive, continue keepalive, wait for the owner, idle for N hours, wake me when a report arrives, /keepalive 3h. Covers a Claude or Codex session in an Arc window through arc keepalive, and a Claude session outside Arc that wakes itself."
---

# Keepalive

A session that waits for hours pays one of two prices. A tick inside the cache lifetime reads the cache. A silent wait past the lifetime rewrites the whole context at the next request. This skill keeps the cache warm while that is cheaper.

The argument gives the end time. `/keepalive 3h` ends three hours from now. With no argument, end after three hours.

Do not keep the cache warm when the next task needs none of the context. End the session instead. The rewrite then never happens, because the next task starts fresh.

## Choose the route

When `ARC_WINDOW` is set, use the Arc route below. Arc sends each tick from the window, so a tick costs one model request and no tool call.

Without `ARC_WINDOW`, read [references/outside-arc.md](references/outside-arc.md). A Claude session there wakes itself with `ScheduleWakeup`. A Codex session there has no tick route.

## Before the loop starts

1. Commit or hand off every dirty tracked file.
2. Write a continuation file with the open work, each worker's id and expected report time, the rules in force, and the recap format for the owner's return. When the owner names a continuation file after the duration, update that file instead. Run `pre-compact` when findings live only in chat.
3. Tell each Claude worker to report by `SendMessage` to this session's name from `ListAgents`, in its brief. The report then arrives as a message and starts a turn.
4. Put every other worker on a waited completion route: run its observation command as a background command, as the `dispatch` skill's Completion routes describe. Its exit then starts a turn. An Arc tick reads nothing, so a worker on the manual route is never noticed.

## The Arc route

Start the loop on this session, or on the session the owner named, and read the reply before the turn ends:

```text
arc keepalive SESSION_ID --until 3h --window $ARC_WINDOW --request-id $ARC_WINDOW:UUID --json
```

Use a fresh UUID for each start. This session's ID is `$CLAUDE_CODE_SESSION_ID` in Claude Code and `$CODEX_THREAD_ID` in Codex.

- `running` or `waiting` means the loop started. `waiting` means Arc waits for the current turn to end. Tell the owner the end time in one line, and end the turn.
- `refused` means no loop started. Tell the owner the `reason`. A Claude session then follows [references/outside-arc.md](references/outside-arc.md). A Codex session lets its cache expire.
- `unknown` means the reply was lost. Retry once with the same request ID in the same window. If the retry is also `unknown`, tell the owner, and start no other loop for that session. Never start a second loop with a new ID while the first outcome is unknown.
- A missing command or capability means the window runs an older Arc. Treat it as `refused`.

Arc computes the interval, the spending limit and the cache lifetime itself, and it refuses a cache that does not pay. Do not compact before an Arc loop: a session that just compacted has no warm cache, and the start refuses.

While the loop runs:

- The owner's input in the panel ends the loop. When the owner then asks to continue, start the loop again with a fresh request ID. A worker report or an agent message does not end the loop.
- When the awaited work is complete, stop the loop: `arc keepalive SESSION_ID --stop --window $ARC_WINDOW --request-id $ARC_WINDOW:UUID --json`.
- Read `arc keepalive SESSION_ID --status --window $ARC_WINDOW --json` when you need the reason a loop ended. Its `stopReason` and `reason` fields say why.

## Related

- `coordinate` owns the worker assignments that this loop waits for.
- The "Waits and the cache lifetime" section of [owner-brief.md](../references/owner-brief.md) owns the worker-side rules.
- `~/.claude/docs/llm-cost-and-caching.md` owns the prices and lifetimes this skill uses.
- [Codex on OpenAI](../references/model-providers.md#codex-on-openai) documents the 30-minute Codex cache that Arc keeps warm.
