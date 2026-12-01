"""Production slice gate: bars, per-document outcome, pooled Wilson rates and verdict (offline)."""
from __future__ import annotations

import json
import math

import pytest

from mailroom_sandbox.job import gate
from mailroom_sandbox.job.gate import Bars

CATEGORIES = ("Agreement Date", "Anti-Assignment", "Governing Law", "Parties", "Document Name")


def cuad(gold=2):
    """A CUAD-only contract label set as real E3 rows carry it: every category, gold spans on ``gold`` of them."""
    spans = {c: ([{"start": 3, "text": c.lower()}] if i < gold else []) for i, c in enumerate(CATEGORIES)}
    return {"cuad_clause_labels": spans, "label_evidence": "CUAD-annotated clauses: ...",
            "clause_count": str(len(CATEGORIES)), "gt_presence": {"parties": "not_applicable"}}


def maud(gold=2):
    """MAUD question to answer labels, as merger rows carry them (an empty answer is no gold)."""
    return {"maud_clause_labels": {f"Q{i}": ({"answer": "yes", "category": "x"} if i < gold else {})
                                   for i in range(4)},
            "label_evidence": "MAUD ...", "maud_label_count": "4"}


LABELS = {  # a scorable label set per class
    "contract": cuad(),
    "merger_agreement": maud(),
    "corporate_record": {"entity_name": "Acme Corp", "record_type": "bylaws"},
    "correspondence": {"sender": "A. Smith", "recipient": "B. Jones"},
    "insurance_claim": {"claim_number": "C-1", "policy_number": "P-9"},
}


def _run(root, docs, name="slice"):
    """docs: dicts with id, cls, and optional expected/stage/score/causes/error/item/repeat."""
    run = root / name
    run.mkdir()
    with open(run / "dataset.jsonl", "w") as ds, open(run / "items.jsonl", "w") as it:
        for d in docs:
            ds.write(json.dumps({"id": d["id"], "expected_doc_class": d["cls"],
                                 "expected_fields": json.dumps(d.get("expected", LABELS[d["cls"]]))}) + "\n")
            if d.get("item", True) is False:
                continue
            for _ in range(d.get("repeat", 1)):
                pred = {"stage": d.get("stage", "archived"), "extracted_data": d.get("extracted", {}),
                        "review_causes": d.get("causes") or [], "_score": d.get("score", 0.95),
                        **({"arbiter_caveats": d["caveats"]} if "caveats" in d else {}),
                        **({"judge_reasks": d["reasks"]} if "reasks" in d else {}),
                        **{k: d[k] for k in ("governor_stop", "duplicate_of", "governor_skips") if k in d}}
                it.write(json.dumps({"item_id": d["id"], "ok": d.get("error") is None, "error": d.get("error"),
                                     "prompt_tokens": 10, "completion_tokens": 5, "pred": pred}) + "\n")
    return run


@pytest.fixture(autouse=True)
def fake_score(monkeypatch):
    monkeypatch.setattr(gate, "_score", lambda row, pred: pred.get("_score"))


@pytest.fixture(autouse=True)
def no_audit(monkeypatch):
    """These tests are about outcomes, not the audit trail (``tests/test_gate_audit.py``): their run dirs are loose."""
    real = gate.gate_report
    monkeypatch.setattr(gate, "gate_report", lambda run_dir, bars, **kw: real(run_dir, bars, **{"audit": False, **kw}))


def _docs(n, cls="contract", **kw):
    return [{"id": f"{cls}-{i}", "cls": cls, **kw} for i in range(n)]


def test_outcomes_follow_score_and_stage(tmp_path):
    one = cuad(gold=0)  # every CUAD category empty: nothing to score
    run = _run(tmp_path, [
        {"id": "ok", "cls": "contract", "score": 0.95},
        {"id": "bad", "cls": "contract", "score": 0.6},
        {"id": "rev", "cls": "contract", "stage": "review"},
        {"id": "few", "cls": "contract", "expected": one},
    ])
    out = {d["id"]: d for d in gate.gate_report(run, Bars())["docs"]}
    assert out["ok"]["outcome"] == "correct_archive" and out["ok"]["score"] == 0.95 and out["ok"]["scorable"]
    assert out["bad"]["outcome"] == "wrong_archive"
    assert out["rev"]["outcome"] == "review" and out["rev"]["stage"] == "review"
    assert out["few"]["outcome"] == "unscorable_archive" and out["few"]["scorable"] is False
    assert out["ok"]["class"] == "contract" and out["ok"]["tokens"] == 15


def test_caveat_archives_are_marked_counted_and_scored(tmp_path):
    """HF-014: an archive the arbiter accepted with caveats is scored like any other, and shown apart."""
    marker = {"decision": "accept_with_caveats", "judge_verdict": "partial", "whole_source": True, "hf014": True}
    run = _run(tmp_path, [{"id": "cav", "cls": "contract", "score": 0.95, "caveats": marker},
                          {"id": "old", "cls": "contract", "score": 0.6, "caveats": {**marker, "hf014": False}},
                          {"id": "clean", "cls": "contract", "score": 0.95}])
    report = gate.gate_report(run, Bars())
    out = {d["id"]: d for d in report["docs"]}
    assert out["cav"]["arbiter_caveats"] and out["cav"]["caveats_hf014"] and out["cav"]["outcome"] == "correct_archive"
    assert out["old"]["outcome"] == "wrong_archive" and not out["old"]["caveats_hf014"]
    assert "arbiter_caveats" not in out["clean"]
    assert report["arbiter_caveats"] == {"archives": 2, "hf014": 1, "docs": ["cav", "old"]}
    assert report["pooled"]["scorable"] == 3  # caveat archives stay in the score denominators


