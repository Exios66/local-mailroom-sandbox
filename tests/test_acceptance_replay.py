"""Acceptance-rule replay: recorded attempts routed under a candidate policy."""

from __future__ import annotations

from dataclasses import replace

from mailroom_sandbox.job import acceptance_replay as ar

TODAY = ar.Policy(high=0.95, low=0.70, retry_max=2, arbiter_retry_max=2)


def _doc(attempts, final_route, selected=None, causes=()):
    return {"id": "d0", "class": "insurance_claim", "final_route": final_route, "final_causes": list(causes),
            "selected_attempt": selected,
            "attempts": [{"attempt_no": i + 1, "confidence": c, "verdict": v, "quality": q, "schema_valid": True,
                          "gate_ok": True, "has_extraction": c is not None}
                         for i, (c, v, q) in enumerate(attempts)]}


def test_today_reproduces_the_recorded_archive():
    doc = _doc([(0.97, "complete", 0.95)], "archived", selected=1)
    (out,) = ar.replay_all([doc], TODAY, today=TODAY)
    assert out["route"] == "archived" and out["attempt_no"] == 1 and out["correct"] is True


def test_a_mismatch_with_the_record_is_unverifiable_for_every_policy():
    doc = _doc([(0.97, "complete", 0.95)], "review")
    for policy in (TODAY, replace(TODAY, retry_max=0)):
        (out,) = ar.replay_all([doc], policy, today=TODAY)
        assert out["route"] == "unverifiable" and out["reason"] == "model_mismatch"


def test_skipping_the_judge_above_the_band_archives_the_first_good_read():
    today = replace(TODAY, arbiter_retry_max=1)
    doc = _doc([(0.98, "partial", 0.95), (0.98, "partial", 0.90)], "review")
    assert ar.replay_document(doc, today)["route"] == "review"
    candidate = replace(today, judge_above_band=False, judge_band_high=0.97)
    (out,) = ar.replay_all([doc], candidate, today=today)
    assert out["route"] == "archived" and out["attempt_no"] == 1 and out["correct"] is True


def test_a_retry_the_run_never_made_is_unverifiable():
    today = replace(TODAY, retry_max=1)
    doc = _doc([(0.5, None, 0.3), (0.5, None, 0.4)], "review")
    (out,) = ar.replay_all([doc], replace(today, retry_max=2), today=today)
    assert out["route"] == "unverifiable" and out["reason"] == "unrecorded_retry"


def test_keep_best_archives_the_better_earlier_read():
    history = [{"attempt_no": 1, "confidence": 0.96, "verdict": "complete", "quality": 0.95, "gate_ok": True},
               {"attempt_no": 2, "confidence": 0.93, "verdict": "complete", "quality": 0.70, "gate_ok": True}]
    assert ar.selected_attempt(history, judged={1, 2})["attempt_no"] == 1
    assert ar.selected_attempt(history, judged={1})["attempt_no"] == 2  # an unjudged latest is kept


def test_keep_best_follows_the_vendored_ranking():
    doc = _doc([(0.96, "partial", 0.95), (0.93, "complete", 0.70)], "archived", selected=2)
    out = ar.replay_document(doc, replace(TODAY, keep_best_attempt=True))
    assert out["route"] == "archived" and out["attempt_no"] == 2 and out["correct"] is False


def test_a_failed_read_never_archives():
    doc = _doc([(None, None, None)], "review")
    out = ar.replay_document(doc, ar.Policy(high=0.0, low=0.0, retry_max=0))
    assert out["route"] == "review"


def test_the_archive_floor_retries_then_reviews():
    policy = replace(TODAY, archive_floor=0.97, retry_max=1)
    doc = _doc([(0.95, None, 0.6), (0.96, "complete", 0.92)], "archived", selected=2)
    out = ar.replay_document(doc, policy)
    assert out["route"] == "review" and out["reason"] == "below_archive_floor"


def test_needless_review_is_flagged():
    today = replace(TODAY, arbiter_retry_max=1)
    doc = _doc([(0.9, "partial", 0.95), (0.9, "partial", 0.6)], "review")
    out = ar.replay_document(doc, today)
    assert out["route"] == "review" and out["needless_review"] is True
    assert ar.replay_document(_doc([(0.9, "partial", 0.5)], "review"), replace(today, arbiter_retry_max=0)
                              )["needless_review"] is False


def test_review_causes_outside_extraction_stay_review_under_every_policy():
    doc = _doc([(0.99, "complete", 0.99)], "review", causes=["reviewer_disagreement"])
    loose = replace(TODAY, low=0.0, judge_above_band=False, judge_band_high=0.0)
    for policy in (TODAY, loose):
        (out,) = ar.replay_all([doc], policy, today=TODAY)
        assert out["route"] == "review" and out["reason"] == "fixed_review" and out["needless_review"] is False


def test_from_thresholds_reads_the_extraction_band():
    block = {"high": 0.95, "low": 0.70, "extraction_low": 0.80, "archive_min_extraction_confidence": 0.97,
             "judge_above_band": False, "judge_band_high": 0.99, "retry_max": 1, "arbiter_retry_max": 3}
    p = ar.Policy.from_thresholds(block)
    assert (p.low, p.archive_floor, p.judge_above_band, p.judge_band_high, p.retry_max, p.arbiter_retry_max) == (
        0.80, 0.97, False, 0.99, 1, 3)


