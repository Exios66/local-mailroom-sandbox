"""Core-only extraction: the run-spec switch, its lock hash and its activation (design section 2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mailroom_sandbox import core_fields
from mailroom_sandbox import runtime
from mailroom_sandbox import subclass_extraction as sx
from mailroom_sandbox import subclass_fields as sf
from mailroom_sandbox.job.spec import DatasetSpec, RunSpec, spec_core, spec_hash


def _spec(task="pipeline", **fields):
    job = {"mock": True, **fields.pop("job", {})}
    return RunSpec(run_id="r-core", task=task, dataset=DatasetSpec(local_path="file:///x.jsonl"),
                   engine={"kind": "vllm-local", "modal": None}, job=job, **fields)


@pytest.fixture
def switch_off():
    sx.deactivate()
    yield
    sx.deactivate()


def test_core_fields_only_for_pipeline():
    with pytest.raises(ValidationError, match=r"job\.core_fields narrows pipeline extraction"):
        _spec(task="sorter", job={"core_fields": "v1"})


def test_core_fields_accepts_only_the_committed_versions():
    with pytest.raises(ValidationError):
        _spec(job={"core_fields": "v3"})
    assert _spec(job={"core_fields": "v1"}).job.core_fields == "v1"
    assert _spec(job={"core_fields": "v2"}).job.core_fields == "v2"
    assert _spec().job.core_fields is None


def test_core_fields_refused_with_merger_subclass_fields():
    with pytest.raises(ValidationError, match=r"job\.core_fields.*job\.merger\.subclass_fields"):
        _spec(job={"core_fields": "v1", "merger": {"subclass_fields": True}})
    # A merger block that does not narrow its schema composes.
    assert _spec(job={"core_fields": "v1", "merger": {"gap_retry": False}}).job.core_fields == "v1"


GATE = {"model": "openai/gpt-6-luna-decisions", "questions": "extraction_gate_v1.3.0"}
RESOLVER = {"model": "openai/gpt-6-luna-decisions", "questions": "closed_field_resolver_v1.0.0"}
UNTRACED = {
    "archive_gate": {"decision_slots": {"archive_gate": {"mode": "enforce"}}, "extraction_gate": GATE},
    "field_review": {"decision_slots": {"field_review": {"mode": "enforce"}}},
    "closed_field_resolver": {"decision_slots": {"closed_field_resolver": {"mode": "resolve"}, "resolver": RESOLVER}},
}


@pytest.mark.parametrize("slot", sorted(UNTRACED))
def test_core_fields_refuses_untraced_slots(slot):
    kwargs = UNTRACED[slot]
    assert _spec(**kwargs).job.core_fields is None  # the same block is valid without the switch
    with pytest.raises(ValidationError, match=rf"job\.core_fields.*{slot}"):
        _spec(job={"core_fields": "v1"}, **kwargs)


def test_core_fields_refuses_gate_key_fields():
    slots = {"gate_key_fields": ["vendor"]}
    assert _spec(decision_slots=slots).job.core_fields is None
    with pytest.raises(ValidationError, match=r"job\.core_fields.*gate_key_fields"):
        _spec(job={"core_fields": "v1"}, decision_slots=slots)


def test_core_fields_allows_baseline_slots():
    spec = _spec(job={"core_fields": "v1"},
                 decision_slots={"archive_gate": {"mode": "baseline"}, "sorter_reviewer": {"mode": "baseline"}})
    assert spec.job.core_fields == "v1"


def test_core_fields_hashed_only_when_set():
    plain = spec_core(_spec())["job"]
    assert "core_fields" not in plain and "core_fields_sha256" not in plain
    on = spec_core(_spec(job={"core_fields": "v1"}))["job"]
    assert on["core_fields"] == "v1"
    assert on["core_fields_sha256"] == core_fields.read_core_fields()[1]
    # Everything else in the lock core is unchanged by the switch.
    assert {k: v for k, v in on.items() if k not in ("core_fields", "core_fields_sha256")} == plain
    assert spec_hash(_spec()) != spec_hash(_spec(job={"core_fields": "v1"}))
    # Each version locks its own list's bytes, so a v1 lock and a v2 lock never share a hash.
    v2 = spec_core(_spec(job={"core_fields": "v2"}))["job"]
    assert v2["core_fields_sha256"] == core_fields.read_core_fields(core_fields.list_path("v2"))[1]
    assert v2["core_fields_sha256"] != on["core_fields_sha256"]


def _lock(core_sha):
    return {"profile": "modal-vllm", "task": "pipeline",
            "job": {"subclass_schemas": True, "core_fields": "v1"},
            "spec_core": {"job": {"subclass_fields_sha256": sf.field_lists_sha256(),
                                  "core_fields_sha256": core_sha}}}


def test_activation_refuses_sha_mismatch(monkeypatch, switch_off):
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    with pytest.raises(RuntimeError, match="core field list"):
        with runtime.locked_runtime(_lock("0" * 64), {}):
            runtime.activate("modal-vllm", load_env_file=False)
    assert not sx.active()


def test_stale_core_sha_refuses_before_any_runtime_change(monkeypatch, switch_off):
    """A refused activation must not leave the process with half its settings (taxonomy, reviewer, gate)."""
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    written = []
    monkeypatch.setattr(runtime, "write_runtime_taxonomy", lambda taxonomy: written.append(taxonomy))
    monkeypatch.setattr(runtime, "_register_extraction_gate", lambda backend: written.append(backend))
    with pytest.raises(RuntimeError, match="core field list"):
        with runtime.locked_runtime(_lock("0" * 64), {}):
            runtime.activate("modal-vllm", load_env_file=False)
    assert written == []


def test_activation_passes_the_core_lists(monkeypatch, switch_off):
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    lists, sha = core_fields.read_core_fields()
    with runtime.locked_runtime(_lock(sha), {}):
        runtime.activate("modal-vllm", load_env_file=False)
    assert sx.active() and sx.core_lists() == lists
    # A lock without the switch clears it again, and so does deactivation.
    lock = _lock(sha)
    lock["job"].pop("core_fields")
    with runtime.locked_runtime(lock, {}):
        runtime.activate("modal-vllm", load_env_file=False)
    assert sx.active() and sx.core_lists() is None
    sx.deactivate()
    assert sx.core_lists() is None


# --- HF-064: the core schema on the choice path and the fallback (design section 3) ---------

_META = {"confidence", "reasoning"}
# mailroom-dojo corporate_record/core@v3 plus its family layer on a confident indenture
_INDENTURE = {"entity_name", "jurisdiction", "signatories", "effective_date"}
_INSURANCE_CORE = {"claim_number", "policy_number", "insured_party", "date_of_loss", "claimed_amount", "insurer",
                   "date_filed"}


@pytest.fixture(scope="module")
def schemas():
    runtime.activate(load_env_file=False)
    from langchain_agents import specialist_agents as sa

    return sa.SPECIALIST_SCHEMAS


def _meta(schemas, cls):
    """The trace keys the class schema carries (``reasoning`` only on contract and merger)."""
    return _META & set(schemas[cls]["properties"])


@pytest.fixture(scope="module")
def core_lists_v1():
    return core_fields.read_core_fields()[0]


def _core_on(core_lists_v1, *, note=False):
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False, note=note, core=core_lists_v1)


def _state(cls, sub, confidence=0.99):
    key = "contract_subtype" if cls == "contract" else "doc_subclass"
    return {"doc_id": "d1", "doc_type": cls, key: sub, "classification_confidence": confidence}


def _sent(cls, sub, confidence=0.99):
    """The schema record_choice picked (the one the specialist is sent), or None when it is the class schema."""
    from mailroom_sandbox.job import call_guard

    with call_guard.document() as scope:
        sx.record_choice(_state(cls, sub, confidence))
        pending = sx._PENDING.get()
        return (None if pending is None else pending[1]), pending, dict(scope)


def test_confident_subclass_gets_core_plus_addon(schemas, core_lists_v1, switch_off):
    _core_on(core_lists_v1)
    sent, _, _ = _sent("corporate_record", "indenture", 0.99)
    assert set(sent["properties"]) == _INDENTURE | _meta(schemas, "corporate_record")
    assert set(sent["required"]) <= set(sent["properties"])
    # The class schema the sandbox holds is untouched.
    assert "filing_number" in schemas["corporate_record"]["properties"]


@pytest.mark.parametrize(("sub", "confidence"), [("", 0.99), ("other", 0.99), ("unknown", 0.99),
                                                 ("not_a_subclass", 0.99), (None, 0.99), ("auto", 0.1),
                                                 ("auto", None)])
def test_fallback_gets_class_core(schemas, core_lists_v1, switch_off, sub, confidence):
    _core_on(core_lists_v1)
    sent, pending, _ = _sent("insurance_claim", sub, confidence)
    assert pending is not None and sent is not schemas["insurance_claim"]
    assert set(sent["properties"]) == _INSURANCE_CORE | _meta(schemas, "insurance_claim")


def test_merger_fallback_gets_agreement_date(schemas, core_lists_v1, switch_off):
    _core_on(core_lists_v1)
    base = schemas["merger_agreement"]
    assert "agreement_date" not in base["properties"]  # a sandbox schema extension, not vendored
    for sub, confidence in (("unknown", 0.99), ("all_cash", 0.01)):
        sent, _, _ = _sent("merger_agreement", sub, confidence)
        assert sent["properties"]["agreement_date"]["type"] == ["string", "null"], sub
        assert "agreement_date" in sent["required"]
        assert {"parties", "outside_date"} <= set(sent["properties"])
        assert "intent" not in sent["properties"]


@pytest.mark.parametrize(("cls", "sub", "confidence"), [
    ("contract", "license", 0.99), ("contract", "unknown", 0.99),
    ("merger_agreement", "all_cash", 0.99), ("merger_agreement", "unknown", 0.99),
])
def test_core_schema_keeps_one_clause_track_per_class(schemas, core_lists_v1, switch_off, cls, sub, confidence):
    """contract asks for cuad_clauses and merger_agreement for maud_clauses, never both, on every path."""
    from mailroom_sandbox import schema_extensions as ext

    own, other = {"contract": ("cuad_clauses", "maud_clauses"),
                  "merger_agreement": ("maud_clauses", "cuad_clauses")}[cls]
    assert own in schemas[cls]["properties"], "the class schema must carry its track"
    _core_on(core_lists_v1)
    sent, _, scope = _sent(cls, sub, confidence)
    assert own in sent["properties"]
    assert other not in sent["properties"]
    assert own in scope[ext.REQUESTED_KEY]
    assert other not in scope[ext.REQUESTED_KEY]


def test_requested_record_written_and_cleared(schemas, core_lists_v1, switch_off):
    from mailroom_sandbox import schema_extensions as ext

    _core_on(core_lists_v1)
    sent, _, scope = _sent("insurance_claim", "auto")
    assert scope[ext.REQUESTED_KEY] == sorted(_INSURANCE_CORE)
    assert scope[ext.CORE_KEY] == "v1"
    assert scope[ext.CLASS_KEY] == "insurance_claim"  # the class the request was set up for
    sx.deactivate()
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)  # core off
    _, _, scope = _sent("insurance_claim", "auto")
    assert ext.REQUESTED_KEY not in scope and ext.CORE_KEY not in scope and ext.CLASS_KEY not in scope
    # A non-core set-up in the same scope also clears a stale record.
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    with call_guard.document() as doc:
        sx.record_choice(_state("insurance_claim", "auto"))
        assert ext.CORE_KEY in doc
        sx.deactivate()
        sx.record_choice(_state("insurance_claim", "auto"))
        assert ext.REQUESTED_KEY not in doc and ext.CORE_KEY not in doc and ext.CLASS_KEY not in doc


def test_unlisted_class_sends_base_and_records_it(schemas, core_lists_v1, switch_off):
    from mailroom_sandbox import schema_extensions as ext

    lists = {**core_lists_v1, "classes": {k: v for k, v in core_lists_v1["classes"].items()
                                          if k != "insurance_claim"}}
    _core_on(lists)
    sent, pending, scope = _sent("insurance_claim", "auto")
    assert pending is None  # the class schema object itself is sent
    assert scope[ext.CORE_KEY] == "v1"
    base = schemas["insurance_claim"]["properties"]
    assert scope[ext.REQUESTED_KEY] == sorted(set(base) - _META)


def test_review_drop_lists_every_noncore_field(schemas, core_lists_v1, switch_off):
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        sx.record_choice(_state("insurance_claim", ""))
        class Agent:
            schema = schemas["insurance_claim"]
            doc_id = "d1"

            def _call_structured(self, *args, **kwargs):
                return {}

        agent = Agent()
        agent.schema = schemas["insurance_claim"]
        sx.bind_choice(agent)
        review = dict(scope[sx._REVIEW_KEY])
        listed = sx.review_field_list("\n".join(f"  - {n}: str | None" for n in schemas["insurance_claim"]["properties"]))
    class_fields = set(schemas["insurance_claim"]["properties"]) - _META
    assert set(review["drop"]) == class_fields - _INSURANCE_CORE
    kept = {line.split(":")[0].strip(" -") for line in listed.split("\n")}
    assert kept == _INSURANCE_CORE | _meta(schemas, "insurance_claim")


def test_field_note_fires_on_core_fallback(schemas, core_lists_v1, switch_off):
    _core_on(core_lists_v1, note=True)
    _, pending, _ = _sent("insurance_claim", "other")
    note = pending[3]
    assert note and "Not requested" in note


def test_fields_only_restricts_the_core_schema(schemas, core_lists_v1, switch_off):
    _core_on(core_lists_v1)
    with sx.fields_only(["claim_number", "policy_number"]):
        sent, pending, _ = _sent("insurance_claim", "auto")
    assert set(sent["properties"]) == {"claim_number", "policy_number"} | _meta(schemas, "insurance_claim")
    assert set(pending[2]["properties"]) == _INSURANCE_CORE | _meta(schemas, "insurance_claim")  # the judge reviews the whole core schema


def test_merger_choice_is_noted_only_when_confident(schemas, core_lists_v1, switch_off):
    from mailroom_sandbox import merger_extract

    _core_on(core_lists_v1)
    sx.record_choice(_state("merger_agreement", "all_cash", 0.99))
    choice = merger_extract._CHOICE.get()
    assert (choice.sorter_subclass, choice.schema_subclass) == ("all_cash", "all_cash")
    sx.record_choice(_state("merger_agreement", "all_cash", 0.01))
    choice = merger_extract._CHOICE.get()
    assert (choice.sorter_subclass, choice.schema_subclass) == ("all_cash", None)


def test_core_lists_are_never_mutated(schemas, core_lists_v1, switch_off):
    import copy

    before = copy.deepcopy(core_lists_v1)
    _core_on(core_lists_v1)
    for sub in ("all_cash", "unknown"):
        _sent("merger_agreement", sub)
    assert sx.core_lists() == before


@pytest.mark.parametrize(("cls", "sub", "confidence"), [("corporate_record", "indenture", 0.99),
                                                        ("insurance_claim", "", 0.99),
                                                        ("merger_agreement", "all_cash", 0.99),
                                                        ("merger_agreement", "all_cash", 0.01)])
def test_core_off_is_unchanged(schemas, switch_off, cls, sub, confidence):
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)
    base = schemas[cls]
    expected, reason = sx.choose_schema(cls, sub, confidence, base, sf.load_field_lists(),
                                        low=sx.low_band(cls), guide=False)
    _, pending, _ = _sent(cls, sub, confidence)
    assert pending == (None if expected is base else (base, expected, expected, None))


def test_hf064_is_registered_with_a_pinned_source():
    import graph.build_graph as bg

    from mailroom_sandbox import vendor_hotfixes as vh

    fix = next(f for f in vh.HOTFIXES if f.id == "HF-064")
    assert [f.id for f in vh.HOTFIXES].count("HF-064") == 1
    assert (fix.module, fix.attr) == ("graph.build_graph", "_build_handoff_context")
    assert fix.source_sha256 == vh._source_sha(bg._build_handoff_context)
    for name, sha in fix.also:
        assert sha == vh._source_sha(getattr(bg, name)), name
    status = vh.apply_hotfixes()
    assert status["HF-064"] == "applied" and status["HF-023"] == "applied"
    # Both layers are in the chain once, so the choice is recorded once per extraction.
    assert vh._has_layer(bg._build_handoff_context, "HF-023") and vh._has_layer(bg._build_handoff_context, "HF-064")

    def depth(fn):
        n = 0
        while fn is not None:
            n, fn = n + 1, getattr(fn, "__wrapped__", None)
        return n

    before = depth(bg._build_handoff_context)
    assert vh.apply_hotfixes()["HF-064"] == "applied"  # idempotent: the layer is not doubled
    assert depth(bg._build_handoff_context) == before


def test_a_core_run_sends_the_core_schema_to_the_specialist(monkeypatch, schemas, core_lists_v1, offline_route,
                                                            switch_off):
    import graph.build_graph as bg
    from agents import base as agents_base
    from langchain_agents import base_agent as lc_base

    from mailroom_sandbox import vendor_hotfixes as vh

    assert vh.apply_hotfixes()["HF-023"] == "applied"
    sent: list[dict] = []

    def stub(self, user_message, json_schema, *args, **kwargs):
        sent.append(json_schema)
        return {"confidence": 0.9}

    monkeypatch.setattr(agents_base.BaseAgent, "_call_structured", stub)
    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    _core_on(core_lists_v1)
    handoff = bg._build_handoff_context(_state("insurance_claim", "other"))
    bg._extract_insurance_claims("A short document body for extraction.", [], handoff)
    assert sent and all(set(s["properties"]) == _INSURANCE_CORE | {"confidence"} for s in sent)


def test_core_keeps_schema_guide_descriptions(schemas, core_lists_v1, switch_off):
    """Under job.schema_guide a core field reads as it does in the guided full subclass schema."""
    cls, sub = "merger_agreement", "all_cash"
    base = schemas[cls]
    lists = sf.load_field_lists()
    full, reason = sx.choose_schema(cls, sub, 0.99, base, lists, low=sx.low_band(cls), guide=True)
    assert reason == "subclass"
    guided = {"outside_date", "per_share_cash_amount", "target_termination_fee", "agreement_date"}
    # The guide text really differs from the class schema's own for the retained fields (else the test is vacuous).
    retained = guided - {"agreement_date"}
    assert all(full["properties"][n]["description"] != base["properties"][n].get("description") for n in retained)
    sx.activate(lists, sha256=sf.field_lists_sha256(), guide=[cls], core=core_lists_v1)
    sent, _, _ = _sent(cls, sub)
    for name in guided:
        assert sent["properties"][name].get("description") == full["properties"][name].get("description"), name
    # Guide off: the retained descriptions are the class schema's own.
    sx.activate(lists, sha256=sf.field_lists_sha256(), guide=False, core=core_lists_v1)
    sent, _, _ = _sent(cls, sub)
    assert all(sent["properties"][n].get("description") == base["properties"][n].get("description") for n in retained)
    # A fallback keeps the class schema's text, as the guided non-core fallback does.
    sx.activate(lists, sha256=sf.field_lists_sha256(), guide=[cls], core=core_lists_v1)
    sent, _, _ = _sent(cls, sub, 0.1)
    assert all(sent["properties"][n].get("description") == base["properties"][n].get("description") for n in retained)


# --- HF-064: the corporate composer, the merger retry and every other path (design section 3) ---

_TRACK = {"contract": {"cuad_clauses"}, "merger_agreement": {"maud_clauses"}}
_TEXT = "Example Holdings Inc. A short document body for extraction, with nothing else in it. " * 4


def _reply(schema):
    """A schema-valid empty answer: arrays empty, confidence 0.5, everything else null."""
    out = {}
    for name, spec in (schema.get("properties") or {}).items():
        kind = spec.get("type")
        if name == "confidence":
            out[name] = 0.5
        elif "array" in (kind if isinstance(kind, list) else [kind]):
            out[name] = []
        else:
            out[name] = None
    return out


@pytest.fixture
def offline_route(monkeypatch):
    """A route on which every specialist constructs without an API key; no call leaves the process (stubbed)."""
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    runtime.activate("modal-vllm", load_env_file=False)


@pytest.fixture
def recorder(monkeypatch, offline_route):
    """Every structured call of either specialist family, with the document's requested record at call time."""
    from agents import base as native_base
    from langchain_agents import base_agent as lc_base

    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-064"] == "applied"
    calls: list[dict] = []

    def stub(self, user_message, json_schema=None, *args, **kwargs):
        scope = call_guard.scope()
        requested = None if scope is None else scope.get(ext.REQUESTED_KEY)
        calls.append({"agent": type(self).__name__, "message": str(user_message), "schema": json_schema,
                      "props": set((json_schema or {}).get("properties") or {}),
                      "requested": None if requested is None else set(requested)})
        return _reply(json_schema or {})

    monkeypatch.setattr(native_base.BaseAgent, "_call_structured", stub)
    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    return calls


