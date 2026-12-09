"""Paired ladder report: pairing, templated-field lane, CI and counts (offline, no LLM)."""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox.job import pair_report


def _arm(root, name, docs):
    """docs: (id, class, expected_fields, extracted, stage, nodes)."""
    run = root / name
    run.mkdir()
    with open(run / "dataset.jsonl", "w") as ds, open(run / "items.jsonl", "w") as it, open(run / "nodes.jsonl", "w") as nd:
        for i, (doc, cls, exp, got, stage, nodes) in enumerate(docs):
            ds.write(json.dumps({"id": doc, "expected_doc_class": cls, "expected_fields": json.dumps(exp)}) + "\n")
            it.write(json.dumps({"item_id": doc, "prompt_tokens": 10, "completion_tokens": 5,
                                 "pred": {"stage": stage, "extracted_data": got}, "score": {}}) + "\n")
            for j, node in enumerate(nodes):
                decisions = [{"question": "extraction_verdict", "answer": "partial"}] if node == "judge_verify" else []
                nd.write(json.dumps({"doc": doc, "node": node, "status": "done", "ts": i * 10 + j,
                                     "decisions": decisions}) + "\n")
    return run


def test_without_fields_drops_only_the_named_labels():
    row = {"id": "a", "expected_fields": json.dumps({"keywords": ["EX-3.1"], "intent": "x"})}
    assert pair_report.without_fields(row, ["keywords"])["expected_fields"] == {"intent": "x"}
    assert json.loads(row["expected_fields"])["keywords"] == ["EX-3.1"]  # the original is untouched


def test_paired_report_scores_both_lanes_on_shared_documents(tmp_path, monkeypatch):
    # Score = share of expected fields the prediction matches exactly.
    def fake_score(row, pred):
        exp = pair_report._fields(row)
        got = pred.get("extracted_data") or {}
        return sum(got.get(k) == v for k, v in exp.items()) / len(exp) if exp else None

    monkeypatch.setattr(pair_report, "_score_dual", lambda row, pred: (fake_score(row, pred),) * 2)
    exp = {"keywords": "EX-3.1", "subject_matter": "bylaws of X", "intent": "governance_rules"}
    real = {"keywords": "Bylaws", "subject_matter": "Amended bylaws", "intent": "governance_rules"}
    wrong = {**real, "intent": "investor_rights"}
    control = _arm(tmp_path, "c", [("d1", "corporate_record", exp, wrong, "archived", ["extract"]),
                                   ("d2", "corporate_record", exp, wrong, "archived", ["extract"]),
                                   ("only-c", "corporate_record", exp, real, "archived", ["extract"])])
    treatment = _arm(tmp_path, "t", [("d1", "corporate_record", exp, real, "review", ["extract", "judge_verify"]),
                                     ("d2", "corporate_record", exp, wrong, "archived", ["extract", "judge_verify", "retry_extract"])])
    report = pair_report.paired_report(control, treatment)

    assert report["shared_docs"] == 2 and report["only_control"] == ["only-c"]
    corp = report["classes"]["corporate_record"]
    assert corp["dropped_fields"] == ["keywords", "subject_matter"]
    # All fields: the templated labels hold both arms near zero; without them the gain shows in full.
    assert corp["all_fields"]["control"] == pytest.approx(0.0)
    assert corp["all_fields"]["treatment"] == pytest.approx(1 / 6)
    assert corp["without_templated"]["control"] == pytest.approx(0.0)
    assert corp["without_templated"]["treatment"] == pytest.approx(0.5)
    assert corp["without_templated"]["diff"] == pytest.approx(0.5)
    assert corp["treatment_counts"]["review"] == 1 and corp["treatment_counts"]["judge_calls"] == 2
    assert corp["treatment_counts"]["retries"] == 1 and corp["treatment_verdicts"] == {"partial": 2}
    table = pair_report.render_markdown(report)
    assert "without templated" in table and "only-c" in table


