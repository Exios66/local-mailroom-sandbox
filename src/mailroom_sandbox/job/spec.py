"""Run-spec models and canonical hashing for the sandbox job CLI (DMR-027)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, StrictBool, StrictInt, field_validator, model_validator

from mailroom_sandbox.paths import data_dir
from mailroom_sandbox.services._exec import ServiceError

_log = logging.getLogger("mailroom_sandbox.job.spec")

# Canonical Hub tag ``v9.3`` (2026-11-06; re-pointed that day to include the merger
# routing fix). The tag commit records the release; the ``ground_truth`` parquet was
# last written at ``FAMILY_HF_DATA_REVISION`` (the v9.3 merger-routing amendment).
# Rows, document_ids and text are unchanged since v9.1: the blind ``default`` parquet
# is still the v9.1 row set (ed7576b6). v9.3 changes labels only: the v9.2.1 corporate
# repair (entity_name, record_type, subject_matter, keywords; 12 corporate subclasses
# reassigned), per-subclass corporate ``gt_presence`` keys, merger agreements routed to
# ``merger_agreement_specialist``, six-regime ``annotation_method``, and the
# build-internal ``_published`` column removed. Measured against v9.1 on all 3,302 rows:
# every corporate record changes labels (``gt_presence``, ``record_type``; ``entity_name``,
# ``keywords``, ``subject_matter`` on 412; ``intent`` on 12; ``expected_subclass`` on 12), and
# 23 correspondence documents change ``related_document_ids`` (14 also ``relationships``).
# ``annotation_method`` changes on 1,541 rows: it now varies within a class and follows the
# subclass, which the runbook split draw and its mix gate account for (``experiment_splits``).
FAMILY_HF_TAG = "v9.3"
FAMILY_HF_REVISION = "ff4ca546d4346991628c2616ae014afc15e9fe04"
FAMILY_HF_DATA_REVISION = "7fd99b406ab1b627f43602dd6a3af5fb5b7a3ac5"
# Superseded pins, tag -> (tag commit, parquet parent). Run YAMLs, locks, reports and
# label campaigns measured on them keep naming them; never rewrite those to the current
# pin (scores are only comparable on the same label revision).
LEGACY_FAMILY_HF_REVISIONS: dict[str, tuple[str, str]] = {
    "v9.1": ("bc9eab280044befb51e19dda3071d290a8677f42", "ed7576b676343e0b402ec5412cded301e629bdee"),
}
# Text amendment of the pinned release: the Hub branch ``correspondence-headers-v9.3`` (not a tag)
# puts each of the 1,000 Enron correspondence emails' own header lines (Date, From, To, Cc,
# Subject, X-From, X-To, X-cc; verbatim from the CMU maildir) above the unchanged v9.3 text, and
# recomputes the hashes and token estimate. Rows, document_ids and every label are v9.3's, so the
# label tooling, overlays and the mailroom_cache keep FAMILY_HF_REVISION; ``text_lineage`` lets a
# label read from the v9.3 text apply to the restored text. New live runs that score extraction
# read text from FAMILY_HF_TEXT_REVISION (``job.launch_gate.text_check``); a run on the v9.3 text
# keeps its pin and SHF-019. Scores on the two texts are not comparable: ``family_tag_commit``
# keeps them apart.
FAMILY_HF_TEXT_BRANCH = "correspondence-headers-v9.3"
FAMILY_HF_TEXT_REVISION = "cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea"
# Every revision a family artifact may legitimately name: the current pair, the text amendment
# and the superseded ones. Use it to check recorded provenance, never to pick a revision.
KNOWN_FAMILY_HF_REVISIONS: frozenset[str] = frozenset(
    (FAMILY_HF_REVISION, FAMILY_HF_DATA_REVISION, FAMILY_HF_TEXT_REVISION,
     *(sha for pair in LEGACY_FAMILY_HF_REVISIONS.values() for sha in pair))
)


def family_tag_commit(revision: str) -> str:
    """The Hub tag commit for a family revision: a tag name (``v9.3``) or its parquet parent
    maps to the tag commit; any other value is returned unchanged. Compare revisions through
    it, since a run, a split and a registry may each record a different spelling."""
    if revision == FAMILY_HF_TEXT_BRANCH:
        return FAMILY_HF_TEXT_REVISION
    pairs = {FAMILY_HF_TAG: (FAMILY_HF_REVISION, FAMILY_HF_DATA_REVISION), **LEGACY_FAMILY_HF_REVISIONS}
    return next((tag for name, (tag, data) in pairs.items() if revision in (name, tag, data)), revision)


def family_label_commit(revision: str) -> str:
    """The tag commit whose labels and rows a revision carries: :func:`family_tag_commit`, except
    that the text amendment maps to the release it amends. Use it to find artifacts keyed on the
    row set and labels (splits, field registries), never to compare scores."""
    commit = family_tag_commit(revision)
    return FAMILY_HF_REVISION if commit == FAMILY_HF_TEXT_REVISION else commit


HF_DEFAULT_REPO = "Lucius-Morningstar/mailroom-dataset"
# Full corpus row count at FAMILY_HF_REVISION (train+test; mailroom-ml pin).
FAMILY_CORPUS_SIZE = 3302
# Hub README composition at the same pin. Test-only is ~10% (323 rows) and
# cannot back 40/100-per-class Modal draws — merger_agreement has ~17 in
# test / 152 all-splits. `sandbox datasets pull` defaults to split=all.
FAMILY_CLASS_COUNTS: dict[str, int] = {
    "contract": 600,
    "corporate_record": 450,
    "correspondence": 1000,
    "insurance_claim": 1100,
    "merger_agreement": 152,
}
LIVE_DOC_CLASSES: tuple[str, ...] = tuple(FAMILY_CLASS_COUNTS)
assert sum(FAMILY_CLASS_COUNTS.values()) == FAMILY_CORPUS_SIZE

KNOWN_GPUS = (
    "L4",
    "A10",
    "A10G",
    "L40S",
    "T4",
    "A100",
    "A100-40GB",
    "A100-80GB",
    "H100",
    "H200",
    "B200",
    "B300",
)

VALID_QUANTIZATIONS = {
    "",
    "awq",
    "auto_awq",
    "gptq",
    "auto_gptq",
    "gptq_marlin",
    "awq_marlin",
    "fp8",
    "mxfp8",
    "fp8_per_tensor",
    "fp8_per_block",
    "fp8_per_channel",
    "int8_per_channel_weight_only",
    "online",
    "torchao",
    "compressed-tensors",
    "modelopt",
}

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class InvalidRunIdError(ValueError):
    """A run id that is not a safe directory name (an input error, not a bug)."""


class PromptRef(BaseModel):
    """One agent's prompt resolution: local file-, Langfuse pin, or code default."""

    model_config = {"extra": "forbid"}

    source: Literal["local", "langfuse", "code-default"] = "code-default"
    file: str | None = None  # config/prompts/<file>.txt stem
    name: str | None = None  # Langfuse managed name (default: mailroom-<agent>)
    label: str | None = None  # xor with version; default label "production"
    version: int | None = None

    @model_validator(mode="after")
    def _one_pin(self) -> "PromptRef":
        if self.version is not None and self.label is not None:
            raise ValueError("prompt version and label are mutually exclusive")
        if self.source == "local":
            if not self.file:
                raise ValueError("local prompt requires file=stem")
            if self.version is not None or self.name:
                raise ValueError("local prompt takes no langfuse fields")
        if self.source == "langfuse":
            if not self.name and self.version is None and self.label is None:
                raise ValueError("langfuse prompt requires name= or a version/label")
        if self.source == "code-default":
            if self.file or self.name or self.version is not None:
                raise ValueError("code-default prompt takes no override fields")
        return self


