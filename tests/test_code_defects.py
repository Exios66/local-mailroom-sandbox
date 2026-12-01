"""HF-056 and the runners: a code defect fails loudly and stops the run (network-free)."""

from __future__ import annotations

import json

import pytest

from mailroom_sandbox import code_defects
from mailroom_sandbox import vendor_hotfixes as vh

SIGNATURE = TypeError("_SpecialistBase.extract() got an unexpected keyword argument 'handoff_context'")


@pytest.fixture(autouse=True)
def _clean():
    code_defects.reset()
    yield
    code_defects.reset()


@pytest.mark.parametrize("exc", [
    SIGNATURE,
    TypeError("extract() missing 1 required positional argument: 'doc_text'"),
    TypeError("f() takes 2 positional arguments but 3 were given"),
    TypeError("f() got multiple values for argument 'pages'"),
    TypeError("list.append() takes exactly one argument (2 given)"),  # built-ins word it differently
    TypeError("pop expected at most 1 argument, got 3"),
    TypeError("getattr expected at least 2 arguments, got 1"),
    TypeError("list.append() takes no keyword arguments"),
    NameError("name 'handoff' is not defined"),
    ModuleNotFoundError("No module named 'langchain_agents.missing'"),
    NotImplementedError("subclass must implement extract"),
    code_defects.CodeDefect("already wrapped"),
])
def test_code_defects_are_the_exceptions_only_code_can_raise(exc):
    assert code_defects.is_defect(exc)


@pytest.mark.parametrize("exc", [
    TypeError("'NoneType' object is not subscriptable"),  # a malformed answer can do this
    KeyError("claim_number"),
    ValueError("could not convert string to float: 'n/a'"),
    json.JSONDecodeError("Expecting value", "", 0),
    RuntimeError("provider returned 503"),
])
def test_model_and_provider_errors_are_not_code_defects(exc):
    assert not code_defects.is_defect(exc)


def test_hf056_raises_a_recorded_defect_and_answers_everything_else_as_before():
    assert vh.apply_hotfixes()["HF-056"] == "applied"
    from llm.retry import is_transient_error

    try:
        raise SIGNATURE
    except TypeError as exc:
        with pytest.raises(code_defects.CodeDefect, match="handoff_context") as raised:
            is_transient_error(exc)
    assert raised.value.__cause__ is SIGNATURE
    # An outer handler that sees the same defect re-raises it without recording it twice.
    with pytest.raises(code_defects.CodeDefect) as again:
        is_transient_error(raised.value)
    assert again.value is raised.value
    assert len(code_defects.recorded()) == 1 and "TypeError" in code_defects.recorded()[0]
    assert is_transient_error(ValueError("bad answer")) is False
    assert is_transient_error(json.JSONDecodeError("Expecting value", " ", 1)) is True  # HF-054 still applies


def test_a_defect_the_decision_points_swallow_is_still_recorded():
    """``graph.decision_points`` turns any backend exception into ``invalid``; the defect stays recorded."""
    vh.apply_hotfixes()
    from graph import decision_points as dp

    def backend(_inp):
        raise SIGNATURE

    dp.register_decision_point_backend("hf056-test", backend)
    policy = dp.SlotPolicy(slot="post_extract", node="extract", backend="hf056-test", on_failure="fail_safe")
    inp = dp.DecisionInput(slot="post_extract", node="extract", doc_id="DOC-1", doc_type="contract",
                           doc_subclass=None, doc_text="x")
    outcome = dp._consult(policy, inp)
    assert outcome.status == "invalid"
    assert code_defects.recorded() and "handoff_context" in code_defects.recorded()[0]


def _pipeline(monkeypatch, behaviour, ids=("a", "b", "c"), **kw):
    from mailroom_sandbox.eval import runners

    calls: list[str] = []

    def doc(row, **_):
        calls.append(row["id"])
        return behaviour(row)

    monkeypatch.setattr(runners, "_run_pipeline_doc", doc)
    items: list[dict] = []
    rows = [{"id": name, "expected_doc_class": "contract", "text": "x"} for name in ids]
    kwargs = {"profile": "ollama", "rows": rows, "mock": False, "connected": False, "row_cb": items.append,
              "max_retries": 2, "fail_fast": False, "record_failures": True, **kw}
    with pytest.raises(code_defects.CodeDefect, match="handoff_context") as raised:
        runners.run_pipeline_eval(**kwargs)
    return calls, items, raised.value


