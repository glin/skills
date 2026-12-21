# Keepalive outside Arc

Use this route for a Claude Code session that no Arc window hosts, such as a raw CLI session or a Remote Control session. Also use it when `arc keepalive` refuses a Claude session. The session wakes itself with `ScheduleWakeup`.

A Codex session that no Arc window hosts has no tick route. Codex cannot wake itself, and `arc keepalive` and `arc send` reach only a live child in an Arc window. Let its cache expire.

## Find the cache lifetime first

A Claude session's own loop only pays on a one-hour cache. Claude Code gives the one-hour cache to the main conversation on a subscription within plan limits. It gives the five-minute cache to a subagent, to an API key, to Bedrock, Vertex and Foundry, to a subscription in usage credits, and to a session that `dispatch` launched with neither `--cache-ttl 1h` nor a caller's `CLAUDE_CODE_PROMPT_CACHE_TTL=1h`. `~/.claude/docs/llm-cost-and-caching.md` owns that list.

Read the lifetime from this session's own transcript before the first tick. [current-transcript.md](../../references/current-transcript.md) finds the file. The latest assistant message with a nonzero `usage.cache_creation` names the tier it wrote: `ephemeral_1h_input_tokens` above zero means the one-hour cache, and `ephemeral_5m_input_tokens` alone means the five-minute cache. On the five-minute cache, do not loop, and tell the owner that the cache is too short to keep warm. A four-minute tick needs 15 requests an hour, so it passes the cost of one rewrite within one to three hours, depending on the model. A 55 minute tick misses the cache every time.

## When a loop pays

Count a tick in model requests. A tick whose only tool call is the wakeup is two requests: the wakeup call, then the closing reply. A tick with one batched check is three requests. One request reads the whole context at the cache read price, and a rewrite writes it at the one-hour write price. The ratio of the two sets the budget:

| Model | Read price over one-hour write price | Ticks of two requests under one rewrite | Ticks of three requests |
| --- | ---: | ---: | ---: |
| Sonnet 5, Opus 5 | 0.05 | 9 | 6 |
| Opus 5.5, Opus 5.6, Sonnet 5.5, Sonnet 5.6 | 0.025 | 19 | 13 |
| Fable 5.1, Fable 5.2 | 0.0125 | 39 | 26 |

Use the 0.05 row when the model is not in the table. At one tick per 55 minutes, six ticks cover 5.5 hours. Run the loop only while the ticks the whole wait needs stay under the row's count for this tick's request count. Past it, let the cache expire. End the session only when no worker reports to it.

## Compact first

When the last request's input was above about 150,000 tokens, ask the owner to run `/compact` before they leave. The keepalive request authorizes that one compaction. Each tick re-reads the whole context, so a small context makes every tick cheap.

## The loop

Use the `ScheduleWakeup` tool. To stop the loop, call it with `stop` true. Set `delaySeconds` to 3300 for a one-hour cache. Each cache read restarts the hour, so 3300 seconds leaves about five minutes. A late wakeup or a slow request uses up that margin. Set `noop` to true when nothing changed, so idle ticks collapse in the owner's view.

The owner sees each wakeup prompt and reason in the session activity. Pass the tick text below as the prompt, verbatim, with only the file path and the end time filled in. Write the reason as one plain sentence. The task list, the worker ids and the internal names stay in the continuation file. A prompt that carries them puts a wall of internal text in the owner's view on every tick.

The end time never exceeds the tick budget above. The longest loop is the row's tick count times the tick length. For example, 19 ticks of 55 minutes end after about 17 hours.

Tick text, with the file path and the end time filled in:

```text
Keepalive tick. Follow <continuation file>. Read new messages. If the owner wrote, reply first in its own message. If the reply needs a lookup, acknowledge the message first and reply after the lookup. Then finish only the calls that leave the work safe, and stop the loop with stop true. Also stop the loop when the work it waits for is complete or when <end time> passed. If no stop condition holds, make at most one batched tool call. That call confirms the branch tip. It reads each Codex worker's completion route once its expected finish time passed. It reads a Claude worker's transcript only when its report is 50 minutes past its expected time. Answer in one line. Then schedule the next tick, with noop true when nothing changed.
```

An owner message ends the loop, and it takes priority over a worker report that arrives in the same tick. Reply to the owner first, in its own message. If the reply needs a lookup, acknowledge the message first and reply after the lookup. Then finish only the calls that leave the work safe, such as a commit of a dirty file. Then stop the loop with `stop` true. Say that the loop is stopping, and confirm that it stopped after the call succeeds. Say that `/keepalive` starts it again. A message that arrives in the middle of a tick gets the same order.

Check every stop condition before you schedule again. A tick that finds a report or a landing does that work, records it in the plan, and checks the stop conditions. Only when no stop condition holds does it schedule the next tick with `noop` false.
