"""Retry benefit, qualifying archive yield and measured spend in the slice gate (offline)."""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox.job import gate, gate_render
from mailroom_sandbox.job.gate import Bars

LABELS = {"correspondence": {"sender": "A. Smith", "recipient": "B. Jones"},
          "insurance_claim": {"claim_number": "C-1", "policy_number": "P-9"}}


def _attempts(*scores):
    return [{"attempt_no": i + 1, "kind": "extract" if i == 0 else "retry_extract",
             "extracted_data": {"_s": s}} for i, s in enumerate(scores)]


def _run(root, docs):
    """docs: dicts with id, cls, score (kept extraction), optional attempts, stage, cost."""
    run = root / "slice"
    run.mkdir()
    with open(run / "dataset.jsonl", "w") as ds, open(run / "items.jsonl", "w") as it:
        for d in docs:
            ds.write(json.dumps({"id": d["id"], "expected_doc_class": d["cls"],
                                 "expected_fields": json.dumps(LABELS[d["cls"]])}) + "\n")
            pred = {"stage": d.get("stage", "archived"), "doc_type": d["cls"], "extracted_data": {"_s": d["score"]},
                    **({"extraction_attempt_history": _attempts(*d["attempts"])} if "attempts" in d else {})}
            it.write(json.dumps({"item_id": d["id"], "ok": True, "prompt_tokens": 1, "completion_tokens": 1,
                                 **({"reported_cost_usd": d["cost"]} if "cost" in d else {}), "pred": pred}) + "\n")
    return run


@pytest.fixture(autouse=True)
def fake_score(monkeypatch):
    monkeypatch.setattr(gate, "_score", lambda row, pred: (pred.get("extracted_data") or {}).get("_s"))


def _report(tmp_path, docs):
    return gate.gate_report(_run(tmp_path, docs), Bars(), audit=False)


def test_retry_benefit_scores_the_first_attempt_against_the_kept_extraction(tmp_path):
    q = Bars().quality
    report = _report(tmp_path, [
        {"id": "gain", "cls": "correspondence", "attempts": [q - 0.2, q + 0.02], "score": q + 0.02, "cost": 0.02},
        {"id": "lost", "cls": "correspondence", "attempts": [q + 0.01, q - 0.1], "score": q - 0.1, "cost": 0.03},
        {"id": "same", "cls": "insurance_claim", "attempts": [1.0, 1.0], "score": 1.0, "cost": 0.01},
        {"id": "rev", "cls": "insurance_claim", "attempts": [0.5, 0.6, 0.7], "score": 0.7, "stage": "review",
         "cost": 0.04},
        {"id": "once", "cls": "insurance_claim", "attempts": [0.9], "score": 1.0, "cost": 0.01},
        {"id": "none", "cls": "insurance_claim", "score": 1.0, "cost": 0.01},
    ])
    block = report["retry_benefit"]
    assert block["docs"] == ["gain", "lost", "same", "rev"]  # one attempt or no history: not retried
    assert block["docs_retried"] == 4 and block["retries"] == 5 and block["scored_n"] == 4
    assert (block["improved"], block["worse"], block["unchanged"]) == (2, 1, 1)
    assert block["qualifying_archives"] == 2 and block["first_attempt_met_quality"] == 2
    assert block["gained"] == 1 and block["lost"] == 1  # the review document's final read is scored, not archived
    assert block["cost"] == pytest.approx(0.10) and block["cost_per_qualifying_archive"] == pytest.approx(0.05)
    assert block["by_class"]["correspondence"]["gained"] == 1 and block["by_class"]["insurance_claim"]["docs_retried"] == 2
    docs = {d["id"]: d for d in report["docs"]}
    assert docs["rev"]["retry"]["final_score"] == 0.7 and docs["rev"]["retry"]["qualifying"] is False
    assert "retry" not in docs["once"]
    md = gate_render.render_markdown(report)
    assert "## Retry benefit" in md and "| correspondence | 2 | 2 |" in md


def test_qualifying_archive_yield_and_spend_are_pooled_over_gated_documents(tmp_path):
    q = Bars().quality
    report = _report(tmp_path, [
        {"id": "a", "cls": "correspondence", "score": q, "cost": 0.02},
        {"id": "b", "cls": "correspondence", "score": q - 0.5, "cost": 0.02},
        {"id": "c", "cls": "insurance_claim", "score": 1.0, "stage": "review", "cost": 0.04},
        {"id": "d", "cls": "insurance_claim", "score": 1.0, "cost": 0.02},
    ])
    pooled = report["pooled"]
    assert pooled["correct_archive_rate"] == 0.5
    assert pooled["cost_usd"] == pytest.approx(0.10) and pooled["cost_per_qualifying_archive"] == pytest.approx(0.05)
    assert "retry_benefit" not in report  # no document re-extracted: the report keeps its shape
    assert "Qualifying archive yield" in gate_render.render_markdown(report)


def test_spend_is_not_reported_when_a_document_has_no_cost(tmp_path):
    report = _report(tmp_path, [
        {"id": "a", "cls": "correspondence", "score": 1.0, "cost": 0.02, "attempts": [0.5, 1.0]},
        {"id": "b", "cls": "correspondence", "score": 1.0, "attempts": [0.5, 1.0]},
    ])
    assert report["pooled"]["cost_usd"] is None and report["pooled"]["cost_per_qualifying_archive"] is None
    assert report["retry_benefit"]["cost"] is None and report["retry_benefit"]["cost_per_qualifying_archive"] is None


def test_a_report_written_before_the_yield_was_added_still_renders(tmp_path):
    report = _report(tmp_path, [{"id": "a", "cls": "correspondence", "score": 1.0, "cost": 0.01}])
    for key in ("correct_archive_rate", "cost_usd", "cost_per_qualifying_archive"):
        del report["pooled"][key]
    assert "Qualifying archive yield" not in gate_render.render_markdown(report)