def test_classes_without_templated_labels_get_one_lane(tmp_path, monkeypatch):
    monkeypatch.setattr(pair_report, "_score_dual", lambda row, pred: (1.0, 1.0))
    exp = {"title": "x"}
    a = _arm(tmp_path, "c", [("d1", "contract", exp, exp, "archived", [])])
    b = _arm(tmp_path, "t", [("d1", "contract", exp, exp, "archived", [])])
    contract = pair_report.paired_report(a, b)["classes"]["contract"]
    assert "without_templated" not in contract and contract["all_fields"]["diff"] == 0.0


def test_a_missing_run_artifact_is_an_error(tmp_path):
    """A misspelled run id must not produce an empty, successful report."""
    real = _arm(tmp_path, "c", [("d1", "contract", {"title": "x"}, {"title": "x"}, "archived", [])])
    with pytest.raises(FileNotFoundError, match="no-such-run: missing dataset.jsonl"):
        pair_report.paired_report(real, tmp_path / "no-such-run")
    (tmp_path / "half").mkdir()
    (tmp_path / "half" / "items.jsonl").write_text("")
    with pytest.raises(FileNotFoundError, match="dataset.jsonl"):
        pair_report.load_arm(tmp_path / "half")


def test_nodes_log_stays_optional(tmp_path):
    run = _arm(tmp_path, "c", [("d1", "contract", {"title": "x"}, {"title": "x"}, "archived", [])])
    (run / "nodes.jsonl").unlink()
    assert pair_report.load_arm(run)["d1"]["nodes"] == []


def test_documents_whose_labels_differ_are_excluded_not_paired(tmp_path, monkeypatch):
    monkeypatch.setattr(pair_report, "_score_dual", lambda row, pred: (float(len(pair_report._fields(row))),) * 2)
    a = _arm(tmp_path, "c", [("same", "contract", {"title": "x"}, {}, "archived", []),
                             ("moved", "contract", {"title": "x"}, {}, "archived", [])])
    b = _arm(tmp_path, "t", [("same", "contract", {"title": "x"}, {}, "archived", []),
                             ("moved", "contract", {"title": "x", "parties": "y"}, {}, "archived", [])])
    report = pair_report.paired_report(a, b)
    assert report["label_mismatch"] == ["moved"]
    assert report["shared_docs"] == 1 and report["classes"]["contract"]["n"] == 1
    assert report["classes"]["contract"]["all_fields"]["diff"] == 0.0


def test_documents_whose_class_differs_are_excluded_not_paired(tmp_path, monkeypatch):
    """Same fields but another class label: each arm would be scored on its own class and filed under one."""
    monkeypatch.setattr(pair_report, "_score_dual", lambda row, pred: (1.0, 1.0))
    exp = {"title": "x"}
    a = _arm(tmp_path, "c", [("same", "contract", exp, exp, "archived", []),
                             ("moved", "contract", exp, exp, "archived", [])])
    b = _arm(tmp_path, "t", [("same", "contract", exp, exp, "archived", []),
                             ("moved", "corporate_record", exp, exp, "archived", [])])
    report = pair_report.paired_report(a, b)
    assert report["label_mismatch"] == ["moved"]
    assert report["shared_docs"] == 1 and set(report["classes"]) == {"contract"}


def test_arms_drawn_with_different_exclusion_lists_are_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(pair_report, "_score_dual", lambda row, pred: (1.0, 1.0))
    exp = {"title": "x"}
    a = _arm(tmp_path, "c", [("d1", "contract", exp, exp, "archived", [])])
    b = _arm(tmp_path, "t", [("d1", "contract", exp, exp, "archived", [])])
    assert "exclusion_mismatch" not in pair_report.paired_report(a, b)  # no locks: nothing to compare
    for run, sha in ((a, "aaa"), (b, "aaa")):
        (run / "spec.lock.json").write_text(json.dumps({"dataset": {"excluded": {"sha256": sha}}}))
    assert "exclusion_mismatch" not in pair_report.paired_report(a, b)
    (b / "spec.lock.json").write_text(json.dumps({"dataset": {"excluded": {"sha256": "bbb"}}}))
    report = pair_report.paired_report(a, b)
    assert report["exclusion_mismatch"] == {"control": "aaa", "treatment": "bbb"}
    assert "different exclusion lists" in pair_report.render_markdown(report)


