"""rb1-cmp1000: the 1,000-document slice and its 25-document smoke, the six arm configs, the
pre-registered cutoffs and in-sample documents, the review-at-cutoffs scoring (sorter_cutoffs), the
smoke gate, the one-arm-at-a-time runner and the filed reports (sorter_cmp). Offline."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox import sorter_cmp as cmp
from mailroom_sandbox import sorter_cutoffs as sc
from mailroom_sandbox.paths import repo_root
from mailroom_sandbox.review_scope import load_review_cost

ROOT = repo_root()
RUNS = ROOT / "config" / "runs"
FILES = cmp.files()


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arms_tests = _load("_sorter_arms_tests", ROOT / "tests" / "test_sorter_arms.py")
HAIKU, QWEN, JEV, LUNA, DEEPSEEK = (a.run_id("full") for a in cmp.ARMS)
SMOKE = [a.run_id("smoke") for a in cmp.ARMS]


def _cfg(run_id: str) -> dict:
    return yaml.safe_load((RUNS / f"{run_id}.yaml").read_text(encoding="utf-8"))


def _assignments() -> dict[str, dict]:
    out = {}
    for line in (ROOT / "config" / "splits" / "runbook-v2" / "assignments.jsonl").read_text().splitlines():
        row = json.loads(line)
        out[row["id"]] = row
    return out


# ---------------------------------------------------------------- slice, configs, cutoffs


def test_check_passes_on_the_committed_experiment():
    assert cmp.check() == []


def test_the_slice_is_the_whole_dev_set_plus_100_pool_documents_and_its_exclusions_are_the_rest():
    ids = cmp.read_ids(FILES["ids"])
    sets = _assignments()
    dev = {i for i, r in sets.items() if r["set"] == "dev"}
    assert len(ids) == 1000 and dev <= set(ids)
    extra = [sets[i] for i in ids if i not in dev]
    assert len(extra) == 100 and {r["set"] for r in extra} == {"pool"}
    assert sorted(r["doc_class"] for r in extra).count("correspondence") == 50
    assert set(cmp.read_ids(FILES["exclude"])) == set(sets) - set(ids)


def test_the_smoke_is_25_slice_documents_covering_every_class_and_the_longest_reads():
    smoke, ids, sets = cmp.read_ids(FILES["smoke_ids"]), set(cmp.read_ids(FILES["ids"])), _assignments()
    assert len(set(smoke)) == 25 and set(smoke) <= ids
    assert {sets[i]["doc_class"] for i in smoke} == set(cmp.CLASSES)
    assert set(cmp.read_ids(FILES["smoke_exclude"])) == set(sets) - set(smoke)
    for longest in ("DOC-4ab4ecd86ecf275d", "DOC-10d9ed3ec90278aa", "DOC-169bbcdc5d9e609c"):  # 739k, 616k, 506k chars
        assert longest in smoke


def test_every_arm_of_a_stage_draws_the_same_documents_on_one_revision_and_label_cut():
    for stage, limit, exclude in (("full", 1000, "config/runs/rb1-cmp1000.exclude.ids"),
                                  ("smoke", 25, "config/runs/rb1-cmp1000.smoke.exclude.ids")):
        blocks = [_cfg(a.run_id(stage))["dataset"] for a in cmp.ARMS]
        assert all(b == blocks[0] for b in blocks)
        assert blocks[0]["staged_overlay"] == "9.3.1-rc.18" and blocks[0]["limit"] == limit
        assert blocks[0]["exclude_ids_file"] == exclude


def test_each_smoke_config_is_its_full_arm_but_for_the_draw_caps_and_tags():
    for arm in cmp.ARMS:
        full, smoke = _cfg(arm.run_id("full")), _cfg(arm.run_id("smoke"))
        assert cmp.config_drift(full, smoke) == []
        assert smoke["job"]["api_cost_cap_usd"] < full["job"]["api_cost_cap_usd"]
        assert "smoke" in smoke["trace"]["tags"]
        changed = json.loads(json.dumps(smoke))
        changed["job"]["concurrency"] = 2
        assert cmp.config_drift(full, changed) == ["job.concurrency"]


def test_the_deepseek_arm_is_the_qwen_arm_with_only_the_model_and_caps_changed():
    for stage in cmp.STAGES:
        qwen = _cfg(next(a for a in cmp.ARMS if a.short == "qwen").run_id(stage))
        deepseek = _cfg(next(a for a in cmp.ARMS if a.short == "deepseek").run_id(stage))
        assert deepseek["engine"]["model"] == "deepseek/deepseek-v4.1-flash-1017"
        ignore = (("run_id",), ("engine", "model"), ("job", "api_cost_cap_usd"), ("trace", "tags"))
        assert cmp.config_drift(cmp._without(qwen, ignore), cmp._without(deepseek, ignore)) == []
    pins = yaml.safe_load((ROOT / "config" / "provider_pins.yaml").read_text())
    assert pins["models"]["deepseek/deepseek-v4.1-flash-1017"]["allow_fallbacks"] is False


def test_every_campaign_run_id_files_under_the_cmp1000_experiment():
    from mailroom_sandbox import report_campaigns as rc

    for run_id in (HAIKU, QWEN, JEV, LUNA, DEEPSEEK, *SMOKE):
        _, exp, _ = rc.experiment_for_run(run_id)
        assert exp.dirname == cmp.EXPERIMENT_DIR


def test_the_llm_arm_is_the_production_sorter_on_haiku_reading_whole_documents_priced_and_pinned():
    cfg = _cfg(HAIKU)
    assert cfg["task"] == "isolated" and cfg["engine"]["model"] == "anthropic/claude-haiku-5.5"
    assert cfg["prompt"]["default"] == {"source": "code-default"}
    assert cfg["confidence"]["correspondence_content_subclass"] is True
    # every merger agreement in the slice is over 150,000 characters: a head read would cut them all
    assert cfg["job"]["long_document_head"] is False and not cfg["job"]["mock"]
    prices = yaml.safe_load((ROOT / "config" / "api_prices.yaml").read_text())["models"]["anthropic/claude-haiku-5.5"]
    assert [t["min_prompt_tokens"] for t in prices["tiers"]] == [0, 100000]
    pins = yaml.safe_load((ROOT / "config" / "provider_pins.yaml").read_text())["models"]["anthropic/claude-haiku-5.5"]
    assert pins["order"] == ["anthropic"] and pins["allow_fallbacks"] is False


def test_the_qwen_arm_is_the_haiku_arm_on_the_production_sorter_model():
    haiku, qwen = _cfg(HAIKU), _cfg(QWEN)
    assert qwen["engine"]["model"] == "qwen/qwen3.7-flash" and qwen["job"]["long_document_head"] is False
    assert cmp.config_drift({**haiku, "engine": None, "job": {**haiku["job"], "api_cost_cap_usd": 0}},
                            {**qwen, "engine": None, "job": {**qwen["job"], "api_cost_cap_usd": 0}}) == []
    pins = yaml.safe_load((ROOT / "config" / "provider_pins.yaml").read_text())["models"]["qwen/qwen3.7-flash"]
    assert pins["order"] == ["alibaba"] and pins["allow_fallbacks"] is False
    cutoffs = sc.load_cutoffs(FILES["cutoffs"])
    assert cutoffs[QWEN]["primary"]["classes"] == cutoffs[HAIKU]["primary"]["classes"]


def test_select_arms_by_short_name_keeps_experiment_order():
    assert [a.short for a in cmp.select_arms("luna,jev")] == ["jev", "luna"]
    assert cmp.select_arms(None) == cmp.ARMS
    with pytest.raises(ValueError, match="unknown arm"):
        cmp.select_arms("gpt")


def test_both_decision_arms_ask_the_same_handoff_free_question_set_with_the_same_window():
    for run_id, model in ((JEV, "typesafe/jev-1.14"), (LUNA, "openai/gpt-6-luna-decisions")):
        cfg = _cfg(run_id)
        assert cfg["task"] == "sorter_reviewer"
        assert cfg["reviewer"] == {"backend": "decisions", "model": model, "questions": "reviewer_decisions_v4.4.1",
                                   "max_input_chars": 1020000}
    qset = yaml.safe_load((ROOT / "config" / "decisions" / "reviewer_decisions_v4.4.1.yaml").read_text())
    assert "handoff" not in qset  # a stand-alone sorter (sorter_arms.arm_model refuses a handoff set)


def test_the_primary_cutoffs_are_the_class_calibrated_ones_staging_runs():
    cutoffs = sc.load_cutoffs(FILES["cutoffs"])
    assert set(cutoffs) == {HAIKU, QWEN, JEV, LUNA, DEEPSEEK}
    # every LLM sorter arm, DeepSeek included, starts at staging's production sorter bands
    assert cutoffs[DEEPSEEK]["primary"]["classes"] == cutoffs[QWEN]["primary"]["classes"]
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


def test_only_lunas_cutoffs_were_fitted_on_slice_documents_and_the_smoke_uses_the_full_arms_cutoffs():
    cutoffs = sc.load_cutoffs(FILES["cutoffs"])
    overlap = set(cmp.read_ids(FILES["overlap"]))
    assert len(overlap) == 270 and overlap <= set(cmp.read_ids(FILES["ids"]))
    assert cutoffs[LUNA]["primary"]["in_sample_ids"] == overlap
    assert not any(cutoffs[r]["primary"]["in_sample_ids"] for r in (HAIKU, QWEN, JEV))
    assert sc.in_sample_ids(cutoffs, [HAIKU, QWEN, JEV]) == frozenset()
    smoke = cmp.stage_cutoffs("smoke")
    assert set(smoke) == set(SMOKE) and smoke[SMOKE[3]] == cutoffs[LUNA]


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
    bad.write_text("schema: mailroom.sorter_cutoffs/v1\narms:\n  a:\n    primary: {classes: {contract: 0.5}, "
                   "in_sample_ids_file: missing.ids}\n")
    with pytest.raises(sc.CutoffError, match="does not exist"):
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


def test_compare_reports_review_without_the_documents_a_cutoff_set_was_fitted_on(tmp_path):
    split = tmp_path / "split"
    split.mkdir()
    (split / "assignments.jsonl").write_text("".join(json.dumps(r) + "\n" for r in arms_tests._docs()))
    ids = arms_tests._dev_ids()
    runs = tmp_path / "runs"
    arms_tests._write_run(runs, "A", ids=ids, conf=0.9)
    arms_tests._write_run(runs, "B", task="sorter_reviewer", model=arms_tests.LUNA, ids=ids, conf=0.9, wrong={ids[1]})
    classes = {c: 0.5 for c in arms_tests.CLASSES}
    cutoffs = {"A": {"primary": {"source": "a", "classes": classes, "in_sample_ids": frozenset()}, "sensitivity": {}},
               "B": {"primary": {"source": "b", "classes": classes, "in_sample_ids": frozenset(ids[:5])},
                     "sensitivity": {}}}
    report = sa.compare(["A", "B"], split_dir=split, runs_root=runs, n_boot=50, n_perm=50, cutoffs=cutoffs)
    assert report["out_of_sample"] == {"n": 25, "excluded": 5, "fitted_by": ["B"]}
    for arm in report["arms"]:  # every arm on the same 25 documents
        assert arm["review"]["primary_out_of_sample"]["n"] == 25
    assert report["arms"][1]["review"]["primary_out_of_sample"]["misroutes"] == 0  # ids[1] was in-sample
    assert report["pairs"]["B"]["review_delta_out_of_sample"]["routed"] == 0
    assert "out of sample: 25 documents" in sa.render(report)


# ---------------------------------------------------------------- smoke gate

REV = "cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea"
SMOKE_IDS = cmp.read_ids(FILES["smoke_ids"])


def _smoke_run(runs: Path, arm, *, wrong=(), unbilled=(), status="verified", mismatch=False, commit="abc1234",
               dirty=False, code_dirty=None, state="done", stage="smoke", ids=None, errors=None):
    sets = _assignments()
    run_id = arm.run_id(stage)
    run = runs / run_id
    run.mkdir(parents=True)
    decision = arm.task == "sorter_reviewer"
    lock = {"run_id": run_id, "task": "sorter_reviewer" if decision else "isolated", "spec_hash": "h-" + run_id,
            "job": {"mock": False, "concurrency": 8}, "engine": {"kind": "openrouter", "model": arm.model},
            "dataset": {"revision": REV, "revision_resolved": REV, "sha256": "s"},
            "git": {"commit": commit, "dirty": dirty, **({} if code_dirty is None else {"code_dirty": code_dirty})}}
    if decision:
        lock["reviewer"] = {"backend": "decisions", "model": arm.model, "questions": "q", "question_set": {"name": "q"}}
    else:
        lock["agent_assignments"] = {"sorter": {"model": arm.model, "provider": "openrouter"}}
    (run / "spec.lock.json").write_text(json.dumps(lock))
    (run / "checkpoint.json").write_text(json.dumps({"state": state}))
    rows, items, served = [], [], []
    for i in ids or SMOKE_IDS:
        cls, sub = sets[i]["doc_class"], sets[i]["subclass"]
        rows.append({"id": i, "doc_text": "x" * 1000, "expected_doc_class": cls, "expected_subclass": sub,
                     "source_revision": REV})
        pred_cls = ("contract" if cls != "contract" else "correspondence") if i in wrong else cls
        pred = {"doc_type": pred_cls, "doc_subclass": sub, ("doc_type_probability" if decision else "confidence"): 0.97}
        item = {"item_id": i, "ok": True, "error": None, "pred": pred, "latency_ms": 2000.0, "prompt_tokens": 1000,
                "completion_tokens": 10, "llm_calls": 1}
        if i in (errors or {}):
            item.update(ok=False, error=errors[i], pred={}, prompt_tokens=None, completion_tokens=None)
        elif i not in unbilled:
            if decision:
                pred["usage"] = {"input_tokens": 1000, "output_tokens": 0, "cost": 0.0002}
            else:
                item["reported_cost_usd"] = 0.002 if arm.short == "haiku" else 0.0005
        items.append(item)
        served.append({"run_id": run_id, "requested_model": arm.model, "served_model": arm.model,
                       "served_provider": {"haiku": "anthropic", "qwen": "alibaba"}.get(arm.short, "decisions"),
                       "status": status if not decision else "unverified", "mismatch": mismatch})
    for name, data in (("dataset.jsonl", rows), ("items.jsonl", items), ("served.jsonl", served)):
        (run / name).write_text("".join(json.dumps(r) + "\n" for r in data))
    return run


def _prepared_slice(runs: Path) -> None:
    """A prepared full-arm dataset: what the projections scale the smoke onto."""
    run = runs / HAIKU
    run.mkdir(parents=True, exist_ok=True)
    (run / "dataset.jsonl").write_text("".join(json.dumps({"id": i, "doc_text": "x" * 1000}) + "\n"
                                               for i in cmp.read_ids(FILES["ids"])))


def _passing_smoke(runs: Path, **haiku) -> None:
    _prepared_slice(runs)
    for arm in cmp.ARMS:
        _smoke_run(runs, arm, **(haiku if arm.suffix.startswith("haiku") else {}))


def test_the_smoke_gate_passes_when_every_pre_registered_criterion_holds(tmp_path):
    _passing_smoke(tmp_path)
    gate = cmp.evaluate_gate(runs=tmp_path)
    assert gate["ok"] is True, json.dumps(gate, indent=1)[:3000]
    names = {c["name"] for c in gate["arms"][SMOKE[0]]["criteria"]}
    assert names == {"finished", "clean_code", "documents", "no_failures", "valid_answers", "billed_cost", "latency",
                     "served_route", "sanity_accuracy", "projected_cost", "projected_wall"}
    proj = gate["arms"][SMOKE[0]]["projection"]
    assert proj["projected_cost_usd"] == pytest.approx(2.0) and proj["projected_wall_seconds"] == pytest.approx(250.0)
    assert gate["smoke_commit"] == "abc1234" and set(gate["fingerprint"]) >= {
        "config/runs/rb1-cmp1000-haiku-5.5.yaml", "config/calibration/rb1-cmp1000.cutoffs.yaml"}
    assert "PASSED" in cmp.render_gate(gate)


@pytest.mark.parametrize("haiku, failing", [
    ({"unbilled": set(SMOKE_IDS[:1])}, "billed_cost"),
    ({"status": "unverified"}, "served_route"),
    ({"mismatch": True}, "served_route"),
    ({"dirty": True}, "clean_code"),
    ({"dirty": True, "code_dirty": ["src/mailroom_sandbox/sorter_arms.py"]}, "clean_code"),
    ({"state": "running"}, "finished"),
    ({"wrong": set(SMOKE_IDS[:12])}, "sanity_accuracy"),
    ({"ids": SMOKE_IDS[:20]}, "documents"),
])
def test_the_smoke_gate_fails_on_each_broken_criterion(tmp_path, haiku, failing):
    _passing_smoke(tmp_path, **haiku)
    gate = cmp.evaluate_gate(runs=tmp_path)
    assert gate["ok"] is False
    failed = {c["name"] for c in gate["arms"][SMOKE[0]]["criteria"] if not c["ok"]}
    assert failing in failed
    assert all(gate["arms"][r]["ok"] for r in SMOKE[1:])


OVER_CONTEXT = ('RuntimeError: Decisions API 400: {"error":{"message":"HTTP 400: '
                '{\\"detail\\":{\\"error_type\\":\\"max_tokens_exceeded\\"}}","code":400}}')


@pytest.mark.parametrize("short, error, passes", [
    ("jev", OVER_CONTEXT, True),  # whole-document reads: a refused long document is the arm's measured failure
    ("jev", "RuntimeError: Decisions API 500: upstream", False),
    ("haiku", OVER_CONTEXT, False),  # the allowance is for the decision arms only
])
def test_an_over_context_refusal_is_allowed_only_for_a_decision_arm(tmp_path, short, error, passes):
    _prepared_slice(tmp_path)
    doc = SMOKE_IDS[0]
    for arm in cmp.ARMS:
        _smoke_run(tmp_path, arm, **({"errors": {doc: error}} if arm.short == short else {}))
    gate = cmp.evaluate_gate(runs=tmp_path)
    run_id = next(a.run_id("smoke") for a in cmp.ARMS if a.short == short)
    crit = {c["name"]: c for c in gate["arms"][run_id]["criteria"]}
    assert crit["no_failures"]["ok"] is passes and crit["billed_cost"]["ok"] is passes
    if passes:
        assert "1 over the model's context, allowed and counted as failures" in crit["no_failures"]["detail"]
        assert "24/24 documents read" in crit["billed_cost"]["detail"]
        reach = gate["arms"][run_id]["context_reach"]
        assert [r["doc_id"] for r in reach["refused"]] == [doc] and reach["shortest_refused_chars"] == 1000
        assert reach["longest_read"]["chars"] == 1000 and reach["longest_read"]["prompt_tokens"] == 1000
        report = cmp.arm_report(run_id, "smoke", runs=tmp_path)
        assert report["arms"][0]["context_reach"] == reach
        assert "## Context reach" in cmp.render_md(report, "t")
        both = cmp.comparison_report([a.run_id("smoke") for a in cmp.ARMS], "smoke", runs=tmp_path)
        refused = next(s for s in both["arms"] if s["run_id"] == run_id)["context_reach"]["refused"][0]
        assert set(refused["prompt_tokens_elsewhere"].values()) == {1000} and len(refused["prompt_tokens_elsewhere"]) == len(cmp.ARMS) - 1
        assert f"refused `{doc}`" in cmp.render_md(both, "t")


def test_a_ledger_row_from_an_earlier_arm_is_not_dirty_code(tmp_path):
    _passing_smoke(tmp_path, dirty=True, code_dirty=[])
    gate = cmp.evaluate_gate(runs=tmp_path)
    clean = next(c for c in gate["arms"][SMOKE[0]]["criteria"] if c["name"] == "clean_code")
    assert clean["ok"] and "no uncommitted code" in clean["detail"]


def test_the_smoke_gate_needs_one_commit_and_a_prepared_slice_to_project_onto(tmp_path):
    for arm in cmp.ARMS:
        _smoke_run(tmp_path, arm, commit="aaa" if arm.suffix.startswith("haiku") else "bbb")
    gate = cmp.evaluate_gate(runs=tmp_path)
    assert not gate["ok"]
    assert not next(c for c in gate["checks"] if c["name"] == "one_commit")["ok"]
    assert "preflight" in next(c for c in gate["arms"][SMOKE[0]]["criteria"] if c["name"] == "projection")["detail"]


def test_a_full_arm_starts_only_while_its_smoke_gate_passed_and_is_current(tmp_path, monkeypatch):
    path = tmp_path / "gate.json"
    monkeypatch.setattr(cmp, "gate_path", lambda base=None: path)
    monkeypatch.setattr(cmp, "code_changed", lambda since, base=None: [])
    assert "no smoke gate" in cmp.gate_refusal()
    gate = {"ok": True, "smoke_commit": "abc1234", "fingerprint": cmp.fingerprint()}
    path.write_text(json.dumps(gate))
    assert cmp.gate_refusal() is None
    path.write_text(json.dumps({**gate, "ok": False}))
    assert "failed" in cmp.gate_refusal()
    path.write_text(json.dumps({**gate, "fingerprint": {**gate["fingerprint"],
                                                        "config/calibration/rb1-cmp1000.cutoffs.yaml": "0" * 64}}))
    assert "rb1-cmp1000.cutoffs.yaml" in cmp.gate_refusal()
    path.write_text(json.dumps(gate))
    monkeypatch.setattr(cmp, "code_changed", lambda since, base=None: ["src/mailroom_sandbox/sorter_arms.py"])
    assert "code changed" in cmp.gate_refusal()


def test_lock_drift_ignores_the_smoke_only_keys_and_names_everything_else():
    lock = {"task": "isolated", "prompt_text_sha": "p", "engine": {"model": "m"}, "run_id": "a",
            "spec_core": {"dataset": {"limit": 1000, "exclude_ids_sha256": "x", "revision": "r"},
                          "job": {"concurrency": 8, "api_cost_cap_usd": 5.0, "max_wall_seconds": 10800}}}
    smoke = json.loads(json.dumps(lock))
    smoke["run_id"] = "b"
    smoke["spec_core"]["dataset"].update(limit=25, exclude_ids_sha256="y")
    smoke["spec_core"]["job"].update(api_cost_cap_usd=1.0, max_wall_seconds=1800)
    assert cmp.lock_drift(lock, smoke) == []
    smoke["prompt_text_sha"] = "q"
    smoke["spec_core"]["job"]["concurrency"] = 2
    assert cmp.lock_drift(lock, smoke) == ["prompt_text_sha", "spec_core.job.concurrency"]


def test_fit_affine_keeps_the_fixed_and_per_character_parts_non_negative():
    assert cmp.fit_affine([0, 10, 20], [1, 2, 3]) == pytest.approx((1.0, 0.1))
    assert cmp.fit_affine([10, 20], [2, 4]) == pytest.approx((0.0, 0.2))
    assert cmp.fit_affine([10, 20], [3, 1])[1] == 0.0  # a falling fit is the mean, never a negative rate
    assert cmp.fit_affine([], []) == (0.0, 0.0)


# ---------------------------------------------------------------- reports


def test_write_reports_files_each_arm_every_pair_the_all_arms_comparison_and_the_gate(tmp_path):
    runs, out = tmp_path / "runs", tmp_path / "out"
    _passing_smoke(runs)
    gate = cmp.evaluate_gate(runs=runs)
    written = cmp.write_reports("smoke", runs=runs, gate=gate, out=out, refresh_index=False)
    names = {p.relative_to(out).as_posix() for p in written}
    for arm in cmp.ARMS:
        assert f"analysis/rb1-cmp1000-smoke-{arm.suffix}.report.md" in names
    from itertools import combinations

    for a, b in combinations([a.suffix for a in cmp.ARMS], 2):  # all six pairs
        assert f"analysis/rb1-cmp1000-smoke-{a}-vs-{b}.comparison.md" in names
    assert {"analysis/rb1-cmp1000-smoke-all-arms.comparison.json", "analysis/rb1-cmp1000-smoke-gate.json",
            "analysis/rb1-cmp1000-smoke-gate.md", "analysis/rb1-cmp1000-smoke.summary.md"} <= names
    assert any(n.startswith("figures/rb1-cmp1000-smoke-all-arms.") and n.endswith(".svg") for n in names)
    md = (out / "analysis" / "rb1-cmp1000-smoke-all-arms.comparison.md").read_text()
    for section in ("## Headline", "## Speed and cost", "## Human review at the class-calibrated cutoffs",
                    "## Class confusion", "## Subclass accuracy", "## Paired tests against the reference", "## Limits"):
        assert section in md
    assert "not evidence about the arms" in md
    report = json.loads((out / "analysis" / "rb1-cmp1000-smoke-all-arms.comparison.json").read_text())
    assert [a["run_id"] for a in report["arms"]] == SMOKE and report["n"] == 25
    assert all(a["review"]["primary"]["n"] == 25 for a in report["arms"])
    summary = (out / "analysis" / "rb1-cmp1000-smoke.summary.md").read_text()
    assert "Smoke gate: **passed**" in summary
    for path in written:
        assert str(tmp_path) not in path.read_text(), path


# ---------------------------------------------------------------- runner


def test_next_arm_runs_in_order_and_waits_for_an_unfinished_arm():
    states = [{"run_id": r, "state": "not_started"} for r in (HAIKU, QWEN, JEV, LUNA)]
    assert cmp.next_arm(states) == (HAIKU, None)
    states[0]["state"] = "done"
    assert cmp.next_arm(states) == (QWEN, None)
    states[1]["state"] = "running"
    run_id, why = cmp.next_arm(states)
    assert run_id is None and "finish it first" in why and "sandbox run resume" in why
    states[1]["state"] = states[2]["state"] = states[3]["state"] = "done"
    assert cmp.next_arm(states)[0] is None


def test_next_arm_starts_the_cheapest_projected_arm_first():
    cost = {HAIKU: 7.01, QWEN: 1.41, JEV: 0.53, LUNA: 1.19}
    # the smoke's projection preflight leaves the full Haiku arm prepared, with nothing read
    states = [{"run_id": HAIKU, "state": "prepared"}] + [{"run_id": r, "state": "not_started"} for r in (QWEN, JEV, LUNA)]
    order = []
    while True:
        run_id, _ = cmp.next_arm(states, cost)
        if run_id is None:
            break
        order.append(run_id)
        next(s for s in states if s["run_id"] == run_id)["state"] = "done"
    assert order == [JEV, LUNA, QWEN, HAIKU]
    states = [{"run_id": HAIKU, "state": "prepared", "items": 3}, {"run_id": JEV, "state": "not_started"}]
    run_id, why = cmp.next_arm(states, cost)  # a prepared arm that has read documents is unfinished
    assert run_id is None and HAIKU in why
    assert cmp.next_arm([{"run_id": HAIKU, "state": "not_started"}, {"run_id": QWEN, "state": "not_started"}],
                        {HAIKU: None, QWEN: 2.0})[0] == QWEN  # an arm without a projection goes last


def test_arm_state_reads_the_checkpoint_and_billed_cost(tmp_path):
    run = tmp_path / HAIKU
    run.mkdir()
    assert cmp.arm_state(HAIKU, tmp_path)["state"] == "not_started"
    (run / "spec.lock.json").write_text("{}")
    assert cmp.arm_state(HAIKU, tmp_path)["state"] == "locked"
    (run / "checkpoint.json").write_text(json.dumps({"state": "done", "cursor": 2, "total": 2}))
    (run / "items.jsonl").write_text(json.dumps({"ok": True, "pred": {"usage": {"cost": 0.25}}}) + "\n"
                                     + json.dumps({"ok": False, "error": "x", "reported_cost_usd": 0.5}) + "\n")
    state = cmp.arm_state(HAIKU, tmp_path)
    assert (state["state"], state["items"], state["failed"], state["billed_usd"]) == ("done", 2, 1, 0.75)


@pytest.fixture
def offline_runner(monkeypatch):
    monkeypatch.setattr(cmp, "check", lambda base=None: [])
    monkeypatch.setattr(cmp, "arm_state", lambda run_id, runs=None: {"run_id": run_id, "state": "not_started"})
    monkeypatch.setattr(cmp, "gate_refusal", lambda base=None, runs=None: None)
    monkeypatch.setattr(cmp, "projected_costs", lambda base=None: {})  # not the filed gate's projections
    monkeypatch.setattr(cmp, "dedicated_key", lambda: "k-dedicated")
    monkeypatch.setattr(cmp, "slice_chars", lambda base=None, runs=None: {"DOC-1": 1})
    calls = []
    return calls, lambda cmd, env: calls.append((cmd, env)) or 0


def test_paid_commands_need_human_initials_and_dry_runs_spend_nothing(offline_runner, capsys):
    calls, run = offline_runner
    assert cmp.run_next(None, run=run) == 2
    assert cmp.run_next("jb", run=run) == 2
    assert cmp.run_smoke(None, run=run) == 2
    assert cmp.run_next(None, dry_run=True, run=run) == 0
    assert cmp.run_smoke(None, dry_run=True, run=run) == 0
    out = capsys.readouterr().out
    assert "run start --config config/runs/rb1-cmp1000-haiku-5.5.yaml --initials XX" in out
    assert "run start --config config/runs/rb1-cmp1000-smoke-luna-v441.yaml --initials XX" in out
    assert calls == []


def test_paid_commands_bill_only_the_dedicated_key(offline_runner, monkeypatch, capsys):
    calls, run = offline_runner
    monkeypatch.setattr(cmp, "run_gate", lambda arms=None: 0)
    assert cmp.run_smoke("JB", run=run) == 0
    assert [c[0][2:4] for c in calls] == [["preflight", "--config"], ["start", "--config"]] * len(cmp.ARMS)
    assert [c[0][4] for c in calls[1::2]] == [f"config/runs/{r}.yaml" for r in SMOKE]
    assert all(env["OPENROUTER_API_KEY"] == "k-dedicated" for _, env in calls)
    assert "k-dedicated" not in capsys.readouterr().out
    calls.clear()
    monkeypatch.setattr(cmp, "dedicated_key", lambda: None)
    assert cmp.run_smoke("JB", run=run) == 2 and cmp.run_next("JB", run=run) == 2
    assert calls == [] and cmp.KEY_ENV in capsys.readouterr().err


def test_dedicated_key_reads_the_environment_first(monkeypatch):
    monkeypatch.setenv(cmp.KEY_ENV, " k-env ")
    assert cmp.dedicated_key() == "k-env"
    monkeypatch.delenv(cmp.KEY_ENV)
    monkeypatch.setenv("SANDBOX_SKIP_DOTENV", "1")
    assert cmp.dedicated_key() is None


def test_projected_costs_read_the_filed_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(cmp, "gate_path", lambda base=None: tmp_path / "gate.json")
    assert cmp.projected_costs() == {}
    (tmp_path / "gate.json").write_text(json.dumps({"arms": {SMOKE[2]: {"projection": {"projected_cost_usd": 0.53}}}}))
    assert cmp.projected_costs() == {HAIKU: None, QWEN: None, JEV: 0.53, LUNA: None, DEEPSEEK: None}


def test_next_refuses_while_the_smoke_gate_is_missing_or_stale(offline_runner, monkeypatch, capsys):
    calls, run = offline_runner
    monkeypatch.setattr(cmp, "gate_refusal", lambda base=None, runs=None: "no smoke gate is filed")
    assert cmp.run_next("JB", run=run) == 2 and cmp.run_next(None, dry_run=True, run=run) == 2
    assert calls == [] and "the full arms are locked" in capsys.readouterr().err


def test_next_starts_nothing_when_the_full_lock_drifted_from_its_smoke_lock(offline_runner, monkeypatch, tmp_path, capsys):
    calls, run = offline_runner
    monkeypatch.setattr(cmp, "runs_root", lambda: tmp_path)
    for run_id, sha in ((HAIKU, "full"), (SMOKE[0], "smoke")):
        (tmp_path / run_id).mkdir()
        (tmp_path / run_id / "spec.lock.json").write_text(json.dumps({"task": "isolated", "prompt_text_sha": sha}))
    assert cmp.run_next("JB", run=run) == 2
    assert [c[0][2] for c in calls] == ["preflight"]
    assert "prompt_text_sha" in capsys.readouterr().err


def test_the_cli_refuses_shared_model_and_prompt_overrides(capsys):
    from argparse import Namespace

    args = Namespace(sorter_cmp_cmd="check", model="x/y", prompt=None, agent_models=None, profile=None,
                     raw_argv=["sorter-cmp", "check", "--model", "x/y"])
    assert cmp.cli(args) == 2 and "--model" in capsys.readouterr().err


def test_a_partial_smoke_runs_only_the_named_arms_and_prepares_the_slice_first(offline_runner, monkeypatch):
    calls, run = offline_runner
    monkeypatch.setattr(cmp, "slice_chars", lambda base=None, runs=None: None)
    gated = []
    monkeypatch.setattr(cmp, "run_gate", lambda arms=None: gated.append([a.short for a in arms]) or 0)
    assert cmp.run_smoke("JB", arms="jev,luna", run=run) == 0
    configs = [c[0][4] for c in calls]
    assert configs[0] == f"config/runs/{HAIKU}.yaml" and calls[0][0][2] == "preflight"  # the slice: no spend
    assert configs[1:] == [f"config/runs/{SMOKE[i]}.yaml" for i in (2, 2, 3, 3)]
    assert gated == [["jev", "luna"]]
    assert cmp.run_smoke("JB", arms="gpt", run=run) == 2


def test_an_added_arm_is_gated_on_its_own_smoke_without_re_running_the_finished_arms(tmp_path):
    _prepared_slice(tmp_path)
    for arm in cmp.ARMS:
        added = arm.short == "deepseek"
        _smoke_run(tmp_path, arm, commit="new0002" if added else "old0001")
        if not added:  # the four original arms already ran in full
            full = tmp_path / arm.run_id("full")
            full.mkdir(exist_ok=True)
            if not (full / "spec.lock.json").is_file():
                (full / "spec.lock.json").write_text(json.dumps({"git": {"commit": "old0001"}}))
            (full / "checkpoint.json").write_text(json.dumps({"state": "done"}))
    gate = cmp.evaluate_gate(runs=tmp_path)
    one = next(c for c in gate["checks"] if c["name"] == "one_commit")
    assert one["ok"] and "settled arms at ['old0001']" in one["detail"]
    assert gate["smoke_commit"] == "new0002" and len(gate["settled"]) == len(cmp.ARMS) - 1
    assert cmp.next_arm([cmp.arm_state(a.run_id("full"), tmp_path) for a in cmp.ARMS])[0] == DEEPSEEK


def test_the_gate_of_a_partial_smoke_is_incomplete_not_failed(tmp_path):
    _prepared_slice(tmp_path)
    for arm in cmp.select_arms("jev,luna"):
        _smoke_run(tmp_path, arm)
    gate = cmp.evaluate_gate(runs=tmp_path)
    assert gate["ok"] is False and gate["pending"] == [SMOKE[0], SMOKE[1], SMOKE[4]]
    assert gate["arms"][SMOKE[2]]["ok"] and gate["arms"][SMOKE[3]]["ok"]
    assert next(c for c in gate["checks"] if c["name"] == "scorer")["ok"]
    assert "INCOMPLETE" in cmp.render_gate(gate)


def test_jsonl_keeps_rows_whose_text_holds_a_line_separator(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = [{"id": "a", "text": "one two"}, {"id": "b", "text": "three"}]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n{"id": "c", "te', encoding="utf-8")
    assert cmp._jsonl(path) == rows  # a partial last line, still being written, is skipped
    path.write_text('{"id": "a"}\nnot json\n{"id": "b"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        cmp._jsonl(path)


# ---------------------------------------------------------------- decision views


def _row(i, cls="contract", conf=0.9, ok=True, failed=False):
    from types import SimpleNamespace

    return SimpleNamespace(doc_id=f"D{i:03d}", pred_class=None if failed else cls, confidence=None if failed else conf,
                           class_ok=ok and not failed, failed=failed, abstained=False)


def test_tuned_review_scores_each_fold_at_cutoffs_fitted_on_the_others():
    rows = [_row(i, conf=0.9) for i in range(40)] + [_row(40 + i, conf=0.5, ok=i % 2 == 0) for i in range(20)]
    rows.append(_row(99, failed=True))
    t = cmp.tuned_review(rows, task="isolated")
    assert t["cutoffs_all_data"] == {"contract": 0.9}  # the 0.5 band is 50% right: below the 95% target
    assert "D099" in t["routed_ids"] and t["routed"] == 21 and t["misroutes"] == 0
    assert t["auto_class_accuracy"] == 1.0 and t["n"] == 61
    assert cmp.tuned_review(rows, task="isolated") == t  # seeded: deterministic


def test_break_even_finds_the_crossover_and_the_cheapest_arm_per_review_cost():
    lines = {"a": {"api_per_1k": 0.5, "basis": "billed", "reviews_per_1k": 26.0, "misroutes_per_1k": 2.0},
             "b": {"api_per_1k": 0.8, "basis": "billed", "reviews_per_1k": 7.0, "misroutes_per_1k": 2.0},
             "c": {"api_per_1k": 5.0, "basis": "billed", "reviews_per_1k": 593.0, "misroutes_per_1k": 0.0}}
    be = cmp.break_even(lines, 1000)
    assert be["pairs"]["a|b"]["crossover_usd_per_review"] == pytest.approx(0.3 / 19)
    assert be["pairs"]["a|c"]["crossover_usd_per_review"] is None  # c is never cheaper
    assert [e["run_id"] for e in be["envelope"]] == ["a", "b"]
    assert be["envelope"][1]["from_usd_per_review"] == pytest.approx(0.3 / 19)


def test_routing_overlap_counts_shared_and_extra_reviews():
    out = cmp.routing_overlap({"a": {"1", "2", "3"}, "b": {"3", "4"}}, {"a": {"4"}, "b": {"1"}}, 10)
    o = out["a|b"]
    assert (o["both"], o["only_a"], o["only_b"], o["neither"]) == (1, 2, 1, 6)
    assert o["only_a_catching_b_misroutes"] == 1 and o["only_b_catching_a_misroutes"] == 1


def test_aurc_is_zero_for_a_perfect_ranking_and_counts_failures_last():
    assert cmp.aurc([_row(i) for i in range(5)]) == 0.0
    bad_first = [_row(0, conf=0.99, ok=False)] + [_row(i, conf=0.5) for i in range(1, 5)]
    good_first = [_row(0, conf=0.1, ok=False)] + [_row(i, conf=0.5) for i in range(1, 5)]
    assert cmp.aurc(bad_first) > cmp.aurc(good_first) > 0
    assert cmp.aurc([_row(0, failed=True), _row(1)]) == pytest.approx((0 + 0.5) / 2)


def test_billed_api_cost_counts_an_over_context_refusal_as_zero_and_nothing_else():
    s = {"n": 1000, "cost": {"provider_reported_docs": 999, "provider_reported_usd": 0.5},
         "context_reach": {"refused": [{"doc_id": "x"}]}}
    api, basis = cmp.billed_api_per_1k(s)
    assert api == pytest.approx(0.5) and "1 over-context refusal" in basis
    assert cmp.billed_api_per_1k({**s, "context_reach": {"refused": []}}) == (None, "not billed on every document")


def test_comparisons_carry_the_decision_views_csvs_and_a_linted_break_even_figure(tmp_path):
    from mailroom_sandbox import comparison_figures, figure_style

    _prepared_slice(tmp_path)
    for arm in cmp.ARMS:
        _smoke_run(tmp_path, arm)
    report = cmp.comparison_report([a.run_id("smoke") for a in cmp.ARMS], "smoke", runs=tmp_path)
    assert all({"decision_metrics", "tuned_review"} <= set(s) for s in report["arms"])
    assert report["break_even"]["primary"] and set(report["routing_overlap"]) == {"primary", "tuned"}
    assert report["break_even"]["comparable"] is False  # 25 documents: not a cost comparison
    md = cmp.render_md(report, "t")
    for heading in ("## Decision table", "## Review at each arm's own tuned cutoffs", "## Break-even review cost",
                    "## Who sends what to a person"):
        assert heading in md
    table = md.split("## Decision table")[1].split("\n\n")[1].splitlines()[2:]
    assert table and all(row.count("%") >= 6 and "| – |" not in row for row in table), table  # rates with intervals
    assert cmp.metrics_csv(report).startswith("run_id,metric,view,value,lo,hi,k,n\n")
    assert "crossover_usd_per_review" in cmp.break_even_csv(report).split("\n")[0]
    figs = comparison_figures.build(report)
    assert figure_style.lint_svg(figs["break-even"]) == [] and figure_style.lint_svg(figs["break-even-tuned"]) == []
    assert "Cost is not yet comparable" in figs["break-even"]
    assert comparison_figures.build(report)["break-even"] == figs["break-even"]


SUITE = ("accuracy", "class-f1", "subclass", "confusion", "risk-coverage", "reliability", "review-views",
         "routing-overlap")


def test_the_visualization_suite_builds_linted_deterministic_figures(tmp_path):
    from mailroom_sandbox import comparison_figures, figure_style

    _prepared_slice(tmp_path)
    for arm in cmp.ARMS:
        _smoke_run(tmp_path, arm)
    report = cmp.comparison_report([a.run_id("smoke") for a in cmp.ARMS], "smoke", runs=tmp_path)
    assert {s["display_name"] for s in report["arms"]} == set(cmp.DISPLAY_NAMES.values())
    assert all(s["decision_metrics"]["reliability"] for s in report["arms"])
    reach = {s["run_id"]: [(1000 * (i + 1), 4000 + i, i == 0 and s["run_id"].endswith("jev-1.14-v441"))
                           for i in range(5)] for s in report["arms"]}
    figs = comparison_figures.build(report, reach=reach)
    for name in SUITE + ("context-reach",):
        assert name in figs, name
        assert figure_style.lint_svg(figs[name]) == [], (name, figure_style.lint_svg(figs[name]))
    assert comparison_figures.build(report, reach=reach) == figs
    assert "Jev-1.14 refused this 1,000-character document" in figs["context-reach"]
    assert "context-reach" not in comparison_figures.build(report)  # no reach points, no figure


def test_the_suite_skips_reports_without_decision_views():
    from mailroom_sandbox import comparison_figures

    report = {"reference": "a", "n": 2, "labels": ["contract"], "arms": [
        {"run_id": "a", "model": "m-a", "role": "sorter"}, {"run_id": "b", "model": "m-b", "role": "sorter"}]}
    for fn in (comparison_figures._accuracy, comparison_figures._class_f1, comparison_figures._subclass,
               comparison_figures._confusion, comparison_figures._risk_coverage, comparison_figures._reliability,
               comparison_figures._review_views, comparison_figures._routing_overlap):
        assert fn(None, report) is None


def test_confusion_abbreviations_are_unique_prefixes():
    from mailroom_sandbox.comparison_figures import _abbreviations

    cols = ["contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement"]
    assert _abbreviations(cols) == {"contract": "Con", "corporate_record": "Corp", "correspondence": "Corr",
                                    "insurance_claim": "Ins", "merger_agreement": "Mer"}


def test_panel_figures_lift_the_heading_above_panel_titles():
    from mailroom_sandbox import figure_style as fs

    def build(clear):
        f = fs.Fig("test")
        fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 2.4))
        for ax in axes:
            ax.plot([0, 1], [0, 1])
            ax.set_title("Panel", loc="left")
        fs.heading(fig, axes[0], "A finding", "What is measured", "Source: test", above_panel_titles=clear)
        fig.canvas.draw()
        fs._place_heading(fig)
        sub = next(t for t in fig.texts if t.get_gid() == "subtitle")
        r = fig.canvas.get_renderer()
        return sub.get_window_extent(r).y0 - axes[0]._left_title.get_window_extent(r).y1

    assert build(False) < 0 < build(True)


def test_scale_projections_need_comparable_cost_and_lint_clean(tmp_path):
    from mailroom_sandbox import comparison_figures, figure_style

    _prepared_slice(tmp_path)
    for arm in cmp.ARMS:
        _smoke_run(tmp_path, arm)
    report = cmp.comparison_report([a.run_id("smoke") for a in cmp.ARMS], "smoke", runs=tmp_path)
    figs = comparison_figures.build(report)
    assert "scale-projection" not in figs and "scale-total" not in figs  # 25 documents: no cost projection
    comparable = {**report, "break_even": {**report["break_even"], "comparable": True}}
    figs = comparison_figures.build(comparable)
    for name in ("scale-projection", "scale-total"):
        assert figure_style.lint_svg(figs[name]) == [], (name, figure_style.lint_svg(figs[name]))
    assert "25M a month" in figs["scale-projection"] and "Straight-line projection" in figs["scale-total"]
    assert comparison_figures.build(comparable)["scale-total"] == figs["scale-total"]


def test_compact_numbers():
    from mailroom_sandbox.comparison_figures import _compact

    assert [_compact(v) for v in (0, 0.5, 950, 1_000, 1_500, 25_000, 3_780_000, 2e9)] == \
        ["0", "0.50", "950", "1k", "1.5k", "25k", "3.8M", "2B"]
    assert _compact(196_000, "$") == "$196k"