def _definitions_switch(monkeypatch, value):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for",
                        lambda state: {**original(state), "specialist_field_definitions": value})


def _corporate_result(route, state):
    """Set the extraction up as extract_node does, then run the corporate composer (HF-020/HF-021)."""
    import graph.build_graph as bg
    from agents.corporate_records_specialist import CorporateRecordsSpecialist as Native
    from langchain_agents.specialist_agents import CorporateRecordsSpecialist as LangChain

    handoff = bg._build_handoff_context(state)
    agent = object.__new__(Native if route == "native" else LangChain)
    agent._configured_max_input_chars = lambda: 5000
    agent.truncate_input = lambda text: text
    agent._last_usage = None
    if route == "native":
        return agent.extract(_TEXT, handoff_context=handoff)
    agent.handoff_context = handoff
    return agent.extract(_TEXT)


def _corporate_request(route, state, recorder):
    """The composer's calls (recorded by ``recorder``) for one extraction, which must parse."""
    start = len(recorder)
    result = _corporate_result(route, state)
    assert not result.get("_parse_error"), result
    return recorder[start:]


@pytest.mark.parametrize("route", ["native", "langchain"])
@pytest.mark.parametrize(("sub", "confidence", "expected"), [
    ("indenture", 0.99, {"effective_date", "entity_name", "jurisdiction", "signatories"}),  # a family member
    ("indenture", 0.1, {"entity_name"}),
    ("subsidiary_list", 0.99, {"entity_name"}),
    ("subsidiary_list", 0.1, {"entity_name"}),
    ("other", 0.99, {"entity_name"}),
])
def test_corporate_composer_request_is_core(schemas, core_lists_v1, switch_off, recorder, route, sub, confidence,
                                            expected):
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        calls = _corporate_request(route, _state("corporate_record", sub, confidence), recorder)
        review = dict(sx._review() or {})
    assert calls
    for call in calls:
        # Only the requested fields (and the trace keys): no other registry field, no empty-only slot beyond them.
        assert call["props"] - _META == expected
        # The requested record is exactly what the composer sent (ruling 3).
        assert set(scope[ext.REQUESTED_KEY]) == call["props"] - _META
        assert call["schema"]["title"].endswith(f"_{sub}")
        assert set(call["schema"]["required"]) <= call["props"]
    assert scope[ext.CORE_KEY] == "v1"
    # The judge's review drops every non-core field the class schema carries.
    assert {"intent", "keywords", "subject_matter", "record_type", "filing_number"} <= set(review["drop"])


