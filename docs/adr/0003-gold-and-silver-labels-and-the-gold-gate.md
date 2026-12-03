# ADR-0003: gold only through the gold gate; everything else is silver

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` in `Exios66/mailroom-dojo`

## Context

"Gold" and "near-gold" were used loosely here. Most labels were made or reviewed by a model only,
and the near-gold overlay itself says its labels are gold only with a reviewer's initials. The
staged overlay rc.19 is the most reviewed body of dev-set labels. The labeling skill, playbook
and brief template have grown over many rounds and are known to hold mistakes.

## Decision

- A label is **gold** only after it passes a signed gold gate round (mailroom-dojo ADR-0012).
  The published Hub value is **ground truth**. Everything else is **silver**: rc.19, the interim
  and near-gold overlays, model-only reviews, a person's review outside a gate round, and any
  label made after rc.19 that has not passed a gate.
- The gate starts from rc.19's dev-set values for the bare-bones fields. A model reviews every
  label, a person decides every disagreement and a stratified blind audit sample of the accepted
  ones (10% or 59 per document type, whichever is larger), and a person signs the round.
- Round one's model review runs here, as Claude agent sessions in the labeling workflow. This
  sandbox also provides the blind, field-level person-review tool and the rc.19 export.
- **Before round one the labeling workflow is repaired.** The Claude skill doctor diagnoses the
  near-gold-labels skill and the documents and procedures it implements, and every mistake found
  is corrected. A catalogue of known mislabels (in the Hub and in every top-tier label candidate)
  drives further repairs.
- Each document type and subclass gets a **standalone labeler prompt**, generated from the
  subagent briefs this workflow uses and from mailroom-dojo's field contracts.
- The distance between the model's verdicts and the people's decisions is published as the
  labeling benchmark that future labeling runs are compared and calibrated against.

## Consequences

- Do not call a label gold in a report, a figure or a release note unless it passed a gate round.
  Until round one finishes, the only gold labels are the few a person decided before the gate
  existed (mailroom-dojo keeps those as gold, marked as legacy decisions).
- The near-gold playbook, the labeling guide, the pass brief template and the near-gold-labels
  skill follow this record. The guide's text is pinned by the subclass registry's hash, so a
  correction to it waits on an errata page beside it until the registry is rebuilt. Follow this
  record where a page differs on what counts as gold.
- Headline scores and calibration will read gold and ground truth only; silver is reported apart.

## Alternatives considered

- A person reviews every label: strictest, about ten times the reviews.
- Model agreement alone: breaks the rule that gold carries a person's initials.
