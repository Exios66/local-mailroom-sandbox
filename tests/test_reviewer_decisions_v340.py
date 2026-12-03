"""Reviewer question set 3.4.0: the subclass fixes from the jev-1.14 calibration, and nothing else."""
from __future__ import annotations

import yaml

from mailroom_sandbox.decision_backends import load_question_set
from mailroom_sandbox.paths import config_dir

DEFER = "keep it when the text fairly supports it"


def _raw(version: str) -> dict:
    return yaml.safe_load((config_dir() / "decisions" / f"reviewer_decisions_v{version}.yaml").read_text())


def test_it_loads_and_is_in_the_lineage():
    assert load_question_set("reviewer_decisions_v3.4.0")["version"] == "3.4.0"
    lineage = yaml.safe_load((config_dir() / "decisions" / "LINEAGE.yaml").read_text())
    rows = [r for v in lineage.values() if isinstance(v, list) for r in v if isinstance(r, dict)]
    row = next(r for r in rows if r.get("version") == "3.4.0")
    assert row["parent"] == "3.3.0" and row["status"] == "candidate"


def test_medicare_notices_name_their_subclass_and_are_never_health():
    ins = _raw("3.4.0")["subclass"]["insurance_claim"]
    crit = ins["criteria"]
    for sub, header in (("inpatient", "INPATIENT STAY (Part A)"), ("outpatient", "OUTPATIENT SERVICES (Part B)"),
                        ("carrier", "PHYSICIAN/SUPPLIER CLAIM (Part B)"), ("pde", "PHARMACY STATEMENT (Part D)")):
        assert header in crit[sub], sub
    assert "never a Medicare" in crit["health"] and "never health" in ins["instructions"]


def test_every_subclass_question_defers_to_a_supported_sorter_subclass():
    for name, block in _raw("3.4.0")["subclass"].items():
        assert DEFER in block["instructions"], name


def test_only_the_subclass_blocks_change():
    old, new = _raw("3.3.0"), _raw("3.4.0")
    for key in ("schema", "name", "max_input_chars", "human_verdicts", "handoff", "doc_type", "verdict"):
        assert old[key] == new[key], key
    for name in old["subclass"]:
        o, n = old["subclass"][name], new["subclass"][name]
        assert set(o) == set(n), name
        if name != "insurance_claim":
            assert o["criteria"] == n["criteria"], name
        assert o.get("markers") == n.get("markers") and o.get("order") == n.get("order"), name