class DatasetSpec(BaseModel):
    """HF dataset (full corpus or subset) or a local JSONL file."""

    model_config = {"extra": "forbid"}

    provider: Literal["huggingface", "file"] = "huggingface"
    repo: str = HF_DEFAULT_REPO
    config: str = "ground_truth"  # None/'' = blind "default"
    split: str = "test"
    revision: str = ""  # pinned at lock time (default FAMILY_HF_REVISION)
    limit: int | None = None
    sample_seed: int | None = None
    # strata: {expected: [...], expected_subclass: [...]} filters OR
    #         {"buckets": [{doc_class, subclass, count}]} for stratified draws
    #         OR (DMR-066) {field: expected_subclass, values: [...],
    #         counts: [...]} — subclass-stratified draws over any row field;
    #         see corpus.strata_field / select_rows for semantics.
    strata: dict[str, Any] | None = None
    exclude_expected: list[str] | None = None
    # Drop documents whose class's task-native metric has no ground truth to score
    # against (a contract with empty cuad_clause_labels, a merger with empty
    # maud_clause_labels) BEFORE the draw. Such a document can never be scored, so
    # drawing it costs a GPU pass and deflates the paired n — the SAND-042 contracts
    # column was computed on 45 of 50 documents for exactly this reason. Off by
    # default: synthetic fixtures and other studies draw deliberately unlabeled rows.
    require_task_gt: bool = False
    # With require_task_gt: a contract whose cuad_clause_labels map names no category still
    # qualifies when its field labels, after this spec's own label overlay, number at least this
    # many (gate.labelled_count, as the scorer scores such a row on its fields under SHF-016).
    # The near-gold and staged repairs label these contracts' entity fields, so the draw can use
    # them. Mergers keep the strict MAUD rule. Hashed only when set.
    task_gt_min_field_labels: int | None = None
    # Drop, before the draw, every document whose labelled units after this spec's own label
    # overlay (gate.labelled_count, what the scorer scores it on) number fewer than this. A floor
    # just above the gate's min_labelled keeps near-unscorable documents out of a slice without
    # reshaping its class mix. Hashed only when set.
    min_labelled_units: int | None = None
    # Merge the interim GT overlay (data/labels/interim, mailroom_sandbox.interim_labels) into the
    # drawn rows' expected_fields: the labels the next dataset revision is expected to publish.
    # Off by default; the lock records the overlay's sha256 so such scores never pass for Hub-GT ones.
    interim_labels: bool = False
    # Fill fields that neither the Hub nor the interim overlay labels with the Claude near-gold
    # labels (data/labels/gold-overlay, mailroom_sandbox.gold_labels): two agreeing passes or an
    # Opus review, still near_gold (not gold) until EDA releases them. Off by default; the lock
    # records the overlay's sha256 and each row names the fields it filled.
    near_gold_labels: bool = False
    # Score against a staged production label overlay from the mailroom-issues mailroom_cache
    # (mailroom_sandbox.staged_overlay): a version pinned in config/staged_overlays.yaml, e.g.
    # "9.3.1-rc.9". It is the merged master of the Hub, interim and near-gold layers, so it
    # replaces interim_labels / near_gold_labels (never both). The pinned MANIFEST.json sha256 is
    # hashed into the spec and each row names the fields and Hub overrides it took.
    staged_overlay: str | None = None
    # Repo-relative path to a text file of document ids (one per line; blank lines and `#`
    # comments ignored) dropped BEFORE the draw, so a slice never re-draws a tuning document.
    # The file's sha256 is hashed into the spec; a missing file is a preflight error.
    exclude_ids_file: str | None = None
    # Seeded draw order. ``shuffle`` (default, every existing config) permutes each bucket, so
    # excluding one more document reshuffles it. ``ranked`` orders each bucket by a per-document
    # sha256, so excluding documents keeps the rest in order: same-slice re-runs and nested
    # slices survive an exclusion-list update. Hashed only when ``ranked``.
    draw: Literal["shuffle", "ranked"] = "shuffle"
    columns: dict[str, str] | None = None
    expected_fields: list[str] | None = None
    local_path: str | None = None  # file:// or a path, ${VAR} expanded (offline)
    # Named dataset (config/datasets.yaml). The entry supplies provider/repo/local_path;
    # explicit fields here win. name/source_sha256/pull are provenance: they are
    # recorded in the run lock but not hashed (the resolved file's sha256 is).
    name: str | None = None
    source_sha256: str | None = None  # registry pin, verified when the dataset is prepared
    pull: dict[str, Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _named_dataset(cls, data: Any) -> Any:
        """Resolve ``name:`` from the registry and expand ``${VAR}`` in ``local_path``."""
        from mailroom_sandbox import dataset_registry

        if not isinstance(data, dict):
            return data
        data = dataset_registry.resolve(data)
        local = data.get("local_path")
        if isinstance(local, str):
            where = f"dataset {(data.get('name') or 'local_path')!r}"
            data = {**data, "local_path": dataset_registry.expand_env(local, where=where)}
        return data

    @model_validator(mode="after")
    def _one_label_overlay_source(self) -> "DatasetSpec":
        """The staged overlay already merges the interim and near-gold layers: never stack them."""
        if self.staged_overlay and (self.interim_labels or self.near_gold_labels):
            raise ValueError("dataset.staged_overlay already contains the interim and near-gold labels; "
                             "drop interim_labels / near_gold_labels")
        if self.staged_overlay:
            from mailroom_sandbox.staged_overlay import pin

            pin(self.staged_overlay)  # an unpinned version fails at parse, not after the draw
        return self

    @model_validator(mode="after")
    def _field_label_fallback_needs_task_gt(self) -> "DatasetSpec":
        """The field-label fallback widens ``require_task_gt``; without it there is nothing to widen."""
        if self.task_gt_min_field_labels is not None:
            if not self.require_task_gt:
                raise ValueError("dataset.task_gt_min_field_labels requires require_task_gt: true")
            if self.task_gt_min_field_labels < 1:
                raise ValueError("dataset.task_gt_min_field_labels must be >= 1")
        if self.min_labelled_units is not None and self.min_labelled_units < 1:
            raise ValueError("dataset.min_labelled_units must be >= 1")
        return self

    @field_validator("source_sha256")
    @classmethod
    def _sha256_shape(cls, v: str | None) -> str | None:
        """Reject a pin that can never match a sha256 (wrong length or characters)."""
        if v is not None and not re.fullmatch(r"[0-9a-f]{64}", v):
            raise ValueError("dataset.source_sha256 must be 64 lowercase hex characters")
        return v

    @field_validator("limit")
    @classmethod
    def _positive(cls, v: int | None) -> int | None:
        if v is not None and v < 1:
            raise ValueError("limit must be >= 1")
        return v

    @field_validator("strata")
    @classmethod
    def _strata_shape(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        """Guard the strata block shape (DMR-066) so bad specs fail at parse."""
        if v is None:
            return v
        allowed = {"field", "values", "counts", "expected", "expected_subclass", "buckets"}
        unknown = set(v) - allowed
        if unknown:
            raise ValueError(f"strata: unknown keys {sorted(unknown)} (allowed: {sorted(allowed)})")
        if "buckets" in v:
            if not isinstance(v["buckets"], list) or not v["buckets"]:
                raise ValueError("strata.buckets must be a non-empty list")
            for b in v["buckets"]:
                if not isinstance(b, dict):
                    raise ValueError("strata.buckets entries must be objects")
                if "count" in b and (not isinstance(b["count"], int) or b["count"] < 1):
                    raise ValueError("strata.buckets[].count must be a positive int")
                sub_buckets = b.get("sub_buckets")
                if sub_buckets is not None:
                    if not isinstance(sub_buckets, list) or not sub_buckets:
                        raise ValueError("strata.buckets[].sub_buckets must be a non-empty list")
                    for sb in sub_buckets:
                        if not isinstance(sb, dict):
                            raise ValueError("strata.buckets[].sub_buckets entries must be objects")
                        if not sb.get("subclass") or not isinstance(sb["subclass"], str):
                            raise ValueError("strata.buckets[].sub_buckets[].subclass must be a non-empty string")
                        if not isinstance(sb.get("count"), int) or sb["count"] < 1:
                            raise ValueError("strata.buckets[].sub_buckets[].count must be a positive int")
            return v
        if "values" in v:
            if not isinstance(v["values"], list) or not v["values"]:
                raise ValueError("strata.values must be a non-empty list")
            if any(not isinstance(x, str) or not x for x in v["values"]):
                raise ValueError("strata.values entries must be non-empty strings")
            if v.get("field") not in (None, "expected_doc_class", "expected_subclass"):
                raise ValueError("strata.field must be 'expected_doc_class' or 'expected_subclass'")
            counts = v.get("counts")
            if counts is not None:
                if not isinstance(counts, list) or len(counts) != len(v["values"]):
                    raise ValueError("strata.counts length must match strata.values")
                if any(not isinstance(c, int) or c < 1 for c in counts):
                    raise ValueError("strata.counts entries must be positive ints")
            return v
        # legacy {'expected': [...]} / {'expected_subclass': [...]} filters
        for key in ("expected", "expected_subclass"):
            if key in v:
                vals = v[key]
                if not isinstance(vals, list) or not vals:
                    raise ValueError(f"strata.{key} must be a non-empty list")
        return v

    def is_local(self) -> bool:
        if self.local_path:
            return True
        return self.provider == "file"

    def local_file(self) -> Path | None:
        if not self.local_path:
            return None
        url = self.local_path
        if url.startswith("file://"):
            url = url[len("file://") :]
        return Path(url).expanduser()

    def exclude_ids_path(self) -> Path | None:
        """``exclude_ids_file`` resolved against the repo root (absolute paths kept), or None."""
        if not self.exclude_ids_file:
            return None
        from mailroom_sandbox.paths import repo_root

        path = Path(self.exclude_ids_file).expanduser()
        return path if path.is_absolute() else repo_root() / path

    def exclude_ids_bytes(self) -> bytes | None:
        """The exclusion file's bytes, or None when unset. A set but missing file raises ValueError."""
        path = self.exclude_ids_path()
        if path is None:
            return None
        if not path.is_file():
            raise ValueError(f"dataset.exclude_ids_file not found: {path}")
        return path.read_bytes()

    def request_core(self, *, source_sha256: str | None = None,
                     exclude_ids_sha256: str | None = None,
                     near_gold_sha256: str | None = None) -> dict[str, Any]:
        """The reproducibility-relevant spec (never row counts/attempt results).

        ``interim_labels`` and ``near_gold_labels`` are hashed only when set (with the overlay's fingerprint, so a rebuilt
        overlay is a new spec; ``near_gold_sha256`` supplies the fingerprint the prepared
        rows used, so an export landing after preparation cannot relabel the lock). A local dataset's identity uses ``local.name`` (the file
        name), plus ``source_sha256`` when supplied, otherwise the file-byte sha256
        when ``local.is_file()``. File read errors propagate. The registry
        ``name`` is not hashed. Existing file-dataset specs receive a new spec_hash under
        this scheme, so resume refuses until --force relocks. Hub-dataset hashes are
        unaffected. ``exclude_ids_sha256`` likewise supplies the exclusion hash that
        ``prepare_subset`` recorded, instead of rereading the file.
        """
        core = self._request_core(source_sha256=source_sha256)
        # This filter changes the drawn rows for local and Hub datasets alike.
        # Omit the default so existing unfiltered specs retain their hashes.
        if self.require_task_gt:
            core["require_task_gt"] = True
        if self.task_gt_min_field_labels is not None:
            core["task_gt_min_field_labels"] = self.task_gt_min_field_labels
        if self.min_labelled_units is not None:
            core["min_labelled_units"] = self.min_labelled_units
        if self.draw != "shuffle":
            core["draw"] = self.draw
        # Hashed by content (never the path) and only when set, so existing specs keep their hash.
        if self.exclude_ids_file and exclude_ids_sha256 is not None:
            core["exclude_ids_sha256"] = exclude_ids_sha256
        else:
            excluded = self.exclude_ids_bytes()
            if excluded is not None:
                core["exclude_ids_sha256"] = hashlib.sha256(excluded).hexdigest()
        if self.interim_labels:
            from mailroom_sandbox.interim_labels import overlay_fingerprint

            core["interim_labels"] = overlay_fingerprint()
        if self.near_gold_labels:
            from mailroom_sandbox.gold_labels import near_gold_fingerprint

            core["near_gold_labels"] = near_gold_sha256 or near_gold_fingerprint()
        if self.staged_overlay:
            from mailroom_sandbox.staged_overlay import fingerprint

            core["staged_overlay"] = {"version": self.staged_overlay.removeprefix("v"),
                                      "manifest_sha256": fingerprint(self.staged_overlay)}
        return core

    def _request_core(self, *, source_sha256: str | None = None) -> dict[str, Any]:
        """Return the local or Hub dataset identity before optional filters.

        For a local file, ``source_sha256`` overrides hashing the current bytes.
        File read errors propagate when the hash is computed here.
        """
        if self.is_local() and self.local_file():
            local = self.local_file()
            # Portable identity: the file NAME + source bytes, never the checkout
            # path — the same dataset hashes the same in any clone (DMR-116).
            core: dict[str, Any] = {"provider": "file", "file": local.name}
            if source_sha256 is not None:
                core["sha256"] = source_sha256
            elif local.is_file():
                import hashlib

                core["sha256"] = hashlib.sha256(local.read_bytes()).hexdigest()
            core.update(
                {
                    "limit": self.limit,
                    "sample_seed": self.sample_seed,
                    "strata": self.strata,
                    "exclude_expected": self.exclude_expected,
                }
            )
            return core
        return {
            "repo": self.repo,
            "config": self.config,
            "split": self.split,
            "revision": self.revision,
            "limit": self.limit,
            "sample_seed": self.sample_seed,
            "strata": self.strata,
            "exclude_expected": self.exclude_expected,
        }


class VLLMSpec(BaseModel):
    """vLLM serve flags (verified for v0.29.0 in DMR-022).

    ``max_model_len`` defaults to 16384 — the DMR-056 boot-valid cap for
    L4-bf16 8B-class rows: v0.29.0 RAISES at boot when the KV pool cannot
    hold one request at max_model_len (it does not shrink-and-warn). AWQ /
    FP8 rows may set 32768 explicitly.

    L4 long-prompt defaults (specialist / ~9.7k-token prompts):
    ``max_num_seqs=6``, ``enable_prefix_caching=True``, ``enforce_eager=True``.
    Short-doc scale-matrix cells override ``max_num_seqs`` to 256 and should
    export matching ``MODAL_VLLM_MAX_NUM_SEQS`` at deploy time.
    """

    model_config = {"extra": "forbid"}

    max_model_len: int = 16384
    gpu_memory_utilization: float = 0.90
    max_num_seqs: int = 6
    enable_prefix_caching: bool = True
    enforce_eager: bool = True
    quantization: str = ""
    revision: str = ""
    # SAND-032 knobs (all default OFF so existing run YAMLs are unchanged).
    kv_cache_dtype: str = ""  # "" = vLLM auto; "fp8" pinned for SAND-032 2×L4
    enable_thinking: bool | None = None  # None = send no chat-template kwargs
    cudagraph_capture_sizes: list[int] = Field(default_factory=list)
    max_num_batched_tokens: int | None = None
    max_inputs: int = 0  # >0 wraps serve() in @modal.concurrent(max_inputs=…)
    # SAND-040: HF config overrides passed to `vllm serve --hf-overrides` (JSON). The
    # 64K Qwen3 window is YaRN ×2 over the native 32768:
    # {"rope_parameters": {"rope_type": "yarn", "factor": 2.0,
    #  "original_max_position_embeddings": 32768, "rope_theta": 1000000}}
    # (v0.29.0 reads Transformers-v5 `rope_parameters`; vLLM derives max len 65536).
    hf_overrides: dict[str, Any] | None = None
    # SAND-077: per-modality item caps (`vllm serve --limit-mm-per-prompt`).
    # {"image": 0, ...} keeps a multimodal checkpoint (Qwen3.5) text-only.
    limit_mm_per_prompt: dict[str, int] | None = None

    @field_validator("kv_cache_dtype")
    @classmethod
    def _kv(cls, v: str) -> str:
        if v not in {"", "auto", "fp8", "fp8_e4m3", "fp8_e5m2"}:
            raise ValueError(f"kv_cache_dtype {v!r} not supported on v0.29.0")
        return v

    @model_validator(mode="after")
    def _graphs_need_no_eager(self) -> "VLLMSpec":
        if self.cudagraph_capture_sizes and self.enforce_eager:
            raise ValueError("cudagraph_capture_sizes requires enforce_eager=false")
        return self

    @field_validator("max_model_len")
    @classmethod
    def _ctx(cls, v: int) -> int:
        if v < 1:
            raise ValueError("max_model_len must be >= 1")
        return v

    @field_validator("gpu_memory_utilization")
    @classmethod
    def _gpu_util(cls, v: float) -> float:
        if not 0.0 < v <= 1.0:
            raise ValueError("gpu_memory_utilization must be in (0, 1]")
        return v

    @field_validator("max_num_seqs")
    @classmethod
    def _seqs(cls, v: int) -> int:
        if v < 1:
            raise ValueError("max_num_seqs must be >= 1")
        return v

    @field_validator("quantization")
    @classmethod
    def _quant(cls, v: str) -> str:
        if v not in VALID_QUANTIZATIONS:
            raise ValueError(
                f"quantization {v!r} is not a registered v0.29.0 method; "
                f"valid: {sorted(x for x in VALID_QUANTIZATIONS if x)}"
            )
        return v


class ModalSpec(BaseModel):
    """Modal fleet knobs.

    Scale a second L4 with ``max_containers=2`` (data-parallel replicas, one
    GPU each). Modal's web endpoint load-balances across replicas. Do not use
    ``gpu=L4:2`` + tensor parallel for 8B-class models that fit on one L4.
    """

    model_config = {"extra": "forbid"}

    app: str = "sandbox-vllm"
    gpu: str = "L4"
    image_tag: str = "v0.29.0"
    # Efficient conservative / unattended default: 600s idle warm.
    # Specialist 5×30 attended suite pins 120 explicitly in run-30 YAMLs (DMR-076);
    # deploy/modal_vllm.py defaults to 120 for the same attended posture.
    scaledown_seconds: int = 600
    max_containers: int = 1
    min_containers: int = 0  # scale-to-zero; mirror MODAL_VLLM_MIN_CONTAINERS
    prewarm: bool = True
    # Deploy from the workspace's published sandbox-vllm:<image_tag> instead of building.
    named_image: bool = False

    @field_validator("gpu")
    @classmethod
    def _gpu(cls, v: str) -> str:
        base = v.split(":")[0]
        if base not in KNOWN_GPUS:
            raise ValueError(f"gpu {v!r} not in known classes {sorted(KNOWN_GPUS)}")
        parts = v.split(":")
        if len(parts) > 2 or (len(parts) == 2 and (not parts[1].isdigit() or int(parts[1]) < 1)):
            raise ValueError("GPU count must be a positive integer, e.g. H100:2")
        return v

    @field_validator("image_tag")
    @classmethod
    def _tag(cls, v: str) -> str:
        if v == "latest":
            raise ValueError("image_tag must be pinned (never 'latest')")
        return v

    @field_validator("max_containers")
    @classmethod
    def _mc(cls, v: int) -> int:
        if v < 1:
            raise ValueError("max_containers must be >= 1 (cost guard)")
        return v

    @field_validator("min_containers")
    @classmethod
    def _minc(cls, v: int) -> int:
        if v < 0:
            raise ValueError("min_containers must be >= 0")
        return v


DEFAULT_ENGINE_MODEL = "Qwen/Qwen3.5-9B"  # SAND-077 app default (Modal+vLLM)

# Serve flags a model needs when the spec leaves them unset. Mirrors the
# config/models.yaml row and deploy/modal_vllm.py MODEL_SERVE_DEFAULTS (parity
# tested): Qwen3.5 has no published FP8 checkpoint, so it serves online fp8,
# text-only.
MODEL_SERVE_DEFAULTS: dict[str, dict[str, Any]] = {
    "Qwen/Qwen3.5-9B": {
        "quantization": "fp8",
        "limit_mm_per_prompt": {"image": 0, "video": 0, "audio": 0},
    },
    "Qwen/Qwen3.5-35B-A3B": {  # SAND-079 mid specialist tier
        "quantization": "fp8",
        "limit_mm_per_prompt": {"image": 0, "video": 0, "audio": 0},
    },
    "Qwen/Qwen3.5-27B": {  # SAND-078 judge tier
        "quantization": "fp8",
        "limit_mm_per_prompt": {"image": 0, "video": 0, "audio": 0},
    },
}


class EngineSpec(BaseModel):
    model_config = {"extra": "forbid"}
    kind: Literal["vllm-local", "vllm-remote", "modal-vllm", "openrouter"] = "modal-vllm"
    model: str = DEFAULT_ENGINE_MODEL
    vllm: VLLMSpec = Field(default_factory=VLLMSpec)
    modal: ModalSpec | None = Field(default_factory=ModalSpec)

    @model_validator(mode="after")
    def _serve_defaults(self) -> "EngineSpec":
        """Fill a model's required serve flags; an explicit value always wins."""
        for key, value in MODEL_SERVE_DEFAULTS.get(self.model, {}).items():
            unset = key not in self.vllm.model_fields_set if key == "quantization" else getattr(self.vllm, key) is None
            if unset:
                setattr(self.vllm, key, value.copy() if isinstance(value, dict) else value)
        return self


class AgentRoute(BaseModel):
    """One agent's explicit OpenAI-compatible transport and optional Modal deployment."""
    model_config = {"extra": "forbid"}
    provider: Literal["modal-vllm", "vllm", "openrouter", "api"]
    model: str = Field(min_length=1)
    base_url: str | None = None
    api_key_env: str | None = None
    modal: ModalSpec | None = None
    vllm: VLLMSpec = Field(default_factory=VLLMSpec)

    @model_validator(mode="after")
    def _transport(self) -> "AgentRoute":
        if self.provider == "modal-vllm" and self.modal is None:
            raise ValueError("modal-vllm agent route requires a scoped modal deployment")
        if self.provider == "modal-vllm" and self.base_url:
            raise ValueError("managed Modal route derives its endpoint; use provider=vllm for an existing URL")
        if self.provider != "modal-vllm" and self.modal is not None:
            raise ValueError("modal deployment settings require provider=modal-vllm")
        if self.provider in {"vllm", "api"} and not self.base_url:
            raise ValueError("vllm/api agent route requires base_url")
        if self.provider == "api" and not self.api_key_env:
            raise ValueError("api agent route requires api_key_env")
        if self.base_url:
            url = urlparse(self.base_url)
            if url.scheme not in {"http", "https"} or not url.netloc or url.username or url.password or url.query or url.fragment:
                raise ValueError("base_url must be an HTTP(S) endpoint without credentials, query, or fragment; use api_key_env")
        if self.api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.api_key_env):
            raise ValueError("api_key_env must name an environment variable, not contain a credential")
        return self


def known_tasks() -> tuple[str, ...]:
    """Every runnable job task: per-item + whole-run + registered agents (DMR-056).

    The agent half is data-driven from ``eval.agents.SPECS``: registering a
    new ``AgentSpec`` is the ONE-file extension point, and the new task
    automatically passes validation here, becomes a ``sandbox eval`` choice,
    and a ``sandbox run`` whole-run task. No cycle: ``eval.agents`` does not
    import ``job.spec``.
    """
    base = (
        "sorter",
        "specialist",
        "pipeline",
        "extract",
        "chained",
        "local_vs_api",
        "sorter_vs_modernbert",
        "isolated",
    )
    try:
        from mailroom_sandbox.eval.agents import SPECS

        agents = tuple(n for n in SPECS if n != "sorter")
    except Exception as exc:  # pragma: no cover — defensive for partial tooling imports
        _log.warning(
            "eval.agents.SPECS unavailable — agent-registered tasks are NOT in the "
            "known-task list; 'unknown task' errors below would misattribute this",
            exc_info=exc,
        )
        agents = ()
    return base + agents


def _merger_reads_shas() -> dict[str, str]:
    """sha256 of the committed files job.merger reads: its tables and the section locator's rules.

    A change to either after the lock refuses a resume, so one measurement never mixes two locators.
    """
    from mailroom_sandbox import merger_sections, merger_tables

    return {"merger_tables_sha256": merger_tables.sha256(),
            "merger_section_rules_sha256": hashlib.sha256(merger_sections.RULES_PATH.read_bytes()).hexdigest()}


def _subclass_fields_sha256() -> str:
    """sha256 of the committed subclass field lists (job.subclass_schemas)."""
    from mailroom_sandbox.subclass_fields import field_lists_sha256

    return field_lists_sha256()


def _core_fields_sha256(version: str) -> str:
    """sha256 of the committed core field list of ``version`` (job.core_fields)."""
    from mailroom_sandbox.core_fields import list_path, read_core_fields

    return read_core_fields(list_path(version))[1]


def judge_core(judge: JudgeSpec) -> dict[str, Any]:
    """The hashed and locked ``judge:`` entry: the section plus the reference pool's sha256.

    ``field_definitions`` is read only by the correcting judge, so a ``mode: verify`` entry leaves it
    out: a verify spec keeps the hash it had before the key existed.
    """
    pool = judge.reference_pool
    core = judge.model_dump()
    if judge.mode != "correct":
        core.pop("field_definitions", None)
    return {**core, "reference_pool_sha256": _optional_file_sha256(pool) if pool else None}


def _optional_file_sha256(path: str) -> str | None:
    """``_file_sha256``, or None for a missing file (preflight refuses it by name)."""
    try:
        return _file_sha256(path)
    except FileNotFoundError:
        return None


def _file_sha256(path: str) -> str:
    """sha256 of a repo-relative (or absolute) input file the spec hash pins by content."""
    from mailroom_sandbox.paths import repo_root

    resolved = Path(path) if Path(path).is_absolute() else repo_root() / path
    return hashlib.sha256(resolved.read_bytes()).hexdigest()


#: Tasks that run one isolated specialist (``job.pipeline_handoff`` applies only to these):
#: the level-1/2 ``specialist`` task and each agent's own task (eval.agents.SPECIALIST_CLASS).
SPECIALIST_TASKS = frozenset({"specialist", "contracts_specialist", "merger_agreement_specialist",
                              "corporate_records_specialist", "correspondence_specialist",
                              "insurance_claims_specialist"})


def _check_task(value: str) -> str:
    tasks = known_tasks()
    if value not in tasks:
        raise ValueError(f"unknown task {value!r}; have {sorted(tasks)}")
    return value


#: Phase 4 judge models (spec "The models, balanced for cost"): Plus by default, Flash for mergers.
JUDGE_MODEL = "qwen/qwen3.7-plus"
JUDGE_MODELS_BY_CLASS = {"merger_agreement": "deepseek/deepseek-v4.1-flash-1017"}


class JudgeSpec(BaseModel):
    """Phase 4 correcting judge (``mailroom_sandbox.correcting_judge``). Off unless the section is set.

    ``mode: verify`` is today's judge plus the record (it runs on the pipeline's own judge model, so
    the model, class overrides and references apply to ``mode: correct`` only). ``catalog`` references
    are refused until a catalog source exists (unscored real mail, phase 6).
    """

    model_config = {"extra": "forbid"}
    mode: Literal["verify", "correct"] = "verify"
    model: str = Field(default=JUDGE_MODEL, min_length=1)
    models_by_class: dict[str, str] = Field(default_factory=lambda: dict(JUDGE_MODELS_BY_CLASS))
    references: Literal["off", "train_pool", "catalog"] = "off"
    reference_pool: str | None = None
    max_examples: int = Field(default=2, ge=0, le=2)
    max_attempt_chars: int = Field(default=4000, ge=0)
    max_example_chars: int = Field(default=3000, ge=0)
    #: Field definitions in the ruling prompt: ``specialist`` (new locks) shows each requested field's
    #: description from the request schema the specialist was sent, under the same switches
    #: (``job.schema_guide``, the subclass guide, ``confidence.specialist_field_definitions``);
    #: ``guide`` is the curated guide text whatever the specialist read, which a lock from before
    #: this key keeps (``correcting_judge.rule``).
    field_definitions: Literal["guide", "specialist"] = "specialist"

    @field_validator("references", mode="before")
    @classmethod
    def _yaml_off(cls, value: Any) -> Any:
        return "off" if value is False else value  # YAML 1.1 reads a bare ``off`` as false

    @model_validator(mode="after")
    def _consistent(self) -> "JudgeSpec":
        if self.references == "catalog":
            raise ValueError("judge.references: catalog is refused: no catalog source exists, and catalog "
                             "examples are only for unscored real mail")
        if self.references == "train_pool" and not self.reference_pool:
            raise ValueError("judge.references: train_pool needs judge.reference_pool (the committed pool file)")
        if self.reference_pool and self.references != "train_pool":
            raise ValueError("judge.reference_pool is read only with judge.references: train_pool")
        if self.mode == "verify":
            set_here = [name for name, changed in (
                ("model", self.model != JUDGE_MODEL),
                ("models_by_class", self.models_by_class != JUDGE_MODELS_BY_CLASS),
                ("references", self.references != "off")) if changed]
            if set_here:
                raise ValueError(f"judge.mode verify runs today's judge on the pipeline's judge model; "
                                 f"{', '.join(set_here)} apply to judge.mode correct only")
        return self


class GovernorSpec(BaseModel):
    """Per-document loop budgets (phase 2, ``mailroom_sandbox.governor``). Off unless set.

    The 50-document pilot set ``retries`` to 3: one classify retry, one confidence re-extraction
    and one arbiter-ordered re-extraction. An arbiter ruling is not one of those rounds until the
    judge has passed the extraction; a ruling after that pass still counts, except in judge
    mode correct, where any arbiter proposal returns before the counter. Two
    counted rounds parked documents at 6–10 model calls, before that ruling. Call budgets stay
    below the hard call ceiling (``job.call_guard.CALL_CEILING["pipeline"]``, 40), which remains
    the backstop.
    """

    model_config = {"extra": "forbid"}

    retries: int = Field(3, ge=0)
    calls: int = Field(30, ge=1, lt=40)
    calls_by_class: dict[str, int] = Field(default_factory=lambda: {"merger_agreement": 36})
    spend_usd: float | None = Field(None, gt=0)
    sorter_ceiling: float | None = Field(None, gt=0, le=1)
    near_empty_chars: int = Field(64, ge=0)
    link_duplicates: bool = True
    near_duplicate_jaccard: float = Field(0.9, gt=0, le=1)

    @field_validator("calls_by_class")
    @classmethod
    def _class_calls_below_ceiling(cls, v: dict[str, int]) -> dict[str, int]:
        bad = {k: n for k, n in v.items() if not 1 <= int(n) < 40}
        if bad:
            raise ValueError(f"governor.calls_by_class must stay in 1..39 (hard ceiling 40): {bad}")
        return v


class MergerReadsSpec(BaseModel):
    """Phase 5 part 2 merger reads (``mailroom_sandbox.merger_reads``, HF-030/HF-031). Off unless set.

    ``subclass_fields`` asks each merger subclass only for its valid fields; ``question_groups``
    re-asks the MAUD question groups from their located sections; ``gap_retry`` makes one targeted
    retry for missing or invalid items. ``groups`` (1 to 3) is the number of group reads.
    Design: docs/design/specs/2026-11-27-phase5-merger-maud-design.md.
    """

    model_config = {"extra": "forbid"}

    subclass_fields: StrictBool = False
    question_groups: StrictBool = False
    gap_retry: StrictBool = False
    groups: StrictInt = Field(3, ge=1, le=3)

    @model_validator(mode="after")
    def _needs_subclass_fields(self) -> "MergerReadsSpec":
        for name in ("question_groups", "gap_retry"):
            if getattr(self, name) and not self.subclass_fields:
                raise ValueError(f"job.merger.{name} requires job.merger.subclass_fields (it uses its field set)")
        return self


class JobSpec(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Literal["endpoint", "modal"] = "endpoint"
    task: str = "sorter"
    mock: bool = True
    checkpoint_every: int = 1
    max_retries: int = 2
    # task: pipeline: a document that raised after making guarded model calls is not restarted (the
    # restart reruns the whole graph and re-bills completed calls). True restores that retry, still
    # inside the document's one call ceiling. Attempts that made no model call are always retried.
    retry_billed_documents: StrictBool = False
    fail_fast: bool = False
    # Modal-throughput alignment: how many rows the per-item loop runs at
    # once, so vLLM's continuous batching sees concurrent requests (offline
    # evals are a throughput workload). Default 4 is the efficient
    # conservative sweet spot (docs/jobs.md recommends 4-16 vs Modal vLLM;
    # DMR-072 found 8-way on 1×L4 piled at the web proxy). Specialist
    # run-30 YAMLs pin per-doc-type concurrency via specialist_posture
    # (DMR-078: short docs 5, long MAUD 3). Guarded to [1, 64].
    concurrency: int = 4
    # Cost / wall abort guards (DMR-078). None = disabled. Modal endpoint
    # runs estimate GPU $ from wall clock × L4 rate while the item loop
    # runs; exceeding either cap fails the run loud (no silent overspend).
    cost_cap_usd: float | None = None
    max_wall_seconds: int | None = None
    # SAND-089: token spend ceiling for agents on a token-billed API (OpenRouter).
    # cost_cap_usd estimates GPU time only; a paid run that bills API tokens needs
    # this too, and a known price for every API model (job/api_budget.py).
    api_cost_cap_usd: float | None = None
    # Pipeline runs: keep the dataset labels (expected class and fields) out of the graph's
    # state, so routing cannot read them and the graph never scores itself against them mid-run
    # (llm-mailroom #207: the class-miss gate and the coverage-floor retry are oracles). Scoring
    # happens after the graph, in the sandbox, against the full locked row. Unset resolves to
    # true for task: pipeline (RunSpec._blind_in_pipeline); false is an oracle-routing run, which
    # preflight refuses for a live run.
    blind_routing: bool | None = None
    # Specialist runs: send each document the extract node's handoff (the sorter-class line and
    # the vendored doc_inventories note, no subclass) and apply the node's post-extraction
    # inventory normalization, so an isolated A/B sees what the pipeline's specialist sees.
    pipeline_handoff: bool = False
    # Pipeline runs: record which character ranges of each document every LLM call read
    # (reads.jsonl and doc_texts/ in the run store; offsets only). Strict: a string is refused.
    trace_reads: StrictBool = True
    # Specialist runs with pipeline_handoff: the subclass the handoff names (graph state
    # doc_subclass / contract_subtype), which also drives the vendored post-extraction
    # derivations (insurance cms_source_table, corporate record_type). ``none`` (default): no
    # subclass, as an isolated specialist sees. ``gold``: the row's expected subclass, the
    # pipeline behind a correct sorter (derived fields then copy the truth). ``sorter``: a saved
    # sorter pass (``specialist_subclass_file``: JSONL with id, sorter_doc_subclass,
    # sorter_contract_subtype), the pipeline behind that sorter. Hashed only when set.
    specialist_subclass: Literal["none", "gold", "sorter"] = "none"
    specialist_subclass_file: str | None = None
    # Specialist output-schema field descriptions follow the gold labeling guide for the fields
    # the repaired (interim / near-gold) labels score (mailroom_sandbox.schema_guide). ``true``
    # guides every class; a list of classes guides only those (a pipeline can then run each
    # specialist prompt under the guide setting it was adopted with). Unset is on for task: pipeline
    # (the judge audits against these definitions through HF-041) and every isolated specialist task,
    # and off for tasks that send no specialist schema (resolved in RunSpec). An explicit ``false`` keeps the vendored descriptions and the spec_hash a
    # pipeline YAML had before the default changed (2026-12-01); hashed only when not false.
    schema_guide: bool | list[Literal["contract", "corporate_record", "correspondence", "insurance_claim",
                                      "merger_agreement"]] | None = None
    # Dispatch the longest documents first (by doc_text length). Rows are still recorded and
    # scored by their drawn index, so only the request order changes: a chunked long document
    # no longer starts last and runs alone while the rest of the batch sits idle on the GPU.
    # Off by default; hashed only when set.
    longest_first: bool = False
    # Preflight fails when a long-context reader is still on the short input budget.
    # Off by default, so a Modal run and every existing YAML keep their spec_hash.
    # OpenRouter experiment create turns it on. Hashed only when set.
    require_expanded_inputs: bool = False
    # Phase 2 loop governor: per-document retry, call and spend budgets with named stop outcomes,
    # plus loop fixes L2, L4 and L5 (mailroom_sandbox.governor). `true` means the defaults. Off by
    # default; hashed only when set.
    governor: GovernorSpec | None = None
    # Phase 3 (X1): the predicted subclass picks the extraction schema from the committed field
    # lists (mailroom_sandbox.subclass_extraction, HF-023). Always on for task: pipeline (an
    # explicit false is refused) and off for every other task (resolved in RunSpec). Hashed when
    # on, together with the sha256 of config/extraction/subclass_extraction_fields.json.
    subclass_schemas: bool | None = None
    # Core-only extraction (mailroom_sandbox.core_fields; design:
    # docs/design/specs/2026-12-03-core-only-extraction-design.md): every extraction asks only for the
    # class core plus the subclass add-on of the committed core list. Pipeline runs only; refused with
    # job.merger.subclass_fields and with the decision slots that read fields. Off by default; hashed
    # only when set, together with the sha256 of config/extraction/core_fields_<version>.json. v1 is the
    # v0.4.2 checkpoint; v2 follows mailroom-dojo's derived schemas (ADR-0002: a released list is never edited).
    core_fields: Literal["v1", "v2"] | None = None
    # With job.core_fields, whether a confidently sorted document is asked for its mailroom-dojo subclass
    # schema (the class core plus the subclass's add-on, minus its excludes; the default, unset) or for its
    # class core alone (false). Only with core_fields; hashed only when set, so existing core specs keep
    # their hash and behaviour.
    core_subclass_schemas: StrictBool | None = None
    # With subclass schemas, a specialist sent a narrowed subclass schema also gets a short note after
    # its (frozen, class-level) system prompt naming the fields that subclass does not request and the
    # fields it adds (mailroom_sandbox.subclass_extraction.field_note). Pipeline runs only. Off by
    # default; hashed only when set. Plan: docs/design/plans/2026-11-27-subclass-field-note.md.
    subclass_field_note: StrictBool = False
    # HF-029: a list item a one-call read cannot quote from its document is dropped and recorded
    # (mailroom_sandbox.evidence_check). Pipeline runs only. Off by default; hashed only when set.
    # Design: docs/design/specs/2026-11-27-phase5-attempt-hygiene-design.md.
    evidence_check: StrictBool = False
    # Phase 5 part 2 (mailroom_sandbox.merger_reads): merger subclass fields, MAUD question-group reads
    # from located sections and a targeted gap retry (HF-030/HF-031). Pipeline runs only. Hashed only when set.
    # Design: docs/design/specs/2026-11-27-phase5-merger-maud-design.md.
    merger: MergerReadsSpec | None = None
    # Phase 5 part 2 (HF-032/HF-033): on an API route the sorter and intake read only the opening of a
    # document over merger_reads.HEAD_THRESHOLD characters. Pipeline and sorter runs. Hashed only when set.
    long_document_head: StrictBool = False

    @field_validator("governor", mode="before")
    @classmethod
    def _governor_shorthand(cls, v: Any) -> Any:
        if v is True:
            return {}
        if v is False:
            return None
        return v

    @field_validator("task")
    @classmethod
    def _task_known(cls, v: str) -> str:
        return _check_task(v)

    @field_validator("schema_guide", mode="before")
    @classmethod
    def _guide_classes(cls, v: Any) -> Any:
        # A strict boolean (a YAML "yes" is not a switch) or a non-empty list of distinct classes,
        # kept sorted so the same classes always hash the same. None is unset (resolved in RunSpec).
        if v is None or isinstance(v, bool):
            return v
        if not isinstance(v, list) or not v or len(set(v)) != len(v):
            raise ValueError("schema_guide must be true, false or a non-empty list of distinct document classes")
        return sorted(v)

    @field_validator("checkpoint_every")
    @classmethod
    def _cp(cls, v: int) -> int:
        if v < 1:
            raise ValueError("checkpoint_every must be >= 1")
        return v

    @field_validator("concurrency")
    @classmethod
    def _conc(cls, v: int) -> int:
        if not 1 <= v <= 64:
            raise ValueError("concurrency must be in [1, 64]")
        return v

    @field_validator("cost_cap_usd")
    @classmethod
    def _cost_cap(cls, v: float | None) -> float | None:
        """Reject a NaN or non-positive cost cap when one is set.

        NaN fails every comparison, so it would pass ``<= 0`` and never trip.
        """
        if v is not None and (not math.isfinite(v) or v <= 0):
            raise ValueError("cost_cap_usd must be > 0 when set")
        return v

    @field_validator("api_cost_cap_usd")
    @classmethod
    def _api_cost_cap(cls, v: float | None) -> float | None:
        """Reject a NaN or non-positive API spend ceiling when one is set."""
        if v is not None and (not math.isfinite(v) or v <= 0):
            raise ValueError("api_cost_cap_usd must be > 0 when set")
        return v

    @field_validator("max_wall_seconds")
    @classmethod
    def _max_wall(cls, v: int | None) -> int | None:
        """Reject a wall-clock cap under 60 seconds when one is set."""
        if v is not None and v < 60:
            raise ValueError("max_wall_seconds must be >= 60 when set")
        return v


class ReviewerSpec(BaseModel):
    """Frozen decision-model reviewer: which backend, which pinned model, which classes at what cutoff."""
    model_config = {"extra": "forbid"}
    backend: Literal["jev", "local", "api", "decisions", "mock"]
    model: str = Field(min_length=1)
    # Per-class cutoffs. Empty only on a calibration run (task: sorter_reviewer), which
    # routes nothing; preflight requires at least one class on a pipeline run.
    classes: dict[str, float] = Field(default_factory=dict)
    # backend decisions: the question-set stem, config/decisions/<stem>.yaml (locked by content).
    questions: str | None = None
    # A chat model as the decision reviewer must be chosen on purpose (see _decision_model_guard).
    allow_chat_model: bool = False
    # Calibration only (task: sorter_reviewer): a finished sorter run whose answers are the
    # sorter handoff for each document. The pipeline passes the live handoff instead.
    # A finished sorter run, a saved pass (data/handoff/<name>/<split>.jsonl), or several of
    # these merged (later entries win on overlap).
    handoff_run: str | list[str] | None = None
    # Decisions classify only: raise the question set's document window up to the model's
    # context. Omitted when unset, so older reviewer blocks keep their hash. Never lowers a set.
    max_input_chars: int | None = None
    # Decisions backend only: what the class cutoffs are compared with. ``doc_type`` (the default)
    # is the probability of the chosen class; ``sorter_agreement`` is the summed probability of the
    # verdicts that keep the sorter's class, when the reviewer chose it. A cutoff tuned on one is
    # not a cutoff for the other. Omitted when unset, so older reviewer blocks keep their hash.
    gate_signal: Literal["doc_type", "sorter_agreement"] | None = None

    @field_validator("classes", mode="before")
    @classmethod
    def _cutoffs(cls, values: Any) -> Any:
        if values is None:
            return {}
        if not isinstance(values, dict):
            raise ValueError("reviewer classes must map class names to cutoffs")
        for name, cutoff in values.items():
            if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)) or not math.isfinite(cutoff) or not 0 <= cutoff <= 1:
                raise ValueError(f"{name}: cutoff must be a finite number in [0, 1]")
        return values

    @model_validator(mode="after")
    def _backend_pin(self) -> "ReviewerSpec":
        # The pin check lives with the backends; building one does no network call.
        from mailroom_sandbox.decision_backends import build_backend

        build_backend(self.backend, self.model, questions=self.questions)
        return self

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:  # type: ignore[override]
        # Fields added for the Decisions backend are omitted at their defaults, so the
        # spec hash of every reviewer block written before them is unchanged.
        out = super().model_dump(**kwargs)
        if out.get("questions") is None:
            out.pop("questions", None)
        if out.get("allow_chat_model") is False:
            out.pop("allow_chat_model", None)
        if out.get("handoff_run") is None:
            out.pop("handoff_run", None)
        if out.get("max_input_chars") is None:
            out.pop("max_input_chars", None)
        if out.get("gate_signal") is None:
            out.pop("gate_signal", None)
        return out

    def _guard_decisions_backend(self, is_decisions_model) -> None:
        if self.backend != "decisions":
            return
        if not is_decisions_model(self.model):
            raise ValueError(
                "reviewer backend decisions needs a Decisions-API model "
                "(e.g. 'openai/gpt-6-luna-decisions'); "
                f"{self.model!r} is a chat model"
            )
        if not self.questions:
            raise ValueError(
                "reviewer backend decisions needs questions: <stem> (config/decisions/<stem>.yaml)"
            )
        if self.gate_signal == "sorter_agreement" and not self.classes:
            raise ValueError("reviewer.gate_signal sorter_agreement gates routing: it needs class cutoffs")
        # A human verdict gates at confidence 0.0, parked only by a cutoff above 0.
        zero = sorted(name for name, cutoff in self.classes.items() if cutoff <= 0)
        if zero:
            raise ValueError(
                f"reviewer backend decisions needs cutoffs above 0 ({', '.join(zero)}): "
                "a human verdict gates at 0.0 and a cutoff of 0 would never park it"
            )

    def _guard_decisions_model_on_other_backend(self, is_decisions_model) -> None:
        if self.backend != "decisions" and is_decisions_model(self.model):
            raise ValueError(
                f"{self.model!r} is a Decisions-API model; "
                f"use reviewer backend decisions, not {self.backend!r}"
            )

    def _guard_max_input_chars(self) -> None:
        if self.max_input_chars is None:
            return
        if isinstance(self.max_input_chars, bool) or self.max_input_chars < 1:
            raise ValueError("reviewer.max_input_chars must be a positive character count")
        if self.backend != "decisions":
            raise ValueError("reviewer.max_input_chars applies only to reviewer backend decisions")
        self._guard_decision_window()

    def _guard_decision_window(self) -> None:
        from mailroom_sandbox.decision_backends import (
            decision_model,
            decision_window_chars,
        )

        # Context length is a property of the model. A routing variant
        # (``openai/gpt-6-luna-decisions:nitro``) is accepted by is_decisions_model
        # and has no catalog row of its own. Pricing stays on the exact id.
        base = str(self.model).split(":", 1)[0]
        row = decision_model(self.model) or decision_model(base) or {}
        context = int(row.get("context_length") or 0)
        # Use the Decisions sizing contract's default question reserve, rather than
        # the chat-reader ratio and fixed 80k-token reserve. Do not load a mutable
        # question file here: locked activation carries its own frozen question set.
        # Preflight reserves the actual questions; execution also reserves the handoff.
        room = decision_window_chars(self.model) or 0
        if self.max_input_chars is not None and self.max_input_chars > room:
            raise ValueError(
                f"reviewer.max_input_chars={self.max_input_chars} exceeds the {context}-token "
                f"window of {self.model} once the question payload is reserved ({room} characters)"
            )

    def _guard_chat_api_opt_in(self) -> None:
        if self.backend == "api" and not self.allow_chat_model:
            raise ValueError(
                f"reviewer backend api runs the chat model {self.model!r} as the decision reviewer; "
                "the decision reviewer is a Decisions-API model (backend decisions). "
                "Set allow_chat_model: true only to compare against a chat model on purpose"
            )

    @model_validator(mode="after")
    def _decision_model_guard(self) -> "ReviewerSpec":
        # 2026-11-01: a whole calibration ran on the chat model openai/gpt-6-luna through the api
        # backend when the intended reviewer was the Decisions model openai/gpt-6-luna-decisions.
        # A Decisions model only works on backend decisions, and a chat model on api needs an
        # explicit opt-in, so the two can no longer be swapped silently.
        from mailroom_sandbox.decision_backends import is_decisions_model

        self._guard_decisions_backend(is_decisions_model)
        if self.gate_signal is not None and self.backend != "decisions":
            raise ValueError("reviewer.gate_signal applies only to reviewer backend decisions")
        self._guard_decisions_model_on_other_backend(is_decisions_model)
        self._guard_max_input_chars()
        self._guard_chat_api_opt_in()
        return self


