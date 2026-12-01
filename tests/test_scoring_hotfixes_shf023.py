"""SHF-023: scoring never calls a remote embedding service.

The vendored embedding second signal fell back to OpenRouter embeddings whenever
``OPENROUTER_API_KEY`` was set, so a live run and an offline rescore of the same rows disagreed.
Network-free; no LLM or embedding calls (a stub client fails the test if it is ever used).
"""
from __future__ import annotations

import importlib

import pytest

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

fs = importlib.import_module("llm_dojo_scoring.scoring.field_scoring")
dojo_config = importlib.import_module("llm_dojo_scoring.config")


class _TrapClient:
    """Stands in for the OpenAI client. It records each embeddings call and answers with one fixed
    vector, so an unguarded scorer would see every pair as identical (cosine 1.0) and score higher.
    The vendored matcher swallows exceptions, so recording, not raising, is what shows a call."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        trap = self

        class _Embeddings:
            @staticmethod
            def create(*, model, input):  # noqa: A002 — the OpenAI keyword
                trap.calls.extend(input)

                class _Row:
                    embedding = [1.0, 0.0, 0.0]

                class _Resp:
                    data = [_Row()]

                return _Resp()

        self.embeddings = _Embeddings()


@pytest.fixture
def fresh_matcher(monkeypatch):
    """A new matcher singleton with no local model, a key in the environment and a trap client.

    Embedding scoring is on, as the mailroom taxonomy sets it in a live run (the pipeline graph
    import wires ``field_scoring.embedding_enabled: true``)."""
    monkeypatch.setattr(dojo_config.get_settings().field_scoring, "embedding_enabled", True)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-not-a-key")
    monkeypatch.setattr(fs._EmbeddingMatcher, "_instance", None)
    matcher = fs._EmbeddingMatcher.get()
    matcher._model_loaded = True  # no sentence-transformers model, as in the sandbox install
    matcher._model = None
    yield matcher
    monkeypatch.setattr(fs._EmbeddingMatcher, "_instance", None)


def test_shf023_is_registered_and_current():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-023")
    assert sh.status(refresh=True)["SHF-023"] == "current"
    assert fix.layer == "dojo"
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-023")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_installed_guard_never_builds_the_remote_client(fresh_matcher):
    sh.install()
    fresh_matcher._load_remote()
    assert fresh_matcher._client is None
    assert fresh_matcher.similarity("Jeff Dasovich", "Dasovich, Jeff") is None
    assert fs.embed_texts(["Jeff Dasovich"]) is None


def test_a_client_built_before_the_guard_is_dropped(fresh_matcher):
    trap = _TrapClient()
    fresh_matcher._client = trap
    fresh_matcher._vectors["cached remotely"] = [1.0]
    sh.install()
    assert fresh_matcher.similarity("Jeff Dasovich", "Dasovich, Jeff") is None
    assert trap.calls == []
    assert fresh_matcher._client is None
    assert fresh_matcher._vectors == {}


@pytest.mark.parametrize("doc_type,predicted,expected", [
    ("correspondence",
     {"sender": "Bob", "recipient": "Vance", "communication_date": "2000-09-28"},
     {"sender": "Robert Cotten", "recipient": "Vance", "communication_date": "2000-09-28"}),
    ("contract",
     {"parties": ["Calm.com, Inc.", "XpresSpa Group"], "payment_terms": "net thirty days from invoice"},
     {"parties": ["Calm.com Inc", "XpresSpa Group, Inc."], "payment_terms": "payable within 30 days"}),
])
def test_scoring_with_a_key_matches_scoring_without_one(fresh_matcher, monkeypatch, doc_type, predicted, expected):
    """Both sides score the same with or without ``OPENROUTER_API_KEY``, and no remote call is made."""
    trap = _TrapClient()
    fresh_matcher._client = trap  # the unguarded path embeds through this and scores higher
    with_key = score_extraction_row(doc_type, predicted, expected, field_scores=True)
    assert trap.calls == []
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(fs._EmbeddingMatcher, "_instance", None)
    without_key = score_extraction_row(doc_type, predicted, expected, field_scores=True)
    assert with_key["field_scores"] == without_key["field_scores"]
    assert with_key["raw_dojo"] == without_key["raw_dojo"]
    assert with_key["overall_extraction_score"] == without_key["overall_extraction_score"]


def test_a_stale_guard_is_not_applied(fresh_matcher, monkeypatch):
    """A vendor refresh that changes the matcher makes SHF-023 stale; the guard then stays out.

    Unmarked stand-ins, not the class's current loaders: an earlier test's install() leaves the
    guards on the class, and capturing those as the "original" would pass without the check."""
    def vendored_remote(self):  # stands in for a refreshed, unguarded loader
        return None

    def vendored_local(self):
        return None

    monkeypatch.setattr(sh, "current_ids", lambda: frozenset())
    monkeypatch.setattr(fs._EmbeddingMatcher, "_load_remote", vendored_remote)
    monkeypatch.setattr(fs._EmbeddingMatcher, "_load_local", vendored_local)
    sh._install_offline_embeddings(fs)
    assert fs._EmbeddingMatcher.__dict__["_load_remote"] is vendored_remote
    assert fs._EmbeddingMatcher.__dict__["_load_local"] is vendored_local


class _FakeSentenceTransformer:
    """Records how the local model is loaded; refuses a load that could reach the network."""

    loads: list[dict] = []

    def __init__(self, name, **kwargs):
        type(self).loads.append({"name": name, **kwargs})
        if not kwargs.get("local_files_only"):
            raise AssertionError("a load without local_files_only may download the model")
        raise OSError("weights are not cached")  # what sentence-transformers raises offline


def test_the_local_model_loads_from_cached_weights_only(monkeypatch):
    """With sentence-transformers installed but uncached, the vendored loader would download."""
    import sys
    import types

    _FakeSentenceTransformer.loads = []
    monkeypatch.setitem(sys.modules, "sentence_transformers",
                        types.SimpleNamespace(SentenceTransformer=_FakeSentenceTransformer))
    monkeypatch.setattr(fs._EmbeddingMatcher, "_instance", None)
    sh.install()
    matcher = fs._EmbeddingMatcher.get()
    matcher._load_local()
    assert matcher._model is None and matcher._model_loaded is True
    assert [load.get("local_files_only") for load in _FakeSentenceTransformer.loads] == [True]
    matcher._load_local()  # loaded once, as the vendored loader
    assert len(_FakeSentenceTransformer.loads) == 1
    monkeypatch.setattr(fs._EmbeddingMatcher, "_instance", None)


def test_activation_installs_the_guard_before_anything_is_scored(fresh_matcher, monkeypatch):
    """The graph embeds before the first score: the relations scan calls ``embed_texts`` from
    ``catalog_write``. Installing SHF-023 only at the first scoring call let the first document of a
    run (mock or live) call OpenRouter embeddings outside the run's cap whenever a key was set."""
    from mailroom_sandbox import runtime

    trap = _TrapClient()

    def vendored_remote(self):  # unmarked stand-in for the vendored, unguarded loader
        self._client = trap

    def vendored_local(self):
        self._model_loaded, self._model = True, None

    monkeypatch.setattr(fs._EmbeddingMatcher, "_load_remote", vendored_remote)
    monkeypatch.setattr(fs._EmbeddingMatcher, "_load_local", vendored_local)
    monkeypatch.setenv("SANDBOX_PROFILE", "ollama")
    monkeypatch.setenv("DEFAULT_PROVIDER", "ollama")
    runtime.activate("ollama", load_env_file=False)
    assert fs.embed_texts(["Jeff Dasovich"]) is None
    assert trap.calls == []