def test_a_run_without_caveat_archives_keeps_its_report_shape(tmp_path):
    assert "arbiter_caveats" not in gate.gate_report(_run(tmp_path, _docs(3)), Bars())


def test_judge_re_asks_are_counted_with_their_outcome(tmp_path):
    """HF-002 / HF-013: every re-ask ends recovered, parked (the second answer did not parse) or errored."""
    run = _run(tmp_path, [
        {"id": "ok", "cls": "contract", "score": 0.95,
         "reasks": {"completeness": {"asked": 1, "recovered": 1, "parked": 0}}},
        # a re-ask that raised (transport error, guard refusal): not recovered, not parked; HF-012 re-ran
        # the node and the document archived
        {"id": "both", "cls": "contract", "score": 0.95,
         "reasks": {"completeness": {"asked": 1, "recovered": 1}, "correctness": {"asked": 1, "recovered": 0}}},
        {"id": "parked", "cls": "contract", "stage": "review", "causes": ["judge_error"],
         "reasks": {"correctness": {"asked": 1, "recovered": 0, "parked": 1}}},
        {"id": "clean", "cls": "contract", "score": 0.95}])
    report = gate.gate_report(run, Bars())
    assert report["judge_reasks"] == {
        "documents": 3, "asked": 4, "recovered": 2, "parked": 1, "errored": 1,
        "by_judge": {"completeness": {"asked": 2, "recovered": 2, "parked": 0, "errored": 0},
                     "correctness": {"asked": 2, "recovered": 0, "parked": 1, "errored": 1}},
        "docs": ["ok", "both", "parked"]}
    block = report["judge_reasks"]
    assert block["asked"] == block["recovered"] + block["parked"] + block["errored"]
    out = {d["id"]: d for d in report["docs"]}
    assert out["ok"]["judge_reasks"] == {"completeness": {"asked": 1, "recovered": 1, "parked": 0}}
    assert out["both"]["judge_reasks"]["correctness"] == {"asked": 1, "recovered": 0, "parked": 0}
    assert "judge_reasks" not in out["clean"]
    assert report["pooled"]["judge_errors"] == 1  # the re-ask whose second answer failed too parked a document


def test_a_re_ask_made_by_a_document_that_ended_as_an_error_row_still_counts(tmp_path):
    """A pipeline abort the run returned (not raised) is an error item whose pred carries the counts (M2)."""
    run = _run(tmp_path, [
        {"id": "boom", "cls": "contract", "error": "pipeline failed",
         "reasks": {"completeness": {"asked": 1, "recovered": 0, "parked": 0}}},
        {"id": "fine", "cls": "contract", "score": 0.95}])
    report = gate.gate_report(run, Bars())
    boom = {d["id"]: d for d in report["docs"]}["boom"]
    assert boom["outcome"] == "crashed" and report["pooled"]["crashes"] == 1
    assert report["judge_reasks"]["docs"] == ["boom"]
    assert report["judge_reasks"]["errored"] == 1 and report["judge_reasks"]["asked"] == 1


def test_a_run_without_judge_re_asks_keeps_its_report_shape(tmp_path):
    assert "judge_reasks" not in gate.gate_report(_run(tmp_path, _docs(3)), Bars())


def test_bar_edge_is_inclusive(tmp_path):
    run = _run(tmp_path, [{"id": "edge", "cls": "contract", "score": 0.90}])
    assert gate.gate_report(run, Bars())["docs"][0]["outcome"] == "correct_archive"