@pytest.mark.parametrize("route", ["native", "langchain"])
@pytest.mark.parametrize("definitions", [True, False])
def test_corporate_core_fields_have_descriptions(monkeypatch, schemas, core_lists_v1, switch_off, recorder, route,
                                                 definitions):
    """A core run's corporate request reads, per field, exactly as a full run's (no arm confound)."""
    from mailroom_sandbox.job import call_guard

    _definitions_switch(monkeypatch, definitions)
    state = _state("corporate_record", "indenture", 0.99)
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)  # core off: the full run
    with call_guard.document():
        full = _corporate_request(route, state, recorder)[0]["schema"]["properties"]
    _core_on(core_lists_v1)
    with call_guard.document():
        core = _corporate_request(route, state, recorder)[0]["schema"]["properties"]
    assert set(core) - _META == _INDENTURE
    for name, spec in core.items():
        assert spec == full[name], name
        if definitions:
            assert spec.get("description"), name
    if definitions:
        assert core["signatories"]["description"].startswith("People who sign the record")  # a family field


def test_core_restrict_is_a_no_op_without_core(schemas, switch_off):
    schema = schemas["merger_agreement"]
    assert sx.core_restrict(schema, "merger_agreement") is schema  # nothing activated
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)
    assert sx.core_restrict(schema, "merger_agreement") is schema  # subclass schemas on, core off


