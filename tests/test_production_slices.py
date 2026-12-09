"""Production slice configs: nested, held-out, r3 settings, and Modal job-host twins."""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox import staged_overlay
from mailroom_sandbox.corpus import prepare_subset, read_id_list
from mailroom_sandbox.job.spec import FAMILY_HF_REVISION, FAMILY_HF_TEXT_REVISION, load_run_spec

ROOT = Path(__file__).resolve().parents[1]
PROD = ROOT / "config" / "runs" / "production"
R3 = ROOT / "config" / "runs" / "pipeline-qwen-flash-25-fit-r3.yaml"
EXCLUDED = ROOT / "config" / "production" / "excluded-ids.txt"
LINEAGE = ROOT / "config" / "prompts" / "specialist_condensed_lineage.yaml"

SIZES = ("0100", "0250", "0500")
SLICES = [f"slice-{s}" for s in SIZES] + ["slice-full"]
TWINS = [f"slice-{s}-modal-host" for s in SIZES]
# The v9.3 cache: the slices read the header-restored text (FAMILY_HF_TEXT_REVISION), whose rows, ids and
# labels are v9.3's, and the ranked draw keys on filename and id, so the draw is the same on either text.
CACHE_REL = f"data/cache/Lucius-Morningstar__mailroom-dataset__{FAMILY_HF_REVISION[:12]}/ground_truth_all.jsonl"
# Requested per-class counts (contract, corporate, correspondence, insurance, merger).
COUNTS = {
    "0100": (18, 14, 30, 33, 5),
    "0250": (45, 34, 76, 83, 12),
    "0500": (91, 68, 151, 167, 23),
}
CLASSES = ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement")
CAPS = {"0100": 2, "0250": 5, "0500": 10, "full": 70}
WALL = {"0100": 7200, "0250": 10800, "0500": 14400, "full": 86400}


def _load(name: str):
    return load_run_spec(PROD / f"{name}.yaml")


def _raw(name: str) -> dict:
    return yaml.safe_load((PROD / f"{name}.yaml").read_text(encoding="utf-8"))


def _cache_path() -> Path | None:
    env = os.environ.get("SANDBOX_DATASET_CACHE")
    path = Path(env).expanduser() if env else ROOT / CACHE_REL
    return path if path.is_file() else None


def _draw(name: str, tmp_path: Path, exclude_file: Path | None = None) -> list[dict]:
    cache = _cache_path()
    if cache is None:
        pytest.skip("cached ground_truth_all.jsonl not present (set SANDBOX_DATASET_CACHE)")
    update = {"provider": "file", "local_path": str(cache), "interim_labels": False, "staged_overlay": None}
    if exclude_file is not None:
        update["exclude_ids_file"] = str(exclude_file)
    ds = _load(name).dataset.model_copy(update=update)
    dest = tmp_path / f"{name}.jsonl"
    prepare_subset(ds, dest)
    with dest.open(encoding="utf-8") as fh:  # not splitlines(): doc_text may hold U+2028
        return [json.loads(line) for line in fh if line.strip()]


def test_coverage_smoke_parks_caveats_for_every_live_class():
    spec = load_run_spec(ROOT / "config/runs/live-smoke-rc13-coverage.yaml")
    for doc_class in CLASSES:
        assert spec.confidence["by_class"][doc_class]["caveat_acceptance_parks"] is True
    assert "caveat_acceptance_parks" not in load_run_spec(R3).confidence["by_class"]["merger_agreement"]


