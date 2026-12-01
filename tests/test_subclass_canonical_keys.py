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
