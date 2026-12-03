"""Decisions-API reviewer backend and the guard that keeps a chat model out of the decision role."""

from __future__ import annotations

import pytest

from mailroom_sandbox import decision_backends as db
from mailroom_sandbox.job.spec import ReviewerSpec

DECISIONS = "openai/gpt-6-luna-decisions"


def test_decisions_model_detection():
    assert db.is_decisions_model(DECISIONS)
    assert not db.is_decisions_model("openai/gpt-6-luna")
    assert not db.is_decisions_model(None)


@pytest.mark.parametrize("model", ["typesafe/jev-1.14", "typesafe/jev-1.13", "liquid/d1.2", "upstage/solar-decide",
                                   "google/gemini-decision-1", "perplexity/pplx-decider-v1.2",
                                   "typesafe/jev-1.14-20261014"])
def test_catalog_models_are_decisions_models(model):
    assert db.is_decisions_model(model)


@pytest.mark.parametrize("model", ["typesafe/jev-router", "~typesafe/jev-latest", "typesafe/jev-latest",
                                   "~liquid/d1-latest", "openai/gpt-6-luna-decisions-latest", "qwen/qwen3.7-flash",
                                   "typesafe/jev-9.9", "", "jev-1.13.0"])
def test_chat_models_aliases_and_unknown_ids_are_refused(model):
    assert not db.is_decisions_model(model)


@pytest.mark.parametrize("model", [f"{DECISIONS}:nitro", f"{DECISIONS}:floor", "typesafe/jev-1.14:nitro",
                                   "perplexity/pplx-decider-v1.3:free"])      # the last is itself listed with its variant
def test_a_variant_suffix_is_accepted_on_a_listed_id(model):
    assert db.is_decisions_model(model)
    assert not db.decision_model(f"{DECISIONS}:nitro")                       # lookup stays exact: a variant is never priced as its base


@pytest.mark.parametrize("model", ["~typesafe/jev-latest:free", "typesafe/jev-latest:free", "~typesafe/jev-1.14:nitro",
                                   "openai/gpt-6-luna-decisions-latest:nitro", "typesafe/jev-router:nitro",
                                   "openai/gpt-6-luna:nitro", f"{DECISIONS}:", ":nitro", "typesafe/jev-9.9:free"])
def test_aliases_and_unlisted_ids_stay_refused_with_a_variant(model):
    assert not db.is_decisions_model(model)


def test_a_variant_reviewer_freezes_but_an_alias_variant_does_not():
    from mailroom_sandbox.context_fit import decision_document_chars

    room = decision_document_chars(1_050_000)
    spec = ReviewerSpec(backend="decisions", model=f"{DECISIONS}:nitro", questions="reviewer_decisions_v4.1.0",
                        classes={"contract": 0.78}, max_input_chars=room)
    assert spec.model == f"{DECISIONS}:nitro"
    assert spec.max_input_chars == room
    assert db.decision_model(f"{DECISIONS}:nitro") is None  # a variant is still not priced as its base
    with pytest.raises(ValueError, match="Decisions-API model"):
        ReviewerSpec(backend="decisions", model="~typesafe/jev-latest:free", questions="reviewer_decisions_v2",
                     classes={"contract": 0.78})


def test_jev_through_openrouter_decisions_freezes_but_the_router_does_not():
    spec = ReviewerSpec(backend="decisions", model="typesafe/jev-1.14", questions="reviewer_decisions_v2",
                        classes={"contract": 0.78})
    assert spec.model == "typesafe/jev-1.14"
    with pytest.raises(ValueError, match="Decisions-API model"):
        ReviewerSpec(backend="decisions", model="typesafe/jev-router", questions="reviewer_decisions_v2",
                     classes={"contract": 0.78})
    with pytest.raises(ValueError, match="Decisions-API model"):
        ReviewerSpec(backend="decisions", model="~typesafe/jev-latest", questions="reviewer_decisions_v2",
                     classes={"contract": 0.78})


def test_a_catalog_model_cannot_ride_a_chat_backend():
    with pytest.raises(ValueError, match="backend decisions"):
        ReviewerSpec(backend="local", model="typesafe/jev-1.14", classes={"contract": 0.78})


def test_catalog_file_lists_pinned_decision_models_only():
    catalog = db.decision_catalog()
    assert "openai/gpt-6-luna-decisions" in catalog
    assert not [m for m in catalog if m.startswith("~") or m.endswith("-latest")]
    for row in catalog.values():
        assert "/api/alpha/decisions" in row["endpoints"] and row["prompt"] >= 0


def test_chat_model_cannot_be_the_decision_reviewer_by_default():
    with pytest.raises(ValueError, match="allow_chat_model"):
        ReviewerSpec(backend="api", model="openai/gpt-6-luna", classes={"contract": 0.9})
    ReviewerSpec(backend="api", model="openai/gpt-6-luna", classes={"contract": 0.9}, allow_chat_model=True)


