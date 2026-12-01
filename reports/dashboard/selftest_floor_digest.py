#!/usr/bin/env python3
"""Deterministic gate for build_floor_digest.py (stdlib only, plain asserts).

Builds a throwaway fixture (two synthetic runs + a stub build_graph.py), runs the real
CLI against it, and asserts the digest semantics. If the real ``$BASE/runtime/runs``
exists it is additionally cross-checked. Prints ``SELFTEST <pass>/<total> PASS``, exit 0;
otherwise lists failures and exits 1.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

# Checks that need Node and silently did nothing without it, and how many inline scripts the syntax check parsed.
SKIPPED: set[str] = set()
SYNTAX_CHECKED: list[int] = []

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
BUILDER = HERE / "build_floor_digest.py"
TEMPLATE = HERE / "floor.template.html"
REFERENCE = HERE / "reference_digest_scratch.json"

sys.path.insert(0, str(HERE))
import build_floor_digest as bfd

STUB_GRAPH = '''
from langgraph.graph import StateGraph, START, END


def intake_node(state):
    from agents.intake import IntakeAgent
    return IntakeAgent().run(state)


def classify_node(state):
    from agents.sorter import SorterAgent
    return SorterAgent().run(state)


def extract_node(state):
    return _build_specialist_dispatch()[state["doc_type"]](state)


def human_review_node(state):
    _emit_stage_audit(state, "routed_to_review")
    return interrupt({"why": "review"})


def archive_node(state):
    return {"stage": "archived"}


def build():
    workflow = StateGraph(dict)
    workflow.add_node("intake", traced_node("intake-document")(_bounded(intake_node)))
    workflow.add_node("classify", traced_node("classify-document")(_bounded(classify_node)))
    workflow.add_node("extract", traced_node("extract-fields")(_bounded(extract_node)))
    workflow.add_node("human_review", traced_node("route-for-review")(_bounded(human_review_node)))
    workflow.add_node("archive", traced_node("archive-document")(_bounded(archive_node)))

    workflow.add_conditional_edges(START, entry_route, {
        "intake": "intake",
        "classify": "classify",
    })
    workflow.add_edge("intake", "classify")
    workflow.add_conditional_edges("classify", after_classify, {
        "classify": "classify",  # transient self-loop: must NOT be drawn
        "extract": "extract",
        "human_review": "human_review",
        "bogus": "not_a_registered_node",  # value is not a graph node: ignored
    })
    workflow.add_conditional_edges("human_review", after_human_review, {
        "extract": "extract",
        "failed": END,
    })
    workflow.add_edge("extract", "archive")
    workflow.add_edge("archive", END)
    return workflow.compile()
'''

EXPECTED_EDGES = {
    ("START", "intake"), ("START", "classify"), ("intake", "classify"), ("classify", "extract"),
    ("classify", "human_review"), ("human_review", "extract"), ("human_review", "failed"),
    ("extract", "archive"), ("archive", "END"),
}
RUN_KEYS = {
    "id", "name", "state", "cursor", "total", "items_attempted", "items_ok", "engine", "profile", "spec_hash",
    "dataset_hash", "prompt_default", "prompts", "tokens", "node_fires", "edge_fires", "node_agents", "node_models",
    "node_ms_p50", "aborts_by_last_node", "outcomes", "per_class", "inflight", "avg_doc_ms", "predicted",
    "routing", "review_routed", "replay", "checkpoint_state", "stalled_s", "last_activity_utc",
    "started_utc", "locked_utc", "conditions",
    "scores", "node_outcomes", "docs", "docs_truncated", "docs_omitted_healthy",
}


# ── fixture ─────────────────────────────────────────────────────────────────────


def _jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows), encoding="utf-8")


def _visits(doc, nodes, ms=None, tokens=None):
    """running + done record per visit, like job.node_trace emits."""
    rows = []
    for n in nodes:
        rows.append({"doc": doc, "node": n, "status": "running", "agent": None})
        done = {"doc": doc, "node": n, "status": "done", "agent": "sorter" if n == "classify" else None}
        if ms and n in ms:
            done["ms"] = ms[n]
        if tokens and n in tokens:
            done.update(tokens[n])
        rows.append(done)
    return rows


def make_fixture(root: Path) -> tuple[Path, Path]:
    base = root / "data"
    graph = root / "build_graph.py"
    graph.write_text(STUB_GRAPH, encoding="utf-8")

    # run-a: live, full set of siblings
    a = base / "runtime" / "runs" / "run-a"
    _jsonl(a / "dataset.jsonl", [
        {"id": "d1", "expected_doc_class": "contract"}, {"id": "d2", "expected_doc_class": "contract"},
        {"id": "d3", "expected_doc_class": "letter"}, {"id": "d4", "expected_doc_class": "letter"},
    ])
    _jsonl(a / "items.jsonl", [
        {"item_id": "d1", "ok": True, "pred": {"stage": "archived", "doc_type": "contract"}, "latency_ms": 1000},
        {"item_id": "d2", "ok": True, "pred": {"stage": "review"}, "latency_ms": 3000},
        {"item_id": "d3", "ok": False, "pred": {"stage": "failed", "doc_type": "contract"}, "error": "boom"},
        {"item_id": "d4", "ok": True, "pred": {"stage": "weird_unknown_stage"}},
    ])
    tok = {"classify": {"prompt_tokens": 100, "completion_tokens": 10}}
    nodes = (
        _visits("d1", ["intake", "classify", "classify", "extract", "archive"], {"intake": 100}, tok)
        + _visits("d2", ["intake", "classify", "human_review"], {"intake": 200}, tok)
        + _visits("d3", ["intake", "classify"], {"intake": 400}, tok)
        + _visits("d4", ["intake", "classify", "extract"], {"intake": 300}, tok)
    )
    _jsonl(a / "nodes.jsonl", nodes[:3] + ['{"doc": "torn", "node"'] + nodes[3:])  # torn line must be skipped
    (a / "checkpoint.json").write_text(json.dumps({"state": "running", "cursor": 4, "total": 4}), encoding="utf-8")
    (a / "spec.lock.json").write_text(json.dumps({
        "spec_hash": "spec-a", "profile": "prof-x", "engine": {"kind": "vllm-remote", "model": "model-x", "junk": 1},
        "dataset": {"sha256": "ds-hash-a"}, "created_at": "2026-11-30T20:15:42.123-06:00",
        "versions": {"mailroom_sandbox": "0.4.0", "llm_dojo_scoring": "0.30.1"},
        "git": {"commit": "97ca1ac1", "dirty": True},
        "dependency_sources": {"pipeline": {"source": "vendored", "version": "0.9.3", "commit": "8cebcd86" + "0" * 32},
                              "dojo": {"source": "cached", "version": "0.30.1", "commit": None}},
        "vendor_hotfixes": {"fixes": [{"id": "HF-001"}, {"id": "HF-002"}]}, "scoring_hotfixes": {"fixes": []},
        "prompt_versions": {"sorter": {"key": "sorter_v13", "sha256": "a" * 64}, "junk": "not-a-block"},
        "runbook_id": "rb1", "report_group": "  ",
    }), encoding="utf-8")
    _jsonl(a / "events.jsonl", [  # locked at preflight, started after spend authorization, resumed later
        {"ts": "2026-12-01T02:15:42.200+00:00", "event": "preflight_ok"},
        '{"ts": "torn',
        {"ts": "2026-12-01T03:00:05.500+00:00", "event": "start", "detail": {"task": "pipeline"}},
        {"ts": "2026-12-02T09:00:00.000+00:00", "event": "resume"},
    ])
    (a / "prompt.lock.json").write_text(json.dumps({
        "default": {"source": "code-default", "name": "pdef"},
        "agents": {
            "sorter": {"key": "sorter_v13", "sha256": "a" * 64},
            "judge": {"file": "judge_local_v0.txt", "source": "config/prompts"},
        },
    }), encoding="utf-8")

    # run-b: archived attempt WITHOUT dataset.jsonl / spec.lock / prompt.lock
    b = base / "run-history" / "run-b"
    _jsonl(b / "items.jsonl", [
        {"item_id": "b1", "ok": True, "pred": {"stage": "archived"}},
        {"item_id": "b2", "ok": False},
        {"item_id": "b3", "ok": True, "stage": "something-new"},
    ])
    _jsonl(b / "nodes.jsonl", _visits("b1", ["intake", "classify", "extract"]) + _visits("b2", ["intake"]))
    (b / "checkpoint.json").write_text(json.dumps({"state": "failed", "cursor": 3, "total": 50}), encoding="utf-8")
    return base, graph


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def run_cli(base: Path, out: Path, graph: Path | None, *extra: str, env_extra: dict | None = None):
    env = {**os.environ}
    env.pop("MAILROOM_BASE_DIR", None)
    if graph is not None:
        env["FLOOR_DIGEST_GRAPH"] = str(graph)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(BUILDER), "--base", str(base), "--out", str(out), *extra],
                          capture_output=True, text=True, env=env, timeout=120, check=False)


# ── tests ───────────────────────────────────────────────────────────────────────

CTX: dict = {}
TESTS = []


def test(fn):
    TESTS.append(fn)
    return fn


@test
def cli_runs_and_prints_summary():
    r = CTX["proc"]
    assert r.returncode == 0, r.stderr
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("run-")]
    assert len(lines) == 2, r.stdout
    assert "attempted=4" in lines[1] and "ok=3" in lines[1] and "top3=" in lines[1]
    assert (CTX["out"] / "floor_digest.json").is_file() and (CTX["out"] / "floor_digest.js").is_file()


@test
def graph_edges_parsed_from_stub_incl_conditional_map():
    edges = {tuple(e) for e in CTX["d"]["graph_reference"]["edges"]}
    assert edges == EXPECTED_EDGES, edges ^ EXPECTED_EDGES
    assert all(a != b for a, b in edges), "self-loops must be excluded"
    assert "self-loops" in CTX["d"]["graph_reference"]["note"]


@test
def graph_node_boxes_and_agent_attribution():
    na = CTX["d"]["graph_reference"]["node_agents"]
    assert "END" not in na and "START" not in na
    assert na == {"intake": "intake", "classify": "sorter", "extract": bfd.SPECIALIST_LABEL,
                  "human_review": "(tray)", "archive": "(code)", "failed": "(abort terminal)"}, na


@test
def audit_events_parsed_from_emit_sites_not_hard_coded():
    """Stage-audit arrows mirror _emit_stage_audit call sites (A-1), not invented edges."""
    assert CTX["d"]["graph_reference"]["audit_events"] == {"human_review": "routed_to_review"}
    assert {tuple(e) for e in CTX["d"]["graph_reference"]["plain_edges"]} == {
        ("intake", "classify"), ("extract", "archive"), ("archive", "END"),
    }


@test
def node_fires_count_distinct_docs_not_lines():
    a = CTX["runs"]["run-a"]
    assert a["node_fires"] == {"archive": 1, "classify": 4, "extract": 2, "human_review": 1, "intake": 4}, a["node_fires"]


@test
def edge_fires_count_traversals_and_skip_self_transients():
    a = CTX["runs"]["run-a"]
    assert a["edge_fires"] == {"classify>extract": 2, "classify>human_review": 1, "extract>archive": 1,
                               "intake>classify": 4}, a["edge_fires"]
    assert "classify>classify" not in a["edge_fires"]
    b = CTX["runs"]["run-b"]
    assert b["edge_fires"] == {"classify>extract": 1, "intake>classify": 1}


@test
def outcomes_group_items_by_final_stage():
    o = CTX["runs"]["run-a"]["outcomes"]
    assert o == {"contract": {"ship": 1, "held": 1, "failed": 0, "open": 0, "n": 2},
                 "letter": {"ship": 0, "held": 0, "failed": 1, "open": 1, "n": 2}}, o


@test
def unknown_stage_never_crashes_and_is_open():
    b = CTX["runs"]["run-b"]
    assert b["outcomes"] == {"?": {"ship": 1, "held": 0, "failed": 1, "open": 1, "n": 3}}, b["outcomes"]
    assert bfd._stage_bucket("¯\\_(ツ)_/¯", True) == "open"
    assert bfd._stage_bucket(None, False) == "failed" and bfd._stage_bucket({"x": 1}, None) == "open"


@test
def aborts_attributed_to_last_node():
    assert CTX["runs"]["run-a"]["aborts_by_last_node"] == {"classify": 1}
    assert CTX["runs"]["run-b"]["aborts_by_last_node"] == {"intake": 1}


@test
def per_class_computed_only_when_dataset_present():
    a, b = CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    assert b["per_class"] == {}, "no dataset.jsonl -> honest gap"
    c = a["per_class"]["contract"]
    assert c["nodes"] == {"intake": 2, "classify": 2, "extract": 1, "archive": 1, "human_review": 1}, c["nodes"]
    assert c["edges"] == {"intake>classify": 2, "classify>extract": 1, "extract>archive": 1,
                          "classify>human_review": 1}, c["edges"]
    assert c["outcomes"] == a["outcomes"]["contract"]
    letter = a["per_class"]["letter"]
    assert letter["nodes"] == {"intake": 2, "classify": 2, "extract": 1}
    assert letter["outcomes"]["n"] == 2 and letter["outcomes"]["failed"] == 1


@test
def non_finite_numbers_are_ignored_not_crashing():
    for bad in (float("nan"), float("inf"), float("-inf"), 10 ** 400):
        assert bfd._num(bad) is None, bad
    assert bfd._num(3) == 3.0 and bfd._num(True) is None
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        run = t / "data" / "runtime" / "runs" / "run-nan"
        # raw lines: json.dumps(float("nan")) writes the bare NaN / Infinity tokens json.loads accepts
        _jsonl(run / "items.jsonl", [
            '{"item_id": "n1", "ok": true, "stage": "archived", "prompt_tokens": NaN}',
            '{"item_id": "n2", "ok": true, "stage": "archived", "completion_tokens": Infinity}',
        ])
        _jsonl(run / "nodes.jsonl", [
            '{"doc": "n1", "node": "intake", "status": "done", "ms": NaN, "prompt_tokens": NaN}',
            '{"doc": "n1", "node": "classify", "status": "done", "ms": 50, "prompt_tokens": 9}',
            '{"doc": "n2", "node": "intake", "status": "done", "ms": Infinity, "completion_tokens": -Infinity}',
        ])
        r = run_cli(t / "data", t / "out", CTX["graph"])
        assert r.returncode == 0, r.stderr
        text = (t / "out" / "floor_digest.json").read_text(encoding="utf-8")
        assert "NaN" not in text and "Infinity" not in text, "non-finite value leaked into the digest"
        rr = json.loads(text)["runs"][0]
        assert rr["tokens"] == {"prompt": 9, "completion": 0}, rr["tokens"]
        assert rr["node_ms_p50"] == {"classify": 50, "intake": 0}, rr["node_ms_p50"]


@test
def zero_checkpoint_total_falls_back_to_dataset_rows():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        run = t / "data" / "runtime" / "runs" / "run-zero"
        _jsonl(run / "dataset.jsonl", [{"id": f"z{i}", "expected_doc_class": "letter"} for i in range(3)])
        _jsonl(run / "items.jsonl", [{"item_id": "z0", "ok": True, "stage": "archived"}])
        (run / "checkpoint.json").write_text(json.dumps({"state": "running", "cursor": 1, "total": 0}),
                                             encoding="utf-8")
        r = run_cli(t / "data", t / "out", CTX["graph"])
        assert r.returncode == 0, r.stderr
        rr = json.loads((t / "out" / "floor_digest.json").read_text(encoding="utf-8"))["runs"][0]
        assert rr["total"] == 3, rr["total"]


@test
def classes_sorted_and_run_labels_from_spec_lock():
    d, a, b = CTX["d"], CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    assert d["classes"] == ["contract", "letter"]
    assert a["engine"] == {"kind": "vllm-remote", "model": "model-x"} and a["profile"] == "prof-x"
    assert a["spec_hash"] == "spec-a" and a["dataset_hash"] == "ds-hash-a" and a["prompt_default"] == "pdef"
    assert b["engine"] == {"kind": None, "model": None} and b["profile"] is None and b["prompt_default"] is None


@test
def missing_siblings_degrade_honestly():
    a, b = CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    assert b["total"] is None and a["total"] == 4
    assert (b["state"], b["cursor"], b["items_attempted"], b["items_ok"]) == ("failed", 3, 3, 2)
    assert (a["state"], a["cursor"], a["items_attempted"], a["items_ok"]) == ("running", 4, 4, 3)


@test
def p50_and_tokens():
    a, b = CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    assert a["node_ms_p50"]["intake"] == 250, a["node_ms_p50"]  # median of 100/200/300/400
    assert a["node_ms_p50"]["archive"] == 0, "no duration -> 0 fallback"
    assert a["tokens"] == {"prompt": 500, "completion": 50}, a["tokens"]  # 5 classify visits
    assert b["tokens"] == {"prompt": 0, "completion": 0}
    assert bfd._tokens([], [{"prompt_tokens": 7, "completion_tokens": 3}, {}]) == {"prompt": 7, "completion": 3}
    assert a["node_agents"] == {"classify": {"sorter": 5}}


@test
def digest_schema_is_frozen():
    d = CTX["d"]
    assert set(d) == {"generated_utc", "classes", "graph_reference", "runs"}
    assert set(d["graph_reference"]) == {"edges", "node_agents", "audit_events", "note", "plain_edges"}
    assert d["generated_utc"][:16].endswith(("0", "1", "2", "3", "4", "5", "6", "7", "8", "9"))
    for r in d["runs"]:
        assert set(r) == RUN_KEYS, set(r) ^ RUN_KEYS
        assert set(r["tokens"]) == {"prompt", "completion"} and set(r["engine"]) == {"kind", "model"}
        assert r["replay"] is None
    assert [r["name"] for r in d["runs"]] == ["run-b", "run-a"], "history first, then live"


@test
def js_twin_parses_back_to_same_object_byte_identical_payload():
    jbytes = (CTX["out"] / "floor_digest.json").read_bytes()
    sbytes = (CTX["out"] / "floor_digest.js").read_bytes()
    assert sbytes == b"window.DIGEST=" + jbytes + b";\n"
    body = sbytes.decode("utf-8")
    assert body.startswith("window.DIGEST=") and body.rstrip().endswith(";")
    assert json.loads(body[len("window.DIGEST="):body.rindex(";")]) == json.loads(jbytes.decode("utf-8"))


@test
def builder_never_writes_into_the_data_base():
    assert snapshot(CTX["base"]) == CTX["snap_before"]


@test
def unparseable_graph_and_empty_base_fail_loudly():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for label, text in (("syntax", "def (:\n"), ("no-edges", "x = 1\n"),
                            ("nodes-only", "g.add_node('a', f)\n")):
            bad = t / f"{label}.py"
            bad.write_text(text, encoding="utf-8")
            out = t / f"out-{label}"
            r = run_cli(CTX["base"], out, bad)
            assert r.returncode == bfd.EXIT_GRAPH and "error" in r.stderr, (label, r.returncode, r.stderr)
            assert not (out / "floor_digest.json").exists(), "no partial digest on failure"
        r = run_cli(t / "empty-base", t / "out-empty", CTX["graph"])
        assert r.returncode == bfd.EXIT_NO_RUNS and "no runs found" in r.stderr, (r.returncode, r.stderr)
        blocked = t / "blocked"
        blocked.write_text("a file, not a dir", encoding="utf-8")
        r = run_cli(CTX["base"], blocked / "sub", CTX["graph"])
        assert r.returncode == bfd.EXIT_WRITE, (r.returncode, r.stderr)


@test
def base_dir_resolves_from_env_var():
    with tempfile.TemporaryDirectory() as t:
        env = {**os.environ, "MAILROOM_BASE_DIR": str(CTX["base"]), "FLOOR_DIGEST_GRAPH": str(CTX["graph"])}
        r = subprocess.run([sys.executable, str(BUILDER), "--out", t], capture_output=True, text=True, env=env, cwd=t, check=False)
        assert r.returncode == 0, r.stderr
        assert len(json.loads((Path(t) / "floor_digest.json").read_text(encoding="utf-8"))["runs"]) == 2


@test
def vendored_graph_parses_to_a_sane_topology():
    path = bfd.DEFAULT_GRAPH
    if not path.is_file():
        return
    g = bfd.parse_graph(path)
    edges = {tuple(e) for e in g["edges"]}
    assert any(a == "START" for a, _ in edges) and any(b == "END" for _, b in edges)
    assert all(a != b for a, b in edges)
    nodes = set(g["node_agents"])
    assert all(n in nodes for e in edges for n in e if n not in ("START", "END")), "edge endpoint without a node box"
    assert g["audit_events"].get("human_review") == "routed_to_review", "the review-to-audit mirror must stay"


@test
def route_spec_topology_is_read_beside_build_graph():
    # llm-mailroom #286: build_graph() only registers nodes; route_spec.py declares the edges.
    with tempfile.TemporaryDirectory() as t:
        Path(t, "build_graph.py").write_text(
            "def a_node(s): return s\n"
            "def build_graph(workflow):\n"
            "    workflow.add_node('a', a_node)\n"
            "    workflow.add_node('b', a_node)\n"
            "    wire_edges(workflow)\n", encoding="utf-8")
        Path(t, "route_spec.py").write_text(
            "ROUTE_SPECS: tuple = (\n"
            "    RouteSpec(START, entry, _same('a')),\n"
            "    RouteSpec('a', after_a, {'b': 'b', 'a': 'a', 'failed': END}),\n"
            ")\n"
            "PLAIN_EDGES: tuple = (('b', END),)\n", encoding="utf-8")
        g = bfd.parse_graph(Path(t, "build_graph.py"))
    assert {tuple(e) for e in g["edges"]} == {("START", "a"), ("a", "b"), ("a", "failed"), ("b", "END")}, g["edges"]
    assert "failed" in g["node_agents"]
    with tempfile.TemporaryDirectory() as t:
        Path(t, "build_graph.py").write_text(
            "def build_graph(workflow):\n    workflow.add_node('a', f)\n    wire_edges(workflow)\n", encoding="utf-8")
        Path(t, "route_spec.py").write_text("ROUTE_SPECS = BASE + (RouteSpec('a', r, _same('a')),)\n", encoding="utf-8")
        try:
            bfd.parse_graph(Path(t, "build_graph.py"))
        except bfd.DigestError as exc:
            assert "cannot read ROUTE_SPECS" in str(exc)
        else:
            raise AssertionError("a non-literal ROUTE_SPECS must not yield a partial graph")


@test
def template_and_builder_have_no_hard_coded_runs_or_fallbacks():
    html = TEMPLATE.read_text(encoding="utf-8")
    src = BUILDER.read_text(encoding="utf-8")
    assert '<script src="floor_digest.js"></script>' in html
    names = ["shuf2", "even100", "mergers-only", "qwen", "LLMSEATS", "gemooslin", "node_fires.archive",
             "node_fires.boss_escalation"]
    if REFERENCE.is_file():
        names += [r["name"] for r in json.loads(REFERENCE.read_text(encoding="utf-8"))["runs"]]
        names += [(r.get("engine") or {}).get("model") for r in json.loads(REFERENCE.read_text(encoding="utf-8"))["runs"]]
    for needle in filter(None, set(names)):
        assert needle not in html, f"template hard-codes {needle!r}"
        assert needle not in src, f"builder hard-codes {needle!r}"


@test
def real_runs_cross_consistency_when_present():
    base = Path(os.environ.get("MAILROOM_BASE_DIR") or REPO_ROOT / "data")
    if not (base / "runtime" / "runs").is_dir() and not (base / "run-history").is_dir():
        return
    if not bfd.discover_runs(base):
        return
    if not bfd.DEFAULT_GRAPH.is_file():
        return  # same guard as vendored_graph_parses_to_a_sane_topology: no graph, nothing to cross-check
    # No before/after snapshot here: a live run may be appending to its artifacts while the
    # builder reads them. The read-only contract is proven on the fixture by
    # builder_never_writes_into_the_data_base.
    with tempfile.TemporaryDirectory() as t:
        r = run_cli(base, Path(t), None, env_extra={"MAILROOM_BASE_DIR": str(base)})
        assert r.returncode == 0, r.stderr
        d = json.loads((Path(t) / "floor_digest.json").read_text(encoding="utf-8"))
    edges = {f"{a}>{b}" for a, b in d["graph_reference"]["edges"]}
    for run in d["runs"]:
        assert sum(o["n"] for o in run["outcomes"].values()) == run["items_attempted"], run["name"]
        assert set(run["edge_fires"]) <= edges, (run["name"], set(run["edge_fires"]) - edges)


def _live_run(t: Path, name: str, items, nodes, checkpoint=None) -> dict:
    """Build a one-run throwaway base and return that run's digest object."""
    run = t / "data" / "runtime" / "runs" / name
    _jsonl(run / "items.jsonl", items)
    if nodes is not None:
        _jsonl(run / "nodes.jsonl", nodes)
    if checkpoint is not None:
        (run / "checkpoint.json").write_text(json.dumps(checkpoint), encoding="utf-8")
    r = run_cli(t / "data", t / "out", CTX["graph"])
    assert r.returncode == 0, r.stderr
    return json.loads((t / "out" / "floor_digest.json").read_text(encoding="utf-8"))["runs"][0]


