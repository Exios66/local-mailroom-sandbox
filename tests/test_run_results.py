"""`sandbox run results` and the pipeline launch flow: store, interpret, print; watcher after start."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from mailroom_sandbox import cli
from mailroom_sandbox.job import run_results as rr


def _item(doc, *, score=0.95, stage="archived", ok=True, error=None, causes=None, cls_ok=True):
    pred = {"stage": stage, "doc_type": "contract", "review_causes": causes or [],
            "extracted_data": {"parties": ["A", "B"]}}
    return {"item_id": doc, "ok": ok, "error": error, "pred": pred,
            "score": {"overall_extraction_score": score, "class_correct": cls_ok, "field_scores": {}},
            "prompt_tokens": 1000, "completion_tokens": 100}


class FakeStore:
    def __init__(self, root: Path, items, *, task="pipeline", state="done"):
        self.dir = root
        self.run_id = root.name
        self._items = items
        self._task = task
        self._state = state
        root.mkdir(parents=True, exist_ok=True)
        (root / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
        (root / "dataset.jsonl").write_text("".join(
            json.dumps({"id": i["item_id"], "expected_doc_class": "contract", "doc_text": "x" * 500}) + "\n"
            for i in items))
        (root / "served.jsonl").write_text("".join(
            json.dumps({"reported_cost_usd": 0.01}) + "\n" for _ in items) + json.dumps({"status": "verified"}) + "\n")

    def read_lock(self):
        return {"task": self._task, "profile": "openrouter",
                "engine": {"model": "qwen/qwen3.7-flash"}, "job": {"mock": True},
                "spec_core": {"dataset": {"staged_overlay": {"version": "9.3.1-rc.19"}}}}

    def summary(self):
        return {"state": self._state, "total": len(self._items), "spec_hash": "abc"}

    def load_items(self):
        return list(self._items)

    def events(self):
        return [{"event": "start", "ts": "2026-12-02T10:00:00+00:00"},
                {"event": "spend_authorized", "ts": "2026-12-02T09:59:00+00:00", "detail": {"initials": "JJB"}},
                {"event": self._state, "ts": "2026-12-02T10:05:30+00:00"}]

    def terminal(self):
        return self._state in ("done", "failed")


@pytest.fixture
def finished(tmp_path):
    items = [_item("d1"), _item("d2", score=0.5),  # d2 archived below the bar: a wrong archive
             _item("d3", stage="review", score=0.4, causes=["judge_partial"]),  # needed review
             _item("d4", stage="review", score=0.97, causes=["retries_exhausted"]),  # avoidable
             _item("d5", stage=None, ok=False, error="run aborted [io_error]: missing", score=None)]
    return FakeStore(tmp_path / "rb1-x-results", items)


def test_collect_counts_routing_parked_and_reported_cost(finished):
    res = rr.collect(finished)
    assert res["documents"] == {"total": 5, "ok": 4, "errors": 1, "error_kinds": {"io_error": 1}}
    assert res["quality"]["scored"] == 4 and res["quality"]["below_bar"] == 2
    assert res["staged_overlay"] == "9.3.1-rc.19" and res["initials"] == "JJB" and res["wall_seconds"] == 330.0
    assert res["review"]["archive"] == 2 and res["review"]["wrong_archives"] == 1
    assert (res["parked"]["needed"], res["parked"]["avoidable"]) == (1, 1)
    assert res["cost"]["reported_usd"] == pytest.approx(0.05) and res["cost"]["calls"] == 6
    assert res["cost"]["calls_with_reported_cost"] == 5


def test_interpret_states_facts_and_never_a_cost_direction(finished):
    findings = rr.interpret(rr.collect(finished))
    text = "\n".join(findings)
    assert findings[0].startswith("1 of 5 documents errored (io_error ×1)")
    assert "2 archived" in text and "1 archives are wrong" in text and "50.0% of archives" in text
    assert "Of 2 parked documents, 1 needed review and 1 were avoidable" in text
    assert "the invoice is the billed total" in text
    for word in ("cheaper", "dearer", "more expensive", "less expensive"):
        assert word not in text


def test_a_partial_run_says_so_first(tmp_path):
    store = FakeStore(tmp_path / "rb1-x-partial", [_item("d1")], state="paused")
    assert rr.interpret(rr.collect(store))[0].startswith("Run ended 'paused'")


def test_render_fits_the_width_and_is_deterministic(finished):
    res = rr.collect(finished)
    findings = rr.interpret(res)
    out = rr.render(res, findings, width=90, on=False)
    assert out == rr.render(res, findings, width=90, on=False)
    assert all(len(line) <= 90 for line in out.splitlines())
    assert "RUN RESULTS · rb1-x-results" in out and "ROUTING AND REVIEW" in out and "…" not in out


def test_store_results_writes_both_files_and_reports_a_skipped_tree(finished, monkeypatch):
    from mailroom_sandbox import report_campaigns as rc

    def no_campaign(*_a, **_k):
        raise rc.CampaignError("not a campaign run")

    monkeypatch.setattr(rc, "build_run", no_campaign)
    res, findings, stored = rr.finish(finished)
    payload = json.loads((finished.dir / rr.RESULTS_JSON).read_text())
    assert payload["findings"] == findings and payload["run_id"] == "rb1-x-results"
    assert "## Findings" in (finished.dir / rr.RESULTS_MD).read_text()
    assert stored["report"] == {"skipped": "not a campaign run"}


# --- run start: which path a launched run takes -------------------------------------------------

class _Spec:
    def __init__(self, task):
        self.task = task
        self.job = argparse.Namespace(mock=True, mode="endpoint")


@pytest.fixture
def start(monkeypatch, tmp_path):
    """`_cmd_run_start` up to the branch, with preflight, store and authorization faked."""
    from mailroom_sandbox.job import checkpoint, preflight, spend

    calls: list[str] = []
    state = {"task": "pipeline", "interactive": True}

    class Store:
        def __init__(self, path):
            self.dir, self.run_id = tmp_path, "rid"

        def verify_generation(self):
            return {}

    monkeypatch.setattr(cli, "_run_load_spec", lambda args: (_Spec(state["task"]), "x.yaml"))
    monkeypatch.setattr(preflight, "preflight", lambda *a, **k: {"status": "prepared", "run_id": "rid"})
    monkeypatch.setattr(checkpoint, "RunStore", Store)
    monkeypatch.setattr(cli, "_rescore_execution_refusal", lambda store: None)
    monkeypatch.setattr(spend, "authorize", lambda *a, **k: calls.append("authorize"))
    monkeypatch.setattr(cli, "_interactive", lambda: state["interactive"])
    monkeypatch.setattr(cli, "_launch_and_watch", lambda store, args: calls.append("launch+watch") or 0)
    monkeypatch.setattr(cli, "_run_endpoint", lambda store, args: calls.append("foreground") or {"state": "done"})
    monkeypatch.setattr(cli, "_print_results", lambda store, **k: calls.append("results"))
    monkeypatch.setattr(cli, "_print", lambda payload: None)

    def run(*flags, task="pipeline", interactive=True):
        state.update(task=task, interactive=interactive)
        calls.clear()
        args = cli.build_parser().parse_args(["run", "start", "--config", "x.yaml", "--initials", "JJB", *flags])
        return cli._cmd_run_start(args), list(calls)

    return run


def test_an_interactive_pipeline_start_signs_then_opens_the_watcher(start):
    assert start() == (0, ["authorize", "launch+watch"])


def test_a_non_interactive_pipeline_start_runs_here_then_prints_results(start):
    assert start(interactive=False) == (0, ["authorize", "foreground", "results"])


def test_no_watch_and_no_results_opt_out(start):
    assert start("--no-watch") == (0, ["authorize", "foreground", "results"])
    assert start("--no-watch", "--no-results") == (0, ["authorize", "foreground"])


def test_other_tasks_keep_the_old_foreground_path(start):
    assert start(task="sorter") == (0, ["authorize", "foreground"])


def test_launch_and_watch_detaches_the_run_and_prints_its_stored_results(monkeypatch, tmp_path, capsys):
    from mailroom_sandbox import watch as watch_mod
    from mailroom_sandbox import watch_target as wt

    seen = {}

    class Child:
        pid = 4242
        returncode = 0

        def __init__(self, cmd, **kwargs):
            seen.update(cmd=cmd, **kwargs)

        def poll(self):
            return 0

    class Store:
        dir, run_id = tmp_path, "rid"

        def read_lock(self):
            return {"job": {"api_cost_cap_usd": 2.5}}

        def summary(self):
            return {"run_id": "rid", "state": "done", "ok": 1, "total": 1}

    stored = {"run_id": "rid", "findings": ["All 1 documents finished without an error."]}
    monkeypatch.setattr(cli.subprocess, "Popen", Child)
    monkeypatch.setattr(wt, "resolve_target", lambda rid: argparse.Namespace(resolve=None, campaign=None))
    monkeypatch.setattr(watch_mod, "watch", lambda **kw: seen.update(watch=kw) or 0)
    monkeypatch.setattr(rr, "render", lambda results, findings, **k: "RENDERED " + findings[0])
    (tmp_path / rr.RESULTS_JSON).write_text(json.dumps(stored))
    monkeypatch.setattr(cli, "_print", lambda payload: None)

    assert cli._launch_and_watch(Store(), argparse.Namespace(max_items=None, no_results=False)) == 0
    assert seen["cmd"][-4:] == ["run", "_exec", "--run-id", "rid"]
    assert seen["start_new_session"] is True and seen["stdin"] is cli.subprocess.DEVNULL
    import mailroom_sandbox

    src = str(Path(mailroom_sandbox.__file__).resolve().parents[1])
    assert seen["env"]["PYTHONPATH"].split(cli.os.pathsep)[0] == src
    assert seen["watch"]["cap_usd"] == 2.5 and seen["watch"]["until"]() is True
    assert "RENDERED All 1 documents finished" in capsys.readouterr().err


def test_closing_the_watcher_early_leaves_the_run_going(monkeypatch, tmp_path, capsys):
    from mailroom_sandbox import watch as watch_mod
    from mailroom_sandbox import watch_target as wt

    class Child:
        pid = 7

        def __init__(self, cmd, **kwargs):
            pass

        def poll(self):
            return None  # still running when the watcher returns (Ctrl+C)

    class Store:
        dir, run_id = tmp_path, "rid"

        def read_lock(self):
            return {}

    monkeypatch.setattr(cli.subprocess, "Popen", Child)
    monkeypatch.setattr(wt, "resolve_target", lambda rid: argparse.Namespace(resolve=None, campaign=None))
    monkeypatch.setattr(watch_mod, "watch", lambda **kw: 0)
    assert cli._launch_and_watch(Store(), argparse.Namespace(max_items=None, no_results=False)) == 0
    err = capsys.readouterr().err
    assert "rid is still running (pid 7)" in err and "sandbox run results rid --wait" in err


def test_review_counts_only_processed_documents_from_one_snapshot(finished):
    """Regression (#599 review): an errored row has no routing outcome, and a row appended to
    items.jsonl after collect read the items must not reach the review section."""
    (finished.dir / "items.jsonl").open("a").write(json.dumps(_item("late", stage="review")) + "\n")
    res = rr.collect(finished)
    assert res["review"]["documents"] == res["documents"]["ok"] == 4
    assert res["parked"]["parked"] == 2


def test_a_paused_run_never_claims_every_document_finished(tmp_path, monkeypatch):
    """Regression (#599 review): 1 finished of 100 configured is not 'All 100 documents finished'."""
    store = FakeStore(tmp_path / "rb1-x-paused", [_item("d1")], state="paused")
    monkeypatch.setattr(store, "summary", lambda: {"state": "paused", "total": 100, "spec_hash": "abc"})
    text = "\n".join(rr.interpret(rr.collect(store)))
    assert "All 100" not in text and "1 of 100 documents finished without an error; 99 were not processed" in text


def test_results_do_not_need_a_checkout(finished, monkeypatch, tmp_path):
    """Regression (#599 review): the readout is part of the package, not loaded from scripts/."""
    monkeypatch.setattr(rr, "repo_root", lambda: tmp_path / "no-checkout", raising=False)
    assert rr.collect(finished)["review"]["archive"] == 2


def test_results_wait_on_a_modal_run_refreshes_the_remote_state(monkeypatch, tmp_path):
    """Regression (#599 review): --wait on an unwatched Modal launch reads the remote, not only the checkpoint."""
    from mailroom_sandbox.job import checkpoint

    class Remote:
        dir, run_id, done = tmp_path, "rid", False

        def __init__(self, _path):
            pass

        def read_lock(self):
            return {"task": "pipeline"}

        def read_checkpoint(self):
            return {"state": "running", "remote": {"call_id": "c1"}}

        def terminal(self):
            return Remote.done

    def watch(store, _args):
        Remote.done = True
        return 0

    monkeypatch.setattr(checkpoint, "RunStore", Remote)
    monkeypatch.setattr(cli, "_watch_remote", watch)
    monkeypatch.setattr(cli.time, "sleep", lambda _s: pytest.fail("polled the local checkpoint"))
    monkeypatch.setattr(rr, "finish", lambda store, build_report=True: ({}, [], {}))
    monkeypatch.setattr(rr, "render", lambda *_a, **_k: "")
    monkeypatch.setattr(cli, "_print_stored", lambda _s: None)
    assert cli._cmd_run_results(argparse.Namespace(run="rid", run_id=None, wait=True, json=False)) == 0
    assert Remote.done
