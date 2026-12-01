"""Job runner checkpoint/resume tests (DMR-027) — network-free (mock)."""
from __future__ import annotations

import pytest

import json

from mailroom_sandbox.job import preflight
from mailroom_sandbox.job import runner
from mailroom_sandbox.job.spec import DatasetSpec, RunSpec


def _prepped_store(tmp_path, rows=4, run_id="run-r1", job=None, texts=None, task="sorter"):
    path = tmp_path / "f.jsonl"
    with open(path, "w", encoding="utf-8") as fh:
        for i in range(rows):
            fh.write(json.dumps({"id": f"d{i}", "filename": f"{i}.txt", "doc_text": texts[i] if texts else f"t{i}", "expected": "contract" if i % 2 else "insurance_claim", "expected_subclass": "service" if i % 2 else "auto"}) + "\n")
    spec = RunSpec(
        run_id=run_id,
        task=task,
        dataset=DatasetSpec(local_path=f"file://{path}", limit=rows),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
        job=job or {"mock": True},
    )
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    return RunStore(run_dir(report["run_id"]))


def _append_item(store, index, predicted, expected, ok=True, error=None):
    store.append_item(
        {
            "item_id": f"d{index}",
            "index": index,
            "expected": expected,
            "predicted": predicted,
            "ok": ok,
            "error": error,
            "latency_ms": 1.0,
            "trace_id": "",
            "ts": "2026-01-01T00:00:00.000+00:00",
        }
    )


def test_run_job_mock_completes(tmp_path):
    store = _prepped_store(tmp_path, rows=3)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["cursor"] == 3 and summary["ok"] == 3
    items = store.load_items()
    assert sorted(i["index"] for i in items) == [0, 1, 2]
    assert summary["scores"]["exact_match"] == 1.0


def test_successful_run_fires_report_writers(tmp_path, monkeypatch):
    """A completed job invokes the dated-report and grid-card writers once."""
    store = _prepped_store(tmp_path, rows=1)
    report_calls = []
    card_calls = []

    def record_report(target, **kwargs):
        """Capture dated-report writer arguments."""
        report_calls.append((target, kwargs))

    def record_card(target, **kwargs):
        """Capture grid-card writer arguments."""
        card_calls.append((target, kwargs))

    monkeypatch.setattr("mailroom_sandbox.job.dated_reports.maybe_write_run_reports", record_report)
    monkeypatch.setattr("mailroom_sandbox.job.grid_cards.maybe_write_card", record_card)

    summary = runner.run_job(store, mock=None)

    assert summary["state"] == "done"
    assert len(report_calls) == len(card_calls) == 1
    for target, kwargs in (report_calls[0], card_calls[0]):
        assert target is store
        assert kwargs["scores"] == summary["scores"]
        assert isinstance(kwargs["wall_seconds"], float)


def test_whole_run_forwards_report_group_to_scoring_runner(tmp_path, monkeypatch):
    """Isolated eval receives the lock's report_group as score_metadata."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "agent-run")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "judge",
            "profile": "ollama",
            "engine": {"model": "test-model", "modal": None},
            "job": {"mock": True, "concurrency": 1},
            "dataset": {},
            "report_group": "SAND-123",
        }
    )
    captured = {}

    def fake_isolated_eval(task, **kwargs):
        """Record isolated-eval kwargs without running the suite."""
        captured["task"] = task
        captured["kwargs"] = kwargs
        return {"n": 0, "scores": {"n": 0}}

    monkeypatch.setattr(runner, "_agent_task_names", lambda: {"judge"})
    monkeypatch.setattr(eval_runners, "run_isolated_eval", fake_isolated_eval)

    summary = runner._run_whole_run(store, "judge", mock=True, model=None, profile="ollama")

    assert summary["state"] == "done"
    assert captured["task"] == "judge"
    assert captured["kwargs"]["score_metadata"] == {"report_group": "SAND-123"}


def test_target_specialist_starts_with_selected_row_total(tmp_path, monkeypatch):
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "targeted")
    store.write_lock({"task": "specialist", "target": "contract", "profile": "ollama",
                      "engine": {"model": "test", "modal": None}, "job": {"mock": True}})
    store.dataset_path.write_text('\n'.join(json.dumps(row) for row in [
        {"id": "a", "expected_doc_class": "contract"},
        {"id": "b", "expected_doc_class": "insurance_claim"},
        {"id": "c", "expected_doc_class": "contract"},
    ]) + '\n')
    def fake_eval(agent, **kwargs):
        assert store.read_checkpoint()["total"] == 2
        assert len(kwargs["rows"]) == 2
        return {"n": 2, "scores": {"n": 2}}

    monkeypatch.setattr(eval_runners, "run_isolated_eval", fake_eval)
    assert runner._run_whole_run(store, "specialist", mock=True, model=None, profile="ollama")["state"] == "done"


def test_whole_run_local_vs_api_forwards_score_metadata(tmp_path, monkeypatch):
    """local_vs_api whole-run scoring receives the lock's report_group."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "lva-run")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "local_vs_api",
            "profile": "ollama",
            "engine": {"model": "test-model", "modal": None},
            "job": {"mock": True, "concurrency": 1},
            "dataset": {},
            "report_group": "SAND-123",
        }
    )
    captured = {}

    def fake_local_vs_api_eval(**kwargs):
        """Record local-vs-API eval kwargs without running the suite."""
        captured["kwargs"] = kwargs
        return {"n": 0, "scores": {"n": 0}}

    monkeypatch.setattr(eval_runners, "run_local_vs_api_eval", fake_local_vs_api_eval)

    summary = runner._run_whole_run(
        store, "local_vs_api", mock=True, model=None, profile="ollama"
    )

    assert summary["state"] == "done"
    assert captured["kwargs"]["score_metadata"] == {"report_group": "SAND-123"}


def _whole_run_with(rows, tmp_path, monkeypatch):
    store = _prepped_store(tmp_path, rows=len(rows), job={"mock": True, "concurrency": 1})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "local_vs_api", "profile": "ollama", "dataset": {}}))
    monkeypatch.setattr(runner.eval_runners, "run_local_vs_api_eval", lambda **_: {"rows": rows, "scores": {}})
    return store, runner._run_whole_run(store, "local_vs_api", mock=True, model=None, profile="ollama")


def test_whole_run_counts_failed_rows_as_errors(tmp_path, monkeypatch):
    rows = [{"id": "a", "score": {}}, {"id": "b", "error": "boom", "score": {}}]
    _, summary = _whole_run_with(rows, tmp_path, monkeypatch)
    assert summary["state"] == "done"
    assert (summary["ok"], summary["errors"]) == (1, 1)


@pytest.mark.parametrize("row, message", [
    ({"error": "engine unreachable"}, "engine unreachable"),
    ({"score": {"parse_error": True}}, "failed to parse"),
], ids=["errored", "unparseable"])
def test_whole_run_with_no_usable_answer_fails(row, message, tmp_path, monkeypatch):
    rows = [{"id": str(i), **row} for i in range(2)]
    store, summary = _whole_run_with(rows, tmp_path, monkeypatch)
    assert summary["state"] == store.read_checkpoint()["state"] == "failed"
    assert message in summary["last_error"]["message"]
    assert not any(e["event"] == "done" for e in store.events())


def test_pipeline_run_whose_every_extraction_fails_to_parse_fails(tmp_path, monkeypatch):
    """The real run_pipeline_eval path must keep parse_error on each item for the run to fail."""
    store = _prepped_store(tmp_path, rows=2, job={"mock": True, "concurrency": 1})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    rows = [{**row, "expected_fields": json.dumps({"agreement_date": "2020-01-01"})} for row in store.dataset_rows()]
    store.dataset_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", lambda row, **_: {
        "id": row["id"], "doc_type": row["expected_doc_class"], "stage": "archived",
        "extracted_data": {"_parse_error": "unterminated JSON", "_raw": "{"}, "error": None})
    summary = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert all(item["score"]["parse_error"] is True for item in store.load_items())
    assert summary["state"] == store.read_checkpoint()["state"] == "failed"
    assert "failed to parse" in summary["last_error"]["message"]


def test_a_cancel_pauses_a_pipeline_run_before_its_next_document(tmp_path, monkeypatch):
    """`sandbox run cancel` must stop a whole-run pipeline from starting (and billing) more documents."""
    store = _prepped_store(tmp_path, rows=6, job={"mock": True, "concurrency": 1})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    started: list[str] = []

    def fake_doc(row, **_):
        started.append(row["id"])
        if len(started) == 2:
            store.request_cancel()
        return {"id": row["id"], "doc_type": row["expected_doc_class"], "stage": "archived",
                "extracted_data": {}, "error": None}

    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", fake_doc)
    summary = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    # The document running when the cancel arrived finishes and is kept; no new one starts.
    assert started == ["d0", "d1"]
    assert summary["state"] == store.read_checkpoint()["state"] == "paused"
    assert summary["cursor"] == store.read_checkpoint()["cursor"] == len(store.load_items()) == 2
    assert store.pending_cancel() is None
    assert store.events()[-1]["event"] == "paused"



