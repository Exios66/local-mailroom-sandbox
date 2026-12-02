"""job.schema_guide: specialist schema descriptions follow the labeling guide only when set."""
from __future__ import annotations

import pytest

from mailroom_sandbox import runtime, schema_guide
from mailroom_sandbox.job.spec import DatasetSpec, RunSpec, spec_core
from mailroom_sandbox.subclass_schemas import parse_guide


@pytest.fixture
def schemas():
    runtime.activate(load_env_file=False)
    from langchain_agents import specialist_agents as sa

    yield sa.SPECIALIST_SCHEMAS
    schema_guide.apply_schema_guide(False)


def _desc(schemas, cls, field):
    return schemas[cls]["properties"][field]["description"]


def test_apply_then_restore_round_trips_the_vendored_text(schemas):
    schema_guide.apply_schema_guide(False)
    before = {c: {f: _desc(schemas, c, f) for f in fs} for c, fs in schema_guide.GUIDE_DESCRIPTIONS.items()}
    differs = sum(before[c][f] != t for c, fs in schema_guide.GUIDE_DESCRIPTIONS.items() for f, t in fs.items())
    assert schema_guide.apply_schema_guide(True) == differs > 0
    assert schema_guide.schema_guide_active()
    assert "licensor" in _desc(schemas, "contract", "party_roles")
    assert "generic salutation" in _desc(schemas, "correspondence", "recipient")
    for field in ("sender", "recipient", "additional_recipients"):  # the guide's top-message rule
        assert "TOP message" in _desc(schemas, "correspondence", field)
    assert "never a quoted message's From" in _desc(schemas, "correspondence", "sender")
    assert schema_guide.apply_schema_guide(True) == 0  # idempotent
    schema_guide.apply_schema_guide(False)
    assert not schema_guide.schema_guide_active()
    after = {c: {f: _desc(schemas, c, f) for f in fs} for c, fs in schema_guide.GUIDE_DESCRIPTIONS.items()}
    assert after == before


def test_only_descriptions_change(schemas):
    schema_guide.apply_schema_guide(False)
    import copy

    snap = copy.deepcopy({c: schemas[c] for c in schema_guide.GUIDE_DESCRIPTIONS})
    schema_guide.apply_schema_guide(True)
    for cls, fields in schema_guide.GUIDE_DESCRIPTIONS.items():
        for name, prop in schemas[cls]["properties"].items():
            want = {k: v for k, v in snap[cls]["properties"][name].items() if k != "description"}
            assert {k: v for k, v in prop.items() if k != "description"} == want
        assert schemas[cls].get("required") == snap[cls].get("required")
        untouched = set(schemas[cls]["properties"]) - set(fields)
        for name in untouched:
            assert schemas[cls]["properties"][name] == snap[cls]["properties"][name]


def test_missing_vendored_field_fails_loudly(schemas):
    original = schema_guide.GUIDE_DESCRIPTIONS["contract"]
    schema_guide.GUIDE_DESCRIPTIONS["contract"] = {**original, "not_a_field": "x"}
    try:
        with pytest.raises(KeyError, match="not_a_field"):
            schema_guide.apply_schema_guide(True)
    finally:
        schema_guide.GUIDE_DESCRIPTIONS["contract"] = original


def test_every_guided_field_is_a_guide_convention():
    guide = parse_guide()
    for cls, fields in schema_guide.GUIDE_DESCRIPTIONS.items():
        assert set(fields) <= set(guide[cls]), cls


def _spec(**job):
    return RunSpec(run_id="r-guide", task="correspondence_specialist", dataset=DatasetSpec(local_path="file:///x.jsonl"),
                   engine={"kind": "vllm-local", "modal": None}, job={"mock": True, **job})


def test_schema_guide_is_hashed_only_when_set():
    assert "schema_guide" not in spec_core(_spec(schema_guide=False), source_sha256="0" * 64)["job"]
    assert spec_core(_spec(schema_guide=True), source_sha256="0" * 64)["job"]["schema_guide"] is True
    assert "require_expanded_inputs" not in spec_core(_spec(), source_sha256="0" * 64)["job"]
    assert spec_core(_spec(require_expanded_inputs=True), source_sha256="0" * 64)["job"]["require_expanded_inputs"] is True


def test_activation_restores_the_vendored_text(schemas, monkeypatch):
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    with runtime.locked_runtime({"profile": "modal-vllm", "job": {"schema_guide": True}}, {}):
        runtime.activate("modal-vllm", load_env_file=False)
    assert schema_guide.schema_guide_active()
    assert "licensor" in _desc(schemas, "contract", "party_roles")
    with runtime.locked_runtime({"profile": "modal-vllm", "job": {}}, {}):  # a lock without the key: vendored
        runtime.activate("modal-vllm", load_env_file=False)
    assert not schema_guide.schema_guide_active()
    assert "licensor" not in _desc(schemas, "contract", "party_roles")
    runtime.activate("modal-vllm", load_env_file=False)  # an unlocked (ad-hoc) activation: the guide's text
    assert schema_guide.schema_guide_active()
    assert "licensor" in _desc(schemas, "contract", "party_roles")