def test_decisions_model_needs_decisions_backend_and_questions():
    with pytest.raises(ValueError, match="backend decisions"):
        ReviewerSpec(backend="api", model=DECISIONS, classes={}, allow_chat_model=True)
    with pytest.raises(ValueError, match="Decisions-API model"):
        ReviewerSpec(backend="decisions", model="openai/gpt-6-luna", questions="reviewer_decisions_v1")
    with pytest.raises(ValueError, match="questions"):
        ReviewerSpec(backend="decisions", model=DECISIONS)
    spec = ReviewerSpec(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v1")
    assert spec.classes == {}
    from mailroom_sandbox.decision_backends import classify_window_chars

    room = db.decision_window_chars(DECISIONS)
    raised = ReviewerSpec(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v4.1.0",
                          max_input_chars=room)
    assert raised.model_dump()["max_input_chars"] == room
    assert classify_window_chars({"max_input_chars": 1_000_000}, room) == room
    assert classify_window_chars({"max_input_chars": 1_000_000}, None) == 1_000_000
    with pytest.raises(ValueError, match="exceeds"):
        ReviewerSpec(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v4.1.0",
                     max_input_chars=room + 1)
    # Old reviewer blocks dump (and hash) exactly as before.
    assert ReviewerSpec(backend="jev", model="jev-1.13.0", classes={"contract": 0.9}).model_dump() == {
        "backend": "jev", "model": "jev-1.13.0", "classes": {"contract": 0.9}}


def test_empty_classes_only_on_a_calibration_run():
    from mailroom_sandbox.job.spec import RunSpec

    reviewer = {"backend": "decisions", "model": DECISIONS, "questions": "reviewer_decisions_v1"}
    RunSpec(task="sorter_reviewer", reviewer=reviewer)
    with pytest.raises(ValueError, match="at least one class"):
        RunSpec(task="pipeline", reviewer=reviewer)


def test_question_set_builds_doc_type_and_subclass_questions():
    qset = db.load_question_set("reviewer_decisions_v1")
    questions = db.decision_questions(qset)
    assert set(questions["doc_type"]["criteria"]) == {
        "contract", "merger_agreement", "corporate_record", "correspondence", "insurance_claim", "unknown"}
    assert {q for q in questions if q.startswith("subclass__")} == {
        "subclass__contract", "subclass__merger_agreement", "subclass__corporate_record",
        "subclass__correspondence", "subclass__insurance_claim"}
    assert all(q["type"] == "choice" for q in questions.values())


def test_decide_reads_probabilities_and_records_usage(monkeypatch):
    calls = {}

    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"model": DECISIONS + "-20261006",
                    "answers": {"doc_type": {"type": "choice", "choice": "merger_agreement",
                                             "probabilities": {"merger_agreement": 0.97, "contract": 0.03}},
                                "subclass__merger_agreement": {"type": "choice", "choice": "all_cash",
                                                               "probabilities": {"all_cash": 0.8, "other": 0.2}},
                                "subclass__contract": {"type": "choice", "choice": "supply"}},
                    "usage": {"input_tokens": 1000, "output_tokens": 0, "cost": 0.0001}}

    def post(url, json, timeout, headers):
        calls.update(url=url, body=json)
        return Resp()

    recorded = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr("httpx.post", post)
    monkeypatch.setattr(db, "_record_usage", lambda model, usage: recorded.append(usage))
    out = db.decide("x" * 50, model=DECISIONS, questions={"doc_type": {}}, max_input_chars=10)
    assert calls["url"] == db.DECISIONS_URL and calls["body"]["state"] == "x" * 10
    assert out["doc_type"] == "merger_agreement" and out["confidence"] == 0.97
    assert out["doc_subclass"] == "all_cash" and out["contract_subtype"] is None
    assert out["subclass_confidence"] == 0.8
    assert recorded and recorded[0]["input_tokens"] == 1000