def test_a_cancel_arriving_while_a_pipeline_run_drains_stays_pending(tmp_path, monkeypatch):
    """Only the token the run stopped on is acknowledged; a newer request is left for the next attempt."""
    store = _prepped_store(tmp_path, rows=4, job={"mock": True, "concurrency": 1})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    first = store.request_cancel()
    pending, later = store.pending_cancel, {}

    def pending_then_newer():
        request = pending()
        if request is not None and not later:
            later.update(store.request_cancel())  # B arrives once the run has seen A
        return request

    monkeypatch.setattr(store, "pending_cancel", pending_then_newer)
    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", lambda row, **_: pytest.fail("no document starts"))
    summary = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert summary["state"] == "paused"
    assert json.loads(store.cancel_ack_path.read_text())["token"] == first["token"]
    assert pending()["token"] == later["token"] != first["token"]

def _pipeline_run_with(preds, tmp_path, monkeypatch):
    store = _prepped_store(tmp_path, rows=len(preds), job={"mock": True, "concurrency": 1})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    by_id = dict(zip((row["id"] for row in store.dataset_rows()), preds))
    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", lambda row, **_: {
        "id": row["id"], "doc_type": "unknown", "stage": "review", "extracted_data": None,
        "error": None, **by_id[row["id"]]})
    return store, runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")


_KEYLESS = {"error_message": "classification error: OpenRouter API key not set",
            "escalation_reason": "classification failed (ValueError) — routing to human review"}


@pytest.mark.parametrize("pred", [
    _KEYLESS,
    {"escalation_reason": _KEYLESS["escalation_reason"]},  # lock written before error_message was kept
    {"error_message": "transient provider error: 503 Service Unavailable"},
], ids=["error-message", "escalation-only", "transient"])
def test_pipeline_run_where_every_document_hit_an_engine_error_fails(pred, tmp_path, monkeypatch):
    """A keyless run fails soft per document (review, ok=True), so the run must still fail."""
    store, summary = _pipeline_run_with([pred, pred], tmp_path, monkeypatch)
    assert all(item["ok"] for item in store.load_items())
    assert summary["state"] == store.read_checkpoint()["state"] == "failed"
    assert "every document hit an engine error" in summary["last_error"]["message"]
    assert not any(e["event"] == "done" for e in store.events())


def test_pipeline_run_with_one_engine_error_stays_done(tmp_path, monkeypatch):
    healthy = {"doc_type": "contract", "stage": "archived", "extracted_data": {"parties": ["A"]}}
    store, summary = _pipeline_run_with([_KEYLESS, healthy], tmp_path, monkeypatch)
    assert summary["state"] == store.read_checkpoint()["state"] == "done"


def test_pipeline_run_with_unreadable_text_is_not_an_engine_error(tmp_path, monkeypatch):
    """Text-extraction failures are document problems; they route to review as designed."""
    unreadable = {"error_message": "Could not extract text from .pdf file"}
    store, summary = _pipeline_run_with([unreadable, unreadable], tmp_path, monkeypatch)
    assert summary["state"] == "done"


def test_run_job_all_items_failed_writes_failed_not_done(tmp_path, monkeypatch):
    """hub#39: a run where EVERY item errored must write state=failed with a
    last_error, exit 1 (CLI maps state != done), and never append a 'done'
    record — a dead engine is loud, not silent."""
    store = _prepped_store(tmp_path, rows=3, job={"mock": False, "max_retries": 0})

    def _dead_engine(task, row, *, mock, model, run_id=None):
        raise ConnectionError("engine unreachable")

    monkeypatch.setattr(runner, "_predict_row", _dead_engine)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    assert summary["ok"] == 0 and summary["errors"] == 3
    assert "engine unreachable" in str(summary.get("last_error") or {})
    cp = store.read_checkpoint() or {}
    assert cp["state"] == "failed"
    assert "engine unreachable" in str(cp.get("last_error") or {})
    events = store.events()
    assert not any(e["event"] == "done" for e in events)
    assert any(e["event"] == "failed" for e in events)
    items = store.load_items()
    assert len(items) == 3 and all(i["ok"] is False for i in items)


def test_run_job_resume_all_failed_stays_failed(tmp_path, monkeypatch):
    """hub#39: resumed rows where earlier rows already failed must also land
    in state=failed (the guard reads per-row ok truth, not this invocation's
    error counter)."""
    store = _prepped_store(tmp_path, rows=3, job={"mock": False, "max_retries": 0})
    _append_item(store, index=0, predicted="", expected="contract", ok=False, error="boom")
    store.write_checkpoint(state="running", cursor=1, total=3)

    def _dead_engine(task, row, *, mock, model, run_id=None):
        raise ConnectionError("engine unreachable")

    monkeypatch.setattr(runner, "_predict_row", _dead_engine)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    cp = store.read_checkpoint() or {}
    assert cp["state"] == "failed"
    events = store.events()
    assert not any(e["event"] == "done" for e in events)


def test_run_job_resumes_from_checkpoint(tmp_path):
    store = _prepped_store(tmp_path, rows=4)
    first = runner.run_job(store, mock=None, max_items=2)
    assert first["state"] == "running"
    assert first["cursor"] == 2

    second = runner.run_job(store, mock=None)
    assert second["state"] == "done"
    assert second["cursor"] == 4
    items = store.load_items()
    assert len(items) == 4  # resume never re-runs completed rows


# ── Concurrency (Modal vLLM throughput alignment) ────────────────────────────


def test_run_job_concurrent_completes_all_rows_once(tmp_path):
    store = _prepped_store(tmp_path, rows=8, job={"mock": True, "concurrency": 4})
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["ok"] == 8 and summary["errors"] == 0
    assert summary["cursor"] == 8
    items = store.load_items()
    assert sorted(i["index"] for i in items) == list(range(8))
    assert summary["scores"]["exact_match"] == 1.0


@pytest.mark.parametrize(("longest_first", "order"), [(False, ["d0", "d1", "d2", "d3"]),
                                                     (True, ["d2", "d0", "d3", "d1"])])
def test_longest_first_changes_only_the_dispatch_order(tmp_path, monkeypatch, longest_first, order):
    texts = ["x" * 30, "x" * 5, "x" * 90, "x" * 30]
    store = _prepped_store(tmp_path, rows=4, texts=texts,
                           job={"mock": True, "concurrency": 1, "longest_first": longest_first})
    seen = []
    real = runner._predict_row

    def _spy(task, row, **kwargs):
        seen.append(row["id"])
        return real(task, row, **kwargs)

    monkeypatch.setattr(runner, "_predict_row", _spy)
    assert runner.run_job(store, mock=None)["state"] == "done"
    assert seen == order  # equal lengths (d0, d3) keep the drawn order
    assert {i["item_id"]: i["index"] for i in store.load_items()} == {"d0": 0, "d1": 1, "d2": 2, "d3": 3}


@pytest.mark.parametrize("workers", [1, 2])
def test_bounded_scheduler_starts_rows_in_the_given_order(workers):
    from mailroom_sandbox.eval.runners import _run_rows_bounded

    started, recorded = [], {}
    _run_rows_bounded(["a", "b", "c"], workers=workers, guard=lambda in_flight: None, order=[2, 0, 1],
                      run_one=lambda i, row: started.append(i) or row,
                      on_result=lambda i, out: recorded.__setitem__(i, out))
    assert started[0] == 2 and sorted(started) == [0, 1, 2]
    assert recorded == {0: "a", 1: "b", 2: "c"}  # results stay on their drawn index
    with pytest.raises(ValueError):
        _run_rows_bounded(["a"], workers=1, guard=lambda n: None, order=[0, 0],
                          run_one=lambda i, row: row, on_result=lambda i, out: None)


@pytest.mark.parametrize("workers", [1, 3])
def test_run_rows_bounded_skips_indices(workers):
    from mailroom_sandbox.eval.runners import _run_rows_bounded

    started, guards = [], []
    _run_rows_bounded(["a", "b", "c"], workers=workers, guard=guards.append, skip={1},
                      run_one=lambda i, row: started.append(i) or row, on_result=lambda i, out: None)
    assert sorted(started) == [0, 2]
    assert len(guards) <= 2 + (workers > 1)  # a skipped row never starts, so it is never guarded alone
    with pytest.raises(ValueError):
        _run_rows_bounded(["a", "b"], workers=1, guard=lambda n: None, order=[0, 1], skip={1},
                          run_one=lambda i, row: row, on_result=lambda i, out: None)