def _merger_retry(fields, questions):
    from mailroom_sandbox import merger_extract, merger_tables
    from mailroom_sandbox.job import call_guard

    merger_tables._ensure_dojo()
    from _merger_fixture import FIXTURE, HANDOFF
    from agents.merger_agreement_specialist import MergerAgreementSpecialist

    with call_guard.document():
        sx.record_choice(_state("merger_agreement", "all_cash"))
        agent = MergerAgreementSpecialist(handoff_context=HANDOFF)
        marks = {"retry_chars": 0}
        merger_extract._retry(agent, {}, FIXTURE, "all_cash", questions, fields, marks)
    return marks


def test_merger_retry_is_core(schemas, core_lists_v1, switch_off, recorder):
    fields, questions = ["exchange_ratio", "outside_date"], ["No-Shop"]
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)  # core off
    marks = _merger_retry(fields, questions)
    full = recorder[-1]
    assert full["props"] - _META == {"exchange_ratio", "outside_date", "maud_clauses"}  # both located in the fixture
    assert marks["targets"]["fields"] == fields
    _core_on(core_lists_v1)
    marks = _merger_retry(fields, questions)
    core = recorder[-1]
    assert len(recorder) == 2
    assert core["props"] - _META == {"outside_date", "maud_clauses"}
    assert core["schema"]["properties"]["maud_clauses"] == full["schema"]["properties"]["maud_clauses"]  # MAUD unchanged
    assert core["schema"]["properties"]["outside_date"] == full["schema"]["properties"]["outside_date"]
    assert "exchange_ratio" not in core["message"] and "`outside_date`" in core["message"]
    assert marks["targets"]["fields"] == ["outside_date"]


def test_merger_retry_with_only_noncore_fields_makes_no_call(schemas, core_lists_v1, switch_off, recorder):
    _core_on(core_lists_v1)
    marks = _merger_retry(["exchange_ratio", "governing_law"], [])
    assert not recorder
    assert marks["targets"]["fields"] == []


@pytest.mark.parametrize(("sub", "confidence"), [("license", 0.99), ("unknown", 0.99), ("license", 0.01)])
def test_clause_tracks_unchanged(schemas, core_lists_v1, switch_off, recorder, sub, confidence):
    """A core contract still asks for cuad_clauses; merger group reads still send maud_clauses alone."""
    import graph.build_graph as bg

    from mailroom_sandbox import merger_reads, merger_tables
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    with call_guard.document():
        bg._extract_contracts(_TEXT, [], bg._build_handoff_context(_state("contract", sub, confidence)))
    assert recorder and all("cuad_clauses" in c["props"] and "maud_clauses" not in c["props"] for c in recorder)
    merger_tables._ensure_dojo()
    from _merger_fixture import FIXTURE

    del recorder[:]
    # HF-030 runs its extra reads only beside job.merger.subclass_fields, which the run spec refuses next to
    # job.core_fields; switched on here directly, so the reads' schemas are checked all the same.
    merger_reads.activate({"subclass_fields": True, "question_groups": True, "gap_retry": False, "groups": 3})
    try:
        with call_guard.document():
            bg._extract_merger_agreement(FIXTURE, [], bg._build_handoff_context(_state("merger_agreement", "all_cash")))
    finally:
        merger_reads.activate(None)
    groups = [c for c in recorder if c["props"] == {"maud_clauses"}]
    assert len(groups) == 3
    assert "maud_clauses" in recorder[0]["props"] and "cuad_clauses" not in recorder[0]["props"]


def _paths(bg, monkeypatch):
    """(name, class, subclass, classification confidence, run) for every extraction path design section 3 lists."""
    from mailroom_sandbox import correcting_judge, merger_reads, merger_tables

    merger_tables._ensure_dojo()
    from _merger_fixture import FIXTURE
    from langchain_agents.specialist_agents import ContractsSpecialist

    def extract(cls, sub, confidence, text=_TEXT):
        return lambda: bg.extract_node({**_state(cls, sub, confidence), "doc_text": text})

    def chunked():
        handoff = bg._build_handoff_context(_state("contract", "license"))
        agent = bg._instantiate_specialist(ContractsSpecialist, handoff)
        agent.extract_chunked(_TEXT * 4, chunk_chars=200, overlap_chars=0)

    def corporate(route, confidence):
        return lambda: _corporate_request(route, _state("corporate_record", "indenture", confidence), [])

    def merger(confidence):
        def run():
            # The spec refuses subclass_fields beside core_fields, and HF-030 reads nothing without it:
            # switched on directly, so a future change that lets the reads run is already covered.
            merger_reads.activate({"subclass_fields": True, "question_groups": True, "gap_retry": True, "groups": 3})
            try:
                bg.extract_node({**_state("merger_agreement", "all_cash", confidence), "doc_text": FIXTURE})
            finally:
                merger_reads.activate(None)
        return run

    def retry(cls, sub, confidence):
        return lambda: bg.retry_extract_node({**_state(cls, sub, confidence), "doc_text": _TEXT,
                                              "extraction_attempts": 1, "extracted_data": {"claim_number": "1"}})

    def field_retry(cls, sub, names, reads=None):
        """HF-027: a correct-mode judge orders a re-read of ``names``."""
        def run():
            with monkeypatch.context() as patch:
                patch.setattr(correcting_judge, "correcting", lambda: True)
                patch.setattr(correcting_judge, "last_ruling",
                              lambda: {"ruling": "retry_fields", "retry_fields": list(names)})
                merger_reads.activate(reads)
                try:
                    bg.retry_extract_node({**_state(cls, sub), "doc_text": FIXTURE if reads else _TEXT,
                                           "extraction_attempts": 1, "extracted_data": {"claim_number": "1"}})
                finally:
                    merger_reads.activate(None)
        return run

    return [
        ("choice", "contract", "license", 0.99, extract("contract", "license", 0.99)),
        ("choice_merger", "merger_agreement", "all_cash", 0.99, extract("merger_agreement", "all_cash", 0.99)),
        ("fallback_other", "insurance_claim", "other", 0.99, extract("insurance_claim", "other", 0.99)),
        ("fallback_low", "correspondence", "email", 0.01, extract("correspondence", "email", 0.01)),
        ("fallback_merger", "merger_agreement", "all_cash", 0.01, extract("merger_agreement", "all_cash", 0.01)),
        ("chunked", "contract", "license", 0.99, chunked),
        ("composer_native", "corporate_record", "indenture", 0.99, corporate("native", 0.99)),
        ("composer_langchain", "corporate_record", "indenture", 0.99, corporate("langchain", 0.99)),
        ("composer_fallback", "corporate_record", "indenture", 0.1, corporate("langchain", 0.1)),
        ("composer_graph", "corporate_record", "indenture", 0.99, extract("corporate_record", "indenture", 0.99)),
        ("merger_gap_retry", "merger_agreement", "all_cash", 0.99, merger(0.99)),
        ("merger_gap_retry_fallback", "merger_agreement", "all_cash", 0.01, merger(0.01)),
        ("retry_extract", "contract", "unknown", 0.99, retry("contract", "unknown", 0.99)),
        ("retry_extract_merger", "merger_agreement", "all_cash", 0.99, retry("merger_agreement", "all_cash", 0.99)),
        ("field_retry", "insurance_claim", "auto", 0.99, field_retry("insurance_claim", "auto", ["claim_number", "intent"])),
        # The per-question MAUD retry (question groups on, a ruling naming maud_clauses) beside a field-only read.
        ("merger_question_retry", "merger_agreement", "all_cash", 0.99,
         field_retry("merger_agreement", "all_cash", ["maud_clauses", "outside_date", "governing_law"],
                     {"question_groups": True, "groups": 3})),
    ]