# --- core comparison (job.core_fields): arm A scored on arm B's per-document field sets --------------------

CORE_REQ = ["communication_date", "recipient", "sender"]
CORE_TRUTH = {"sender": "Acme", "recipient": "Bob", "communication_date": "2020-01-02",
              "subject": "Hello", "keywords": ["a"]}


def _core_arm(root, name, docs, *, core, nodes=None):
    """docs: (id, class, expected, extracted, extras); ``core`` writes the request record on each result."""
    run = root / name
    run.mkdir()
    with open(run / "dataset.jsonl", "w") as ds, open(run / "items.jsonl", "w") as it, open(run / "nodes.jsonl", "w") as nd:
        for doc, cls, exp, got, extras in docs:
            ds.write(json.dumps({"id": doc, "expected_doc_class": cls, "expected_subclass": "letter",
                                 "expected_fields": json.dumps(exp), **(extras.get("row") or {})}) + "\n")
            pred = {"stage": "archived", "doc_type": cls, "extracted_data": got, "extraction_confidence": 0.8}
            if core and got is not None:
                pred.update({"schema_fields_requested": list(core), "core_fields": "v1"})
            pred.update(extras.get("pred") or {})
            if extras.get("no_item"):  # a document that raised writes a dataset row and no item
                continue
            item = {"item_id": doc, "ok": True, "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 100.0,
                    "pred": pred, "score": {"schema_valid": True}, **(extras.get("item") or {})}
            it.write(json.dumps(item) + "\n")
            for j, node in enumerate(extras.get("nodes") or []):
                nd.write(json.dumps({"doc": doc, "node": node["node"], "status": "done", "ts": j,
                                     "decisions": node.get("decisions", [])}) + "\n")
    return run


def _letter(**over):
    return {"sender": "Acme", "recipient": "Bob", "communication_date": "2020-01-02", **over}


def test_core_pair_scores_arm_a_on_arm_b_sets(tmp_path):
    """Arm A (full schema) is scored on arm B's requested fields: its wrong ``subject`` and ``keywords`` do not count."""
    wrong_full = _letter(subject="Nope", keywords=["zzz"], recipient="Zed")
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, wrong_full, {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(subject="Nope"), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    group = report["fields"]["correspondence"]
    assert sorted(group["fields"]) == CORE_REQ  # subject and keywords were never requested
    assert group["fields"]["recipient"]["arm_a"] == pytest.approx(0.5)  # d1 wrong, d2 right
    assert group["fields"]["recipient"]["arm_b"] == pytest.approx(1.0)
    assert group["fields"]["recipient"]["delta"] == pytest.approx(0.5)
    assert group["fields"]["sender"]["delta"] == pytest.approx(0.0)
    assert report["shared_docs"] == 2 and report["unpaired"] == []
    assert group["core_mean"]["n"] == 2 and group["subclasses"]["letter"]["n_docs"] == 2
    assert report["field_set_mismatch"] == {"count": 0, "ids": []}  # both arms scored the same fields


def test_core_pair_counts_no_core_truth(tmp_path):
    only_unrequested = {"subject": "Hello", "keywords": ["a"]}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", only_unrequested, _letter(subject="Hello"), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", only_unrequested, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["no_core_truth"]["count"] == 1 and report["no_core_truth"]["ids"] == ["d2"]
    assert report["fields"]["correspondence"]["core_mean"]["n"] == 1  # d2 is unscored, not a zero


def test_core_pair_sections_present(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    for section in ("fields", "no_core_truth", "adherence", "cost", "confidence", "routing", "relations"):
        assert section in report
    # Neither arm recorded a judge or an extraction gate: nothing measured, so None, never 0.
    for arm in ("arm_a", "arm_b"):
        assert report["routing"][arm]["judge_verdicts"] is None
        assert report["routing"][arm]["gate_verdicts"] is None
    json.dumps(report)  # plain data
    assert "correspondence" in pair_report.render_core_markdown(report)


def test_core_pair_missing_measurements_are_none_outside_routing(tmp_path):
    """Cost, latency, confidence and adherence that a run did not record are None, not 0."""
    bare = {"pred": {"extraction_confidence": None}, "item": {"prompt_tokens": None, "completion_tokens": None,
                                                              "latency_ms": None, "score": {}}}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), bare)], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["cost"]["tokens"]["arm_a"] == {"n": 0, "mean": None}
    assert report["cost"]["tokens"]["delta"] is None and report["cost"]["latency_ms"]["arm_a"]["mean"] is None
    assert report["cost"]["usd"]["arm_a"]["mean"] is None
    assert report["confidence"]["arm_a"]["mean"] is None and report["confidence"]["arm_a"]["n"] == 0
    assert report["adherence"]["arm_a"]["valid_share"] is None
    assert report["adherence"]["arm_b"]["valid_share"] == 1.0
    assert report["cost"]["tokens"]["arm_b"]["mean"] == 15