def test_an_isolated_replay_keeps_the_stored_answer_and_score(monkeypatch):
    from mailroom_sandbox.eval import runners as eval_runners

    calls = []
    real = eval_runners._predict_spec

    def _spy(spec, row, **kwargs):
        calls.append(row["id"])
        return real(spec, row, **kwargs)

    monkeypatch.setattr(eval_runners, "_predict_spec", _spy)
    rows = [{"id": f"d{i}", "doc_text": "x", "expected": "contract"} for i in range(3)]
    stored = {"item_id": "d0", "pred": {"doc_class": "contract", "stored": True}, "score": {"match": 1.0},
              "error": None, "latency_ms": 7.0, "prompt_tokens": 50}
    seen = []
    result = eval_runners.run_isolated_eval("sorter", rows=rows, mock=True, row_cb=seen.append,
                                            replay={"d0": stored})
    assert calls == ["d1", "d2"]
    assert result["scores"]["n"] == 3
    replayed = next(entry for entry in seen if entry["id"] == "d0")
    assert replayed["replayed"] is True and replayed["score"] == {"match": 1.0}
    assert replayed["pred"]["stored"] is True and replayed["prompt_tokens"] == 50


def test_isolated_eval_dispatches_the_longest_document_first(monkeypatch):
    from mailroom_sandbox.eval import runners as eval_runners

    seen = {}
    real = eval_runners._run_rows_bounded

    def _spy(rows, **kwargs):
        seen["order"] = kwargs.get("order")
        return real(rows, **kwargs)

    monkeypatch.setattr(eval_runners, "_run_rows_bounded", _spy)
    rows = [{"id": f"d{i}", "doc_text": "x" * n, "expected": "contract"} for i, n in enumerate((5, 90, 30))]
    eval_runners.run_isolated_eval("sorter", rows=rows, mock=True, longest_first=True)
    assert seen["order"] == [1, 2, 0]
    eval_runners.run_isolated_eval("sorter", rows=rows, mock=True)
    assert seen["order"] is None


@pytest.mark.parametrize("longest_first", [False, True])
def test_a_whole_run_task_passes_longest_first_to_the_isolated_runner(tmp_path, monkeypatch, longest_first):
    # Specialist tasks (the #214 merger and contracts runs) take the whole-run path, not the
    # per-item scheduler; longest_first must reach it too.
    from mailroom_sandbox.eval import runners as eval_runners

    store = _prepped_store(tmp_path, rows=2, task="isolated",
                           job={"mock": True, "concurrency": 2, "longest_first": longest_first})
    seen = {}

    def _capture(agent, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("stop after dispatch")

    monkeypatch.setattr(eval_runners, "run_isolated_eval", _capture)
    runner.run_job(store, mock=None)  # the stub's error ends the run as failed, after dispatch
    assert seen["longest_first"] is longest_first


def test_longest_first_is_hashed_only_when_set():
    base = dict(run_id="h", task="sorter", dataset=DatasetSpec(local_path="file:///x.jsonl"),
                engine={"kind": "vllm-local", "modal": None}, trace={"sink": "none"})
    off = RunSpec(**base, job={"mock": True}).spec_hash()
    assert RunSpec(**base, job={"mock": True, "longest_first": False}).spec_hash() == off
    assert RunSpec(**base, job={"mock": True, "longest_first": True}).spec_hash() != off


def test_run_job_concurrent_max_items_leaves_running_and_resumes(tmp_path):
    store = _prepped_store(tmp_path, rows=6, job={"mock": True, "concurrency": 3})
    first = runner.run_job(store, mock=None, max_items=4)
    assert first["state"] == "running"
    assert first["cursor"] == 4
    assert len({i["index"] for i in store.load_items()}) == 4

    second = runner.run_job(store, mock=None)
    assert second["state"] == "done"
    assert second["cursor"] == 6
    items = store.load_items()
    assert sorted(i["index"] for i in items) == list(range(6))


def test_run_job_concurrent_resume_skips_completed_by_index(tmp_path):
    """Resume must skip by completed INDEX, not a contiguous cursor: after a
    concurrent pass an item with a high index can complete before lower ones,
    so a cursor-style skip would silently drop rows (the DMR-027 regression
    this guards against)."""
    store = _prepped_store(tmp_path, rows=4, job={"mock": True, "concurrency": 2})
    runner.run_job(store, mock=None, max_items=1)  # index 0 completed
    _append_item(store, index=2, expected="contract", predicted="contract")  # index 2 done
    store.write_checkpoint(state="running", cursor=len(store.load_items()), total=4)

    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    items = store.load_items()
    assert sorted(i["index"] for i in items) == [0, 1, 2, 3]
    # The seeded index-2 row must NOT have been re-run (its predicted value
    # survives; a re-run would have produced the deterministic mock value).
    seeded = next(i for i in items if i["index"] == 2)
    assert seeded["predicted"] == "contract"
    assert seeded["ok"] is True


def test_run_job_concurrent_fail_fast_stops_scheduling(tmp_path, monkeypatch):
    store = _prepped_store(
        tmp_path, rows=4, job={"mock": True, "concurrency": 2, "fail_fast": True, "max_retries": 0}
    )

    def _boom_predict(task, row, *, mock, model, run_id=None):
        if row.get("id") == "d0":
            raise RuntimeError("boom")
        cls = "contract" if str(row.get("id")) in {"d1", "d3"} else "insurance_claim"
        return cls, {}

    monkeypatch.setattr(runner, "_predict_row", _boom_predict)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    assert "boom" in str(summary.get("last_error") or {})
    items = store.load_items()
    failed = [i for i in items if i["index"] == 0]
    assert failed and "boom" in failed[0]["error"]
    # fail_fast stops SCHEDULING new rows: at most the two in-flight rows ran.
    assert len(items) <= 2


def test_build_record_bills_wall_not_latency_sum_under_concurrency(tmp_path, monkeypatch):
    """Issue #37: gpu_seconds must track wall+cold boot, not sum(latency)/conc."""
    from mailroom_sandbox.job.checkpoint import RunStore

    monkeypatch.delenv("MODAL_BILLED_GPU_SECONDS", raising=False)
    store = RunStore(tmp_path / "run-bill")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "sorter",
            "profile": "modal-vllm",
            "spec_hash": "abc",
            "engine": {"model": "Qwen/Qwen3-8B", "modal": {"gpu": "L4"}},
            "job": {"mock": False, "concurrency": 8},
        }
    )
    for i in range(4):
        store.append_item(
            {
                "item_id": f"d{i}",
                "index": i,
                "ok": True,
                "latency_ms": 10_000.0,
                "prompt_tokens": 1,
                "completion_tokens": 1,
            }
        )
    store.write_cold_boot({"cold_boot_seconds": 5.0})
    rec = runner._build_record(store, "sorter", None, {}, mock=False, wall_seconds=12.0)
    assert rec["gpu_seconds"] == pytest.approx(17.0)
    assert rec["gpu_seconds"] != pytest.approx(40.0 + 5.0)


def test_run_record_lands_in_experiment_log(tmp_path):
    store = _prepped_store(tmp_path, rows=2)
    runner.run_job(store, mock=None)
    from mailroom_sandbox.eval.experiment_log import jsonl_path

    log = jsonl_path()
    assert log.is_file()
    text = log.read_text(encoding="utf-8")
    assert store.run_id in text or "sandbox_sorter" in text


# ── DMR-053: whole-run delegation links records to the lock ──────────────────


def test_lock_prompt_source_reads_lock_default(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "run-src")
    store.write_lock({"prompt": {"default": {"source": "local", "file": "sorter_x"}}})
    assert runner._lock_prompt_source(store) == "local"
    assert runner._lock_prompt_variant(store) == "sorter_x"
    store2 = RunStore(tmp_path / "run-src2")
    store2.write_lock({"prompt": {"default": {"source": "code-default"}}})
    assert runner._lock_prompt_source(store2) == "code-default"
    assert runner._lock_prompt_variant(store2) is None
    store3 = RunStore(tmp_path / "run-src3")
    store3.write_lock(
        {
            "task": "correspondence_specialist",
            "prompt": {
                "default": {"source": "code-default"},
                "agents": {
                    "correspondence_specialist": {
                        "source": "local",
                        "file": "correspondence_specialist_simplified",
                    }
                },
            },
        }
    )
    assert runner._lock_prompt_variant(store3) == "correspondence_specialist_simplified"