def _quiet_graph(bg, monkeypatch):
    """The graph nodes' side effects that need a stored run (matter records, audit, the gate) are stubbed."""
    monkeypatch.setattr(bg, "_detect_conflict", lambda *a: (False, []))
    monkeypatch.setattr(bg, "_review_extraction", lambda *a: None)
    monkeypatch.setattr(bg, "_emit_stage_audit", lambda *a, **kw: None)


def test_every_path_sends_only_core(monkeypatch, schemas, core_lists_v1, switch_off, recorder):
    """No core-run specialist call carries a field outside the document's requested record and clause track,
    and the requested record itself holds only the class core and the subclass add-on."""
    import graph.build_graph as bg

    from mailroom_sandbox.job import call_guard

    _quiet_graph(bg, monkeypatch)
    _core_on(core_lists_v1)
    seen = {}
    for name, cls, sub, confidence, run in _paths(bg, monkeypatch):
        start = len(recorder)
        with call_guard.document():
            run()
        calls = recorder[start:]
        assert calls, f"{name}: no specialist call was made"
        seen[name] = len(calls)
        # The fixtures' confidences sit far either side of every class's low band (0.99 against 0.01 or 0.1), so
        # the ceiling follows the required outcome: a fallback gets no add-on and keeps every class-core field.
        ceiling = set(core_fields.core_field_names(core_lists_v1, cls, sub, confident=confidence >= 0.5)) | _TRACK.get(cls, set())
        for call in calls:
            assert call["requested"] is not None, f"{name}: no requested record at call time"
            assert call["requested"] <= ceiling, (name, call["requested"] - ceiling)
            allowed = call["requested"] | _META | _TRACK.get(cls, set())
            assert call["props"] <= allowed, (name, call["props"] - allowed)
    # The multi-window read, the field retry and the merger reads really made their own calls.
    assert seen["chunked"] >= 2 and seen["merger_question_retry"] >= 2
    by_path = {}
    start = 0
    for name, count in seen.items():
        by_path[name], start = recorder[start:start + count], start + count
    for name in ("merger_gap_retry", "merger_gap_retry_fallback"):  # main read, three group reads, one gap retry
        groups = [c for c in by_path[name] if c["props"] == {"maud_clauses"}]
        gap = [c for c in by_path[name][1:] if c["props"] != {"maud_clauses"}]
        assert len(groups) == 3 and len(gap) == 1, name
        assert "outside_date" in gap[0]["props"] and "governing_law" not in gap[0]["props"], name
    assert all(c["props"] - _META == {"claim_number"} for c in by_path["field_retry"])
    assert {frozenset(c["props"] - _META) for c in by_path["merger_question_retry"]} == {
        frozenset({"maud_clauses", "outside_date"}), frozenset({"maud_clauses"})}


def test_core_restrict_without_a_record_uses_the_class_core(schemas, core_lists_v1, switch_off):
    """No set-up record (no document scope): a listed class gets its class core and clause track, never the full
    schema; a class the core list does not carry is left as it is."""
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    base = schemas["merger_agreement"]
    out = sx.core_restrict(base, "merger_agreement")
    assert set(out["properties"]) == ({"outside_date", "parties", "per_share_cash_amount", "target_termination_fee",
                                       "maud_clauses"} | _meta(schemas, "merger_agreement"))
    assert "exchange_ratio" in base["properties"]  # never mutated
    lists = {**core_lists_v1, "classes": {k: v for k, v in core_lists_v1["classes"].items() if k != "merger_agreement"}}
    _core_on(lists)
    assert sx.core_restrict(base, "merger_agreement") is base
    with call_guard.document() as scope:  # unlisted: the whole request, and with record=True the record says so
        scope[ext.REQUESTED_KEY] = ["outside_date"]
        assert sx.core_restrict(base, "merger_agreement") is base
        assert sx.core_restrict(base, "merger_agreement", record=True) is base
        assert scope[ext.REQUESTED_KEY] == sorted(set(base["properties"]) - _META)
    # With a record, the record decides; record=True rewrites it to what the restricted schema carries.
    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        scope[ext.REQUESTED_KEY] = ["outside_date", "agreement_date"]
        out = sx.core_restrict(base, "merger_agreement", record=True)
        assert set(out["properties"]) == {"outside_date"} | _meta(schemas, "merger_agreement")
        assert scope[ext.REQUESTED_KEY] == ["outside_date"] and scope[ext.CORE_KEY] == "v1"


@pytest.mark.parametrize("route", ["native", "langchain"])
@pytest.mark.parametrize(("extra", "accepted"), [
    ({"guarantors": ["Example Guarantor LLC"]}, True),   # a registry field the core request left out
    ({"guarantors": "not a list"}, False),               # ... broken as the full request would reject it
    ({"not_a_field": "x"}, False),                       # in neither request
    ({"jurisdiction": 5}, False),                        # a requested field broken
])
def test_core_corporate_reply_with_unrequested_key_is_accepted(monkeypatch, schemas, core_lists_v1, switch_off,
                                                                offline_route, route, extra, accepted):
    """A reply carrying a key the core request left out (the subclass guidance block still names it) is
    accepted or rejected exactly as the full run treats the same key; the requested fields decide."""
    from agents import base as native_base
    from langchain_agents import base_agent as lc_base

    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-020"] == "applied"

    def stub(self, user_message, json_schema=None, *args, **kwargs):
        return {**_reply(json_schema), "jurisdiction": "Example State", **extra}

    monkeypatch.setattr(native_base.BaseAgent, "_call_structured", stub)
    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    state = _state("corporate_record", "indenture", 0.99)
    outcomes = {}
    for arm in ("full", "core"):
        if arm == "core":
            _core_on(core_lists_v1)
        else:
            sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)
        with call_guard.document():
            outcomes[arm] = _corporate_result(route, state)
    assert bool(outcomes["full"].get("_parse_error")) is (not accepted)
    assert bool(outcomes["core"].get("_parse_error")) is (not accepted)
    if accepted:
        assert outcomes["core"]["jurisdiction"] == outcomes["full"]["jurisdiction"] == "Example State"


@pytest.mark.parametrize("route", ["native", "langchain"])
@pytest.mark.parametrize(("only", "accepted"), [({"trustee"}, False), ({"trustee", "guarantors"}, True)])
def test_core_corporate_fields_only_reply_matches_the_full_arm(monkeypatch, schemas, core_lists_v1, switch_off,
                                                               offline_route, route, only, accepted):
    """Under a field-only retry the drop follows the requests each arm actually sends: a reply with ``guarantors``
    is rejected in both arms when neither retry asks for it, and accepted in both when the full retry does."""
    from agents import base as native_base
    from langchain_agents import base_agent as lc_base

    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-020"] == "applied"

    def stub(self, user_message, json_schema=None, *args, **kwargs):
        return {**_reply(json_schema), "trustee": "Example Trust Company", "guarantors": ["Example Guarantor LLC"]}

    monkeypatch.setattr(native_base.BaseAgent, "_call_structured", stub)
    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    state = _state("corporate_record", "indenture", 0.99)
    outcomes = {}
    for arm in ("full", "core"):
        if arm == "core":
            _core_on(core_lists_v1)
        else:
            sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)
        with call_guard.document(), sx.fields_only(only):
            outcomes[arm] = _corporate_result(route, state)
    assert bool(outcomes["full"].get("_parse_error")) is (not accepted)
    assert bool(outcomes["core"].get("_parse_error")) is (not accepted)


def test_runner_copies_requested_record(monkeypatch):
    """The stored result carries the record from the document's last extraction set-up, no key otherwise."""
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.eval import runners
    from mailroom_sandbox.job import call_guard

    def fake(row, **_):
        scope = call_guard.scope()
        if row["id"] == "core":
            scope[ext.REQUESTED_KEY] = ["old_field"]  # an earlier set-up of a re-extraction
            scope[ext.REQUESTED_KEY] = ["amount", "claim_number"]
            scope[ext.CORE_KEY] = "v1"
            scope[ext.CLASS_KEY] = "insurance_claim"
            scope[ext.REPLIED_KEY] = ["claim_number", "confidence"]
        return {"id": row["id"], "stage": "archived"}

    monkeypatch.setattr(runners, "_run_pipeline_doc_once", fake)
    core = runners._run_pipeline_doc({"id": "core"})
    assert core[ext.REQUESTED_KEY] == ["amount", "claim_number"]
    assert core[ext.CORE_KEY] == "v1"
    assert core[ext.CLASS_KEY] == "insurance_claim"
    assert core[ext.REPLIED_KEY] == ["claim_number", "confidence"]  # the specialist's own reply keys
    plain = runners._run_pipeline_doc({"id": "plain"})
    assert ext.REQUESTED_KEY not in plain and ext.CORE_KEY not in plain and ext.CLASS_KEY not in plain
    assert ext.REPLIED_KEY not in plain


