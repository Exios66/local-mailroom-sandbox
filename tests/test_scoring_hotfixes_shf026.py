"""SHF-026: a label on a field outside the document's subclass schema is not truth.

Two heldout documents a reviewed SHF-013 correction moved from ``board_resolution`` to ``bylaws``
keep their ``acting_body``, ``action_approved`` and ``resolutions`` catalog labels as a record;
the staged cut leaves them out, and the direct overlay path must not score them either.
Network-free; no LLM calls.
"""
from __future__ import annotations

import json

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row
from mailroom_sandbox.paths import repo_root

BYLAWS_TRUTH = {"entity_name": "Acme Inc", "acting_body": "Board of Directors",
                "action_approved": "Amend Section 2.7", "resolutions": ["Section 2.7 is amended"]}


def test_shf026_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-026")
    assert sh.status(refresh=True)["SHF-026"] == "current"
    assert "SHF-026" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-026")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_a_board_resolution_label_on_a_bylaws_record_is_not_scored():
    out = score_extraction_row("corporate_record", {"entity_name": "Acme Inc"}, BYLAWS_TRUTH,
                               expected_subclass="bylaws", field_scores=True)
    for name in ("acting_body", "action_approved", "resolutions"):
        assert out["subclass_unscored"][name] == "outside_subclass_schema"
        assert name not in out["field_scores"]
        assert name in out["raw_dojo"]["field_scores"]  # the raw side keeps the Dojo pin's scope
    assert out["field_scores"] == {"entity_name": 1.0}
    assert out["overall_extraction_score"] == 1.0
    assert out["raw_dojo"]["overall_extraction_score"] < 1.0
    assert "SHF-026" in out["scoring_hotfixes"]


def test_a_stated_value_outside_the_schema_is_not_a_false_positive_or_a_hallucination():
    predicted = {"entity_name": "Acme Inc", "acting_body": "Board of Directors"}
    out = score_extraction_row("corporate_record", predicted, {"entity_name": "Acme Inc", "acting_body": None},
                               expected_subclass="bylaws", field_scores=True)
    assert out["subclass_unscored"]["acting_body"] == "outside_subclass_schema"
    assert "acting_body" not in (out.get("hallucinated_fields") or [])


def test_the_subclass_own_extension_fields_are_still_scored():
    out = score_extraction_row("corporate_record", {"entity_name": "Acme Inc"}, BYLAWS_TRUTH,
                               expected_subclass="board_resolution", field_scores=True)
    assert out["field_scores"]["acting_body"] == 0.0  # a real miss on the subclass's own field
    assert "acting_body" not in (out.get("subclass_unscored") or {})


def test_a_fallback_subclass_keeps_every_field():
    for subclass in (None, "", "unknown", "other"):
        assert sh.subclass_off_schema_fields("corporate_record", subclass) == frozenset()


def test_the_off_schema_set_is_another_subclass_extension_never_a_core_field():
    from llm_dojo_scoring.schemas.corporate_record_schema import CORE_FIELDS, SUBCLASS_SCHEMAS

    off = sh.subclass_off_schema_fields("corporate_record", "bylaws")
    assert {"acting_body", "action_approved", "resolutions", "trustee"} <= off
    assert not off & set(CORE_FIELDS)
    own = {e.key for e in SUBCLASS_SCHEMAS["bylaws"].entities}
    assert not off & own


def test_the_gate_diagnosis_skips_the_label_too():
    from mailroom_sandbox.job import gate_causes

    row = {"id": "DOC-X", "expected_doc_class": "corporate_record", "expected_subclass": "bylaws",
           "expected_fields": dict(BYLAWS_TRUTH), "doc_text": "Acme Inc bylaws"}
    scores = gate_causes._field_scores(row, {"extracted_data": {"entity_name": "Acme Inc"}})
    assert "acting_body" not in scores


def test_the_two_corrected_heldout_records_no_longer_score_their_board_resolution_labels():
    """The six catalog labels stay (record), but the subclass they are scored under drops them."""
    catalog = repo_root() / "data" / "labels" / "gold" / "corporate_record.jsonl"
    docs = {"DOC-443542beadaf2839", "DOC-78f2456f571403a9"}
    kept = [json.loads(line) for line in catalog.read_text(encoding="utf-8").splitlines()
            if line.strip() and json.loads(line)["doc_id"] in docs
            and json.loads(line)["field"] in ("acting_body", "action_approved", "resolutions")]
    assert len(kept) == 6
    for doc_id in docs:
        assert sh.corrected_subclass(doc_id, "corporate_record", "board_resolution") == "bylaws"
    assert {"acting_body", "action_approved", "resolutions"} <= sh.subclass_off_schema_fields(
        "corporate_record", "bylaws")


# --- with SHF-025: a sandbox schema extension is inside every subclass schema -------------------

def test_a_schema_extension_is_never_outside_a_merger_subclass_schema(monkeypatch):
    """Merger ``agreement_date`` is an ``add`` of every merger subclass. It stays inside even where a
    subclass's list lacks the ``add`` (red before the merge rule: it was named outside there)."""
    import copy

    from mailroom_sandbox import subclass_fields

    lists = copy.deepcopy(subclass_fields.load_field_lists())
    merger = lists["classes"]["merger_agreement"]
    assert all("agreement_date" in (entry.get("add") or {}) for entry in merger.values())
    for sub in merger:
        assert "agreement_date" not in sh.subclass_off_schema_fields("merger_agreement", sub)
    merger["all_stock"]["add"] = {}
    monkeypatch.setattr(subclass_fields, "load_field_lists", lambda *a, **k: lists)
    assert "agreement_date" not in sh.subclass_off_schema_fields("merger_agreement", "all_stock")


def test_the_43_merger_agreement_date_labels_stay_scored_under_shf026():
    """Every overlay label sits on a subclass whose schema keeps it, and a requested one is scored."""
    overlay = repo_root() / "data" / "labels" / "gold-overlay" / "merger_agreement.jsonl"
    rows = [json.loads(line) for line in overlay.read_text(encoding="utf-8").splitlines() if line.strip()]
    labelled = [r for r in rows if "agreement_date" in r["labels"]]
    assert len(labelled) == 43
    for row in labelled:
        sub = sh.corrected_subclass(row["doc_id"], "merger_agreement", row["doc_subclass"]) or row["doc_subclass"]
        assert "agreement_date" not in sh.subclass_off_schema_fields("merger_agreement", sub)
    truth = {"acquirer": "Alpha Corp", "target": "Beta Inc", "agreement_date": "2020-01-01"}
    out = score_extraction_row("merger_agreement", dict(truth), dict(truth), doc_text="x",
                               expected_subclass="all_cash", field_scores=True,
                               extensions_requested=["agreement_date"])
    assert out["field_scores"]["agreement_date"] == 1.0
    assert "agreement_date" not in (out.get("subclass_unscored") or {})