def test_whole_run_delegation_links_record_to_lock(tmp_path, monkeypatch):
    """The delegated runner's record must carry the lock's prompt source,
    spec_hash, and dataset fingerprint (was 'mailroom-default' + unlinked)."""
    from mailroom_sandbox.eval import runners as eval_runners

    captured: dict = {}

    def _fake_pipeline(**kwargs):
        captured.update(kwargs)
        return {
            "n": 2,
            "scores": {"exact_match": 0.5},
            "record": {"experiment_name": "sandbox_pipeline_run-x", "scores": {"exact_match": 0.5}},
        }

    monkeypatch.setattr(eval_runners, "run_pipeline_eval", _fake_pipeline)
    store = _prepped_store(tmp_path, rows=2, run_id="run-link")
    result = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    # code-default lock -> no local variant stem for the runner (overrides are
    # applied in-process); the STAMPED record still names the lock's source.
    assert captured["prompt_version"] is None
    assert result["state"] == "done"
    record = result["result"]["record"]
    assert record["spec_hash"] == store.spec_hash()
    assert record["run_id"] == store.run_id
    assert record["prompt_version"] == "code-default"
    assert record["dataset_fingerprint"] == result["dataset_fingerprint"]
    assert len(record["dataset_fingerprint"]) == 12


# ── Whole-run task delegation (DMR-041) ───────────────────────────────────────

def _whole_run_store(tmp_path, *, task="pipeline", run_id="run-wholerun") -> object:
    path = tmp_path / "f.jsonl"
    with open(path, "w", encoding="utf-8") as fh:
        for i in range(3):
            cls = "insurance_claim" if i % 2 == 0 else "contract"
            fh.write(
                json.dumps(
                    {
                        "id": f"d{i}",
                        "filename": f"{i}.txt",
                        "doc_text": f"t{i}",
                        "expected": cls,
                        "expected_subclass": "auto" if cls == "insurance_claim" else "service",
                    }
                )
                + "\n"
            )
    spec = RunSpec(
        run_id=run_id,
        task=task,
        dataset=DatasetSpec(local_path=f"file://{path}", limit=3),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
        job={"mock": True},
    )
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    return RunStore(run_dir(report["run_id"]))


def test_whole_run_pipeline_delegates_and_done(tmp_path):
    store = _whole_run_store(tmp_path, task="pipeline")
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["task"] == "pipeline"
    assert summary["scores"]["class_correct"] == 1.0
    assert "stage_correct" in summary["scores"]
    cp = store.read_checkpoint() or {}
    assert cp["state"] == "done"
    assert cp["cursor"] >= 1


def test_whole_run_local_vs_api_delegates(tmp_path):
    store = _whole_run_store(tmp_path, task="local_vs_api")
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["task"] == "local_vs_api"
    assert "scores" in summary


def test_whole_run_unknown_task_rejected(tmp_path):
    import pytest

    # DMR-056: validation now lives at spec parse (known_tasks) — a bogus
    # task dies at RunSpec construction, never "locks prepared then dies".
    with pytest.raises(ValueError, match="unknown task"):
        RunSpec(task="bogus")


def test_whole_run_agent_task_delegates(tmp_path):
    # DMR-056: any registered AgentSpec name is a whole-run job task —
    # `task: judge` dispatches to run_isolated_eval without code changes.
    store = _whole_run_store(tmp_path, task="judge")
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["task"] == "judge"
    assert "scores" in summary
    cp = store.read_checkpoint() or {}
    assert cp["state"] == "done"


def test_whole_run_agent_task_carries_cold_boot(tmp_path):
    """SAND-018: the measured engine cold boot (preflight --live) lands in the
    whole-run experiment-log record, not just the per-item path."""
    store = _whole_run_store(tmp_path, task="judge")
    store.write_cold_boot({"cold_boot_seconds": 178.25, "run_id": store.run_id})
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert summary["result"]["record"]["cold_boot_seconds"] == 178.25


def test_whole_run_record_bills_cold_boot(tmp_path):
    """SAND-018 cost accuracy: the pipeline record's GPU-seconds span the warm
    interval (cold boot + busy), so the reported cost matches the Modal charge."""
    store = _whole_run_store(tmp_path, task="pipeline")
    store.write_cold_boot({"cold_boot_seconds": 178.0, "run_id": store.run_id})
    store.items_path.write_text(
        json.dumps({"id": "d0", "ok": True, "latency_ms": 2400.0}) + "\n",
        encoding="utf-8",
    )
    rec = runner._build_record(store, "pipeline", None, {"n": 1}, mock=True)
    assert rec["cold_boot_seconds"] == 178.0
    assert rec["gpu_seconds"] >= 178.0
    assert "estimated_gpu_cost_usd" in rec


def test_whole_run_emits_progress_events(monkeypatch, tmp_path):
    """SAND-018: a delegated whole-run must forward per-item progress so
    `sandbox run status` / --watch track a live run instead of showing nothing."""
    from mailroom_sandbox.eval import runners as eval_runners

    def _fake_isolated(task, **kwargs):
        cb = kwargs.get("progress_cb")
        if cb is not None:
            cb(1, 3, 1, 0)
            cb(2, 3, 2, 0)
            cb(3, 3, 3, 0)
        return {"n": 3, "scores": {"exact_match": 1.0}, "record": {"ok": True}, "rows": []}

    monkeypatch.setattr(eval_runners, "run_isolated_eval", _fake_isolated)
    store = _whole_run_store(tmp_path, task="judge")
    events: list[dict] = []
    summary = runner.run_job(store, mock=True, on_event=events.append)
    assert summary["state"] == "done"
    assert [e["cursor"] for e in events] == [1, 2, 3]
    assert all(e["state"] == "running" for e in events)


def test_whole_run_agent_task_passes_concurrency_and_caps(monkeypatch, tmp_path):
    """SAND-018: job.concurrency / cost_cap / max_wall reach the isolated
    runner — the isolated path used to be serial and unguarded."""
    from mailroom_sandbox.eval import runners as eval_runners

    captured: dict = {}

    def _fake_isolated(task, **kwargs):
        captured.update(kwargs)
        captured["_task"] = task
        return {"n": 1, "scores": {"exact_match": 1.0}, "record": {"ok": True}, "rows": []}

    monkeypatch.setattr(eval_runners, "run_isolated_eval", _fake_isolated)
    store = _whole_run_store(tmp_path, task="judge")
    runner.run_job(store, mock=True)
    assert captured["_task"] == "judge"
    assert captured["concurrency"] >= 1
    assert "max_wall_seconds" in captured
    assert "cost_cap_usd" in captured
    assert "gpu" in captured


def test_whole_run_pipeline_receives_locked_rows(tmp_path, monkeypatch):
    # DMR-056: whole-run tasks score the LOCKED live dataset (3 rows here),
    # not the 10-row fixture manifest — the live-data integration contract.
    captured: dict = {}

    def spy(**kwargs):
        captured["rows"] = kwargs.get("rows")
        captured["n"] = len(kwargs.get("rows") or [])
        return {"scores": {"class_correct": 1.0, "n": captured["n"]}, "n": captured["n"]}

    monkeypatch.setattr(runner.eval_runners, "run_pipeline_eval", spy)
    store = _whole_run_store(tmp_path, task="pipeline")
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert captured["n"] == 3, "whole-run pipeline must score the locked rows"


def test_pipeline_cost_resources_come_from_distinct_locked_modal_apps(tmp_path, monkeypatch):
    store = _whole_run_store(tmp_path, task="pipeline")
    lock = store.read_lock()
    lock["engine"] = {"kind": "modal-vllm", "modal": {"app": "base", "gpu": "L4:2", "max_containers": 2}}
    lock["agent_routes"] = {
        "judge": {"provider": "modal-vllm", "modal": {"app": "judge", "gpu": "L40S", "max_containers": 2}},
        "specialist": {"provider": "modal-vllm", "modal": {"app": "judge", "gpu": "L40S", "max_containers": 2}},
        "sorter": {"provider": "modal-vllm", "modal": {"app": "mid", "gpu": "L4:2", "max_containers": 3}},
        "base_agent": {"provider": "modal-vllm", "modal": {"app": "base", "gpu": "L4"}},
        "api": {"provider": "openrouter", "modal": None},
    }
    store.lock_path.unlink()
    store.write_lock(lock)
    captured = {}
    monkeypatch.setattr(runner.eval_runners, "run_pipeline_eval", lambda **kwargs: captured.update(kwargs) or {"scores": {}, "n": 0})
    runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    # base L4:2 x 2 containers, judge app once (shared), mid L4:2 x 3; the
    # route on the base app is not billed twice.
    assert sorted(captured["gpu_fleet"]) == [("L4", 4), ("L4", 6), ("L40S", 2)]