def test_the_step1_spec_differs_from_its_dev_base_in_the_core_switch_note_reviewer_and_labels():
    """config/runs/core-only-step1-dev.yaml is live-dev-rc17 with core_fields v2, the field note, the rc.19
    labels the production slices use, the production slices' evidence check and governor settings, and the
    owner's smoke-test reviewer (the OpenAI Decisions model on luna's newest calibrated set at its calibrated
    cutoffs), and capped; every chat node stays qwen3.7-flash."""
    import json

    import yaml

    from mailroom_sandbox.paths import repo_root

    def load(name):
        with open(name, encoding="utf-8") as fh:
            return RunSpec.model_validate(yaml.safe_load(fh))

    step1 = load("config/runs/core-only-step1-dev.yaml")
    base = load("config/runs/verification/live-dev-rc17.yaml")
    assert step1.job.core_fields == "v2" and step1.job.subclass_field_note is True
    assert step1.job.max_wall_seconds and step1.job.api_cost_cap_usd  # the caps a paid run needs
    assert step1.extraction_gate is None and step1.decision_slots is None  # nothing a core run refuses
    a, b = spec_core(step1), spec_core(base)
    for core in (a, b):
        core.pop("trace", None)  # tags only
    assert a["job"].pop("core_fields") == "v2"
    assert a["job"].pop("core_fields_sha256") == core_fields.read_core_fields(core_fields.list_path("v2"))[1]
    assert a["job"].pop("subclass_field_note") is True
    # The production slices' runtime settings, which the rc.17 base predates (owner's pre-run check, 2026-12-09).
    prod = spec_core(load("config/runs/production/slice-0100.yaml"))["job"]
    assert a["job"].pop("evidence_check") is True and prod["evidence_check"] is True
    b["job"].pop("evidence_check", None)
    for key in ("sorter_ceiling", "spend_usd"):
        assert a["job"]["governor"].pop(key) == prod["governor"][key] is not None
        assert b["job"]["governor"].pop(key, None) is None
    assert a["dataset"].pop("staged_overlay")["version"] == "9.3.1-rc.19"
    assert b["dataset"].pop("staged_overlay")["version"] == "9.3.1-rc.17"
    luna, jev = a.pop("reviewer"), b.pop("reviewer")
    assert (luna["backend"], luna["model"], luna["questions"]) == (
        "decisions", "openai/gpt-6-luna-decisions", "reviewer_decisions_v3.1.0")
    assert jev["model"] == "typesafe/jev-1.14"
    calibrated = json.loads((repo_root() / "reports/reviewer-calibration/"
                             "reviewer-calibration-luna-decisions-v3.1.0-train-half.json").read_text())
    assert luna["classes"] == {c: e["cutoff"] for c, e in calibrated["classes"].items()}
    assert step1.engine.model == "qwen/qwen3.7-flash"
    assert {r.model for r in step1.agent_routes.values()} == {"qwen/qwen3.7-flash"}
    assert a == b


@pytest.mark.parametrize(("doc_type", "sub", "confidence", "left_out", "kept"), [
    ("contract", "license", 0.99, {"document_name"}, {"parties", "agreement_date", "signatories"}),
    ("contract", "unknown", 0.99, {"document_name"}, {"parties", "agreement_date", "signatories"}),
    ("merger_agreement", "all_stock", 0.99, {"per_share_cash_amount"}, {"parties", "outside_date"}),
    ("merger_agreement", "all_stock", 0.1, set(), {"parties", "outside_date", "per_share_cash_amount"}),
    ("merger_agreement", "all_cash", 0.99, set(), {"parties", "outside_date", "per_share_cash_amount"}),
])
def test_scoring_follows_the_live_request_of_the_dojo_aligned_list(doc_type, sub, confidence, left_out, kept):
    """End to end on the committed v2 list: what record_choice sends is what SHF-035 scores, under the v2 marker. A field the core run
    did not ask for (contract document_name; per_share_cash_amount on a confident all_stock) leaves both
    sides as not_requested, never a miss or a back-filled hit; a fallback keeps the whole class core."""
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.job import call_guard

    runtime.activate(load_env_file=False)
    lists = core_fields.read_core_fields(core_fields.list_path("v2"))[0]
    key = "contract_subtype" if doc_type == "contract" else "doc_subclass"
    state = {"doc_id": "d1", "doc_type": doc_type, key: sub, "classification_confidence": confidence}
    sx.deactivate()
    try:
        sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False, core=lists)
        with call_guard.document() as scope:
            sx.record_choice(state)
            record, marker, record_class = (scope.get(ext.REQUESTED_KEY), scope.get(ext.CORE_KEY),
                                            scope.get(ext.CLASS_KEY))
    finally:
        sx.deactivate()
    assert marker == "v2" and not (left_out & set(record)) and kept <= set(record)
    truth = {name: "Synthetic value" for name in left_out | kept}
    expected, predicted, notes = sh.score_requested_fields(doc_type, truth, dict(truth), record, marker, record_class)
    assert set(notes) == left_out and all(notes[n] == sh.NOT_REQUESTED for n in left_out)
    assert not (left_out & set(predicted)) and kept <= set(predicted) and kept <= set(expected)


@pytest.mark.parametrize("route", ["native", "langchain"])
@pytest.mark.parametrize(("sub", "confidence"), [("indenture", 0.99), ("other", 0.99), ("indenture", 0.1)])
def test_core_corporate_specialist_gets_the_field_note(monkeypatch, schemas, core_lists_v1, switch_off, offline_route,
                                                       route, sub, confidence):
    """Regression: the corporate composer (HF-020/HF-021) builds its own request, so bind_choice returned before
    the field note; its prompt and subclass guidance still name record_type, filing_number, intent, keywords and
    subject_matter, which a core run never asks for. With the note on, the corporate specialist gets it too."""
    from agents.corporate_records_specialist import CorporateRecordsSpecialist as Native
    from langchain_agents.specialist_agents import CorporateRecordsSpecialist as LangChain

    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-064"] == "applied"
    cls = Native if route == "native" else LangChain
    name = "augmented_system_prompt" if callable(getattr(cls, "augmented_system_prompt", None)) else "system_prompt"
    monkeypatch.setattr(cls, name, lambda self, *a, **k: "PROMPT")
    if name == "system_prompt":
        # The native family's sent system prompt is system_prompt_with_skills (the note ends it in a core run).
        monkeypatch.setattr(cls, "_skill_appendix", lambda self: "")
        name = "system_prompt_with_skills"
    _core_on(core_lists_v1, note=True)
    with call_guard.document():
        sx.record_choice(_state("corporate_record", sub, confidence))
        agent = object.__new__(cls)
        sx.bind_choice(agent)
        prompt = getattr(agent, name)()
    assert prompt.startswith("PROMPT\n\nSUBCLASS FIELDS")
    for dropped in ("record_type", "filing_number", "intent", "keywords", "subject_matter"):
        assert f"`{dropped}`" in prompt.split("Not requested", 1)[1].split("\n", 1)[0]
    # Note off: the corporate prompt is unchanged, as before.
    _core_on(core_lists_v1)
    with call_guard.document():
        sx.record_choice(_state("corporate_record", sub, confidence))
        agent = object.__new__(cls)
        sx.bind_choice(agent)
        assert getattr(agent, name)() == "PROMPT"


