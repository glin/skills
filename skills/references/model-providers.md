# Model providers and execution

This reference owns provider rules for native children and fresh CLI sessions. [models.md](models.md) owns model shorthands. Each workflow retains its roles, authorization, review limits, and spend limits.

## Before selecting a transport

Read the active runtime's model and provider metadata. A model name alone does not establish its billing provider or availability. Read only needed configuration fields. Never print credentials. Prefer the runtime's effective settings over a configuration default when profiles or command overrides apply.

Check the native tool's model and effort parameters and the runner's catalog when available. Catalog presence does not prove a completed child task. Preserve an explicit requested model and provider. Stop when that combination is unavailable. Never substitute another model or provider.

## Native children

Use native children when the harness supports the requested combination and the workflow permits that transport. Omit model overrides for the current model. Use explicit overrides only when the provider and tool support them. Match the selected model to the workflow's role.

A full-history fork inherits the parent's model and effort when the tool requires inheritance. Never attach overrides to that fork. Use a supported isolated-context mode when an authorized task requires another model. Give it the complete bounded brief.

For Claude Code, select the role's supported model name or ID. Resolve its current build and alias rules through [models.md](models.md).

### Codex on OpenAI

The stock `codex debug models` catalog in Codex 0.170.0 lists both `gpt-6.2-sol` and `gpt-6.2-astra`. Both use `multi_agent_version: v2` and list `low`, `medium`, `high`, `xhigh`, `max`, and `ultra` effort.

On the `openai` provider, both models completed a `collaboration.spawn_agent` task with `fork_turns: "none"` and `low` effort. Each returned `2 + 2 = 4`.

OpenAI documents a 30-minute cache for both models. [GPT-6.2 Sol model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-sol), [GPT-6.2 Astra model documentation](https://developers.openai.com/api/docs/models/gpt-6.2-astra).

The catalog in Codex 0.177.1 lists `gpt-6.3-astra` with `multi_agent_version: v2` and only the `priority` speed. Its efforts are `low`, `medium`, `high`, `xhigh`, `max`, `ultra`, and `persistent`. Bedrock does not offer `persistent`.

On the `openai` provider, `gpt-6.3-astra` completed a `spawn_agent` task with `fork_turns: "none"` and `low` effort. OpenAI documents a 30-minute cache for it. [GPT-6.3 Astra model documentation](https://developers.openai.com/api/docs/models/gpt-6.3-astra).

Check the catalog before you request an effort. `arc run codex` reads the model list that Codex saved in `models_cache.json`, in the Codex home of the launch. It refuses an effort that the list does not give a model it names, such as `persistent` for `gpt-6.2-astra` or `ultra` for `gpt-6-luna`. It reads the list only when `config.toml` sets no top-level `model_catalog_json` and the provider is absent or `openai`. It refuses `persistent` under the `amazon-bedrock` and `amazon-bedrock-runtime` providers, with or without a configured catalog, and does not read the saved list there. The saved list can be older than the installed Codex, so run Codex once to refresh it after an update. `arc run` launches as asked when the list is missing, does not name the model, or gives the model no effort list.

Codex itself does not refuse an effort that the model does not offer. With a refreshed model list it turns `ultra` and `persistent` into the model's default effort, and turns a ranked effort into the highest offered effort that is not above the request. It reports success each time.

## Service tier

Preserve requested speed independently from model, reasoning effort, and provider. A workflow's model tiers describe model capability, not service speed. Never select speed from a worker's role. Omission inherits effective defaults. Reasoning effort `ultra` does not select speed `ultrafast`.

Check the active native tool's parameters before selecting transport. Native tools without a service-tier parameter cannot set speed explicitly. Use inherited effective speed only when verified runtime evidence satisfies the explicit request. A global Fast configuration does not change an existing Standard parent's native children. When native inheritance cannot satisfy the request, use the authorized supported dispatch route or report refusal without substitution.

Read [dispatch's service-tier flag](../dispatch/SKILL.md#codex-service-tier) for the supported launch values. Arc owns runtime capability and accepted-tier checks. Preserve the requested tier after refusal, and never retry at another speed or model. Keep the workflow's permissions, ownership, completion route, and spend limits.

## Codex on Amazon Bedrock

Omit `model` and `reasoning_effort` from native child spawns. The child inherits the configured provider-qualified model. Tier preferences do not authorize an unsupported override.

Before spawning, inspect the active model with:

```text
codex debug models
```

The model's `multi_agent_version` selects the native tools. Version `v2` exposes `collaboration.*` tools. Version `v1` exposes `multi_agent_v1.*` tools, whose wait requires `targets`. An enabled `features.multi_agent_v2` overrides the catalog. A resumed or forked session keeps its saved version, and a history without one falls back to `v1`. Use the tools that the session exposes.

Codex 0.163.0 and 0.165.0 completed native delegation on `openai.gpt-6.1-sol` (`v2`) with the stock catalog. Codex 0.165.0 completed it on `openai.gpt-5.6-luna` (`v1`).

Do not add a `model_catalog_json` override or enable `features.multi_agent_v2` to force a version. A catalog override freezes the model metadata and base instructions until someone removes it.

Codex 0.148.0-alpha.9 sent `v2` messages that Bedrock rejected with this provider error:

```text
Invalid 'input': value did not match any expected variant
```

If this error appears, stop native delegation. Report the Codex CLI version, the model, and its `multi_agent_version`. Do not retry. Do not change configuration without the author's authorization. A fresh CLI session can still run the task, as the next section describes.

Complete one minimal child task before a large fan-out on a newly claimed model/provider combination. If it fails, diagnose the first error. Do not retry alternate names. Record the provider, exact model, CLI/catalog identity, and completed result. Availability and this check are execution preconditions, not claims established by reading this reference.

## Fresh CLI sessions

Use the workflow's dispatch transport for a requested model the native tool cannot reach. A fresh session does not inherit native child restrictions. It still requires provider availability, a bounded prompt, and the workflow's supported return path. An immutable review uses its required read-only transport.

Use [../dispatch/SKILL.md](../dispatch/SKILL.md) for launcher flags, sandboxing, completion routes, and failure handling. Resolve shorthands through [models.md](models.md). The launcher qualifies bare GPT IDs with `openai.` for Amazon Bedrock and preserves already qualified IDs. This spelling establishes neither availability nor delegation support. Never fall back to another model after launch failure.
