"""SHF-032: a corporate amended provision that names the same article (and section) is the same item.

The catalog labels quote the operative preamble ("The first sentence of Article 4 ... is hereby
amended in its entirety to read as follows"), the Dojo's own example form, while the specialist
states the provision and its change ("Article 4: authorized shares set at 125,000,000"), so a
correct item scored 0 on token overlap. Network-free; no LLM calls.
"""
from __future__ import annotations

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

PREAMBLE = ("The first sentence of Article 4 of the Certificate of Incorporation of the Corporation is "
            "hereby amended in its entirety to read as follows")
SECTIONED = ["The first paragraph of Article IV, Section A of the Third Amended and Restated Certificate "
             "of Incorporation is hereby restated in its entirety",
             "The following paragraphs are hereby added after the second paragraph of Article IV, Section A"]


def _pair(expected, predicted, doc_type="corporate_record"):
    _, predicted, notes = sh.pair_amended_provisions(doc_type, {"amended_provisions": expected},
                                                     {"amended_provisions": predicted})
    return predicted, notes


def test_shf032_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-032")
    assert sh.status(refresh=True)["SHF-032"] == "current"
    assert "SHF-032" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-032")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_the_same_article_in_another_wording_is_the_same_provision_and_raw_keeps_the_overlap():
    expected = {"entity_name": "Acme Inc.", "record_type": "charter_amendment",
                "amended_provisions": [PREAMBLE]}
    predicted = {"entity_name": "Acme Inc.", "record_type": "charter_amendment",
                 "amended_provisions": ["Article 4: total authorized shares set at 125,000,000"]}
    out = score_extraction_row("corporate_record", predicted, expected, doc_subclass="charter_amendment",
                               field_scores=True)
    assert out["field_scores"]["amended_provisions"] == 1.0
    assert out["raw_dojo"]["field_scores"]["amended_provisions"] < 0.5
    assert out["subclass_unscored"]["amended_provisions"] == "provision_reference_match"
    assert "SHF-032" in out["scoring_hotfixes"]


def test_roman_ordinal_and_word_article_numbers_fold():
    for said in ("Article FOURTH amended to raise authorized capital", "Fourth Article amended",
                 "ARTICLE IV is amended", "Article Four is amended"):
        predicted, notes = _pair(["Article 4 of the Certificate is hereby amended"], [said])
        assert notes == {"amended_provisions": "provision_reference_match"}, said
        assert predicted["amended_provisions"] == ["Article 4 of the Certificate is hereby amended"]


def test_sections_must_agree_when_both_state_one_and_items_pair_one_to_one():
    said = ["Article IV, Section A restated to authorize Preferred and Common Stock",
            "Paragraphs added after the second paragraph of Article IV, Section A for a split"]
    predicted, notes = _pair(SECTIONED, said)
    assert predicted["amended_provisions"] == SECTIONED and notes
    other, notes = _pair(SECTIONED, ["Article IV, Section B restated"])
    assert notes == {} and other["amended_provisions"] == ["Article IV, Section B restated"]



def test_subsections_are_kept_so_sibling_sections_differ():
    ref = sh._provision_reference
    assert ref("Section 4.2 is amended") == (None, ("4", "2"))
    assert ref("Article IV, Section A(4)") == (4, ("a", "4"))
    assert ref("Article IV(A)(1) restated") == (4, ("a", "1"))
    assert ref("Article IV, Section A, as amended.") == (4, ("a",))
    assert not sh._same_provision("Section 4.2 is amended", "Section 4.3 is amended")
    assert not sh._same_provision("Article IV, Section A(4)", "Article IV, Section A(5)")
    assert sh._same_provision("Article IV, Section A(4)", "Article IV, Section A restated")
    assert sh._same_provision("Section 4.2 is amended", "Section 4.2 restated")

def test_only_a_whole_match_is_credited():
    """The labels name the provision only, so a partial pairing would let one shared article credit
    another document's answer: a missing truth item or a leftover predicted provision keeps the Dojo score."""
    said = ["Article IV, Section A restated to authorize Preferred and Common Stock",
            "Paragraphs added after the second paragraph of Article IV, Section A for a split"]
    assert _pair(SECTIONED, said[:1]) == ({"amended_provisions": said[:1]}, {})
    extra = ["Article 4: authorized shares set at 125,000,000", "Article 1: name changed to Acme Holdings"]
    assert _pair([PREAMBLE], extra)[1] == {}
    named = ["Article 4: authorized shares set at 125,000,000", "The name of the corporation is changed"]
    predicted, notes = _pair([PREAMBLE], named)  # an item naming no provision may stay unpaired
    assert notes and predicted["amended_provisions"] == [PREAMBLE, named[1]]


def test_a_different_article_or_a_missing_share_count_is_not_the_same_provision():
    assert _pair([PREAMBLE], ["Article 5 is amended"])[1] == {}
    counted = ["Article 3, Section 1: authorized 65,000,000 shares of capital stock"]
    assert _pair(counted, ["Article 3, Section 1 amended to authorize 60,000,000 shares"])[1] == {}
    assert _pair(counted, ["Article 3, Section 1: 65,000,000 shares authorized"])[1] == {
        "amended_provisions": "provision_reference_match"}


def test_items_without_a_reference_other_fields_and_classes_are_left_alone():
    assert _pair(["The name of the corporation is HealthRenu Medical, Inc."],
                 ["Article I: the name is changed to HealthRenu Medical, Inc."])[1] == {}
    assert _pair([PREAMBLE], ["Article 4 amended"], "contract")[1] == {}
    assert sh.pair_amended_provisions("corporate_record", {"resolutions": [PREAMBLE]},
                                      {"resolutions": ["Article 4 amended"]})[2] == {}
    assert _pair([PREAMBLE], None)[1] == {}