class TraceSpec(BaseModel):
    model_config = {"extra": "forbid"}
    sink: Literal["langfuse", "phoenix", "otlp", "none"] = "langfuse"
    otlp: bool = True
    endpoint: str | None = None
    environment: str = "pilot"
    tags: list[str] = ["sandbox", "job"]


class ExtractionGateSpec(BaseModel):
    """The Decisions-model extraction gate in a pipeline run (advisory by default).

    The pipeline sends the sorter's subclass with every extraction; the gate's answers are
    recorded per document (``extraction_gate``). HF-053 can archive a qualifying partial verdict
    for a class with an explicit ``gate_archive_min_accept`` cutoff; other classes stay advisory.
    """
    model_config = {"extra": "forbid"}
    model: str = Field(min_length=1)
    # The question-set stem, config/decisions/<stem>.yaml, of kind extraction_gate (locked by content).
    questions: str = Field(min_length=1)
    # Only these classes are sent to the gate (None: every class). Omitted when unset, so older
    # gate blocks keep their hash. HF-053 needs only the classes it archives, so the rest cost nothing.
    classes: list[str] | None = None

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:  # type: ignore[override]
        out = super().model_dump(**kwargs)
        if out.get("classes") is None:
            out.pop("classes", None)
        return out

    @field_validator("classes")
    @classmethod
    def _known_classes(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        unknown = sorted(set(values) - set(_CLASS_SPECIALIST))
        if not values or unknown or len(set(values)) != len(values):
            raise ValueError(f"extraction_gate.classes must be distinct document classes (unknown: {unknown})")
        return sorted(values)

    @model_validator(mode="after")
    def _decisions_model(self) -> "ExtractionGateSpec":
        from mailroom_sandbox.decision_backends import is_decisions_model

        if not is_decisions_model(self.model):
            raise ValueError(f"extraction_gate model {self.model!r} is not a Decisions-API model")
        return self


class ClosedFieldResolverSpec(BaseModel):
    """The Decisions-model closed-field resolver of a ``decision_slots`` block (llm-mailroom
    ``agents.closed_field_resolver``)."""
    model_config = {"extra": "forbid"}
    model: str = Field(min_length=1)
    # The question-set stem, config/decisions/<stem>.yaml, of kind closed_field_resolver (locked by content).
    questions: str = Field(min_length=1)

    @model_validator(mode="after")
    def _decisions_model(self) -> "ClosedFieldResolverSpec":
        from mailroom_sandbox.decision_backends import is_decisions_model

        if not is_decisions_model(self.model):
            raise ValueError(f"decision_slots.resolver model {self.model!r} is not a Decisions-API model")
        return self


# llm-mailroom graph/decision_slots.py: the slot names and the shared keys of its taxonomy
# ``decision_slots:`` block. The vendored module validates the values (preflight); these
# names only catch a typo before anything is loaded.
DECISION_SLOT_NAMES = ("sorter_reviewer", "archive_gate", "judge_replacement", "arbiter_veto",
                       "judge_check", "boss_check", "closed_field_resolver", "field_review")
_DECISION_SLOT_SHARED = ("gate_support_min", "cap_warmup", "gate_key_fields")
# Slots that read the pipeline extraction gate's field_support.
GATE_SLOTS = ("archive_gate", "judge_replacement", "arbiter_veto", "judge_check", "boss_check")


def _slot_mode(slots: dict[str, Any], slot: str) -> str:
    block = slots.get(slot) or {}
    return str(block.get("mode", "baseline")) if isinstance(block, dict) else "baseline"


def slots_are_baseline(slots: dict[str, Any] | None) -> bool:
    """True when a ``decision_slots`` mapping changes nothing: every mode baseline, no reviewer park cap.

    Shared by preflight and runtime activation, so an older vendored mailroom without slot
    support runs exactly the blocks preflight accepted.
    """
    slots = slots or {}
    reviewer = slots.get("sorter_reviewer") or {}
    park_cap = reviewer.get("park_cap") if isinstance(reviewer, dict) else None
    return all(_slot_mode(slots, s) == "baseline" for s in DECISION_SLOT_NAMES) and park_cap is None


class DecisionSlotsSpec(BaseModel):
    """llm-mailroom's ``decision_slots`` for a pipeline run, plus the resolver model.

    Every key but ``resolver`` is written verbatim to the runtime taxonomy's
    ``decision_slots:`` block (the vendored llm-mailroom validates it at preflight).
    Slots that read the gate need the run's ``extraction_gate`` block; a
    ``closed_field_resolver`` mode other than baseline needs ``resolver``; a
    ``sorter_reviewer.park_cap`` needs a ``reviewer`` block.
    """
    model_config = {"extra": "allow"}
    resolver: ClosedFieldResolverSpec | None = None

    @model_validator(mode="after")
    def _names(self) -> "DecisionSlotsSpec":
        extra = dict(self.model_extra or {})
        unknown = sorted(set(extra) - set(DECISION_SLOT_NAMES) - set(_DECISION_SLOT_SHARED))
        if unknown:
            raise ValueError(f"decision_slots: unknown keys {unknown}; slots are {list(DECISION_SLOT_NAMES)}")
        for name in DECISION_SLOT_NAMES:
            block = extra.get(name)
            if block is not None and not isinstance(block, dict):
                raise ValueError(f"decision_slots.{name} must be a mapping")
            if isinstance(block, dict) and isinstance(block.get("mode"), bool):
                raise ValueError(f"decision_slots.{name}.mode is a YAML boolean; write the mode as a word")
        return self

    def slots(self) -> dict[str, Any]:
        """The llm-mailroom ``decision_slots:`` block (everything but ``resolver``)."""
        return {k: v for k, v in sorted((self.model_extra or {}).items())}

    def mode(self, slot: str) -> str:
        return _slot_mode(self.slots(), slot)

    def is_baseline(self) -> bool:
        """True when no slot would change anything (every mode baseline, no reviewer park cap)."""
        return slots_are_baseline(self.slots())


# Routing thresholds a run may override (vendored graph/routing.py reads them per class).
# arbiter_full_source_min_confidence (HF-014): the extraction confidence a whole-source arbiter
# acceptance needs to archive; unset, the class's own ``low``. It can only lower the bar: the
# vendored route already archives at ``low``, so a floor above it changes nothing.
# archive_min_extraction_confidence (HF-035, per class only): an extraction under it never archives.
# While the class's retry_max allows, an extraction node re-extracts it instead of archiving or asking
# the judge, except a re-read HF-027 owes a correct-mode judge ruling, which gets that ruling. With
# the budget spent, a judge proposal goes to the judge lane and an archive proposal goes straight to a
# person, as does any archive proposal under the floor after a judge, arbiter, boss or governor
# ruling. Unlike ``low`` it leaves classification routing alone.
# HF-037: per-node bands; each falls back to the shared high / low (vendor_hotfixes.NODE_THRESHOLD_KEYS).
_NODE_THRESHOLDS = ("sorter_high", "sorter_low", "reviewer_high", "arbiter_high", "extraction_low")
# gate_archive_min_accept (HF-053, per class only): a judge-partial extraction whose extraction-gate
# accept probability is at or above it archives instead of going to the arbiter or a person.
# judge_archive_min_score (HF-055, per class only): a first-pass judge-partial extraction whose judge
# score is at or above it archives instead of going to the arbiter or a person.
_THRESHOLD_UNIT = ("high", "low", "judge_band_high", "arbiter_full_source_min_confidence",
                   "archive_min_extraction_confidence", "gate_archive_min_accept", "judge_archive_min_score",
                   *_NODE_THRESHOLDS)
# transient_retry_max (HF-012): node-level re-runs after a transient provider error.
_THRESHOLD_COUNT = ("retry_max", "arbiter_retry_max", "judge_max_passes", "transient_retry_max",
                    "field_review_max_fields")
# Routing flags. judge_rejudge_retry (llm-mailroom #241, ships false): a retry whose
# earlier attempt was judged goes back to judge_verify while judge passes remain.
# Upstream reads it by truthiness, so only a real boolean is accepted here: a quoted
# "false" would otherwise switch it on. The archive checks (llm-mailroom #309, all ship
# false, which keeps the checks on): judge_complete_archives, arbiter_accept_archives and
# judge_clears_low_confidence; true restores the old route, e.g. for a baseline arm.
# judge_exhausted_to_arbiter (HF-011): a partial verdict on the last judge pass asks the arbiter.
# arbiter_full_source (HF-014/HF-015): on a context-fitted route an arbiter acceptance from a
# whole-source reading archives, and a ruling with no re-extraction budget left is final.
# keep_best_attempt (llm-mailroom #254, ships false): the report and review handoff use the
# best-judged extraction attempt instead of the latest; routing never reads it (Phase 5 part 1,
# docs/design/specs/2026-11-27-phase5-attempt-hygiene-design.md).
# caveat_acceptance_parks (HF-034): an arbiter accept_with_caveats parks for human review instead
# of archiving, for a class whose self-reported confidence does not separate good from bad.
# HF-038/HF-039/HF-041 default on in the overlay; explicit boolean overrides are locked per run.
# specialist_field_definitions (overlay default on): the corporate composer (HF-020/HF-021) sends each
# factual field's definition, the vendored core text and the Dojo registry's extension text.
# judge_above_band (HF-007, overlay default true): false restores the judge band for that class, so
# an extraction at or above judge_band_high skips the judge. It needs an explicit judge_band_high in
# the same class block or at the top level (the vendored 0.85 would skip nearly every flash read), and
# it is the per-class, locked replacement for the MAILROOM_JUDGE_HIGH_BAND shell switch.
# skip_settled_verification (HF-040, overlay default on): an extraction under its HF-035 archive
# floor whose confidence retry and arbiter repair are spent parks without more verification calls.
# park_below_floor_after_reread (HF-049) is top level and default off (no overlay value): a run opts in,
# and its locked confidence block records the switch. schema_error_detail (HF-047), judge_length_reask
# (HF-048), judge_reasoning_first (HF-052), judge_specialist_evidence (HF-059) and specialist_evidence
# (HF-060) are default on in the overlay (promoted 2026-12-01); a run may set false.
# correspondence_content_subclass (HF-057) is run-wide and default on in the overlay (paired with reviewer 3.3.0).
# judge_flagged_fields (HF-061) is top level and off in the overlay (the devall rc.18 readout missed its gate);
# field_review_max_fields (K, default 3) is the field-check size it feeds.
_THRESHOLD_FLAG = ("judge_rejudge_retry", "judge_complete_archives", "arbiter_accept_archives",
                   "judge_clears_low_confidence", "judge_exhausted_to_arbiter", "arbiter_full_source",
                   "keep_best_attempt", "caveat_acceptance_parks", "judge_before_confidence_retry",
                   "judge_class_guidance", "skip_settled_verification", "judge_above_band",
                   "judge_field_contract", "specialist_field_definitions", "schema_error_detail",
                   "judge_length_reask", "park_below_floor_after_reread", "judge_reasoning_first",
                   "judge_specialist_evidence", "specialist_evidence", "correspondence_content_subclass",
                   "judge_flagged_fields")


def _threshold_error(key: str, v: Any) -> str | None:
    """Why one threshold value is invalid, or ``None`` when it is valid."""
    if key in _THRESHOLD_FLAG:
        return None if isinstance(v, bool) else "must be true or false (unquoted)"
    number = isinstance(v, (int, float)) and not isinstance(v, bool)
    if key in _THRESHOLD_COUNT:
        return None if number and isinstance(v, int) and v >= 0 else "must be a non-negative integer"
    # judge_band_high may sit just above 1.0 to judge every in-band extraction.
    top = 1.01 if key == "judge_band_high" else 1.0
    ok = number and math.isfinite(v) and 0 <= v <= top
    return None if ok else f"must be a number in [0, {top}]"


# A self-reported confidence scale is the model's own, so an HF-035 floor names the specialist
# model it was calibrated on (archive_floor_model, required beside the floor, per class only);
# ``archive_floor_mismatches`` refuses a run whose specialist for that class is another model.
ARCHIVE_FLOOR_KEY = "archive_min_extraction_confidence"
ARCHIVE_FLOOR_MODEL_KEY = "archive_floor_model"
_THRESHOLD_TEXT = (ARCHIVE_FLOOR_MODEL_KEY,)
# Document class -> its specialist agent (eval.primary.SPECIALISTS; a test keeps them equal).
_CLASS_SPECIALIST = {"contract": "contracts_specialist", "merger_agreement": "merger_agreement_specialist",
                     "corporate_record": "corporate_records_specialist",
                     "correspondence": "correspondence_specialist", "insurance_claim": "insurance_claims_specialist"}
# Keys that only mean something for one class: a top-level value would apply to every class.
GATE_ARCHIVE_KEY = "gate_archive_min_accept"
JUDGE_ARCHIVE_KEY = "judge_archive_min_score"
_THRESHOLD_CLASS_ONLY = (ARCHIVE_FLOOR_KEY, ARCHIVE_FLOOR_MODEL_KEY, GATE_ARCHIVE_KEY, JUDGE_ARCHIVE_KEY)
# Keys read only at the top level: under confidence.by_class they would validate and silently do nothing
# (HF-052 reads the run-wide judge schema switch, ``vendor_hotfixes._judge_reasoning_first``).
_THRESHOLD_TOP_ONLY = ("judge_reasoning_first", "specialist_evidence", "correspondence_content_subclass",
                       "judge_flagged_fields", "field_review_max_fields")


def _check_thresholds(where: str, block: dict[str, Any]) -> None:
    unknown = (set(block) - set(_THRESHOLD_UNIT) - set(_THRESHOLD_COUNT) - set(_THRESHOLD_FLAG)
               - set(_THRESHOLD_TEXT))
    if unknown:
        raise ValueError(f"{where}: unsupported thresholds {sorted(unknown)}")
    for key in _THRESHOLD_TEXT:
        if key in block and not (isinstance(block[key], str) and block[key].strip()):
            raise ValueError(f"{where}.{key} must be a non-empty model id")
    for key in (*_THRESHOLD_FLAG, *_THRESHOLD_UNIT, *_THRESHOLD_COUNT):
        error = _threshold_error(key, block[key]) if key in block else None
        if error:
            raise ValueError(f"{where}.{key} {error}")
    if "low" in block and "high" in block and block["low"] > block["high"]:
        raise ValueError(f"{where}: low must not exceed high")
    if "sorter_low" in block and "sorter_high" in block and block["sorter_low"] > block["sorter_high"]:
        raise ValueError(f"{where}: sorter_low must not exceed sorter_high")


# Run-scoped generation parameters. Sampling keys match specialist_posture and
# sampling.extra_overrides, so a YAML preset can carry the same role parameters
# the posture table applies. Transports stay on agent_routes.
GENERATION_KNOBS = frozenset({
    "max_tokens", "temperature", "max_input_chars", "reasoning_effort",
    "chunk_chars", "overlap_chars", "top_p", "top_k", "presence_penalty", "length_retries",
})


def _finite_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _reject_range(value: Any, low: float, high: float, message: str, *, low_open: bool = False) -> None:
    above = value > low if low_open else value >= low
    if not _finite_number(value) or not above or value > high:
        raise ValueError(message)


def _reject_count(value: Any, minimum: int, message: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(message)


def _check_reasoning(value: Any) -> None:
    if value is not None and not isinstance(value, str):
        raise ValueError("reasoning_effort must be a string")


def _check_temperature(value: Any) -> None:
    _reject_range(value, 0, 2, "temperature must be finite in [0, 2]")


def _check_top_p(value: Any) -> None:
    _reject_range(value, 0, 1, "top_p must be finite in (0, 1]", low_open=True)


def _check_presence(value: Any) -> None:
    _reject_range(value, -2, 2, "presence_penalty must be finite in [-2, 2]")


def _check_length_retries(value: Any) -> None:
    _reject_count(value, 0, "length_retries must be an integer >= 0")


def _check_count_knob(key: str, value: Any) -> None:
    minimum = 0 if key == "overlap_chars" else 1
    _reject_count(value, minimum, f"{key} must be a positive integer (overlap may be zero)")


_KNOB_CHECKS = {
    "reasoning_effort": _check_reasoning,
    "temperature": _check_temperature,
    "top_p": _check_top_p,
    "presence_penalty": _check_presence,
    "length_retries": _check_length_retries,
}


def _check_knob(key: str, value: Any) -> None:
    """Reject a generation knob the runtime would misread."""
    check = _KNOB_CHECKS.get(key)
    if check is None:
        _check_count_knob(key, value)
        return
    check(value)


def archive_floor_mismatches(spec: Any) -> list[str]:
    """Each class whose HF-035 floor names another model than the run's specialist for that class.

    The specialist model is its ``agent_models`` entry, else its ``agent_routes`` entry, else
    ``engine.model``. Preflight runs this again after the CLI overrides (``--model``,
    ``--agent-model``, ``--agent-route``), which bypass the spec validators.
    """
    out: list[str] = []
    for cls, block in sorted(((spec.confidence or {}).get("by_class") or {}).items()):
        if not isinstance(block, dict) or ARCHIVE_FLOOR_KEY not in block:
            continue
        want = block.get(ARCHIVE_FLOOR_MODEL_KEY)
        agent = _CLASS_SPECIALIST.get(cls)
        route = spec.agent_routes.get(agent) if agent else None
        have = (spec.agent_models or {}).get(agent) or (route.model if route is not None else spec.engine.model)
        if have != want:
            out.append(f"confidence.by_class.{cls}.{ARCHIVE_FLOOR_KEY} was calibrated on {want}, but this run "
                       f"extracts {cls} with {have}; recalibrate it for {have} or drop it")
    return out


def parse_agent_knob_assignments(items: list[str] | None) -> dict[str, dict[str, Any]]:
    """Parse ``NAME.key=value`` assignments into an agent-knob map.

    ``value`` is YAML, so ``800000`` is an int and ``0.1`` is a float. Unknown
    keys and a missing ``=`` raise ``ValueError``.
    """
    import yaml

    out: dict[str, dict[str, Any]] = {}
    for item in items or []:
        agent, dot, rest = str(item).partition(".")
        key, eq, raw = rest.partition("=")
        if not dot or not eq or not agent.strip() or key not in GENERATION_KNOBS:
            raise ValueError(
                f"--agent-knob needs NAME.key=value (key one of {sorted(GENERATION_KNOBS)}), got {item!r}"
            )
        try:
            value = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValueError(f"--agent-knob {item!r}: {exc}") from exc
        _check_knob(key, value)
        out.setdefault(agent.strip(), {})[key] = value
    return out


class RunSpec(BaseModel):
    schema_name: str = Field(default="sandbox.run/v1", alias="schema")
    run_id: str | None = None
    runbook_id: str | None = None
    task: str = "sorter"
    # Level 2 of the primary tasks: one specialist (task: specialist) or one
    # document class through the full graph (task: pipeline). None = all.
    target: str | None = None
    profile: str = "modal-vllm"
    prompt: dict[str, Any] = Field(default_factory=dict)  # {default:..., agents:{name:...}}
    dataset: DatasetSpec = Field(default_factory=DatasetSpec)
    engine: EngineSpec = Field(default_factory=EngineSpec)
    job: JobSpec = Field(default_factory=JobSpec)
    trace: TraceSpec = Field(default_factory=TraceSpec)
    note: str | None = None
    agent_models: dict[str, str] = Field(default_factory=dict)
    agent_knobs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    agent_routes: dict[str, AgentRoute] = Field(default_factory=dict)
    reviewer: ReviewerSpec | None = None
    extraction_gate: ExtractionGateSpec | None = None
    decision_slots: DecisionSlotsSpec | None = None
    # Phase 4 correcting judge (spec "The switch"). Off, and unhashed, unless set.
    judge: JudgeSpec | None = None
    # Run-scoped routing thresholds (the taxonomy `confidence` block), merged over the
    # vendored + overlay values. Thresholds are calibrated per model: a self-reported
    # confidence scale differs between Qwen on OpenRouter and a Modal-served 9B.
    confidence: dict[str, Any] = Field(default_factory=dict)

    model_config = {"populate_by_name": True, "extra": "forbid"}

    @field_validator("confidence")
    @classmethod
    def _confidence(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_thresholds("confidence", {k: v for k, v in value.items() if k != "by_class"})
        top = sorted(set(value) & set(_THRESHOLD_CLASS_ONLY))
        if top:
            raise ValueError(f"confidence: {top} apply to one class; set them under confidence.by_class.<class>")
        by_class = value.get("by_class", {})
        if not isinstance(by_class, dict):
            raise ValueError("confidence.by_class must map doc classes to thresholds")
        if value.get("judge_above_band") is False and "judge_band_high" not in value:
            raise ValueError("confidence.judge_above_band: false needs an explicit confidence.judge_band_high "
                             "(the band above which the judge is skipped)")
        for name, block in by_class.items():
            if not isinstance(block, dict):
                raise ValueError(f"confidence.by_class.{name} must be a mapping")
            _check_thresholds(f"confidence.by_class.{name}", block)
            per_class = sorted(set(block) & set(_THRESHOLD_TOP_ONLY))
            if per_class:
                raise ValueError(f"confidence.by_class.{name}: {per_class} apply to the whole run; set them at "
                                 "the top level of confidence")
            if block.get("judge_above_band") is False and "judge_band_high" not in block \
                    and "judge_band_high" not in value:
                raise ValueError(f"confidence.by_class.{name}.judge_above_band: false needs an explicit "
                                 "judge_band_high for the class (or at the top level): the band above which "
                                 "the judge is skipped")
            if (ARCHIVE_FLOOR_KEY in block) != (ARCHIVE_FLOOR_MODEL_KEY in block):
                raise ValueError(f"confidence.by_class.{name}: {ARCHIVE_FLOOR_KEY} and {ARCHIVE_FLOOR_MODEL_KEY} "
                                 "go together (the floor is calibrated on one specialist model)")
        return value

    @field_validator("agent_knobs")
    @classmethod
    def _knobs(cls, values: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        for name, knobs in values.items():
            if set(knobs) - GENERATION_KNOBS:
                raise ValueError(
                    f"{name}: unsupported generation knobs {sorted(set(knobs) - GENERATION_KNOBS)}; "
                    "configure transports with agent_routes"
                )
            for key, value in knobs.items():
                _check_knob(key, value)
        return values

    @field_validator("task")
    @classmethod
    def _task_known(cls, v: str) -> str:
        return _check_task(v)

    @model_validator(mode="after")
    def _gate_in_pipeline(self) -> "RunSpec":
        if self.extraction_gate is not None and self.task != "pipeline":
            raise ValueError(f"extraction_gate reviews pipeline extractions; task {self.task!r} runs none "
                             "(calibrate the gate with task: extraction_gate and a reviewer block)")
        by_class = self.confidence.get("by_class") or {}
        gated = sorted(name for name, block in by_class.items()
                       if isinstance(block, dict) and GATE_ARCHIVE_KEY in block)
        if gated and self.extraction_gate is None:
            raise ValueError(f"confidence.by_class {gated}: {GATE_ARCHIVE_KEY} (HF-053) reads the extraction "
                             "gate's answer; add an extraction_gate block")
        if gated and self.extraction_gate is not None and self.extraction_gate.classes is not None:
            missing = sorted(set(gated) - set(self.extraction_gate.classes))
            if missing:
                raise ValueError(f"extraction_gate.classes leaves out {missing}, whose {GATE_ARCHIVE_KEY} needs "
                                 "the gate's answer")
        return self

    @model_validator(mode="after")
    def _slots_in_pipeline(self) -> "RunSpec":
        slots = self.decision_slots
        if slots is None:
            return self
        if self.task != "pipeline":
            raise ValueError(f"decision_slots change pipeline routing; task {self.task!r} runs none")
        needs_gate = [s for s in GATE_SLOTS if slots.mode(s) != "baseline"]
        if needs_gate and self.extraction_gate is None:
            raise ValueError(f"decision_slots {needs_gate} read the extraction gate: add an extraction_gate block")
        if slots.mode("closed_field_resolver") != "baseline" and slots.resolver is None:
            raise ValueError("decision_slots.closed_field_resolver needs decision_slots.resolver (model, questions)")
        if slots.resolver is not None and slots.mode("closed_field_resolver") == "baseline":
            raise ValueError("decision_slots.resolver is set but closed_field_resolver is baseline: nothing would call it")
        if (slots.slots().get("sorter_reviewer") or {}).get("park_cap") is not None and self.reviewer is None:
            raise ValueError("decision_slots.sorter_reviewer.park_cap caps the decision reviewer: add a reviewer block")
        return self

    @model_validator(mode="after")
    def _subclass_schemas_in_pipeline(self) -> "RunSpec":
        if self.job.subclass_schemas and self.task != "pipeline":
            raise ValueError(f"job.subclass_schemas picks pipeline extraction schemas; task {self.task!r} runs no graph extraction")
        if self.job.subclass_field_note and self.task != "pipeline":
            raise ValueError(f"job.subclass_field_note annotates pipeline subclass schemas; task {self.task!r} "
                             "runs no graph extraction")
        if self.job.evidence_check and self.task != "pipeline":
            raise ValueError(f"job.evidence_check filters pipeline extractions; task {self.task!r} runs no graph "
                             "extraction")
        if self.job.merger is not None and self.task != "pipeline":
            raise ValueError(f"job.merger changes pipeline merger extraction; task {self.task!r} runs no graph "
                             "extraction")
        # ``isolated`` is the historical alias that runs the sorter spec alone (docs/jobs.md).
        if self.job.long_document_head and self.task not in ("pipeline", "sorter", "isolated"):
            raise ValueError(f"job.long_document_head cuts sorter and intake reads; task {self.task!r} runs "
                             "neither")
        if self.job.subclass_schemas is False and self.task == "pipeline":
            raise ValueError("job.subclass_schemas is always on for pipeline runs: the predicted subclass's "
                             "extraction schema is used whenever one is listed")
        if self.job.subclass_schemas is None and self.task == "pipeline":
            # A copy, so a JobSpec shared with another RunSpec is never changed; other tasks stay
            # unset, so a dump re-validates for any task.
            self.job = self.job.model_copy(update={"subclass_schemas": True})
        if self.job.schema_guide is None:
            # Unset: the guide's field definitions for every pipeline run (the judge reads them through
            # HF-041) and isolated specialist run, so a specialist is measured on the schema it is sent
            # in production; tasks that send no specialist schema stay unhashed. A copy, as above.
            self.job = self.job.model_copy(
                update={"schema_guide": self.task == "pipeline" or self.task in SPECIALIST_TASKS})
        return self

    @model_validator(mode="after")
    def _core_fields_in_pipeline(self) -> "RunSpec":
        if self.job.core_fields is None:
            if self.job.core_subclass_schemas is not None:
                raise ValueError("job.core_subclass_schemas needs job.core_fields: it chooses between the core "
                                 "list's subclass schemas and its class cores")
            return self
        if self.task != "pipeline":
            raise ValueError(f"job.core_fields narrows pipeline extraction schemas; task {self.task!r} runs no "
                             "graph extraction")
        if self.job.merger is not None and self.job.merger.subclass_fields:
            raise ValueError("job.core_fields cannot be combined with job.merger.subclass_fields: both narrow "
                             "the merger schema")
        # Slots and keys that read per-field support are not yet adapted to requested fields.
        slots = self.decision_slots.slots() if self.decision_slots is not None else {}
        untraced = [name for name in ("archive_gate", "field_review", "closed_field_resolver")
                    if _slot_mode(slots, name) != "baseline"]
        if slots.get("gate_key_fields") is not None:
            untraced.append("gate_key_fields")
        if untraced:
            raise ValueError(f"job.core_fields is refused with decision_slots {untraced}: they are not yet "
                             "adapted to the requested fields of a core-only run")
        # The extraction gate asks per key field; a set that still asks every key field would read each
        # field a core run did not request as "empty although stated" (spec section 6). archive_gate is
        # already refused above; the other gate slots read the same question set.
        if self.extraction_gate is not None:
            from mailroom_sandbox.decision_backends import load_question_set

            try:
                requested_only = load_question_set(self.extraction_gate.questions).get("requested_key_fields") is True
            except ValueError as exc:
                raise ValueError(f"job.core_fields needs the extraction gate question set "
                                 f"{self.extraction_gate.questions!r}, which cannot be read: {exc}") from exc
            if not requested_only:
                gate_slots = [name for name in GATE_SLOTS if _slot_mode(slots, name) != "baseline"]
                reading = f"; decision_slots {gate_slots} read it" if gate_slots else ""
                raise ValueError(f"job.core_fields needs an extraction gate question set with requested_key_fields: "
                                 f"true (extraction_gate_v1.4.0 or later); {self.extraction_gate.questions!r} asks "
                                 f"every key field, so unrequested ones would count as empty{reading}")
        return self

    @model_validator(mode="after")
    def _judge_in_pipeline(self) -> "RunSpec":
        if self.judge is not None and self.task != "pipeline":
            raise ValueError(f"judge: rules on pipeline extractions; task {self.task!r} runs no graph judge")
        return self

    @model_validator(mode="after")
    def _keep_best_needs_verify_judge(self) -> "RunSpec":
        # HF-025 writes a correct-mode judge's verified fixes into extracted_data, not into the
        # attempt history, so restoring an earlier attempt could drop them.
        if self.judge is None or self.judge.mode != "correct":
            return self
        blocks = [self.confidence or {}, *((self.confidence or {}).get("by_class") or {}).values()]
        if any(isinstance(b, dict) and b.get("keep_best_attempt") is True for b in blocks):
            raise ValueError("confidence.keep_best_attempt keeps an earlier attempt, but judge.mode correct "
                             "applies fixes the attempt history does not hold; use judge.mode verify or drop "
                             "the flag")
        return self

    @model_validator(mode="after")
    def _archive_floor_on_its_model(self) -> "RunSpec":
        mismatches = archive_floor_mismatches(self)
        if mismatches:
            raise ValueError("; ".join(mismatches))
        return self

    @model_validator(mode="after")
    def _governor_in_pipeline(self) -> "RunSpec":
        if self.job.governor is not None and self.task != "pipeline":
            raise ValueError(f"job.governor budgets pipeline routing; task {self.task!r} runs no graph routing")
        return self

    @model_validator(mode="after")
    def _blind_in_pipeline(self) -> "RunSpec":
        if self.job.blind_routing and self.task != "pipeline":
            raise ValueError(f"job.blind_routing hides labels from pipeline routing; task {self.task!r} runs no graph routing")
        if self.job.blind_routing is None:
            # Labels never reach a pipeline graph unless a spec asks for oracle routing by name.
            self.job.blind_routing = self.task == "pipeline"
        return self

    @model_validator(mode="after")
    def _handoff_in_specialist(self) -> "RunSpec":
        if self.job.pipeline_handoff and self.task not in SPECIALIST_TASKS:
            raise ValueError(f"job.pipeline_handoff reproduces the extract node's handoff for an isolated specialist; "
                             f"task {self.task!r} is not a specialist run")
        return self

    @model_validator(mode="after")
    def _specialist_subclass_source(self) -> "RunSpec":
        mode, path = self.job.specialist_subclass, self.job.specialist_subclass_file
        if mode != "none" and not self.job.pipeline_handoff:
            raise ValueError("job.specialist_subclass names the subclass in the extract node's handoff; "
                             "it needs job.pipeline_handoff: true")
        if (mode == "sorter") != bool(path):
            raise ValueError("job.specialist_subclass: sorter needs job.specialist_subclass_file "
                             "(a saved sorter pass), and the file is used only in that mode")
        if mode == "gold" and self.task == "merger_agreement_specialist":
            raise ValueError("job.specialist_subclass: gold hands the merger specialist its scored "
                             "merger_consideration token; use sorter or none")
        return self

    @model_validator(mode="after")
    def _reviewer_classes(self) -> "RunSpec":
        if self.reviewer is not None and not self.reviewer.classes and self.task not in ("sorter_reviewer", "extraction_gate"):
            raise ValueError("reviewer classes must map at least one class to a cutoff "
                             "(an empty map is only for a task: sorter_reviewer calibration run)")
        return self

    @model_validator(mode="after")
    def _target(self) -> "RunSpec":
        if self.target is None:
            return self
        from mailroom_sandbox.eval.primary import PRIMARY_TASKS, resolve_class

        if self.task not in PRIMARY_TASKS:
            raise ValueError(f"target only applies to task specialist or pipeline, not {self.task!r}")
        self.target = resolve_class(self.target)
        return self

    @model_validator(mode="after")
    def _prompt_map(self) -> "RunSpec":
        allowed = {"default", "agents", "versions"}
        if not set(self.prompt).issubset(allowed):
            raise ValueError(f"prompt section allows only {sorted(allowed)}")
        if "versions" in self.prompt:
            # eval-environment prompt versions (any archived / frozen / mutation key),
            # {role: key} or a list of "role=key" / bare keys. Format only here (no
            # dojo needed to load a spec); preflight resolves + verifies against the dojo.
            from mailroom_sandbox.prompt_versions import check_spec_prompt

            self.prompt = {**self.prompt, "versions": check_spec_prompt(self.prompt)}
        return self

    @model_validator(mode="after")
    def _modal_concurrency_posture(self) -> "RunSpec":
        """Warn when a Modal profile would starve continuous batching at concurrency=1."""
        if (
            self.profile == "modal-vllm"
            and self.engine.kind == "modal-vllm"
            and self.job.concurrency == 1
        ):
            _log.warning(
                "run spec profile=modal-vllm with job.concurrency=1 starves vLLM "
                "continuous batching on the warm L4 — set concurrency: 4 (efficient "
                "conservative default) unless this is an intentional serial probe"
            )
        if self.engine.modal is not None and self.engine.modal.min_containers > self.engine.modal.max_containers:
            raise ValueError(
                f"modal.min_containers ({self.engine.modal.min_containers}) cannot "
                f"exceed modal.max_containers ({self.engine.modal.max_containers})"
            )
        return self

    def spec_hash(self) -> str:
        return spec_hash(self)

    def effective_revision(self) -> str:
        return self.dataset.revision or FAMILY_HF_REVISION


def _strip_none(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def prompt_resolution_map(spec: RunSpec) -> dict[str, Any]:
    """Normalize the prompt section (default + per-agent overrides).

    Agents the section does not name are pinned to their lineage frontrunner
    (:mod:`mailroom_sandbox.prompt_lineage`), as the run lock records them, so the
    hash states the prompts that run, never the vendored defaults.
    """
    from mailroom_sandbox.prompt_lineage import with_lineage_defaults

    prompt = with_lineage_defaults(spec.prompt, spec.task)
    agents = prompt.get("agents", {}) if isinstance(prompt.get("agents"), dict) else {}
    normalized: dict[str, Any] = {}
    default = spec.prompt.get("default", {}) if isinstance(spec.prompt.get("default"), dict) else {}
    # Absent and explicit code-default hash alike (the lineage defaults fill ``agents``).
    normalized["default"] = _strip_none(dict(PromptRef(**(default or {"source": "code-default"}))))
    for agent, ref in agents.items():
        normalized.setdefault("agents", {})[agent] = _strip_none(dict(PromptRef(**ref)))
    # Hashed only when set, so every pre-existing run YAML keeps its spec_hash.
    if spec.prompt.get("versions"):
        normalized["versions"] = dict(sorted(dict(spec.prompt["versions"]).items()))
    return normalized if normalized else {"default": {"source": "code-default"}}


# SAND-032 knobs hash only when set, so pre-SAND-032 run YAMLs keep their
# recorded spec_hash (locks, resume, and hashes cited in committed reports).
_HASH_WHEN_SET = ("kv_cache_dtype", "enable_thinking", "cudagraph_capture_sizes",
                  "max_num_batched_tokens", "max_inputs", "hf_overrides", "limit_mm_per_prompt")


def _vllm_core(vllm: VLLMSpec) -> dict[str, Any]:
    core = vllm.model_dump()
    defaults = VLLMSpec().model_dump()
    for key in _HASH_WHEN_SET:
        if core.get(key) == defaults[key]:
            core.pop(key, None)
    return core


def spec_core(spec: RunSpec, *, source_sha256: str | None = None,
              exclude_ids_sha256: str | None = None,
              near_gold_sha256: str | None = None) -> dict[str, Any]:
    """Return the behavioral core covered by spec_hash, excluding run_id/timestamps.

    ``source_sha256`` supplies the local dataset hash instead of rereading it, and
    ``exclude_ids_sha256`` the exclusion-file hash the prepared draw used, and
    ``near_gold_sha256`` the near-gold overlay fingerprint the prepared rows used.
    Errors resolving prompts or reading local dataset bytes propagate.
    """
    return {
        **({"agent_models": dict(sorted(spec.agent_models.items()))} if spec.agent_models else {}),
        **({"agent_knobs": spec.agent_knobs} if spec.agent_knobs else {}),
        **({"agent_routes": {name: _route_core(route) for name, route in spec.agent_routes.items()}} if spec.agent_routes else {}),
        **({"reviewer": spec.reviewer.model_dump()} if spec.reviewer else {}),
        # Hashed only when set, so every pre-existing run YAML keeps its spec_hash.
        **({"extraction_gate": spec.extraction_gate.model_dump()} if spec.extraction_gate else {}),
        # Hashed only when set, so every pre-existing run YAML keeps its spec_hash.
        **({"decision_slots": spec.decision_slots.model_dump()} if spec.decision_slots else {}),
        # Hashed only when set (with the reference pool's sha256), so every pre-existing run YAML
        # keeps its spec_hash.
        **({"judge": judge_core(spec.judge)} if spec.judge else {}),
        # Hashed only when set, so every pre-existing run YAML keeps its spec_hash.
        **({"confidence": spec.confidence} if spec.confidence else {}),
        "task": spec.task,
        # Hashed only when set, so every pre-existing run YAML keeps its spec_hash.
        **({"target": spec.target} if spec.target else {}),
        "profile": spec.profile,
        "engine": {
            "kind": spec.engine.kind,
            "model": spec.engine.model,
            "vllm": _vllm_core(spec.engine.vllm),
            "modal": _modal_core(spec.engine.modal),
        },
        # api_cost_cap_usd, blind_routing, pipeline_handoff, schema_guide, longest_first,
        # require_expanded_inputs, subclass_field_note, evidence_check, retry_billed_documents, core_fields, core_subclass_schemas and governor are hashed only when set, so older YAMLs keep their
        # hash. subclass_schemas is always on for pipeline runs, so it is hashed when on (with the
        # field list's sha256) and absent for other tasks.
        "job": {**{key: value for key, value in spec.job.model_dump().items()
                   if not (key == "api_cost_cap_usd" and value is None)
                   and not (key in ("blind_routing", "pipeline_handoff", "schema_guide", "longest_first",
                                    "require_expanded_inputs", "subclass_field_note", "evidence_check",
                                    "long_document_head", "retry_billed_documents")
                                    and value is False)
                   and not (key == "schema_guide" and value is None)
                   and not (key == "merger" and value is None)
                   and not (key == "subclass_schemas" and not value)
                   and not (key == "core_fields" and value is None)
                   and not (key == "core_subclass_schemas" and value is None)
                   and key != "trace_reads"  # observational: never changes what a run does
                   and not (key == "specialist_subclass" and value == "none")
                   and not (key == "specialist_subclass_file" and value is None)
                   and not (key == "governor" and value is None)},
                **({"specialist_subclass_sha256": _file_sha256(spec.job.specialist_subclass_file)}
                   if spec.job.specialist_subclass_file else {}),
                **({"subclass_fields_sha256": _subclass_fields_sha256()} if spec.job.subclass_schemas else {}),
                **({"core_fields_sha256": _core_fields_sha256(spec.job.core_fields)} if spec.job.core_fields else {}),
                **(_merger_reads_shas() if spec.job.merger is not None else {})},
        "trace": spec.trace.model_dump(),
        "prompt": prompt_resolution_map(spec),
        "dataset": spec.dataset.request_core(source_sha256=source_sha256,
                                             exclude_ids_sha256=exclude_ids_sha256,
                                             near_gold_sha256=near_gold_sha256),
    }


def _modal_core(modal: ModalSpec | None) -> dict[str, Any] | None:
    """named_image is hashed only when set, so existing run YAMLs keep their hash."""
    if modal is None:
        return None
    return {key: value for key, value in modal.model_dump().items() if key != "named_image" or value}


def _route_core(route: Any) -> dict[str, Any]:
    return {**route.model_dump(), "modal": _modal_core(route.modal)}


def spec_hash(spec: RunSpec) -> str:
    """Hash the behavioral core, resolving its current local inputs."""
    return core_hash(spec_core(spec))


def core_hash(core: dict[str, Any]) -> str:
    """Hash an already frozen behavioral core without rereading local inputs."""
    blob = json.dumps(core, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-").lower()[:24] or "run"


def resolve_run_id(spec: RunSpec) -> str:
    if spec.run_id:
        if not _RUN_ID_RE.match(spec.run_id):
            raise InvalidRunIdError(f"run_id {spec.run_id!r} must match {_RUN_ID_RE.pattern}")
        return spec.run_id
    return f"{_slug(spec.task)}-{_slug(spec.engine.model.split('/')[-1])}-{utc_stamp()}"


def runs_root() -> Path:
    path = data_dir() / "runtime" / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_dir(run_id: str) -> Path:
    if not _RUN_ID_RE.match(run_id):
        raise InvalidRunIdError(f"run_id {run_id!r} must match {_RUN_ID_RE.pattern}")
    return runs_root() / run_id


def load_run_spec(path: Path | str) -> RunSpec:
    """Load a YAML run spec file (no defaults merged from env)."""
    import yaml

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return RunSpec(**raw)


def engine_probe_base(profile: str) -> str | None:
    """Default base URL for a profile (mirrors providers.endpoints_for)."""
    from mailroom_sandbox.overlay import load_profile

    try:
        prof = load_profile(profile)
    except Exception as exc:
        _log.warning(
            "engine probe: profile %r could not be loaded — probing against "
            "the localhost default instead of raising",
            profile,
            exc_info=exc,
        )
        return None
    return prof.get("base_url") or None


class EndpointUnresolved(ServiceError, ValueError):
    """A Modal run has neither ``VLLM_BASE_URL`` nor ``MODAL_WORKSPACE`` to build its endpoint from.

    A ``ValueError`` so existing callers keep working; a ``ServiceError`` so the CLI
    reports it as one actionable line.
    """


def engine_base_url(spec: RunSpec, *, profile: str | None = None) -> str:
    """Resolve the engine base_url: VLLM_BASE_URL, profile default, or profile gateway.

    A profile name that cannot be loaded is a config error and RAISES
    (load_profile names the profile + available list) — a typo'd profile must
    never silently resolve to localhost.
    """
    if spec.engine.kind == "openrouter":
        from mailroom_sandbox.overlay import load_profile
        from mailroom_sandbox.providers import endpoints_for
        return endpoints_for(load_profile(profile or spec.profile)).base_url.rstrip("/")
    env_base = os.environ.get("VLLM_BASE_URL", "").strip().rstrip("/")
    if env_base:
        return env_base
    prof = profile or spec.profile
    from mailroom_sandbox.overlay import load_profile

    profile_data = load_profile(prof)  # raises FileNotFoundError naming profile + available
    base = profile_data.get("base_url") or ""
    # The `modal-vllm` profile's static base_url is a localhost parity value only
    # (health and activation never use it); a Modal run resolves its gateway below
    # or fails loudly, never probing whatever listens on localhost:8000.
    modal_parity = spec.engine.kind == "modal-vllm" and profile_data.get("name") == "modal-vllm"
    if base and not modal_parity:
        return str(base).rstrip("/")
    if spec.engine.kind == "modal-vllm":
        workspace = os.environ.get("MODAL_WORKSPACE", "").strip()
        if not workspace:
            raise EndpointUnresolved(
                "MODAL_WORKSPACE is not set but the engine kind is 'modal-vllm' — "
                "cannot resolve the Modal gateway URL without it. Set "
                "MODAL_WORKSPACE=<your-workspace> or VLLM_BASE_URL, or fix the "
                "run spec's engine.kind."
            )
        app = spec.engine.modal.app if spec.engine.modal else (os.environ.get("MODAL_VLLM_APP_NAME", "").strip() or "sandbox-vllm")
        return f"https://{workspace}--{app}-serve.modal.run"
    return "http://localhost:8000"


def is_remote_url(url: str) -> bool:
    return urlparse(url).scheme in {"http", "https"}
