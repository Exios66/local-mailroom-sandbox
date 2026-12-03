"""Extraction quality gate: question set, Decisions request, specialist handoff, calibration."""

from __future__ import annotations

import importlib.util
import json

import pytest

from mailroom_sandbox import decision_backends as db
from mailroom_sandbox.eval import agents
from mailroom_sandbox.job.checkpoint import RunStore
from mailroom_sandbox.job.preflight import extraction_handoff_map
from mailroom_sandbox.job.spec import run_dir
from mailroom_sandbox.paths import repo_root

CLASSES = ("insurance_claim", "corporate_record", "correspondence", "contract", "merger_agreement")
STEM = "extraction_gate_v1.0.0"


def _script(name):
    spec = importlib.util.spec_from_file_location(name, repo_root() / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_question_set_covers_all_five_classes():
    """Question set covers all five classes."""
    qset = db.load_question_set(STEM)
    assert qset["kind"] == db.EXTRACTION_GATE
    assert set(qset["fields"]) == set(CLASSES)
    for cls in CLASSES:
        questions = db.gate_questions(qset, cls)
        assert questions["verdict"]["type"] == "choice" and "accept" in questions["verdict"]["criteria"]
        assert all(q["type"] == "noul" for k, q in questions.items() if k != "verdict")
        assert all("{" not in q["instructions"] for q in questions.values() if q["type"] == "noul")


def test_contract_and_merger_ask_entities_and_native_questions():
    """Contract and merger ask entities and native questions."""
    qset = db.load_question_set(STEM)
    assert {"parties", "governing_law", "effective_date", "cuad_clauses"} <= set(qset["fields"]["contract"])
    assert {"parties", "governing_law", "merger_consideration", "maud_clauses"} <= set(qset["fields"]["merger_agreement"])


def test_gate_set_needs_an_accept_option(tmp_path, monkeypatch):
    """Gate set needs an accept option."""
    (tmp_path / "bad.yaml").write_text("kind: extraction_gate\nverdict: {criteria: {a: x, b: y}}\n"
                                       "fields: {contract: {parties: p}}\nfield_instructions: '{field}'\n")
    monkeypatch.setattr(db, "decisions_dir", lambda: tmp_path)
    with pytest.raises(ValueError, match="accept"):
        db.load_question_set("bad")


def test_handoff_drops_private_keys():
    """Handoff drops private keys."""
    out = db.extraction_handoff("contract", {"parties": ["A"], "_raw": "x", "_parse_error": False})
    assert out == {"doc_type": "contract", "fields": {"parties": ["A"]}}
    assert db.extraction_handoff("contract", None)["available"] is False


def test_decide_extraction_parses_answers(monkeypatch):
    """Decide extraction parses answers."""
    seen = {}

    def fake_post(body, *, timeout, attempts):
        seen.update(body)
        return {"model": "openai/gpt-6-luna-decisions", "usage": {"input_tokens": 900, "output_tokens": 0},
                "answers": {"verdict": {"choice": "retry_extraction",
                                        "probabilities": {"accept": 0.2, "retry_extraction": 0.7, "human_review": 0.1}},
                            "field__parties": {"noul": 0.3}, "field__governing_law": {"noul": 0.9}}}

    monkeypatch.setattr(db, "_post_decision", fake_post)
    qset = db.load_question_set(STEM)
    long_doc = "x" * 300_000
    out = db.decide_extraction(long_doc, {"doc_type": "merger_agreement", "fields": {"parties": []}},
                               model="openai/gpt-6-luna-decisions", qset=qset)
    assert out["verdict"] == "retry_extraction" and out["accept_probability"] == 0.2
    assert out["human_review_probability"] == 0.1
    assert out["field_support"] == {"parties": 0.3, "governing_law": 0.9}
    assert out["truncated"] and out["input_chars"] == qset["max_input_chars_by_class"]["merger_agreement"]
    assert set(seen["state"]) == {"document", "extraction_handoff"}
    assert "field__maud_clauses" in seen["questions"]


def test_decide_extraction_refuses_chat_model():
    """Decide extraction refuses chat model."""
    with pytest.raises(ValueError):
        db.decide_extraction("doc", {"doc_type": "contract"}, model="openai/gpt-6-luna", qset=db.load_question_set(STEM))


def _specialist_run(run_id, *, task="contracts_specialist", mock=False, state="done", items=()):
    store = RunStore(run_dir(run_id))
    store.dir.mkdir(parents=True, exist_ok=True)
    store.write_lock({"run_id": run_id, "task": task, "spec_hash": "a" * 64, "job": {"mock": mock}})
    for item in items:
        store.append_item(item)
    store.write_checkpoint(state=state, cursor=len(items), total=len(items))
    return store


def test_handoff_map_from_real_specialist_runs(job_data_dir):
    """Handoff map from real specialist runs."""
    _specialist_run("spec-a", items=[{"item_id": "D1", "ok": True, "pred": {"parties": ["A"]}},
                                     {"item_id": "D2", "ok": False, "pred": None},
                                     {"item_id": "D3", "ok": True, "pred": {"_parse_error": True}}])
    _specialist_run("spec-b", task="correspondence_specialist",
                    items=[{"item_id": "D4", "ok": True, "pred": {"intent": "inform"}}])
    out = extraction_handoff_map(["spec-a", "spec-b"])
    assert out == {"D1": {"doc_type": "contract", "fields": {"parties": ["A"]}},
                   "D4": {"doc_type": "correspondence", "fields": {"intent": "inform"}}}


@pytest.mark.parametrize("kwargs, match", [({"mock": True}, "mock"), ({"state": "failed"}, "finished"),
                                           ({"task": "sorter"}, "not a specialist")])
def test_handoff_map_refuses_mock_unfinished_and_non_specialist(job_data_dir, kwargs, match):
    """Handoff map refuses mock unfinished and non specialist."""
    _specialist_run("spec-x", items=[{"item_id": "D1", "ok": True, "pred": {"parties": ["A"]}}], **kwargs)
    with pytest.raises(ValueError, match=match):
        extraction_handoff_map("spec-x")


def test_gate_is_a_registered_task():
    """Gate is a registered task."""
    from mailroom_sandbox.job.spec import known_tasks

    assert "extraction_gate" in agents.SPECS and "extraction_gate" in known_tasks()


def test_score_pairs_the_answer_with_the_dojo_score(monkeypatch):
    """Score pairs the answer with the dojo score."""
    monkeypatch.setattr(agents, "_locked_reviewer", lambda: {"handoff": {"D1": {"doc_type": "correspondence",
                                                                                   "fields": {"intent": "inform"}}}})
    monkeypatch.setattr(agents, "_score_extract", lambda row, pred: {"overall_extraction_score": 0.75, "scoring_method": "suite"})
    out = agents._score_extraction_gate({"id": "D1"}, {"accept_probability": 0.6, "verdict": "accept"})
    assert out == {"accept_probability": 0.6, "verdict": "accept", "extraction_score": 0.75,
                   "scoring_method": "suite", "doc_type": "correspondence"}


def test_calibration_metrics():
    """Calibration metrics."""
    gate = _script("extraction_gate")
    assert gate.auroc([0.9, 0.8, 0.2], [True, True, False]) == 1.0
    assert gate.auroc([0.5, 0.5], [True, False]) == 0.5
    assert gate.auroc([0.5], [True]) is None
    cut = gate.cutoff_for_precision([0.9, 0.8, 0.7, 0.1], [True, True, False, False], 0.9)
    assert cut["cutoff"] == 0.8 and cut["precision"] == 1.0 and cut["recall"] == 1.0


def test_baseline_sampling_is_stratified_and_needs_truth():
    """Baseline sampling is stratified and needs truth."""
    gate = _script("extraction_gate")
    rows = [{"id": f"D{i}", "expected_doc_class": "correspondence", "expected_subclass": sub,
             "expected_fields": {"gt_presence": json.dumps({"intent": "populated"})}}
            for i, sub in enumerate(["email"] * 10 + ["memo"] * 2)]
    picked = gate.stratified(rows, 4, seed=42)
    assert sorted(r["expected_subclass"] for r in picked) == ["email", "email", "memo", "memo"]
    assert gate.has_truth(rows[0])
    assert not gate.has_truth({"expected_doc_class": "contract", "expected_fields": {"cuad_clause_labels": "{}"}})


def test_spend_estimator_prices_condensed_below_v15():
    """Spend estimator prices condensed below v15."""
    est = _script("estimate_spend")
    base = {"run_id": "x", "task": "isolated", "engine": {"model": "qwen/qwen3.7-flash"}, "job": {}}
    assert est._sorter_prompt_chars({**base, "prompt": {"agents": {"sorter": {"file": "sorter_condensed_v1"}}}}) \
        < est._sorter_prompt_chars(base)


def _row(doc_id, cls, sub, n, text=None):
    return {"id": doc_id, "expected_doc_class": cls, "expected_subclass": sub,
            "doc_text": text or (doc_id + " ") * max(1, n // (len(doc_id) + 1))}


def test_short_first_covers_every_subclass_and_leans_short():
    """Round-2 sampler covers every subclass and draws its shorter half first."""
    eg = _script("extraction_gate")
    rows = [_row(f"{s}{i:02d}", "insurance_claim", s, 100 * (i + 1)) for s in ("a", "b", "c") for i in range(20)]
    picked = eg.short_first(rows, 15, 42)
    assert {r["expected_subclass"] for r in picked} == {"a", "b", "c"}
    median = sorted(len(r["doc_text"]) for r in rows)[len(rows) // 2]
    assert all(len(r["doc_text"]) <= median for r in picked)
    assert picked == eg.short_first(rows, 15, 42)


def test_text_key_folds_whitespace_and_case():
    """Text key folds whitespace and case."""
    eg = _script("extraction_gate")
    assert eg.text_key("Hello  World\n") == eg.text_key("hello world")
    assert eg.text_key("hello world") != eg.text_key("hello there")


def test_round2_rules():
    """Round-2 rules: mergers exclude other, contracts and mergers sampled representatively."""
    eg = _script("extraction_gate")
    assert "other" in eg.EXCLUDE_SUBCLASSES["merger_agreement"]
    assert eg.REPRESENTATIVE == {"contract", "merger_agreement"}
    assert set(eg.ROUND2) == set(eg.CLASSES)
    assert eg.ROUND2["merger_agreement"] < eg.ROUND2["contract"] < eg.ROUND2["corporate_record"] < eg.ROUND2["insurance_claim"]


def test_round2_inputs_never_repeat_collected_documents():
    """Round-2 inputs share no id or text with the baseline inputs."""
    eg = _script("extraction_gate")
    handoff = repo_root() / "data" / "runtime" / "handoff"
    r2, base = handoff / "gate-train-r2.jsonl", handoff / "gate-train.jsonl"
    if not (r2.is_file() and base.is_file()):
        pytest.skip("round-2 inputs not built in this checkout")
    new, old = eg._lines(r2), eg._lines(base)
    assert not {r["id"] for r in new} & {r["id"] for r in old}
    assert not {eg.text_key(r["doc_text"]) for r in new} & {eg.text_key(r["doc_text"]) for r in old}
    assert len({eg.text_key(r["doc_text"]) for r in new}) == len(new)


def test_v1_2_0_judges_key_fields_only():
    """1.2.0: per-class verdict scope, no ungrounded questions, insurance date_filed asked."""
    qset = db.load_question_set("extraction_gate_v1.2.0")
    for cls in CLASSES:
        questions = db.gate_questions(qset, cls)
        assert qset["verdict"]["class_scope"][cls] in questions["verdict"]["instructions"]
        for field in qset["fields"][cls]:
            assert field in qset["verdict"]["class_scope"][cls], (cls, field)
    for cls in ("correspondence", "corporate_record"):
        assert not {"subject_matter", "keywords"} & set(qset["fields"][cls])
    assert "maud_clauses" not in qset["fields"]["merger_agreement"]
    assert "date_filed" in qset["fields"]["insurance_claim"]
    labels = ("governance_rules", "entity_formation", "corporate_action_approval", "authority_delegation", "investor_rights")
    assert all(label in qset["fields"]["corporate_record"]["intent"] for label in labels)
    # 1.1.0 has no class scope: its verdict text is unchanged.
    old = db.load_question_set("extraction_gate_v1.1.0")
    assert db.gate_questions(old, "contract")["verdict"]["instructions"] == old["verdict"]["instructions"]


def test_key_field_target_drops_ungrounded_fields():
    """The key-field target is the asked fields minus the template-metadata ones."""
    eg = _script("extraction_gate")
    qset = db.load_question_set("extraction_gate_v1.1.0")
    assert "subject_matter" not in eg.key_fields(qset, "correspondence")
    assert "intent" in eg.key_fields(qset, "correspondence")
    assert eg.key_fields(None, "contract") == set()


def test_v1_3_0_asks_the_rule_of_the_documents_own_template():
    """1.3.0: a subclass rule replaces the class rule for that field only; unknown subclass: class rules."""
    qset = db.load_question_set("extraction_gate_v1.3.0")
    cls = db.gate_questions(qset, "insurance_claim")
    inpatient = db.gate_questions(qset, "insurance_claim", "inpatient")
    assert set(inpatient) == set(cls)  # same questions, different rules
    assert "Claim period start" in inpatient["field__date_of_loss"]["instructions"]
    assert "Part D" not in inpatient["field__date_filed"]["instructions"]
    assert inpatient["field__claim_number"] == cls["field__claim_number"]  # no subclass rule: class rule
    assert db.gate_questions(qset, "insurance_claim", "no-such-template") == cls
    assert "[REDACTED]" in db.gate_questions(qset, "insurance_claim", "property")["field__policy_number"]["instructions"]
    board = db.gate_questions(qset, "corporate_record", "board_resolution")["field__intent"]["instructions"]
    assert "corporate_action_approval" in board and "entity_formation" not in board


def test_v1_3_0_has_a_rule_for_every_insurance_template_and_record_kind():
    qset = db.load_question_set("extraction_gate_v1.3.0")
    subs = qset["subclass_fields"]
    assert set(subs["insurance_claim"]) == {"auto", "property", "inpatient", "outpatient", "carrier", "pde"}
    for sub, rules in subs["insurance_claim"].items():
        assert {"insurer", "date_of_loss", "date_filed", "claimed_amount", "claim_type"} <= set(rules), sub
        assert set(rules) <= set(qset["fields"]["insurance_claim"]), sub  # never adds a question
    assert set(subs["corporate_record"]) == {"articles_of_incorporation", "charter_amendment", "board_resolution", "bylaws",
                                             "officer_certificate", "indenture", "rights_instrument",
                                             "powers_of_attorney", "subsidiary_list", "other"}
    labels = {"entity_formation", "corporate_action_approval", "governance_rules", "investor_rights",
              "authority_delegation", "other"}
    for sub, rules in subs["corporate_record"].items():
        assert sum(f'"{lab}"' in rules["intent"] for lab in labels) == 1, sub  # exactly one label per kind


def test_gate_subclass_from_handoff_else_labelled_row(monkeypatch):
    seen = {}

    def fake(text, handoff, **kw):
        seen["subclass"] = kw.get("subclass")
        return {}

    monkeypatch.setattr(db, "decide_extraction", fake)
    monkeypatch.setattr(agents, "_locked_reviewer", lambda: {"backend": "decisions", "question_set": {"x": 1}, "model": "m"})
    row = {"id": "d1", "doc_text": "t", "expected_subclass": "carrier"}
    monkeypatch.setattr(agents, "_gate_handoff", lambda r: {"doc_type": "insurance_claim", "fields": {}})
    agents._live_extraction_gate(row)
    assert seen["subclass"] == "carrier"
    monkeypatch.setattr(agents, "_gate_handoff", lambda r: {"doc_type": "insurance_claim", "fields": {}, "doc_subclass": "pde"})
    agents._live_extraction_gate(row)
    assert seen["subclass"] == "pde"
    assert db.extraction_handoff("insurance_claim", {"a": 1}, "pde")["doc_subclass"] == "pde"
    assert "doc_subclass" not in db.extraction_handoff("insurance_claim", {"a": 1})


def test_round_files_match_the_tag_exactly(tmp_path):
    """Round r2's files never include r20's."""
    eg = _script("extraction_gate")
    handoff = tmp_path / "data" / "runtime" / "handoff"
    handoff.mkdir(parents=True)
    for name in ("gate-train-r2.jsonl", "gate-train-r2-contract.jsonl", "gate-train-r20.jsonl",
                 "gate-train-r20-contract.jsonl", "gate-train.jsonl"):
        (handoff / name).write_text("")
    assert [p.name for p in eg.round_files(tmp_path, "train", "r2")] == [
        "gate-train-r2-contract.jsonl", "gate-train-r2.jsonl"]


def test_expand_refuses_to_rebuild_a_round_and_keeps_its_files(tmp_path, monkeypatch, capsys):
    """An existing round is not deleted or rebuilt without --overwrite; a bad --count deletes nothing."""
    import argparse

    eg = _script("extraction_gate")
    monkeypatch.setattr(eg, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(eg, "run_dir", lambda rid: tmp_path / "runs" / rid)
    handoff = tmp_path / "data" / "runtime" / "handoff"
    handoff.mkdir(parents=True)
    kept = handoff / "gate-train-r2.jsonl"
    kept.write_text('{"id": "a"}\n')
    args = argparse.Namespace(dataset_run=[], split="train", tag="r2", count=[], allow_no_history=True,
                              short_share=0.5, seed=1, overwrite=False)
    assert eg.cmd_expand(args) == 1 and "already has 1 input file" in capsys.readouterr().out
    assert kept.is_file()
    args.overwrite, args.count = True, ["contract=many"]
    assert eg.cmd_expand(args) == 1 and kept.is_file()


def test_calibration_reports_field_truth_errors(monkeypatch):
    """A scorer failure is counted per class in skipped, not only printed."""
    eg = _script("extraction_gate")
    monkeypatch.setattr(eg, "_field_truth", lambda *a, **k: ({}, "ImportError: gone"))
    items = [{"item_id": "d1", "ok": True, "pred": {"accept_probability": 0.9, "doc_type": "contract"},
              "score": {"extraction_score": 0.9, "doc_type": "contract"}}]
    report = eg.calibrate(items, {"d1": {"id": "d1"}}, {}, good=0.8, precision=0.9)
    assert report["skipped"] == {"field_truth_error:contract": 1}


def test_calibration_skips_truncated_input_by_default(monkeypatch):
    """A document cut at the input cap is not calibrated unless asked for."""
    eg = _script("extraction_gate")
    monkeypatch.setattr(eg, "_field_truth", lambda *a, **k: ({}, None))
    items = [{"item_id": "m1", "ok": True, "pred": {"accept_probability": 0.2, "truncated": True},
              "score": {"extraction_score": 0.9, "doc_type": "merger_agreement"}}]
    report = eg.calibrate(items, {}, {}, good=0.8, precision=0.9)
    assert report["skipped"] == {"truncated_input:merger_agreement": 1} and report["classes"] == {}
    assert eg.calibrate(items, {}, {}, good=0.8, precision=0.9, include_truncated=True)["classes"]["merger_agreement"]["n"] == 1


def test_key_field_score_counts_an_unanswered_key_field_as_no_support():
    """A missing or non-numeric answer to an asked field must not inflate the product."""
    from mailroom_sandbox.decision_backends import key_field_score

    assert key_field_score({"a": 0.9}) == 0.9
    assert key_field_score({"a": 0.9}, ["a", "b"]) == 0.0
    assert key_field_score({"a": 0.5, "b": 0.5}, ["a", "b"]) == 0.25
    assert key_field_score({}, []) is None


def test_decide_extraction_scores_every_asked_key_field(monkeypatch):
    """The gate's key_field_score covers the fields it asked, not only the answers returned."""
    def fake_post(body, *, timeout, attempts):
        return {"answers": {"verdict": {"choice": "accept", "probabilities": {"accept": 0.9}},
                            "field__parties": {"noul": 0.8}}}

    monkeypatch.setattr(db, "_post_decision", fake_post)
    out = db.decide_extraction("doc", {"doc_type": "merger_agreement", "fields": {"parties": []}},
                               model="openai/gpt-6-luna-decisions", qset=db.load_question_set(STEM))
    assert out["field_support"] == {"parties": 0.8}
    assert out["key_field_score"] == 0.0  # the other asked merger fields went unanswered


def test_calibration_skips_key_field_score_with_missing_support(monkeypatch):
    """--key-set fields an older run never asked must not be dropped from the product."""
    eg = _script("extraction_gate")
    monkeypatch.setattr(eg, "_field_truth", lambda *a, **k: ({"a": True, "b": True}, None))
    qset = {"fields": {"contract": {"a": "", "b": ""}}}
    item = {"item_id": "d1", "ok": True, "pred": {"accept_probability": 0.9, "field_support": {"a": 0.9}},
            "score": {"extraction_score": 0.9, "doc_type": "contract"}}
    report = eg.calibrate([item], {"d1": {"id": "d1"}}, {}, good=0.8, precision=0.9, qset=qset)
    assert report["skipped"] == {"key_support_missing:contract": 1}
    assert "contract" not in report.get("keyfields", {})
    item["pred"]["field_support"] = {"other": 0.9}  # fields answered, but none of the key fields
    report = eg.calibrate([item], {"d1": {"id": "d1"}}, {}, good=0.8, precision=0.9, qset=qset)
    assert report["skipped"] == {"key_support_missing:contract": 1}
    item["pred"]["field_support"] = {}  # a set that asks no field: scored on the verdict
    report = eg.calibrate([item], {"d1": {"id": "d1"}}, {}, good=0.8, precision=0.9, qset=qset)
    assert report["keyfields"]["contract"]["n"] == 1 and not report["skipped"]
    item["pred"]["field_support"] = {"a": 0.9, "b": 0.5}
    report = eg.calibrate([item], {"d1": {"id": "d1"}}, {}, good=0.8, precision=0.9, qset=qset)
    assert report["keyfields"]["contract"]["n"] == 1


def test_field_truth_scores_fields_as_the_hotfixed_headline():
    """SHF-004 (an identifier without its hyphen is right). SHF-015 is not applied to the calibration's
    field truth (``SHF015_SCOPE``): a heuristic intent stays scored, whoever supplied it."""
    eg = _script("extraction_gate")
    claim = {"id": "c1", "expected_doc_class": "insurance_claim", "doc_text": "Claim CLM-12345.",
             "expected_fields": json.dumps({"claim_number": "CLM-12345", "policy_number": "POL-9"})}
    truth, error = eg._field_truth("insurance_claim", claim, {"claim_number": "CLM12345", "policy_number": "POL-9"}, 0.8)
    assert error is None and truth == {"claim_number": True, "policy_number": True}
    fields = {"sender": "Ann Lee", "recipient": "Bo Chu", "intent": "payment_demand", "intent_source": "heuristic"}
    mail = {"id": "m1", "expected_doc_class": "correspondence", "doc_text": "From: Ann Lee\nTo: Bo Chu\nPlease pay.",
            "expected_fields": json.dumps(fields)}
    answer = {"sender": "Ann Lee", "recipient": "Bo Chu", "intent": "complaint"}
    truth, _ = eg._field_truth("correspondence", mail, answer, 0.8)
    assert truth["intent"] is False and truth["sender"] is True
    reviewed = {**mail, "interim_labels": {"fields": ["intent"], "overlay_sha256": "x"}}
    assert eg._field_truth("correspondence", reviewed, answer, 0.8)[0]["intent"] is False
    assert "SHF-015" not in eg._field_truth_fixes()


def test_calibration_keeps_a_stale_key_field_on_the_gate_s_basis():
    """SHF-015 is not applied to the calibration's field truth: the gate asked about ``intent`` (a key
    field of this question set) and judged it, so the target keeps its truth, ``wanted`` and the
    per-field entry, as before SHF-015; the report counts the stale label it kept."""
    eg = _script("extraction_gate")
    fields = {"sender": "Ann Lee", "recipient": "Bo Chu", "intent": "payment_demand", "intent_source": "heuristic"}
    row = {"id": "m1", "expected_doc_class": "correspondence", "doc_text": "From: Ann Lee\nTo: Bo Chu\nPlease pay.",
           "expected_fields": json.dumps(fields)}
    qset = {"fields": {"correspondence": {"intent": "", "sender": ""}}}
    item = {"item_id": "m1", "ok": True, "pred": {"accept_probability": 0.9, "field_support": {"intent": 0.8, "sender": 0.9}},
            "score": {"extraction_score": 0.9, "doc_type": "correspondence"}}
    handoff = {"m1": {"fields": {"sender": "Ann Lee", "recipient": "Bo Chu", "intent": "complaint"}}}
    report = eg.calibrate([item], {"m1": row}, handoff, good=0.8, precision=0.9, qset=qset)
    assert report["fields"]["correspondence.intent"]["n"] == 1  # the per-field entry stays
    assert report["fields"]["correspondence.sender"]["n"] == 1
    key = report["keyfields"]["correspondence"]
    assert key["n"] == 1 and key["all_right_rate"] == 0.0  # the wrong stale intent still counts against it
    assert key["mean_fraction_right"] == 0.5  # intent judged with sender: one of two key fields
    assert report["skipped"] == {}  # the stale label is kept as truth, so nothing is skipped
    assert report["stale_key_fields_kept"] == {"correspondence:intent": 1}
    assert "SHF-015" not in report["field_truth_hotfixes"] and "shf015_scope" in report
    assert "SHF-015" not in "".join(eg._field_truth_fixes())


# ---------------------------------------------------------------------------
# 1.4.0: core-only extraction asks only the requested key fields
# ---------------------------------------------------------------------------

V13, V14 = "extraction_gate_v1.3.0", "extraction_gate_v1.4.0"


def _v13_gate_questions(qset, doc_type, subclass=None):
    """The 1.3.0-era ``gate_questions``, verbatim, as the byte-identity reference."""
    instructions = str(qset["verdict"]["instructions"])
    scope = (qset["verdict"].get("class_scope") or {}).get(doc_type)
    if scope:
        instructions = f"{instructions} {scope}"
    questions = {"verdict": {"type": "choice", "instructions": instructions,
                             "criteria": dict(qset["verdict"]["criteria"])}}
    by_sub = (((qset.get("subclass_fields") or {}).get(doc_type) or {}).get(subclass or "") or {})
    for field, meaning in ((qset.get("fields") or {}).get(doc_type) or {}).items():
        meaning = by_sub.get(field, meaning)
        questions[f"field__{field}"] = {"type": "noul",
                                        "instructions": str(qset["field_instructions"]).format(field=field, meaning=meaning)}
    return questions


def _class_and_subclass_cases(qset):
    for cls in qset["fields"]:
        yield cls, None
        yield cls, "no-such-template"
        for sub in (qset.get("subclass_fields") or {}).get(cls, {}):
            yield cls, sub


def test_gate_questions_follow_requested():
    """1.4.0: only the requested key fields are asked, and the verdict names exactly those, sorted."""
    qset = db.load_question_set(V14)
    assert qset["requested_key_fields"] is True
    requested = frozenset({"policy_number", "claim_number", "summary", "damages_description"})  # two are not key fields
    questions = db.gate_questions(qset, "insurance_claim", None, requested)
    assert sorted(k for k in questions if k.startswith("field__")) == ["field__claim_number", "field__policy_number"]
    assert "field__insurer" not in questions
    assert questions["verdict"]["instructions"].endswith(" Key fields: claim_number, policy_number.")
    assert "insurer" not in questions["verdict"]["instructions"] and "summary" not in questions["verdict"]["instructions"]
    # The template rule of the document's own subclass still applies to a requested field.
    inpatient = db.gate_questions(qset, "insurance_claim", "inpatient", frozenset({"date_of_loss"}))
    assert "Claim period start" in inpatient["field__date_of_loss"]["instructions"]
    # An empty request asks no field and names none.
    assert [k for k in db.gate_questions(qset, "contract", None, frozenset())] == ["verdict"]


def test_gate_questions_1_4_0_without_requested_asks_every_key_field():
    """No requested record (calibration, full-schema run): every key field, named in the set's order."""
    qset, old = db.load_question_set(V14), db.load_question_set(V13)
    for cls, sub in _class_and_subclass_cases(qset):
        questions = db.gate_questions(qset, cls, sub)
        assert list(questions) == list(_v13_gate_questions(old, cls, sub))  # the same questions as 1.3.0
        assert questions["verdict"]["instructions"].endswith(f"Key fields: {', '.join(qset['fields'][cls])}.")
        for key, question in questions.items():
            if key != "verdict":
                assert question == _v13_gate_questions(old, cls, sub)[key]  # same rule text as 1.3.0


def test_gate_questions_unchanged_without_requested():
    """1.3.0 output is byte-identical to the pre-1.4.0 builder for every class and subclass, with or without ``requested``."""
    old = db.load_question_set(V13)
    assert "requested_key_fields" not in old
    cases = list(_class_and_subclass_cases(old))
    assert len(cases) > len(old["fields"]) * 2  # classes, an unknown subclass and every template
    for cls, sub in cases:
        want = json.dumps(_v13_gate_questions(old, cls, sub), sort_keys=False)
        assert json.dumps(db.gate_questions(old, cls, sub), sort_keys=False) == want, (cls, sub)
        assert json.dumps(db.gate_questions(old, cls, sub, None), sort_keys=False) == want, (cls, sub)
        # Where the flag is off, ``requested`` is ignored.
        assert json.dumps(db.gate_questions(old, cls, sub, frozenset({"parties"})), sort_keys=False) == want, (cls, sub)


def test_requested_key_fields_flag_is_checked(tmp_path, monkeypatch):
    """A set with the flag needs a ``{fields}`` class_scope; the flag must be a boolean."""
    base = ("kind: extraction_gate\nverdict: {instructions: judge, criteria: {accept: a, retry: b}%s}\n"
            "fields: {contract: {parties: p}}\nfield_instructions: '{field} {meaning}'\n")
    monkeypatch.setattr(db, "decisions_dir", lambda: tmp_path)
    (tmp_path / "noscope.yaml").write_text(base % "" + "requested_key_fields: true\n")
    with pytest.raises(ValueError, match="class_scope"):
        db.load_question_set("noscope")
    (tmp_path / "notbool.yaml").write_text(base % "" + "requested_key_fields: 'yes'\n")
    with pytest.raises(ValueError, match="true or false"):
        db.load_question_set("notbool")
    (tmp_path / "ok.yaml").write_text(base % ", class_scope: 'Key fields: {fields}.'" + "requested_key_fields: true\n")
    assert db.load_question_set("ok")["requested_key_fields"] is True
    # A per-class mapping must give every gated class a template, or that class's verdict names no fields.
    two = base.replace("fields: {contract: {parties: p}}", "fields: {contract: {parties: p}, insurance_claim: {claim_number: c}}")
    (tmp_path / "partial.yaml").write_text(two % ", class_scope: {contract: 'Key fields: {fields}.'}"
                                           + "requested_key_fields: true\n")
    with pytest.raises(ValueError, match="class_scope.*insurance_claim"):
        db.load_question_set("partial")
    (tmp_path / "full.yaml").write_text(two % (", class_scope: {contract: 'Key fields: {fields}.', "
                                               "insurance_claim: 'Key fields: {fields}.'}") + "requested_key_fields: true\n")
    assert db.load_question_set("full")["requested_key_fields"] is True


def test_decide_extraction_asks_the_requested_record_of_the_document_scope(monkeypatch):
    """The call site reads the call-guard scope: a core run's record narrows the request, no record asks every field."""
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    sent = []
    monkeypatch.setattr(db, "_post_decision", lambda body, **kw: sent.append(body) or {"answers": {}, "usage": {}})
    monkeypatch.setattr(db, "_record_served", lambda *a, **k: None)
    monkeypatch.setattr(db, "_record_usage", lambda *a, **k: None)
    handoff = {"doc_type": "insurance_claim", "fields": {"claim_number": "C1"}}
    qset = db.load_question_set(V14)
    model = "openai/gpt-6-luna-decisions"

    def asked(scope_record):
        sent.clear()
        with call_guard.document() as scope:
            if scope_record is not None:
                scope.update(scope_record)
            out = db.decide_extraction("text", handoff, model=model, qset=qset)
        return sent[0]["questions"], out

    questions, out = asked({schema_extensions.REQUESTED_KEY: ["claim_number", "insurer"], schema_extensions.CORE_KEY: "v1"})
    assert sorted(k for k in questions if k.startswith("field__")) == ["field__claim_number", "field__insurer"]
    assert out["fields_asked"] == ["claim_number", "insurer"]
    questions, out = asked(None)  # a document scope without a record: every key field
    assert len(out["fields_asked"]) == len(qset["fields"]["insurance_claim"])
    # A set without the flag ignores the record.
    old = db.load_question_set(V13)
    sent.clear()
    with call_guard.document() as scope:
        scope.update({schema_extensions.REQUESTED_KEY: ["claim_number"], schema_extensions.CORE_KEY: "v1"})
        db.decide_extraction("text", handoff, model=model, qset=old)
    assert len(sent[0]["questions"]) == len(_v13_gate_questions(old, "insurance_claim"))


# --- the run-spec refusal ----------------------------------------------------------------------

GATE_SLOT_MODES = {"judge_replacement": "gate", "arbiter_veto": "enforce", "judge_check": "enforce", "boss_check": "enforce"}


def _core_spec(questions, **fields):
    from mailroom_sandbox.job.spec import DatasetSpec, RunSpec

    job = {"mock": True, **fields.pop("job", {})}
    return RunSpec(run_id="r-core-gate", task="pipeline", dataset=DatasetSpec(local_path="file:///x.jsonl"),
                   engine={"kind": "vllm-local", "modal": None}, job=job,
                   extraction_gate={"model": "openai/gpt-6-luna-decisions", "questions": questions}, **fields)


@pytest.mark.parametrize("slot", sorted(GATE_SLOT_MODES))
def test_core_run_refuses_old_gate(slot):
    """A core run with a gate slot on an extraction gate that asks every key field is refused, naming the slot."""
    from pydantic import ValidationError

    slots = {slot: {"mode": GATE_SLOT_MODES[slot]}}
    assert _core_spec(V13, decision_slots=slots).job.core_fields is None  # valid without the switch
    with pytest.raises(ValidationError, match=rf"job\.core_fields.*requested_key_fields.*{slot}"):
        _core_spec(V13, job={"core_fields": "v1"}, decision_slots=slots)
    assert _core_spec(V14, job={"core_fields": "v1"}, decision_slots=slots).job.core_fields == "v1"


def test_core_run_refuses_old_gate_without_a_slot_and_allows_baseline_slots():
    """The gate block alone records answers on 1.3.0 that count unrequested fields as empty: refused too."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match=r"job\.core_fields.*requested_key_fields"):
        _core_spec(V13, job={"core_fields": "v1"})
    baseline = {"judge_check": {"mode": "baseline"}}
    with pytest.raises(ValidationError, match=r"requested_key_fields"):
        _core_spec(V13, job={"core_fields": "v1"}, decision_slots=baseline)
    assert _core_spec(V14, job={"core_fields": "v1"}, decision_slots=baseline).job.core_fields == "v1"
    assert _core_spec(V13).job.core_fields is None  # a full-schema run is untouched


def test_core_run_archive_gate_is_still_refused_with_1_4_0():
    """archive_gate is refused by the untraced-slot rule whatever the gate version; the message names it."""
    from pydantic import ValidationError

    slots = {"archive_gate": {"mode": "enforce"}}
    for stem in (V13, V14):
        with pytest.raises(ValidationError, match=r"job\.core_fields.*archive_gate"):
            _core_spec(stem, job={"core_fields": "v1"}, decision_slots=slots)


def test_core_run_names_an_unreadable_gate_set():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match=r"job\.core_fields.*cannot be read"):
        _core_spec("extraction_gate_v9.9.9", job={"core_fields": "v1"})


def test_unparseable_question_set_is_a_spec_error(tmp_path, monkeypatch):
    """A YAML syntax error is a ValueError naming the set, so a core spec reports it under job.core_fields."""
    from pydantic import ValidationError

    (tmp_path / "broken.yaml").write_text("kind: extraction_gate\nfields: [contract\n")
    monkeypatch.setattr(db, "decisions_dir", lambda: tmp_path)
    with pytest.raises(ValueError, match="broken.*not valid YAML"):
        db.load_question_set("broken")
    with pytest.raises(ValidationError, match=r"job\.core_fields.*'broken'.*cannot be read"):
        _core_spec("broken", job={"core_fields": "v1"})


def test_core_lock_refuses_a_set_that_changed_to_ask_every_key_field(tmp_path, monkeypatch):
    """The lock re-checks requested_key_fields on the bytes it freezes, and hashes those same bytes."""
    import hashlib

    from mailroom_sandbox.job.preflight import _extraction_gate_lock

    real = db.decisions_dir()
    spec = _core_spec(V14, job={"core_fields": "v1"})  # validated against the committed 1.4.0
    block = _extraction_gate_lock(spec)
    assert block["question_set"]["requested_key_fields"] is True
    assert block["questions_sha256"] == hashlib.sha256((real / f"{V14}.yaml").read_bytes()).hexdigest()
    # The stem now holds a set that asks every key field (1.3.0's content) when the lock is written.
    (tmp_path / f"{V14}.yaml").write_bytes((real / f"{V13}.yaml").read_bytes())
    monkeypatch.setattr(db, "decisions_dir", lambda: tmp_path)
    with pytest.raises(ValueError, match="requested_key_fields"):
        _extraction_gate_lock(spec)
    # A full-schema run freezes the same set without complaint.
    assert _extraction_gate_lock(_core_spec(V14))["question_set"].get("requested_key_fields") is None
