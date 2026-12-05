---
name: experiment-brief
description: Prepare or review a bounded Mailroom sandbox experiment assignment and handoff from supplied repository evidence; use for experiment planning and watcher/floor access guidance.
---

# Prepare a sandbox experiment brief

Use the checkout's `config/subagents/EXPERIMENT_BRIEF_TEMPLATE.md` as the output shape
(a generated bundle is planned to carry it as `references/EXPERIMENT_BRIEF_TEMPLATE.md`;
no renderer writes that bundle yet).
It is an evidence checklist, not a runnable spec or approval. Locate the assigned
checkout and read its `AGENTS.md`, `CLAUDE.md`, `docs/agent-experiments.md` and
`docs/critical-regressions.md`. If they are unavailable, ask the coordinator for
the missing instruction/evidence files and keep the result explicitly unverified.

Fill the brief from supplied source, lock and result artifacts. Identify the
coordinator, executor and reviewer; include time allocation, bounded retries,
single-worker verification, run/base identity, applicable regression/CP IDs and
remaining acceptance. Preserve all pins, held-out seals and spend gates. Never
invent human initials, execute a run, open a provider connection or publish output.
Return the brief in the conversation for the coordinator to persist.

Give watcher, terminal TUI and floor DEBUG commands for the verified environment.
Mark missing nodes/read/prompt traces as unavailable evidence; simulated viewer
checks do not establish model quality or spend. A local URL must be opened on the
host that runs its server, or through the operator's verified tunnel.

In Cowork or Code, use a bundled advisory agent only if the task authorizes
delegation and that agent is actually available. In ordinary Chat, complete the
brief in this conversation without claiming to spawn an agent. This skill's
instructions do not restrict the parent session's tools; the plugin agents have
their own narrower tool allowlists.
