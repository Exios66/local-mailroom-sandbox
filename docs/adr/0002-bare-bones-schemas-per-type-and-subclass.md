# ADR-0002: bare-bones extraction schemas per document type and subclass

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` in `Exios66/mailroom-dojo`

## Context

Extracting and labelling every field at once produced fields that were nearly always empty,
truth that came from a different place than the model looked, and scores no one could attribute.
Core fields v1 (`config/extraction/core_fields_v1.json`) cut each document type to a few fields,
with one add-on for six corporate subclasses. Subclasses differ more than that: an all-stock
merger has no per-share cash amount, and a subsidiary list almost never has an effective date.

## Decision

- New extraction work asks for and scores a **bare-bones schema**: a core per document type, and
  per subclass a schema derived from that core by a short list of excluded and added fields.
- The lists are mailroom-dojo's schema lineages (its ADR-0010). A field is added only where the
  subclass has a nuance that can be labelled and scored today, at most one add per subclass.
- A `core_fields` v2 here is generated from a pinned copy of those lineages. v1 stays unchanged, so
  existing locks remain comparable.
- HF-064 (what is sent) and SHF-035 (what is scored) move from the class schema to the document's
  effective subclass schema. A misclassified document is scored on its true subclass's schema.
- Specialist guidance (`schema_guide`) and labeler guidance (`docs/gold-labels/LABELING_GUIDE.md`)
  for every bare-bones field are generated from mailroom-dojo's field contracts.

## Consequences

- `docs/extraction/core-fields-v1.md` and the core-only design describe the v0.4.2 checkpoint, not
  the target. The candidates listed there are decided in mailroom-dojo.
- Full-schema runs keep working and keep their scores. They are the older line, not where new
  work goes.
- Critical regression row 48 (a core run sends or scores a field outside its schema) extends to
  subclass schemas.

## Alternatives considered

- One schema per document type only: loses each subclass's nuance.
- A full free-standing schema per subclass: label evidence per subclass is too thin.
