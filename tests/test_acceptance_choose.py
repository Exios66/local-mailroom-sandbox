"""Acceptance-rule choice: candidates, the paired comparison and the bounded trade."""

from __future__ import annotations

import json

from mailroom_sandbox.job import acceptance_choose as ac
from mailroom_sandbox.job.acceptance_table import routing_digest
from mailroom_sandbox.job.acceptance_replay import Policy

TODAY = Policy(high=0.95, low=0.70, retry_max=2, arbiter_retry_max=0)


def _doc(doc_id, attempts, final_route, selected=None):
    return {"id": doc_id, "class": "insurance_claim", "final_route": final_route, "final_causes": [],
            "selected_attempt": selected,
            "attempts": [{"attempt_no": i + 1, "confidence": c, "verdict": v, "quality": q, "gate_ok": True,
                          "schema_valid": True, "has_extraction": True} for i, (c, v, q) in enumerate(attempts)]}


def _counts(**kw):
    base = {"review_to_correct": 0, "review_to_wrong": 0, "wrong_to_review": 0, "wrong_to_correct": 0,
            "correct_to_wrong": 0, "correct_to_review": 0, "unverifiable": 0,
            "needless_reviews_today": 10, "needless_reviews_candidate": 5,
            "archives_today": 10, "wrong_archives_today": 4, "archives_candidate": 10, "wrong_archives_candidate": 4}
    return {**base, **kw}


def test_the_bounded_trade_allows_two_avoided_reviews_per_added_wrong_archive():
    ok, reasons = ac.qualifies(_counts(review_to_correct=4, review_to_wrong=2, archives_candidate=16,
                                       wrong_archives_candidate=6))
    assert ok and reasons == []
    ok, reasons = ac.qualifies(_counts(review_to_correct=3, review_to_wrong=2, archives_candidate=15,
                                       wrong_archives_candidate=6))
    assert not ok and reasons == ["bounded_trade"]


def test_a_rising_wrong_archive_rate_disqualifies():
    ok, reasons = ac.qualifies(_counts(review_to_correct=8, review_to_wrong=2, archives_candidate=20,
                                       wrong_archives_candidate=9))
    assert not ok and reasons == ["wrong_archive_rate"]


def test_a_candidate_that_avoids_no_review_does_not_qualify():
    ok, reasons = ac.qualifies(_counts(needless_reviews_candidate=10))
    assert not ok and "needless_reviews" in reasons


def test_paired_counts_transitions_and_drops_unverifiable():
    today = [{"id": "a", "route": "review", "correct": None}, {"id": "b", "route": "archived", "correct": True},
             {"id": "c", "route": "unverifiable", "correct": None}]
    cand = [{"id": "a", "route": "archived", "correct": True}, {"id": "b", "route": "archived", "correct": False},
            {"id": "c", "route": "archived", "correct": True}]
    p = ac.paired(today, cand)
    assert (p["review_to_correct"], p["correct_to_wrong"], p["unverifiable"]) == (1, 1, 1)
    assert (p["archives_today"], p["archives_candidate"], p["wrong_archives_candidate"]) == (1, 2, 1)


def test_ties_go_to_the_fewest_changed_settings():
    docs = [_doc("d0", [(0.98, "partial", 0.95)], "review"), _doc("d1", [(0.90, "partial", 0.50)], "review")]
    out = ac.choose_class(docs, TODAY)
    assert out["recommendation"] == "change"
    assert out["knobs"] == {"judge_above_band": False, "judge_band_high": 0.98}
    assert out["paired"]["review_to_correct"] == 1


def test_no_qualifying_candidate_keeps_today():
    docs = [_doc("d0", [(0.97, "complete", 0.95)], "archived", 1)]
    out = ac.choose_class(docs, TODAY)
    assert out["recommendation"] == "keep" and out["knobs"] == {} and out["policy"] == TODAY


def test_the_grid_never_raises_retry_max_or_repeats_today():
    docs = [_doc("d0", [(0.60, None, 0.2), (0.98, "complete", 0.95)], "archived", 2),
            _doc("d1", [(0.40, None, 0.1)], "review")]
    today = Policy(high=0.95, low=0.70, retry_max=2, arbiter_retry_max=2)
    grid = ac.candidate_grid(today, docs)
    assert today not in grid and len(grid) == len(set(grid))
    assert {p.retry_max for p in grid} <= {0, 1, 2} and {p.arbiter_retry_max for p in grid} <= {0, 1, 2}
    assert {p.judge_band_high for p in grid if not p.judge_above_band} == {0.60}  # first attempts only; 0.40 is under 0.50