def test_core_pair_refuses_when_arm_b_is_not_a_core_run(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    with pytest.raises(pair_report.CorePairError, match="arm B is not a core run.*d1"):
        pair_report.core_pair_report(a, b)


def test_core_pair_refuses_when_arm_a_is_a_core_run(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    with pytest.raises(pair_report.CorePairError, match="arm A is a core run"):
        pair_report.core_pair_report(a, b)


def test_core_pair_lists_missing_crashed_and_unscored_documents_per_arm(tmp_path):
    crashed = {"item": {"ok": False, "error": "boom"}, "pred": {"stage": "failed"}}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("a-crashed", "correspondence", CORE_TRUTH, None, crashed),
                                  ("a-only", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("a-crashed", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("b-unscored", "correspondence", CORE_TRUTH, _letter(), {"pred": {"extracted_data": None}}),
                                  ("b-only", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["shared_docs"] == 1
    assert report["unpaired"] == [{"id": "a-crashed", "arm": "arm_a", "reason": "crashed"},
                                  {"id": "a-only", "arm": "arm_b", "reason": "missing"},
                                  {"id": "b-only", "arm": "arm_a", "reason": "missing"},
                                  {"id": "b-unscored", "arm": "arm_a", "reason": "missing"},
                                  {"id": "b-unscored", "arm": "arm_b", "reason": "unscored"}]
    assert report["fields"]["correspondence"]["core_mean"]["n"] == 1


def test_core_pair_a_crash_in_arm_b_is_unpaired_not_zero_and_the_report_builds(tmp_path):
    crashed = {"item": {"ok": False, "error": "boom"}, "pred": {"stage": "failed"}}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(recipient="Zed"), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, None, crashed)], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["unpaired"] == [{"id": "d2", "arm": "arm_b", "reason": "crashed"}]
    group = report["fields"]["correspondence"]
    assert group["n_docs"] == 1 and group["fields"]["recipient"]["n"] == 1  # d2 is out of the field stats
    assert group["fields"]["recipient"]["arm_a"] == pytest.approx(1.0)  # not dragged by d2's wrong recipient
    assert group["fields"]["recipient"]["arm_b"] == pytest.approx(1.0)
    assert report["adherence"]["arm_b"]["failed"] == 1 and report["adherence"]["arm_b"]["failed_ids"] == ["d2"]
    assert "d2 (arm_b: crashed)" in pair_report.render_core_markdown(report)


def test_core_pair_refuses_when_no_document_was_scored_by_both_arms(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    with pytest.raises(pair_report.CorePairError, match="no document was scored by both arms"):
        pair_report.core_pair_report(a, b)


def test_core_pair_bootstrap_is_deterministic_and_seeded(tmp_path):
    docs = [(f"d{i}", "correspondence", CORE_TRUTH, _letter(recipient="Zed" if i % 2 else "Bob"), {}) for i in range(8)]
    good = [(d, c, t, _letter(), {}) for d, c, t, _, _ in docs]
    a = _core_arm(tmp_path, "a", docs, core=None)
    b = _core_arm(tmp_path, "b", good, core=CORE_REQ)
    one = pair_report.core_pair_report(a, b, seed=3)
    assert one == pair_report.core_pair_report(a, b, seed=3)
    ci = one["fields"]["correspondence"]["fields"]["recipient"]["ci95"]
    assert ci[0] <= one["fields"]["correspondence"]["fields"]["recipient"]["delta"] <= ci[1]
    assert one["seed"] == 3


def test_core_pair_reports_clause_tracks_separately(tmp_path):
    truth = {"document_name": "MSA", "cuad_clause_labels": json.dumps({"Governing Law": {"present": 1}})}
    a = _core_arm(tmp_path, "a", [("c1", "contract", truth, {"document_name": "MSA", "cuad_clauses": []}, {})], core=None)
    b = _core_arm(tmp_path, "b", [("c1", "contract", truth, {"document_name": "MSA", "cuad_clauses": ["Governing Law"]},
                                   {})], core=["document_name", "cuad_clauses"])
    group = pair_report.core_pair_report(a, b)["fields"]["contract"]
    assert "cuad_clauses" not in group["fields"] and "cuad_clauses" in group["clause_tracks"]
    assert group["clause_tracks"]["cuad_clauses"]["arm_b"] is not None


def test_core_pair_routing_reads_judge_gate_review_and_relations(tmp_path):
    judge = {"nodes": [{"node": "judge_verify", "decisions": [{"question": "extraction_verdict", "answer": "partial"}]}],
             "pred": {"stage": "review", "extraction_gate": {"verdict": "accept"}}}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(keywords=["x"]), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), judge),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["routing"]["arm_b"]["judge_verdicts"] == {"partial": 1}
    assert report["routing"]["arm_b"]["gate_verdicts"] == {"accept": 1}
    assert report["routing"]["arm_b"]["review_rate"] == pytest.approx(0.5)
    assert report["routing"]["arm_a"]["review_rate"] == pytest.approx(0.0)
    assert report["relations"]["ids"] == ["d1"] and report["relations"]["n_compared"] == 2


def test_core_pair_relations_section_names_its_basis(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["relations"]["basis"] == "inputs"
    assert "basis: inputs" in pair_report.render_core_markdown(report)


def test_core_pair_cli_writes_markdown_json_and_refuses(tmp_path, capsys):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(recipient="Zed"), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    assert pair_report.main(["core", str(a), str(b)]) == 0
    assert "Core comparison" in capsys.readouterr().out
    out = tmp_path / "report.json"
    assert pair_report.main(["core", str(a), str(b), "--seed", "5", "--json", "--out", str(out)]) == 0
    written = json.loads(out.read_text())
    assert written["seed"] == 5 and written["shared_docs"] == 1
    # A full-schema run as arm B is refused: non-zero exit, the reason on stderr, nothing written.
    refused = tmp_path / "refused.md"
    assert pair_report.main(["core", str(a), str(a), "--out", str(refused)]) == 1
    assert "arm B is not a core run" in capsys.readouterr().err and not refused.exists()


def _gate_crashed(run):
    """The gate's own count of crashed documents in a run directory (its loader, its status)."""
    from mailroom_sandbox.job import gate

    bars = gate.load_bars()
    docs = gate._load(run)
    return len(docs), sorted(str(d["row"]["id"]) for d in docs if gate.doc_status(d, bars)["outcome"] == "crashed")


def test_core_pair_a_document_with_no_item_in_either_arm_is_crashed_in_both(tmp_path):
    raised = {"no_item": True}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("raised", "correspondence", CORE_TRUTH, _letter(), raised)], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("raised", "correspondence", CORE_TRUTH, _letter(), raised)], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["unpaired"] == [{"id": "raised", "arm": "arm_a", "reason": "crashed"},
                                  {"id": "raised", "arm": "arm_b", "reason": "crashed"}]
    for arm in ("arm_a", "arm_b"):
        assert report["adherence"][arm]["n_docs"] == 2 and report["adherence"][arm]["failed"] == 1
        assert report["adherence"][arm]["failed_ids"] == ["raised"]


def test_core_pair_a_document_with_no_item_in_one_arm_is_crashed_not_missing(tmp_path):
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {"no_item": True})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["unpaired"] == [{"id": "d2", "arm": "arm_b", "reason": "crashed"}]


