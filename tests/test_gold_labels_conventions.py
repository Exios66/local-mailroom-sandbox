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


@pytest.mark.parametrize("value", ["All Interested Parties", "ALL", "Dear Friends", "Gentlemen:", "To Our Readers"])
def test_generic_addressee_is_flagged(cli, value):
    """Forms a committed record settles as null: the guide's recipient row and the ``group`` vote."""
    fields = {"recipient": {"value": value, "evidence": [f"{value}"]}}
    assert _checks(cli, "correspondence", fields) == [("recipient", "generic_addressee")]


@pytest.mark.parametrize("value", ["Sam Placeholder", "Market Participants", "All Example Houston",
                                   "All Employees", "Team", "Distribution"])
def test_group_or_list_addressee_is_not_flagged(cli, value):
    """No record settles a header's group or list name as null: the guide keeps the first To entry."""
    assert _checks(cli, "correspondence", {"recipient": {"value": value, "evidence": ["x"]}}) == []


def test_no_committed_recipient_is_flagged(cli):
    """The reviewed near-gold recipients were filled from the header; no record says one is wrong."""
    import json

    path = SCRIPT.parents[1] / "data/labels/gold/correspondence.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    recipients = [r for r in rows if r.get("field") == "recipient" and r.get("value") not in (None, "", [])]
    assert len(recipients) > 900
    flagged = sum(bool(cli.convention_problems("correspondence", {"recipient": r})) for r in recipients)
    assert flagged == 0


def test_closed_vocabulary_is_enforced(cli):
    title = {"instrument_kind": {"value": "Series A Warrant to Purchase Common Stock", "evidence": ["x"]}}
    assert _checks(cli, "corporate_record", title) == [("instrument_kind", "closed_vocabulary")]
    assert _checks(cli, "corporate_record", {"instrument_kind": {"value": "warrant", "evidence": ["x"]}}) == []


def test_absent_and_malformed_entries_are_not_flagged(cli):
    fields = {"parties": {"value": None, "absent": "not found in full read"}, "recipient": "not-a-dict",
              "signatories": {"value": [], "absent": "none"}}
    assert _checks(cli, "contract", fields) == []
    assert cli.convention_problems("contract", None) == []


# ------------------------------------------------- check pairings the mislabel catalogue files

#: Every (doc_class, field, pattern family, check) that ``scripts/mislabel_catalogue.py`` files as
#: ``repaired_check``, with a planted wrong label of that pattern that the check flags. A pattern a
#: check cannot detect is a wording repair, not a check repair.
PLANTED: dict[tuple[str, str, str, str], tuple[str | None, dict]] = {
    ("contract", "parties", "list items replaced", "party_role_words"): (
        "license", {"parties": {"value": ["Alpha Widgets LLC, as Servicer", "Beta Corp"], "evidence": ["x"]}}),
    ("merger_agreement", "parties", "list items replaced", "party_role_words"): (
        "all_cash", {"parties": {"value": ["Delta Holdings Inc., as Parent", "Epsilon Co"], "evidence": ["x"]}}),
    ("corporate_record", "instrument_kind", "over-extended value", "closed_vocabulary"): (
        "rights_instrument", {"instrument_kind": {"value": "Warrant to Purchase Shares", "evidence": ["x"]}}),
    ("correspondence", "recipient", "generic addressee", "generic_addressee"): (
        "email", {"recipient": {"value": "All Interested Parties", "evidence": ["x"]}}),
}


@pytest.fixture(scope="module")
def catalogue():
    path = SCRIPT.parent / "mislabel_catalogue.py"
    spec = importlib.util.spec_from_file_location("mislabel_catalogue_pairings", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("pairing", sorted(PLANTED), ids=lambda p: "-".join(p).replace(" ", "_"))
def test_planted_pattern_is_flagged_by_its_check(cli, pairing):
    doc_class, field, _family, check = pairing
    _subclass, fields = PLANTED[pairing]
    assert (field, check) in _checks(cli, doc_class, fields)


def test_every_check_pairing_the_catalogue_can_emit_has_a_planted_case(catalogue):
    pairings = catalogue.check_pairings()
    assert pairings, "the catalogue files no check repair: drop this table or the check statuses"
    assert pairings <= set(PLANTED), sorted(pairings - set(PLANTED))