@test
def inflight_lists_unclosed_running_and_omits_closed():
    with tempfile.TemporaryDirectory() as t:
        nodes = [
            {"doc": "x", "node": "classify", "status": "running", "ts": 1000.5},   # never closed -> in flight
            {"doc": "y", "node": "classify", "status": "running", "ts": 900.0},
            {"doc": "y", "node": "classify", "status": "done", "ts": 905.0},       # closed later -> not in flight
            {"doc": "y", "node": "extract", "status": "running", "started_at": "2026-01-01T00:00:00Z"},
            '{"doc": "torn", "node"',
            {"doc": "z", "node": "intake", "status": "running"},                    # no timestamp -> since null
            {"doc": "w", "node": "intake", "status": "running", "ts": 10},
            {"doc": "w", "node": "intake", "status": "error", "ts": 11},            # error also closes
        ]
        rr = _live_run(Path(t), "run-live", [], nodes)
    assert rr["inflight"] == {
        "classify": [{"doc": "x", "since": 1000.5}],
        "extract": [{"doc": "y", "since": "2026-01-01T00:00:00Z"}],
        "intake": [{"doc": "z", "since": None}],
    }, rr["inflight"]


@test
def inflight_is_an_empty_object_without_nodes_jsonl():
    with tempfile.TemporaryDirectory() as t:
        rr = _live_run(Path(t), "run-legacy", [{"item_id": "l1", "ok": True, "stage": "archived"}], None)
    assert rr["inflight"] == {}, "legacy run (no nodes.jsonl) must emit {}, not omit the key"
    assert CTX["runs"]["run-b"]["inflight"] == {} and CTX["runs"]["run-a"]["inflight"] == {}


@test
def avg_doc_ms_is_null_safe_and_computed():
    assert CTX["runs"]["run-a"]["avg_doc_ms"] == 2000, CTX["runs"]["run-a"]["avg_doc_ms"]  # mean(1000, 3000)
    assert CTX["runs"]["run-b"]["avg_doc_ms"] is None, "no latency_ms rows -> null"
    assert bfd._avg_doc_ms([]) is None
    assert bfd._avg_doc_ms([{"latency_ms": float("nan")}, {"latency_ms": True}, {}]) is None
    assert bfd._avg_doc_ms([{"latency_ms": 1}, {"latency_ms": 2}]) == 1.5
    with tempfile.TemporaryDirectory() as t:
        assert _live_run(Path(t), "run-empty", [], None)["avg_doc_ms"] is None


@test
def state_cursor_total_surfaced_for_the_live_run():
    a = CTX["runs"]["run-a"]
    assert (a["state"], a["cursor"], a["total"]) == ("running", 4, 4)
    assert [r["name"] for r in CTX["d"]["runs"] if r["state"] == "running"] == ["run-a"]