def test_a_class_list_guides_only_those_classes(schemas):
    schema_guide.apply_schema_guide(False)
    vendored = {c: {f: _desc(schemas, c, f) for f in fs} for c, fs in schema_guide.GUIDE_DESCRIPTIONS.items()}
    assert schema_guide.apply_schema_guide(["contract"]) > 0
    assert schema_guide.schema_guide_active() and schema_guide.schema_guide_active("contract")
    assert not schema_guide.schema_guide_active("correspondence")
    assert "licensor" in _desc(schemas, "contract", "party_roles")
    for cls, fields in vendored.items():
        if cls != "contract":
            assert {f: _desc(schemas, cls, f) for f in fields} == fields, cls
    schema_guide.apply_schema_guide(["correspondence"])  # switching classes restores the first
    assert _desc(schemas, "contract", "party_roles") == vendored["contract"]["party_roles"]
    assert "TOP message" in _desc(schemas, "correspondence", "sender")


@pytest.mark.parametrize("setting, want", [(True, set(schema_guide.GUIDED_CLASSES)), (False, set()),
                                           (None, set()), (["contract"], {"contract"})])
def test_guide_classes(setting, want):
    assert schema_guide.guide_classes(setting) == want


def test_a_class_list_is_hashed_sorted_and_validated():
    core = spec_core(_spec(schema_guide=["insurance_claim", "contract"]), source_sha256="0" * 64)["job"]
    assert core["schema_guide"] == ["contract", "insurance_claim"]
    for bad in ([], ["contract", "contract"], ["not_a_class"], "yes", 1):
        with pytest.raises(ValueError):
            _spec(schema_guide=bad)


def test_the_corporate_composer_carries_the_guide_only_while_it_is_on(schemas):
    # The corporate request schema comes from the Dojo registry, which has no descriptions; the judge's
    # field contract shows the guide text, so the specialist must be sent the same text.
    from mailroom_sandbox.corporate_extraction import request_schema, validate_response

    guided = schema_guide.GUIDE_DESCRIPTIONS["corporate_record"]
    for setting in (False, ["contract"]):
        schema_guide.apply_schema_guide(setting)
        props = request_schema("indenture", {})["properties"]
        assert not any("description" in spec for spec in props.values()), setting
    schema_guide.apply_schema_guide(["corporate_record"])
    for subclass in (None, "indenture", "subsidiary_list"):
        schema = request_schema(subclass, {})
        props = schema["properties"]
        assert {n: s["description"] for n, s in props.items() if "description" in s} == {
            n: t for n, t in guided.items() if n in props}, subclass
        assert validate_response({n: [] if s.get("type") == "array" else None for n, s in props.items()}, schema)
    assert schemas["corporate_record"]["properties"]["jurisdiction"]["description"] == guided["jurisdiction"]


def test_correspondence_contact_fields_follow_the_restored_header():
    # rc.14 labels the restored header's display names; the guide must not send a reply to its signature.
    corr = schema_guide.GUIDE_DESCRIPTIONS["correspondence"]
    for field in ("sender", "recipient", "additional_recipients", "communication_date"):
        assert "header" in corr[field], field
    assert "signed by its author" not in corr["sender"] and "salutation as written" not in corr["recipient"]
    assert "governing-law state" not in schema_guide.GUIDE_DESCRIPTIONS["corporate_record"]["jurisdiction"].replace(
        "never a governing-law clause's state", "")


def test_true_guides_every_class_the_spec_accepts():
    # `true` must keep HF-024's registry guide text on the classes with no curated descriptions
    # (merger subclasses carry it), as it did before the class list existed.
    import typing

    from mailroom_sandbox.job.spec import JobSpec

    lst = next(a for a in typing.get_args(JobSpec.model_fields["schema_guide"].annotation) if typing.get_origin(a) is list)
    assert schema_guide.GUIDED_CLASSES == set(typing.get_args(typing.get_args(lst)[0]))
    assert set(schema_guide.GUIDE_DESCRIPTIONS) < schema_guide.GUIDED_CLASSES


def test_corporate_type_fields_follow_the_dojo_subclass_derivation():
    # The judge read the vendored formation-only text and called a charter amendment's
    # articles_of_incorporation / entity_formation wrong (14 of 14 corporate false-alarm parks,
    # reports/park-diagnosis/devall-rc18). The guide text must state the Dojo's subclass derivation.
    runtime.activate(load_env_file=False)
    from llm_dojo_scoring.schemas import corporate_record_schema as dojo

    guide = schema_guide.GUIDE_DESCRIPTIONS["corporate_record"]
    for subclass, kind in schema_guide._CORPORATE_KINDS.items():
        entity = dojo.SUBCLASS_SCHEMAS[subclass]
        for field, value in (("record_type", entity.record_type), ("intent", entity.intent)):
            text = guide[field]
            rules = dict(part.rsplit(": ", 1) for part in text.split(" name: ", 1)[1].split(". ")[0].split("; "))
            assert value == next(v for kinds, v in rules.items() if kind in kinds), (subclass, field)
    assert set(dojo.RECORD_TYPES) <= set(guide["record_type"].split(", set by")[0].removeprefix("Exactly one of ").split(", "))
    assert "charter amendment" in guide["record_type"] and "SEC form type" in guide["record_type"]
    assert set(parse_guide()["corporate_record"]) >= {"record_type", "intent"}


