"""The hotfix archive, the fix families and the guards that keep the hotfix list from growing back.

Retired fixes move to ``config/hotfix_archive.yaml`` (never reused, still resolvable from a lock);
the live list is grouped into fixes and families (``vendor_hotfixes.fixes``); a ratchet and a stack
allowlist make a new fix or a new layer on an already-wrapped function a deliberate, reviewed change.
"""

from __future__ import annotations

import collections
import re

import pytest

from mailroom_sandbox import hotfix_archive, scoring_hotfixes, staged_overlay
from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.paths import repo_root

#: The live fix count after the 2026-12-02 consolidation. Lower it when a fix is retired; raising it
#: is a reviewed decision (retire or merge a fix first where you can).
MAX_FIXES = 39

#: Vendored functions wrapped by more than one fix, with those fixes. A new fix that wraps one of
#: these, or a second fix on any other function, must be merged into the fix already there (a new
#: step of it) or added here in a reviewed change: stacked wrappers are where hotfixes broke each other.
STACKS = {
    "agents.intake:IntakeAgent.intake_run": {"HF-003", "HF-032"},
    "agents.judge:CompletenessJudge.judge_completeness": {"HF-002", "HF-039", "HF-041", "HF-042", "HF-059"},
    "graph.build_graph:judge_verify_node": {"HF-025", "HF-061"},
    "graph.routing:after_arbiter": {"HF-014", "HF-034"},
    "graph.routing:after_extraction": {"HF-035", "HF-038"},
    "graph.routing:after_judge": {"HF-011", "HF-040", "HF-053", "HF-055"},
}


def test_the_archive_loads_and_names_each_entry_by_kind():
    archive = hotfix_archive.retired()
    assert {"HF-030", "HF-031", "HF-049", "SHF-014"} <= set(archive)
    for fix_id, entry in archive.items():
        assert fix_id.startswith("HF-" if entry.kind == "pipeline" else "SHF-")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry.retired) and entry.reason
        assert all(re.fullmatch(r"[0-9a-f]{64}", sha) for _, sha in entry.targets)
        # The lock's spelling (vendor_hotfixes.describe: module.qualname), so an entry matches a lock row.
        assert all(":" not in target and "." in target for target, _ in entry.targets)
        assert all(key.split(".", 1)[0] in {"job", "confidence"} for key in entry.spec_keys)


def test_a_retired_id_is_never_registered_again():
    live = {f.id for f in vh.HOTFIXES} | {f.fix for f in vh.HOTFIXES}
    assert not live & hotfix_archive.retired_ids("pipeline")
    scoring = {f.id for f in scoring_hotfixes.HOTFIXES}
    assert not scoring & hotfix_archive.retired_ids("scoring")


def test_describe_dropped_explains_only_archived_ids():
    note = hotfix_archive.describe_dropped(["HF-030", "HF-999"])
    assert note.startswith("HF-030 retired 2026-12-02:") and "HF-999" not in note
    assert hotfix_archive.describe_dropped(["HF-999"]) == ""


@pytest.mark.parametrize(("job", "confidence", "fix_id"), [
    ({"merger": {"subclass_fields": True}}, {}, "HF-030"),
    ({}, {"park_below_floor_after_reread": True}, "HF-049"),
    ({}, {"by_class": {"contract": {"park_below_floor_after_reread": False}}}, "HF-049"),
])
def test_a_spec_that_turns_on_a_retired_fix_is_refused(job, confidence, fix_id):
    from types import SimpleNamespace

    spec = SimpleNamespace(job=SimpleNamespace(merger=job.get("merger")), confidence=confidence)
    errors = hotfix_archive.spec_errors(spec)
    assert len(errors) == 1 and f"is the switch of {fix_id}" in errors[0] and hotfix_archive.ARCHIVE_FILE in errors[0]
    clean = SimpleNamespace(job=SimpleNamespace(merger=None), confidence={"judge_reasoning_first": True})
    assert hotfix_archive.spec_errors(clean) == []


def test_every_step_has_a_family_and_every_fix_one_family():
    assert all(step.family in vh.FAMILIES for step in vh.HOTFIXES), [s.id for s in vh.HOTFIXES if s.family not in vh.FAMILIES]
    fixes = vh.fixes()  # raises when a fix's steps disagree on the family
    assert set(vh.FAMILIES) == {entry["family"] for entry in fixes.values()}
    for fix_id, entry in fixes.items():
        assert fix_id in entry["steps"], f"{fix_id}: a fix is named after one of its own steps"


