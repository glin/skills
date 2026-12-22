---
name: idle-compact
description: "Compact this session only if the owner stays away until just before its prompt cache expires. Saves state, then starts a timer that requests Arc compaction when the session is still idle. Use when: compact yourself if I don't respond, compact before the cache expires, compact when idle, /idle-compact, /idle-compact 40m. Needs an Arc window. Not for an immediate compaction, which pre-compact covers, or for keeping the cache warm, which keepalive covers."
argument-hint: "[delay, such as 40m]"
---

# Compact an idle session

A session that waits past its cache lifetime rereads its whole context at the owner's next message. Compaction just before expiry makes that next read small. When the owner returns earlier, the full context stays.

The argument gives the delay. With no argument, use 55 minutes in Claude Code, whose main session caches for one hour. Use 25 minutes in Codex, which caches for 30 minutes. Refuse a delay under 10 minutes, because the idle check below needs a 5-minute margin.

## Check the route

The agent can request its own compaction only through Arc. Never start the timer while a `keepalive` loop runs on this session. When `ARC_WINDOW` or `ARC_SESSION_NONCE` is unset, tell the owner that this session cannot compact itself, and stop. In Claude Code, the owner can type `/compact` on return.

## Steps

1. Run `pre-compact`. Commit or hand off every dirty tracked file, and save every open decision and exact identifier in a durable file.
2. Find this session's transcript. When the pattern matches more than one file, use the newest:
   - Claude Code: `ls ~/.claude/projects/*/$CLAUDE_CODE_SESSION_ID.jsonl`
   - Codex: `ls ~/.codex/sessions/*/*/*/*$CODEX_THREAD_ID*.jsonl`
3. Start the timer as a background command, with literal values and a fresh lowercase UUID:

   ```text
   bash <this skill directory>/scripts/idle-compact.sh DELAY_SECONDS TRANSCRIPT_PATH WINDOW_ID WINDOW_ID:UUID
   ```

   In Claude Code, use the Bash tool with `run_in_background`. In Codex, start it detached with `setsid nohup ... >/dev/null 2>&1 &`. The Codex route is untested, so tell the owner that.
4. End the turn with one line: the time the timer fires, and that it compacts only if the session is still idle then.

The script sleeps, then reads how long ago the transcript last changed. It requests compaction only when the transcript stayed unchanged for the delay minus 5 minutes. The margin covers the closing message the agent writes after it starts the timer. A reply from the owner or a manual `/compact` writes to the transcript, so either one cancels the request.

## When the owner replies first

Stop the timer at the start of that turn: in Claude Code by its task id, in Codex by its process id. The idle check is the backstop when this step is missed.

## When the timer fires

Read the script's JSON output. `skipped` means the session was active, so report nothing more. After `queued`, Arc compacts the idle session at once, usually before you read this output. When a compaction summary comes directly before the timer's notification, write "Arc compacted this session while it was idle." Otherwise, and for any other output, report the `state` by `compaction.md` in the `arc-sessions` skill. Start no new work.
