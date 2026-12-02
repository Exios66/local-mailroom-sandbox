# Mailroom sandbox advisory plugin

Generated from the sandbox's family roster, canonical persona prompts and Claude
adapter templates. Regenerate with `sandbox subagents sync --harness claude-desktop`
in the source checkout; `--check` verifies the complete rendered bundle. Do not
edit installed copies. The plugin is a local, unpublished artifact.

Its agents advise using Read, Grep and Glob only. They do not execute experiments,
deploy models, modify files or connect MCP servers. A coordinator with access to
the assigned sandbox checkout provides command/CI evidence and applies proposals.
Every task must identify that checkout, its instructions, revision and artifacts.
The bundled persona snapshots do not certify a separately mounted checkout.

In Desktop Cowork, import a zip containing this folder's contents with the manifest
at `.claude-plugin/plugin.json`. Verify the agents in a new Cowork task before
relying on them. Ordinary Chat uses the experiment-brief skill; it does not provide
these subagents. Check the actual session capabilities if using a unified surface.
In Desktop's Code tab, prefer the checkout's `.claude/agents/` workspace adapters.

Source and installation guidance: `docs/claude-harnesses.md` in the sandbox checkout.
Generated bundles and local validation are not evidence of an authenticated
Desktop/Cowork session. No global configuration, connector, account or plugin
installation is changed by generating this folder.
