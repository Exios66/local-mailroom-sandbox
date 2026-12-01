"""SHF-030: a contract party's defined short name is not a separate party.

The CUAD Parties truth names each party by its full name and again by the short name the
agreement defines for it, so a prediction that names both parties once scored 0.5. Network-free;
no LLM calls.
"""
from __future__ import annotations

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

TRUTH = ["Porex", "Cerus Corporation", "Porex Corporation", "Cerus"]
PREDICTED = ['Cerus Corporation ("Cerus")', 'Porex Corporation ("Porex")']


def _row(predicted, expected):
    return score_extraction_row("contract", predicted, expected, field_scores=True)


def test_shf030_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-030")
    assert sh.status(refresh=True)["SHF-030"] == "current"
    assert "SHF-030" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-030")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_short_names_leave_the_truth_and_the_raw_side_keeps_them():
    expected = {"document_name": "Supply Agreement", "parties": TRUTH}
    predicted = {"document_name": "Supply Agreement", "parties": PREDICTED}
    out = _row(predicted, expected)
    assert out["field_scores"]["parties"] == 1.0
    assert out["raw_dojo"]["field_scores"]["parties"] < 1.0
    assert out["subclass_unscored"]["parties"] == "party_aliases_folded"
    assert "SHF-030" in out["scoring_hotfixes"]


def test_an_initialism_of_another_party_is_a_short_name():
    full = "Fidelity Investments Institutional Operations Company, Inc."
    expected, _, notes = sh.fold_party_aliases("contract", {"parties": ["FIIOC", full]}, {})
    assert expected["parties"] == [full] and notes == {"parties": "party_aliases_folded"}


def test_a_name_with_a_legal_suffix_is_always_its_own_party():
    related = ["Tate & Lyle PLC", "Tate & Lyle Fermentation Products Ltd.",
               "White Hat Capital Partners LP", "White Hat Capital Partners GP LLC",
               "National Football League Alumni, Inc", "National Football League Alumni - Northern California Chapter"]
    expected, _, notes = sh.fold_party_aliases("contract", {"parties": related}, {})
    assert expected["parties"] == related and notes == {}


def test_the_prediction_is_folded_by_the_same_rule():
    _, predicted, notes = sh.fold_party_aliases(
        "contract", {"parties": ["Magenta Therapeutics, Inc."]}, {"parties": ["Magenta Therapeutics, Inc.", "Magenta"]})
    assert predicted["parties"] == ["Magenta Therapeutics, Inc."] and notes == {"parties": "party_aliases_folded"}


def test_a_lone_short_name_and_an_unrelated_party_stay():
    expected, _, notes = sh.fold_party_aliases("contract", {"parties": ["SpinCo", "GARRETT MOTION INC."]}, {})
    assert expected["parties"] == ["SpinCo", "GARRETT MOTION INC."] and notes == {}
    assert sh.fold_party_aliases("contract", {"parties": ["Cerus"]}, {})[2] == {}


def test_other_classes_fields_and_non_lists_are_left_alone():
    assert sh.fold_party_aliases("merger_agreement", {"parties": TRUTH}, {})[2] == {}
    assert sh.fold_party_aliases("contract", {"signatories": TRUTH}, {})[2] == {}
    assert sh.fold_party_aliases("contract", {"parties": "Cerus Corporation"}, {})[2] == {}