def test_registering_new_agent_spec_is_the_extension_point(tmp_path, monkeypatch):
    # THE DMR-056 extension-point contract: registering ONE AgentSpec is the
    # one-file change; the new task then passes spec validation, is a whole-run
    # job task, and dispatches — no enum, no dispatch table, no spec field.
    from mailroom_sandbox.eval import agents as agents_mod
    from mailroom_sandbox.eval.agents import AgentSpec
    from mailroom_sandbox.job.spec import known_tasks

    spec = AgentSpec(
        name="dummy_agent",
        observation="classify-document",
        mock_predict=lambda row: {"doc_type": "contract"},
        score_one=lambda row, pred: {"match": 1.0},
    )
    agents_mod.SPECS["dummy_agent"] = spec
    try:
        assert "dummy_agent" in known_tasks()  # validation accepts it
        assert "dummy_agent" in runner._agent_task_names()  # dispatch accepts it
        store = _whole_run_store(tmp_path, task="dummy_agent")
        summary = runner.run_job(store, mock=None)
        assert summary["state"] == "done"
        assert summary["task"] == "dummy_agent"
    finally:
        agents_mod.SPECS.pop("dummy_agent", None)


def test_whole_run_failure_writes_failed_checkpoint(tmp_path, monkeypatch):
    store = _whole_run_store(tmp_path, task="pipeline")

    def _boom(*a, **kw):
        raise RuntimeError("delegated runner exploded")

    monkeypatch.setattr(runner.eval_runners, "run_pipeline_eval", _boom)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    assert "delegated runner exploded" in summary["error"]
    cp = store.read_checkpoint() or {}
    assert cp["state"] == "failed"


pytestmark = pytest.mark.usefixtures("job_data_dir")


# --- DMR-072: live sorter dead-path guards (silent-fallback trap) ---------

def test_live_sorter_without_runtime_activation_raises(tmp_path, monkeypatch):
    """The unactivated graph returns doc_type='unknown' without any LLM call —
    _predict_row must refuse to score it as ok=True."""
    import mailroom_sandbox.runtime as runtime_mod

    monkeypatch.setattr(runtime_mod, "_ACTIVE", None)  # isolation: test_eval activates globally
    store = _prepped_store(tmp_path, rows=1, job={"mock": False, "max_retries": 0})
    row = store.dataset_rows()[0]
    with pytest.raises(RuntimeError, match="profile not activated"):
        runner._predict_row("sorter", row, mock=False, model=None, run_id="x")


def test_live_sorter_unknown_doc_type_raises(tmp_path, monkeypatch):
    """Even WITH an activated runtime, a graph that falls through to the
    'unknown' default is a dead path — hard-fail, never ok=True with 0.0."""
    store = _prepped_store(tmp_path, rows=1, job={"mock": False, "max_retries": 0})
    row = store.dataset_rows()[0]

    import mailroom_sandbox.runtime as runtime_mod
    import mailroom_sandbox.eval.runners as eval_runners

    monkeypatch.setattr(runtime_mod, "_ACTIVE", object())
    monkeypatch.setattr(
        eval_runners, "_run_pipeline_doc",
        lambda row, *, mock, run_id=None: {"doc_type": "unknown"},
    )
    with pytest.raises(RuntimeError, match="no real doc_type"):
        runner._predict_row("sorter", row, mock=False, model=None, run_id="x")


# ── SAND-032: replica-aware live caps ────────────────────────────────────────