def test_the_step1_arm_a_spec_differs_from_arm_b_only_in_the_core_switch(tmp_path):
    """config/runs/core-only-step1-dev-arm-a.yaml is the full-schema control: arm B's spec without job.core_fields
    and with the note off, so the core pair report finds no locked setting differing outside the core switch."""
    import yaml

    from mailroom_sandbox.job.pair_report import spec_mismatch

    def core(name):
        with open(f"config/runs/{name}.yaml", encoding="utf-8") as fh:
            return spec_core(RunSpec.model_validate(yaml.safe_load(fh)))

    a, b = core("core-only-step1-dev-arm-a"), core("core-only-step1-dev")
    assert "core_fields" not in a["job"] and a["job"].get("subclass_field_note") in (None, False)
    assert b["job"]["core_fields"] == "v2" and b["job"]["subclass_field_note"] is True
    assert a["reviewer"] == b["reviewer"] and a["engine"] == b["engine"] and a["prompt"] == b["prompt"]
    import json

    for name, spec in (("a", a), ("b", b)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "spec.lock.json").write_text(json.dumps({"spec_core": spec}))
    assert spec_mismatch(tmp_path / "a", tmp_path / "b") == []


@pytest.mark.parametrize("arm", ["", "-arm-a"])
def test_a_smoke10_spec_is_its_step1_spec_with_only_the_draw_size_and_caps_changed(arm):
    """Regression guard for the 10-document smoke specs (#618): each is its step-1 spec with 2 documents per
    class, smaller caps and its own tags, so a pass says something about step 1's exact settings
    (reviewer, cutoffs, runtime settings, core switch). Any other drift fails here."""
    import yaml

    def core(name):
        with open(f"config/runs/{name}{arm}.yaml", encoding="utf-8") as fh:
            return spec_core(RunSpec.model_validate(yaml.safe_load(fh)))

    smoke, step1 = core("core-only-smoke10-dev"), core("core-only-step1-dev")
    buckets = smoke["dataset"].pop("strata")["buckets"]
    assert [b["count"] for b in buckets] == [2] * 5
    assert [b["doc_class"] for b in buckets] == [b["doc_class"] for b in step1["dataset"].pop("strata")["buckets"]]
    assert (smoke["job"].pop("max_wall_seconds"), smoke["job"].pop("api_cost_cap_usd")) == (1800, 1)
    for key in ("max_wall_seconds", "api_cost_cap_usd"):
        step1["job"].pop(key)
    assert "smoke10" in smoke.pop("trace")["tags"]
    step1.pop("trace")
    assert smoke == step1


def test_the_luna_350_calibration_pairs_with_jev_350_on_the_same_documents_and_handoff():
    """The luna 3.5.0 calibration (#618), which decides whether the core-run specs move off luna 3.1.0, must
    read the same documents, labels, question set and sorter handoff as the jev-1.14 3.5.0 calibration, so
    the two models pair document for document. Only the model, the cap, the run id and the tags differ."""
    import yaml

    def core(name):
        with open(f"config/runs/{name}.yaml", encoding="utf-8") as fh:
            return spec_core(RunSpec.model_validate(yaml.safe_load(fh)))

    luna, jev = core("reviewer-calibration-luna-decisions-v3.5.0"), core("reviewer-calibration-jev-1.14-v3.5.0")
    for c in (luna, jev):
        c.pop("trace")
        c["job"].pop("api_cost_cap_usd")
    assert (luna["reviewer"].pop("model"), jev["reviewer"].pop("model")) == (
        "openai/gpt-6-luna-decisions", "typesafe/jev-1.14")
    assert (luna["engine"].pop("model"), jev["engine"].pop("model")) == (
        "openai/gpt-6-luna-decisions", "typesafe/jev-1.14")
    assert luna["reviewer"]["questions"] == "reviewer_decisions_v3.5.0"
    assert luna == jev


@pytest.mark.parametrize(("cls_path", "doc_class", "sub"), [
    ("agents.insurance_claims_specialist:InsuranceClaimsSpecialist", "insurance_claim", "inpatient"),
    ("agents.correspondence_specialist:CorrespondenceSpecialist", "correspondence", "letter"),
    ("agents.corporate_records_specialist:CorporateRecordsSpecialist", "corporate_record", "indenture"),
])
def test_a_core_runs_field_note_follows_the_legacy_skill_reference(monkeypatch, schemas, core_lists_v1, switch_off,
                                                                   offline_route, cls_path, doc_class, sub):
    """Regression (core smoke run of 2026-12-09): the legacy specialists' _call_llm appends the skill reference,
    which tables every class field, after system_prompt(), so the core note sat mid-prompt and the prompt ended on
    the fields it says not to fill. In a core run the note now ends the sent system prompt; a full-schema run's
    subclass note keeps its old place, so that prompt is byte-identical."""
    import importlib

    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-064"] == "applied"
    module, name = cls_path.split(":")
    cls = getattr(importlib.import_module(module), name)
    monkeypatch.setattr(cls, "system_prompt", lambda self, *a, **k: "PROMPT")
    monkeypatch.setattr(cls, "_skill_appendix", lambda self: "\n\n## Skill reference\nEVERY FIELD")

    def sent(core):
        if core:
            _core_on(core_lists_v1, note=True)
        else:
            sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False, note=True)
        try:
            with call_guard.document():
                sx.record_choice(_state(doc_class, sub))
                agent = object.__new__(cls)
                sx.bind_choice(agent)
                return agent.system_prompt_with_skills()
        finally:
            sx.deactivate()

    core_prompt = sent(core=True)
    assert core_prompt.startswith("PROMPT\n\n## Skill reference\nEVERY FIELD\n\nSUBCLASS FIELDS"), core_prompt[:120]
    full_prompt = sent(core=False)
    if "SUBCLASS FIELDS" in full_prompt:  # a subclass list that narrows this class: its note stays mid-prompt
        assert full_prompt.endswith("\n\n## Skill reference\nEVERY FIELD")


def test_a_core_run_records_the_keys_the_specialist_itself_replied(monkeypatch, schemas, core_lists_v1, switch_off,
                                                                    recorder):
    """The core smoke run stored no raw replies, so a padded result could not show whether the model stayed inside
    its request. Every structured reply's top-level keys (all chunk windows) are now recorded before the pipeline
    pads them; a parse failure adds nothing, a new set-up clears the record, and a full-schema run records none."""
    from agents import base as native_base
    from agents.insurance_claims_specialist import InsuranceClaimsSpecialist

    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.eval.schema_adherence import reply_adherence
    from mailroom_sandbox.job import call_guard

    replies = iter([{"claim_number": None, "confidence": 0.5, "adjuster": None},
                    {"policy_number": None},
                    {"_raw": "not json", "_parse_error": True}])
    monkeypatch.setattr(native_base.BaseAgent, "_call_structured",
                        lambda self, *a, **k: next(replies, {"adjuster": None}))
    base = schemas["insurance_claim"]
    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        sx.record_choice(_state("insurance_claim", "inpatient"))
        agent = object.__new__(InsuranceClaimsSpecialist)
        sx.bind_choice(agent)
        for _ in range(3):
            agent._call_structured("doc", json_schema=base)
        record = dict(scope)
    assert record[ext.REPLIED_KEY] == ["adjuster", "claim_number", "confidence", "policy_number"]
    assert "adjuster" not in record[ext.REQUESTED_KEY]
    scores = reply_adherence([record, {ext.REQUESTED_KEY: ["claim_number"], ext.REPLIED_KEY: ["claim_number"]}])
    assert scores == {"reply_recorded_docs": 2, "reply_core_only_docs": 1, "reply_core_only_rate": 0.5,
                      "reply_unrequested_keys": {"adjuster": 1}}
    with call_guard.document() as scope:
        scope[ext.REPLIED_KEY] = ["stale"]
        sx.record_choice(_state("insurance_claim", "inpatient"))
        assert ext.REPLIED_KEY not in scope
    sx.deactivate()
    with call_guard.document() as scope:
        sx.record_choice(_state("insurance_claim", "inpatient"))
        agent = object.__new__(InsuranceClaimsSpecialist)
        sx.bind_choice(agent)
        agent._call_structured("doc", json_schema=base)
        assert ext.REPLIED_KEY not in scope
    assert reply_adherence([{"extracted_data": {}}]) == {}