def test_decide_refuses_a_chat_model(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    with pytest.raises(ValueError):
        db.decide("x", model="openai/gpt-6-luna", questions={})


def test_live_reviewer_uses_the_activated_decisions_reviewer_from_a_worker_thread(monkeypatch):
    """Agent-task workers do not inherit the run lock's ContextVar; the reviewer must still be found."""
    import threading

    from mailroom_sandbox import runtime
    from mailroom_sandbox.eval import agents

    qset = db.load_question_set("reviewer_decisions_v1")
    monkeypatch.setattr(runtime, "_ACTIVE_REVIEWER", {"backend": "decisions", "model": DECISIONS, "question_set": qset})
    seen = {}

    def fake_decide(text, *, model, questions, max_input_chars, qset=None, handoff=None):
        seen.update(model=model, n=len(questions), cap=max_input_chars)
        return {"doc_type": "contract", "confidence": 0.9}

    monkeypatch.setattr(db, "decide", fake_decide)
    out = {}
    worker = threading.Thread(target=lambda: out.update(agents._live_reviewer({"doc_text": "AGREEMENT"})))
    worker.start()
    worker.join()
    assert out["doc_type"] == "contract"
    assert seen == {"model": DECISIONS, "n": 6, "cap": 120000}


def test_decisions_usage_keeps_a_reported_cache_split():
    from mailroom_sandbox.job import usage_capture as uc
    from pipeline.limits import reset_run_usage

    reset_run_usage()
    uc.reset_usage()
    db._record_usage(DECISIONS, {
        "input_tokens": 1000, "output_tokens": 0, "cost": 0.01,
        "prompt_tokens_details": {"cached_tokens": 400, "cache_write_tokens": 20},
    })
    note = uc.provider_calls()[0]
    assert note["prompt"] == 1000 and note["completion"] == 0
    assert note["cached"] == 400 and note["cache_write"] == 20
    assert note["cost"] == pytest.approx(0.01)


def test_activated_backend_sends_the_run_document_window(monkeypatch):
    """The graph calls the backend activate() registers, so the run window has to be on it."""
    from agents.decision_backend import get_decision_backend, register_decision_backend

    from mailroom_sandbox.context_fit import decision_document_chars
    from mailroom_sandbox.runtime import activate

    room = decision_document_chars(1_050_000)
    seen: dict[str, int] = {}

    def fake_decide(text, *, model, questions, max_input_chars, qset=None, handoff=None):
        seen["cap"] = max_input_chars
        return {"doc_type": "contract", "doc_subclass": None, "confidence": 0.9}

    monkeypatch.setattr(db, "decide", fake_decide)
    previous = get_decision_backend()
    try:
        activate("ollama", load_env_file=False, reviewer=ReviewerSpec(
            backend="decisions", model=DECISIONS, questions="reviewer_decisions_v4.1.0",
            classes={"contract": 0.5}, max_input_chars=room,
        ))
        backend = get_decision_backend()
        assert backend is not None
        backend("AGREEMENT " * 20, ["contract"], {"contract": []})
        assert seen["cap"] == room
        assert seen["cap"] > 1_000_000  # above the question set's own cap
    finally:
        register_decision_backend(previous)
        activate("ollama", load_env_file=False)


def test_zero_output_tokens_are_still_recorded():
    """A Decisions call has no output tokens; the run's usage must still count its input.

    No ``runtime.activate``: it switches the process-wide profile and leaked into later tests
    (``cli health`` then probed the openrouter profile)."""
    from pipeline.limits import reset_run_usage, usage_summary

    reset_run_usage()
    db._record_usage(DECISIONS, {"input_tokens": 1234, "output_tokens": 0})
    summary = usage_summary()
    assert summary["prompt_tokens"] == 1234 and summary["calls"] == 1


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), "text"], ids=["inf", "nan", "text"])
def test_an_unreadable_decisions_token_count_is_recorded_as_zero_not_raised(bad):
    """``after_call`` has already priced this reply (at least its reservation) by the time it is recorded.

    Raising here would fail a document whose answer arrived, and its retry would bill the call again."""
    from pipeline.limits import reset_run_usage, usage_summary

    reset_run_usage()
    db._record_usage(DECISIONS, {"input_tokens": bad, "output_tokens": 7})
    summary = usage_summary()
    assert summary["prompt_tokens"] == 0 and summary["completion_tokens"] == 7 and summary["calls"] == 1


def test_marker_subclass_takes_the_first_marker_in_order():
    block = db.load_question_set("reviewer_decisions_v2")["subclass"]["correspondence"]
    answers = {"marker__correspondence__notice": {"noul": 0.9}, "marker__correspondence__demand": {"noul": 0.7},
               "marker__correspondence__letter": {"noul": 0.2}}
    key, conf, _ = db.marker_subclass(block, answers, "correspondence")
    assert (key, conf) == ("demand", 0.7)   # demand precedes notice in the corpus order
    key, conf, _ = db.marker_subclass(block, {"marker__correspondence__letter": {"noul": 0.1}}, "correspondence")
    assert key == "email" and abs(conf - 0.9) < 1e-9


def test_v2_asks_marker_questions_for_correspondence():
    questions = db.decision_questions(db.load_question_set("reviewer_decisions_v2"))
    assert "subclass__correspondence" not in questions
    assert questions["marker__correspondence__memo"]["type"] == "noul"
    assert "subclass__contract" in questions


# --- 3.0.0: sorter handoff in the state and the verdict question -------------------------


def _v3_response(doc_type="contract", p=0.97, verdict="continue_sorter_correct"):
    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"model": DECISIONS,
                    "answers": {"doc_type": {"type": "choice", "choice": doc_type, "probabilities": {doc_type: p}},
                                "verdict": {"type": "choice", "choice": verdict,
                                            "probabilities": {verdict: 0.9, "route_to_human_review": 0.1}},
                                "subclass__contract": {"type": "choice", "choice": "supply", "probabilities": {"supply": 0.9}}},
                    "usage": {"input_tokens": 10, "output_tokens": 0}}
    return Resp()