def test_slices_validate_and_share_settings():
    r3 = load_run_spec(R3)
    frontrunners = {a: row["frontrunner"] for a, row in yaml.safe_load(LINEAGE.read_text())["agents"].items()}
    for name in SLICES + TWINS:
        spec = _load(name)
        size = name.split("-")[1]
        # a re-run of a slice takes the next "-r<N>" (docs/runbooks/production-slices.md, fresh run id)
        assert re.fullmatch(rf"production-{re.escape(name)}(?:-r[2-9]|-r[1-9]\d+)?", spec.run_id), spec.run_id
        assert spec.task == "pipeline"
        assert spec.job.blind_routing is True
        assert spec.job.mock is False
        # Production scores against the newest pinned staged v10 overlay (docs/staged-label-overlay.md),
        # which already merges the interim and near-gold layers. Preflight's label_overlay check
        # refuses any other cut, so pinning a newer cut must move every slice with it.
        assert spec.dataset.staged_overlay == staged_overlay.latest()
        assert spec.dataset.interim_labels is False and spec.dataset.near_gold_labels is False
        assert spec.dataset.require_task_gt is True
        # Contracts without CUAD truth qualify on the gate's min_labelled field labels (SHF-016 scores them).
        assert spec.dataset.task_gt_min_field_labels == 2
        # Slices read the v9.3 rows and labels with the correspondence email headers restored (the
        # text amendment); r3 (the tuning source) stays on the revision it was measured against.
        assert spec.dataset.revision == FAMILY_HF_TEXT_REVISION
        assert spec.dataset.repo == r3.dataset.repo and spec.dataset.config == "ground_truth"
        assert spec.dataset.sample_seed == 3302
        assert spec.dataset.exclude_ids_file == "config/production/excluded-ids.txt"
        assert spec.dataset.draw == "ranked"
        # r3's prompts, with every condensed specialist at its adopted lineage frontrunner
        # (correspondence moved to v3 after its paired A/B, #306), plus the contracts specialist,
        # named since condensed v3 replaced the code-default v33_simplified (2026-11-29). From rc.17
        # it is the candidate v4: v3 with the labeling guide's effective_date rule, which rc.17 scores.
        assert spec.prompt["default"] == r3.prompt["default"]
        assert set(spec.prompt["agents"]) == set(r3.prompt["agents"]) | {"contracts_specialist"}
        assert spec.prompt["agents"]["contracts_specialist"] == {
            "source": "local", "file": "contracts_specialist_condensed_v4"}
        for agent, entry in spec.prompt["agents"].items():
            if agent == "contracts_specialist":
                continue
            assert entry == {**r3.prompt["agents"][agent], "file": frontrunners.get(agent, entry["file"])}, agent
            assert entry["file"] == frontrunners.get(agent, r3.prompt["agents"][agent]["file"]), agent
        # r3 stays the measured baseline. The slices park an arbiter accept_with_caveats
        # (HF-034) on the classes whose caveat archives scored under 0.90.
        expected = copy.deepcopy(r3.confidence)
        by_class = expected.setdefault("by_class", {})
        for name in CLASSES:
            by_class[name] = {**(by_class.get(name) or {}), "caveat_acceptance_parks": True}
        # Insurance claims archive only at extraction confidence 0.96 or above (HF-035).
        by_class["insurance_claim"]["archive_min_extraction_confidence"] = 0.96
        by_class["insurance_claim"]["archive_floor_model"] = "qwen/qwen3.7-flash"  # its calibration model
        # The flash sorter calibration certifies insurance_claim sorter_high 0.95 (HF-037).
        by_class["insurance_claim"]["sorter_high"] = 0.95
        # No verification retry for every class (owner decision, 2026-12-01; the merger entry repeats
        # it because a class entry overrides the global keys; test_production_retry_budget).
        expected.update(judge_max_passes=1, arbiter_retry_max=0, judge_exhausted_to_arbiter=False)
        by_class["merger_agreement"].update(judge_max_passes=1, arbiter_retry_max=0)
        assert spec.confidence == expected
        # Reviewer: question set 3.3.0 on jev-1.14 since 2026-12-01 (r3 ran v2 on Luna).
        assert (spec.reviewer.model, spec.reviewer.questions) == ("typesafe/jev-1.14", "reviewer_decisions_v3.5.0")
        # Calibrated on reviewer-calibration-jev-1.14-v3.3.0: every class at its point cutoff (owner decision).
        # reviewer-calibration-jev-1.14-v3.5.0 cutoffs (3.5.0 promoted 2026-12-01)
        assert spec.reviewer.classes == {"contract": 0.52, "corporate_record": 0.66, "correspondence": 0.63,
                                         "insurance_claim": 0.77, "merger_agreement": 0.95}
        assert spec.agent_routes == r3.agent_routes
        # No input-length knob: API readers keep their fitted window (r3 pinned sorter/intake at 600,000).
        assert spec.agent_knobs == {}
        assert spec.engine.kind == "openrouter" and spec.engine.model == r3.engine.model
        assert (spec.trace.sink, spec.trace.environment) == (r3.trace.sink, r3.trace.environment)
        assert spec.job.require_expanded_inputs is True
        assert spec.job.api_cost_cap_usd == CAPS[size]
        assert spec.job.max_wall_seconds == WALL[size]
        assert spec.job.cost_cap_usd is not None
        assert spec.job.concurrency == 10
        assert spec.job.long_document_head is True


