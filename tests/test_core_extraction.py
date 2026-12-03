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


def test_core_fields_accepts_only_v1():
    with pytest.raises(ValidationError):
        _spec(job={"core_fields": "v2"})
    assert _spec(job={"core_fields": "v1"}).job.core_fields == "v1"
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


# --- HF-052: the core schema on the choice path and the fallback (design section 3) ---------

_META = {"confidence", "reasoning"}
_INSURANCE_CORE = {"claim_number", "policy_number", "insured_party", "date_of_loss", "claimed_amount"}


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
    assert set(sent["properties"]) == {"entity_name", "jurisdiction", "effective_date", "trustee"} | _meta(schemas, "corporate_record")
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
    sx.deactivate()
    sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False)  # core off
    _, _, scope = _sent("insurance_claim", "auto")
    assert ext.REQUESTED_KEY not in scope and ext.CORE_KEY not in scope
    # A non-core set-up in the same scope also clears a stale record.
    from mailroom_sandbox.job import call_guard

    _core_on(core_lists_v1)
    with call_guard.document() as doc:
        sx.record_choice(_state("insurance_claim", "auto"))
        assert ext.CORE_KEY in doc
        sx.deactivate()
        sx.record_choice(_state("insurance_claim", "auto"))
        assert ext.REQUESTED_KEY not in doc and ext.CORE_KEY not in doc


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


def test_hf052_is_registered_with_a_pinned_source():
    import graph.build_graph as bg

    from mailroom_sandbox import vendor_hotfixes as vh

    fix = next(f for f in vh.HOTFIXES if f.id == "HF-052")
    assert [f.id for f in vh.HOTFIXES].count("HF-052") == 1
    assert (fix.module, fix.attr) == ("graph.build_graph", "_build_handoff_context")
    assert fix.source_sha256 == vh._source_sha(bg._build_handoff_context)
    for name, sha in fix.also:
        assert sha == vh._source_sha(getattr(bg, name)), name
    status = vh.apply_hotfixes()
    assert status["HF-052"] == "applied" and status["HF-023"] == "applied"
    # Both layers are in the chain once, so the choice is recorded once per extraction.
    assert vh._has_layer(bg._build_handoff_context, "HF-023") and vh._has_layer(bg._build_handoff_context, "HF-052")

    def depth(fn):
        n = 0
        while fn is not None:
            n, fn = n + 1, getattr(fn, "__wrapped__", None)
        return n

    before = depth(bg._build_handoff_context)
    assert vh.apply_hotfixes()["HF-052"] == "applied"  # idempotent: the layer is not doubled
    assert depth(bg._build_handoff_context) == before


def test_a_core_run_sends_the_core_schema_to_the_specialist(monkeypatch, schemas, core_lists_v1, switch_off):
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