@test
def routing_counts_only_when_expected_and_predicted_both_present():
    a, b = CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    # d1 contract->contract matches; d3 letter->contract misses; d2/d4 carry no doc_type -> excluded
    assert a["routing"] == {"contract": {"gt": 1, "pred": 2, "match": 1}, "letter": {"gt": 1, "pred": 0, "match": 0}}, a["routing"]
    assert a["predicted"] == {"contract": 0, "letter": 1}, a["predicted"]
    assert b["routing"] == {} and b["predicted"] == {}, "no expected class -> nothing counted"
    assert set(a["per_class"]) == {"contract", "letter"}, "classes stay ground-truth keyed"
    assert a["per_class"]["contract"]["outcomes"] == a["outcomes"]["contract"]


@test
def template_wires_live_mode_without_polling_on_file_protocol():
    """The viewer gates pills, clocks and both timers on http(s); routing/class helpers exist."""
    html = TEMPLATE.read_text(encoding="utf-8")
    for needle in ("rnb", "inflight", "avg_doc_ms", "routing", "floor_digest.json?ts=", "location.protocol",
                   'if(busy||registering||holdLive)return', "updated ", "classView(", "if(!same)", 'r.state==="running"',
                   "fitGraph()", "outRev", "Routed to human review", "prompt.lock.json",
                   "audit_events", "routed_to_review", "audit log", "STALE", "poll misses"):
        assert needle in html, needle
    assert "http" in html[html.index("location.protocol") - 20:html.index("location.protocol") + 60]
    # a file:// page is a frozen snapshot: no timer may start before the http(s) guard
    before, live = html.split("const LIVE=", 1)
    assert "setInterval" not in before, "timers must not start on file://"
    assert live.count("setInterval") == 2, "the poll and the 1s elapsed ticker both live behind LIVE"


@test
def routing_reads_the_job_runner_sorter_shape():
    """`task: sorter` rows (top-level expected/predicted) feed routing like pipeline rows."""
    # pipeline rows carry `pred.doc_type`; sorter rows carry the class as strings
    with tempfile.TemporaryDirectory() as t:
        rows = [
            {"item_id": "s1", "expected": "contract", "predicted": "contract", "ok": True, "latency_ms": 10},
            {"item_id": "s2", "expected": "contract", "predicted": "letter", "ok": True, "latency_ms": 10},
            {"item_id": "s3", "expected": "letter", "predicted": "", "ok": False, "latency_ms": 10},
        ]
        rr = _live_run(Path(t), "run-sorter", rows, None)
    assert rr["routing"] == {"contract": {"gt": 2, "pred": 1, "match": 1},
                             "letter": {"gt": 0, "pred": 1, "match": 0}}, rr["routing"]
    assert rr["predicted"] == {"contract": 1}, "an item with no prediction never counts toward gt"


@test
def prompts_surfaced_from_the_run_store_for_post_hoc_identification():
    """prompt.lock.json identifiers land in the digest; absent locks stay empty, never boilerplate.

    The label prefers the most discriminating field the lock kept: the eval-environment
    lineage key, then the local file stem, then name/source fallbacks.
    """
    assert CTX["runs"]["run-a"]["prompts"] == {"sorter": "sorter_v13", "judge": "judge_local_v0.txt"}
    assert CTX["runs"]["run-b"]["prompts"] == {}
    with tempfile.TemporaryDirectory() as t:
        assert _live_run(Path(t), "run-legacy", [{"item_id": "l1", "ok": True, "stage": "archived"}],
                         None)["prompts"] == {}


@test
def review_routed_counts_which_stage_submitted_the_document():
    """Human-review routing is a kept metric split by trigger stage, and is never a failure bucket."""
    assert CTX["runs"]["run-a"]["review_routed"] == {"total": 1, "by_stage": {"classification": 1}}
    assert CTX["runs"]["run-b"]["review_routed"] == {"total": 0, "by_stage": {}}
    _map = bfd._review_trigger
    assert _map({"review_causes": ["sorter_low_confidence"]}, []) == "classification"
    assert _map({"review_causes": ["hollow_extraction"]}, [{"node": "intake"}]) == "extraction"
    assert _map({"review_causes": ["judge_partial", "class_miss"]}, [{"node": "extract"}]) == "judgment"
    assert _map({"review_causes": ["reporting_incomplete"]}, []) == "reporting"
    assert _map({}, [{"node": "rewrite"}, {"node": "human_review", "status": "running"}]) == "unknown"
    assert _map({}, [{"node": "intake", "status": "done"}, {"node": "intake", "status": "running"},
                     {"node": "intake", "status": "done"}, {"node": "classify", "status": "running"},
                     {"node": "human_review"}]) == "classification"
    assert _map({"pred": {"stage": "review", "review_causes": ["class_miss"]}}, []) == "classification", \
        "job-runner rows pool causes under pred"
    assert _map({"prediction": {"review_causes": ["judge_miss"]}}, [{"node": "classify"}]) == "judgment"
    assert _map({}, [{"node": "intake"}]) is None
    # causes the OpenRouter production slices record (shadow-0050, slice-0100-r3)
    assert _map({"review_causes": ["below_archive_floor"]}, [{"node": "judge_verify"}]) == "extraction"
    assert _map({"review_causes": ["retries_exhausted", "low_extraction_confidence"]}, []) == "extraction"
    assert _map({"review_causes": ["classification_arbiter_escalated"]}, [{"node": "extract"}]) == "classification"
    assert _map({"review_causes": ["retries_exhausted", "judge_incomplete"]}, []) == "judgment"
    assert _map({"review_causes": ["arbiter_escalated"]}, [{"node": "extract"}]) == "judgment"


@test
def review_stage_is_held_never_a_technical_failure():
    """A parked document stays HELD whatever ok says; failed stays technical-only."""
    assert bfd._stage_bucket("review", False) == "held" and bfd._stage_bucket("human_review", None) == "held"
    assert bfd._stage_bucket("", False) == "failed"
    assert bfd._stage_bucket("failed", True) == "failed"


@test
def per_document_rows_carry_path_classes_outcome_and_note():
    """The Documents tab rows: GT vs predicted class, outcome, node path with self-loops collapsed."""
    docs = {d["id"]: d for d in CTX["runs"]["run-a"]["docs"]}
    assert list(docs) == ["d1", "d2", "d3", "d4"] and CTX["runs"]["run-a"]["docs_truncated"] == 0
    d1, d2, d3 = docs["d1"], docs["d2"], docs["d3"]
    assert d1["path"] == ["intake", "classify", "extract", "archive"], d1["path"]
    assert (d1["gt"], d1["pred"], d1["outcome"], d1["ms"]) == ("contract", "contract", "ship", 1000)
    assert d2["outcome"] == "held" and d2["review"] == "classification" and d2["pred"] is None
    assert d3["outcome"] == "failed" and d3["note"] == "boom" and d3["pred"] == "contract"
    assert d1["labels"] == {"tier": "none", "hub": 0, "staged": [], "interim": [], "near_gold": []}
    b = {d["id"]: d for d in CTX["runs"]["run-b"]["docs"]}
    assert b["b1"]["gt"] is None and b["b1"]["labels"]["tier"] is None, "no dataset row: unknown, not 'none'"
    assert d1["debug"]["archive"]["reached"] is True and d1["debug"]["loops"] == [
        {"node": "classify", "visits": 2, "kind": "self",
         "why": "classify ran 2 times without a different node between those visits. "
                "No decision, stage, or error was stored on the repeated visits.",
         "cost": {"prompt": 200, "completion": 20}},
    ], d1["debug"]
    assert "loop" in d1["debug"]["issues"] and "diverted" not in d1["debug"]["issues"]
    assert d1["debug"]["mode"]["id"] == "loop:classify:self", d1["debug"]["mode"]
    assert d1["debug"]["mode"]["node"] == "classify"
    assert d1["fields"] == [] and d1["debug"]["answers"] == []
    assert d2["debug"]["mode"]["id"] == "held:human_review:classification"
    assert "no review cause was stored" in d2["debug"]["mode"]["lever"]
    assert d3["debug"]["mode"]["id"] == "failed:classify:boom"
    assert docs["d4"]["debug"]["mode"]["id"] == "open:extract"
    assert any(h["from"] == "intake" and h["to"] == "classify" and h["why"].startswith("Unconditional edge")
               for h in d1["debug"]["hops"])
    assert d2["debug"]["archive"]["reached"] is False and d2["debug"]["archive"]["stopped"] == "human_review"
    assert "held" in d2["debug"]["issues"] and "diverted" in d2["debug"]["issues"]
    assert any("No decision was recorded at classify" in h["why"] for h in d2["debug"]["hops"] if h["to"] == "human_review")
    assert d3["debug"]["archive"]["reached"] is False and "failed" in d3["debug"]["issues"]
    assert "boom" in d3["debug"]["archive"]["why"]


@test
def scores_against_ground_truth_and_node_outcomes():
    """Classification accuracy counts docs with both labels; the confusion matrix keeps the misses."""
    sc = CTX["runs"]["run-a"]["scores"]
    # d2 (held, no class) is a miss recorded as unknown; d4 is still open with no class: not counted
    assert sc["classification"] == {"n": 3, "correct": 1, "accuracy": 0.3333}, sc["classification"]
    assert sc["confusion"] == {"contract": {"contract": 1, "unknown": 1}, "letter": {"contract": 1}}
    pc = sc["per_class"]
    assert pc["contract"]["precision"] == 0.5 and pc["contract"]["recall"] == 0.5
    assert pc["letter"]["recall"] == 0.0 and pc["letter"]["precision"] is None
    assert pc["contract"]["outcomes"] == {"ship": 1, "held": 1, "failed": 0, "open": 0}
    no = CTX["runs"]["run-a"]["node_outcomes"]
    assert no["classify"]["n"] == 4 and no["classify"]["failed"] == 1
    assert (no["classify"]["class_ok"], no["classify"]["class_n"]) == (1, 3)
    assert no["archive"] == {"ship": 1, "held": 0, "failed": 0, "open": 0, "n": 1, "class_n": 1, "class_ok": 1}


@test
def label_tiers_follow_hub_interim_near_gold_precedence():
    """A score that leaned on any near-gold label is reported under near_gold, never as Hub GT."""
    lp = bfd._label_provenance
    assert lp(None)["tier"] is None
    assert lp({"expected_fields": {}})["tier"] == "none"
    assert lp({"expected_fields": '{"a": 1, "gt_presence": "{}"}'}) == {
        "tier": "hub", "hub": 1, "staged": [], "interim": [], "near_gold": []}
    row = {"expected_fields": {"a": 1, "b": 2, "c": 3}, "interim_labels": {"fields": ["b"]},
           "near_gold_labels": {"fields": ["c"], "status": "near_gold"}}
    assert lp(row) == {"tier": "near_gold", "hub": 1, "staged": [], "interim": ["b"], "near_gold": ["c"]}
    # a pinned label cut (dataset.staged_overlay, every production slice) is never Hub GT
    staged = {"expected_fields": {"a": 1, "b": 2}, "staged_overlay": {"version": "9.3.1-rc.13", "fields": ["b"]}}
    assert lp(staged) == {"tier": "staged", "hub": 1, "staged": ["b"], "interim": [], "near_gold": []}
    assert lp({"expected_fields": {"a": 1, "b": 2}, "interim_labels": {"fields": ["b"]}})["tier"] == "interim"
    with tempfile.TemporaryDirectory() as t:
        run = Path(t) / "data" / "runtime" / "runs" / "ng"
        _jsonl(run / "dataset.jsonl", [
            {"id": "h", "expected_doc_class": "letter", "expected_fields": {"sender": "A"}},
            {"id": "n", "expected_doc_class": "letter", "expected_fields": {"sender": "B", "date": "x"},
             "near_gold_labels": {"fields": ["date"], "status": "near_gold"}},
        ])
        r = _live_run(Path(t), "ng", [
            {"item_id": "h", "ok": True, "pred": {"stage": "archived", "doc_type": "letter"},
             "score": {"overall_extraction_score": 0.8}},
            {"item_id": "n", "ok": True, "pred": {"stage": "archived", "doc_type": "letter"},
             "score": {"overall_extraction_score": 0.4}},
        ], None)
    tiers = r["scores"]["label_tiers"]
    assert tiers == {"hub": {"docs": 1, "scored": 1, "extraction_mean": 0.8},
                     "near_gold": {"docs": 1, "scored": 1, "extraction_mean": 0.4}}, tiers
    assert r["scores"]["near_gold_fields"] == 1 and r["scores"]["per_class"]["letter"]["near_gold_docs"] == 1
    assert r["scores"]["extraction"] == {"n": 2, "mean": 0.6, "hub_n": 1, "hub_mean": 0.8}, \
        "the headline keeps a Hub-only mean beside the all-tier one"
    assert lp({"dataset": "sandbox-fixtures", "expected_fields": {"a": 1}})["tier"] == "fixture"


