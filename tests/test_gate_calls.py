"""The gate reports model calls per document by agent, class and outcome."""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox.job import gate
from mailroom_sandbox.job.gate import Bars
from mailroom_sandbox.job.gate_render import render_markdown

LABELS = {"corporate_record": {"entity_name": "Acme Corp", "record_type": "bylaws"},
          "insurance_claim": {"claim_number": "C-1", "policy_number": "P-9"}}


def _slot(calls):
    return {"calls": calls, "prompt_tokens": 10 * calls, "completion_tokens": calls, "models": ["qwen/qwen3.7-flash"]}


def _run(root, docs):
    run = root / "slice"
    run.mkdir()
    with open(run / "dataset.jsonl", "w") as ds, open(run / "items.jsonl", "w") as it:
        for d in docs:
            ds.write(json.dumps({"id": d["id"], "expected_doc_class": d["cls"],
                                 "expected_fields": json.dumps(LABELS[d["cls"]])}) + "\n")
            pred = {"stage": d.get("stage", "archived"), "extracted_data": {}, "review_causes": d.get("causes", []),
                    "_score": d.get("score", 0.95)}
            item = {"item_id": d["id"], "ok": True, "error": None, "prompt_tokens": 10, "completion_tokens": 5,
                    "pred": pred}
            if "usage" in d:
                item["usage_by_agent"] = {agent: _slot(n) for agent, n in d["usage"].items()}
                item["llm_calls"] = d.get("llm_calls", sum(d["usage"].values()))
            it.write(json.dumps(item) + "\n")
    return run


@pytest.fixture(autouse=True)
def fake_score(monkeypatch):
    monkeypatch.setattr(gate, "_score", lambda row, pred: pred.get("_score"))


def _report(run):
    return gate.gate_report(run, Bars(), audit=False)


CLEAN = {"sorter": 1, "corporate_records_specialist": 1, "judge": 2}
PARKED = {"sorter": 1, "insurance_claims_specialist": 3, "judge": 3, "arbiter": 2}


def test_calls_are_attributed_by_agent_class_and_outcome(tmp_path):
    run = _run(tmp_path, [
        {"id": "c1", "cls": "corporate_record", "usage": CLEAN},
        {"id": "c2", "cls": "corporate_record", "usage": CLEAN},
        {"id": "i1", "cls": "insurance_claim", "stage": "review", "causes": ["below_archive_floor"],
         "usage": PARKED, "llm_calls": 10},  # one call the per-agent capture did not see
    ])
    calls = _report(run)["calls"]
    assert calls["docs"] == 3 and calls["calls"] == 4 + 4 + 10
    assert calls["per_doc"] == pytest.approx(18 / 3, abs=1e-3)
    assert calls["by_agent"]["judge"] == {"calls": 7, "per_doc": round(7 / 3, 3)}
    assert list(calls["by_agent"])[0] == "judge"  # most calls first
    assert calls["unattributed"] == 1
    assert calls["by_class"]["corporate_record"]["per_doc"] == 4
    assert calls["by_class"]["insurance_claim"]["by_agent"]["arbiter"]["calls"] == 2
    assert calls["by_outcome"]["review"]["per_doc"] == 10
    assert set(calls["by_outcome"]) == {"correct_archive", "review"}


def test_a_run_without_per_agent_usage_keeps_its_report_shape(tmp_path):
    report = _report(_run(tmp_path, [{"id": "c1", "cls": "corporate_record"}]))
    assert "calls" not in report
    assert "## Model calls" not in render_markdown(report)


def test_items_without_usage_are_left_out_of_the_denominator(tmp_path):
    run = _run(tmp_path, [{"id": "c1", "cls": "corporate_record", "usage": CLEAN},
                          {"id": "c2", "cls": "corporate_record"}])
    calls = _report(run)["calls"]
    assert calls["docs"] == 1 and calls["per_doc"] == 4


def test_markdown_shows_the_call_table(tmp_path):
    run = _run(tmp_path, [{"id": "c1", "cls": "corporate_record", "usage": CLEAN},
                          {"id": "i1", "cls": "insurance_claim", "stage": "review", "usage": PARKED}])
    md = render_markdown(_report(run))
    assert "## Model calls" in md
    assert "| judge | 5 | 2.50 | 2.00 | 3.00 |" in md
    assert "| **all** | 13 | 6.50 | 4.00 | 9.00 |" in md
    assert "review 9.00 (1 docs)" in md
