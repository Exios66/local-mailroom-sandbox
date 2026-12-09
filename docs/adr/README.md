# Architecture decision records

Each record (ADR) states one decision that changes how this sandbox is built or used: the context,
the decision, its consequences and the options weighed. Read these before working from an older
design or plan. Where an older document differs from an accepted record, the record wins.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-mailroom-dojo-is-the-source-of-truth.md) | mailroom-dojo is the source of truth for extraction schemas and scoring alignment; v0.4.2 is the checkpoint before the pivot | Accepted |
| [0002](0002-bare-bones-schemas-per-type-and-subclass.md) | New work extracts and scores bare-bones schemas per document type and subclass, following mailroom-dojo's lineages | Accepted |
| [0003](0003-gold-and-silver-labels-and-the-gold-gate.md) | Labels are gold only through the gold gate; everything else is silver; the labeling workflow is repaired and gets standalone prompts | Accepted |

An ADR's status is one of Proposed, Accepted, Deprecated or Superseded. A superseding ADR names
the one it replaces. The old one is marked, not deleted.

The full design behind these records is `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` in `Exios66/mailroom-dojo`, with its own records ADR-0009 to ADR-0012 there.