def test_the_jev_reviewer_calibration_run_matches_the_slices_reviewer():
    """The slices' per-class cutoffs are placeholders until this run calibrates them on the
    runbook-v2 calibration set: same reviewer, same questions, never a heldout or dev document."""
    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1]
    cal = load_run_spec(root / "config/runs/reviewer-calibration-jev-1.14-v3.5.0.yaml")
    slice_ = _load("slice-0100")
    assert cal.task == "sorter_reviewer"
    assert (cal.reviewer.model, cal.reviewer.questions, cal.reviewer.max_input_chars) == (
        slice_.reviewer.model, slice_.reviewer.questions, slice_.reviewer.max_input_chars)
    assert cal.dataset.exclude_ids_file == "config/splits/runbook-v2/calibration.exclude.ids"
    assert cal.job.api_cost_cap_usd and cal.job.max_wall_seconds
    assert cal.reviewer.gate_signal == slice_.reviewer.gate_signal
    # The handoff is the production sorter on the same documents, text and labels.
    sorter = load_run_spec(root / "config/runs/reviewer-calibration-jev-1.14-v3.3.0-sorter.yaml")
    assert cal.reviewer.handoff_run == sorter.run_id and sorter.task == "isolated"
    assert sorter.engine.model == slice_.engine.model and sorter.prompt["default"] == slice_.prompt["default"]
    # Step 1 ran with the 600,000-character sorter pin the slices dropped on 2026-12-01; it changes only
    # the one calibration document over 600,000 characters (DOC-ff5ae81f25794ea3), which has no handoff.
    assert sorter.agent_knobs == {"sorter": {"max_input_chars": 600000}} and slice_.agent_knobs == {}
    # The calibration ran on 9.3.1-rc.18 (its run lock keeps that cut). The slices moved to rc.19, which
    # changes 42 calibration cells, all contract and merger signatories, term_length and renewal_terms
    # (docs/staged-label-overlay.md); the cutoffs stay rc.18-calibrated until a rerun on rc.19.
    calibrated_on = {"9.3.1-rc.18": "9.3.1-rc.19"}
    for spec in (cal, sorter):
        assert spec.dataset.revision == slice_.dataset.revision
        assert (spec.dataset.staged_overlay == slice_.dataset.staged_overlay
                or calibrated_on.get(spec.dataset.staged_overlay) == slice_.dataset.staged_overlay)
        assert spec.dataset.exclude_ids_file == cal.dataset.exclude_ids_file and spec.dataset.limit is None
    sets = {json.loads(line)["id"]: json.loads(line)["set"] for line in
            (root / "config/splits/runbook-v2/assignments.jsonl").read_text().splitlines() if line.strip()}
    excluded = set((root / cal.dataset.exclude_ids_file).read_text().split())
    assert {sets[i] for i in sets if i not in excluded} == {"calibration"}


