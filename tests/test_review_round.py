"""rb1-cmp1000 reviewer round: transitions, cross-fitted cutoffs, decide_review replay and figures."""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from mailroom_sandbox import figure_style as fs
from mailroom_sandbox import review_round as rr


@dataclass(frozen=True)
class Row:
    doc_id: str
    truth_class: str
    pred_class: str
    confidence: float | None
    failed: bool = False
    abstained: bool = False
    reported_cost_usd: float | None = 0.001

    @property
    def class_ok(self) -> bool:
        return not self.failed and self.pred_class == self.truth_class


CUT = {c: 0.5 for c in rr.cmp.CLASSES}


def test_no_model_reviews_itself():
    assert all(source != reviewer for source, reviewer in rr.PAIRS.items())
    assert set(rr.PAIRS.values()) <= set(rr.REVIEWERS)


@pytest.mark.parametrize(("before", "after", "want"), [
    ("misroute", "person", "saved"), ("misroute", "right", "saved"), ("person", "right", "saved"),
    ("right", "person", "worse"), ("right", "misroute", "worse"), ("person", "misroute", "worse"),
    ("person", "person", "unchanged"), ("misroute", "misroute", "unchanged"), ("right", "right", "unchanged"),
])
def test_transitions(before, after, want):
    assert rr.transition(before, after) == want


def test_review_follows_decide_review():
    src = Row("d", "contract", "contract", 0.99)
    # unattended: the reviewer must agree and clear its cutoff
    assert rr.review(src, Row("d", "contract", "contract", 0.9), routed_before=False, cutoffs=CUT)[0] == "extract"
    assert rr.review(src, Row("d", "contract", "correspondence", 0.9), routed_before=False, cutoffs=CUT)[0] == "human_review"
    assert rr.review(src, Row("d", "contract", "contract", 0.4), routed_before=False, cutoffs=CUT)[0] == "human_review"
    # routed: the arm is unsure and the reviewer's class replaces its own
    dest, _, final = rr.review(src, Row("d", "contract", "correspondence", 0.9), routed_before=True, cutoffs=CUT)
    assert (dest, final) == ("extract", "correspondence")
    # parked, failed or unknown reviewer answers go to a person
    assert rr.review(src, Row("d", "contract", "contract", 0.9, abstained=True), routed_before=True,
                     cutoffs=CUT)[1] == (rr.PARKED,)
    assert rr.review(src, Row("d", "contract", "", None, failed=True), routed_before=True, cutoffs=CUT)[0] == "human_review"
    assert rr.review(src, None, routed_before=False, cutoffs=CUT)[0] == "human_review"


def test_simulate_pair_counts_every_document_and_the_reviewer_bill():
    src = [Row("a", "contract", "contract", 0.99), Row("b", "contract", "correspondence", 0.99),
           Row("c", "contract", "contract", 0.10), Row("d", "contract", "contract", 0.99)]
    rev = [Row("a", "contract", "contract", 0.9), Row("b", "contract", "contract", 0.9),
           Row("c", "contract", "contract", 0.9), Row("d", "contract", "contract", 0.2)]
    routed = {"c"}
    every = rr.simulate_pair(src, rev, routed=routed, cutoffs_for=lambda d: CUT, policy="every_document")
    # a right; b misroute caught (disagreement); c review cleared; d right answer flagged (low confidence)
    assert every["outcomes"] == {"saved": 2, "unchanged": 1, "worse": 1}
    assert every["matrix"]["misroute"]["person"] == 1 and every["matrix"]["person"]["right"] == 1
    assert every["reviews_per_1k"] == {"before": 250.0, "after": 500.0}
    assert every["reviewer_bill_usd"] == pytest.approx(0.004)
    only = rr.simulate_pair(src, rev, routed=routed, cutoffs_for=lambda d: CUT, policy="routed_only")
    assert only["reviewed"] == 1 and only["outcomes"] == {"saved": 1, "unchanged": 3, "worse": 0}
    assert only["misroutes_per_1k"]["after"] == 250.0


def test_crossfit_cutoffs_leave_each_fold_out():
    rows = [Row(f"doc-{i}", "contract", "contract", 0.5 + i / 200) for i in range(60)]
    rows += [Row(f"bad-{i}", "correspondence", "contract", 0.51) for i in range(8)]
    per_fold, all_data = rr.crossfit_cutoffs(rows)
    assert set(per_fold) == set(range(rr.cmp.TUNE_FOLDS))
    assert all_data["contract"] is not None and all_data["contract"] > 0.51
    assert all(f["contract"] > 0.5 for f in per_fold.values())
    assert rr.fold_of("doc-1") == rr.fold_of("doc-1")


def test_strata_and_smoke_pick():
    rows = [Row("e1", "contract", "correspondence", 0.99), Row("e2", "contract", "correspondence", 0.1),
            Row("r1", "contract", "contract", 0.1), Row("u1", "contract", "unknown", 0.9)]
    rows += [Row(f"ok{i}", "contract", "contract", 0.99) for i in range(5)]
    chosen = rr.strata(rows, {"e2", "r1", "u1"}, control_n=3)
    assert chosen["e1"] == "error_unattended" and chosen["e2"] == "error_routed"
    assert chosen["r1"] == "avoidable_review" and "u1" not in chosen
    assert sum(v == "control" for v in chosen.values()) == 3
    assert rr.smoke_pick(chosen, {d: 1 for d in chosen}) == ["e1", "e2", "r1"]


def _sim():
    src = [Row(f"d{i}", "contract", "contract" if i % 7 else "correspondence", 0.99 if i % 5 else 0.2)
           for i in range(40)]
    rev = [Row(f"d{i}", "contract", "contract" if i % 11 else "correspondence", 0.9 if i % 3 else 0.4)
           for i in range(40)]
    routed = {r.doc_id for r in src if r.confidence < 0.5}
    pairs = {}
    for source, reviewer in rr.PAIRS.items():
        pairs[f"{source}-by-{reviewer}"] = {
            "source": source, "reviewer": reviewer, "source_bill_per_1k_usd": 1.0,
            "views": {v: {p: rr.simulate_pair(src, rev, routed=routed, cutoffs_for=lambda d: CUT, policy=p)
                          for p in rr.POLICIES} for v in ("staging", "refreshed")}}
    cut = {s: {"staging": dict(CUT), "refreshed_all_data": {c: 0.6 for c in rr.cmp.CLASSES}} for s in rr.REVIEWERS}
    return {"pairs": pairs, "reviewer_cutoffs": cut, "folds": 5, "target": 0.95}


def test_figures_are_linted_and_deterministic():
    sim = _sim()
    labels = {s: {"classes": {c: {"meets_target": c != "merger_agreement"} for c in rr.cmp.CLASSES}}
              for s in rr.REVIEWERS}
    for build in (rr.outcomes_svg, rr.routing_svg, lambda s: rr.calibration_svg(s, labels)):
        svg = build(sim)
        assert fs.lint_svg(svg) == []
        assert build(sim) == svg
    md = rr.markdown(rr.summary(sim), ["x.svg"])
    assert "| Jev-1.14 by Luna |" in md and "Saved" in md
    assert len(rr.changed_rows(sim)) > 0