def _decide_v3(monkeypatch, handoff, **resp):
    sent = {}

    def post(url, json, timeout, headers):
        sent.update(json)
        return _v3_response(**resp)

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr("httpx.post", post)
    monkeypatch.setattr(db, "_record_usage", lambda model, usage: None)
    qset = db.load_question_set("reviewer_decisions_v3.0.0")
    out = db.decide("doc text", model=DECISIONS, questions=db.decision_questions(qset), qset=qset,
                    handoff=handoff, max_input_chars=1000)
    return sent, out


def test_v3_loads_with_verdict_and_handoff():
    qset = db.load_question_set("reviewer_decisions_v3.0.0")
    questions = db.decision_questions(qset)
    assert {"doc_type", "verdict", "subclass__contract"} <= set(questions)
    verdicts = set(qset["verdict"]["criteria"])
    assert {"continue_sorter_correct", "route_to_human_review", "reclassify"} <= verdicts
    assert set(qset["human_verdicts"]) <= verdicts


def test_v3_state_carries_the_sorter_handoff(monkeypatch):
    handoff = db.build_handoff("contract", "supply", 0.912345)
    sent, out = _decide_v3(monkeypatch, handoff)
    assert sent["state"] == {"document": "doc text", "sorter_handoff": handoff}
    assert handoff["sorter_confidence"] == 0.9123 and handoff["review_trigger"] == ["decision_class_review"]
    assert out["verdict"] == "continue_sorter_correct" and out["route_to_human"] is False
    assert out["confidence"] == 0.97


def test_v3_without_a_handoff_says_so(monkeypatch):
    sent, _ = _decide_v3(monkeypatch, None)
    assert sent["state"]["sorter_handoff"]["available"] is False


@pytest.mark.parametrize("verdict", ["route_to_human_review", "unreadable", "out_of_scope", "multiple_documents"])
def test_v3_human_verdict_gates_confidence_to_zero(monkeypatch, verdict):
    _, out = _decide_v3(monkeypatch, None, verdict=verdict)
    assert out["route_to_human"] is True and out["confidence"] == 0.0
    assert out["doc_type_probability"] == 0.97


def test_handoff_triggers():
    h = db.build_handoff("correspondence", None, 0.4, sorter_unsure=True, retried=True)
    assert h["review_trigger"] == ["decision_class_review", "sorter_below_low_band", "after_sorter_retry"]
    assert db.build_handoff("contract", None, "high")["sorter_confidence"] is None
    assert db.calibration_handoff(None) is None
    low = db.calibration_handoff({"sorter_doc_type": "contract", "sorter_doc_subclass": "supply", "sorter_confidence": 0.05})
    assert "sorter_below_low_band" in low["review_trigger"]


def test_sorter_handoff_map_reads_a_finished_run(tmp_path, monkeypatch):
    import json

    from mailroom_sandbox.job import preflight

    run = tmp_path / "sorter-run"
    run.mkdir()

    class Store:
        def __init__(self, path):
            self.path = path

        def read_checkpoint(self):
            return json.loads((self.path / "checkpoint.json").read_text())

        def load_items(self):
            return [json.loads(line) for line in (self.path / "items.jsonl").read_text().splitlines()]

    (run / "checkpoint.json").write_text(json.dumps({"state": "done"}))
    (run / "items.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"item_id": "a", "ok": True, "pred": {"doc_type": "contract", "contract_subtype": "supply", "confidence": 0.9}},
        {"item_id": "b", "ok": False, "error": "boom"},
    ]))
    monkeypatch.setattr("mailroom_sandbox.job.checkpoint.RunStore", Store)
    monkeypatch.setattr("mailroom_sandbox.job.spec.run_dir", lambda rid: tmp_path / rid)
    assert preflight.sorter_handoff_map("sorter-run") == {
        "a": {"sorter_doc_type": "contract", "sorter_doc_subclass": "supply", "sorter_confidence": 0.9}}
    (run / "checkpoint.json").write_text(json.dumps({"state": "running"}))
    with pytest.raises(ValueError, match="not a finished run"):
        preflight.sorter_handoff_map("sorter-run")


def test_sorter_handoff_map_merges_runs_and_accepts_a_cost_capped_run(tmp_path, monkeypatch):
    import json

    from mailroom_sandbox.job import preflight

    class Store:
        def __init__(self, path):
            self.path = path

        def read_checkpoint(self):
            return json.loads((self.path / "checkpoint.json").read_text())

        def load_items(self):
            return [json.loads(line) for line in (self.path / "items.jsonl").read_text().splitlines()]

    def make(rid, checkpoint, items):
        (tmp_path / rid).mkdir()
        (tmp_path / rid / "checkpoint.json").write_text(json.dumps(checkpoint))
        (tmp_path / rid / "items.jsonl").write_text("\n".join(json.dumps(i) for i in items))

    make("capped", {"state": "failed", "last_error": {"message": "api_cost_cap_usd=2.0 reached"}},
         [{"item_id": "a", "ok": True, "pred": {"doc_type": "contract", "confidence": 0.9}}])
    make("rest", {"state": "done"}, [{"item_id": "b", "ok": True, "pred": {"doc_type": "merger_agreement", "confidence": 1.0}}])
    make("broken", {"state": "failed", "last_error": {"message": "network"}}, [])
    monkeypatch.setattr("mailroom_sandbox.job.checkpoint.RunStore", Store)
    monkeypatch.setattr("mailroom_sandbox.job.spec.run_dir", lambda rid: tmp_path / rid)
    assert set(preflight.sorter_handoff_map(["capped", "rest"])) == {"a", "b"}
    with pytest.raises(ValueError, match="not a finished run"):
        preflight.sorter_handoff_map(["broken"])