def test_knobs_lists_only_changed_settings():
    assert TODAY.knobs(TODAY) == {}
    assert replace(TODAY, retry_max=0).knobs(TODAY) == {"retry_max": 0}
    assert replace(TODAY, low=0.8, archive_floor=0.97).knobs(TODAY) == {
        "extraction_low": 0.8, "archive_min_extraction_confidence": 0.97}


def test_reproduction_is_checked_under_the_documents_own_settings():
    doc = _doc([(0.5, None, 0.3), (0.5, None, 0.4)], "review")
    doc["thresholds"] = {"high": 0.95, "low": 0.70, "retry_max": 1}
    (out,) = ar.replay_all([doc], TODAY, today=TODAY)  # today allows a third read the run never made
    assert out["route"] == "unverifiable" and out["reason"] == "unrecorded_retry"
    doc["thresholds"] = {"high": 0.95, "low": 0.70, "retry_max": 5}  # its own settings would have read again
    (out,) = ar.replay_all([doc], TODAY, today=TODAY)
    assert out["reason"] == "model_mismatch"


def test_the_arbiter_decision_is_read_off_the_record():
    accepted = _doc([(0.95, "partial", 0.92)], "archived", selected=1)
    out = ar.replay_document(accepted, TODAY)
    assert out["route"] == "archived" and out["reason"] == "arbiter_accepted"
    assert ar.replay_document(accepted, replace(TODAY, caveat_acceptance_parks=True))["reason"] == "caveat_parked"
    escalated = _doc([(0.95, "partial", 0.92)], "review")
    assert ar.replay_document(escalated, TODAY)["reason"] == "arbiter_escalated"


def test_a_spent_last_pass_reaches_the_arbiter_only_with_hf011():
    doc = _doc([(1.0, "partial", 0.9), (0.95, "partial", 0.95)], "archived", selected=2)
    spent = replace(TODAY, judge_max_passes=2)
    assert ar.replay_document(doc, spent)["reason"] == "judge_passes_spent"
    out = ar.replay_document(doc, replace(spent, judge_exhausted_to_arbiter=True))
    assert out["route"] == "archived" and out["attempt_no"] == 2
    assert ar.Policy.from_thresholds({"judge_exhausted_to_arbiter": True, "caveat_acceptance_parks": True}
                                     ).judge_exhausted_to_arbiter is True


def test_hf038_judges_a_valid_low_first_read_and_spends_the_arbiter_retry():
    doc = _doc([(0.5, "partial", 0.6), (0.9, "complete", 0.95)], "archived", selected=2)
    tight = replace(TODAY, arbiter_retry_max=0)
    assert ar.replay_document(doc, tight)["route"] == "archived"  # a confidence retry costs no arbiter retry
    out = ar.replay_document(doc, replace(tight, judge_before_confidence_retry=True))
    assert out["route"] == "review" and out["reason"] == "judge_partial"
    assert ar.Policy.from_thresholds({"judge_before_confidence_retry": True}).judge_before_confidence_retry is True


def test_hf038_complete_on_a_low_read_follows_the_record_and_floors_keep_their_retry():
    hf038 = replace(TODAY, judge_before_confidence_retry=True)
    unsure = _doc([(0.5, "complete", 0.95)], "review")
    assert ar.replay_document(unsure, hf038)["reason"] == "judge_complete_unsure"
    unjudged = _doc([(0.5, None, 0.6), (0.9, "complete", 0.95)], "archived", selected=2)
    assert ar.replay_document(unjudged, hf038)["reason"] == "unjudged_step"
    floored = replace(hf038, archive_floor=0.96, retry_max=1)
    assert ar.replay_document(unjudged, floored)["reason"] == "below_archive_floor"


def test_hf011_sends_only_a_partial_last_pass_to_the_arbiter():
    doc = _doc([(1.0, "incomplete", 0.9), (0.95, "incomplete", 0.95)], "archived", selected=2)
    spent = replace(TODAY, judge_max_passes=2, judge_exhausted_to_arbiter=True)
    assert ar.replay_document(doc, spent)["reason"] == "judge_passes_spent"


def test_zero_confidence_ranks_above_missing_confidence():
    history = [{"attempt_no": 1, "confidence": 0.0, "verdict": "complete", "gate_ok": True},
               {"attempt_no": 2, "confidence": None, "verdict": "complete", "gate_ok": True}]
    assert ar.selected_attempt(history, judged={1, 2})["attempt_no"] == 1


def test_good_quality_under_an_archive_floor_is_not_a_needless_review():
    policy = replace(TODAY, archive_floor=0.97, retry_max=0)
    doc = _doc([(0.9, "complete", 0.99)], "review")
    assert ar.replay_document(doc, policy)["needless_review"] is False
    policy = replace(TODAY, retry_max=0)
    doc = _doc([(0.5, "complete", 0.99)], "review")
    assert ar.replay_document(doc, policy)["needless_review"] is False
    doc = _doc([(0.99, "complete", 0.99)], "review")
    doc["attempts"][0]["gate_ok"] = False
    assert ar.replay_document(doc, policy)["needless_review"] is False