def test_lock_replicas_reads_max_containers(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _lock_replicas

    two = RunStore(tmp_path / "two")
    two.write_lock({"engine": {"modal": {"gpu": "L4", "max_containers": 2}}})
    assert _lock_replicas(two) == 2
    one = RunStore(tmp_path / "one")  # locks are write-once — separate store
    one.write_lock({"engine": {"modal": {"gpu": "L4"}}})
    assert _lock_replicas(one) == 1


def test_run_gpu_estimate_scales_by_lock_replicas(tmp_path, monkeypatch):
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _estimate_run_gpu_usd

    monkeypatch.delenv("MODAL_GPU_USD_PER_HOUR", raising=False)
    monkeypatch.delenv("MODAL_GPU_USD_PER_SEC", raising=False)
    one = RunStore(tmp_path / "one")
    one.write_lock({"engine": {"modal": {"gpu": "L4", "max_containers": 1}}})
    two = RunStore(tmp_path / "two")
    two.write_lock({"engine": {"modal": {"gpu": "L4", "max_containers": 2}}})
    import pytest

    assert _estimate_run_gpu_usd(two, 300) == pytest.approx(2 * _estimate_run_gpu_usd(one, 300), abs=2e-6)


def test_isolated_guard_scales_by_replicas(monkeypatch):
    """A $0.10 cap trips at 450 s on one L4 but 225 s on two ($0.80/hr)."""
    from mailroom_sandbox.job import metrics

    monkeypatch.delenv("MODAL_GPU_USD_PER_HOUR", raising=False)
    monkeypatch.delenv("MODAL_GPU_USD_PER_SEC", raising=False)
    assert metrics.estimate_gpu_cost_usd(300, gpu="L4") < 0.10
    assert metrics.estimate_gpu_cost_usd(300, gpu="L4", replicas=2) >= 0.10


# ── SAND-032: isolated runs persist per-doc items ────────────────────────────


def test_persist_isolated_items_writes_items_jsonl(tmp_path):
    import json

    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _persist_isolated_items

    store = RunStore(tmp_path / "r")
    rows = [
        {"id": "a", "pred": {"x": 1}, "score": {"overall_extraction_score": 0.5},
         "error": None, "latency_ms": 1200.0, "prompt_tokens": 10, "completion_tokens": 5},
        {"id": "b", "pred": None, "score": {}, "error": "OpenAIConnectionError: x",
         "latency_ms": 900.0, "prompt_tokens": 0, "completion_tokens": 0},
    ]
    assert _persist_isolated_items(store, rows) == 2
    lines = [json.loads(line) for line in store.items_path.read_text().splitlines()]
    assert [line["item_id"] for line in lines] == ["a", "b"]
    assert lines[0]["ok"] is True and lines[1]["ok"] is False
    assert lines[1]["error"].startswith("OpenAIConnectionError")
    assert lines[0]["prompt_tokens"] == 10


def test_persist_isolated_items_is_idempotent(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _persist_isolated_items

    store = RunStore(tmp_path / "r")
    rows = [{"id": "a", "score": {}, "error": None, "latency_ms": 1.0}]
    _persist_isolated_items(store, rows)
    assert _persist_isolated_items(store, rows) == 0
    assert len(store.items_path.read_text().splitlines()) == 1


def test_persist_isolated_items_none_is_noop(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _persist_isolated_items

    assert _persist_isolated_items(RunStore(tmp_path / "r"), None) == 0


def test_aborted_isolated_run_keeps_completed_items(tmp_path, monkeypatch):
    """SAND-032 review #3: a cost-cap abort mid-run must not drop the rows
    already paid for (items.jsonl feeds reports + offline BT rows)."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job import runner
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    store.write_lock({"task": "judge", "profile": "modal-vllm", "prompt": {},
                      "engine": {"model": "m", "modal": {"gpu": "L4", "max_containers": 2}},
                      "job": {"concurrency": 2}})

    def fake_isolated(task, *, row_cb=None, **kwargs):
        for i in range(2):
            row_cb({"id": f"d{i}", "score": {}, "error": None, "latency_ms": 10.0})
        raise RuntimeError("isolated eval aborted: cost_cap_usd=0.1 exceeded")

    monkeypatch.setattr(eval_runners, "run_isolated_eval", fake_isolated)
    out = runner._run_whole_run(store, "judge", mock=False, model=None, profile="modal-vllm")
    assert out["state"] == "failed"
    assert [i["item_id"] for i in store.load_items()] == ["d0", "d1"]


def test_run_job_uses_locked_trace_sink_over_ambient_provider(tmp_path, monkeypatch):
    """SAND-087: `.env`'s OBSERVABILITY_PROVIDER=langfuse must not beat `trace.sink: none`.

    The pipeline adds Langfuse-only `name=` kwargs under the langfuse provider;
    without the SDK installed every chat call then failed.
    """
    import os

    from mailroom_sandbox.eval import runners as eval_runners

    store = _prepped_store(tmp_path, rows=2, job={"mock": False, "max_retries": 0})
    monkeypatch.setenv("OBSERVABILITY_PROVIDER", "langfuse")
    seen = []

    def _record_provider(task, row, *, mock, model, run_id=None):
        seen.append(os.environ.get("OBSERVABILITY_PROVIDER"))
        return eval_runners._classify_mock(row), {}

    monkeypatch.setattr(runner, "_predict_row", _record_provider)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "done"
    assert seen == ["none", "none"]
    assert os.environ["OBSERVABILITY_PROVIDER"] == "langfuse"


def test_per_item_run_aborts_once_api_token_spend_reaches_its_cap(tmp_path, monkeypatch):
    """SAND-089: token spend on API-billed agents aborts the run as its own cap type."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.api_budget import ApiBudget

    store = _prepped_store(tmp_path, rows=4, job={"mock": False, "max_retries": 0, "concurrency": 1})
    monkeypatch.setattr(runner, "_api_budget", lambda _store: ApiBudget(0.10, 0.10, 0.25, ["qwen/qwen3.5-9b"]))
    monkeypatch.setattr(runner, "_predict_row", lambda task, row, **_: (
        eval_runners._classify_mock(row), {"prompt_tokens": 600_000, "completion_tokens": 1}))
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    error = (store.read_checkpoint() or {})["last_error"]
    assert error["type"] == "api_cost_cap" and "api_cost_cap_usd=0.1 reached" in error["message"]
    assert len(store.load_items()) < 4


def test_per_item_cap_projects_in_flight_documents(tmp_path, monkeypatch):
    """#267: with one concurrency slot still running, its projected spend must
    already trip the cap — not only once that document is recorded."""
    import time

    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.api_budget import ApiBudget

    store = _prepped_store(tmp_path, rows=4, job={"mock": False, "max_retries": 0, "concurrency": 2})
    monkeypatch.setattr(runner, "_api_budget", lambda _store: ApiBudget(0.10, 0.10, 0.25, ["qwen/qwen3.5-9b"]))

    def slow_first_row(task, row, **_):
        if row["doc_text"] == "t0":
            time.sleep(0.4)  # the fast sibling records while this slot runs
        return eval_runners._classify_mock(row), {"prompt_tokens": 600_000, "completion_tokens": 1}

    monkeypatch.setattr(runner, "_predict_row", slow_first_row)
    summary = runner.run_job(store, mock=None)
    assert summary["state"] == "failed"
    error = (store.read_checkpoint() or {})["last_error"]
    assert error["type"] == "api_cost_cap" and "1 in flight" in error["message"]
    # The cap tripped at the first completion (0.060 + 0.060 in flight ≥ 0.10),
    # so the run stops SCHEDULING: only the initial wave's two documents are
    # recorded (the slow in-flight one still finishes and persists). Without
    # the projection, docs d2/d3 would be scheduled and recorded too.
    assert len(store.load_items()) == 2


def test_lock_gpu_only_declares_a_gpu_engine():
    """#266: every spec carries the default ModalSpec(gpu="L4") block; an
    engine that never touches a GPU must not declare it."""

    class S:
        def read_lock(self):
            return {"engine": {"kind": "openrouter", "modal": {"gpu": "L4"}}}

    class M:
        def read_lock(self):
            return {"engine": {"kind": "modal-vllm", "modal": {"gpu": "L4"}}}

    assert runner._lock_gpu(S()) is None
    assert runner._lock_gpu(M()) == "L4"


def test_a_resumed_run_counts_the_tokens_of_a_pipeline_document_that_raised(tmp_path, monkeypatch):
    """SAND-089: the failed document has no item row, so its usage is kept as an event."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    store.write_lock({"task": "pipeline", "profile": "openrouter", "prompt": {},
                      "engine": {"kind": "openrouter", "model": "qwen/qwen3.5-9b"},
                      "job": {"mock": False, "concurrency": 1, "api_cost_cap_usd": 1.0}})

    def fake_pipeline(**kwargs):
        exc = RuntimeError("graph raised after a paid call")
        exc.sandbox_failed_usage = {"item_id": "d0", "prompt_tokens": 1_000_000, "completion_tokens": 0}
        raise exc

    monkeypatch.setattr(eval_runners, "run_pipeline_eval", fake_pipeline)
    out = runner._run_whole_run(store, "pipeline", mock=False, model=None, profile="openrouter")
    assert out["state"] == "failed" and store.load_items() == []
    assert runner._api_budget(store).spent_usd == pytest.approx(0.10)


def test_a_resumed_whole_run_counts_the_tokens_of_a_document_it_billed_again(tmp_path, monkeypatch):
    """A whole-run resume re-runs every locked row. A document persisted by the first attempt is billed
    again but, being already in items.jsonl, was never recorded again: the next resume's budget seed
    (usage_records) missed that second bill, so the run was undercharged against job.api_cost_cap_usd."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    store.write_lock({"task": "pipeline", "profile": "openrouter", "prompt": {},
                      "engine": {"kind": "openrouter", "model": "qwen/qwen3.5-9b"},
                      "job": {"mock": False, "concurrency": 1, "api_cost_cap_usd": 1.0}})

    def attempt(*, row_cb, **_):
        row_cb({"id": "d0", "pred": {}, "score": {}, "prompt_tokens": 1_000_000, "completion_tokens": 0})
        raise RuntimeError("stopped after the paid document")

    monkeypatch.setattr(eval_runners, "run_pipeline_eval", attempt)
    for _ in range(3):  # start, resume, resume: d0 is billed three times
        out = runner._run_whole_run(store, "pipeline", mock=False, model=None, profile="openrouter")
        assert out["state"] == "failed"
    assert len(store.load_items()) == 1  # still one item row: the evidence is not duplicated
    assert runner._api_budget(store).spent_usd == pytest.approx(3 * 0.10)


def test_a_resumed_pipeline_run_bills_only_unfinished_documents(tmp_path, monkeypatch):
    """S1: a whole-run resume replays the documents an earlier attempt persisted; only the rest run.

    With no retries and fail_fast, d2's failure stops the first attempt as an error row; the resume runs
    it again and its answer replaces that row.
    """
    store = _prepped_store(tmp_path, rows=4, job={"mock": True, "concurrency": 1, "max_retries": 0,
                                                  "fail_fast": True})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    calls: list[str] = []
    lost = {"d2"}  # d2 fails once, on the first attempt

    def doc(row, **_):
        calls.append(row["id"])
        if row["id"] in lost:
            lost.discard(row["id"])
            raise RuntimeError("worker lost on d2")
        return {"id": row["id"], "doc_type": "contract", "stage": "archived", "extracted_data": {}, "error": None}

    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", doc)
    first = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert first["state"] == "failed" and calls == ["d0", "d1", "d2"]
    assert [(i["item_id"], i["ok"]) for i in store.load_items()] == [("d0", True), ("d1", True), ("d2", False)]
    assert (first["ok"], first["errors"]) == (2, 1)  # d2's error row is counted once (Bugbot)
    calls.clear()
    second = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert calls == ["d2", "d3"]  # d0 and d1 are replayed from items.jsonl, not run (or billed) again
    assert second["state"] == "done" and second["cursor"] == 4
    assert [(i["item_id"], i["ok"]) for i in store.load_items()] == [
        ("d0", True), ("d1", True), ("d2", True), ("d3", True)]


def test_a_replayed_row_writes_no_rerun_usage_event(tmp_path):
    from mailroom_sandbox.job.api_budget import RERUN_USAGE_EVENT
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    row = {"id": "d0", "pred": {}, "score": {}, "prompt_tokens": 100}
    seen, rebilled = {"d0"}, {"d0"}
    runner._persist_isolated_items(store, [{**row, "replayed": True}], seen=seen, rebilled=rebilled)
    assert not [e for e in store.events() if e.get("event") == RERUN_USAGE_EVENT]
    runner._persist_isolated_items(store, [row], seen=seen, rebilled=rebilled)  # a real re-run still counts
    assert [e for e in store.events() if e.get("event") == RERUN_USAGE_EVENT]


def test_a_capped_api_run_is_refused_on_tasks_whose_evaluator_cannot_enforce_the_cap(tmp_path):
    """CodeRabbit: extract/chained/local_vs_api/sorter_vs_modernbert take no api_budget."""
    from mailroom_sandbox.job.checkpoint import RunStore

    for task in ("extract", "chained", "local_vs_api", "sorter_vs_modernbert"):
        store = RunStore(tmp_path / task)
        store.write_lock({"task": task, "profile": "openrouter", "prompt": {},
                          "engine": {"kind": "openrouter", "model": "qwen/qwen3.5-9b"},
                          "job": {"mock": False, "concurrency": 1, "api_cost_cap_usd": 1.0}})
        out = runner._run_whole_run(store, task, mock=False, model=None, profile="openrouter")
        assert out["state"] == "failed" and "cannot enforce job.api_cost_cap_usd" in out["error"]


def test_a_parse_failed_isolated_answer_is_not_persisted_as_ok(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    runner._persist_isolated_items(store, [
        {"id": "a", "score": {"parse_error": True}, "error": None},
        {"id": "b", "score": {"parse_error": False}, "error": None},
    ])
    assert {i["item_id"]: i["ok"] for i in store.load_items()} == {"a": False, "b": True}


def test_the_tokens_of_a_sorter_attempt_that_raised_are_counted_on_the_retried_item(tmp_path, monkeypatch):
    """CodeRabbit: a paid call that raised was billed; retries must not hide it from the API cap."""
    from mailroom_sandbox.eval import runners as eval_runners

    store = _prepped_store(tmp_path, rows=1, job={"mock": False, "max_retries": 1, "concurrency": 1})
    calls = {"n": 0}
    billed = {"prompt_tokens": 100, "completion_tokens": 10, "llm_calls": 1}

    def flaky(task, row, **_):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("paid call, then the graph raised")
        return eval_runners._classify_mock(row), dict(billed)

    monkeypatch.setattr(runner, "_predict_row", flaky)
    monkeypatch.setattr(runner, "usage_from_pipeline", lambda: dict(billed))
    monkeypatch.setattr(runner.time, "sleep", lambda _s: None)
    assert runner.run_job(store, mock=None)["state"] == "done"
    (item,) = store.load_items()
    assert (item["prompt_tokens"], item["completion_tokens"], item["llm_calls"]) == (200, 20, 2)


def test_whole_run_task_refuses_an_item_cap_it_cannot_apply(tmp_path, monkeypatch):
    # A whole-run task (isolated, specialist, ...) runs every locked row in one delegated call,
    # so an accepted --max-items used to bill the whole dataset (a 6-item smoke ran all 275).
    store = _prepped_store(tmp_path, rows=3)
    monkeypatch.setattr(runner, "_run_whole_run", lambda *a, **k: pytest.fail("whole run dispatched"))
    with pytest.raises(ValueError, match="max_items"):
        runner._run_job(store, task="isolated", mock=True, max_items=1)
    assert not store.load_items()


def _pipeline_lock(store, rows):
    store.write_lock({"task": "pipeline", "profile": "ollama", "prompt": {},
                      "engine": {"kind": "vllm-local", "model": "m"}, "job": {"mock": True, "concurrency": 1}})
    with open(store.dataset_path, "w", encoding="utf-8") as fh:
        for i in range(rows):
            fh.write(json.dumps({"id": f"d{i}", "doc_text": "t", "expected_doc_class": "contract"}) + "\n")


def _fake_pipeline(rows, *, raise_after=None):
    def run_pipeline_eval(*, row_cb=None, progress_cb=None, **_):
        for i in range(rows):
            if raise_after is not None and i == raise_after:
                raise RuntimeError("evaluator blew up")
            row_cb({"id": f"d{i}", "pred": {"stage": "archived"}, "score": {}, "latency_ms": 1.0})
            progress_cb(i + 1, rows, i + 1, 0)
        return {"rows": [], "scores": {"n": rows}, "n": rows}
    return run_pipeline_eval


def test_whole_run_item_persistence_does_not_rescan_items_per_document(tmp_path, monkeypatch):
    """CodeAnt: each row_cb reloaded items.jsonl, so N documents rescanned a growing file N times."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    loads = {}
    for rows in (2, 8):
        store = RunStore(tmp_path / f"r{rows}")
        _pipeline_lock(store, rows)
        monkeypatch.setattr(eval_runners, "run_pipeline_eval", _fake_pipeline(rows))
        real, count = store.load_items, {"n": 0}

        def counted(_real=real, _count=count):
            _count["n"] += 1
            return _real()

        monkeypatch.setattr(store, "load_items", counted)
        assert runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")["state"] == "done"
        assert len(real()) == rows
        loads[rows] = count["n"]
    assert loads[2] == loads[8], f"items.jsonl reads grew with document count: {loads}"


def test_persist_isolated_items_uses_the_callers_seen_set(tmp_path, monkeypatch):
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    monkeypatch.setattr(store, "load_items", lambda: pytest.fail("reloaded items.jsonl"))
    seen = {"a"}
    assert runner._persist_isolated_items(store, [{"id": "a"}, {"id": "b"}], seen=seen) == 1
    assert seen == {"a", "b"}


def test_a_failed_whole_run_checkpoint_keeps_the_documents_already_saved(tmp_path, monkeypatch):
    """CodeAnt: the failure handler reset the checkpoint to 0/0 after rows were persisted."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    _pipeline_lock(store, 5)
    monkeypatch.setattr(eval_runners, "run_pipeline_eval", _fake_pipeline(5, raise_after=3))
    out = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert out["state"] == "failed" and "evaluator blew up" in out["error"]
    cp = store.read_checkpoint()
    assert (cp["state"], cp["cursor"], cp["total"]) == ("failed", 3, 5)
    assert (out["cursor"], out["total"], out["ok"]) == (3, 5, 3)
    failed = [e for e in store.events() if e.get("event") == "failed"]
    assert failed and (failed[-1].get("detail") or {}).get("cursor") == 3


def test_a_pipeline_item_carries_usage_by_agent_from_the_real_capture_path_to_items_jsonl(tmp_path, job_data_dir):
    """eval/runners captures the vendored accumulator's per-agent split; the runner's row sink persists it (autoresearch's role cost split)."""
    from mailroom_sandbox.eval import runners as eval_runners
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "run")
    rows = eval_runners.load_manifest()[:1]
    out = eval_runners.run_pipeline_eval(mock=True, rows=rows, row_cb=lambda entry: runner._persist_isolated_items(store, [entry]))
    assert out["n"] == 1
    (item,) = store.load_items()
    by_agent = item["usage_by_agent"]                       # not dropped between usage_capture, the evaluator and the sink
    assert {"sorter"} <= set(by_agent) and any(a.endswith("_specialist") for a in by_agent)
    for slot in by_agent.values():
        assert slot["calls"] >= 1 and slot["prompt_tokens"] > 0 and isinstance(slot["models"], list)
    # the split is the same accumulator the totals come from
    assert sum(s["prompt_tokens"] for s in by_agent.values()) == item["prompt_tokens"] > 0
    assert sum(s["completion_tokens"] for s in by_agent.values()) == item["completion_tokens"]


# --- hotfixes at run start (local runner and the Modal job worker, which calls run_job) ----------

@pytest.mark.parametrize("layer", ["vendor", "scoring"])
def test_run_job_refuses_a_stale_hotfix_at_run_start(tmp_path, monkeypatch, layer):
    """Preflight gated the hotfixes on the deploying machine; the executing one must match."""
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox import vendor_hotfixes as vh

    store = _prepped_store(tmp_path, rows=2)
    if layer == "vendor":
        monkeypatch.setattr(vh, "apply_hotfixes", lambda *a, **k: {"HF-003": "stale"})
    else:
        monkeypatch.setattr(sh, "status", lambda *a, **k: {"SHF-010": "stale"})
    with pytest.raises(RuntimeError, match="hotfix"):
        runner.run_job(store, mock=None)
    assert not store.load_items()  # nothing ran


@pytest.mark.parametrize("key", ["vendor_hotfixes", "scoring_hotfixes"])
def test_run_job_refuses_hotfix_code_other_than_the_locked_set(tmp_path, key):
    """A worker deployed from other hotfix code (older image) never runs a locked job."""
    store = _prepped_store(tmp_path, rows=2)
    lock = json.loads(store.lock_path.read_text(encoding="utf-8"))
    lock[key] = {**lock[key], "module_sha256": "0" * 64}
    store.lock_path.write_text(json.dumps(lock), encoding="utf-8")
    with pytest.raises(RuntimeError, match="hotfix"):
        runner.run_job(store, mock=None)
    assert not store.load_items()


def test_run_job_refuses_to_execute_a_rescore_lock(tmp_path):
    """A paused rescore keeps the source checkpoint. Resume must not call the model."""
    store = _prepped_store(tmp_path, rows=2)
    lock = json.loads(store.lock_path.read_text(encoding="utf-8"))
    lock["lock_kind"] = "rescore.lock"
    lock["rescore"] = {"source_run": "source-run"}
    store.lock_path.write_text(json.dumps(lock), encoding="utf-8")
    store.write_checkpoint(state="paused", cursor=0, total=2)

    with pytest.raises(RuntimeError, match="rescore lock"):
        runner.run_job(store, mock=None)
    assert not store.load_items()
    assert store.read_checkpoint()["state"] == "paused"


def test_run_job_refuses_a_changed_context_fit_before_any_document(tmp_path):
    store = _prepped_store(tmp_path, rows=2)
    lock = json.loads(store.lock_path.read_text(encoding="utf-8"))
    lock["context_fit"]["sha256"] = "0" * 64
    store.lock_path.write_text(json.dumps(lock), encoding="utf-8")
    with pytest.raises(RuntimeError, match="context fit"):
        runner.run_job(store, mock=None)
    assert not store.load_items()


def test_run_job_accepts_a_lock_from_before_the_context_fit_stamp(tmp_path):
    store = _prepped_store(tmp_path, rows=2)
    lock = json.loads(store.lock_path.read_text(encoding="utf-8"))
    lock.pop("context_fit")
    store.lock_path.write_text(json.dumps(lock), encoding="utf-8")
    assert runner.run_job(store, mock=None)["state"] == "done"


def test_run_job_accepts_a_lock_from_before_the_hotfix_layer(tmp_path):
    store = _prepped_store(tmp_path, rows=2)
    lock = json.loads(store.lock_path.read_text(encoding="utf-8"))
    for key in ("vendor_hotfixes", "scoring_hotfixes"):
        lock.pop(key)
    store.lock_path.write_text(json.dumps(lock), encoding="utf-8")
    assert runner.run_job(store, mock=None)["state"] == "done"


def test_persist_isolated_items_keeps_the_execution_window_and_per_call_usage(tmp_path):
    import json

    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.runner import _persist_isolated_items

    store = RunStore(tmp_path / "r")
    row = {"id": "a", "pred": {}, "score": {}, "error": None, "latency_ms": 1000.0, "prompt_tokens": 60_000,
           "completion_tokens": 20, "llm_calls": 2, "call_usage": [[10_000, 10], [50_000, 10]],
           "cached_tokens": 100, "cache_write_tokens": 0, "reported_cost_usd": 0.0184,
           "started_at_ns": 1_700_000_000_000_000_000, "finished_at_ns": 1_700_000_001_000_000_000}
    _persist_isolated_items(store, [row])
    item = json.loads(store.items_path.read_text().splitlines()[0])
    assert item["call_usage"] == [[10_000, 10], [50_000, 10]]
    assert item["cached_tokens"] == 100 and item["cache_write_tokens"] == 0
    assert item["reported_cost_usd"] == pytest.approx(0.0184)
    assert (item["started_at_ns"], item["finished_at_ns"]) == (row["started_at_ns"], row["finished_at_ns"])


@pytest.mark.parametrize("key", ["vendor_hotfixes", "scoring_hotfixes"])
def test_direct_resume_refuses_a_checkpoint_with_unknown_hotfix_basis(tmp_path, key):
    store = _prepped_store(tmp_path, rows=2)
    lock = store.read_lock()
    lock.pop(key)
    store.lock_path.write_text(json.dumps(lock))
    store.write_checkpoint(state="running", cursor=1, total=2)
    with pytest.raises(RuntimeError, match="cannot resume a checkpoint without locked"):
        runner.run_job(store, mock=None)
    assert not store.load_items()


def test_an_isolated_error_row_runs_again_on_resume(monkeypatch):
    """Final review: isolated rows start with pred {}, so a failed row is persisted with a dict pred."""
    from mailroom_sandbox.eval import runners as eval_runners

    calls = []
    real = eval_runners._predict_spec

    def _spy(spec, row, **kwargs):
        calls.append(row["id"])
        return real(spec, row, **kwargs)

    monkeypatch.setattr(eval_runners, "_predict_spec", _spy)
    rows = [{"id": f"d{i}", "doc_text": "x", "expected": "contract"} for i in range(2)]
    failed = {"item_id": "d0", "pred": {}, "score": {}, "error": "ReadTimeout: no response"}
    eval_runners.run_isolated_eval("sorter", rows=rows, mock=True, replay={"d0": failed})
    assert calls == ["d0", "d1"]


def test_a_pipeline_run_without_fail_fast_records_the_failed_document_and_finishes(tmp_path, monkeypatch):
    """job.fail_fast: false and job.max_retries now apply to task: pipeline (they were ignored)."""
    store = _prepped_store(tmp_path, rows=4, job={"mock": True, "concurrency": 1, "max_retries": 1,
                                                  "fail_fast": False})
    lock = store.read_lock()
    store.lock_path.write_text(json.dumps({**lock, "task": "pipeline", "profile": "ollama"}))
    monkeypatch.setattr(runner.eval_runners, "_RETRY_PAUSE_SECONDS", 0)
    calls: list[str] = []

    def doc(row, **_):
        calls.append(row["id"])
        if row["id"] == "d1":
            raise RuntimeError("d1 always fails")
        return {"id": row["id"], "doc_type": "contract", "stage": "archived", "extracted_data": {}, "error": None}

    monkeypatch.setattr(runner.eval_runners, "_run_pipeline_doc", doc)
    out = runner._run_whole_run(store, "pipeline", mock=True, model=None, profile="ollama")
    assert calls == ["d0", "d1", "d1", "d2", "d3"]  # one retry, then the run goes on
    assert out["state"] == "done" and out["errors"] == 1
    items = {i["item_id"]: i for i in store.load_items()}
    assert len(items) == 4 and items["d1"]["error"] == "RuntimeError: d1 always fails"


def test_a_resumed_answer_replaces_the_error_row_and_keeps_its_billed_usage(tmp_path):
    from mailroom_sandbox.job.api_budget import FAILED_USAGE_EVENT, usage_records
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    store.append_item({"item_id": "d0", "ok": True, "error": None, "pred": {}, "prompt_tokens": 50})
    store.append_item({"item_id": "d1", "ok": False, "error": "ReadTimeout", "pred": {}, "prompt_tokens": 70})
    seen, rebilled, failed = {"d0", "d1"}, {"d0", "d1"}, {"d1"}
    written = runner._persist_isolated_items(store, [{"id": "d1", "pred": {}, "score": {}, "prompt_tokens": 90}],
                                             seen=seen, rebilled=rebilled, failed=failed)
    assert written == 1 and failed == set() and "d1" not in rebilled
    items = store.load_items()
    assert [(i["item_id"], i["ok"], i["prompt_tokens"]) for i in items] == [("d0", True, 50), ("d1", True, 90)]
    events = [e["detail"] for e in store.events() if e.get("event") == FAILED_USAGE_EVENT]
    assert events == [{"item_id": "d1", "replaced": True, "prompt_tokens": 70}]
    assert sum(int(r.get("prompt_tokens") or 0) for r in usage_records(store)) == 50 + 90 + 70


def test_replace_item_appends_when_the_item_has_no_row(tmp_path):
    from mailroom_sandbox.job.checkpoint import RunStore

    store = RunStore(tmp_path / "r")
    assert store.replace_item("d0", {"item_id": "d0", "ok": True}) is None
    assert store.replace_item("d0", {"item_id": "d0", "ok": False}) == {"item_id": "d0", "ok": True}
    assert store.load_items() == [{"item_id": "d0", "ok": False}]


def test_a_second_run_in_the_same_process_is_refused_before_it_writes(tmp_path):
    """Runtime settings, the vendored graph and the defect registry are process-wide: one run per process."""
    store = _prepped_store(tmp_path, rows=1, run_id="run-second")
    before = store.read_checkpoint()
    with runner.exclusive_run("run-first"):
        with pytest.raises(RuntimeError, match="'run-first' is executing in this process"):
            runner.run_job(store, mock=None)
    assert store.read_checkpoint() == before and store.load_items() == []
    assert runner.run_job(store, mock=None)["state"] == "done"  # released once the first run ends


@pytest.mark.parametrize("concurrency", [1, 2])
def test_a_per_item_code_defect_stops_scheduling_and_is_never_retried(tmp_path, monkeypatch, concurrency):
    store = _prepped_store(tmp_path, rows=5, job={"mock": True, "max_retries": 2,
                                                 "fail_fast": False, "concurrency": concurrency})
    calls = []

    def broken(task, row, **kwargs):
        calls.append(row["id"])
        raise TypeError("extract() got an unexpected keyword argument 'handoff_context'")

    monkeypatch.setattr(runner, "_predict_row", broken)
    result = runner.run_job(store, mock=None)
    assert result["state"] == "failed"
    assert 1 <= len(calls) <= concurrency and len(calls) == len(set(calls))
    assert "handoff_context" in str(store.read_checkpoint()["last_error"])
