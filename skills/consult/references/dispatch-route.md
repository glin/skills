# Dispatch route for a consult member

Follow the fresh CLI route in [model-providers.md](../../references/model-providers.md). Select the matching Claude or Codex runner, and record the actual model and provider. Consultation members are workflow workers even when the author names their models. Apply the ownership rule in [dispatch's The words section](../../dispatch/SKILL.md#the-words). Keep the consult's prompt and result contract.

Launch in the foreground with `--read-only --arc-dispatch --log PATH` and an explicit model and effort. A deep run outlives a foreground shell timeout. For waited completion, run the printed observation command with `--wait-launch LAUNCH_ID --read-only` as a separate background host command. Keep that launch ID through pending native identity and observation deadlines. Never add a trailing `&` inside a host command that already runs in the background, because it detaches the waiter from its completion notice.

## Codex CLI launches

- Never pipe a large diff or file through stdin. Name a commit or file paths. The read-only sandbox lets Codex read them, and their surrounding context, itself.
- Demand a strict deliverable format, such as ranked findings with file:line and a concrete failure scenario.
- Keep skill trigger phrases out of the prompt. Codex matches skills on their description line and can follow one instead of doing the job. Say what you want done, never what the job is called. Tell it to load no skill file.
- Check the result file for the requested deliverable, not only the exit code. A run that did no work still exits 0.
- Calibration: one deep code review is roughly 200k tokens and 25 minutes. Right for a risky-feature gate or a genuinely hard design question; wrong for routine checks.