def test_committed_handoff_file_matches_the_runs():
    from mailroom_sandbox.job import preflight
    from mailroom_sandbox.paths import repo_root

    path = "data/handoff/sorter-qwen3.7-flash/test.jsonl"
    if not (repo_root() / path).is_file():
        pytest.skip("saved sorter pass not present")
    handoff = preflight.sorter_handoff_map(path)
    assert len(handoff) == 323
    one = next(iter(handoff.values()))
    assert set(one) == {"sorter_doc_type", "sorter_doc_subclass", "sorter_confidence"}


# Subclasses the mailroom taxonomy supports (vendor/llm-mailroom/src/langchain_agents/
# doc_inventories.py). Every question set from 3.1.0 must offer each one, or the reviewer
# cannot answer a document of that subclass. Corpus conventions folded into another option
# are listed with where they go.
TAXONOMY = {
    "insurance_claim": ("pde", "inpatient", "outpatient", "carrier", "auto", "property",
                        "liability", "health", "life", "workers_comp", "other"),
    "corporate_record": ("articles_of_incorporation", "bylaws", "powers_of_attorney", "rights_instrument", "other"),
    "correspondence": ("email", "letter", "memo", "notice", "demand", "attorney_demand", "press_release",
                       "meeting_request"),
}


@pytest.mark.parametrize("stem", ["reviewer_decisions_v3.1.0", "reviewer_decisions_v3.2.0"])
@pytest.mark.parametrize("cls", sorted(TAXONOMY))
def test_question_set_offers_every_taxonomy_subclass(stem, cls):
    block = db.load_question_set(stem)["subclass"][cls]
    missing = set(TAXONOMY[cls]) - set(block["criteria"])
    assert not missing, f"{stem} {cls} cannot answer {sorted(missing)}"


def test_taxonomy_table_matches_the_vendored_mailroom():
    inv = pytest.importorskip("langchain_agents.doc_inventories")
    assert set(TAXONOMY["insurance_claim"]) == set(inv.INSURANCE_CLAIM_TYPES)
    assert set(TAXONOMY["corporate_record"]) == set(inv.CORPORATE_RECORD_TYPES)
    assert set(TAXONOMY["correspondence"]) == set(inv.CORRESPONDENCE_TYPES)


def test_v4_1_matches_the_classification_node_and_keeps_4_0_2_elsewhere():
    """4.1.0 is the handoff-free sorter set aligned to sorter_condensed_v5 / sorter_guide.

    Only the class and subclass criteria the production classifier states, and 4.0.2 got
    wrong or omitted, change. document_form, abstain and the subclass gate stay 4.0.2.
    """
    old, new = db.load_question_set("reviewer_decisions_v4.0.2"), db.load_question_set("reviewer_decisions_v4.1.0")
    assert new["version"] == "4.1.0"
    assert not new.get("handoff")
    corp = new["subclass"]["corporate_record"]["criteria"]
    assert "never board_resolution" in corp["bylaws"]
    assert "bylaw" not in corp["board_resolution"].lower()
    assert "amendments are appended" in corp["articles_of_incorporation"]
    assert "never rights_instrument" in corp["officer_certificate"]
    assert "unit purchase option" in corp["rights_instrument"]
    assert "asset purchase" in new["subclass"]["contract"]["criteria"]["supply"]
    assert "termination" in new["subclass"]["contract"]["criteria"]["consulting"]
    assert "arbitration demand" in new["subclass"]["correspondence"]["markers"]["demand"]
    assert "unit purchase option" in new["doc_type"]["criteria"]["contract"]
    assert "bylaws, never board_resolution" in new["subclass"]["corporate_record"]["instructions"]
    for key in ("document_form", "abstain", "subclass_gate", "human_forms", "max_input_chars"):
        assert new[key] == old[key]
    # The request shape is unchanged: same question names, same option keys.
    assert set(db.decision_questions(new)) == set(db.decision_questions(old))


