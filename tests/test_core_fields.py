"""The core field list generator (core-only extraction, section 1): evidence rules, refusal and drift."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox import core_fields as cf


def _valued(total: int, dev: int | None = None) -> dict[str, int]:
    dev = total if dev is None else dev
    return {"dev": dev, "calibration": total - dev, "heldout": 0, "pool": 0}


def _sub(valued: int, *, dev: int | None = None, share: float | None = None, type: str = "name",
         status: str = "scored", dojo: str = "scored") -> dict:
    entry = {"type": type, "effective_status": status, "dojo_status": dojo, "labeled": valued,
             "valued_by_set": _valued(valued, dev)}
    if share is not None:
        entry["dominant"] = {"kind": "value", "share": share, "value": "x"}
    return entry


def _cls(labeled: int, share: float | None = None, status: str = "scored") -> dict:
    entry = {"effective_status": status, "labeled": labeled}  # class entries carry no type
    if share is not None:
        entry["dominant"] = {"kind": "value", "share": share, "value": "x"}
    return entry


def _registry(classes: dict) -> dict:
    return {"schema": "mailroom.subclass_schemas/v1", "classes": classes}


def _single(field: str, class_entry: dict, subs: dict[str, dict]) -> dict:
    """One class `c` whose subclasses each carry `field` (a dict of subclass -> entry)."""
    return _registry({"c": {"fields": {field: class_entry},
                            "subclasses": {k: {"fields": {field: v}} for k, v in subs.items()}}})


def _evidence(registry: dict, field: str, doc_class: str = "c") -> cf.FieldEvidence:
    return cf.field_evidence(registry, doc_class)[field]


def _fails(registry: dict, field: str, rules: dict | None = None) -> list[str]:
    return cf.rule_failures(_evidence(registry, field), rules or cf.DEFAULT_RULES)


def test_valued_not_labelled_decides():
    reg = _single("claim_number", _cls(36, 0.02), {"a": _sub(4, share=None), "b": _sub(0)})
    ev = _evidence(reg, "claim_number")
    assert (ev.labelled, ev.valued, ev.dev_valued) == (36, 4, 4)
    assert "too_little_truth" in cf.rule_failures(ev, cf.DEFAULT_RULES)


def test_dev_count_alone_can_fail():
    reg = _single("claim_number", _cls(60, 0.02), {"a": _sub(60, dev=5, share=0.02)})
    assert _fails(reg, "claim_number") == ["too_little_truth"]


@pytest.mark.parametrize(("share", "codes"), [(0.93, ["near_constant"]), (0.89, [])])
def test_near_constant_fails(share, codes):
    reg = _single("jurisdiction", _cls(100, share), {"a": _sub(100, share=0.2)})
    assert _fails(reg, "jurisdiction") == codes


def test_fixed_by_subclass_fails():
    reg = _single("form_type", _cls(1100, 0.40),
                  {"a": _sub(600, share=1.0), "b": _sub(200, share=1.0), "c": _sub(300, share=0.68)})
    ev = _evidence(reg, "form_type")
    assert ev.within_subclass_share == pytest.approx((600 + 200 + 0.68 * 300) / 1100)
    assert not ev.within_subclass_unchecked
    assert cf.rule_failures(ev, cf.DEFAULT_RULES) == ["fixed_by_subclass"]


def test_missing_subclass_dominant_is_marked():
    reg = _single("parties", _cls(97, 0.02), {"a": _sub(60), "b": _sub(37)})
    ev = _evidence(reg, "parties")
    assert ev.within_subclass_unchecked and ev.within_subclass_share is None
    assert cf.rule_failures(ev, cf.DEFAULT_RULES) == []
    # judged on the class share only: a constant class share still fails
    reg = _single("parties", _cls(97, 0.95), {"a": _sub(60), "b": _sub(37)})
    assert _fails(reg, "parties") == ["near_constant"]


def test_partial_subclass_dominant_is_judged_on_the_subclasses_that_have_one():
    reg = _single("form_type", _cls(100, 0.40), {"a": _sub(60, share=1.0), "b": _sub(10), "c": _sub(30, share=0.95)})
    ev = _evidence(reg, "form_type")
    assert not ev.within_subclass_unchecked
    assert ev.within_subclass_share == pytest.approx((60 + 0.95 * 30) / 90)


def test_not_applicable_subclass_is_not_counted_as_offering():
    reg = _single("jurisdiction", _cls(100, 0.40),
                  {"a": _sub(60, share=0.3), "b": _sub(40, share=0.3),
                   "c": _sub(30, share=1.0, status="not_applicable", dojo="not_applicable")})
    assert _evidence(reg, "jurisdiction").within_subclass_share == pytest.approx(0.3)


def test_descriptive_and_free_text_fail():
    reg = _single("keywords", _cls(100, 0.01), {"a": _sub(100, share=0.01, type="list")})
    assert "descriptive" in _fails(reg, "keywords")
    reg = _single("summary", _cls(100, 0.01), {"a": _sub(100, share=0.01, type="free_text")})
    assert _fails(reg, "summary") == ["type"]


def test_not_scored_fails():
    reg = _single("claim_number", _cls(100, 0.01, status="derived"), {"a": _sub(100, share=0.01)})
    assert _fails(reg, "claim_number") == ["not_scored"]


def test_class_type_comes_from_subclass_when_class_entry_lacks_it():
    reg = _single("claim_number", _cls(100, 0.01), {"a": _sub(100, share=0.01, type="id")})
    assert _evidence(reg, "claim_number").type == "id"


def test_scopes_split_class_and_subclass_fields():
    reg = _registry({"corporate_record": {
        "fields": {"entity_name": _cls(200, 0.03), "trustee": _cls(38, 0.2)},
        "subclasses": {
            "indenture": {"fields": {"entity_name": _sub(100, share=0.03), "trustee": _sub(37, dev=20, share=0.2)}},
            "bylaws": {"fields": {"entity_name": _sub(100, share=0.03)}},
        }}})
    ev = cf.field_evidence(reg, "corporate_record")
    assert ev["entity_name"].scope == "class"
    assert ev["indenture:trustee"].scope == "subclass:indenture"
    assert ev["indenture:trustee"].valued == 37 and ev["indenture:trustee"].dev_valued == 20
    assert cf.rule_failures(ev["indenture:trustee"], cf.DEFAULT_RULES) == []


# ------------------------------ build, drift, selection ------------------------------


def _corporate_registry() -> dict:
    def jur(valued, share, **kw):
        return _sub(valued, share=share, **kw)

    return _registry({"corporate_record": {
        "fields": {"entity_name": _cls(300, 0.03), "jurisdiction": _cls(240, 0.5),
                   "trustee": _cls(38, 0.2)},
        "subclasses": {
            "indenture": {"fields": {"entity_name": _sub(100, share=0.03), "jurisdiction": jur(80, 0.5),
                                     "trustee": _sub(38, dev=20, share=0.2)}},
            "bylaws": {"fields": {"entity_name": _sub(100, share=0.03), "jurisdiction": jur(80, 0.4)}},
            "subsidiary_list": {"fields": {"entity_name": _sub(100, share=0.03),
                                           "jurisdiction": jur(0, None, status="not_applicable", dojo="not_applicable")}},
        }}})


_CHOICE = {
    "classes": {"corporate_record": {
        "core": [{"field": "entity_name", "reason": "who the record is about"},
                 {"field": "jurisdiction", "reason": "where it is organised"}],
        "add": {"indenture": [{"field": "trustee", "reason": "the indenture's trustee"}]},
    }},
}
_DROPS = {"classes": {"corporate_record": {
    "subsidiary_list": {"drop": ["jurisdiction", "filing_number"]},
    "indenture": {"drop": ["filing_number"]},
    "bylaws": {"drop": []},
}}}


def _write(tmp_path: Path, registry=None, choice=None, drops=None) -> tuple[Path, Path, Path]:
    reg, ch, dr = tmp_path / "registry.json", tmp_path / "choice.yaml", tmp_path / "drops.json"
    reg.write_text(json.dumps(registry or _corporate_registry()), encoding="utf-8")
    ch.write_text(yaml.safe_dump(choice or _CHOICE), encoding="utf-8")
    dr.write_text(json.dumps(drops or _DROPS), encoding="utf-8")
    return reg, ch, dr


def _build(tmp_path: Path, **kw) -> dict:
    reg, ch, dr = _write(tmp_path, **kw)
    return cf.build(reg, ch, fields_path=dr)


def test_not_applicable_subclass_does_not_break_class_field(tmp_path):
    lists = _build(tmp_path)
    assert "jurisdiction" in lists["classes"]["corporate_record"]["core"]
    assert "jurisdiction" not in cf.core_field_names(lists, "corporate_record", "subsidiary_list", confident=True)
    assert "entity_name" in cf.core_field_names(lists, "corporate_record", "subsidiary_list", confident=True)
    assert "jurisdiction" in cf.core_field_names(lists, "corporate_record", "bylaws", confident=True)


def test_fallback_gets_no_addon_and_no_excludes(tmp_path):
    lists = _build(tmp_path)
    core = {"entity_name", "jurisdiction"}
    assert cf.core_field_names(lists, "corporate_record", "indenture", confident=True) == core | {"trustee"}
    assert cf.core_field_names(lists, "corporate_record", "indenture", confident=False) == core
    assert cf.core_field_names(lists, "corporate_record", "no_such_subclass", confident=True) == core
    assert cf.core_field_names(lists, "corporate_record", None, confident=True) == core
    # a fallback is the whole class core: the not-applicable drop does not apply
    assert cf.core_field_names(lists, "corporate_record", "subsidiary_list", confident=False) == core


def test_choice_with_failing_field_is_refused(tmp_path):
    reg = _corporate_registry()
    reg["classes"]["corporate_record"]["fields"]["jurisdiction"]["dominant"]["share"] = 0.95
    with pytest.raises(ValueError) as exc:
        _build(tmp_path, registry=reg)
    message = str(exc.value)
    assert "corporate_record" in message and "jurisdiction" in message and "near_constant" in message


def test_unknown_chosen_field_is_refused(tmp_path):
    choice = copy.deepcopy(_CHOICE)
    choice["classes"]["corporate_record"]["core"].append({"field": "nonexistent", "reason": "x"})
    with pytest.raises(ValueError, match="nonexistent"):
        _build(tmp_path, choice=choice)


def test_output_is_stable_and_check_detects_drift(tmp_path):
    reg, ch, dr = _write(tmp_path)
    out = tmp_path / "core.json"
    first = cf.build(reg, ch, fields_path=dr)
    out.write_text(cf.render(first), encoding="utf-8")
    assert cf.render(cf.build(reg, ch, fields_path=dr)) == out.read_text(encoding="utf-8")
    assert cf.check(reg, ch, out, fields_path=dr) == []
    changed = json.loads(reg.read_text(encoding="utf-8"))
    changed["classes"]["corporate_record"]["fields"]["entity_name"]["labeled"] = 301
    reg.write_text(json.dumps(changed), encoding="utf-8")
    assert cf.check(reg, ch, out, fields_path=dr)
    out.unlink()
    assert cf.check(reg, ch, out, fields_path=dr)


def test_read_core_fields_hashes_the_bytes_it_parsed(tmp_path):
    import hashlib

    out = tmp_path / "core.json"
    out.write_text(cf.render(_build(tmp_path)), encoding="utf-8")
    lists, sha = cf.read_core_fields(out)
    assert sha == hashlib.sha256(out.read_bytes()).hexdigest()
    assert lists["schema"] == cf.SCHEMA


def test_output_carries_shas_counts_and_marks(tmp_path):
    lists = _build(tmp_path)
    assert {"registry_sha256", "choice_sha256", "subclass_fields_sha256"} <= set(lists)
    core = lists["classes"]["corporate_record"]["core"]
    assert core["entity_name"]["valued"] == 300 and core["entity_name"]["type"] == "name"
    assert core["entity_name"]["within_subclass_unchecked"] is False
    add = lists["classes"]["corporate_record"]["subclasses"]["indenture"]["add"]
    assert add["trustee"]["dev_valued"] == 20


def test_committed_list_is_current_and_consistent():
    """The frozen lists keep their pinned bytes, and every listed field passes the rules."""
    assert cf._check_frozen("v1") == [] and cf._check_frozen("v2") == []
    lists, sha = cf.read_core_fields()
    assert len(sha) == 64
    assert set(lists["classes"]) == {"insurance_claim", "correspondence", "contract", "corporate_record",
                                     "merger_agreement"}
    corp = lists["classes"]["corporate_record"]
    assert "jurisdiction" not in cf.core_field_names(lists, "corporate_record", "subsidiary_list", confident=True)
    # mailroom-dojo's cores: corporate_record/core@v3 is the entity name; its family fields ride on the members.
    assert set(corp["core"]) == {"entity_name"}
    family = {"entity_name", "jurisdiction", "signatories", "effective_date"}
    assert cf.core_field_names(lists, "corporate_record", "indenture", confident=True) == family
    assert cf.core_field_names(lists, "corporate_record", "indenture", confident=False) == {"entity_name"}
    assert "instrument_kind" not in cf.core_field_names(lists, "corporate_record", "rights_instrument", confident=True)
    assert set(lists["classes"]["insurance_claim"]["core"]) >= {"insurer", "date_filed"}
    # v1 is frozen as #603 shipped it and never changes (ADR-0002): its contract core keeps document_name.
    assert "document_name" in lists["classes"]["contract"]["core"] and cf.list_version(lists) == "v1"


def test_committed_v2_follows_mailroom_dojo_and_leaves_v1_alone():
    """v2 is mailroom-dojo's contract/core@v4 and merger_agreement/all_stock@v4 (develop 21c8528); it differs
    from v1 only there, and names its version."""
    v1, _ = cf.read_core_fields(cf.list_path("v1"))
    v2, sha2 = cf.read_core_fields(cf.list_path("v2"))
    assert cf.list_version(v2) == "v2" and "version" not in v1 and len(sha2) == 64
    assert set(v2["classes"]["contract"]["core"]) == {"parties", "agreement_date", "signatories"}
    merger = {"parties", "agreement_date", "per_share_cash_amount", "target_termination_fee", "outside_date"}
    assert cf.core_field_names(v2, "merger_agreement", "all_stock", confident=True) == merger - {"per_share_cash_amount"}
    assert cf.core_field_names(v1, "merger_agreement", "all_stock", confident=True) == merger
    assert cf.core_field_names(v2, "merger_agreement", "all_cash", confident=True) == merger
    for cls in ("insurance_claim", "correspondence", "corporate_record"):
        for sub in [None, *v1["classes"][cls]["subclasses"]]:
            assert (cf.core_field_names(v2, cls, sub, confident=True)
                    == cf.core_field_names(v1, cls, sub, confident=True)), (cls, sub)


def test_unquoted_comma_in_a_reason_is_refused(tmp_path):
    """A comma ends an unquoted YAML flow scalar; the tail becomes a stray key, which must not pass silently."""
    reg, ch, dr = _write(tmp_path)
    ch.write_text(
        "classes:\n  corporate_record:\n    core:\n"
        "      - {field: entity_name, reason: Who the record is about, in full.}\n",
        encoding="utf-8")
    with pytest.raises(ValueError, match="corporate_record.core.*unexpected key"):
        cf.build(reg, ch, fields_path=dr)


def test_repeated_key_in_the_choice_file_is_refused(tmp_path):
    """PyYAML keeps only the last of two equal keys, so a second ``core:`` would drop the first list unseen."""
    reg, ch, dr = _write(tmp_path)
    ch.write_text(
        "classes:\n  corporate_record:\n"
        "    core:\n      - {field: entity_name, reason: who the record is about}\n"
        "    core:\n      - {field: jurisdiction, reason: where it is organised}\n",
        encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key 'core'"):
        cf.build(reg, ch, fields_path=dr)


_FAMILY_CHOICE = {
    "classes": {"corporate_record": {
        "core": [{"field": "entity_name", "reason": "who the record is about"}],
        "add": {"bylaws": [{"field": "jurisdiction", "reason": "a family field of the governing records"}],
                "indenture": [{"field": "jurisdiction", "reason": "a family field of the governing records"},
                              {"field": "trustee", "reason": "the indenture's trustee"}]},
    }},
}


def test_a_class_field_can_be_a_subclass_add(tmp_path):
    """mailroom-dojo's family layer: a class field outside the core, asked only on its family's members."""
    lists = _build(tmp_path, choice=_FAMILY_CHOICE)
    names = cf.core_field_names
    assert names(lists, "corporate_record", "bylaws", confident=True) == {"entity_name", "jurisdiction"}
    assert names(lists, "corporate_record", "indenture", confident=True) == {"entity_name", "jurisdiction", "trustee"}
    assert names(lists, "corporate_record", "bylaws", confident=False) == {"entity_name"}
    assert names(lists, "corporate_record", "subsidiary_list", confident=True) == {"entity_name"}


def test_a_class_field_add_already_in_the_core_is_refused(tmp_path):
    choice = copy.deepcopy(_FAMILY_CHOICE)
    choice["classes"]["corporate_record"]["core"].append({"field": "jurisdiction", "reason": "x"})
    with pytest.raises(ValueError, match="bylaws.*jurisdiction.*already core"):
        _build(tmp_path, choice=choice)


def test_a_class_field_add_the_subclass_drops_is_refused(tmp_path):
    choice = copy.deepcopy(_FAMILY_CHOICE)
    choice["classes"]["corporate_record"]["add"]["subsidiary_list"] = [{"field": "jurisdiction", "reason": "x"}]
    with pytest.raises(ValueError, match="subsidiary_list.*jurisdiction.*drops"):
        _build(tmp_path, choice=choice)


@pytest.mark.parametrize(("exclude", "match"), [
    (None, None),
    ({"bylaws": [{"field": "trustee", "reason": "x"}]}, "bylaws.*trustee.*not a core field"),
    ({"no_such_subclass": [{"field": "jurisdiction", "reason": "x"}]}, "exclude.*not a listable subclass"),
])
def test_a_choice_exclude_leaves_a_core_field_out_of_one_subclass(tmp_path, exclude, match):
    """mailroom-dojo's subclass ``exclude`` (per_share_cash_amount on all-stock mergers): the core field leaves
    that confident subclass only; a non-core field or an unknown subclass is refused."""
    choice = copy.deepcopy(_CHOICE)
    choice["classes"]["corporate_record"]["exclude"] = exclude or {
        "bylaws": [{"field": "jurisdiction", "reason": "not asked of bylaws"}]}
    if match:
        with pytest.raises(ValueError, match=match):
            _build(tmp_path, choice=choice)
        return
    lists = _build(tmp_path, choice=choice)
    names = cf.core_field_names
    assert names(lists, "corporate_record", "bylaws", confident=True) == {"entity_name"}
    assert names(lists, "corporate_record", "bylaws", confident=False) == {"entity_name", "jurisdiction"}
    assert names(lists, "corporate_record", "indenture", confident=True) == {"entity_name", "jurisdiction", "trustee"}


@pytest.mark.parametrize("argv", [["--version", "v2", "check"], ["check", "--version", "v2"]],
                         ids=["before-subcommand", "after-subcommand"])
def test_cli_takes_version_before_or_after_the_subcommand(argv, capsys):
    """Regression (Bugbot on #610): `check --version v2` was refused as an unrecognized argument."""
    assert cf.main(argv) == 0
    assert "(v2)" in capsys.readouterr().out


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_frozen_lists_are_never_rebuilt(monkeypatch, capsys, version):
    """Regression (CodeAnt and the domain review on #610): the default build rebuilt a released list from the
    shared registry and field lists, so an input change would rewrite it (ADR-0002) and change how its stored
    rows score. Every released version is frozen; the build writes nothing and refuses a frozen version."""
    built = []
    monkeypatch.setattr(cf, "build", lambda *a, **k: built.append(k.get("version")) or {})
    before = cf.list_path(version).read_bytes()
    assert cf.main(["build"]) == 0
    assert built == []  # every committed version is frozen: nothing is rebuilt or written
    assert cf.main(["build", "--version", version]) == 1
    assert "frozen" in capsys.readouterr().err
    assert cf.list_path(version).read_bytes() == before


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_frozen_lists_are_checked_against_their_pinned_bytes(monkeypatch, capsys, version):
    """A frozen list is checked by its pinned sha256, not by a rebuild from inputs that may move on."""
    assert cf.main(["check", "--version", version]) == 0
    monkeypatch.setitem(cf.FROZEN, version, "0" * 64)
    assert cf.main(["check", "--version", version]) == 1
    assert "frozen" in capsys.readouterr().err