def _set(prefix, split, n, quality, cls="insurance_claim", revision="cb1e8c98", pre_hf041=False):
    docs = []
    for i in range(n):
        d = _doc(f"{prefix}{i}", [(0.98, "partial", quality)], "review")
        docs.append({**d, "class": cls, "set": split, "text_revision": revision, "pre_hf041": pre_hf041})
    return docs


def test_a_rule_that_reverses_on_the_check_set_is_withdrawn():
    docs = _set("a", "dev", 10, 0.95) + _set("b", "calibration", 10, 0.50)
    out = ac.calibrate(docs, {"insurance_claim": TODAY})["insurance_claim"]
    assert out["recommendation"] == "withdrawn" and out["knobs"] == {}
    assert out["failed_direction"] == "dev->calibration"


def test_a_thin_check_set_is_inconclusive():
    docs = _set("a", "dev", 10, 0.95) + _set("b", "calibration", 3, 0.95)
    out = ac.calibrate(docs, {"insurance_claim": TODAY})["insurance_claim"]
    assert out["recommendation"] == "inconclusive" and out["knobs"] == {}


def test_header_stripped_correspondence_is_never_fitted():
    docs = (_set("a", "dev", 10, 0.95, cls="correspondence", revision="abc123")
            + _set("b", "calibration", 10, 0.95, cls="correspondence", revision="abc123"))
    out = ac.calibrate(docs, {"correspondence": TODAY})["correspondence"]
    assert out["excluded"]["header_unseen"] == 20
    assert out["recommendation"] in ("inconclusive", "keep") and out["knobs"] == {}


def test_judge_band_picks_are_flagged_judge_dependent():
    docs = _set("a", "dev", 10, 0.95, pre_hf041=True) + _set("b", "calibration", 10, 0.95, pre_hf041=True)
    out = ac.calibrate(docs, {"insurance_claim": TODAY})["insurance_claim"]
    assert out["recommendation"] == "change" and out["judge_dependent"] is True
    assert out["knobs"] == {"judge_above_band": False, "judge_band_high": 0.98}
    assert out["excluded"]["pre_hf041"] == 20 and out["waits_on_hf041"] is True


CONF = {"high": 0.95, "low": 0.70, "arbiter_retry_max": 0}


def _pooled(docs, run_source):
    for d in docs:
        d.setdefault("routing_digest", routing_digest(CONF, d["class"]))
    return {"documents": docs, "sensitivity": [], "judge": {"model": "qwen/qwen3.7-flash", "reasoning_effort": "none"},
            "runs": [{"run_id": "r1", "created_at": "2026-11-28", "rows": len(docs), "skipped": {},
                      "source": run_source}]}


def test_report_has_no_machine_paths(tmp_path):
    docs = _set("a", "dev", 10, 0.95) + _set("b", "calibration", 10, 0.95)
    result = ac.build_result(_pooled(docs, str(tmp_path / "runs" / "r1")), CONF)
    text = ac.report_markdown(result)
    assert "/Users" not in text and "/private/tmp" not in text and str(tmp_path) not in text
    assert "insurance_claim" in text and "evidence, not a setting" in text


def test_report_snippet_lists_only_changed_classes():
    docs = (_set("a", "dev", 10, 0.95) + _set("b", "calibration", 10, 0.95)
            + _set("c", "dev", 10, 0.50, cls="contract") + _set("d", "calibration", 10, 0.50, cls="contract"))
    result = ac.build_result(_pooled(docs, "r1"), CONF)
    assert result["classes"]["insurance_claim"]["recommendation"] == "change"
    assert result["classes"]["contract"]["recommendation"] == "keep"
    snippet = ac.yaml_snippet(result)
    assert "insurance_claim:" in snippet and "contract:" not in snippet
    assert "judge_band_high: 0.98" in snippet
    json.dumps(ac.jsonable(result))


def test_documents_under_other_routing_are_counted_and_kept():
    docs = _set("a", "dev", 10, 0.95) + _set("b", "calibration", 10, 0.95)
    for d in docs[::2]:
        d["routing_digest"] = "old"
    result = ac.build_result(_pooled(docs, "r1"), CONF)
    entry = result["classes"]["insurance_claim"]
    assert entry["excluded"]["routing_differs"] == 10 and entry["documents"] == {"dev": 10, "calibration": 10}