def test_v3_2_files_a_bylaw_amendment_under_bylaws():
    """3.2.0 changes only the bylaws and board_resolution meanings: a bylaw amendment is bylaws,
    never board_resolution (mailroom-dataset v10 corpus rule C)."""
    old, new = db.load_question_set("reviewer_decisions_v3.1.0"), db.load_question_set("reviewer_decisions_v3.2.0")
    crit = new["subclass"]["corporate_record"]["criteria"]
    assert "amendment" in crit["bylaws"].lower() and "never board_resolution" in crit["bylaws"]
    assert "bylaw" not in crit["board_resolution"].lower()
    assert new["version"] == "3.2.0"
    for key in ("bylaws", "board_resolution"):
        old["subclass"]["corporate_record"]["criteria"].pop(key)
        new["subclass"]["corporate_record"]["criteria"].pop(key)
    old.pop("version"), new.pop("version")
    assert old == new


def test_v3_1_asks_insurance_liability_and_workers_comp():
    q = db.decision_questions(db.load_question_set("reviewer_decisions_v3.1.0"))
    options = set(q["subclass__insurance_claim"]["criteria"])
    assert {"liability", "health", "life", "workers_comp", "other", db.NOT_THIS_CLASS} <= options


def test_saved_sorter_targets_are_consistent():
    """The patched targets (scripts/patch_sorter_handoff.py) never change the sorter input and
    only correct a label on two sources, or by rule C (a title naming an amendment to the bylaws,
    corrected to bylaws, the one deterministic rule that needs no reviewer), or by a user decision
    on a named document (patch_sorter_handoff.USER_DECISIONS)."""
    import json

    from mailroom_sandbox.paths import repo_root

    folder = repo_root() / "data" / "handoff" / "sorter-qwen3.7-flash"
    if not (folder / "train.targets.jsonl").is_file():
        pytest.skip("saved targets not present")
    for split, n in (("train", 2979), ("test", 323)):
        raw = {json.loads(x)["id"]: json.loads(x) for x in (folder / f"{split}.jsonl").read_text().split("\n") if x.strip()}
        rows = [json.loads(x) for x in (folder / f"{split}.targets.jsonl").read_text().split("\n") if x.strip()]
        assert len(rows) == len(raw) == n
        for r in rows:
            assert r["sorter_doc_type"] == raw[r["id"]]["sorter_doc_type"]
            assert r["target_status"] in {"label", "label_normalized", "corrected", "unannotated", "ambiguous", "disputed"}
            if r["target_status"] == "corrected":
                by_rule_c = any(e.startswith("rule C:") for e in r["target_evidence"])
                by_user = any(e.startswith("user decision ") for e in r["target_evidence"])
                assert by_rule_c or by_user or any("Decisions reviewer agrees" in e for e in r["target_evidence"])
                if by_rule_c:
                    assert r["label_doc_class"] == "corporate_record"
                    assert (r["target_doc_class"], r["target_subclass"]) == ("corporate_record", "bylaws")
                if by_user:
                    assert r["id"] in ("DOC-cce54a03af3b1c4a", "DOC-8b2aaa4b6ea655be")  # USER_DECISIONS
            if r["target_status"] == "unannotated":
                assert r["target_doc_class"] == "merger_agreement" and r["target_subclass"] is None
                assert r["use_for_class"] and not r["use_for_subclass"]
            if r["target_status"] in ("ambiguous", "disputed"):
                # Neither is a target: kept as examples, never scored.
                assert r["target_doc_class"] is None and r["target_subclass"] is None
                assert not r["use_for_class"] and not r["use_for_subclass"] and r["sorter_class_correct"] is None
            if r["target_doc_class"] == "contract":
                assert r["target_subclass"] == r["target_subclass"].lower()


