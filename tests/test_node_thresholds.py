"""HF-037: a node's own confidence band (``sorter_high`` …) moves only that node.

Network-free: the real vendored routing functions and nodes read the bands through the wrapped
``pipeline.config.get_confidence_thresholds``; only the loaded config is replaced.
"""
from __future__ import annotations

import copy

import pytest

import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.job import spec as spec_mod


@pytest.fixture
def bands(monkeypatch):
    """Install a ``confidence`` block on top of the loaded vendored config."""
    assert vh.apply_hotfixes()["HF-037"] == "applied"
    import pipeline.config as config

    base = config.load_config()

    def install(**by_class):
        cfg = copy.deepcopy(base)
        conf = cfg.setdefault("confidence", {})
        conf.setdefault("by_class", {}).update(by_class)
        monkeypatch.setattr(config, "load_config", lambda *a, **k: cfg)

    return install


def _sorted(confidence):
    return {"doc_id": "D1", "doc_type": "insurance_claim", "doc_subclass": "property_claim",
            "classification_confidence": confidence, "classification_attempts": 1}


def test_the_hotfix_rebinds_every_module_that_imported_the_lookup():
    assert vh.apply_hotfixes()["HF-037"] == "applied"
    import graph.build_graph as build_graph
    import graph.routing as routing
    import pipeline.config as config

    assert routing.get_confidence_thresholds is config.get_confidence_thresholds
    assert build_graph.get_confidence_thresholds is config.get_confidence_thresholds


def test_a_caller_outside_the_node_map_gets_the_shared_bands(bands):
    import pipeline.config as config

    bands(insurance_claim={"high": 0.98, "sorter_high": 0.95})
    assert config.get_confidence_thresholds("insurance_claim")["high"] == 0.98


def test_sorter_high_moves_the_sorter_route_only(bands):
    import graph.routing as routing

    bands(insurance_claim={"high": 0.98})
    assert routing.after_classify(_sorted(0.96)) != "extract"
    bands(insurance_claim={"high": 0.98, "sorter_high": 0.95})
    assert routing.after_classify(_sorted(0.96)) == "extract"


def test_reviewer_bar_keeps_the_shared_high_when_only_the_sorter_is_pinned(bands):
    import graph.routing as routing

    state = {**_sorted(0.80), "review_verdict": "reviewer_agrees_high", "reviewer_confidence": 0.96,
             "reviewer_doc_type": "insurance_claim"}
    bands(insurance_claim={"high": 0.98, "sorter_high": 0.95})
    assert routing.after_review_classify(state) != "extract"
    bands(insurance_claim={"high": 0.98, "sorter_high": 0.95, "reviewer_high": 0.95})
    assert routing.after_review_classify(state) == "extract"


def test_node_thresholds_fall_back_to_the_shared_band():
    shared = {"high": 0.98, "low": 0.70, "sorter_high": 0.95, "extraction_low": 0.80}
    assert vh.node_thresholds(shared, "sorter") == {**shared, "high": 0.95}
    assert vh.node_thresholds(shared, "extraction") == {**shared, "low": 0.80}
    assert vh.node_thresholds(shared, "reviewer") == shared
    assert vh.node_thresholds(shared, None) == shared


def test_every_mapped_node_names_a_configured_key():
    nodes = set(vh._THRESHOLD_NODES.values())
    keys = {f"{node}_{band}" for node in nodes for band in ("high", "low")}
    assert set(vh.NODE_THRESHOLD_KEYS) <= keys
    assert {key.rpartition("_")[0] for key in vh.NODE_THRESHOLD_KEYS} == nodes


def test_spec_accepts_exactly_the_node_keys():
    assert spec_mod._NODE_THRESHOLDS == vh.NODE_THRESHOLD_KEYS
    spec_mod._check_thresholds("confidence.by_class.insurance_claim",
                               {"high": 0.98, "sorter_high": 0.95, "reviewer_high": 0.97})
    with pytest.raises(ValueError, match="sorter_low must not exceed sorter_high"):
        spec_mod._check_thresholds("c", {"sorter_low": 0.96, "sorter_high": 0.95})
    with pytest.raises(ValueError, match="unsupported thresholds"):
        spec_mod._check_thresholds("c", {"judge_high": 0.9})
    with pytest.raises(ValueError):
        spec_mod._check_thresholds("c", {"arbiter_high": 1.5})
