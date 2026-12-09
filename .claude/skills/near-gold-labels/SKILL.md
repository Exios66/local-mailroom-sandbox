---
name: near-gold-labels
description: >-
  Expand, repair, verify and advance near-gold (silver) labels in local-mailroom-sandbox: inspect
  label coverage, find the label gaps that move production scores, run two-pass labeling rounds,
  settle disputes, admit labels to the near-gold catalog, rebuild the label-repaired release and
  stage a production overlay cut. Use for any label expansion or repair task, label coverage or
  EDA question, "where should we label next", gold_labels.py or label_eda.py work, or a new
  near-gold labeling campaign. Labels made here are silver: only a signed gold gate round makes
  gold (ADR-0003).
---

# near-gold-labels

This is a thin wrapper, so the instructions cannot drift between harnesses. Read and follow the
canonical skill: [`.cursor/skills/near-gold-labels/SKILL.md`](../../../.cursor/skills/near-gold-labels/SKILL.md).
The full walkthrough is [`docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`](../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md).
The gold rule is [ADR-0003](../../../docs/adr/0003-gold-and-silver-labels-and-the-gold-gate.md): labels
made with this skill are silver, and only a signed gold gate round makes gold. The description
above is a copy of the canonical skill's, kept identical by `tests/test_skills.py`.
