"""dataset.min_labelled_units: under-labelled documents are dropped before the draw."""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox.corpus import prepare_subset
from mailroom_sandbox.job.spec import DatasetSpec


def _fixture(tmp_path):
    path = tmp_path / "rows.jsonl"
    rows = []
    for i, n in enumerate((1, 2, 3, 4, 5, 6)):
        fields = {"subject": f"s{i}", "sender": f"a{i}@x.com", "recipients": [f"b{i}@x.com"],
                  "communication_type": "email", "action_items": [f"do {i}"], "date": "2001-01-01"}
        rows.append({"id": f"d{i}", "filename": f"{i}.txt", "doc_text": f"From a{i}@x.com subject s{i}",
                     "expected": "correspondence", "expected_subclass": "email",
                     "expected_fields": dict(list(fields.items())[:n])})
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def _spec(path, **kw):
    return DatasetSpec(local_path=f"file://{path}", sample_seed=1, draw="ranked", **kw)


def test_the_floor_drops_under_labelled_documents_and_records_it(tmp_path, monkeypatch):
    import mailroom_sandbox.job.gate as gate

    counts = {f"d{i}": n for i, n in enumerate((1, 2, 3, 4, 5, 6))}
    monkeypatch.setattr(gate, "labelled_count", lambda row, doc_class, **kw: counts[row["id"]])
    path = _fixture(tmp_path)
    prov = prepare_subset(_spec(path, min_labelled_units=3), tmp_path / "out.jsonl")
    drawn = {json.loads(line)["id"] for line in (tmp_path / "out.jsonl").read_text().splitlines()}
    assert drawn == {"d2", "d3", "d4", "d5"}
    assert prov["labelled_floor"] == {"min_labelled_units": 3, "dropped": 2}
    assert "labelled_floor" not in prepare_subset(_spec(path), tmp_path / "all.jsonl")


def test_the_floor_is_hashed_only_when_set(tmp_path):
    path = _fixture(tmp_path)
    plain = _spec(path)
    assert "min_labelled_units" not in plain.request_core()
    assert _spec(path, min_labelled_units=3).request_core()["min_labelled_units"] == 3
    assert _spec(path, min_labelled_units=3).request_core() != _spec(path, min_labelled_units=4).request_core()


def test_the_floor_must_be_positive(tmp_path):
    with pytest.raises(ValueError, match="min_labelled_units must be >= 1"):
        _spec(_fixture(tmp_path), min_labelled_units=0)
