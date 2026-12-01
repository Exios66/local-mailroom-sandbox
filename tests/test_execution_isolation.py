"""Shared runtime ownership rejects direct evals before they can activate another profile."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from mailroom_sandbox import execution, runtime
from mailroom_sandbox.eval import runners


@pytest.mark.parametrize("name", ["run_isolated_eval", "run_sorter_eval", "run_extract_eval", "run_chained_eval",
                                  "run_local_vs_api_eval", "run_sorter_vs_modernbert_eval", "run_pipeline_eval",
                                  "activate", "locked_runtime"])
def test_a_concurrent_direct_entry_point_cannot_mutate_a_jobs_runtime(name):
    before = runtime.active()
    call = getattr(runtime, name) if name in {"activate", "locked_runtime"} else getattr(runners, name)
    with execution.exclusive_run("locked-job"), ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(call)
        with pytest.raises(RuntimeError, match="'locked-job' is executing in this process"):
            future.result(timeout=3)
    assert runtime.active() is before


def test_internal_calls_borrow_the_owner_and_exceptions_release_it():
    @execution.guarded
    def nested():
        return "ok"

    with execution.exclusive_run("job"):
        assert nested() == "ok"
        with pytest.raises(RuntimeError, match="executing in this process"):
            with execution.exclusive_run("another-job"):
                pass
    with pytest.raises(ValueError):
        with execution.exclusive_run("failed-job"):
            raise ValueError("failure")
    assert nested() == "ok"


def test_the_specialist_trace_switch_cannot_be_silently_ignored_under_a_class():
    from mailroom_sandbox.job.spec import RunSpec

    with pytest.raises(ValueError, match="specialist_evidence"):
        RunSpec(confidence={"by_class": {"correspondence": {"specialist_evidence": True}}})
