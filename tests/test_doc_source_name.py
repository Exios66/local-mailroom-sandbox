"""The inbox name of a pipeline document is unique per document and stays inside the inbox.

Every pipeline document is written into the one shared inbox, and the vendored claim registry
(``pipeline.bins._remember_claim``) and the trace seed (``graph.build_graph.run_pipeline``) key on
that name. live-smoke-rc11-0100 draws two Enron messages both named ``30.`` (different mailboxes):
at concurrency 4 one could overwrite the other's text in the inbox, or be archived from the other's
claimed file. The name also came out as ``30..txt`` / ``30..json`` in the archive.
"""
from __future__ import annotations

from mailroom_sandbox.eval import runners


def test_same_basename_rows_get_distinct_inbox_names():
    a = {"id": "DOC-aaaaaaaaaaaaaaaa", "filename": "crandell-s/inbox/30.", "doc_text": "first"}
    b = {"id": "DOC-bbbbbbbbbbbbbbbb", "filename": "lay-k/sent/30.", "doc_text": "second"}
    assert runners._inbox_name(a) != runners._inbox_name(b)


def test_maildir_name_drops_the_trailing_dot_and_adds_no_folders():
    row = {"id": "DOC-ed8721660c7317e7", "filename": "crandell-s/inbox/30.", "doc_text": "x"}
    assert runners._inbox_name(row) == "30__DOC-ed8721660c7317e7.txt"


def test_an_id_can_never_leave_the_inbox(tmp_path):
    row = {"id": "../../escape", "doc_text": "x"}
    assert runners._inbox_name(row) == "escape.txt"
    queued = runners._materialize_row(row, tmp_path, unique=True)
    assert queued.parent == tmp_path and queued.read_text() == "x"


def test_a_dot_in_the_id_or_folders_never_shortens_the_name(tmp_path):
    a = {"id": "DOC-a.1", "filename": "sent.items/30.", "doc_text": "first"}
    b = {"id": "DOC-a.2", "filename": "sent.items/30.", "doc_text": "second"}
    qa, qb = runners._materialize_row(a, tmp_path, unique=True), runners._materialize_row(b, tmp_path, unique=True)
    assert (qa.name, qb.name) == ("30__DOC-a_1.txt", "30__DOC-a_2.txt")
    assert (qa.read_text(), qb.read_text()) == ("first", "second")


def test_named_file_keeps_its_name_and_suffix():
    row = {"id": "DOC-e63259fddf5b43a5", "filename": "CARDAX,INC_08_19_2014-EX-10.1-COLLABORATION AGREEMENT.PDF"}
    assert runners._inbox_name(row) == "CARDAX,INC_08_19_2014-EX-10.1-COLLABORATION AGREEMENT__DOC-e63259fddf5b43a5.PDF"


def test_row_without_a_filename_or_id():
    assert runners._inbox_name({"id": "DOC-1"}) == "DOC-1.txt"
    assert runners._inbox_name({}) == "doc.txt"
    assert runners._inbox_name({"filename": "notes.md"}) == "notes.md"
    assert runners._inbox_name({"id": "DOC-1", "filename": ".hidden"}) == "hidden__DOC-1.txt"


def test_materialized_text_rows_do_not_collide(tmp_path):
    a = {"id": "DOC-aaaaaaaaaaaaaaaa", "filename": "crandell-s/inbox/30.", "doc_text": "first"}
    b = {"id": "DOC-bbbbbbbbbbbbbbbb", "filename": "lay-k/sent/30.", "doc_text": "second"}
    qa, qb = runners._materialize_row(a, tmp_path, unique=True), runners._materialize_row(b, tmp_path, unique=True)
    assert qa != qb
    assert (qa.name, qa.read_text()) == ("30__DOC-aaaaaaaaaaaaaaaa.txt", "first")
    assert (qb.name, qb.read_text()) == ("30__DOC-bbbbbbbbbbbbbbbb.txt", "second")
    pdf = runners._materialize_row({"id": "DOC-c", "filename": "deal/EX-10.1 AGREEMENT.PDF", "doc_text": "t"}, tmp_path, unique=True)
    assert pdf.name == "EX-10.1 AGREEMENT__DOC-c.txt"


def test_family_api_staging_keeps_the_plain_basename(tmp_path):
    row = {"id": "DOC-a", "filename": "crandell-s/inbox/30.", "doc_text": "x"}
    assert runners._doc_source_name(row) == "30."
    assert runners._materialize_row(row, tmp_path).name == "30..txt"


def test_concurrent_runs_on_the_same_document_never_share_a_file(tmp_path, monkeypatch):
    """Two arms on the same documents in one checkout wrote the same inbox file: the first run's
    claim moved it to processing/ and the second run's intake raised FileNotFoundError. Each run
    now queues into its own inbox directory, under the same basename (the intake ``File:`` label
    and the trace seed are unchanged), where a watcher sharing the base dir does not look."""
    monkeypatch.setenv("MAILROOM_BASE_DIR", str(tmp_path))
    from pipeline.bins import claim_file, inbox_dir, list_inbox_files  # type: ignore

    row = {"id": "DOC-a", "filename": "case.txt", "doc_text": "text"}
    a = runners._materialize_row(row, runners._run_inbox("arm-a"), unique=True)
    b = runners._materialize_row(row, runners._run_inbox("arm-b"), unique=True)
    assert a != b and a.name == b.name == runners._inbox_name(row)
    assert a.resolve().is_relative_to(inbox_dir().resolve())
    assert list_inbox_files() == []
    claim_file(a, "worker-a")
    assert b.read_text() == "text"
    assert runners._run_inbox("../x").resolve().is_relative_to(inbox_dir().resolve())
    # Two processes that reuse one experiment name (or name none) still write apart.
    import os

    assert runners._run_inbox(None).name == f"adhoc-{os.getpid()}"