def test_slice_strata_match_the_plan():
    for size, counts in COUNTS.items():
        spec = _load(f"slice-{size}")
        buckets = {b["doc_class"]: b["count"] for b in spec.dataset.strata["buckets"]}
        assert buckets == dict(zip(CLASSES, counts, strict=True))
        assert spec.dataset.limit is None
    full = _load("slice-full")
    assert full.dataset.strata is None and full.dataset.limit is None


def test_slices_nest(tmp_path):
    ids = {size: {r["id"] for r in _draw(f"slice-{size}", tmp_path)} for size in SIZES}
    assert ids["0100"] < ids["0250"] < ids["0500"]
    for size, counts in COUNTS.items():
        assert len(ids[size]) == sum(counts)


def test_slices_hold_out_tuning_documents(tmp_path):
    excluded = set(read_id_list(EXCLUDED))
    assert excluded
    for size in SIZES:
        drawn = {r["id"] for r in _draw(f"slice-{size}", tmp_path)}
        assert not drawn & excluded


def test_modal_twins_differ_only_in_mode_and_id():
    for size in SIZES:
        base, twin = _raw(f"slice-{size}"), _raw(f"slice-{size}-modal-host")
        assert twin["run_id"] == f"production-slice-{size}-modal-host"
        assert twin["job"]["mode"] == "modal"
        assert twin["engine"]["kind"] == "openrouter"
        for doc in (base, twin):
            doc.pop("run_id")
            doc["job"].pop("mode")
        assert base == twin


def test_slices_survive_an_exclusion_list_update(tmp_path):
    """Adding tuning ids that a slice did not draw leaves that slice and the nesting intact (review C1)."""
    before = {size: {r["id"] for r in _draw(f"slice-{size}", tmp_path)} for size in SIZES}
    full = {r["id"] for r in _draw("slice-full", tmp_path)}
    new_tuning = sorted(full - before["0500"])[:60]
    grown = tmp_path / "excluded-grown.txt"
    grown.write_text(EXCLUDED.read_text(encoding="utf-8") + "\n".join(new_tuning) + "\n", encoding="utf-8")
    after = {size: {r["id"] for r in _draw(f"slice-{size}", tmp_path, grown)} for size in SIZES}
    assert after == before


@pytest.mark.parametrize("name", TWINS)
def test_modal_host_twin_preflights_except_for_credentials(name, monkeypatch):
    """#308: a twin's only engine errors offline are the missing OpenRouter key."""
    from mailroom_sandbox.job import preflight

    spec = _load(name)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    errors = preflight._engine_errors(spec)
    assert errors and all("OPENROUTER_API_KEY" in e for e in errors), errors
    assert not any("not supported for modal jobs" in e for e in errors)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert preflight._engine_errors(spec) == []
    assert preflight._modal_check(spec)


def test_slice_0200_is_the_subclass_stratified_core_draw():
    """The 200 slice shares the ladder's settings; only its draw, floor, id, slice tag and caps differ."""
    base, core = _raw("slice-0250"), _raw("slice-0200")
    ds_base, ds_core = base.pop("dataset"), core.pop("dataset")
    assert core.pop("run_id") == "production-slice-0200" and base.pop("run_id") == "production-slice-0250"
    assert core["job"].pop("api_cost_cap_usd") == 4 and base["job"].pop("api_cost_cap_usd") == 5
    core_tags, base_tags = core["trace"].pop("tags"), base["trace"].pop("tags")
    assert core_tags == [*base_tags[:-1], "slice-0200"] and base_tags[-1] == "slice-0250"
    assert core == base
    assert ds_core.pop("min_labelled_units") == 3
    buckets = ds_core.pop("strata")["buckets"]
    ds_base.pop("strata")
    assert ds_core == ds_base
    assert [b["doc_class"] for b in buckets] == list(CLASSES)
    assert {b["doc_class"]: b["count"] for b in buckets} == dict(zip(CLASSES, (35, 26, 61, 69, 9), strict=True))
    for b in buckets:  # each class bucket is exactly its subclass quotas
        assert sum(sb["count"] for sb in b["sub_buckets"]) == b["count"], b["doc_class"]
    assert sum(len(b["sub_buckets"]) for b in buckets) == 50
    assert _load("slice-0200").dataset.limit is None


