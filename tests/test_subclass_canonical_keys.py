"""Subclass lookups key on the canonical token, whatever spelling the truth or a correction carries.

Contract truth and its reviewed SHF-013 corrections keep the Hub's CUAD folder spelling
(``License_Agreements``, ``Consulting Agreements``) while the subclass field lists, the corporate
registry and the judge reference pool are keyed by token (``license``, ``consulting``). Every
lookup must normalize, and every correction must name a subclass of the registry.
Network-free; no LLM calls.
"""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.experiment_splits import _subclass_token
from mailroom_sandbox.paths import repo_root
from mailroom_sandbox.subclass_fields import load_field_lists


def _corrections() -> list[dict]:
    path = repo_root() / sh.SUBCLASS_CORRECTIONS
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_every_subclass_correction_names_a_registry_token_of_its_class():
    """Both sides of every reviewed correction normalize onto a subclass the field lists know."""
    lists = load_field_lists()["classes"]
    bad = []
    for entry in _corrections():
        cls = entry["doc_class"]
        for key in ("hub_subclass", "subclass"):
            token = _subclass_token(cls, entry[key])
            if token not in lists.get(cls, {}):
                bad.append((entry["doc_id"], key, entry[key], token))
    assert not bad, bad


@pytest.mark.parametrize("raw, token", [("License_Agreements", "license"), ("Consulting Agreements", "consulting"),
                                        ("Joint Venture _ Filing", "joint_venture"), ("IP", "ip")])
def test_the_subclass_drop_list_is_found_for_a_raw_cuad_spelling(raw, token):
    """SHF-018: before the lookup normalized, a raw contract spelling found no list (red: empty set)."""
    assert sh.subclass_dropped_fields("contract", raw) == sh.subclass_dropped_fields("contract", token)
    assert sh.subclass_dropped_fields("contract", raw)  # the contract lists drop the merger fields


def test_a_corrected_consulting_document_is_scored_on_the_consulting_list():
    entry = next(e for e in _corrections() if e["subclass"] == "Consulting Agreements")
    fixed = sh.corrected_subclass(entry["doc_id"], "contract", entry["hub_subclass"])
    assert fixed is not None
    assert sh.subclass_dropped_fields("contract", fixed) == sh.subclass_dropped_fields("contract", "consulting")


# --- merger field lists carry the agreement_date extension add ----------------------------------

@pytest.mark.parametrize("raw, token", [("all_cash", "all_cash"), ("All Cash", "all_cash"),
                                        ("Mixed Cash/Stock", "mixed_cash_stock"), ("all-stock", "all_stock")])
def test_the_merger_lists_with_the_extension_add_are_still_found(raw, token):
    """SHF-018's lookup reads the merger lists, which now also carry ``add: agreement_date``."""
    entry = load_field_lists()["classes"]["merger_agreement"][token]
    assert "agreement_date" in entry["add"]
    assert sh.subclass_dropped_fields("merger_agreement", raw) == frozenset(entry["drop"])
    assert sh.subclass_dropped_fields("merger_agreement", raw)
    assert "agreement_date" not in sh.subclass_dropped_fields("merger_agreement", raw)


def test_a_merger_pool_example_shows_the_extension_only_when_it_was_requested():
    from mailroom_sandbox import judge_references as jr

    pool = [{"doc_id": "DOC-P", "doc_class": "merger_agreement", "subclass": "all_cash", "set": "pool",
             "component": "DOC-P", "fields": {"acquirer": {"value": "Alpha Corp", "source": "near_gold"},
                                              "agreement_date": {"value": "2020-01-01", "source": "near_gold"}}}]
    asked = jr.examples(pool, "merger_agreement", "All Cash", k=2, max_chars=3000,
                        fields=["acquirer", "agreement_date"])
    assert [e["subclass"] for e in asked] == ["all_cash"]
    assert set(asked[0]["fields"]) == {"acquirer", "agreement_date"}
    fallback = jr.examples(pool, "merger_agreement", "all_cash", k=2, max_chars=3000, fields=["acquirer"])
    assert set(fallback[0]["fields"]) == {"acquirer"}