def test_merger_effective_time_asks_for_the_clause_not_the_defined_term():
    # 9 of 9 merger misarchives (devall rc.18) had the bare "the Effective Time" against a clause label.
    text = schema_guide.GUIDE_DESCRIPTIONS["merger_agreement"]["effective_time"]
    assert "Certificate of Merger" in text and "never the bare defined term" in text
    assert "effective_time" in parse_guide()["merger_agreement"]


def _pipeline(**job):
    return RunSpec(run_id="r-guide-pipe", task="pipeline", dataset=DatasetSpec(local_path="file:///x.jsonl"),
                   engine={"kind": "vllm-local", "modal": None}, job={"mock": True, **job})


def test_unset_guide_is_on_for_pipeline_runs_and_off_elsewhere():
    # The judge audits against these definitions (HF-041), so every pipeline run gets them unless a
    # YAML says false; an explicit false keeps the vendored text and the pre-default spec_hash.
    assert _pipeline().job.schema_guide is True
    assert spec_core(_pipeline(), source_sha256="0" * 64)["job"]["schema_guide"] is True
    off = _pipeline(schema_guide=False)
    assert off.job.schema_guide is False
    assert "schema_guide" not in spec_core(off, source_sha256="0" * 64)["job"]
    assert _pipeline(schema_guide=["contract"]).job.schema_guide == ["contract"]
    assert _spec().job.schema_guide is True  # an isolated specialist is measured on the schema it is sent
    sorter = RunSpec(run_id="r-guide-sorter", task="sorter", dataset=DatasetSpec(local_path="file:///x.jsonl"),
                     engine={"kind": "vllm-local", "modal": None}, job={"mock": True})
    assert sorter.job.schema_guide is False
    assert "schema_guide" not in spec_core(sorter, source_sha256="0" * 64)["job"]


def test_contract_clause_definitions_and_judge_format_rules_are_the_development_text():
    # Ported from the review-rate branch (#565): the dev arms audited and extracted against this text,
    # so staging must not lag it. The judge sees the same text through HF-041.
    from mailroom_sandbox import vendor_hotfixes as vh

    contract = schema_guide.GUIDE_DESCRIPTIONS["contract"]
    assert "earliest stated execution date" in contract["agreement_date"]
    assert "'[redacted]'" in contract["payment_terms"] and "per Exhibit H" in contract["payment_terms"]
    assert "uncured breach" in contract["termination_notice_period"]
    assert "until terminated" in contract["term_length"]
    assert "defined short name" in vh.JUDGE_FIELD_CONTRACT_RULES and "Letter case" in vh.JUDGE_FIELD_CONTRACT_RULES


def test_the_merger_frontrunner_prompt_agrees_with_the_effective_time_guide():
    # The specialist must not be told the opposite of the schema text the judge audits against (#580).
    from mailroom_sandbox.paths import prompts_dir
    from mailroom_sandbox.prompt_lineage import frontrunners

    stem = frontrunners()["merger_agreement_specialist"]
    text = (prompts_dir() / f"{stem}.txt").read_text()
    assert "never the bare defined term" in text and "defined-term reference" not in text
    assert "clock/defined-term language" not in text


def test_an_experiment_record_names_the_guide_in_force(schemas):
    # An unlocked (ad-hoc) eval writes no lock, so its record must say which descriptions it sent.
    from mailroom_sandbox.eval import experiment_log

    schema_guide.apply_schema_guide(["contract"])
    on = experiment_log.new_record(experiment_name="x", task="contracts_specialist")
    assert on["schema_guide"] == ["contract"] and len(on["schema_guide_sha256"]) == 64
    schema_guide.apply_schema_guide(False)
    off = experiment_log.new_record(experiment_name="x", task="contracts_specialist")
    assert off["schema_guide"] == [] and off["schema_guide_sha256"] == on["schema_guide_sha256"]


def test_the_judge_rules_cover_the_contract_false_alarm_nits():
    # rc.18 best-run diagnosis: every dev contract parked, the judge's false alarms citing "as printed"
    # letter case, partner against other, redaction placeholders and cuad_clauses content.
    from mailroom_sandbox import vendor_hotfixes as vh

    rules = vh.JUDGE_FIELD_CONTRACT_RULES
    assert "'As printed' in a definition fixes the words, not their letter case" in rules
    assert "partner for a party to a collaboration" in rules and "no role word" in rules
    assert "[***]" in rules and "never an omission" in rules
    assert "cuad_clauses alone is a minor completeness point" in rules