def test_slice_0200_draws_200_documents(tmp_path):
    # _draw scores on Hub labels (CI has no staged overlay cut), where the floor of 3 would judge
    # other labels than the run's; the floor itself is covered in tests/test_labelled_floor.py.
    cache = _cache_path()
    if cache is None:
        pytest.skip("cached ground_truth_all.jsonl not present (set SANDBOX_DATASET_CACHE)")
    ds = _load("slice-0200").dataset.model_copy(update={
        "provider": "file", "local_path": str(cache), "interim_labels": False, "staged_overlay": None,
        "min_labelled_units": None})
    prepare_subset(ds, tmp_path / "s200.jsonl")
    with (tmp_path / "s200.jsonl").open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    assert len(rows) == 200 and len({r["id"] for r in rows}) == 200
    assert not {r["id"] for r in rows} & set(read_id_list(EXCLUDED))


def test_slices_guide_every_class_schema():
    # The specialists and the judge read the labeling-guide field conventions for every guided class.
    for path in sorted(PROD.glob("slice-*.yaml")):
        spec = load_run_spec(path)
        assert spec.job.schema_guide is True, path.name
        agents = yaml.safe_load(path.read_text(encoding="utf-8"))["prompt"]["agents"]
        assert agents["contracts_specialist"]["file"] == "contracts_specialist_condensed_v4", path.name


#: Slices that had not run when the cost audit (2026-12-01) added the sorter ceiling and spend tripwire
#: (slice-0100 is production-slice-0100-r4, not yet run; the finished r3 run keeps its own lock).
COST_GOVERNED = ["slice-0100", "slice-0200", "slice-0250", "slice-0500", "slice-full",
                 "slice-0100-modal-host", "slice-0250-modal-host", "slice-0500-modal-host"]


@pytest.mark.parametrize("name", COST_GOVERNED)
def test_unrun_slices_carry_the_sorter_ceiling_and_the_spend_tripwire(name):
    governor = _load(name).job.governor
    assert governor.sorter_ceiling == 0.95
    assert governor.spend_usd == 1.0  # above the largest drawn merger's deepest path (about $0.62)
    # The call budgets are unchanged.
    assert (governor.retries, governor.calls, governor.calls_by_class) == (4, 20, {"merger_agreement": 24})
    assert (governor.near_empty_chars, governor.link_duplicates) == (0, False)


def test_api_readers_are_never_narrowed_below_the_models_window():
    """Input limits apply on Modal/vLLM only, never on an API route. There the sorter and intake read
    each document in one call and never window, so a budget under the model's window fails every
    longer document (WholeDocumentTooLong). The 600,000-character sorter/intake pin predates sorter
    context fit (2026-11-18) and failed a 630,961-character calibration document on qwen3.7-flash's
    1M-token window. Every context-fitted API reader keeps its fitted budget."""
    from mailroom_sandbox.overlay import build_merged_taxonomy, load_profile

    root = Path(__file__).resolve().parents[1] / "config/runs/production"
    specs = sorted(root.glob("*.yaml"))
    assert specs
    for path in specs:
        spec = _load(path.stem)
        tax = build_merged_taxonomy(load_profile(spec.profile), model_override=spec.engine.model,
                                    agent_routes=spec.agent_routes, agent_knobs=spec.agent_knobs)
        applied = tax["context_fit"]["applied"]
        assert {"sorter", "intake"} <= set(applied), path.name
        for reader, fit in applied.items():
            budget = tax["agents"][reader]["max_input_chars"]
            assert budget >= fit["after"], (path.name, reader, budget, fit["after"])