def test_decisions_backend_rejects_a_zero_cutoff():
    """A human verdict gates at 0.0, so a cutoff of 0 would never park it."""
    with pytest.raises(ValueError, match="cutoffs above 0 \\(contract\\)"):
        ReviewerSpec(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v1",
                     classes={"contract": 0.0, "email": 0.5})
    ReviewerSpec(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v1", classes={"contract": 0.01})


def test_a_gate_set_that_does_not_format_fails_at_load():
    """A field_instructions typo or a missing verdict instruction fails on load, not per row."""
    from mailroom_sandbox.decision_backends import _checked_gate_set

    qset = {"verdict": {"instructions": "Judge it.", "criteria": {"accept": "ok", "reject": "bad"}},
            "fields": {"contract": {"parties": "who signed"}},
            "field_instructions": "Is {field} supported? ({meaning})"}
    assert _checked_gate_set("t", qset) is qset
    with pytest.raises(ValueError, match="do not format for contract"):
        _checked_gate_set("t", {**qset, "field_instructions": "Is {field} supported? ({meanin})"})
    with pytest.raises(ValueError, match="verdict needs instructions"):
        _checked_gate_set("t", {**qset, "verdict": {"criteria": qset["verdict"]["criteria"]}})


def test_api_reviewer_may_share_the_sorter_model_on_a_calibration_run_only():
    """A sorter_reviewer run never calls the sorter, so a same-model chat reviewer is a valid comparison there;
    on a pipeline the reviewer would only repeat the sorter's answer."""
    from mailroom_sandbox.job.preflight import _api_reviewer_errors
    from mailroom_sandbox.job.spec import RunSpec

    reviewer = {"backend": "api", "model": "qwen/qwen3.7-flash", "allow_chat_model": True, "classes": {"contract": 0.9}}
    common = {"engine": {"kind": "openrouter", "model": "qwen/qwen3.7-flash"}, "reviewer": reviewer,
              "agent_routes": {"sorter_reviewer": {"provider": "openrouter", "model": "qwen/qwen3.7-flash"}}}
    assert _api_reviewer_errors(RunSpec(task="sorter_reviewer", **common)) == []
    errs = _api_reviewer_errors(RunSpec(task="pipeline", **common))
    assert any("different model from the sorter" in e for e in errs)


# --- card-shaped digit runs (#305 slice 100) ------------------------------------------------
# OpenRouter's Decisions endpoint refuses a request whose document holds a card-shaped number
# (403 "Request blocked by content filter: [CREDIT_CARD]"). Synthetic property-claim IBANs
# ("IBAN: VLT00 8812 3456 7890 1234") tripped it on 7 of 8 documents; the refusal parked or
# blinded the reviewer. Such numbers carry no classification signal, so they are masked first.

@pytest.mark.parametrize("raw, masked", [
    ("IBAN: VLT00 8812 3456 7890 1234 end", "IBAN: VLT00 #### #### #### #### end"),
    ("card 4111-1111-1111-1111.", "card ####-####-####-####."),
    ("tail 8812 3456 7890 1234 567", "tail #### #### #### #### ###"),
])
def test_card_shaped_numbers_are_masked(raw, masked):
    assert db.mask_card_numbers(raw) == masked


@pytest.mark.parametrize("text", [
    "Date of Loss 2026-04-06, Date of Report 2026-04-07",
    "Claim 268371333 policy PZ-PBI-6586132718 invoice 44928173",
    "phone +1 555 123 4567, total $984.00",
    "ref 12345678901234567890123",  # longer than any card number
    "https://www.sec.gov/Archives/edgar/data/1528467/000152846712000004/x.htm",  # accession number
    "Notice ID: 4111111111111111",  # an unbroken run passed the filter and may be an extracted field
])
def test_other_numbers_are_kept(text):
    assert db.mask_card_numbers(text) == text


def test_decide_masks_card_numbers_before_posting(monkeypatch):
    sent = {}

    def post(url, json, timeout, headers):
        sent.update(json)
        return _v3_response()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr("httpx.post", post)
    monkeypatch.setattr(db, "_record_usage", lambda model, usage: None)
    qset = db.load_question_set("reviewer_decisions_v3.0.0")
    db.decide("IBAN: VLT00 8812 3456 7890 1234", model=DECISIONS, questions=db.decision_questions(qset),
              qset=qset, handoff=None, max_input_chars=1000)
    assert sent["state"]["document"] == "IBAN: VLT00 #### #### #### ####"


def test_decide_extraction_masks_card_numbers_before_posting(monkeypatch):
    sent = {}

    def fake_post(body, *, timeout, attempts):
        sent.update(body)
        return {"answers": {}, "usage": {}}

    recorded = []
    monkeypatch.setattr(db, "_post_decision", fake_post)
    monkeypatch.setattr(db, "_record_usage", lambda model, usage, agent=None: recorded.append(agent))
    monkeypatch.setattr(db, "gate_questions", lambda qset, doc_type, subclass: {})
    handoff = {"doc_type": "insurance_claim",
               "fields": {"iban": "VLT00 8812 3456 7890 1234", "claim_id": "CLM-2026-000123"},
               "notes": ["paid to 8812-3456-7890-1234"]}
    db.decide_extraction("IBAN: VLT00 8812 3456 7890 1234", handoff, model=DECISIONS, qset={"version": "t"})
    assert sent["state"]["document"] == "IBAN: VLT00 #### #### #### ####"
    sent_handoff = sent["state"]["extraction_handoff"]
    assert sent_handoff["fields"] == {"iban": "VLT00 #### #### #### ####", "claim_id": "CLM-2026-000123"}
    assert sent_handoff["notes"] == ["paid to ####-####-####-####"]
    assert handoff["fields"]["iban"] == "VLT00 8812 3456 7890 1234"  # the caller's handoff is untouched
    assert recorded == [db.EXTRACTION_GATE]


def test_post_decision_counts_returned_calls_against_the_document_ceiling(monkeypatch):
    """A 200 from the Decisions transport counts in the document scope like any other call.

    Transport-error retries stay uncounted (the request returned nothing); ``attempts``
    bounds them and ``record_failed_request`` ledgers the unknown spend."""
    from mailroom_sandbox.job import api_budget, call_guard

    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"model": DECISIONS, "answers": {}, "usage": {}}

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr("httpx.post", lambda *a, **k: Resp())
    call_guard.arm(api_budget.ApiBudget(1000.0, 0.10, 0.0, [DECISIONS]), ceiling=1)
    with call_guard.document() as doc:
        db._post_decision({}, timeout=1, attempts=3)
        assert doc["calls"] == 1
        with pytest.raises(Exception, match="per-document ceiling"):
            db._post_decision({}, timeout=1, attempts=3)
    assert doc["refused"].startswith("call refused")


