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


def _checks(cli, doc_class, fields, subclass=None):
    return sorted({(f, check) for f, check, _why in cli.convention_problems(doc_class, fields, subclass)})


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


#: Fields a convention check covers that are no longer labeling targets: instrument_kind left the
#: corporate core list with mailroom-dojo's v1 cores (owner decision, 2026-12-04). Their checks stay
#: tested by making the field a target for the test only.
RETIRED_TARGETS = {("corporate_record", "instrument_kind")}


def _as_target(cli, monkeypatch, doc_class, field):
    live = cli.bare_bones_fields
    monkeypatch.setattr(cli, "bare_bones_fields",
                        lambda c, sub=None: live(c, sub) | ({field} if c == doc_class else set()))


def test_retired_targets_are_not_labeling_targets(cli):
    for doc_class, field in RETIRED_TARGETS:
        assert field not in cli.bare_bones_fields(doc_class)


def test_closed_vocabulary_is_enforced(cli, monkeypatch):
    _as_target(cli, monkeypatch, "corporate_record", "instrument_kind")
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
def test_planted_pattern_is_flagged_by_its_check(cli, monkeypatch, pairing):
    doc_class, field, _family, check = pairing
    if (doc_class, field) in RETIRED_TARGETS:
        _as_target(cli, monkeypatch, doc_class, field)
    subclass, fields = PLANTED[pairing]
    assert (field, check) in _checks(cli, doc_class, fields, subclass)


def test_every_check_pairing_the_catalogue_can_emit_has_a_planted_case(catalogue):
    pairings = catalogue.check_pairings()
    assert pairings, "the catalogue files no check repair: drop this table or the check statuses"
    assert pairings <= set(PLANTED), sorted(pairings - set(PLANTED))


# ------------------------------------------------------------- bare-bones fields only

def test_checks_run_only_on_bare_bones_fields(cli):
    """config/extraction/core_fields_v1.json: class core plus the subclass add-on, minus its exclusions."""
    repeats = ["Gamma Inc.", "GAMMA INC"]
    assert _checks(cli, "contract", {"parties": {"value": repeats, "evidence": ["x"]}}) == [("parties", "list_repeats")]
    # a non-core field is not a labeling target, so it is not checked
    assert _checks(cli, "contract", {"party_roles": {"value": repeats, "evidence": ["x"]}}) == []
    assert _checks(cli, "correspondence", {"additional_recipients": {"value": repeats, "evidence": ["x"]}}) == []
    # merger signatories are outside the merger core
    witness = {"signatories": {"value": ["Pat Example"], "evidence": ["WITNESS: /s/ Pat Example"]}}
    assert _checks(cli, "merger_agreement", witness) == []
    # a subclass add-on (here a mailroom-dojo family field) is a target on its subclass only
    assert "jurisdiction" in cli.bare_bones_fields("corporate_record", "bylaws")
    assert "jurisdiction" not in cli.bare_bones_fields("corporate_record", "subsidiary_list")
    # a retired field is not checked
    title = {"instrument_kind": {"value": "Warrant to Purchase Shares", "evidence": ["x"]}}
    assert cli.convention_problems("corporate_record", title, "rights_instrument") == []


def test_validate_prints_each_flag_and_a_summary(cli, monkeypatch, capsys):
    from types import SimpleNamespace

    def result(doc_id, doc_class, subclass, fields):
        doc = {"doc_id": doc_id, "doc_class": doc_class, "subclass": subclass}
        res = SimpleNamespace(fields={}, payload_valid=True, payload_error=None)
        return doc, {"doc_id": doc_id, "fields": fields}, res, ""

    role = {"value": ["Alpha Widgets LLC, as Servicer"], "evidence": ["x"]}
    monkeypatch.setattr(cli, "_validate_all", lambda corpus, paths: [
        result("DOC-aaaa01", "contract", "license", {"parties": role}),
        result("DOC-aaaa02", "contract", "license", {"parties": role,
                                                     "party_roles": {"value": ["x", "X"], "evidence": ["x"]}}),
    ])
    assert cli.cmd_validate(SimpleNamespace(corpus="unused", submissions=[], verbose=False)) == 0
    out = capsys.readouterr().out.splitlines()
    flags = [line for line in out if "CONVENTION" in line]
    assert [line.split(":")[0].strip() for line in flags] == ["CONVENTION DOC-aaaa01.parties",
                                                              "CONVENTION DOC-aaaa02.parties"]
    assert all(": party_role_words: " in line for line in flags)
    summary = out[out.index("convention flags (resolve, or explain in supplementary.notes):") + 1:]
    assert summary == ["     2  parties: party_role_words"]