@test
def debug_trace_quotes_recorded_decisions_and_reentry():
    """A hop reason names a stored decision; a return to a node is a reentry, not a guessed router."""
    diag = bfd._diagnose(
        {"review_causes": ["extraction_miss", "judge_miss"]},
        [
            {"doc": "z", "node": "extract", "status": "running"},
            {"doc": "z", "node": "extract", "status": "done",
             "decisions": [{"question": "extraction_confidence", "type": "score", "p": 0.44}]},
            {"doc": "z", "node": "judge_verify", "status": "running"},
            {"doc": "z", "node": "judge_verify", "status": "done",
             "decisions": [{"question": "extraction_verdict", "type": "score", "answer": "fail", "expected": 0.41}]},
            {"doc": "z", "node": "arbiter", "status": "running"},
            {"doc": "z", "node": "arbiter", "status": "done",
             "decisions": [{"question": "arbiter_route", "type": "choice", "answer": "retry_extract"}]},
            {"doc": "z", "node": "retry_extract", "status": "done"},
            {"doc": "z", "node": "judge_verify", "status": "done",
             "decisions": [{"question": "extraction_verdict", "type": "score", "answer": "fail", "expected": 0.2}]},
            {"doc": "z", "node": "human_review", "status": "paused", "stage": "review"},
        ],
        "held", "review", "extraction", None, "contract", "contract", set(),
    )
    assert diag["archive"]["reached"] is False and diag["archive"]["stopped"] == "human_review"
    assert any(row["node"] == "judge_verify" and row["kind"] == "reentry" and row["visits"] == 2
               for row in diag["loops"]), diag["loops"]
    assert any(h["from"] == "arbiter" and h["to"] == "retry_extract"
               and h["why"] == "Recorded arbiter_route=retry_extract at arbiter; the next visit is retry_extract."
               for h in diag["hops"]), diag["hops"]
    assert "extraction_miss" in diag["causes"] and "held" in diag["issues"] and "loop" in diag["issues"]
    assert diag["mode"]["id"] == "held:human_review:extraction_miss+judge_miss", diag["mode"]
    assert "extraction stage and judgment stage" in diag["mode"]["lever"] or "extraction and judgment" in diag["mode"]["lever"]
    assert "Archive was not visited" in diag["archive"]["why"]
    stuck = bfd._diagnose(
        {},
        [{"node": "extract", "status": "running"},
         {"node": "extract", "status": "done", "decisions": [{"question": "extraction_confidence", "p": 0.4}]},
         {"node": "extract", "status": "running"}],
        "open", None, None, None, None, "contract", set(),
    )
    assert stuck["issues"] == ["loop", "stuck", "open", "diverted"], stuck["issues"]
    assert stuck["mode"]["id"] == "stuck:extract:self"
    assert stuck["loops"][0]["kind"] == "self" and "p=0.4" in stuck["loops"][0]["why"]
    assert "Still open at extract" in stuck["archive"]["why"]


@test
def duplicate_running_start_is_one_visit():
    """A second start while that node is still in flight is not another visit."""
    visits = bfd._closed_visits([
        {"node": "classify", "status": "running"},
        {"node": "classify", "status": "running"},
        {"node": "classify", "status": "done", "decisions": [
            {"question": "doc_type", "type": "choice", "answer": "contract", "p": 0.9}]},
    ])
    assert len(visits) == 1 and visits[0]["status"] == "done", visits
    assert visits[0]["decisions"] and bfd._loop_rows(visits) == []
    again = bfd._closed_visits([
        {"node": "classify", "status": "running"},
        {"node": "classify", "status": "done"},
        {"node": "classify", "status": "running"},
        {"node": "classify", "status": "done"},
    ])
    assert [row["node"] for row in again] == ["classify", "classify"]
    switched = bfd._closed_visits([
        {"node": "classify", "status": "running"},
        {"node": "extract", "status": "running"},
    ])
    assert [row["node"] for row in switched] == ["classify", "extract"]


@test
def long_hop_list_marks_the_gap():
    """The first and last eight hops stay, with a gap that is not itself a hop."""
    visits = [{"node": f"n{i}", "status": "done", "stage": None, "error": None, "decisions": []}
              for i in range(20)]
    hops, omitted = bfd._hop_list(visits, [], set())
    assert omitted == 3 and hops[8] == {"gap": 3}, hops
    assert hops[0]["to"] == "n1" and hops[-1]["to"] == "n19"
    assert "from" not in hops[8]


@test
def loop_why_quotes_a_stored_stage():
    """A repeat that stored a stage does not claim that no stage was stored."""
    visits = [
        {"node": "extract", "status": "done", "stage": "extracting", "error": None, "decisions": []},
        {"node": "extract", "status": "done", "stage": "extracting", "error": None, "decisions": []},
    ]
    row = bfd._loop_rows(visits)[0]
    assert "stage extracting" in row["why"], row
    assert "No decision, stage, or error" not in row["why"]


@test
def finished_document_with_no_predicted_class_is_a_miss():
    """The scores panel counts this as unknown; the miss filter must include it. An open one stays undecided."""
    held = bfd._diagnose(
        {}, [{"node": "human_review", "status": "paused"}],
        "held", "review", "classification", None, None, "contract", set(),
    )
    assert "miss" in held["issues"], held["issues"]
    assert "recorded no class" in held["mode"]["lever"]
    open_doc = bfd._diagnose(
        {}, [{"node": "extract", "status": "running"}],
        "open", None, None, None, None, "contract", set(),
    )
    assert "miss" not in open_doc["issues"], open_doc["issues"]
    shipped = bfd._diagnose(
        {}, [{"node": "archive", "status": "done"}],
        "ship", "archived", None, None, None, "contract", {("catalog_write", "archive"), ("archive", "END")},
    )
    assert shipped["mode"]["id"] == "miss:archived:contract>unknown", shipped["mode"]


@test
def dead_running_checkpoint_is_shown_stalled():
    """A killed run never rewrites checkpoint.json: idle past the threshold it reads 'stalled'."""
    with tempfile.TemporaryDirectory() as t:
        run = Path(t) / "data" / "runtime" / "runs" / "dead"
        _jsonl(run / "items.jsonl", [{"item_id": "x", "ok": True, "pred": {"stage": "archived"}}])
        (run / "checkpoint.json").write_text(json.dumps({"state": "running", "cursor": 1}), encoding="utf-8")
        old = time.time() - 3600
        for f in run.iterdir():
            os.utime(f, (old, old))
        r = run_cli(Path(t) / "data", Path(t) / "out", CTX["graph"])
        assert r.returncode == 0, r.stderr
        d = json.loads((Path(t) / "out" / "floor_digest.json").read_text(encoding="utf-8"))["runs"][0]
        assert (d["state"], d["checkpoint_state"]) == ("stalled", "running") and d["stalled_s"] >= 3500, d
        r = run_cli(Path(t) / "data", Path(t) / "out", CTX["graph"], env_extra={"FLOOR_STALL_SECONDS": "7200"})
        d = json.loads((Path(t) / "out" / "floor_digest.json").read_text(encoding="utf-8"))["runs"][0]
        assert d["state"] == "running" and d["stalled_s"] is None, "threshold override honoured"
    assert CTX["runs"]["run-a"]["state"] == "running", "a fresh running run is not stalled"


@test
def run_time_and_conditions_are_quoted_from_the_lock():
    """started_utc is the first start event, locked_utc the lock's created_at; the conditions are the lock's own fields."""
    a, b = CTX["runs"]["run-a"], CTX["runs"]["run-b"]
    assert a["started_utc"] == "2026-12-01T03:00:05Z", "execution start, not the lock time or the later resume"
    assert a["locked_utc"] == "2026-12-01T02:15:42Z", a["locked_utc"]
    assert a["conditions"] == {
        "sandbox": "0.4.0", "commit": "97ca1ac1", "dirty": True,
        "pipeline": {"source": "vendored", "version": "0.9.3", "commit": "8cebcd86"},
        "dojo": {"source": "cached", "version": "0.30.1", "commit": None},
        "hotfixes": 2, "scoring_hotfixes": 0, "prompt_versions": {"sorter": "sorter_v13"},
        "runbook": "rb1", "report_group": None,
    }, a["conditions"]
    assert b["started_utc"] is None and b["locked_utc"] is None, "no events or lock: no time is invented"
    with tempfile.TemporaryDirectory() as t:
        _jsonl(Path(t) / "events.jsonl", [{"ts": "2026-12-01T04:00:00Z", "event": "resume"}])
        assert bfd._execution_start(Path(t)) == "2026-12-01T04:00:00Z", "a journal whose start was lost: first resume"
        for bad in (None, "invalid", "2026-12-01T03:00:00"):
            _jsonl(Path(t) / "events.jsonl", [{"ts": bad, "event": "start"},
                                             {"ts": "2026-12-01T04:00:00Z", "event": "resume"}])
            assert bfd._execution_start(Path(t)) == "2026-12-01T04:00:00Z", bad
        _jsonl(Path(t) / "events.jsonl", [{"ts": "2026-12-01T04:00:00Z", "event": "preflight_ok"}])
        assert bfd._execution_start(Path(t)) is None, "prepared, never started"
    assert all(v is None for k, v in b["conditions"].items() if k != "prompt_versions") and b["conditions"]["prompt_versions"] == {}
    for bad in (None, "", "yesterday", "2026-11-30T20:15:42", 5):  # absent, unparseable, naive or not text
        assert bfd._utc_stamp(bad) is None, bad
    assert bfd._utc_stamp("2026-11-30T20:15:42Z") == "2026-11-30T20:15:42Z"
    replay = bfd._conditions({"vendor_hotfixes": {"applies": ["HF-001", "HF-002", "HF-003"]}})
    assert replay["hotfixes"] == 3 and replay["scoring_hotfixes"] is None