def test_jev_request_is_recorded(monkeypatch):
    """The Jev call records its prompt once and hands the same prompt to the agent."""
    import random
    import sys
    import types

    from mailroom_sandbox.job import read_ranges

    rng = random.Random(5)
    doc = "\n\n".join(f"Section {i}. " + rng.randbytes(40).hex() for i in range(20))
    seen: dict = {}

    class Picked:
        doc_type = "contract"
        doc_subclass = None

    class Result:
        output = Picked()
        response = types.SimpleNamespace(provider_details={})

    class FakeAgent:
        def __init__(self, *args, **kwargs):
            pass

        def run_sync(self, prompt):
            seen["prompt"] = prompt
            return Result()

    monkeypatch.setitem(sys.modules, "pydantic_ai", types.SimpleNamespace(Agent=FakeAgent))
    backend = db.jev_backend("jev-1.13.0", max_input_chars=600)
    out: list[dict] = []
    with read_ranges.document("d1", doc, out.append):
        backend(doc, ["contract", "memo"], {})
    assert seen["prompt"] == doc[:600]
    assert len(out) == 1 and out[0]["agent"] == "jev"
    assert out[0]["ranges"] == [[0, 600]]


def _medicare(verdict_probs=None, *, doc_type="insurance_claim", confidence=0.66):
    """The shape of the rc17 dev25 Medicare notices: sorter right, reviewer agrees, doc_type probability 0.66."""
    return {"doc_type": doc_type, "doc_subclass": "outpatient", "confidence": confidence, "doc_type_probability": 0.66,
            "verdict": "continue_sorter_correct",
            "verdict_probabilities": verdict_probs if verdict_probs is not None else {
                "continue_sorter_correct": 0.89, "continue_with_subclass_correction": 0.01,
                "route_to_human_review": 0.08, "reclassify": 0.01, "out_of_scope": 0.01}}


def test_sorter_agreement_gates_on_the_verdicts_that_keep_the_sorter_class():
    handoff = db.build_handoff("insurance_claim", "outpatient", 1.0)
    out = db.with_gate_signal(_medicare(), handoff, "sorter_agreement")
    assert out["confidence"] == pytest.approx(0.90) and out["agreement_probability"] == pytest.approx(0.90)
    assert out["gate_signal"] == "sorter_agreement" and out["doc_type_probability"] == 0.66
    # The default signal changes nothing.
    assert db.with_gate_signal(_medicare(), handoff, None) == _medicare()
    assert db.with_gate_signal(_medicare(), handoff, "doc_type") == _medicare()


@pytest.mark.parametrize("picked, handoff", [
    (_medicare(doc_type="correspondence"), db.build_handoff("insurance_claim", "outpatient", 1.0)),  # disagrees
    (_medicare(), None),  # no sorter answer
    (_medicare(verdict_probs={}), db.build_handoff("insurance_claim", "outpatient", 1.0)),  # no verdict probability
])
def test_sorter_agreement_keeps_the_doc_type_probability_where_it_does_not_apply(picked, handoff):
    out = db.with_gate_signal(picked, handoff, "sorter_agreement")
    assert out["confidence"] == picked["confidence"] and out["agreement_probability"] is None


def test_sorter_agreement_never_lifts_a_parked_answer():
    """A human verdict or an abstain rule folds confidence to 0; agreement must keep it parked."""
    handoff = db.build_handoff("insurance_claim", "outpatient", 1.0)
    out = db.with_gate_signal(_medicare(confidence=0.0), handoff, "sorter_agreement")
    assert out["confidence"] == 0.0 and out["agreement_probability"] == pytest.approx(0.90)
    with pytest.raises(ValueError, match="gate signal"):
        db.with_gate_signal(_medicare(), handoff, "verdict")


def test_reviewer_gate_signal_is_hash_neutral_and_decisions_only():
    base = dict(backend="decisions", model=DECISIONS, questions="reviewer_decisions_v1", classes={"contract": 0.9})
    assert "gate_signal" not in ReviewerSpec(**base).model_dump()
    assert ReviewerSpec(**base, gate_signal="sorter_agreement").model_dump()["gate_signal"] == "sorter_agreement"
    with pytest.raises(ValueError, match="needs class cutoffs"):
        ReviewerSpec(**{**base, "classes": {}}, gate_signal="sorter_agreement")
    with pytest.raises(ValueError, match="only to reviewer backend decisions"):
        ReviewerSpec(backend="mock", model="mock", classes={"contract": 0.9}, gate_signal="sorter_agreement")
    with pytest.raises(ValueError):
        ReviewerSpec(**base, gate_signal="verdict")
