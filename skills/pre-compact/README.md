# Why pre-compact works the way it does

A replay test measured what survives a compaction. It cut real agent sessions just before a compaction, at 195k to 267k tokens on Claude and about 250k on Codex. It then applied one method and asked 24 fixed questions about the earlier work. One grader scored every method without seeing its name. The score is the share of the questions answered, with half credit for a vague answer.

[SKILL.md](SKILL.md) owns the procedure. This file explains the reasons and repeats no rule.

## Results

After each compaction in this table, the agent could use its tools to look things up before it answered. The prompt did not mention a saved file. The first row is the control: the uncut session, with tools forbidden.

| Method | Claude Opus 5.5 | Codex GPT-6.2 Sol |
| --- | ---: | ---: |
| No compaction | 1.00 (3 runs) | 0.97 (2 runs) |
| Plain compaction | 0.85 (6 runs) | 0.98 (4 runs) |
| `pre-compact`, then compaction | 0.99 (3 runs) | 0.97 (4 runs) |
| `pre-compact` with the resume block repeated in the last reply | 0.91 (6 runs) | 0.90 (4 runs) |

The gap between plain compaction and `pre-compact` is on Claude only. On Codex the two methods tie.

## Why the skill saves state in files

- A saved file makes a Claude session look things up. The summary names the file, and all three replayed sessions looked things up. After a plain compaction, no session did.
- In real use the effect is weaker. Agents opened their saved file within ten tool calls in 110 of 216 self-requested compactions.
- Plain compaction keeps rules, exact values and open work well. With tools forbidden, it lost about half of the reasons behind decisions.
- A saved file helps only when the agent reads it. With tools forbidden, `pre-compact` without a read of the file scored 0.75, and plain compaction scored 0.83. The summary after `pre-compact` is shorter, because it points at the file.
- Instructions held only in the summary fade across compactions. In two real chains of 91 and 57 summaries, 47 of 48 user instructions survived one compaction, and 30 survived eight. Step 2 keeps standing facts in one short file for this reason.

## Why Codex needs it less

- On Codex, a plain compaction matched `pre-compact`. After the compaction, the agent searched its own session log 7 to 14 times. That log holds everything said in the chat.
- Claude made no lookups after a plain compaction, and Codex made many. The model, the summary size and the compaction method also differ, so the lookups are not a proven cause.
- With tools forbidden, the last reply before a Codex compaction decides how much survives. The score was 0.43 after the reply "ok", and 0.83 with a saved file read again. That thread had already answered the same questions once, which favors the second number.
- The Codex `compact_prompt` configuration key changed nothing. A marker word in it never reached the context after a compaction.

## Rejected changes

- **Repeat the resume block in the last reply.** Recall without lookups rose, but fewer sessions looked anything up. The total score fell, as the table shows.
- **Add a fixed list of what to keep to every compaction, through a hook.** It raised plain compaction from 0.83 to 0.91 with tools forbidden. It competes with the narrow brief of a subagent, and it gives sessions outside coding the wrong priorities. The questions also favored it, because the list named the same kinds of facts.

## Limits

- Each tool had two or three sessions, all from plan-driven repository work. The Claude gap of 0.99 against 0.85 rests on three runs.
- The questions measure recall. No test measured whether the next task succeeded.
- No recall test used an automatic compaction.
- Measure again when a Claude Code or Codex release changes compaction.