def test_a_high_mismatch_share_is_stated_in_the_report():
    docs = _set("a", "dev", 10, 0.95) + _set("b", "calibration", 10, 0.95)
    for d in docs[:6]:
        d["final_route"], d["selected_attempt"] = "archived", 2  # an attempt the replay never archives
    result = ac.build_result(_pooled(docs, "r1"), CONF)
    entry = result["classes"]["insurance_claim"]
    assert entry["mismatch_share"] == 0.3 and entry["mismatch_warning"] is True
    assert "Model mismatch 30.0% (above 20%)" in ac.report_markdown(result)


def test_a_check_set_pick_must_also_meet_the_bounded_trade():
    check = ([_doc(f"w{i}", [(0.99, "complete", 0.5)], "archived", selected=1) for i in range(5)]
             + [_doc(f"r{i}", [(0.98, "partial", 0.5)], "review") for i in range(2)]
             + [_doc("c0", [(0.98, "partial", 0.95)], "review")])
    candidate = Policy(high=0.95, low=0.70, retry_max=2, arbiter_retry_max=0, judge_above_band=False,
                       judge_band_high=0.98)
    p, holds = ac._holds_on(check, candidate, TODAY)
    assert p["review_to_correct"] == 1 and p["review_to_wrong"] == 2 and holds is False


def test_keep_best_is_a_judge_setting():
    assert "keep_best_attempt" in ac.JUDGE_SETTINGS


def test_the_wrong_archive_rate_is_read_over_archives():
    counts = {**_counts(), "documents": 10, "reviews_today": 6, "archives_today": 4, "wrong_archives_today": 2}
    rates = ac._intervals(None, counts)["today"]
    assert rates["wrong_archive_rate"] == 0.5 and rates["review_rate"] == 0.6


def test_a_pick_waiting_on_hf041_is_marked_in_the_snippet():
    docs = _set("a", "dev", 10, 0.95, pre_hf041=True) + _set("b", "calibration", 10, 0.95, pre_hf041=True)
    snippet = ac.yaml_snippet(ac.build_result(_pooled(docs, "r1"), CONF))
    assert "    # insurance_claim waits on HF-041 verdicts" in snippet


def test_today_defaults_to_the_production_slice():
    from mailroom_sandbox.job.routing_audit import thresholds_for

    block = ac.today_confidence(ac.PRODUCTION_SLICE)
    assert str(ac.PRODUCTION_SLICE) == "config/runs/production/slice-0100.yaml"
    contract = thresholds_for(block, "contract")
    assert contract["high"] == 0.95 and contract["caveat_acceptance_parks"] is True
    assert thresholds_for(block, "merger_agreement")["judge_max_passes"] == 1  # staging no-retry posture
    assert thresholds_for(block, "merger_agreement")["arbiter_retry_max"] == 0


def test_a_nondefault_bar_changes_the_fitted_archive_classification():
    docs = [_doc("d0", [(0.97, "complete", 0.85)], "archived", 1)]
    assert ac.choose_class(docs, TODAY, bar=0.8)["today_counts"]["wrong_archives_today"] == 0
    assert ac.choose_class(docs, TODAY, bar=0.9)["today_counts"]["wrong_archives_today"] == 1


def test_new_floors_need_an_existing_calibrated_model_binding():
    from dataclasses import replace

    docs = [_doc("d0", [(0.97, "complete", 0.95)], "archived", 1)]
    assert all(p.archive_floor is None for p in ac.candidate_grid(TODAY, docs))
    bound = replace(TODAY, archive_floor_model="qwen/qwen3.7-flash")
    assert any(p.archive_floor == 0.97 for p in ac.candidate_grid(bound, docs))


def test_report_intervals_use_the_same_paired_population():
    p = {**_counts(), "documents": 1, "archives_today": 0, "reviews_today": 1,
         "wrong_archives_today": 0, "archives_candidate": 1, "reviews_candidate": 0,
         "wrong_archives_candidate": 0}
    baseline = {**p, "documents": 2, "archives_today": 1}
    intervals = ac._intervals(p, baseline)
    assert intervals["today"]["review_rate"] == 1.0
    assert intervals["candidate"]["review_rate"] == 0.0