def test_core_pair_failure_counts_equal_the_gate_loader_counts(tmp_path):
    """A prediction carrying an error, a failed item, an itemless row: each arm counts what the gate counts."""
    pred_error = {"pred": {"error": "graph raised"}}
    not_ok = {"item": {"ok": False}}
    docs = [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
            ("e1", "correspondence", CORE_TRUTH, _letter(), pred_error),
            ("e2", "correspondence", CORE_TRUTH, _letter(), not_ok),
            ("e3", "correspondence", CORE_TRUTH, _letter(), {"no_item": True})]
    a = _core_arm(tmp_path, "a", docs, core=None)
    b = _core_arm(tmp_path, "b", docs[:3] + [("e3", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    for arm, run in (("arm_a", a), ("arm_b", b)):
        n_docs, crashed = _gate_crashed(run)
        assert report["adherence"][arm]["n_docs"] == n_docs
        assert report["adherence"][arm]["failed_ids"] == crashed and report["adherence"][arm]["failed"] == len(crashed)
    assert report["adherence"]["arm_a"]["failed"] == 3 and report["adherence"]["arm_b"]["failed"] == 2


def test_core_pair_a_misclassified_document_is_scored_not_no_core_truth(tmp_path):
    """Arm B read an insurance claim as correspondence: both arms score it on the claim's core, so it is a zero
    in arm B, never filed under ``no_core_truth``."""
    claim = {"claim_number": "C-1", "policy_number": "P-9"}
    misread = {"pred": {"doc_type": "correspondence", "schema_fields_class": "correspondence"}}
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "insurance_claim", claim, dict(claim), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "insurance_claim", claim, _letter(), misread)], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["no_core_truth"]["count"] == 0
    group = report["fields"]["insurance_claim"]
    assert sorted(group["fields"]) == sorted(claim)
    assert group["fields"]["claim_number"]["arm_a"] == pytest.approx(1.0)
    assert group["fields"]["claim_number"]["arm_b"] == pytest.approx(0.0)
    assert group["core_mean"]["n"] == 1


@pytest.mark.parametrize("override", [{"expected_doc_class": "contract"}, {"expected_subclass": "memo"}])
def test_core_pair_a_document_whose_class_or_subclass_label_differs_is_excluded(tmp_path, override):
    """Equal expected fields are not enough: a class or subclass label that differs between the arms leaves
    the document out (``label_mismatch``) instead of scoring each arm on its own labels under arm B's group."""
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {"row": override})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {}),
                                  ("d2", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    report = pair_report.core_pair_report(a, b)
    assert report["label_mismatch"] == ["d2"]
    assert report["shared_docs"] == 1


def test_core_pair_scores_arm_a_on_arm_b_extension_fields(tmp_path):
    """Arm A's full fallback recorded no extension request; arm B's core set has agreement_date: both arms score it."""
    truth = {"parties": ["Alpha Corp", "Beta Inc"], "agreement_date": "2020-01-02"}
    got = dict(truth)
    req = ["agreement_date", "parties"]
    a = _core_arm(tmp_path, "a", [("d1", "merger_agreement", truth, got,
                                   {"pred": {"schema_extensions_requested": []}})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "merger_agreement", truth, got,
                                   {"pred": {"schema_extensions_requested": ["agreement_date"]}})], core=req)
    report = pair_report.core_pair_report(a, b)
    fields = report["fields"]["merger_agreement"]["fields"]
    assert fields["agreement_date"]["arm_a"] == pytest.approx(1.0)
    assert fields["agreement_date"]["arm_b"] == pytest.approx(1.0)
    assert report["field_set_mismatch"] == {"count": 0, "ids": []}