def test_a_pipeline_defect_is_not_retried_and_no_other_document_starts(monkeypatch):
    def behaviour(row):
        if row["id"] == "a":
            raise SIGNATURE
        return {"stage": "archived", "doc_type": "contract"}

    calls, items, error = _pipeline(monkeypatch, behaviour)
    assert calls == ["a"]  # no retry of the same defect, and b and c never start
    assert [item["error"].split(":")[0] for item in items] == ["TypeError"]
    assert "fix the code before rerunning" in str(error)


def test_a_defect_swallowed_inside_a_document_still_stops_the_run(monkeypatch):
    """The decision-point shape: the document finishes (parked), but the recorded defect stops the run."""
    vh.apply_hotfixes()

    def behaviour(row):
        from llm.retry import is_transient_error

        try:
            raise SIGNATURE
        except TypeError as exc:
            try:
                is_transient_error(exc)
            except Exception:  # noqa: BLE001 — the vendored swallow
                pass
        return {"stage": "review", "doc_type": "contract"}

    calls, _items, _error = _pipeline(monkeypatch, behaviour)
    assert calls == ["a"]
    # On the last document the run still fails, after its item is recorded.
    code_defects.reset()
    calls, items, error = _pipeline(monkeypatch, behaviour, ids=("z",))
    assert calls == ["z"] and len(items) == 1 and getattr(error, "sandbox_recorded", False)


def test_a_concurrent_pipeline_run_stops_starting_documents_after_a_defect(monkeypatch):
    def behaviour(row):
        if row["id"] == "a":
            raise SIGNATURE
        return {"stage": "archived", "doc_type": "contract"}

    calls, _items, _error = _pipeline(monkeypatch, behaviour, ids=tuple("abcdefgh"), concurrency=2)
    assert "a" in calls and len(calls) < 8


def test_an_isolated_defect_aborts_the_run_after_its_row(monkeypatch):
    from mailroom_sandbox.eval import runners

    calls: list[str] = []

    def predict(spec, row, *, mock):
        calls.append(row["id"])
        raise SIGNATURE

    monkeypatch.setattr(runners, "_predict_spec", predict)
    rows = [{"id": str(i), "doc_text": "x", "expected": "contract"} for i in range(3)]
    with pytest.raises(code_defects.CodeDefect, match="isolated eval aborted: code defect TypeError"):
        runners.run_isolated_eval("judge", profile="ollama", rows=rows, mock=False, concurrency=1)
    assert calls == ["0"]


def test_an_isolated_model_error_keeps_the_run_going(monkeypatch):
    from mailroom_sandbox.eval import runners

    calls: list[str] = []

    def predict(spec, row, *, mock):
        calls.append(row["id"])
        if row["id"] == "0":
            raise KeyError("verdict")
        return spec.mock_predict(row), False

    monkeypatch.setattr(runners, "_predict_spec", predict)
    rows = [{"id": str(i), "doc_text": "x", "expected": "contract"} for i in range(3)]
    runners.run_isolated_eval("judge", profile="ollama", rows=rows, mock=False, concurrency=1)
    assert calls == ["0", "1", "2"]


def test_the_vendored_graph_fails_a_signature_defect_loudly_in_a_mock_run(monkeypatch):
    """End to end on the vendored nodes: the rc11 defect no longer becomes a parse error and a park."""
    import importlib
    import inspect
    import pkgutil

    vh.apply_hotfixes()
    import agents
    import langchain_agents.specialist_agents as lc

    from mailroom_sandbox.eval import runners

    def extract(self, *args, **kwargs):
        raise SIGNATURE

    monkeypatch.setattr(lc._SpecialistBase, "extract", extract)
    for found in pkgutil.iter_modules(agents.__path__):
        if found.name.endswith("_specialist"):
            module = importlib.import_module(f"agents.{found.name}")
            for _name, cls in inspect.getmembers(module, inspect.isclass):
                if cls.__module__ == module.__name__ and "extract" in cls.__dict__:
                    monkeypatch.setattr(cls, "extract", extract)
    items: list[dict] = []
    with pytest.raises(code_defects.CodeDefect, match="handoff_context"):
        runners.run_pipeline_eval(mock=True, sample=3, sample_seed=1, connected=False, row_cb=items.append,
                                  fail_fast=False, record_failures=True)
    extracted = [item for item in items if "CodeDefect" in str(item.get("error"))]
    assert len(extracted) == 1 and len(items) < 3  # the defect is named on its document; the next one never starts
