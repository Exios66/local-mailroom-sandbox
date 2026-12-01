"""Serving JSON export (issue #36 / SAND-028-1) — network-free."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from mailroom_sandbox.job import metrics
from mailroom_sandbox.job.checkpoint import RunStore


def _synthetic_items(n: int, latency_s: float, *, spread_s: float = 0.0) -> list[dict]:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    items = []
    for i in range(n):
        ts = (start + timedelta(seconds=i * spread_s)).isoformat(timespec="milliseconds")
        items.append(
            {
                "item_id": f"d{i}",
                "index": i,
                "ok": True,
                "latency_ms": latency_s * 1000.0,
                "prompt_tokens": 1000,
                "completion_tokens": 100,
                "ts": ts,
            }
        )
    return items


def test_enrich_serving_report_idle_block_and_throughput():
    items = _synthetic_items(4, 30.0, spread_s=5.0)
    wall = 90.401
    base = metrics.record_from_run(
        run_id="run-toy",
        spec_hash="sh",
        task="correspondence_specialist",
        profile="modal-vllm",
        model="Qwen/Qwen3-8B-AWQ",
        prompt_version="correspondence_specialist_production",
        dataset_fingerprint="fp",
        items=items,
        gpu="L4",
        mock=False,
    )
    rec = metrics.enrich_serving_report(
        base,
        items=items,
        wall_seconds=wall,
        concurrency=8,
        cold_boot_seconds=159.887,
        gpu="L4",
    )
    assert rec["wall_seconds"] == pytest.approx(90.401)
    assert rec["concurrency"] == 8
    assert rec["latency_sum_seconds"] == pytest.approx(120.0)
    assert rec["latency_sum_over_wall"] == pytest.approx(round(120.0 / wall, 2))
    assert rec["tokens_per_second"] == pytest.approx(round(4400 / wall, 2))
    assert rec["ttft_note"] == metrics.TTFT_NEVER_INFERRED_NOTE
    assert rec["gpu_seconds"] == pytest.approx(round(wall + 159.887, 3))
    busy = 120.0 / 8
    assert rec["busy_slot_seconds"] == pytest.approx(round(busy, 3))
    assert rec["slot_utilization"] == pytest.approx(round(busy / wall, 4))
    assert rec["idle_container_seconds"] == pytest.approx(round(wall - busy, 3))
    assert rec["idle_estimated_usd"] == pytest.approx(
        metrics.estimate_gpu_cost_usd(wall - busy, gpu="L4")
    )
    assert rec["boot_estimated_usd"] == pytest.approx(
        metrics.estimate_gpu_cost_usd(159.887, gpu="L4")
    )


def test_write_serving_json_from_store(tmp_path):
    store = RunStore(tmp_path / "run-export")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "sorter",
            "profile": "modal-vllm",
            "spec_hash": "abc",
            "engine": {"model": "Qwen/Qwen3-8B", "modal": {"gpu": "L4"}},
            "job": {"mock": True, "concurrency": 4},
            "prompt": {"default": {"source": "local", "file": "sorter_local_v0"}},
        }
    )
    store.append_item(
        {
            "item_id": "d0",
            "index": 0,
            "ok": True,
            "latency_ms": 100.0,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "ts": "2026-01-01T00:00:00.000+00:00",
        }
    )
    store.append_item(
        {
            "item_id": "d1",
            "index": 1,
            "ok": True,
            "latency_ms": 200.0,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "ts": "2026-01-01T00:01:30.500+00:00",
        }
    )
    out = tmp_path / "out.serving.json"
    path = metrics.write_serving_json(store, out, wall_seconds=90.5)
    assert path == out
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["run_id"] == store.run_id
    assert payload["prompt_version"] == "sorter_local_v0"
    assert payload["wall_seconds"] == pytest.approx(90.5)
    assert payload["latency_sum_seconds"] == pytest.approx(0.3)
    assert "busy_slot_seconds" in payload


def test_infer_wall_from_item_timestamps():
    items = [
        {"ts": "2026-01-01T00:00:00.000+00:00", "ok": True},
        {"ts": "2026-01-01T00:01:30.500+00:00", "ok": True},
    ]
    assert metrics.infer_wall_seconds_from_items(items) == pytest.approx(90.5)


def test_stale_wall_never_understates_the_run_journal(tmp_path):
    """A partial wall (resumed run / preserved prior card) loses to the journal span."""
    store = RunStore(tmp_path / "run-journal")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "merger_agreement_specialist",
            "profile": "modal-vllm",
            "engine": {"model": "Qwen/Qwen3-8B-AWQ", "modal": {"gpu": "L4"}},
            "job": {"mock": False, "concurrency": 8},
        }
    )
    store.append_item(
        {
            "item_id": "d0",
            "ok": True,
            "latency_ms": 1000.0,
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "ts": "2026-01-01T00:00:00.000+00:00",
        }
    )
    store.append_item(
        {
            "item_id": "d1",
            "ok": True,
            "latency_ms": 1000.0,
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "ts": "2026-01-01T00:00:10.000+00:00",
        }
    )
    # Journal brackets the run: the cold_boot probe is excluded, preflight → done = 599 s.
    ev = lambda ts, name: json.dumps({"ts": ts, "event": name, "level": "info", "detail": None})
    (store.dir / "events.jsonl").write_text(
        "\n".join(
            [
                ev("2026-01-01T00:00:00.000+00:00", "cold_boot"),
                ev("2026-01-01T00:00:01.000+00:00", "preflight_ok"),
                ev("2026-01-01T00:10:00.000+00:00", "done"),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rec = metrics.serving_record_from_store(store, wall_seconds=10.0, mock=False)
    assert rec["wall_seconds"] == pytest.approx(599.0)
    # Without a journal the explicit wall stands — the item span must not override it.
    (store.dir / "events.jsonl").unlink()
    assert metrics.serving_record_from_store(store, wall_seconds=10.0, mock=False)[
        "wall_seconds"
    ] == pytest.approx(10.0)


def test_billed_window_falls_back_to_journal_wall_plus_cold_boot(tmp_path):
    """No telemetry window and no MODAL_BILLED_GPU_SECONDS → billed = journal + boot.

    This is the path a run takes when its serving export is written before the
    `after` scrape exists, so the journal-inflated wall flows straight into cost.
    """
    store = RunStore(tmp_path / "run-billed")
    store.write_lock(
        {
            "run_id": store.run_id,
            "task": "merger_agreement_specialist",
            "profile": "modal-vllm",
            "engine": {"model": "Qwen/Qwen3-8B-AWQ", "modal": {"gpu": "L4"}},
            "job": {"mock": False, "concurrency": 8},
        }
    )
    for i, ts in enumerate(("2026-01-01T00:00:00.000+00:00", "2026-01-01T00:01:00.000+00:00")):
        store.append_item(
            {"item_id": f"d{i}", "ok": True, "latency_ms": 1000.0, "prompt_tokens": 1,
             "completion_tokens": 1, "ts": ts}
        )
    ev = lambda ts, name: json.dumps({"ts": ts, "event": name, "level": "info", "detail": None})
    (store.dir / "events.jsonl").write_text(
        "\n".join([ev("2026-01-01T00:00:00.000+00:00", "preflight_ok"),
                   ev("2026-01-01T00:00:30.000+00:00", "done")]) + "\n",
        encoding="utf-8",
    )
    (store.dir / "cold_boot.json").write_text(json.dumps({"cold_boot_seconds": 12.5}), encoding="utf-8")
    rec = metrics.serving_record_from_store(store, mock=False)
    assert rec["wall_seconds"] == pytest.approx(30.0)          # journal, not the 60 s item span
    assert rec["gpu_seconds"] == pytest.approx(42.5)           # 30 + 12.5 cold boot


def _journal(store: RunStore, events: list[tuple[str, str]]) -> None:
    (store.dir / "events.jsonl").write_text(
        "".join(json.dumps({"ts": f"2026-01-01T{ts}.000+00:00", "event": name, "level": "info",
                            "detail": None}) + "\n" for ts, name in events),
        encoding="utf-8",
    )


def test_journal_wall_counts_execution_not_the_wait_for_spend_authorization(tmp_path):
    """The preflight → spend-authorization wait is not run time; ``start`` opens the wall.

    rb1 jev-qwen recorded 1,180.9 s preflight-to-done against 214.8 s executed, so its
    tokens per second read about 5.5x low.
    """
    store = RunStore(tmp_path / "run-authorized")
    _journal(store, [("00:00:00", "preflight_ok"), ("00:16:00", "spend_authorized"),
                     ("00:16:01", "start"), ("00:19:36", "done")])
    assert metrics.journal_wall_seconds(store) == pytest.approx(215.0)


def test_journal_wall_sums_segments_and_skips_the_gap_before_a_resume(tmp_path):
    """A stop and a later resume count both execution segments, not the idle gap between them."""
    store = RunStore(tmp_path / "run-resumed")
    _journal(store, [("00:00:00", "preflight_ok"), ("00:01:00", "start"), ("00:03:00", "stopped"),
                     ("01:00:00", "resume"), ("01:02:00", "done")])
    assert metrics.journal_wall_seconds(store) == pytest.approx(240.0)


def test_journal_wall_stops_at_the_runner_exit_not_at_later_settlement_events(tmp_path):
    """A charge settled after ``done`` (``api_unreported_charge``) is bookkeeping, not run time."""
    store = RunStore(tmp_path / "run-settled")
    _journal(store, [("00:00:00", "preflight_ok"), ("00:00:10", "start"), ("00:01:10", "done"),
                     ("00:05:00", "api_unreported_charge")])
    assert metrics.journal_wall_seconds(store) == pytest.approx(60.0)


def test_ttft_note_names_a_hosted_api_run():
    """An OpenRouter run is not "served locally"; its TTFT note says hosted API."""
    rec = metrics.enrich_serving_report({"provider": "openrouter", "ttft_seconds": None}, items=[])
    assert rec["ttft_note"] == metrics.TTFT_NEVER_INFERRED_API_NOTE
    rec = metrics.enrich_serving_report({"provider": "vllm", "ttft_seconds": None}, items=[])
    assert rec["ttft_note"] == metrics.TTFT_NEVER_INFERRED_NOTE


def test_approval_wait_does_not_extend_an_interrupted_execution_segment(tmp_path):
    store = RunStore(tmp_path / "interrupted")
    _journal(store, [("00:00:00", "start"), ("00:01:00", "progress"),
                     ("01:00:00", "spend_authorized"), ("01:00:10", "resume"), ("01:01:10", "done")])
    assert metrics.journal_wall_seconds(store) == 120
