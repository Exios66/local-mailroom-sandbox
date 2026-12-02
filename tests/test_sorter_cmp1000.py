"""sorter-cmp1000: the 1,000-document slice, the three arm configs, the pre-registered cutoffs, the
review-at-cutoffs scoring (sorter_cutoffs) and the one-arm-at-a-time runner. Offline."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox import sorter_cutoffs as sc
from mailroom_sandbox.paths import repo_root
from mailroom_sandbox.review_scope import load_review_cost

ROOT = repo_root()
RUNS = ROOT / "config" / "runs"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = _load("sorter_cmp1000", ROOT / "scripts" / "sorter_cmp1000.py")
arms_tests = _load("_sorter_arms_tests", ROOT / "tests" / "test_sorter_arms.py")
HAIKU, JEV, LUNA = (run_id for _, run_id in runner.ARMS)


def _cfg(run_id: str) -> dict:
    return yaml.safe_load((RUNS / f"{run_id}.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- slice, configs, cutoffs


def test_the_slice_is_the_whole_dev_set_plus_100_pool_documents_and_its_exclusions_are_the_rest():
    assert runner.check() == []
    ids = runner._ids(runner.IDS)
    sets = {}
    for line in (ROOT / "config" / "splits" / "runbook-v2" / "assignments.jsonl").read_text().splitlines():
        row = json.loads(line)
        sets[row["id"]] = row
    dev = {i for i, r in sets.items() if r["set"] == "dev"}
    assert len(ids) == 1000 and dev <= set(ids)
    extra = [sets[i] for i in ids if i not in dev]
    assert len(extra) == 100 and {r["set"] for r in extra} == {"pool"}
    assert sorted(r["doc_class"] for r in extra).count("correspondence") == 50
    assert set(runner._ids(runner.EXCLUDE)) == set(sets) - set(ids)


def test_every_arm_draws_the_same_documents_on_one_revision_and_label_cut():
    blocks = [_cfg(run_id)["dataset"] for _, run_id in runner.ARMS]
    assert all(b == blocks[0] for b in blocks)
    assert blocks[0]["staged_overlay"] == "9.3.1-rc.18" and blocks[0]["limit"] == 1000
    assert blocks[0]["exclude_ids_file"] == "config/runs/sorter-cmp1000.exclude.ids"


def test_the_llm_arm_is_the_production_sorter_on_haiku_and_is_priced_and_pinned():
    cfg = _cfg(HAIKU)
    assert cfg["task"] == "isolated" and cfg["engine"]["model"] == "anthropic/claude-haiku-5.5"
    assert cfg["prompt"]["default"] == {"source": "code-default"}
    assert cfg["confidence"]["correspondence_content_subclass"] is True
    assert cfg["job"]["long_document_head"] is True and not cfg["job"]["mock"]
    prices = yaml.safe_load((ROOT / "config" / "api_prices.yaml").read_text())["models"]["anthropic/claude-haiku-5.5"]
    assert [t["min_prompt_tokens"] for t in prices["tiers"]] == [0, 100000]
    pins = yaml.safe_load((ROOT / "config" / "provider_pins.yaml").read_text())["models"]["anthropic/claude-haiku-5.5"]
    assert pins["order"] == ["anthropic"] and pins["allow_fallbacks"] is False


def test_both_decision_arms_ask_the_same_handoff_free_question_set_with_the_same_window():
    for run_id, model in ((JEV, "typesafe/jev-1.14"), (LUNA, "openai/gpt-6-luna-decisions")):
        cfg = _cfg(run_id)
        assert cfg["task"] == "sorter_reviewer"
        assert cfg["reviewer"] == {"backend": "decisions", "model": model, "questions": "reviewer_decisions_v4.4.1",
                                   "max_input_chars": 1020000}
    qset = yaml.safe_load((ROOT / "config" / "decisions" / "reviewer_decisions_v4.4.1.yaml").read_text())
    assert "handoff" not in qset  # a stand-alone sorter (sorter_arms.arm_model refuses a handoff set)


def test_the_primary_cutoffs_are_the_class_calibrated_ones_staging_runs():
    cutoffs = sc.load_cutoffs(runner.CUTOFFS)
    assert set(cutoffs) == {HAIKU, JEV, LUNA}
    production = yaml.safe_load((RUNS / "production" / "slice-0100.yaml").read_text())
    assert cutoffs[JEV]["primary"]["classes"] == production["reviewer"]["classes"]
    for spec in [cutoffs[JEV]["primary"], cutoffs[LUNA]["primary"], *cutoffs[JEV]["sensitivity"].values()]:
        source = json.loads((ROOT / spec["source"]).read_text())
        assert spec["classes"] == {k: v["cutoff"] for k, v in source["classes"].items()}, spec["source"]
    bands = production["confidence"]["by_class"]
    haiku = cutoffs[HAIKU]["primary"]["classes"]
    assert haiku["contract"] == bands["contract"]["high"]
    assert haiku["corporate_record"] == bands["corporate_record"]["high"]
    assert haiku["insurance_claim"] == bands["insurance_claim"]["sorter_high"]


def test_load_cutoffs_refuses_a_bad_file(tmp_path):
    bad = tmp_path / "c.yaml"
    bad.write_text("schema: mailroom.sorter_cutoffs/v1\narms:\n  a:\n    primary: {classes: {contract: 1.5}}\n")
    with pytest.raises(sc.CutoffError, match="in \\[0, 1\\]"):
        sc.load_cutoffs(bad)
    bad.write_text("schema: other\narms: {}\n")
    with pytest.raises(sc.CutoffError, match="schema"):
        sc.load_cutoffs(bad)
    bad.write_text("schema: mailroom.sorter_cutoffs/v1\narms:\n  a: {}\n")
    with pytest.raises(sc.CutoffError, match="no primary"):
        sc.load_cutoffs(bad)


# ---------------------------------------------------------------- review at cutoffs


def _row(doc_id, truth, pred, conf, *, sub_ok=True, failed=False, abstained=False, chars=1500, sub=True):
    return sa.Outcome(doc_id=doc_id, truth_class=truth, pred_class=sa.FAILED if failed else pred,
                      class_ok=(not failed and truth == pred), sub_scored=sub, sub_ok=sub_ok and truth == pred,
                      unit_scored=sub, unit_ok=sub_ok and truth == pred, failed=failed,
                      confidence=None if failed else conf, latency_ms=100.0, cost_usd=0.0, reported_cost_usd=None,
                      abstained=abstained, truth_sub="email", pred_sub="email" if sub_ok else "memo", chars=chars)


ROWS = [
    _row("d1", "contract", "contract", 0.99),
    _row("d2", "contract", "corporate_record", 0.97),          # confident and wrong: a misroute
    _row("d3", "correspondence", "correspondence", 0.40),      # right but below its cutoff: avoidable review
    _row("d4", "correspondence", "correspondence", 0.90, sub_ok=False),  # unattended, subclass wrong
    _row("d5", "insurance_claim", "insurance_claim", 0.99, failed=True),
    _row("d6", "insurance_claim", "insurance_claim", 0.99, abstained=True),
]
CUTS = {"contract": 0.9, "corporate_record": 0.9, "correspondence": 0.5, "insurance_claim": 0.9}


def test_review_route_names_why_a_document_goes_to_a_person():
    reasons = [sc.review_route(r, CUTS, task="sorter_reviewer") for r in ROWS]
    assert reasons == [None, None, "below_cutoff", None, "failed", "contract_park"]
    # an LLM sorter's own band routing is replaced by the cutoffs, not added to them
    assert sc.review_route(ROWS[5], CUTS, task="isolated") is None
    assert sc.review_route(ROWS[0], {}, task="isolated") == "no_cutoff"


def test_review_at_cutoffs_counts_reviews_misroutes_and_hours():
    cost = load_review_cost()
    review = sc.review_at_cutoffs(ROWS, CUTS, task="sorter_reviewer", cost=cost)
    assert (review["routed"], review["auto"], review["misroutes"]) == (3, 3, 1)
    assert review["misroute_ids"] == ["d2"] and review["subclass_misroutes"] == 1
    assert review["review_reduction_vs_all"] == pytest.approx(0.5)
    assert review["avoidable_reviews"] == 2  # d3 and d6 were right; the failure is not avoidable
    assert review["reasons"] == {"below_cutoff": 1, "contract_park": 1, "failed": 1}
    per_doc = cost["full_review"]["base_minutes"] + 1500 / cost["full_review"]["chars_per_minute"]
    assert review["review_hours"] == pytest.approx(3 * per_doc / 60)
    assert review["by_class"]["contract"] == {"n": 2, "routed": 0, "auto": 2, "misroutes": 1}
    assert sc.review_at_cutoffs(ROWS, CUTS, task="sorter_reviewer")["review_hours"] is None


def test_risk_coverage_routes_more_as_the_cutoff_rises_and_review_delta_compares_with_the_reference():
    sweep = sc.risk_coverage(ROWS, task="isolated")
    routed = [row["routed"] for row in sweep]
    assert routed == sorted(routed) and sweep[0]["routed"] == 1 and sweep[-1]["routed"] == 4
    ref = sc.review_at_cutoffs(ROWS, {c: 0.995 for c in CUTS}, task="isolated")
    arm = sc.review_at_cutoffs(ROWS, CUTS, task="isolated")
    delta = sc.review_delta(ref, arm)
    assert delta["review_reduction_docs"] == ref["routed"] - arm["routed"] > 0
    assert delta["misroute_change"] == arm["misroutes"] - ref["misroutes"]


def test_class_detail_has_the_confusion_matrix_and_precision_and_recall():
    detail = sc.class_detail(ROWS, ["contract", "corporate_record", "correspondence", "insurance_claim"])
    assert detail["matrix"]["contract"]["corporate_record"] == 1
    assert detail["matrix"]["insurance_claim"][sa.FAILED] == 1 and sa.FAILED in detail["cols"]
    contract = detail["per_class"]["contract"]
    assert (contract["precision"], contract["recall"]) == (1.0, 0.5)
    assert detail["per_class"]["corporate_record"]["precision"] == 0.0
    assert detail["confusions"][0]["n"] == 1
    lat = sc.latency_stats(ROWS)
    assert lat["mean"] == 100.0 and lat["p99"] == 100.0


def test_subclass_detail_reports_accuracy_per_true_class_and_its_confusions():
    detail = sc.subclass_detail(ROWS)
    corr = detail["correspondence"]
    assert (corr["scored"], corr["correct"], corr["class_right"]) == (2, 1, 2)
    assert corr["confusions"] == [{"truth": "email", "pred": "memo", "n": 1}]


def test_compare_with_cutoffs_adds_review_per_arm_and_the_change_against_the_reference(tmp_path):
    split = tmp_path / "split"
    split.mkdir()
    docs = arms_tests._docs()
    (split / "assignments.jsonl").write_text("".join(json.dumps(r) + "\n" for r in docs))
    ids = arms_tests._dev_ids()
    runs = tmp_path / "runs"
    arms_tests._write_run(runs, "A", ids=ids, conf=0.9)
    arms_tests._write_run(runs, "B", task="sorter_reviewer", model=arms_tests.LUNA, ids=ids, conf=0.9,
                          abstain={ids[0]: "document_form:fragment_or_excerpt"}, wrong={ids[1]})
    classes = {c: 0.95 for c in arms_tests.CLASSES}
    cutoffs = {"A": {"primary": {"source": "a", "classes": classes}, "sensitivity": {}},
               "B": {"primary": {"source": "b", "classes": {c: 0.5 for c in classes}},
                     "sensitivity": {"strict": {"source": "s", "classes": classes}}}}
    report = sa.compare(["A", "B"], split_dir=split, runs_root=runs, n_boot=50, n_perm=50, cutoffs=cutoffs,
                        review_cost=load_review_cost())
    a, b = report["arms"]
    assert a["review"]["primary"]["routed"] == 30  # 0.9 is under every 0.95 band
    assert b["review"]["primary"]["routed"] == 1 and b["review"]["primary"]["misroutes"] == 1
    assert b["review"]["sensitivity"]["strict"]["routed"] == 30
    assert report["pairs"]["B"]["review_delta"]["review_reduction_docs"] == 29
    assert a["class_detail"]["per_class"] and b["latency_ms"]["mean"] is not None
    text = sa.render(report)
    assert "review at primary cutoffs" in text and "confusion (rows truth" in text
    with pytest.raises(sa.ArmError, match="no cutoffs"):
        sa.compare(["A", "B"], split_dir=split, runs_root=runs, n_boot=50, n_perm=50, cutoffs={"A": cutoffs["A"]})


# ---------------------------------------------------------------- runner


def test_next_arm_runs_in_order_and_waits_for_an_unfinished_arm():
    states = [{"run_id": r, "state": "not_started"} for _, r in runner.ARMS]
    assert runner.next_arm(states) == (HAIKU, None)
    states[0]["state"] = "done"
    assert runner.next_arm(states) == (JEV, None)
    states[1]["state"] = "running"
    run_id, why = runner.next_arm(states)
    assert run_id is None and "finish it first" in why and "sandbox run resume" in why
    states[1]["state"] = states[2]["state"] = "done"
    assert runner.next_arm(states)[0] is None


def test_arm_state_reads_the_checkpoint_and_billed_cost(tmp_path):
    run = tmp_path / HAIKU
    run.mkdir()
    assert runner.arm_state(HAIKU, tmp_path)["state"] == "not_started"
    (run / "spec.lock.json").write_text("{}")
    assert runner.arm_state(HAIKU, tmp_path)["state"] == "locked"
    (run / "checkpoint.json").write_text(json.dumps({"state": "done", "cursor": 2, "total": 2}))
    (run / "items.jsonl").write_text(json.dumps({"ok": True, "pred": {"usage": {"cost": 0.25}}}) + "\n"
                                     + json.dumps({"ok": False, "error": "x", "reported_cost_usd": 0.5}) + "\n")
    state = runner.arm_state(HAIKU, tmp_path)
    assert (state["state"], state["items"], state["failed"], state["billed_usd"]) == ("done", 2, 1, 0.75)


def test_next_needs_human_initials_and_dry_run_spends_nothing(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(runner.subprocess, "call", lambda *a, **k: calls.append(a) or 0)
    monkeypatch.setattr(runner, "arm_state", lambda run_id, root=None: {"run_id": run_id, "state": "not_started"})
    assert runner.main(["next"]) == 2
    assert runner.main(["next", "--initials", "jb"]) == 2
    assert runner.main(["next", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "run preflight --config config/runs/sorter-cmp1000-rc18-haiku-5.5.yaml" in out
    assert "run start --config config/runs/sorter-cmp1000-rc18-haiku-5.5.yaml --initials XX" in out
    assert calls == []