def runlist_js(body: str) -> str:
    """Run ``body`` in Node after the template's pure RUNLIST block; "" (and a notice) without Node."""
    node = shutil.which("node")
    if node is None:
        print("SKIP viewer JS: node is not installed (CircleCI's node image has it)", file=sys.stderr)
        SKIPPED.add("viewer JS")
        return ""
    html = TEMPLATE.read_text(encoding="utf-8")
    block = html[html.index("// RUNLIST:BEGIN"):html.index("// RUNLIST:END")]
    r = subprocess.run([node, "-e", block + "\n" + body], capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


@test
def viewer_orders_runs_by_when_they_ran_and_filters_a_window():
    """Most recent first by lock time (last activity as fallback), unknown times last, a window that keeps the selected run."""
    out = runlist_js(r"""
const A=require('node:assert/strict');
const NOW=Date.parse("2026-12-01T12:00:00Z");
const runs=[
 {name:"b-old",started_utc:"2026-11-01T00:00:00Z",last_activity_utc:"2026-12-01T11:00:00Z"},   // resumed lately: the start time still counts
 {name:"a-none"},
 {name:"c-new",started_utc:"2026-12-01T10:00:00Z",locked_utc:"2026-11-20T00:00:00Z"},           // locked long before it ran: the start counts
 {name:"d-active-only",last_activity_utc:"2026-11-28T00:00:00Z"},
 {name:"e-locked-only",locked_utc:"2026-11-29T00:00:00Z",last_activity_utc:"2026-12-01T11:30:00Z"},   // prepared, never started
];
A.deepEqual(runOrder(runs,"recent","",NOW,0),[2,4,3,0,1]);
A.deepEqual(runOrder(runs,"oldest","",NOW,0),[0,3,4,2,1]);
A.deepEqual(runOrder(runs,"name","",NOW,0),[1,0,2,3,4]);
A.deepEqual(runOrder(runs,"digest","",NOW,0),[0,1,2,3,4]);
A.deepEqual(runOrder(runs,"recent","1",NOW,1),[2,1],"24 h: the new run, plus the selected run with no time");
A.deepEqual(runOrder(runs,"recent","7",NOW,2),[2,4,3]);
A.equal(runTimeLabel(runs[2],NOW),"ran 2026-12-01 10:00Z · 2 h ago");
A.equal(runTimeLabel(runs[4],NOW),"locked 2026-11-29 00:00Z · 3 d ago","a lock time is never called a run time");
A.equal(runTimeLabel(runs[3],NOW),"active 2026-11-28 00:00Z · 4 d ago");
A.equal(runTimeLabel(runs[1],NOW),"run time not recorded");
A.equal(defaultRun(runs),2,"no running run: the most recent one");
A.equal(defaultRun([{state:"running"},{started_utc:"2026-12-01T10:00:00Z"}]),0,"a running run still wins");
A.equal(defaultRun([{name:"x"},{name:"y"}]),1,"no times: the last run, as before");
A.equal(ago(NOW-30e3,NOW),"just now");A.equal(ago(NOW-20*60e3,NOW),"20 min ago");
A.equal(ago(NOW-5*3600e3,NOW),"5 h ago");A.equal(ago(NOW-3*864e5,NOW),"3 d ago");A.equal(ago(null,NOW),"");
A.equal(utcShort("2026-12-01T02:15:42Z"),"2026-12-01 02:15Z");A.equal(utcShort(null),"");
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_run_cards_tag_conditions_and_headline_scores():
    """Each run card quotes its lock's version tags and the digest's headline scores, never an invented one."""
    a = json.dumps(CTX["runs"]["run-a"]["conditions"])
    out = runlist_js(rf"""
const A=require('node:assert/strict');
const tags=runTags({{spec_hash:"f6ce19492844604ca1e4",conditions:{a}}}).map(t=>t[0]);
A.deepEqual(tags,["spec f6ce1949","v0.4.0 @97ca1ac1*","pipeline 0.9.3","dojo 0.30.1","HF×2","SHF×0","sorter_v13","rb1"]);
A.deepEqual(runTags({{spec_hash:"replay-2e46818e2b0a",conditions:{{}}}}).map(t=>t[0]),["spec replay-2e46818e2b0a"]);
A.deepEqual(runTags({{}}),[],"no lock: no tags");
A.equal(runTags({{conditions:{{dirty:true,commit:"abc"}}}})[0][2],"dirty");
const head=runHeadline({{scores:{{classification:{{n:8,correct:7,accuracy:0.875}},extraction:{{n:5,mean:0.71234,hub_n:0,hub_mean:null}}}}}});
A.deepEqual(head.map(h=>h.slice(0,2)),[["acc","87.5%"],["ext","0.712"]],"no Hub-GT mean is shown when none was scored");
A.deepEqual(runHeadline({{scores:{{classification:{{n:0,correct:0,accuracy:null}},extraction:{{n:0,mean:null}}}}}}),[]);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def problem_rows_survive_the_document_cap():
    """Past the cap, a held document stays and a healthy archived one is the row left out."""
    healthy = {"id": "ok", "debug": {"issues": ["loop"]}}
    held = {"id": "parked", "debug": {"issues": ["held", "diverted"]}}
    kept, omitted, omitted_healthy = bfd._select_doc_rows([healthy, held], cap=1)
    assert [row["id"] for row in kept] == ["parked"]
    assert (omitted, omitted_healthy) == (1, 1)
    assert CTX["runs"]["run-a"]["docs_omitted_healthy"] == 0


@test
def recorded_detail_beside_the_score_is_quoted_and_an_unscored_label_is_not_a_miss():
    """Subclass, raw Dojo score, false positives, extensions, cost and the reviewer come from the item
    as stored; a label the headline did not score reads as not scored, with the scorer's reason."""
    item = {"item_id": "m1", "reported_cost_usd": 0.0042,
            "pred": {"doc_type": "merger_agreement", "doc_subclass": "all_cash", "schema_extensions_requested": [],
                     "review_verdict": "decision_escalates", "reviewer_doc_type": None,
                     "classification_arbiter_decision": "accept_sorter",
                     "extracted_data": {"target": "Beta", "maud_clauses": ["No-Shop: Yes"]}},
            "score": {"overall_extraction_score": 0.9, "raw_dojo": {"overall_extraction_score": 0.8},
                      "field_scores": {"target": 1.0, "acquirer": 0.5}, "maud_accuracy": 0.75,
                      "n_hallucinated": 1, "hallucinated_fields": ["merger_sub"],
                      "subclass_unscored": {"agreement_date": "schema_extension_not_requested",
                                            "maud_clauses": "scored_as_maud_accuracy"}}}
    row = {"expected_fields": {"target": "Beta", "acquirer": "Alpha", "agreement_date": "2020-01-01",
                               "keywords": "merger", "maud_clause_labels": '{"No-Shop": {"answer": "Yes"}}',
                               "context_window_band": "<=4k"}}
    assert bfd._pred_subclass(item) == "all_cash"
    assert bfd._raw_score(item) == 0.8
    assert bfd._false_positives(item) == {"n": 1, "fields": ["merger_sub"]}
    assert bfd._extensions(item) == {"requested": [], "not_requested": ["agreement_date"]}
    assert bfd._item_cost(item) == 0.0042 and bfd._item_cost({"reported_cost_usd": True}) is None
    assert bfd._reviewer(item) == {"verdict": "decision_escalates", "doc_type": None, "confidence": None,
                                   "failed": True, "arbiter": "accept_sorter"}
    ok = {"pred": {"review_verdict": "decision_accepts", "reviewer_doc_type": "contract", "reviewer_confidence": 0.9}}
    assert bfd._reviewer(ok)["failed"] is False and bfd._reviewer({"pred": {}}) is None
    assert bfd._field_notes(item, row) == [{"field": "acquirer", "kind": "stored_score", "score": 0.5}]
    assert bfd._unscored_fields(item, row) == [
        {"field": "agreement_date", "reason": "schema_extension_not_requested"},
        {"field": "keywords", "reason": "not_in_scored_schema"},
        {"field": "maud_clauses", "reason": "scored_as_maud_accuracy", "score": 0.75},
    ]
    # An item written before per-field scores: the MAUD labels are never compared with the stored
    # maud_clauses list, and a field the scorer named as unscored is not listed as missing.
    legacy = {"pred": item["pred"], "score": {"subclass_unscored": {"agreement_date": "schema_extension_not_requested"}}}
    notes = bfd._field_notes(legacy, row)
    assert {n["field"] for n in notes} == {"acquirer", "keywords"}, notes
    assert bfd._unscored_fields(legacy, row) == [{"field": "agreement_date", "reason": "schema_extension_not_requested"}]
    assert bfd._tokens([], [item, {"reported_cost_usd": 0.001}, {}]) == {
        "prompt": 0, "completion": 0, "cost_usd": 0.0052, "cost_items": 2}
    assert "cost_usd" not in bfd._tokens([], [{}])


@test
def every_sandbox_unscored_reason_token_has_a_viewer_label():
    """The viewer words each ``subclass_unscored`` reason the sandbox scorer writes (no raw token)."""
    src = (REPO_ROOT / "src" / "mailroom_sandbox" / "scoring_hotfixes.py").read_text(encoding="utf-8")
    tokens = {m.group(1) for m in re.finditer(r'^(?:OUTSIDE_SUBCLASS_SCHEMA|EXTENSION_NOT_REQUESTED) = "([a-z_]+)"', src, re.M)}
    assert tokens == {"outside_subclass_schema", "schema_extension_not_requested"}, tokens
    block = re.search(r"const UNSCORED=\{(.*?)\};", TEMPLATE.read_text(encoding="utf-8"), re.S)
    assert block, "floor.template.html lost its UNSCORED label map"
    labelled = set(re.findall(r"([a-z_]+):\"", block.group(1)))
    assert tokens <= labelled, tokens - labelled


@test
def field_notes_quote_stored_values_and_do_not_score():
    """A stored field score below 1 is quoted. A value gap is listed only when both sides were stored."""
    scored = bfd._field_notes({"score": {"field_scores": {"sender": 0.0, "date": 1}}}, None)
    assert scored == [{"field": "sender", "kind": "stored_score", "score": 0.0}]
    compared = bfd._field_notes(
        {"pred": {"extracted_data": {"sender": "Ada", "date": None}}},
        {"expected_fields": {"sender": "Bea", "date": "2020", "gt_presence": "{}"}},
    )
    assert compared == [
        {"field": "sender", "kind": "value", "expected": "bea", "recorded": "ada"},
        {"field": "date", "kind": "missing", "expected": "2020"},
    ]
    assert bfd._field_notes({}, {"expected_fields": {"sender": "Bea"}}) == []
    # annotation keys, empty-container labels and stale Hub labels are not extraction targets
    # (DOC-a2be49cc07e80dd8 scored 1.0 in shadow-0050 yet listed eight "missing" fields)
    quiet = bfd._field_notes(
        {"pred": {"extracted_data": {"entity_name": "Solazyme"}},
         "score": {"overall_extraction_score": 1.0, "stale_hub_labels": {"intent": "intent_heuristic"}}},
        {"expected_fields": {"entity_name": "Solazyme", "context_window_band": "<=4k",
                             "intent_confidence": "0.9", "denial_reasons": "[]",
                             "cuad_clause_labels": "{}", "intent": "notice"}},
    )
    assert quiet == [], quiet
    vendored = REPO_ROOT / "vendor" / "llm-dojo-scoring" / "src"
    sys.path.insert(0, str(vendored))
    try:
        from llm_dojo_scoring.schemas.gt_metadata import ANNOTATION_KEYS
    finally:
        sys.path.remove(str(vendored))
    assert bfd._ANNOTATION_KEYS == ANNOTATION_KEYS, "mirror the Dojo's ANNOTATION_KEYS"
    tail = "a" * 40
    differ = bfd._field_notes(
        {"pred": {"extracted_data": {"sender": tail + "x"}}},
        {"expected_fields": {"sender": tail + "y"}},
    )
    assert differ and differ[0]["kind"] == "value"
    assert bfd._field_notes(
        {"pred": {"extracted_data": {"sender": tail + "x"}}},
        {"expected_fields": {"sender": tail + "X"}},
    ) == []


@test
def mode_node_names_the_stage_to_read():
    """An archived class miss points at classify. A park points at the node it stopped on."""
    assert CTX["runs"]["run-a"]["docs"][1]["debug"]["mode"]["node"] == "human_review"
    shipped = bfd._diagnose(
        {}, [{"node": "archive", "status": "done"}],
        "ship", "archived", None, None, None, "letter", {("catalog_write", "archive")},
    )
    assert shipped["mode"]["node"] == "classify"


@test
def reads_are_numbers_only_and_resumed_sequences_keep_the_last():
    """debug.reads quotes offsets and counts, absent without reads.jsonl; a resumed doc keeps its last calls."""
    text = "Nothing in this sentence may ever appear in a digest, however long the sentence runs on and on."
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run-r"
        run.mkdir()
        _jsonl(run / "items.jsonl", [{"item_id": "d1", "ok": True, "stage": "archived"}])
        base = {"doc": "d1", "node": "classify", "basis": "working", "request_chars": 9, "matched_chars": 9,
                "doc_chars": len(text)}
        (run / "reads.jsonl").write_text(
            "".join(json.dumps({**base, "call": c, "agent": a, "ranges": r}) + "\n"
                    for c, a, r in ((1, "sorter", [[0, 5]]), (2, "judge", [[0, 9]]), (1, "sorter", [[10, 20]])))
            + "{torn", encoding="utf-8")
        row, _ = bfd.build_run("run-r", run, set())
        reads = row["docs"][0]["debug"]["reads"]
        assert [c["agent"] for c in reads["calls"]] == ["sorter"] and reads["union"] == {"sorter": [[10, 20]]}
        assert text[:20] not in json.dumps(row)
        (run / "reads.jsonl").unlink()
        row, _ = bfd.build_run("run-r", run, set())
        assert "reads" not in row["docs"][0]["debug"]


# ── viewer: DOCUMENT panel (the template's READS block, run under Node) ─────────

_RD_DOC = ("Lease between ACME   Properties and Beta Tenants.\nMonthly rent is 2,400 dollars, due on the first day.\n"
           + "Filler sentence about nothing in particular. " * 6
           + "\nParking fee: 75 dollars.\nGoverning   law: Ohio.\n")


def viewer_js(body: str, glue: bool = False) -> str:
    """Run ``body`` in Node after the template's pure READS block (and, with ``glue``, the DOCUMENT panel's DOM glue after it); "" (and a notice) without Node."""
    node = shutil.which("node")
    if node is None:
        print("SKIP viewer JS: node is not installed (CircleCI's node image has it)", file=sys.stderr)
        SKIPPED.add("viewer JS")
        return ""
    html = TEMPLATE.read_text(encoding="utf-8")
    block = html[html.index("// READS:BEGIN"):html.index("// READS:END")]
    esc_line = next(line for line in html.splitlines() if line.startswith("const esc="))
    prelude = next(line for line in html.splitlines() if line.startswith("function runKey(")) + "\n"
    prelude += f"const DOC={json.dumps(_RD_DOC)};\n"
    if glue:
        # everything from the glue banner to the click listener: DOCV, rdEnsure, paintDocPanel and rdAct; the caller's body stubs the DOM
        start = html.index("// ── DOCUMENT panel glue")
        block += "\n" + html[start:html.index("// every panel control is a native <button>", start)]
    r = subprocess.run([node, "-e", prelude + esc_line + "\n" + block + "\n" + body],
                       capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


_RD_SETUP = r"""
const SP=["contracts_specialist","merger_agreement_specialist","tier2_extractor"];   // what the digest saw under a "specialists" node
const at=s=>DOC.indexOf(s);
const rangeOf=(a,b)=>[at(a),at(b)+b.length];
const call=(agent,node,ranges,extra)=>Object.assign({agent,node,basis:"working",ranges,matched:0,request:0},extra||{});
const reads=calls=>({calls,union:{},doc_chars:[...DOC].length});
const fields={rent:"2,400",parking:"75",law:"Ohio",county:"Franklin",party:"acme properties"};
const run=(calls,cls,over)=>rdAnalyse(Object.assign({text:DOC,expected:fields,extracted:{rent:"2400"},reads:reads(calls),
  cls:cls||{gt:"contract",pred:"contract"},specialists:SP},over||{}));
const flags=a=>Object.fromEntries(a.rows.map(r=>[r.field,r.flag]));
"""


@test
def viewer_flags_not_read_read_and_not_in_text():
    """A value outside every specialist range is not read, inside none, absent not in text."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const head=rangeOf("Lease between","dollars, due on the first day.");   // rent, party, not the parking line
const f=flags(run([call("contracts_specialist","extract",[head])]));
A.equal(f.rent,"");                       // inside a specialist range: no flag
A.equal(f.party,"");                      // whitespace and case-insensitive occurrence, inside
A.equal(f.parking,"not read");            // occurs, outside every range
A.equal(f.law,"not read");
A.equal(f.county,"not in text");          // absent from the working text
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_colours_come_from_own_properties_only():
    """An agent named like an Object.prototype member gets the default swatch, never a function's source."""
    out = viewer_js(r"""
const A=require('node:assert/strict');
for(const name of ["toString","constructor","hasOwnProperty","__proto__","valueOf"]){
  const color=rdColor(name,rdGroup(name,new Set()));
  A.match(color,/^#[0-9a-f]{6}$/i,name);
}
A.equal(rdColor("sorter","sorter"),"#eb6834");                    // a named role keeps its colour
A.equal(rdColor("brand_new_specialist","specialist"),RD_SPECIALIST);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_gives_each_agent_and_node_its_own_lane():
    """Both arbiters record as agent "arbiter"; the extraction one at "arbiter", the classification one at "classification_arbiter"."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const calls=[call("arbiter","arbiter",[[0,10]]),call("arbiter","classification_arbiter",[[20,30]]),call("arbiter","classification_arbiter",[[40,50]]),
  call("contracts_specialist","extract",[[0,5]]),call("judge","judge_verify",[[0,5]])];
const m=rdModel(reads(calls),SP);
const arb=m.lanes.filter(g=>g.agent==="arbiter");
A.equal(arb.length,2);
A.deepEqual(arb.map(g=>g.label),["arbiter","arbiter · classification_arbiter"]);   // the node equal to the agent adds nothing to the label
A.deepEqual(m.lanes.filter(g=>g.agent!=="arbiter").map(g=>g.label),["contracts_specialist","judge"]);   // an agent with one lane keeps its bare name
A.deepEqual(m.lanes.filter(g=>g.agent!=="arbiter").map(g=>g.full),["contracts_specialist · extract","judge · judge_verify"]);   // ... and the full name stays in the tooltip
A.deepEqual(arb.map(g=>g.calls.length),[1,2]);
A.notEqual(arb[0].key,arb[1].key);
A.notEqual(arb[0].color,arb[1].color);                                            // two lanes, two swatches
A.equal(arb[0].color,"#0f8f62");                                                  // the first keeps the agent's role colour
A.equal(new Set(m.lanes.map(g=>g.key)).size,m.lanes.length);
const html=rdPanelHtml({id:"d",reads:reads(calls),cls:{gt:"contract",pred:"contract"},specialists:SP,status:"unavailable",reason:"x",data:null,
  on:[rdLaneKey("arbiter","classification_arbiter")],callOff:[],original:false,field:null,hit:0,cache:{}});
A.equal((html.match(/class="mm-lane/g)||[]).length,4);                           // arbiter x2, specialist, judge
A.equal((html.match(/data-rd="agent"/g)||[]).length,4);
const lane=(a,n)=>`data-lane="${esc(rdLaneKey(a,n))}"`;
A.ok(html.includes(`data-rd="agent" ${lane("arbiter","classification_arbiter")}`));
A.match(html,/arbiter · classification_arbiter ×2/);
// the toggle states are per lane: only the classification arbiter is on here
A.match(html,new RegExp(lane("arbiter","classification_arbiter").replace(/[\[\]]/g,"\\$&")+'[^>]*aria-pressed="true"'));
A.match(html,new RegExp(lane("arbiter",null).replace(/[\[\]]/g,"\\$&")+'[^>]*aria-pressed="false"'));
A.match(html,/mm-lane off" role="img" aria-label="arbiter: 1 call/);
// only a lane that needs its node shows it, in a span of its own (the minimap clips the agent, never the node)
A.equal((html.match(/class="mm-nd"/g)||[]).length,1);
A.match(html,/<span class="mm-ag">arbiter<\/span><span class="mm-nd">\u00a0· classification_arbiter<\/span>/);
A.match(html,/aria-label="contracts_specialist · extract: 1 call/);                 // the full name stays in the tooltip and the label
A.match(html,/<span class="mm-ag">contracts_specialist<\/span><\/span>/);              // ... but a lone lane's visible text is the agent alone
// specialists, and only specialists, start on
const on=new Set(),seen=new Set();rdAdopt(m,seen,on);
A.deepEqual([...on],[rdLaneKey("contracts_specialist","extract")]);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_calls_without_a_node_keep_one_lane_per_agent():
    """An older digest has no node on its calls; a node equal to the agent is no different from none."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const legacy=[{agent:"arbiter",basis:"working",ranges:[[0,5]]},{agent:"arbiter",node:null,basis:"working",ranges:[[6,9]]},
  {agent:"arbiter",node:"arbiter",basis:"working",ranges:[[9,12]]},{agent:"sorter",node:"",basis:"working",ranges:[[0,5]]}];
const m=rdModel({calls:legacy,union:{},doc_chars:20},SP);
A.deepEqual(m.lanes.map(g=>[g.key,g.label,g.calls.length]),[[rdLaneKey("sorter"),"sorter",1],[rdLaneKey("arbiter"),"arbiter",3]]);
A.deepEqual(m.lanes.map(g=>g.color),["#eb6834","#0f8f62"]);
A.deepEqual(m.lanes[1].calls.map(c=>c.n),[1,2,3]);
A.equal(rdLaneKey("arbiter",null),rdLaneKey("arbiter",""));A.equal(rdLaneKey("arbiter","arbiter"),rdLaneKey("arbiter"));A.equal(rdLaneKey("arbiter",5),rdLaneKey("arbiter"));
A.equal(rdModel(null,SP).lanes.length,0);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_lane_keys_are_safe_for_hostile_agent_and_node_names():
    """Agent and node names that are Object.prototype members, separators or markup stay plain data."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const names=["__proto__","constructor","toString","hasOwnProperty","a/b","a","b","<img src=x>"];
const calls=[];names.forEach(a=>names.forEach(n=>calls.push(call(a,n,[[0,3]]))));
const m=rdModel(reads(calls),SP);
A.equal(m.lanes.length,names.length*names.length-0);                    // an agent at a node named like itself is its own lane, so 64 pairs give 64 lanes
A.equal(new Set(m.lanes.map(g=>g.key)).size,m.lanes.length);            // "a/b" at no node is not "a" at node "b"
A.ok(m.lanes.every(g=>/^#[0-9a-f]{6}$/i.test(g.color)),m.lanes.map(g=>g.color).join());
const k1=rdLaneKey("a/b",null),k2=rdLaneKey("a","b");A.notEqual(k1,k2);
const on=new Set(),seen=new Set();rdAdopt(m,seen,on);rdAdopt(m,seen,on);
A.equal(seen.size,m.lanes.length);
const html=rdPanelHtml({id:"d",reads:reads(calls),cls:{},specialists:["__proto__"],status:"unavailable",reason:"x",data:null,on:[...on],callOff:[],original:false,field:null,hit:0,cache:{}});
A.doesNotMatch(html,/<img src=x>/);A.match(html,/&lt;img src=x&gt;/);
A.deepEqual(rdModel(reads([call("__proto__","constructor",[[0,1]])]),["__proto__"]).lanes.map(g=>[g.label,g.full,g.group]),[["__proto__","__proto__ · constructor","specialist"]]);
// no string can take the panel down: lone surrogates, "%", quotes and separators all make a key
const odd=["a\ud800","x\udc00","\ud800","a%2Fb","a/b","%","\"","\\","caf\u00e9","\ud83d\ude00","a\u0000b",""];
for(const a of odd)for(const n of odd){
 const k=rdLaneKey(a,n);A.equal(typeof k,"string");
 const m2=rdModel(reads([call(a,n,[[0,3]])]),SP);A.equal(m2.lanes.length,1);A.equal(m2.lanes[0].key,k);
 A.equal(typeof rdPanelHtml({id:"d",reads:reads([call(a,n,[[0,3]])]),cls:{},specialists:SP,status:"unavailable",reason:"x",data:null,on:[k],callOff:[],original:false,field:null,hit:0,cache:{}}),"string")}
const owner=new Map();                                                    // one key per (agent, node), where a node equal to the agent (or empty) means the agent's own lane
for(const a of odd)for(const n of odd){const id=a+"\u0001"+(n===a?"":n),k=rdLaneKey(a,n);if(owner.has(k))A.equal(owner.get(k),id);owner.set(k,id)}
A.equal(owner.size,new Set([...owner.values()]).size);
A.notEqual(rdLaneKey("a%2Fb",null),rdLaneKey("a/b",null));A.notEqual(rdLaneKey("a","b/c"),rdLaneKey("a/b","c"));
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_field_flags_do_not_depend_on_lanes():
    """Splitting a specialist's retry from its first call, or adding arbiter reads, moves no flag."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const first=rangeOf("Lease between","dollars, due on the first day."),later=rangeOf("Governing","Ohio.");
const split=[call("contracts_specialist","extract",[first]),call("contracts_specialist","retry_extract",[later])];
const joined=[call("contracts_specialist",null,[first]),call("contracts_specialist",null,[later])];
const arbiters=[call("arbiter","arbiter",[[0,DOC.length]]),call("arbiter","classification_arbiter",[[0,DOC.length]])];
const f=c=>flags(run(c));
A.deepEqual(f(split),f(joined));
A.equal(f(split).law,"");A.equal(f(split).parking,"not read");A.equal(f(split).county,"not in text");
A.deepEqual(f(split.concat(arbiters)),f(split));                    // the arbiters read everything, and still no field counts as read by them
A.deepEqual(run(split).ran,["contracts_specialist"]);               // one agent, however many lanes
A.deepEqual(flags(run([call("sorter","classify",[first])],{gt:"contract",pred:"correspondence"})),
  flags(run([call("sorter",null,[first])],{gt:"contract",pred:"correspondence"})));
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_new_specialist_lanes_start_on():
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
// a retry lane that shows up while the run is live joins the lanes already painted; a non-specialist lane never does
const on=new Set(),seen=new Set();
rdAdopt(rdModel(reads([call("contracts_specialist","extract",[[0,3]]),call("arbiter","arbiter",[[0,3]])]),SP),seen,on);
A.deepEqual([...on],[rdLaneKey("contracts_specialist","extract")]);
on.delete(rdLaneKey("contracts_specialist","extract"));                   // the viewer turned it off ...
rdAdopt(rdModel(reads([call("contracts_specialist","extract",[[0,3]]),call("contracts_specialist","retry_extract",[[3,6]]),call("arbiter","arbiter",[[0,3]])]),SP),seen,on);
A.deepEqual([...on],[rdLaneKey("contracts_specialist","retry_extract")]);   // ... and a later poll does not turn it back on
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_every_specialist_call_counts_retries_included():
    """A retry that read the missing part clears the flag; non-specialists never do."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const first=call("contracts_specialist","extract",[rangeOf("Lease between","first day.")]);
const retry=call("contracts_specialist","retry_extract",[rangeOf("Parking fee","Ohio.")]);
A.equal(flags(run([first])).parking,"not read");
A.equal(flags(run([first,retry])).parking,"");
const judge=call("judge","judge_verify",[rangeOf("Parking fee","Ohio.")]);
A.equal(flags(run([first,judge])).parking,"not read");          // a judge's read is not a specialist's
const other=call("merger_agreement_specialist","extract",[rangeOf("Parking fee","Ohio.")]);
A.equal(flags(run([first,other],{gt:"contract",pred:"contract"})).parking,"");   // pred==gt: the dispatched specialist counts
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_misrouted_replaces_not_read():
    """No specialist for the true class ran: every field that occurs is misrouted, an absent one stays not in text."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const wrong=call("merger_agreement_specialist","extract",[rangeOf("Lease between","Ohio.")]);
const f=flags(run([wrong],{gt:"contract",pred:"merger_agreement"}));
A.deepEqual([f.rent,f.parking,f.law,f.party],["misrouted","misrouted","misrouted","misrouted"]);
A.equal(f.county,"not in text");
const none=run([call("sorter","classify",[[0,10]])],{gt:"contract",pred:"contract"});
A.equal(flags(none).rent,"no specialist ran");                  // classified correctly, but no specialist ran at all
A.equal(flags(run([call("sorter","classify",[[0,10]])],{gt:"contract",pred:"letter"})).rent,"misrouted");   // wrong class and no specialist: still misrouted
A.equal(flags(none).county,"not in text");                       // an absent value keeps its own flag
A.equal(flags(run([call("contracts_specialist","extract",[[0,DOC.length]])],{gt:"contract",pred:"letter"})).rent,"");  // the gt class's specialist ran: not misrouted
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_does_not_claim_not_read_without_exact_ranges():
    """A raw-basis or size-skipped specialist call has no exact ranges: not read is withheld and said so."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const raw=call("contracts_specialist","extract",[[0,5]],{basis:"raw"});
const a=run([raw]);
A.equal(flags(a).parking,"");A.equal(a.unknown,1);
const skipped=call("contracts_specialist","extract",[],{skipped:"too_large"});
A.equal(flags(run([skipped])).parking,"");
A.equal(flags(run([raw])).county,"not in text");                 // that flag needs no reads
const absent=rdAnalyse({text:DOC,expected:fields,extracted:{},reads:null,cls:{gt:"contract",pred:"contract"},specialists:SP});
A.equal(flags(absent).parking,"");A.equal(flags(absent).county,"not in text");A.equal(absent.noReads,true);
const bad=rdAnalyse({text:DOC+"x",expected:fields,extracted:{},reads:reads([call("contracts_specialist","extract",[[0,5]])]),cls:{gt:"contract",pred:"contract"},specialists:SP});
A.equal(flags(bad).parking,"");A.equal(bad.lengthMismatch,true);   // ranges cannot be trusted against another length
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_occurrence_search_maps_back_to_original_offsets():
    """Whitespace runs and case collapse; astral characters keep code-point offsets aligned to UTF-16 text."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const nt=rdNormalize(DOC);
const hit=rdFind(nt,rdNormalize("acme properties").norm,50);
A.equal(hit.length,1);A.equal(DOC.slice(hit[0][0],hit[0][1]),"ACME   Properties");
const law=rdFind(nt,rdNormalize("GOVERNING LAW: ohio").norm,50);
A.equal(DOC.slice(law[0][0],law[0][1]),"Governing   law: Ohio");
// a text with an emoji before the value: the recorded range is in code points
const t="\u{1F600}\u{1F600} fee 75 dollars";
const cp=[...t].indexOf("7");
const a=rdAnalyse({text:t,expected:{fee:"75"},extracted:{},reads:{calls:[call("contracts_specialist","extract",[[cp,cp+2]])],union:{},doc_chars:[...t].length},cls:{gt:"contract",pred:"contract"},specialists:SP});
A.equal(a.rows[0].flag,"");A.equal(a.lengthMismatch,false);
const b=rdAnalyse({text:t,expected:{fee:"75"},extracted:{},reads:{calls:[call("contracts_specialist","extract",[[0,3]])],union:{},doc_chars:[...t].length},cls:{gt:"contract",pred:"contract"},specialists:SP});
A.equal(b.rows[0].flag,"not read");
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_raw_length_neither_withholds_flags_nor_scales_the_minimap():
    """Working text of 17 characters with calls [raw 30, working 17]: flags stand, a [0,5) band sits at 5/17."""
    out = viewer_js(r"""
const A=require('node:assert/strict');
const w="fee 75 dollars  x".slice(0,17);
A.equal([...w].length,17);
const calls=[{agent:"intake",node:"intake",basis:"raw",ranges:[[0,30]],matched:0,request:0},
 {agent:"contracts_specialist",node:"extract",basis:"working",ranges:[[0,5]],matched:0,request:0}];
const SP=["contracts_specialist"];
// the builder's doc_chars is 17 (working-basis calls only), or null when none recorded one: neither withholds
for(const dc of [17,null]){
 const a=rdAnalyse({text:w,expected:{fee:"75",none:"zzz"},extracted:{},reads:{calls,union:{},doc_chars:dc},cls:{gt:"contract",pred:"contract"},specialists:SP});
 A.equal(a.lengthMismatch,false);
 A.equal(a.rows[0].flag,"not read");            // "75" is at 4..6, outside [0,5): judged, not withheld
 A.equal(a.rows[1].flag,"not in text");
}
const mm=rdPanelHtml({id:"d",reads:{calls,union:{},doc_chars:null},cls:{gt:"contract",pred:"contract"},specialists:SP,status:"ok",reason:"",
 data:{working:w,original:w,expected:{fee:"75"},extracted:{},class:{gt:"contract",pred:"contract"},rewritten:false,overlap:null},
 on:[rdLaneKey("contracts_specialist","extract")],callOff:[],original:false,field:null,hit:0,cache:{}});
const lane=mm.split('class="mm-lane').find(x=>x.includes("contracts_specialist")&&x.includes("mm-r"));
const width=+lane.match(/mm-r" style="left:([\d.]+)%;width:([\d.]+)%/)[2];
A.ok(Math.abs(width-100*5/17)<0.01,"width "+width);   // 5/17 = 29.4% of the loaded text, not 5/30 = 16.7%
const mm17=rdPanelHtml({id:"d",reads:{calls,union:{},doc_chars:17},cls:{},specialists:SP,status:"ok",reason:"",data:{working:w,original:null,expected:{},extracted:{},class:{},rewritten:false,overlap:null},on:[],callOff:[],original:false,field:null,hit:0,cache:{}});
A.doesNotMatch(mm17,/Bands withheld/);
const nt=rdPanelHtml({id:"d",reads:{calls,union:{},doc_chars:30},cls:{},specialists:SP,status:"unavailable",reason:"x",data:null,on:[],callOff:[],original:false,field:null,hit:0,cache:{}});
A.ok(/width:16\.667%/.test(nt));                     // no text loaded: doc_chars is the fallback scale
A.doesNotMatch(mm,/Bands withheld/);
// a real difference between the served working text and the recorded working length still withholds, naming the working text
const bad=rdPanelHtml({id:"d",reads:{calls,union:{},doc_chars:17},cls:{},specialists:SP,status:"ok",reason:"",
 data:{working:w+"zz",original:null,expected:{},extracted:{},class:{},rewritten:false,overlap:null},on:[],callOff:[],original:false,field:null,hit:0,cache:{}});
A.match(bad,/Bands withheld[\s\S]*served working text has 19[\s\S]*working text of 17/);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_withholds_bands_when_the_ranges_are_from_another_attempt():
    """text_pairing "different" (digest hashed the stored text) withholds bands and flags, naming the attempt."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const w=DOC,calls=[call("contracts_specialist","extract",[rangeOf("Lease between","first day.")])];
const panel=pairing=>rdPanelHtml({id:"d",reads:{calls,union:{},doc_chars:[...w].length,...(pairing?{text_pairing:pairing}:{})},cls:{gt:"contract",pred:"contract"},specialists:SP,
 status:"ok",reason:"",data:{working:w,original:null,expected:{parking:"75"},extracted:{},class:{gt:"contract",pred:"contract"},rewritten:false,overlap:null},
 on:[rdLaneKey("contracts_specialist","extract")],callOff:[],original:false,field:null,hit:0,cache:{}});
A.match(panel("different"),/Bands withheld[\s\S]*different text than the one stored or served/);
A.doesNotMatch(panel("different"),/rd-seg[^>]*linear-gradient/);A.match(panel("match"),/rd-seg[^>]*linear-gradient/);   // painted only when paired
for(const ok of ["match","missing",""])A.doesNotMatch(panel(ok),/Bands withheld/);   // match, no text to compare, or an old store
const mk=pairing=>rdAnalyse({text:w,expected:{parking:"75"},extracted:{},reads:{calls,union:{},doc_chars:[...w].length,...(pairing?{text_pairing:pairing}:{})},cls:{gt:"contract",pred:"contract"},specialists:SP});
A.equal(mk("different").textMismatch,true);A.equal(mk("different").rows[0].flag,"");     // not judged: no "not read" claim
A.equal(mk("match").textMismatch,false);A.equal(mk("match").rows[0].flag,"not read");
A.equal(mk("").textMismatch,false);A.equal(mk("").rows[0].flag,"not read");               // old store: length check only
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


# Node names of the vendored graph (plus the retry and arbiter lanes it records), and agents of every colour family.
_RD_GRAPH_NODES = ["classify", "extract", "judge_verify", "review_classify", "retry_classify", "retry_extract",
                   "classification_arbiter", "boss_escalation", "arbiter"]


@test
def viewer_single_lane_agent_keeps_its_figure_role_colour_whatever_its_node():
    """An agent with one lane is drawn exactly as before lanes existed: rdColor(agent), not a lighter shade of it."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const NODES=%s;
const agents=["sorter","sorter_reviewer","judge","completeness_judge","arbiter","boss","intake","jev","contracts_specialist","tier2_extractor",
  "decisions:classification","decisions:extraction_gate","decisions:closed_field_resolver","decisions:something_new"];
const before=a=>rdColor(a,rdGroup(a,new Set(SP)));                          // what the viewer drew before lanes: one swatch per agent
for(const a of agents)for(const n of NODES){
  const one=rdModel(reads([call(a,n,[[0,3]])]),SP);
  A.equal(one.lanes.length,1);
  A.equal(one.lanes[0].color,before(a),a+" at "+n);
  const twice=rdModel(reads([call(a,n,[[0,3]]),call(a,n,[[4,6]])]),SP);       // several calls at one node are still one lane
  A.equal(twice.lanes.length,1);A.equal(twice.lanes[0].color,before(a),a+" x2 at "+n)}
// the cases that used to change: literal colours, so a change to rdColor shows here too
const lit=[["sorter_reviewer","review_classify","#f7a98b"],["boss","boss_escalation","#898781"],["arbiter","classification_arbiter","#0f8f62"],
  ["sorter","retry_classify","#eb6834"],["contracts_specialist","retry_extract","#1baf7a"]];
for(const [a,n,c] of lit)A.equal(rdModel(reads([call(a,n,[[0,3]])]),SP).lanes[0].color,c,a+" at "+n);
A.equal(rdModel(reads([call("contracts_specialist",null,[[0,3]])]),SP).lanes[0].color,RD_SPECIALIST);   // a node-less call keeps the agent's colour
console.log("ok");
""" % json.dumps(_RD_GRAPH_NODES))
    assert out == "" or out.strip() == "ok"


@test
def viewer_lanes_of_one_agent_never_share_a_swatch():
    """Shades follow a lane's ordinal within its agent (run order), so real graph nodes cannot collide; past the shades the label tells lanes apart."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const NODES=%s;
const agents=["contracts_specialist","sorter","sorter_reviewer","arbiter","boss","intake","decisions:classification","decisions:something_new"];
const M=RD_SHADES.length;
const mk=(a,ns)=>ns.map((n,i)=>call(a,n,[[i,i+1]]));
const lanesOf=(a,ns,extra)=>rdModel(reads(mk(a,ns).concat(extra||[])),SP).lanes.filter(g=>g.agent===a);
for(const a of agents){
  const base=rdColor(a,rdGroup(a,new Set(SP)));
  for(const ns of [NODES,[...NODES].reverse(),["review_classify","classify","judge_verify","extract","boss_escalation","retry_extract"]]){
    for(let n=2;n<=Math.min(M,ns.length);n++){
      const ls=lanesOf(a,ns.slice(0,n));
      A.equal(ls.length,n);
      A.equal(new Set(ls.map(g=>g.color)).size,n,a+" "+ns.slice(0,n).join()+" share a swatch: "+ls.map(g=>g.color));
      A.equal(ls.find(g=>g.key===rdLaneKey(a,ns[0])).color,base,a+": the first lane keeps the agent's colour");     // run order, not name order
    }
    // past the shades: swatches repeat, labels never do
    const all=lanesOf(a,ns);
    if(ns.length>M){A.ok(new Set(all.map(g=>g.color)).size<all.length);A.equal(new Set(all.map(g=>g.label)).size,all.length)}
  }
  // a lane that turns up later never recolours the ones already drawn, and other agents' lanes do not move anyone
  const calls=mk(a,NODES),others=[call("zz_other_specialist","extract",[[0,1]]),call("aa","retry",[[0,1]])];
  for(let k=1;k<NODES.length;k++){
    const before=rdModel(reads(calls.slice(0,k)),SP).lanes.filter(g=>g.agent===a);
    const after=rdModel(reads(calls.slice(0,k+1).concat(others)),SP).lanes.filter(g=>g.agent===a);
    for(const g of before)A.equal(after.find(x=>x.key===g.key).color,g.color,a+" lane "+g.node+" recoloured by a later lane")}
}
// the realistic collisions of the previous scheme: one decision agent recorded at several graph nodes
const dc=lanesOf("decisions:classification",["classify","extract","judge_verify","retry_classify","retry_extract","classification_arbiter"]);
A.equal(new Set(dc.map(g=>g.color)).size,6);
console.log("ok");
""" % json.dumps(_RD_GRAPH_NODES))
    assert out == "" or out.strip() == "ok"


@test
def viewer_lane_shades_stay_visible_on_the_dark_page():
    """Every lightened lane shade is at least 3:1 against the minimap track and keeps the band text readable; shade 0 is the role colour, which this check does not hold to 3:1."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
// WCAG 2 contrast against the minimap track (#0d141d) for the swatch, and of the document text (#c5d0dc) under a band at alpha 0x55 on #070b10
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const relLum=c=>{const [r,g,b]=c.map(v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)});return .2126*r+.7152*g+.0722*b};
const contrast=(a,b)=>{const x=relLum(a),y=relLum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
const TRACK=rgb("#0d141d"),TEXT_BG=rgb("#070b10"),TEXT=rgb("#c5d0dc");
const underBand=c=>c.map((v,i)=>v*0x55/255+TEXT_BG[i]*(1-0x55/255));
A.equal(RD_SHADES[0],0);                                                    // slot 0 is the agent's own colour
A.equal(new Set(RD_SHADES).size,RD_SHADES.length);
for(const base of new Set([RD_SPECIALIST,RD_DECISION,RD_OTHER,...Object.values(RD_COLORS)])){
  const cols=RD_SHADES.map(k=>rgb(rdShade(base,k)));
  RD_SHADES.forEach((k,i)=>{
    if(k!==0)A.ok(contrast(cols[i],TRACK)>=3,base+" "+k+" is "+contrast(cols[i],TRACK).toFixed(2)+":1 on the track");
    A.ok(contrast(TEXT,underBand(cols[i]))>=4.5,base+" "+k+" under text "+contrast(TEXT,underBand(cols[i])).toFixed(2));
    for(let j=i+1;j<cols.length;j++)A.ok(Math.hypot(...cols[i].map((v,a)=>v-cols[j][a]))>=18,base+" "+k+" vs "+RD_SHADES[j]+" look alike")});
}
// the contrast arithmetic is WCAG's: white on black is 21:1, equal colours are 1:1
A.ok(Math.abs(contrast([255,255,255],[0,0,0])-21)<1e-9);A.equal(contrast([9,9,9],[9,9,9]),1);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


_RD_DOM_STUB = r"""
// the glue calls run(), so this stub replaces _RD_SETUP's helper of that name with the three it needs
const call=(agent,node,ranges)=>({agent,node,basis:"working",ranges,matched:0,request:0});
const reads=calls=>({calls,union:{},doc_chars:[...DOC].length});
// a minimal DOM: the panel's innerHTML is parsed back into the buttons it holds, so rdAct finds and focuses them as a browser would
const unesc=t=>t.replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,"<").replace(/&gt;/g,">").replace(/&amp;/g,"&");
const focused=[],panel={innerHTML:""},pane={scrollTop:0};
function buttons(){
  return [...panel.innerHTML.matchAll(/<button\b([^>]*)>/g)].map(m=>{
    const ds={};for(const a of m[1].matchAll(/\sdata-([a-z-]+)="([^"]*)"/g))ds[a[1].replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=unesc(a[2]);
    return {dataset:ds,pressed:(/aria-pressed="(true|false)"/.exec(m[1])||[])[1]==="true",focus(){focused.push(this)}}}).filter(b=>b.dataset.rd!==undefined)}
const document={getElementById:id=>id==="docPanel"?panel:id==="pane"?pane:null,
  querySelectorAll:sel=>sel==="#docPanel [data-rd]"?buttons():[]};
const D={graph_reference:{node_agents:{}}},LIVE=false,holdLive=false;
let selDoc="d1",CALLS=[];
const mkDoc=id=>({id,gt:"contract",pred:"contract",debug:{reads:reads(CALLS)}});
const run=()=>({name:"r1",docs:[mkDoc("d1"),mkDoc("d2")],replay:false,node_agents:{}});
const lane=(a,n)=>buttons().find(b=>b.dataset.rd==="agent"&&b.dataset.lane===rdLaneKey(a,n));
const click=b=>{if(!b)throw new Error("no such button");rdAct(b)};
"""


@test
def viewer_lane_toggles_work_through_the_dom_glue():
    """rdAct (data-lane) and rdEnsure (rdAdopt) run against a stub DOM: toggling one lane moves only that lane, and a lane that appears later starts on."""
    out = viewer_js(_RD_DOM_STUB + r"""
const A=require('node:assert/strict');
CALLS=[call("contracts_specialist","extract",[[0,5]]),call("contracts_specialist","extract",[[6,9]]),call("contracts_specialist","retry_extract",[[5,9]]),
  call("arbiter","arbiter",[[0,5]]),call("arbiter","classification_arbiter",[[9,12]])];
paintDocPanel();
const state=()=>Object.fromEntries(buttons().filter(b=>b.dataset.rd==="agent").map(b=>[b.dataset.lane,b.pressed]));
const K=(a,n)=>rdLaneKey(a,n);
// 1. a first paint adopts the specialist lanes (rdEnsure -> rdAdopt) and no other
A.deepEqual(state(),{[K("contracts_specialist","extract")]:true,[K("contracts_specialist","retry_extract")]:true,[K("arbiter")]:false,[K("arbiter","classification_arbiter")]:false});
// 2. a lane button toggles that lane alone (the two arbiter lanes share data-agent, so only data-lane tells them apart) and keeps focus on it
click(lane("arbiter","classification_arbiter"));
A.equal(state()[K("arbiter","classification_arbiter")],true);A.equal(state()[K("arbiter")],false);
A.equal(focused.at(-1).dataset.lane,K("arbiter","classification_arbiter"));
click(lane("contracts_specialist","retry_extract"));
A.equal(state()[K("contracts_specialist","retry_extract")],false);A.equal(state()[K("contracts_specialist","extract")],true);
click(lane("contracts_specialist","retry_extract"));A.equal(state()[K("contracts_specialist","retry_extract")],true);
// 3. a per-call toggle belongs to its lane and keeps focus on that call
const callBtn=i=>buttons().find(b=>b.dataset.rd==="call"&&b.dataset.i===String(i));
A.equal(callBtn(0).dataset.lane,K("contracts_specialist","extract"));A.equal(callBtn(0).pressed,true);
click(callBtn(0));A.equal(callBtn(0).pressed,false);A.equal(callBtn(1).pressed,true);A.equal(focused.at(-1).dataset.i,"0");
click(callBtn(0));A.equal(callBtn(0).pressed,true);
// 4. a lane that first appears on a later poll: a specialist starts on, other lanes start off, and the viewer's choices stay
click(lane("contracts_specialist","extract"));                                   // viewer turns extract off
CALLS=CALLS.concat([call("contracts_specialist","retry_extract_2",[[1,2]]),call("arbiter","zzz",[[1,2]])]);
paintDocPanel();
const s=state();
A.equal(s[K("contracts_specialist","retry_extract_2")],true);                       // new specialist lane: on
A.equal(s[K("arbiter","zzz")],false);                                                // new non-specialist lane: off
A.equal(s[K("contracts_specialist","extract")],false);                              // an earlier choice survives the poll
A.equal(s[K("arbiter","classification_arbiter")],true);
// 5. another document starts again from its own specialists
selDoc="d2";paintDocPanel();
A.equal(state()[K("contracts_specialist","extract")],true);A.equal(state()[K("arbiter","classification_arbiter")],false);
console.log("ok");
""", glue=True)
    assert out == "" or out.strip() == "ok"


@test
def viewer_lane_label_shows_the_node_only_for_an_agent_with_several_lanes():
    """One lane per agent reads as the agent name alone; the node joins the visible label once an agent has more lanes."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const one=rdModel(reads([call("sorter","classify",[[0,3]]),call("contracts_specialist","extract",[[0,3]])]),SP);
A.deepEqual(one.lanes.map(g=>[g.label,g.shownNode]),[["sorter",""],["contracts_specialist",""]]);
A.deepEqual(one.lanes.map(g=>g.full),["sorter · classify","contracts_specialist · extract"]);
const many=rdModel(reads([call("contracts_specialist","extract",[[0,3]]),call("contracts_specialist","retry_extract",[[0,3]]),call("sorter","classify",[[0,3]])]),SP);
A.deepEqual(many.lanes.map(g=>g.label),["sorter","contracts_specialist · extract","contracts_specialist · retry_extract"]);
const html=rdPanelHtml({id:"d",reads:reads([call("contracts_specialist","extract",[[0,3]]),call("contracts_specialist","retry_extract",[[0,3]]),call("sorter","classify",[[0,3]])]),
  cls:{},specialists:SP,status:"unavailable",reason:"x",data:null,on:[],callOff:[],original:false,field:null,hit:0,cache:{}});
A.deepEqual(html.match(/<span class="mm-nd">[^<]*/g),['<span class="mm-nd">\u00a0· extract','<span class="mm-nd">\u00a0· retry_extract']);   // the node has its own span, so a long agent name is clipped and the node is not
A.match(html,/<span class="mm-ag">sorter<\/span><\/span>/);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


# Parses stdin as a classic <script> (what the browser does with an inline script), which `node --check` does not:
# that treats the file as a CommonJS/ESM module and accepts a top-level return, await, import and export.
_CLASSIC_PARSE_JS = (
    "const src=require('fs').readFileSync(0,'utf8');"
    "try{new (require('vm').Script)(src,{filename:'inline.js'})}"
    "catch(e){console.error(e&&e.name===undefined?String(e):e.name+': '+e.message);process.exit(1)}"
)


def inline_script_errors(html: str) -> list[str]:
    """Parse every inline <script> of ``html`` as a classic script; the syntax errors found, one entry per script, [] when all parse.

    The READS tests above run only the pure block, so a stray brace in the glue after it (the DOM code) parsed nowhere
    and took the whole page down; this parses every script the browser would run, with the browser's grammar
    (a top-level return, await, import or export is an error here, as it is in the page).
    """
    node = shutil.which("node")
    if node is None:
        print("SKIP inline script syntax: node is not installed (CircleCI's node image has it)", file=sys.stderr)
        SKIPPED.add("inline script syntax")
        return []
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I)
    assert scripts, "no inline script found: the pattern or the template changed"
    errors = []
    for n, body in enumerate(scripts):
        r = subprocess.run([node, "-e", _CLASSIC_PARSE_JS], input=body, capture_output=True, text=True, timeout=60, check=False)
        if r.returncode != 0:
            lines = r.stderr.strip().splitlines()
            errors.append(f"script {n}: " + next((x for x in lines if "Error" in x), lines[-1] if lines else "?"))
    SYNTAX_CHECKED.append(len(scripts))
    return errors


@test
def floor_template_inline_scripts_parse():
    """The whole page script is valid JavaScript, not just the READS block the viewer tests run."""
    html = TEMPLATE.read_text(encoding="utf-8")
    assert inline_script_errors(html) == []
    if shutil.which("node") is None:
        return
    # the check really fails on a broken script: the stray closing brace that once shipped after `scrollReset=false`
    broken = html.replace("DOCV.scrollReset=false}\nfunction rdAct", "DOCV.scrollReset=false}}\nfunction rdAct")
    assert broken != html, "the anchor moved: update this test"
    found = inline_script_errors(broken)
    assert found and "SyntaxError" in found[0], found
    # and with the browser's grammar, not a module's: each of these is a SyntaxError in a classic <script>
    anchor = "function rdAct(b){"
    assert anchor in html, "the anchor moved: update this test"
    for what, stmt in (("top-level return", "return 1;"), ("top-level await", "const awaited = await Promise.resolve(1);"),
                       ("import", "import x from 'y';"), ("export", "export const q = 1;")):
        found = inline_script_errors(html.replace(anchor, stmt + anchor, 1))
        assert found and "SyntaxError" in found[0], (what, found)


@test
def viewer_panel_without_text_says_unavailable_and_still_draws_the_band_map():
    """File://, an imported digest or no server: say the text is unavailable, keep lanes, toggles and calls."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const r=reads([call("sorter","classify",[[0,40]]),call("contracts_specialist","extract",[[10,90]]),
  call("contracts_specialist","retry_extract",[[100,160]]),call("sorter","classify",[[0,5]],{basis:"raw"})]);
const html=rdPanelHtml({id:"d1",reads:r,cls:{gt:"contract",pred:"contract"},specialists:SP,status:"unavailable",
  reason:"no floor server",data:null,on:[rdLaneKey("contracts_specialist","extract")],callOff:[],original:false,field:null,hit:0,cache:{}});
A.match(html,/text unavailable/i);A.match(html,/no floor server/);
A.equal((html.match(/class="mm-lane/g)||[]).length,3);          // one lane per (agent, node): sorter, and the specialist at extract and at retry_extract
A.match(html,/data-rd="agent"[^>]*data-agent="sorter"/);
A.match(html,/data-rd="call"[^>]*data-agent="sorter"/);          // a lane with two calls gets call toggles (the raw one and the working one)
A.match(html,/contracts_specialist · retry_extract/);
A.match(html,/raw/);                                              // the raw-basis call is marked
A.doesNotMatch(html,/class="rd-text"/);                           // no text pane without text
const none=rdPanelHtml({id:"d1",reads:null,cls:{},specialists:SP,status:"unavailable",reason:"x",data:null,on:[],callOff:[],original:false,field:null,hit:0,cache:{}});
A.match(none,/not recorded for this run/);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_panel_text_is_escaped_and_controls_are_native_buttons():
    """Untrusted document text and field names never become markup; every control is a <button>."""
    out = viewer_js(_RD_SETUP + r"""
const A=require('node:assert/strict');
const evil='<img src=x onerror=alert(1)> & "q"';
const text=evil+" fee 75 dollars";
const data={working:text,original:text,expected:{["<b>f</b>"]:"75"},extracted:{["<b>f</b>"]:evil},class:{gt:"contract",pred:"contract"},rewritten:false,overlap:1};
const r={calls:[call("contracts_specialist","extract",[[0,10]])],union:{},doc_chars:[...text].length};
const html=rdPanelHtml({id:"<d>",reads:r,cls:data.class,specialists:SP,status:"ok",reason:"",data,on:[rdLaneKey("contracts_specialist","extract")],callOff:[],original:false,field:"<b>f</b>",hit:0,cache:{}});
A.doesNotMatch(html,/<img|<b>f|<d>/);A.match(html,/&lt;img src=x/);
const ctl=[...html.matchAll(/<(\w+)[^>]*data-rd="/g)].map(m=>m[1]);
A.ok(ctl.length>=4);A.ok(ctl.every(t=>t==="button"),ctl.join());
A.match(html,/id="rdText"[^>]*tabindex="0"/);                    // the scroll pane is reachable
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def viewer_large_text_is_banded_in_one_pass():
    """200k characters and thousands of ranges paint as a bounded number of segments, quickly."""
    out = viewer_js(r"""
const A=require('node:assert/strict');
const n=200000,text="word ".repeat(n/5);
const layers=[[],[]];
for(let i=0;i<4000;i++){layers[i%2].push([i*50,i*50+30])}
const t0=Date.now();
const segs=rdSegments(n,layers);
const html=rdTextHtml(text,segs,["#eb6834","#1baf7a"]);
const ms=Date.now()-t0;
A.ok(segs.length<=8001,segs.length);
A.equal(segs[0].s,0);A.equal(segs[segs.length-1].e,n);
A.ok(segs.every((s,i)=>i===0||s.s===segs[i-1].e));
A.ok(ms<1500,"took "+ms+" ms");
A.ok(html.length<n*3);
console.log("ok");
""")
    assert out == "" or out.strip() == "ok"


@test
def doc_chars_is_the_working_length_not_the_raw_one():
    """debug.reads.doc_chars comes from working-basis calls; only raw calls give null."""
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run-r"
        run.mkdir()
        _jsonl(run / "items.jsonl", [{"item_id": "d1", "ok": True, "stage": "archived"}])
        base = {"doc": "d1", "node": "classify", "request_chars": 5, "matched_chars": 5, "ranges": [[0, 5]]}
        recs = [{**base, "call": 1, "agent": "intake", "basis": "raw", "doc_chars": 30},
                {**base, "call": 2, "agent": "sorter", "basis": "working", "doc_chars": 17}]
        (run / "reads.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
        row, _ = bfd.build_run("run-r", run, set())
        assert row["docs"][0]["debug"]["reads"]["doc_chars"] == 17
        (run / "reads.jsonl").write_text(json.dumps(recs[0]) + "\n", encoding="utf-8")
        row, _ = bfd.build_run("run-r", run, set())
        assert row["docs"][0]["debug"]["reads"]["doc_chars"] is None


@test
def arbiter_caveat_archives_are_marked_and_counted():
    marker = {"decision": "accept_with_caveats", "reasoning": "entity name read from the signature page",
              "judge_verdict": "partial", "whole_source": True, "hf014": True}
    items = [{"item_id": "c1", "ok": True, "stage": "archived", "pred": {"stage": "archived", "arbiter_caveats": marker}},
             {"item_id": "c2", "ok": True, "stage": "archived",
              "pred": {"stage": "archived", "arbiter_caveats": {**marker, "hf014": False}}},
             {"item_id": "k1", "ok": True, "stage": "archived", "pred": {"stage": "archived"}}]
    with tempfile.TemporaryDirectory() as t:
        rr = _live_run(Path(t), "run-caveats", items, None)
    assert rr["caveat_archives"] == {"total": 2, "hf014": 1}, rr.get("caveat_archives")
    rows = {row["id"]: row for row in rr["docs"]}
    assert rows["c1"]["caveats"] == {"hf014": True, "why": "entity name read from the signature page"}
    assert rows["c2"]["caveats"]["hf014"] is False and "caveats" not in rows["k1"]
    assert all("caveat_archives" not in r for r in CTX["d"]["runs"]), "a run without caveats keeps its keys"


def main() -> int:
    passed, failures = 0, []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        base, graph = make_fixture(root)
        out = root / "out"
        CTX.update(base=base, graph=graph, out=out, snap_before=snapshot(base))
        CTX["proc"] = run_cli(base, out, graph, "--print-summary")
        if CTX["proc"].returncode == 0:
            CTX["d"] = json.loads((out / "floor_digest.json").read_text(encoding="utf-8"))
            CTX["runs"] = {r["name"]: r for r in CTX["d"]["runs"]}
        for fn in TESTS:
            try:
                fn()
                passed += 1
            except Exception:  # noqa: BLE001 — report every failure, not just the first
                failures.append((fn.__name__, traceback.format_exc(limit=3)))
    for name, tb in failures:
        print(f"FAIL {name}\n{tb}", file=sys.stderr)
    # Without Node the viewer and syntax checks silently did nothing. Locally that is a notice; in CI (the CI variable is set,
    # as CircleCI does) it is a failure, so a runner image that lost Node cannot turn the viewer checks green by skipping them.
    ci = os.environ.get("CI", "").strip().lower() not in ("", "0", "false")
    if SKIPPED and ci:
        print(f"FAIL node checks did not run ({', '.join(sorted(SKIPPED))}): Node is required when CI is set", file=sys.stderr)
        failures.append(("node_required_in_ci", ""))
    verdict = "PASS" if not failures else "FAIL"
    note = f" (node checks SKIPPED, not run: {', '.join(sorted(SKIPPED))})" if SKIPPED else ""
    parsed = f" [inline script syntax: {max(SYNTAX_CHECKED)} parsed as classic scripts]" if SYNTAX_CHECKED else ""
    print(f"SELFTEST {passed}/{len(TESTS)} {verdict}{note}{parsed}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
