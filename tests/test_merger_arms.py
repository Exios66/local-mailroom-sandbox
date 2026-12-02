"""Phase 5 part 2: the sorter head-read arms, the preflight merger_reads block and the retired merger arm.

Plan: docs/design/plans/2026-11-27-phase5-merger-maud.md (Task 8); design part 8.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox import merger_reads
from mailroom_sandbox.job import preflight
from mailroom_sandbox.job.spec import load_run_spec as load_spec

RUNS = Path("config/runs")
SPLIT = Path("config/splits/runbook-v2")


def _flat(value, prefix: str = "") -> dict[str, object]:
    if isinstance(value, dict):
        out: dict[str, object] = {}
        for key, inner in value.items():
            out.update(_flat(inner, f"{prefix}{key}."))
        return out
    return {prefix[:-1]: value}


def spec_diff(a: str, b: str) -> set[str]:
    """Dotted keys whose value differs between two run configs (a key in one only counts)."""
    fa, fb = (_flat(yaml.safe_load(Path(p).read_text())) for p in (a, b))
    keys = set(fa) | set(fb)
    # A whole sub-block present on one side only is reported once, at its top key.
    collapsed = {k for k in keys if fa.get(k, object()) != fb.get(k, object())}
    return {k if not any(k.startswith(p + ".") for p in ("job.merger",)) else "job.merger" for k in collapsed}


def _ids(path: Path) -> set[str]:
    return {line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}


def test_the_retired_merger_arm_still_parses_but_preflight_refuses_it():
    """HF-030 is retired (config/hotfix_archive.yaml): the old arm keeps its identity, never runs."""
    from mailroom_sandbox import hotfix_archive

    spec = load_spec(RUNS / "p5-s2-merger-reads.yaml")
    assert spec.job.merger.model_dump() == {"subclass_fields": True, "question_groups": True, "gap_retry": True,
                                            "groups": 3}
    errors = hotfix_archive.spec_errors(spec)
    assert len(errors) == 1 and "job.merger is the switch of HF-030" in errors[0]
    assert hotfix_archive.spec_errors(load_spec(RUNS / "p4-s1-verify-gov-off.yaml")) == []


def test_the_sorter_arms_differ_only_in_the_head_switch():
    assert spec_diff(RUNS / "p5-s2-head-sorter-off.yaml", RUNS / "p5-s2-head-sorter-on.yaml") == {
        "run_id", "job.long_document_head", "trace.tags"}
    off, on = (load_spec(RUNS / f"p5-s2-head-sorter-{s}.yaml") for s in ("off", "on"))
    assert off.job.long_document_head is False and on.job.long_document_head is True
    assert on.task == "isolated"        # the sorter alone: one read per document, no graph extraction
    assert on.job.api_cost_cap_usd and on.job.max_wall_seconds


def test_the_sorter_arms_draw_only_documents_over_the_threshold_from_dev():
    manifest = json.loads((SPLIT / "dev-long.json").read_text())
    long_ids, dev = _ids(SPLIT / "dev-long.ids"), _ids(SPLIT / "dev.ids")
    universe = dev | _ids(SPLIT / "dev.exclude.ids")
    assert long_ids and long_ids <= dev
    assert _ids(SPLIT / "dev-long.exclude.ids") == universe - long_ids
    assert manifest["threshold"] == merger_reads.HEAD_THRESHOLD
    assert set(manifest["chars"]) == long_ids and min(manifest["chars"].values()) > merger_reads.HEAD_THRESHOLD
    for side in ("off", "on"):
        ds = yaml.safe_load((RUNS / f"p5-s2-head-sorter-{side}.yaml").read_text())["dataset"]
        assert ds["exclude_ids_file"] == str(SPLIT / "dev-long.exclude.ids")
        assert ds["limit"] == len(long_ids) and ds["revision"] == manifest["revision"]
        # Neither arm refuses a document (HF-010) the other reads: both finish the same documents.
        knobs = yaml.safe_load((RUNS / f"p5-s2-head-sorter-{side}.yaml").read_text())["agent_knobs"]
        assert knobs["sorter"]["max_input_chars"] > max(manifest["chars"].values())


def _rows() -> list[dict]:
    long_merger = "AGREEMENT AND PLAN OF MERGER\n" + "Filler clause of the agreement.\n" * 12_000
    assert len(long_merger) > merger_reads.HEAD_THRESHOLD
    return [{"id": "m1", "expected_doc_class": "merger_agreement", "doc_text": long_merger},
            {"id": "c1", "expected_doc_class": "contract", "doc_text": "short contract"}]


def _zero_judge(spec):
    spec.confidence = {**spec.confidence, "by_class": {"merger_agreement": {"judge_max_passes": 0}}}
    return spec


def test_preflight_reports_the_head_switch_and_the_whole_read_estimate():
    on = load_spec(RUNS / "p4-s1-verify-gov-off.yaml")
    on.job.long_document_head = True
    block = preflight.merger_reads_block(on, _rows())
    base = preflight.merger_reads_block(load_spec(RUNS / "p4-s1-verify-gov-off.yaml"), _rows())
    assert block["switches"] == {"long_document_head": True} and base["switches"] == {"long_document_head": False}
    per = block["estimate"]["per_merger"]
    assert set(per) == {"sorter", "intake", "extract", "total"} and per["extract"] == 1
    assert per["total"] == pytest.approx(per["sorter"] + per["intake"] + 1, abs=1e-3)
    assert base["estimate"]["per_merger"]["total"] == 3 and block["errors"] == base["errors"] == []


def test_preflight_refuses_a_merger_judge_at_zero_now_that_nothing_honours_it():
    block = preflight.merger_reads_block(_zero_judge(load_spec(RUNS / "p4-s1-verify-gov-off.yaml")), _rows())
    assert block["errors"] and "HF-030" in block["errors"][0] and "retired" in block["errors"][0]


def test_a_run_with_no_merger_and_no_switch_gets_no_block():
    spec = load_spec(RUNS / "p5-s2-head-sorter-off.yaml")
    assert preflight.merger_reads_block(spec, [{"id": "c1", "expected_doc_class": "contract", "doc_text": "x"}]) is None


def test_a_resume_of_a_lock_with_a_retired_fix_names_its_archive_entry():
    from mailroom_sandbox import vendor_hotfixes
    from mailroom_sandbox.job.preflight import _hotfix_change, _hotfix_drift_detail

    now = vendor_hotfixes.describe()
    # A lock in the 6cc8f74 shape: steps carry no ``fix`` key, and HF-030 was still registered.
    steps = [{k: v for k, v in f.items() if k != "fix"} for f in now["fixes"]]
    older = {**now, "fixes": [*steps, {"id": "HF-030", "target": "x", "source_sha256": "0" * 64}]}
    change = _hotfix_change(older, now)
    assert change.startswith("dropped HF-030; archived: HF-030 retired 2026-12-02:")
    assert "changed" not in change  # grouping steps into fixes is not a fingerprint change
    detail = _hotfix_drift_detail({"vendor_hotfixes": older}, None)
    assert "HF-030 retired" in detail and "--force" in detail
    assert "HF-030" not in {f["id"] for f in now["fixes"]}


def test_a_refused_merger_judge_stops_preflight_before_the_lock():
    class Store:
        def dataset_rows(self):
            return _rows()

    report: dict = {"status": "prepared", "checks": []}
    zero = _zero_judge(load_spec(RUNS / "p4-s1-verify-gov-off.yaml"))
    assert preflight._record_merger_reads(report, zero, Store()) is False
    assert report["status"] == "failed" and report["checks"][-1]["name"] == "merger_reads"
    ok: dict = {"status": "prepared", "checks": []}
    assert preflight._record_merger_reads(ok, load_spec(RUNS / "p4-s1-verify-gov-off.yaml"), Store()) is True
    assert ok["status"] == "prepared" and ok["merger_reads"]["estimate"]["mergers"] == 1


def test_the_merger_judge_refusal_holds_when_the_estimate_raises():
    class Broken:
        def dataset_rows(self):
            raise RuntimeError("no rows")

    report: dict = {"status": "prepared", "checks": []}
    zero = _zero_judge(load_spec(RUNS / "p4-s1-verify-gov-off.yaml"))
    assert preflight._record_merger_reads(report, zero, Broken()) is False
    assert report["status"] == "failed" and "HF-030" in report["checks"][-1]["detail"]