@pytest.mark.parametrize(("marker", "is_core"), [("v1", True), ("v2", True), ("v3", False), (None, False)])
def test_core_pair_reads_every_committed_core_list_version(marker, is_core):
    """Arm B may be a core_fields v1 or v2 run: its request record counts under either version marker."""
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.job import pair_report as pr

    pred = {sh.FIELDS_REQUESTED: ["claim_number"], sh.CORE_MARKER_KEY: marker}
    assert (pr._record(pred) == ["claim_number"]) is is_core


def test_core_pair_flags_arms_whose_locked_settings_differ_outside_the_core_switch(tmp_path):
    """Regression (domain review of #610): the core report compared arms run with different reviewers, models or
    labels without a word, crediting their routing and park differences to the schema. Locked settings that
    differ outside the core switch (``job.core_fields`` and its sha, ``job.subclass_field_note``, trace tags) are
    listed and warned about; arms without a locked ``spec_core`` are reported as unchecked."""
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    assert pair_report.core_pair_report(a, b)["spec_mismatch"] is None  # no locks: nothing to compare
    core = {"engine": {"model": "qwen/qwen3.7-flash"}, "reviewer": {"model": "openai/gpt-6-luna-decisions"},
            "dataset": {"staged_overlay": {"version": "9.3.1-rc.19"}}, "trace": {"tags": ["a"]},
            "job": {"concurrency": 4}}
    arm_b_core = {**core, "trace": {"tags": ["b", "core-only"]},
                  "job": {"concurrency": 4, "core_fields": "v2", "core_fields_sha256": "x", "subclass_field_note": True}}
    (a / "spec.lock.json").write_text(json.dumps({"spec_core": core}))
    (b / "spec.lock.json").write_text(json.dumps({"spec_core": arm_b_core}))
    assert pair_report.core_pair_report(a, b)["spec_mismatch"] == []  # only the core switch differs
    # Only the trace tags are exempt: a different trace sink (it can move latency) is listed (Bugbot on #614).
    (b / "spec.lock.json").write_text(json.dumps({"spec_core": {**arm_b_core, "trace": {"tags": ["b"], "sink": "langfuse"}}}))
    assert pair_report.core_pair_report(a, b)["spec_mismatch"] == ["trace.sink"]
    (b / "spec.lock.json").write_text(json.dumps({"spec_core": arm_b_core, "prompt_text_sha": "other"}))
    assert pair_report.core_pair_report(a, b)["spec_mismatch"] == ["prompt_text_sha"]  # same refs, new text
    (b / "spec.lock.json").write_text(json.dumps({"spec_core": arm_b_core}))
    other = {**core, "reviewer": {"model": "typesafe/jev-1.14"}, "dataset": {"staged_overlay": {"version": "9.3.1-rc.17"}}}
    (a / "spec.lock.json").write_text(json.dumps({"spec_core": other}))
    report = pair_report.core_pair_report(a, b)
    assert report["spec_mismatch"] == ["dataset.staged_overlay.version", "reviewer.model"]
    assert "locked settings differ" in pair_report.render_core_markdown(report)


def test_core_pair_treats_the_subclass_schema_switch_as_part_of_the_core_arm(tmp_path):
    """Regression (Bugbot on #620): ``job.core_subclass_schemas`` belongs to the core arm (it narrows what the core
    arm asks for), so a class-core-only arm against a legacy arm was wrongly reported as a confounded pair."""
    a = _core_arm(tmp_path, "a", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=None)
    b = _core_arm(tmp_path, "b", [("d1", "correspondence", CORE_TRUTH, _letter(), {})], core=CORE_REQ)
    core = {"engine": {"model": "qwen/qwen3.7-flash"}, "job": {"concurrency": 4}}
    arm_b = {**core, "job": {"concurrency": 4, "core_fields": "v2", "core_subclass_schemas": False}}
    (a / "spec.lock.json").write_text(json.dumps({"spec_core": core}))
    (b / "spec.lock.json").write_text(json.dumps({"spec_core": arm_b}))
    assert pair_report.core_pair_report(a, b)["spec_mismatch"] == []
