"""The live verification spec on dev (config/runs/verification/live-dev-rc17.yaml).

It proves the OpenRouter pathway on 30 fixed dev documents with rc.17 labels. These tests pin what
makes it safe and what it is: dev documents only, the rc.17 cut, no hosted trace sink, a $3 API cap,
not a mock, and slice-0100's pipeline settings with the contracts v4 prompt.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import yaml

from mailroom_sandbox.corpus import read_id_list
from mailroom_sandbox.job.spec import FAMILY_HF_TEXT_REVISION, load_run_spec

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "config/runs/verification/live-dev-rc17.yaml"
IDS = ROOT / "config/runs/verification/live-dev-rc17.ids"
SPLITS = ROOT / "config/splits/runbook-v2"
SLICE = ROOT / "config/runs/production/slice-0100.yaml"
QUOTA = {"contract": 8, "merger_agreement": 6, "corporate_record": 5, "correspondence": 6, "insurance_claim": 5}


def test_documents_are_a_fixed_dev_list():
    spec = load_run_spec(SPEC)
    ids = read_id_list(IDS)
    assert len(ids) == len(set(ids)) == sum(QUOTA.values()) == 30
    dev = set(read_id_list(SPLITS / "dev.ids"))
    assert set(ids) <= dev  # dev only; tuning documents are not excluded on purpose
    # The exclude file is the complement of the list in the corpus, so the draw is exactly the list.
    corpus = dev | set(read_id_list(SPLITS / "dev.exclude.ids"))
    excluded = set(read_id_list(ROOT / spec.dataset.exclude_ids_file))
    assert excluded == corpus - set(ids)
    assert spec.dataset.exclude_ids_file == "config/runs/verification/live-dev-rc17.exclude.ids"
    classes = {}
    for line in (SPLITS / "assignments.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        classes[row["id"]] = row["doc_class"]
    assert Counter(classes[i] for i in ids) == QUOTA
    assert {b["doc_class"]: b["count"] for b in spec.dataset.strata["buckets"]} == QUOTA


def test_labels_trace_spend_and_mock():
    spec = load_run_spec(SPEC)
    assert spec.run_id == "live-verify-dev-rc17" and spec.task == "pipeline"
    assert spec.dataset.staged_overlay == "9.3.1-rc.17"
    assert spec.dataset.interim_labels is False and spec.dataset.near_gold_labels is False
    assert spec.dataset.revision == FAMILY_HF_TEXT_REVISION and spec.dataset.split == "all"
    assert spec.dataset.require_task_gt is True and spec.dataset.task_gt_min_field_labels == 2
    assert spec.trace.sink == "none"  # spans mirror locally only; no hosted sink
    assert spec.job.mock is False
    assert spec.job.api_cost_cap_usd == 3
    assert spec.job.max_wall_seconds == 3600
    assert spec.job.concurrency == 4


def test_pipeline_settings_are_slice_0100s():
    spec, base = load_run_spec(SPEC), load_run_spec(SLICE)
    assert spec.prompt == base.prompt
    assert spec.prompt["agents"]["contracts_specialist"]["file"] == "contracts_specialist_condensed_v4"
    assert spec.profile == base.profile
    assert spec.engine == base.engine and spec.engine.kind == "openrouter"
    assert spec.agent_routes == base.agent_routes and spec.agent_knobs == base.agent_knobs
    assert spec.confidence == base.confidence and spec.reviewer == base.reviewer
    for key in ("mode", "max_retries", "fail_fast", "require_expanded_inputs", "blind_routing",
                "long_document_head", "schema_guide", "subclass_schemas"):
        assert getattr(spec.job, key) == getattr(base.job, key), key
    # The governor budgets this spec names match the slice's (later slice-only keys may be added there).
    raw = yaml.safe_load(SPEC.read_text(encoding="utf-8"))["job"]["governor"]
    base_raw = yaml.safe_load(SLICE.read_text(encoding="utf-8"))["job"]["governor"]
    assert raw == {key: base_raw[key] for key in raw}
