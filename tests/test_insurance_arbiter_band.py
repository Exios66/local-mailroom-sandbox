"""The classification arbiter's insurance band (HF-037 ``arbiter_high``) is the overlay's 0.95.

The insurance class ``high`` is 0.98 and the arbiter states at most 0.95, so an ``accept_sorter``
for a correctly sorted claim the decision reviewer doubted always went to a person (55 of 55 such
claims in the recorded runs had the sorter's class right). Network-free: the real vendored node,
with the arbiter agent's answer stubbed.
"""
from __future__ import annotations

import copy

import pytest

import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
from mailroom_sandbox import vendor_hotfixes as vh


def _overlay():
    from mailroom_sandbox.overlay import deep_merge, load_yaml, mailroom_taxonomy_path
    from mailroom_sandbox.paths import config_dir

    return deep_merge(load_yaml(mailroom_taxonomy_path()), load_yaml(config_dir() / "taxonomy.overlay.yaml"))


@pytest.fixture
def arbiter(monkeypatch):
    """Run the vendored classification arbiter node on the merged overlay with a stubbed answer."""
    assert vh.apply_hotfixes()["HF-037"] == "applied"
    import agents.arbiter as arbiter_mod
    import graph.build_graph as build_graph
    import pipeline.config as config

    cfg = copy.deepcopy(_overlay())
    cfg["reviewer"] = {"default_mode": "llm", "by_class": {"insurance_claim": {"mode": "decision_only",
                                                                                  "cutoff": 0.95}}}
    monkeypatch.setattr(config, "load_config", lambda *a, **k: cfg)

    monkeypatch.setattr(arbiter_mod.ClassificationArbiterAgent, "__init__", lambda self, *a, **k: None)

    def run(doc_type, decision, confidence):
        monkeypatch.setattr(arbiter_mod.ClassificationArbiterAgent, "arbitrate_classification",
                            lambda self, **kw: {"decision": decision, "confidence": confidence,
                                                "reasoning": "stub"})
        state = {"doc_id": "D1", "doc_type": doc_type, "doc_subclass": "outpatient",
                 "classification_confidence": 1.0, "reviewer_doc_type": doc_type,
                 "reviewer_doc_subclass": "outpatient", "reviewer_confidence": 0.69,
                 "doc_text": "claim"}
        out = build_graph.classification_arbiter_node(state)
        assert "failed" not in str(out.get("classification_arbiter_reasoning"))
        return out["classification_arbiter_decision"]

    return run


def test_the_overlay_pins_the_insurance_arbiter_band_only():
    merged = _overlay()["confidence"]["by_class"]["insurance_claim"]
    assert merged["arbiter_high"] == 0.95
    assert merged["high"] == 0.98  # the sorter, reviewer and extraction bands are unchanged


def test_an_insurance_accept_sorter_at_the_arbiter_ceiling_continues(arbiter):
    assert arbiter("insurance_claim", "accept_sorter", 0.95) == "accept_sorter"


def test_a_less_sure_arbiter_still_parks(arbiter):
    assert arbiter("insurance_claim", "accept_sorter", 0.94) == "human_review"
    assert arbiter("insurance_claim", "human_review", 0.99) == "human_review"


def test_other_classes_keep_their_shared_high(arbiter):
    assert arbiter("merger_agreement", "accept_sorter", 0.95) == "human_review"