def test_pooled_rates_and_pass(tmp_path):
    docs = _docs(39) + [{"id": "r", "cls": "contract", "stage": "review"}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["n"] == 40 and report["run_id"] == "slice"
    assert report["pooled"]["review_rate"] == pytest.approx(0.025)
    assert report["pooled"]["wrong_archive_rate"] == 0
    assert report["verdict"] == {"pass": True, "reasons": [], "warnings": []}
    assert report["bars"]["quality"] == 0.90 and report["bars"]["gated"][0] == "contract"
    cls = report["classes"]["contract"]
    assert cls["n"] == 40 and cls["gated"] is True and cls["tokens_per_doc"] == 15
    assert cls["correct_archive_rate"] == pytest.approx(39 / 40)


def test_wilson_upper_bounds(tmp_path):
    docs = _docs(39) + [{"id": "r", "cls": "contract", "stage": "review"}]
    pooled = gate.gate_report(_run(tmp_path, docs), Bars())["pooled"]
    z, k, n = 1.96, 1, 40
    p = k / n
    expected = (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)
    assert pooled["review_upper95"] == pytest.approx(expected)
    assert 0.0 < pooled["wrong_archive_upper95"] < 0.1  # 0 of 39 still has a non-zero upper bound


def test_wrong_archive_bar_fails(tmp_path):
    docs = _docs(29) + [{"id": "w", "cls": "contract", "score": 0.5}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["verdict"]["pass"] is False
    assert "wrong_archive_rate 0.033 > 0.02" in report["verdict"]["reasons"]


def test_review_bar_fails(tmp_path):
    docs = _docs(18) + [{"id": f"r{i}", "cls": "contract", "stage": "review"} for i in range(2)]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["verdict"]["pass"] is False
    assert "review_rate 0.100 > 0.05" in report["verdict"]["reasons"]


def test_mergers_are_reported_not_gated(tmp_path):
    docs = _docs(40) + [{"id": f"m{i}", "cls": "merger_agreement", "score": 0.2} for i in range(5)]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    merger = report["classes"]["merger_agreement"]
    assert merger["gated"] is False and merger["wrong_archive_rate"] == 1.0 and merger["n"] == 5
    assert report["pooled"]["wrong_archive_rate"] == 0 and report["pooled"]["review_rate"] == 0
    assert report["verdict"]["pass"] is True


def test_per_class_bar_applies_from_500(tmp_path):
    # contract: 2 wrong of 40 (0.05); two other gated classes are clean. Pooled 2/120 = 0.017.
    docs = (_docs(38) + [{"id": f"w{i}", "cls": "contract", "score": 0.5} for i in range(2)]
            + _docs(40, "corporate_record") + _docs(40, "correspondence"))
    run = _run(tmp_path, docs)
    below = gate.gate_report(run, Bars())
    assert below["n"] == 120 and below["classes"]["contract"]["wrong_archive_rate"] == pytest.approx(0.05)
    assert below["pooled"]["wrong_archive_rate"] == pytest.approx(2 / 120)
    assert below["verdict"]["pass"] is True  # pooled rate decides below slice 500

    above = gate.gate_report(run, Bars(per_class_from_n=100))
    assert above["verdict"]["pass"] is False
    assert any("contract" in r and "wrong_archive_rate" in r for r in above["verdict"]["reasons"])


def test_missing_items_are_crashes_and_fail(tmp_path):
    docs = _docs(39) + [{"id": "lost", "cls": "contract", "item": False}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    lost = next(d for d in report["docs"] if d["id"] == "lost")
    assert lost["stage"] == "crashed" and lost["outcome"] == "crashed" and lost["score"] is None
    assert report["pooled"]["crashes"] == 1
    assert report["verdict"]["pass"] is False and any("crash" in r for r in report["verdict"]["reasons"])


def test_errored_items_are_crashes(tmp_path):
    docs = _docs(39) + [{"id": "boom", "cls": "contract", "error": "RuntimeError: x"}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["pooled"]["crashes"] == 1 and report["verdict"]["pass"] is False


def test_duplicate_items_keep_latest(tmp_path):
    run = tmp_path / "dup"
    run.mkdir()
    (run / "dataset.jsonl").write_text(json.dumps(
        {"id": "d1", "expected_doc_class": "contract", "expected_fields": json.dumps(cuad())}) + "\n")
    first = {"item_id": "d1", "ok": True, "error": None, "pred": {"stage": "review", "_score": None}}
    last = {"item_id": "d1", "ok": True, "error": None, "pred": {"stage": "archived", "_score": 0.97}}
    (run / "items.jsonl").write_text(json.dumps(first) + "\n" + json.dumps(last) + "\n")
    report = gate.gate_report(run, Bars())
    assert report["n"] == 1 and report["docs"][0]["outcome"] == "correct_archive"
    assert report["pooled"]["review_rate"] == 0


def test_judge_error_fails(tmp_path):
    docs = _docs(39) + [{"id": "j", "cls": "contract", "stage": "review", "causes": ["judge_error"]}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["pooled"]["judge_errors"] == 1
    assert report["verdict"]["pass"] is False and any("judge_error" in r for r in report["verdict"]["reasons"])


def test_no_gated_documents_fails(tmp_path):
    report = gate.gate_report(_run(tmp_path, _docs(5, "merger_agreement")), Bars())
    assert report["pooled"]["review_rate"] is None and report["pooled"]["wrong_archive_rate"] is None
    assert report["pooled"]["review_upper95"] is None
    assert report["verdict"] == {"pass": False, "reasons": ["no gated documents"], "warnings": []}


def test_labelled_count_scopes_and_drops_templated():
    corp = {"expected_doc_class": "corporate_record", "expected_fields": json.dumps({
        "entity_name": "Acme", "record_type": "bylaws", "keywords": ["EX-3.1"],
        "subject_matter": "bylaws of Acme", "filing_number": "", "signatories": [],
        "gt_presence": {"entity_name": "present"}, "clause_count": "7"})}
    assert gate.labelled_count(corp, "corporate_record") == 2  # templated, blank, metadata and foreign keys are not labels
    claim = {"expected_fields": json.dumps({"claim_number": "C1", "denial_reasons": [], "document_name": "x"})}
    assert gate.labelled_count(claim, "insurance_claim") == 1
    assert gate.labelled_count({"expected_fields": ""}, "contract") == 0
    evidence = {"expected_fields": json.dumps({"document_name": "x", "label_evidence": "CUAD-annotated clauses: ..."})}
    # No CUAD map: SHF-016 scores the row on its field labels, so the gate counts them (the evidence
    # column is not a label). The raw count (hotfixed=False) only undoes SHF-015/019 drops.
    assert gate.labelled_count(evidence, "contract") == 1
    assert gate.labelled_count(evidence, "contract", hotfixed=False) == 1  # SHF-016 is not a raw/hotfixed split


def test_labelled_corporate_subclass_fields_count_as_the_dojo_scores_them():
    # A subsidiary list with one core label and a labelled subsidiaries list is scored on both,
    # so it is scorable; before, the count saw one label and called it unscorable.
    fields = {"entity_name": "Acme", "subsidiaries": ["Acme Ltd", "Acme GmbH"], "trustee": "",
              "registered_agent": None}
    row = {"expected_doc_class": "corporate_record", "expected_fields": json.dumps(fields)}
    assert gate.labelled_count(row, "corporate_record") == 2
    assert gate.labelled_count(row, "corporate_record", hotfixed=False) == 2
    assert {"trustee", "subsidiaries", "entity_name"} <= gate.scored_fields("corporate_record")
    assert "trustee" not in gate.scored_fields("correspondence")


def test_corpus_annotations_the_dojo_never_scores_are_not_labels(tmp_path):
    """A correspondence row whose only scored field is intent is unscorable, not a 4-label row."""
    annotated = {"intent": "update", "content_topic": "general_business", "sentiment_label": "neutral",
                 "sentiment_score": "0.0476", "keywords": ["email"], "subject_matter": "Correspondence concerning x"}
    row = {"expected_doc_class": "correspondence", "expected_fields": json.dumps(annotated)}
    assert gate.labelled_count(row, "correspondence") == 1
    with_sender = {**annotated, "sender": "A. Smith"}
    assert gate.labelled_count({"expected_fields": json.dumps(with_sender)}, "correspondence") == 2
    claim = {**LABELS["insurance_claim"], "content_topic": "auto", "sentiment_label": "negative"}
    assert gate.labelled_count({"expected_fields": json.dumps(claim)}, "insurance_claim") == 2
    (doc,) = gate.gate_report(_run(tmp_path, [{"id": "c0", "cls": "correspondence", "expected": annotated}]),
                              Bars())["docs"]
    assert doc["outcome"] == "unscorable_archive" and doc["labelled"] == 1


def test_contract_scored_on_cuad_units():
    row = {"expected_fields": json.dumps(cuad(gold=2))}
    assert gate.labelled_count(row, "contract") == len(CATEGORIES)  # the scored universe, not the gold count
    as_text = {"expected_fields": json.dumps({**cuad(gold=1), "cuad_clause_labels": json.dumps(cuad(1)["cuad_clause_labels"])})}
    assert gate.labelled_count(as_text, "contract") == len(CATEGORIES)  # E3 stores the labels as a JSON string
    assert gate.labelled_count({"expected_fields": cuad(gold=1)}, "contract") == len(CATEGORIES)  # dict expected_fields
    assert gate.labelled_count({"expected_fields": json.dumps(cuad(gold=0))}, "contract") == 0
    assert gate.labelled_count({"expected_fields": json.dumps({**cuad(), "cuad_clause_labels": {}})}, "contract") == 0
    assert gate.labelled_count({"expected_fields": json.dumps({**cuad(), "cuad_clause_labels": "{}"})}, "contract") == 0
    assert gate.labelled_count({"expected_fields": json.dumps({**cuad(), "cuad_clause_labels": "not json"})}, "contract") == 0


def test_merger_scored_on_maud_units():
    assert gate.labelled_count({"expected_fields": json.dumps(maud(gold=2))}, "merger_agreement") == 4
    assert gate.labelled_count({"expected_fields": json.dumps(maud(gold=0))}, "merger_agreement") == 0
    text = {"expected_fields": json.dumps({"maud_clause_labels": json.dumps(maud(1)["maud_clause_labels"])})}
    assert gate.labelled_count(text, "merger_agreement") == 4
    # SHF-020: a merger labelled on its subclass schema counts its entity labels, not MAUD units.
    assert gate.labelled_count({"expected_fields": json.dumps({"document_name": "x", "parties": ["A"]})},
                               "merger_agreement") == 2
    both = {**maud(gold=2), "document_name": "x", "parties": ["A"], "maud_clauses": ["Q0"]}
    assert gate.labelled_count({"expected_fields": json.dumps(both)}, "merger_agreement") == 2


def test_cuad_contract_is_scorable_only_with_gold_spans(tmp_path):
    run = _run(tmp_path, [
        {"id": "gold", "cls": "contract", "expected": cuad(gold=3), "score": 0.95},
        {"id": "empty", "cls": "contract", "expected": cuad(gold=0), "score": 0.95},
    ])
    out = {d["id"]: d for d in gate.gate_report(run, Bars())["docs"]}
    assert out["gold"]["outcome"] == "correct_archive" and out["gold"]["labelled"] == len(CATEGORIES)
    assert out["empty"]["outcome"] == "unscorable_archive" and out["empty"]["labelled"] == 0


def test_all_unscorable_archives_never_pass_blind(tmp_path):
    docs = [{"id": f"u{i}", "cls": "contract", "expected": cuad(gold=0)} for i in range(10)]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["pooled"]["wrong_archive_rate"] is None
    assert report["pooled"]["scorable"] == 0 and report["pooled"]["unscorable"] == 10
    assert report["verdict"]["pass"] is False
    assert "no scorable archives" in report["verdict"]["reasons"]


def test_review_only_slice_is_not_blind(tmp_path):
    docs = [{"id": f"r{i}", "cls": "contract", "stage": "review"} for i in range(2)]
    reasons = gate.gate_report(_run(tmp_path, docs), Bars())["verdict"]["reasons"]
    assert "no scorable archives" not in reasons  # no archives at all: the review bar speaks


def test_per_class_blind_class_fails_once_per_class_bars_apply(tmp_path):
    docs = [{"id": f"u{i}", "cls": "contract", "expected": cuad(gold=0)} for i in range(4)] + _docs(6, "correspondence")
    run = _run(tmp_path, docs)
    pooled_only = gate.gate_report(run, Bars())
    assert pooled_only["verdict"]["pass"] is True  # pooled has scorable archives; per-class bars are diagnostic
    per_class = gate.gate_report(run, Bars(per_class_from_n=10, min_scorable_per_class=0))
    assert per_class["verdict"]["pass"] is False
    assert "class contract no scorable archives" in per_class["verdict"]["reasons"]
    assert not any(r.startswith("class correspondence") for r in per_class["verdict"]["reasons"])
    assert not any(r.startswith("class merger") for r in per_class["verdict"]["reasons"])


def test_scorable_counts_and_unscorable_warnings(tmp_path):
    # 3 of 10 gated archives unscorable (0.3 > 0.25); the contract class is 3 of 4 unscorable.
    docs = ([{"id": f"u{i}", "cls": "contract", "expected": cuad(gold=0)} for i in range(3)]
            + _docs(1) + _docs(6, "correspondence"))
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["pooled"]["scorable"] == 7 and report["pooled"]["unscorable"] == 3
    assert report["classes"]["contract"]["scorable"] == 1 and report["classes"]["contract"]["unscorable"] == 3
    assert report["verdict"]["pass"] is True  # warnings never fail the slice
    warnings = report["verdict"]["warnings"]
    assert any(w.startswith("unscorable share 0.300") for w in warnings)
    assert any(w.startswith("class contract unscorable share 0.750") for w in warnings)
    assert not any(w.startswith("class correspondence") for w in warnings)


def test_no_warning_at_or_below_the_unscorable_share(tmp_path):
    docs = [{"id": "u", "cls": "contract", "expected": cuad(gold=0)}] + _docs(3)  # 1 of 4 = 0.25, pooled and per class
    assert gate.gate_report(_run(tmp_path, docs), Bars())["verdict"]["warnings"] == []


def test_merger_unscorable_does_not_warn_or_gate(tmp_path):
    docs = _docs(8) + [{"id": f"m{i}", "cls": "merger_agreement", "expected": maud(0)} for i in range(5)]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    assert report["verdict"] == {"pass": True, "reasons": [], "warnings": []}
    assert report["classes"]["merger_agreement"]["unscorable"] == 5


def test_load_bars_defaults_to_the_committed_config(tmp_path):
    bars = gate.load_bars()
    assert bars == Bars()
    custom = tmp_path / "b.yaml"
    custom.write_text("quality: 0.8\ngated: [contract]\n")
    loaded = gate.load_bars(custom)
    assert loaded.quality == 0.8 and loaded.gated == ("contract",) and loaded.review_max == 0.05
    custom.write_text("qualty: 0.8\n")
    with pytest.raises(ValueError, match="qualty"):
        gate.load_bars(custom)


def test_per_class_minimum_of_scorable_archives(tmp_path):
    """From the per-class slice size, a gated class with too few scorable archives fails (corporate, dojo#164)."""
    docs = (_docs(30) + _docs(25, "correspondence")
            + [{"id": f"c{i}", "cls": "corporate_record"} for i in range(5)])
    run = _run(tmp_path, docs)
    above = gate.gate_report(run, Bars(per_class_from_n=50, min_scorable_per_class=20))
    reasons = above["verdict"]["reasons"]
    assert "class corporate_record has 5 scorable archives < 20" in reasons
    assert not any(r.startswith("class contract has") or r.startswith("class correspondence has") for r in reasons)
    below = gate.gate_report(run, Bars(per_class_from_n=500, min_scorable_per_class=20))
    assert not any("scorable archives <" in r for r in below["verdict"]["reasons"] + below["verdict"]["warnings"])


def test_committed_bars_set_the_scorable_minimum():
    assert gate.load_bars().min_scorable_per_class == 20


def test_an_absent_gated_class_fails_the_scorable_minimum(tmp_path):
    """A 500-document slice with no corporate records must not pass the per-class minimum (#311 review)."""
    docs = _docs(30) + _docs(25, "correspondence") + _docs(25, "insurance_claim")
    reasons = gate.gate_report(_run(tmp_path, docs), Bars(per_class_from_n=50, min_scorable_per_class=20))["verdict"]["reasons"]
    assert "class corporate_record has 0 scorable archives < 20" in reasons
    assert not any(r.startswith(("class contract has", "class insurance_claim has")) for r in reasons)


def test_a_scorable_archive_the_scorer_cannot_score_fails_the_gate(tmp_path, monkeypatch):
    """Enough labels but no score is a scorer failure, not an unscorable archive (#311 review)."""
    docs = _docs(9) + [{"id": "lost", "cls": "contract", "score": None}]
    report = gate.gate_report(_run(tmp_path, docs), Bars())
    lost = next(d for d in report["docs"] if d["id"] == "lost")
    assert lost["outcome"] == "unscorable_archive" and lost["scorer_failed"] is True
    assert "1 archive(s) with enough labels that the scorer could not score" in report["verdict"]["reasons"]


def test_load_bars_rejects_a_duplicate_key(tmp_path):
    """A repeated bar would silently take the later, possibly looser, value (#311 review)."""
    custom = tmp_path / "b.yaml"
    custom.write_text("quality: 0.9\nquality: 0.5\n")
    with pytest.raises(ValueError, match="duplicate bar key 'quality'"):
        gate.load_bars(custom)


def test_a_stale_hub_label_is_no_label_under_shf015(tmp_path):
    """SHF-015: the headline does not score a heuristic intent no overlay supplied, so the gate does
    not count it toward ``min_labelled``; an interim correction makes it a label again."""
    fields = {"sender": "A. Smith", "intent": "payment_demand", "intent_source": "heuristic"}
    row = {"expected_doc_class": "correspondence", "expected_fields": json.dumps(fields)}
    assert gate.labelled_count(row, "correspondence") == 1
    reviewed = {**row, "interim_labels": {"fields": ["intent"], "overlay_sha256": "x"}}
    assert gate.labelled_count(reviewed, "correspondence") == 2
    llm = {"expected_fields": json.dumps({**fields, "intent_source": "llm_zero_shot"})}
    assert gate.labelled_count(llm, "correspondence") == 2
    (doc,) = gate.gate_report(_run(tmp_path, [{"id": "c0", "cls": "correspondence", "expected": fields}]),
                              Bars())["docs"]
    assert doc["outcome"] == "unscorable_archive" and doc["labelled"] == 1


def test_the_gate_report_names_its_headline_basis(tmp_path):
    from mailroom_sandbox import scoring_hotfixes as sh

    report = gate.gate_report(_run(tmp_path, _docs(2)), Bars())
    assert report["headline_basis"] == sh.headline_basis()
    assert "SHF-015" in report["scoring_hotfixes"] and report["scoring_hotfixes"] == sorted(sh.current_ids())


def test_shf015_records_the_label_count_before_the_drop_and_pools_the_documents_it_made_unscorable(tmp_path):
    """A document whose stale intent was its second label is unscorable now; the report says so."""
    stale = {"sender": "A. Smith", "intent": "payment_demand", "intent_source": "heuristic"}
    kept = {**stale, "intent_source": "llm_zero_shot"}
    report = gate.gate_report(_run(tmp_path, [{"id": "s0", "cls": "correspondence", "expected": stale},
                                              {"id": "k0", "cls": "correspondence", "expected": kept},
                                              {"id": "m0", "cls": "contract"}]), Bars())
    docs = {d["id"]: d for d in report["docs"]}
    assert docs["s0"]["labelled"] == 1 and docs["s0"]["labelled_raw"] == 2
    assert docs["s0"]["outcome"] == "unscorable_archive"
    assert "labelled_raw" not in docs["k0"] and docs["k0"]["outcome"] == "correct_archive"
    assert "labelled_raw" not in docs["m0"]
    assert report["classes"]["correspondence"]["unscorable_by_shf015"] == 1
    assert report["classes"]["contract"]["unscorable_by_shf015"] == 0
    assert report["pooled"]["unscorable_by_shf015"] == 1


def test_shf015_pool_ignores_a_document_unscorable_for_another_reason(tmp_path):
    """A document short of labels before and after the drop, or whose scorer failed, is not SHF-015's."""
    few = {"intent": "payment_demand", "intent_source": "heuristic"}  # 1 label raw, 0 after: unscorable either way
    report = gate.gate_report(_run(tmp_path, [{"id": "f0", "cls": "correspondence", "expected": few}]), Bars())
    assert report["docs"][0]["outcome"] == "unscorable_archive"
    assert report["pooled"]["unscorable_by_shf015"] == 0


def test_the_rendered_gate_summary_names_the_documents_shf015_made_unscorable(tmp_path):
    from mailroom_sandbox.job.gate_render import render_markdown

    stale = {"sender": "A. Smith", "intent": "payment_demand", "intent_source": "heuristic"}
    kept = {**stale, "intent_source": "llm_zero_shot"}
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    report = gate.gate_report(_run(tmp_path / "a", [{"id": "s0", "cls": "correspondence", "expected": stale},
                                                    {"id": "k0", "cls": "correspondence", "expected": kept}]), Bars())
    md = render_markdown(report)
    assert "SHF-015" in md and "1 archived document" in md and "correspondence 1" in md
    clean = gate.gate_report(_run(tmp_path / "b", [{"id": "k0", "cls": "correspondence", "expected": kept}]), Bars())
    assert "SHF-015" not in render_markdown(clean)


@pytest.mark.parametrize("item", [
    {"error": "x", "pred": "boom"}, {"error": "x", "pred": ["a"]}, {"ok": False, "pred": 3},
    {"error": "x", "pred": None}])
def test_an_error_row_with_a_malformed_pred_stays_crashed(item):
    """The base returned ``crashed`` before touching ``pred``; the re-ask read must not raise first."""
    status = gate._status({"row": {"id": "d", "expected_doc_class": "contract"}, "item": item}, Bars())
    assert status["outcome"] == "crashed" and "judge_reasks" not in status


@pytest.mark.parametrize("asked", ["x", "1.5", [1], float("inf"), float("nan")])
def test_a_malformed_re_ask_count_is_skipped_not_raised(asked):
    pred = {"stage": "review", "judge_reasks": {"completeness": {"asked": asked},
                                                "correctness": {"asked": 1, "recovered": 1}}}
    status = gate._status({"row": {"id": "d", "expected_doc_class": "contract"}, "item": {"pred": pred}}, Bars())
    assert status["judge_reasks"] == {"correctness": {"asked": 1, "recovered": 1, "parked": 0}}


@pytest.mark.parametrize("asked", [-1, 1.5, True])
def test_a_negative_fractional_or_boolean_re_ask_count_is_skipped(asked):
    """``int()`` would accept these and understate or flip the totals."""
    pred = {"stage": "review", "judge_reasks": {"completeness": {"asked": asked},
                                                "correctness": {"asked": 2.0, "recovered": 2}}}
    status = gate._status({"row": {"id": "d", "expected_doc_class": "contract"}, "item": {"pred": pred}}, Bars())
    assert status["judge_reasks"] == {"correctness": {"asked": 2, "recovered": 2, "parked": 0}}


@pytest.mark.parametrize("pred", ["boom", ["a"], 3])
def test_an_ok_row_with_a_malformed_pred_is_crashed_not_archived(pred):
    """A corrupted prediction must not count as an archive (a silent wrong outcome)."""
    status = gate._status({"row": {"id": "d", "expected_doc_class": "contract"},
                           "item": {"ok": True, "pred": pred}}, Bars())
    assert status["outcome"] == "crashed" and status["stage"] == "crashed"


def test_errored_never_goes_negative_on_inconsistent_counts():
    status = {"id": "d", "judge_reasks": {"completeness": {"asked": 1, "recovered": 1, "parked": 1}}}
    block = gate._judge_reask_block([status])
    assert block["errored"] == 0 and block["by_judge"]["completeness"]["errored"] == 0


def _stop(reason, outcome="human_review"):
    return {"reason": reason, "outcome": outcome, "node": "arbiter", "proposed": "retry_extract",
            "calls": 9, "retries": 2, "spend_usd": 0.0}


def test_the_gate_counts_governor_stops_by_reason(tmp_path):
    run = _run(tmp_path, [
        {"id": "r1", "cls": "contract", "stage": "review", "causes": ["arbiter_escalated"],
         "governor_stop": _stop("retry_budget")},
        {"id": "r2", "cls": "contract", "stage": "review", "governor_stop": _stop("call_budget")},
        {"id": "a1", "cls": "contract", "score": 0.95, "governor_stop": _stop("retry_budget", "archive_with_caveats")},
        {"id": "s1", "cls": "contract", "score": 0.95, "governor_skips": {"classify_retry": 1}},
        {"id": "clean", "cls": "contract", "score": 0.95}])
    block = gate.gate_report(run, Bars())["governor"]
    assert block["stops"] == {"call_budget": {"human_review": 1},
                              "retry_budget": {"archive_with_caveats": 1, "human_review": 1}}
    assert block["skipped_classify_retries"] == 1 and block["duplicates"] == {}
    assert block["docs"] == ["r1", "r2", "a1", "s1"]
    out = {d["id"]: d for d in gate.gate_report(run, Bars())["docs"]}
    assert out["r1"]["governor_stop"] == {"reason": "retry_budget", "outcome": "human_review"}
    assert "governor_stop" not in out["clean"]


def test_a_governor_stop_is_its_own_cause(tmp_path):
    run = _run(tmp_path, [
        {"id": "r1", "cls": "contract", "stage": "review", "causes": ["arbiter_escalated"],
         "governor_stop": _stop("retry_budget")},
        {"id": "r2", "cls": "contract", "stage": "review", "causes": ["near_empty"],
         "governor_stop": {**_stop("near_empty"), "node": "intake", "proposed": None}}])
    out = {d["id"]: d for d in gate.gate_report(run, Bars())["docs"]}
    assert out["r1"]["cause"] == "governor:retry_budget"
    assert out["r2"]["cause"] == "input:near_empty"


def test_duplicates_are_counted_in_the_gate(tmp_path):
    run = _run(tmp_path, [
        {"id": "e1", "cls": "contract", "score": 0.95, "duplicate_of": {"doc_id": "d0", "kind": "exact", "similarity": 1.0}},
        {"id": "n1", "cls": "contract", "score": 0.95, "duplicate_of": {"doc_id": "d0", "kind": "near", "similarity": 0.95}},
        {"id": "n2", "cls": "contract", "score": 0.95, "duplicate_of": {"doc_id": "d1", "kind": "near", "similarity": 0.93}}])
    block = gate.gate_report(run, Bars())["governor"]
    assert block["duplicates"] == {"exact": 1, "near": 2} and block["stops"] == {}


def test_a_run_without_the_governor_keeps_its_report_shape(tmp_path):
    assert "governor" not in gate.gate_report(_run(tmp_path, _docs(3)), Bars())


def test_evidence_check_drops_are_counted(tmp_path):
    """HF-029 (job.evidence_check): the items it dropped, and the reads it left alone, per document."""
    run = _run(tmp_path, [
        {"id": "a", "cls": "contract", "extracted": {"cuad_clauses": ["x"],
                                                     "_evidence_dropped": {"cuad_clauses": ["F1", "F2"]}}},
        {"id": "b", "cls": "contract", "stage": "review",
         "extracted": {"_evidence_dropped": {"cuad_clauses": ["F"], "claim_checklist": ["G"]}}},
        {"id": "c", "cls": "contract", "extracted": {"cuad_clauses": ["F"], "_evidence_skipped": "would_empty"}},
        {"id": "d", "cls": "contract"},
        {"id": "e", "cls": "contract", "error": "boom", "extracted": {"_evidence_dropped": {"cuad_clauses": ["F"]}}},
        {"id": "f", "cls": "contract", "extracted": {"_evidence_dropped": "garbled"}},
        {"id": "g", "cls": "contract", "extracted": {"cuad_clauses": ["F"], "_evidence_skipped": "pages"}},
    ])
    report = gate.gate_report(run, Bars())
    out = {d["id"]: d for d in report["docs"]}
    assert out["a"]["evidence_dropped"] == {"cuad_clauses": 2}
    assert out["b"]["evidence_dropped"] == {"claim_checklist": 1, "cuad_clauses": 1}
    assert out["c"]["evidence_skipped"] == "would_empty" and out["g"]["evidence_skipped"] == "pages"
    assert not {"evidence_dropped", "evidence_skipped"} & (set(out["d"]) | set(out["e"]) | set(out["f"]))
    assert report["evidence_check"] == {"dropped": {"claim_checklist": 1, "cuad_clauses": 3},
                                        "skipped": {"pages": 1, "would_empty": 1},
                                        "by_class": {"contract": {"claim_checklist": 1, "cuad_clauses": 3}},
                                        "docs": ["a", "b", "c", "g"]}


def test_a_run_without_the_evidence_check_keeps_its_report_shape(tmp_path):
    assert "evidence_check" not in gate.gate_report(_run(tmp_path, _docs(3)), Bars())


def test_contract_without_a_cuad_universe_counts_its_field_labels():
    """SHF-016: an empty CUAD map leaves the row scored on its field labels, so the gate counts those."""
    fields = {"cuad_clause_labels": {}, "parties": ["Acme Corp", "Beta LLC"], "agreement_date": "2005-01-04",
              "governing_law": "", "label_evidence": "x"}
    row = {"expected_doc_class": "contract", "expected_fields": json.dumps(fields)}
    assert gate.cuad_unlabeled(row, "contract") is True
    assert gate.labelled_count(row, "contract") == 2  # parties, agreement_date; blank and evidence are not labels
    assert gate.labelled_count(row, "contract", hotfixed=False) == 2  # labelled_raw attributes SHF-015/019 only
    labelled = {**fields, "cuad_clause_labels": cuad(gold=1)["cuad_clause_labels"]}
    with_cuad = {"expected_doc_class": "contract", "expected_fields": json.dumps(labelled)}
    assert gate.cuad_unlabeled(with_cuad, "contract") is False
    # SHF-021: entity labels beside a CUAD universe score on the contract schema, so those count
    assert gate.labelled_count(with_cuad, "contract") == 2
    assert gate.labelled_count({"expected_fields": json.dumps(cuad(gold=1))}, "contract") == len(CATEGORIES)
    assert gate.cuad_unlabeled({"expected_fields": json.dumps({"maud_clause_labels": {}})}, "merger_agreement") is False


def test_doc_cost_prices_a_one_model_document_call_by_call():
    """Cost audit finding 6: a slot's average call put a 50k judge call on the base tier."""
    from mailroom_sandbox.job.metrics import call_cost

    flash = "qwen/qwen3.7-flash"
    item = {"usage_by_agent": {"judge": {"models": [flash], "calls": 2, "prompt_tokens": 60_000,
                                         "completion_tokens": 1_600}},
            "call_usage": [[50_000, 800, 40_000, 0], [10_000, 800]]}
    exact = call_cost(flash, 50_000, 800, cached_tokens=40_000) + call_cost(flash, 10_000, 800)
    assert gate.doc_cost(item) == pytest.approx(exact)
    item.pop("call_usage")
    assert gate.doc_cost(item) == pytest.approx(call_cost(flash, 60_000, 1_600, calls=2))


def test_doc_cost_prices_call_by_call_only_when_every_slot_names_the_one_model():
    """Review case D: a slot with calls but no model name may have run on a dearer model, so its rows
    are not priced at the one named model (0.325x of the bill); the per-slot path cannot price it."""
    flash = "qwen/qwen3.7-flash"
    item = {"usage_by_agent": {"spec": {"models": [flash], "calls": 1, "prompt_tokens": 20_000,
                                        "completion_tokens": 500},
                               "x": {"models": [], "calls": 1, "prompt_tokens": 100_000, "completion_tokens": 2_000}},
            "call_usage": [[20_000, 500], [100_000, 2_000]]}
    assert gate.doc_cost(item) is None