def test_the_live_fix_count_does_not_grow():
    count = len(vh.fixes())
    assert count <= MAX_FIXES, (f"{count} live fixes > {MAX_FIXES}: retire or merge one (config/hotfix_archive.yaml), "
                                "or raise MAX_FIXES in a reviewed change")


def test_no_new_fix_stacks_on_a_wrapped_function():
    by_target: dict[str, set[str]] = collections.defaultdict(set)
    for step in vh.HOTFIXES:
        by_target[f"{step.module}:{step.attr}"].add(step.fix)
    stacks = {target: fixes for target, fixes in by_target.items() if len(fixes) > 1}
    grown = {t: sorted(f - STACKS.get(t, set())) for t, f in stacks.items() if not f <= STACKS.get(t, set())}
    assert not grown, f"new fixes stacked on a wrapped function (merge them into the fix already there): {grown}"


def test_the_runnable_overlay_floor_refuses_older_label_revisions():
    floor = staged_overlay.runnable_from()
    assert floor == "9.3.1-rc.18"
    assert staged_overlay.runnable_error("9.3.1-rc.18") is None
    error = staged_overlay.runnable_error("9.3.1-rc.17")
    assert error and "runnable_from 9.3.1-rc.18" in error


def test_a_floor_that_is_not_pinned_is_refused(tmp_path):
    pins = (repo_root() / staged_overlay.PINS_FILE).read_text(encoding="utf-8")
    bad = tmp_path / "pins.yaml"
    bad.write_text(pins.replace("runnable_from: 9.3.1-rc.18", "runnable_from: 9.3.1-rc.99"), encoding="utf-8")
    with pytest.raises(staged_overlay.StagedOverlayError, match="not a pinned version"):
        staged_overlay.runnable_from(bad)


def test_preflight_refuses_a_stale_overlay_or_a_retired_switch_before_identity_checks():
    from types import SimpleNamespace

    from mailroom_sandbox.job.preflight import _retired_failure

    def spec(overlay, merger=None):
        return SimpleNamespace(dataset=SimpleNamespace(staged_overlay=overlay),
                               job=SimpleNamespace(merger=merger), confidence={})

    report: dict = {"status": "prepared", "checks": []}
    assert _retired_failure(spec("9.3.1-rc.18"), report) is None and report["status"] == "prepared"
    stale: dict = {"status": "prepared", "checks": []}
    assert _retired_failure(spec("9.3.1-rc.14"), stale) is stale and stale["status"] == "failed"
    assert {c["name"]: c["ok"] for c in stale["checks"]} == {"retired_hotfixes": True, "runnable_overlay": False}
    retired: dict = {"status": "prepared", "checks": []}
    assert _retired_failure(spec(None, merger={"subclass_fields": True}), retired) is retired
    assert {c["name"]: c["ok"] for c in retired["checks"]} == {"retired_hotfixes": False, "runnable_overlay": True}


#: sha256 of config/extraction/merger_section_rules.json. The file is kept only so a retired merger
#: spec (HF-030) still hashes as it was locked; an edit would silently change those specs' hashes.
MERGER_SECTION_RULES_SHA256 = "fd2ce46281dcf3abdfb8fd87266dd152286660cc012f6c17fe612fbc22639263"


def test_the_retired_merger_rules_file_is_frozen():
    import hashlib

    from mailroom_sandbox.job.spec import MERGER_SECTION_RULES

    assert hashlib.sha256(MERGER_SECTION_RULES.read_bytes()).hexdigest() == MERGER_SECTION_RULES_SHA256


@pytest.mark.parametrize("case", ["retired_switch", "stale_overlay"])
def test_a_refused_spec_never_writes_a_lock(case, tmp_path, monkeypatch):
    """End to end through preflight: the refusal comes before any lock is prepared."""
    from mailroom_sandbox.job import preflight
    from mailroom_sandbox.job.spec import MergerReadsSpec, load_run_spec, run_dir

    monkeypatch.setenv("MAILROOM_BASE_DIR", str(tmp_path))
    spec = load_run_spec("config/runs/examples/pipeline-openrouter.yaml")
    spec.job.mock = True
    if case == "retired_switch":
        spec.job.merger = MergerReadsSpec(subclass_fields=True)
        check = "retired_hotfixes"
    else:
        spec.dataset.staged_overlay = "9.3.1-rc.17"
        check = "runnable_overlay"
    run_id = f"archive-refusal-{case}"
    report = preflight.preflight(spec, run_id=run_id, offline=True)
    failed = {c["name"] for c in report["checks"] if not c["ok"]}
    assert report["status"] == "failed" and failed == {check}
    assert str(run_dir(run_id)).startswith(str(tmp_path))
    assert not (run_dir(run_id) / "spec.lock.json").exists()