@pytest.mark.parametrize("route", ["native", "langchain"])
def test_the_corporate_composers_replies_are_recorded_in_a_core_run(schemas, core_lists_v1, switch_off, recorder,
                                                                     route):
    """The corporate composer builds its own request, so bind_choice returns early for it; its replies are recorded
    too, and the stub's schema-shaped reply stays inside the request."""
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.eval.schema_adherence import reply_unrequested_keys
    from mailroom_sandbox.job import call_guard

    import graph.build_graph as bg
    from agents.corporate_records_specialist import CorporateRecordsSpecialist as Native
    from langchain_agents.specialist_agents import CorporateRecordsSpecialist as LangChain

    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        handoff = bg._build_handoff_context(_state("corporate_record", "indenture"))
        agent = object.__new__(Native if route == "native" else LangChain)
        sx.bind_choice(agent)  # as _instantiate_specialist does
        agent._configured_max_input_chars = lambda: 5000
        agent.truncate_input = lambda text: text
        agent._last_usage = None
        if route == "native":
            result = agent.extract(_TEXT, handoff_context=handoff)
        else:
            agent.handoff_context = handoff
            result = agent.extract(_TEXT)
        assert not result.get("_parse_error"), result
        record = dict(scope)
    assert record.get(ext.REPLIED_KEY), record.keys()
    assert reply_unrequested_keys(record) == []


def test_core_subclass_schemas_is_core_only_and_hashed_only_when_set():
    """job.core_subclass_schemas (owner, 2026-12-09: keep the dojo subclass schemas on, add an off switch) needs
    job.core_fields, and leaves the spec hash of every existing core spec unchanged while unset."""
    with pytest.raises(ValidationError, match=r"core_subclass_schemas needs job\.core_fields"):
        _spec(job={"core_subclass_schemas": False})
    on = spec_core(_spec(job={"core_fields": "v2"}))
    off = spec_core(_spec(job={"core_fields": "v2", "core_subclass_schemas": False}))
    assert "core_subclass_schemas" not in on["job"]
    assert off["job"]["core_subclass_schemas"] is False
    assert {k: v for k, v in off["job"].items() if k != "core_subclass_schemas"} == on["job"]


def test_core_subclass_schemas_off_asks_every_document_for_its_class_core():
    """With the switch off a locked core run reads class cores only: a confident corporate indenture is asked
    for entity_name alone (not the governing-records family) and an all_stock merger keeps per_share_cash_amount.
    The lock's list sha check still runs on the committed bytes; unset or true leaves the list as committed."""
    lists, sha = core_fields.read_core_fields(core_fields.list_path("v2"))

    def locked(**job):
        policy = {"lock": {"job": {"subclass_schemas": True, "core_fields": "v2", **job},
                           "spec_core": {"job": {"core_fields_sha256": sha}}}}
        return runtime._locked_core_lists(policy)

    for value in ({}, {"core_subclass_schemas": True}):
        assert locked(**value) == lists
    off = locked(core_subclass_schemas=False)
    for cls, sub in (("corporate_record", "indenture"), ("merger_agreement", "all_stock")):
        full = core_fields.core_field_names(lists, cls, sub, confident=True)
        assert full != core_fields.core_field_names(lists, cls, None, confident=False)  # the subclass schema differs
        assert core_fields.core_field_names(off, cls, sub, confident=True) == \
            core_fields.core_field_names(lists, cls, None, confident=False)
    assert set(off["classes"]["corporate_record"]["subclasses"]) == set(lists["classes"]["corporate_record"]["subclasses"])
    assert core_fields.read_core_fields(core_fields.list_path("v2")) == (lists, sha)  # the committed list is untouched
def test_the_corporate_composers_reply_record_spans_every_window(monkeypatch, schemas, core_lists_v1, switch_off,
                                                                 recorder):
    """Regression (Bugbot on #619): the native composer re-records the request (core_restrict with record=True) on
    every extract call, as a chunked document's windows make; the reply record must keep every window's keys, not
    only the last."""
    import graph.build_graph as bg
    from agents import base as native_base
    from agents.corporate_records_specialist import CorporateRecordsSpecialist as Native

    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.job import call_guard

    replies = iter([{"entity_name": None, "confidence": 0.5, "unasked_one": None},
                    {"entity_name": None, "confidence": 0.5}])
    monkeypatch.setattr(native_base.BaseAgent, "_call_structured", lambda self, *a, **k: next(replies))
    _core_on(core_lists_v1)
    with call_guard.document() as scope:
        handoff = bg._build_handoff_context(_state("corporate_record", "indenture"))
        agent = object.__new__(Native)
        sx.bind_choice(agent)
        agent._configured_max_input_chars = lambda: 5000
        agent.truncate_input = lambda text: text
        agent._last_usage = None
        for _ in range(2):  # two windows of one document
            agent.extract(_TEXT, handoff_context=handoff)
        assert "unasked_one" in scope[ext.REPLIED_KEY]


def test_the_langchain_composer_keeps_the_usage_of_its_call(monkeypatch, schemas, core_lists_v1, switch_off,
                                                            offline_route):
    """Regression (Bugbot on #619): the reply observer must stay a bound method, so the LangChain composer re-binds
    it to its per-call copy and copies that call's usage back; a plain function ran on the original instance, and
    the copy's stale usage then overwrote it."""
    import graph.build_graph as bg
    from langchain_agents import base_agent as lc_base
    from langchain_agents.specialist_agents import CorporateRecordsSpecialist as LangChain

    from mailroom_sandbox import vendor_hotfixes as vh
    from mailroom_sandbox.job import call_guard

    assert vh.apply_hotfixes()["HF-064"] == "applied"

    def stub(self, user_message, json_schema=None, *args, **kwargs):
        self._last_usage = {"total_tokens": 7}
        return _reply(json_schema or {})

    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    _core_on(core_lists_v1)
    with call_guard.document():
        handoff = bg._build_handoff_context(_state("corporate_record", "indenture"))
        agent = object.__new__(LangChain)
        sx.bind_choice(agent)
        agent._configured_max_input_chars = lambda: 5000
        agent.truncate_input = lambda text: text
        agent._last_usage = None
        agent.handoff_context = handoff
        agent.extract(_TEXT)
    assert agent._last_usage == {"total_tokens": 7}


@pytest.mark.parametrize("arm", ["", "-arm-a"])
def test_an_eval180_spec_is_its_smoke_spec_on_the_larger_dev_draw(arm):
    """The core vs legacy evaluation specs: each is its smoke spec (so its step-1 spec) on up to 40 dev-look1
    documents per class and every dev-look1 merger, with larger caps and its own tag. Reviewer, cutoffs, models,
    labels, runtime settings and the core switch cannot drift, and the draw stays inside dev (never held-out)."""
    import yaml

    def load(name):
        with open(f"config/runs/{name}{arm}.yaml", encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    raw = load("core-only-eval180-dev")
    assert raw["dataset"]["exclude_ids_file"] == "config/splits/runbook-v2/dev-look1.exclude.ids"
    with open("config/splits/runbook-v2/dev-look1.ids", encoding="utf-8") as fh:
        look1 = {line.strip() for line in fh if line.strip() and not line.startswith("#")}
    with open("config/splits/runbook-v2/heldout.ids", encoding="utf-8") as fh:
        heldout = {line.strip() for line in fh if line.strip() and not line.startswith("#")}
    assert look1 and not (look1 & heldout)
    evaluation, smoke = (spec_core(RunSpec.model_validate(load(n))) for n in ("core-only-eval180-dev", "core-only-smoke10-dev"))
    buckets = evaluation["dataset"].pop("strata")["buckets"]
    assert [(b["doc_class"], b.get("count")) for b in buckets] == [
        ("contract", 40), ("corporate_record", 40), ("correspondence", 40), ("insurance_claim", 40),
        ("merger_agreement", None)]
    smoke["dataset"].pop("strata")
    for spec in (evaluation, smoke):
        for key in [k for k in spec["dataset"] if "exclude" in k]:
            spec["dataset"].pop(key)
    assert (evaluation["job"].pop("max_wall_seconds"), evaluation["job"].pop("api_cost_cap_usd")) == (7200, 5)
    for key in ("max_wall_seconds", "api_cost_cap_usd"):
        smoke["job"].pop(key)
    assert "eval180" in evaluation.pop("trace")["tags"]
    smoke.pop("trace")
    assert evaluation == smoke
