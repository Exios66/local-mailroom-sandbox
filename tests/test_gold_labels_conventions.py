"""Convention flags in ``scripts/gold_labels.py validate``, one planted case per mislabel pattern.

Each check closes a pattern in ``reports/labels/mislabel-catalogue.md``; every planted value
here is synthetic.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gold_labels.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("gold_labels_cli_conventions", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _checks(cli, doc_class, fields):
    return sorted({(f, check) for f, check, _why in cli.convention_problems(doc_class, fields)})


def test_party_with_role_words_is_flagged(cli):
    fields = {"parties": {"value": ["Alpha Widgets LLC, as Servicer", "Beta Corp"], "evidence": ["x"]}}
    assert _checks(cli, "contract", fields) == [("parties", "party_role_words")]
    clean = {"parties": {"value": ["Alpha Widgets LLC", "Beta Corp"], "evidence": ["x"]}}
    assert _checks(cli, "contract", clean) == []
    assert _checks(cli, "merger_agreement", fields) == [("parties", "party_role_words")]


def test_witness_and_appended_instrument_signers_are_flagged(cli):
    witness = {"signatories": {"value": ["Pat Example"], "evidence": ["WITNESS: /s/ Pat Example"]}}
    assert _checks(cli, "contract", witness) == [("signatories", "signatory_not_party_signer")]
    guaranty = {"signatories": {"value": ["Lee Sample"], "evidence": ["GUARANTY ... By: /s/ Lee Sample"]}}
    assert _checks(cli, "contract", guaranty) == [("signatories", "signatory_not_party_signer")]
    ok = {"signatories": {"value": ["Lee Sample"], "evidence": ["By: /s/ Lee Sample"]}}
    assert _checks(cli, "contract", ok) == []


def test_repeated_list_item_is_flagged(cli):
    fields = {"parties": {"value": ["Gamma Inc.", "GAMMA INC"], "evidence": ["x"]}}
    assert _checks(cli, "contract", fields) == [("parties", "list_repeats")]


def test_generic_addressee_is_flagged(cli):
    fields = {"recipient": {"value": "All Employees", "evidence": ["To: All Employees"]}}
    assert _checks(cli, "correspondence", fields) == [("recipient", "generic_addressee")]
    assert _checks(cli, "correspondence", {"recipient": {"value": "Sam Placeholder", "evidence": ["x"]}}) == []


def test_closed_vocabulary_is_enforced(cli):
    title = {"instrument_kind": {"value": "Series A Warrant to Purchase Common Stock", "evidence": ["x"]}}
    assert _checks(cli, "corporate_record", title) == [("instrument_kind", "closed_vocabulary")]
    assert _checks(cli, "corporate_record", {"instrument_kind": {"value": "warrant", "evidence": ["x"]}}) == []


def test_absent_and_malformed_entries_are_not_flagged(cli):
    fields = {"parties": {"value": None, "absent": "not found in full read"}, "recipient": "not-a-dict",
              "signatories": {"value": [], "absent": "none"}}
    assert _checks(cli, "contract", fields) == []
    assert cli.convention_problems("contract", None) == []
