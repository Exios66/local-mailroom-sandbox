# OpenCode agent provenance

Family persona bodies originated at the refs below. Their managed framework tails
and harness frontmatter are synchronized locally, so the complete files are not
byte-identical upstream snapshots. The canonical manifest is
`config/subagents/family-roster.yaml`; `roster.yaml` selects this package.
Edit persona content in its `home_package` and follow
[family synchronization](../../docs/subagents-family-sync.md). Refresh the shared
framework from `config/subagents/AGENT_FRAMEWORK.md`, preview project-only writes,
then regenerate adapters; do not overwrite package guidance with an old download.

| Agent | Upstream repo | Ref |
| --- | --- | --- |
| prompt-engineer | Exios66/llm-entity-extraction | `42c54929` |
| eval-judge | Exios66/llm-entity-extraction | `42c54929` |
| experiment-log-sync | Exios66/llm-entity-extraction | `42c54929` |
| trace-log-analyst | Exios66/llm-mailroom | `28cb4be8` |
| mailroom-arch-optimizer | Exios66/llm-mailroom | `28cb4be8` |
| legal-changelog-auditor | Exios66/llm-mailroom | `28cb4be8` |
| harness-doctor | sandbox-native | SAND-017 |
| adversarial-reviewer | sandbox-native | SAND-017 |
| pr-domain-reviewer | sandbox-native | PR domain review lane |

Cursor stubs under `.cursor/agents/` are generated — run:

```bash
sandbox subagents sync --harness project --dry-run
sandbox subagents sync --harness project
sandbox subagents sync --harness project --check
```
