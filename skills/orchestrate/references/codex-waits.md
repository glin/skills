# Codex waits

Read this when the coordinator runs on Codex, before its first wait on a worker or a background command.

`features.multi_agent_v2.min_wait_timeout_ms` in `~/.codex/config.toml` sets the length of the `wait_agent` call, with `default_wait_timeout_ms` and `max_wait_timeout_ms` at least as large. A coordinator that sees a timeout return after about a minute runs without the floor, and names that gap in its final report. A progress message gets another `wait_agent` call with no commentary. A blocker message gets a decision. A timeout means the floor passed. Read the worker's state once, and wait again while the worker is inside its budget. A Codex coordinator waits on a background command inside one `exec` code cell, as [Codex parents](../../dispatch/SKILL.md#codex-parents) shows. The cell loops `write_stdin` at a 300000 ms yield until the command exits. If the cell returns first, the coordinator calls `wait` on that cell at a 1500000 ms yield.
