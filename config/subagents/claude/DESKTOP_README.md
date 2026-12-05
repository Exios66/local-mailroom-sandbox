# Mailroom sandbox advisory plugin

**Status: planned, not generated yet.** `sandbox subagents sync` accepts only
`cursor`, `opencode`, `opencode-global`, `project` and `all`; there is no
`claude-desktop` renderer or `--check` for this bundle yet. Until one lands, this
folder holds the adapter templates only, not an installable plugin. When built, the
bundle will come from the sandbox's family roster, canonical persona prompts and
these templates; do not edit installed copies. The plugin is a local, unpublished
artifact.

Its agents advise using Read, Grep and Glob only. They do not execute experiments,
deploy models, modify files or connect MCP servers. A coordinator with access to
the assigned sandbox checkout provides command/CI evidence and applies proposals.
Every task must identify that checkout, its instructions, revision and artifacts.
The bundled persona snapshots do not certify a separately mounted checkout.

Planned install: in Desktop Cowork, import a zip of the generated bundle, whose
manifest will be `.claude-plugin/plugin.json`. This folder has no manifest yet, so a
zip of it cannot be imported. Verify the agents in a new Cowork task before
relying on them. Ordinary Chat uses the experiment-brief skill; it does not provide
these subagents. Check the actual session capabilities if using a unified surface.
In Desktop's Code tab, prefer the checkout's `.claude/agents/` workspace adapters.

Source guidance: `config/subagents/claude/ADAPTER.md` and `docs/agent-experiments.md`
in the sandbox checkout.
Generated bundles and local validation are not evidence of an authenticated
Desktop/Cowork session. No global configuration, connector, account or plugin
installation is changed by generating this folder.
